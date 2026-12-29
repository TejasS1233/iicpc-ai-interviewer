"""Scoring: deterministic, rubric-based, and deliberately blind to style.

The model is not the judge. Each probe carries the concepts a good answer
should contain; an answer is scored by which of those concepts it actually
states. Fluency, length, confidence and English quality are never features,
which is what the fairness requirement and the LLM-judge bias literature both
demand.

Three numbers decide a level, and all three are declared in `heuristics`:

- RUBRIC_PASS: share of rubric groups the answer covers.
- RUBRIC_PARTIAL: below this, the answer is not credited at all.
- SPECIFIC_MIN: identifiers from the candidate's own code that the answer
  names and that the question did not contain. This supports authorship; it
  never overrides a contradicted claim.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .probes import REQUIREMENT_WORDS, Probe
from .repo import RepoFacts
from .resume import Requirement, ResumeProject
from .util import content_terms, covered, match_tokens, normalize_ws, term_hit, tokens, unique
from .verify import (
    CONTRADICTED,
    COVERAGE_VERIFIED,
    MIN_TERM_HITS,
    TEST_SLACK,
    TEST_TOLERANCE,
    VERIFIED,
    ClaimVerdict,
)

RUBRIC_PASS = 0.50
RUBRIC_PARTIAL = 0.25
# Two rubric points must actually be stated. On a two-point probe, one hit is
# half the rubric and would otherwise pass at 0.50, turning a partial answer
# into a full one; one keyword is not a passing answer.
RUBRIC_MIN_HITS = 2
SPECIFIC_MIN = 2
MIN_ANSWER_WORDS = 3
AUTHOR_MIN_VERIFIED = 2
NOT_AUTHOR_CONTRADICTIONS = 2

AREA_FALLBACK = {
    "understanding": ("what", "how", "run", "does", "step"),
    "ownership": ("wrote", "built", "you", "your", "yourself", "changed"),
    "design_reasoning": ("why", "because", "trade", "choice", "instead", "alternative"),
    "job_fit": ("requirement", "job", "code", "project", "skill"),
}


@dataclass
class TurnRecord:
    number: int
    question: str
    answer: str
    area: str
    project: str
    probe_key: str
    level: int | None
    coverage: float
    hits: tuple[str, ...]
    specifics: tuple[str, ...]
    assessment: str
    follow_up: str | None
    evidence: list[dict] = field(default_factory=list)
    missing: tuple[str, ...] = ()
    judged: str = "lexical"
    outcome: str = ""  # "unanswered" | "below" | "partial" | "met"

    def to_evidence(self) -> dict | None:
        quote = _quote(self.answer)
        if quote is None:
            return None
        return {"type": "answer", "turn": self.number, "quote": quote}

    def below(self) -> bool:
        return self.level is None


def _quote(answer: str) -> str | None:
    words = [word for word in re.split(r"\s+", normalize_ws(answer)) if word]
    if not words:
        return None
    return " ".join(words[:10])


# Negation markers that cancel a rubric concept when they precede it in the
# same clause. "I have not used Java" must not count as stating Java.
_NEGATION_MARKERS = (
    "no", "not", "never", "without", "none", "nor", "neither", "cannot", "can't",
    "couldn't", "don't", "doesn't", "didn't", "haven't", "hasn't", "hadn't",
    "isn't", "aren't", "wasn't", "weren't", "won't", "wouldn't", "shouldn't",
    "lack", "lacks", "lacked", "missing", "absent", "zero",
)
_NEGATION_PHRASES = ("instead of", "rather than", "lack of", "free of")
_CONTRAST = re.compile(r"\b(?:but|however|although|though|yet|whereas|while|except)\b", re.IGNORECASE)
_CLAUSE_SPLIT = re.compile(r"[.;:!?]")
_NEGATION_IDIOMS = ("no doubt", "no problem", "not only", "not just", "not sure", "no wonder", "no matter")


def _clauses(text: str) -> list[str]:
    """Split text on sentence ends and contrast words, not on list commas."""
    parts = [text]
    for splitter in (_CLAUSE_SPLIT, _CONTRAST):
        next_parts: list[str] = []
        for part in parts:
            next_parts.extend(splitter.split(part))
        parts = next_parts
    return [part.strip() for part in parts if part.strip()]


def _term_is_negated(term: str, text: str) -> bool:
    """Whether every occurrence of `term` sits inside a negated clause."""
    if not term:
        return False
    lowered = term.lower()
    pattern = re.compile(r"\b%s\b" % re.escape(lowered))
    term_words = len(lowered.split())
    found_any = False
    for clause in _clauses(text.lower()):
        clean = clause
        for idiom in _NEGATION_IDIOMS:
            clean = clean.replace(idiom, " ")
        words = re.findall(r"[a-z0-9_+#.\-/']+", clean)
        for match in pattern.finditer(clean):
            found_any = True
            before = len(re.findall(r"[a-z0-9_+#.\-/']+", clean[: match.start()]))
            window = words[max(0, before - 8) : before]
            after = words[before + term_words : before + term_words + 3]
            phrase = " ".join(window + [lowered] + after)
            negated = any(item in _NEGATION_MARKERS for item in window + after) or any(
                item in phrase for item in _NEGATION_PHRASES
            )
            if not negated:
                return False
    return found_any


def _group_labels(probe: Probe) -> list[str]:
    groups = probe.rubric or (tuple(AREA_FALLBACK.get(probe.area, ())),)
    return [str(group[0]) for group in groups if group and isinstance(group[0], str)]


def _score(
    probe: Probe,
    answer: str,
    repo: RepoFacts | None,
    question: str,
    stated: tuple[str, ...] | list[str] | None = None,
) -> tuple[int | None, float, tuple[str, ...], tuple[str, ...], str, tuple[str, ...]]:
    text = normalize_ws(answer)
    groups = probe.rubric or (tuple(AREA_FALLBACK.get(probe.area, ())),)
    labels = _group_labels(probe)
    word_count = len([word for word in text.split(" ") if word])
    if word_count < MIN_ANSWER_WORDS:
        return None, 0.0, (), (), ("model" if stated is not None else "lexical"), tuple(labels)
    # Enough words is not enough substance: "I wrote it." is three words and
    # states nothing. A substantive token is one that survives the stopword
    # filter, so an answer made only of function words earns no level.
    if not tokens(text):
        return None, 0.0, (), (), ("model" if stated is not None else "lexical"), tuple(labels)
    answer_tokens = set(match_tokens(text))
    if stated is not None:
        # The model named the concepts in its own reading of the answer, and
        # each name came with a quote checked against the answer text. The
        # thresholds below are the same as the keyword path.
        stated_set = set(stated)
        hits_list = [str(group[0]) for group in groups if group and group[0] in stated_set]
        judged = "model"
    else:
        hits_list = []
        for group in groups:
            words = tuple(item for item in group if isinstance(item, str))
            matched = None
            for word in words:
                if not term_hit(word.lower(), answer_tokens):
                    continue
                # A keyword in a negated clause is not a stated concept.
                if _term_is_negated(word, text):
                    continue
                matched = word
                break
            if matched is not None:
                hits_list.append(words[0] if words else "")
        judged = "lexical"
    hits = tuple(hits_list)
    coverage = len(hits) / len(groups) if groups else 0.0
    missing = tuple(label for label in labels if label not in hits)

    specifics: tuple[str, ...] = ()
    if repo is not None:
        question_tokens = set(tokens(question))
        known = repo.distinctive_identifiers()
        found = []
        lowered_tokens = {token.lower() for token in answer_tokens}
        for name in sorted(known):
            lower = name.lower()
            if lower in lowered_tokens and name.lower() not in question_tokens:
                found.append(name)
        specifics = tuple(unique(found)[:12])

    min_hits = min(RUBRIC_MIN_HITS, len(groups))
    if coverage >= RUBRIC_PASS and len(hits) >= min_hits:
        level = probe.level
    elif coverage >= RUBRIC_PARTIAL and ("jd" not in probe.tags or len(hits) >= min_hits):
        # A job-description question has no code anchor, so one fluent keyword
        # is not enough for partial credit. Two rubric points are required.
        level = max(1, probe.level - 1)
    else:
        level = None
    return level, coverage, hits, specifics, judged, missing


def score_answer(
    probe: Probe,
    answer: str,
    repo: RepoFacts | None,
    question: str,
    stated: tuple[str, ...] | list[str] | None = None,
) -> tuple[int | None, float, tuple[str, ...], tuple[str, ...]]:
    level, coverage, hits, specifics, _judged, _missing = _score(probe, answer, repo, question, stated)
    return level, coverage, hits, specifics


def assess(
    probe: Probe,
    answer: str,
    repo: RepoFacts | None,
    question: str,
    number: int,
    stated: tuple[str, ...] | list[str] | None = None,
) -> TurnRecord:
    level, coverage, hits, specifics, judged, missing = _score(probe, answer, repo, question, stated)
    words = len([word for word in normalize_ws(answer).split(" ") if word])

    if words < MIN_ANSWER_WORDS:
        assessment = (
            "Turn %d: the answer is too short to score (fewer than %d words). Nothing is concluded from it."
            % (number, MIN_ANSWER_WORDS)
        )
    elif level is None:
        assessment = (
            "Turn %d: %d of %d rubric point(s) stated (%s). Below level %d, so no level is recorded for this answer."
            % (number, len(hits), len(probe.rubric), ", ".join(hits[:4]) or "none", probe.level)
        )
    elif level >= probe.level:
        assessment = (
            "Turn %d: met the level %d criterion. %d of %d rubric point(s) stated (%s); %d code identifier(s) named."
            % (number, level, len(hits), len(probe.rubric), ", ".join(hits[:4]), len(specifics))
        )
    else:
        assessment = (
            "Turn %d: partly met level %d: %d of %d rubric point(s) stated (%s), enough for level %d only."
            % (number, probe.level, len(hits), len(probe.rubric), ", ".join(hits[:4]), level)
        )

    has_substance = words >= MIN_ANSWER_WORDS and bool(tokens(normalize_ws(answer)))
    if not has_substance:
        outcome = "unanswered"
    elif level is None:
        outcome = "below"
    elif level < probe.level:
        outcome = "partial"
    else:
        outcome = "met"

    follow_up = None
    if outcome in ("below", "partial"):
        follow_up = probe.follow_up
    if judged == "model":
        assessment += " Rubric concepts were read by the local model, each quoted from the answer."
    evidence = []
    quote = _quote(answer)
    if quote is not None:
        evidence.append({"type": "answer", "turn": number, "quote": quote})
    # The artifact the question was built from. This is what makes the turn's
    # note checkable: the answer and the code it was asked about travel together.
    evidence.extend(probe.evidence)

    return TurnRecord(
        number=number,
        question=question,
        answer=answer,
        area=probe.area,
        project=probe.project,
        probe_key=probe.key,
        level=level,
        coverage=coverage,
        hits=hits,
        specifics=specifics,
        assessment=assessment,
        follow_up=follow_up,
        evidence=evidence,
        missing=missing,
        judged=judged,
        outcome=outcome,
    )


def area_level(turns: list[TurnRecord], area: str) -> tuple[int | None, list[dict]]:
    relevant = [turn for turn in turns if turn.area == area and turn.level is not None]
    if not relevant:
        return None, []
    best = max(turn.level for turn in relevant)
    evidence: list[dict] = []
    for turn in relevant:
        if turn.level == best:
            evidence.extend(turn.evidence)
    return best, _dedupe(evidence)


def _has_repo_evidence(evidence: list[dict]) -> bool:
    return any(item.get("type") in ("code", "commit", "build") for item in evidence)


def job_fit_levels(
    turns: list[TurnRecord],
    requirements: list[Requirement],
    role=None,
    repo_evidence: dict[str, list[dict]] | None = None,
    requirement_anchors: dict[int, list[dict]] | None = None,
) -> list[dict]:
    """One report entry per requirement, credited from what was actually said.

    The question names one requirement, but a good answer often demonstrates
    another: "HTTP API with status codes" also evidences "explain what a query
    returns" if the candidate says so. So a requirement is credited when either
    its own question was graded, or any job-fit answer covers its concepts.
    Every credited level also cites a real repository anchor when one exists,
    so a job-fit score based on a job-description answer stays traceable to code.
    """
    direct: dict[int, list[TurnRecord]] = {}
    for turn in turns:
        if not (turn.probe_key.startswith("job_") or turn.probe_key.startswith("jd_")):
            continue
        try:
            index = int(turn.probe_key.split("_", 1)[1])
        except (IndexError, ValueError):
            continue
        direct.setdefault(index, []).append(turn)

    repo_evidence = repo_evidence or {}
    requirement_anchors = requirement_anchors or {}
    entries: list[dict] = []
    for index, requirement in enumerate(requirements):
        level: int | None = None
        evidence: list[dict] = []
        credited_projects: list[str] = []
        for turn in direct.get(index, []):
            if turn.level is not None:
                level = max(level or 0, turn.level)
                evidence.extend(turn.evidence)
                credited_projects.append(turn.project)
        if level is None:
            anchors = content_terms(requirement.text) - REQUIREMENT_WORDS
            if role is not None:
                for concept in role.concept_for(requirement.text):
                    anchors |= set(content_terms(" ".join(role.expand((concept,)))))
            if len(anchors) >= 2:
                best_turn = None
                best_share = 0.0
                # Any answer can evidence a requirement: an answer about the
                # tests also evidences a "writes tests" requirement, even if
                # that requirement was never asked about directly.
                for turn in turns:
                    if turn.level is None or turn.probe_key.startswith("jd_"):
                        continue
                    hits = covered(anchors, set(tokens(turn.answer)))
                    share = len(hits) / len(anchors)
                    if share > best_share:
                        best_share = share
                        best_turn = turn
                if best_turn is not None and best_share >= RUBRIC_PASS:
                    level = min(3, best_turn.level)
                    evidence.extend(best_turn.evidence)
                    credited_projects.append(best_turn.project)
        if level is None:
            evidence = [{"type": "job_description", "quote": requirement.quote}]
        else:
            if not _has_repo_evidence(evidence):
                for project in credited_projects:
                    anchor = repo_evidence.get(project)
                    if anchor:
                        evidence.extend(anchor)
                        break
            if not _has_repo_evidence(evidence):
                evidence.extend(requirement_anchors.get(index, []))
            evidence = _dedupe(evidence + [{"type": "job_description", "quote": requirement.quote}])
        entries.append({"requirement": requirement.text, "level": level, "evidence": evidence})
    return entries


def project_decision_inputs(
    project: ResumeProject,
    repo: RepoFacts | None,
    verdicts: list[ClaimVerdict],
    turns: list[TurnRecord],
    role=None,
) -> dict:
    """The facts that decide a project verdict, in a serialisable form.

    The same dictionary is embedded in the report next to the verdict and
    written into the whole-report certificate, so an offline verifier can
    re-run ``decide_project`` without the repository or the turn records.
    """
    verdicts = list(verdicts)
    contradicted = [verdict for verdict in verdicts if verdict.status == CONTRADICTED]
    verified = [verdict for verdict in verdicts if verdict.status == VERIFIED]
    own_turns = [turn for turn in turns if turn.project == project.name]
    answered = [turn for turn in own_turns if turn.level is not None]
    ownership = [turn for turn in own_turns if turn.area == "ownership"]
    ownership_level = max((turn.level or 0 for turn in ownership), default=0)
    ownership_three = any(
        turn.area == "ownership" and turn.level is not None and turn.level >= 3
        for turn in own_turns
    )
    other_areas = {
        turn.area
        for turn in own_turns
        if turn.level is not None and turn.level >= 2 and turn.area != "ownership"
    }
    return {
        "project": project.name,
        "repo_attached": repo is not None,
        "code_expected": bool(role is None or role.code_expected),
        "answered": len(answered),
        "ownership_present": bool(ownership),
        "ownership_level": ownership_level,
        "ownership_level_three": ownership_three,
        "other_areas_level_two": len(other_areas),
        "specifics": sum(len(turn.specifics) for turn in ownership),
        "verified": len(verified),
        "contradicted": len(contradicted),
        "serious_contradictions": sum(1 for verdict in contradicted if _serious_contradiction(verdict)),
        "owned_claims_exist": any(verdict.status == VERIFIED for verdict in verdicts),
        "claims": [
            {
                "status": verdict.status,
                "serious": _serious_contradiction(verdict) if verdict.status == CONTRADICTED else False,
                "digest": (
                    verdict.certificate.get("digest")
                    if isinstance(getattr(verdict, "certificate", None), dict)
                    else None
                ),
            }
            for verdict in verdicts
        ],
    }


def decide_project(inputs: dict) -> dict:
    """Re-derive a project verdict and its rule from ``project_decision_inputs``.

    This is the single decision rule used both live in ``project_verdict`` and
    offline by the whole-report certificate verifier. It reads only the
    Priority 0 constants declared at the top of this module.
    """
    answered = int(inputs.get("answered", 0)) > 0
    contradicted = int(inputs.get("contradicted", 0))
    verified = int(inputs.get("verified", 0))
    serious = int(inputs.get("serious_contradictions", 0))
    ownership_level = int(inputs.get("ownership_level", 0))
    if not answered and contradicted == 0:
        rule = "no_answer" if inputs.get("repo_attached") else "no_answer_no_repo"
        return {"verdict": "Inconclusive", "rule": rule}
    # A role that does not expect code (design, product, writing, research)
    # cannot verify a claim from a repository. Authorship there means the
    # interview corroborated the claimed work across at least two areas, with
    # the ownership question actually answered.
    if not inputs.get("repo_attached") and not inputs.get("code_expected", True):
        if inputs.get("ownership_level_three") and int(inputs.get("other_areas_level_two", 0)) >= 1:
            return {"verdict": "Author", "rule": "interview_author"}
        return {"verdict": "Inconclusive", "rule": "interview_inconclusive"}
    # A contradiction is not excused by silence. Ownership has to be established
    # by the ownership answer itself (its own level 3), not merely asked about.
    # D3: one minor numeric mismatch (a test count only) without ownership
    # corroboration stays Inconclusive instead of becoming an accusation.
    if contradicted >= NOT_AUTHOR_CONTRADICTIONS:
        return {"verdict": "Not Author", "rule": "not_author_contradictions"}
    if contradicted and ownership_level < 3 and serious:
        return {"verdict": "Not Author", "rule": "not_author_material"}
    # One contradicted claim with ownership corroboration is not fraud, but the
    # project cannot be called authored while part of its description is false.
    if contradicted:
        return {"verdict": "Inconclusive", "rule": "inconclusive_contradiction"}
    if (
        verified >= AUTHOR_MIN_VERIFIED
        and inputs.get("ownership_present")
        and ownership_level >= 3
        and int(inputs.get("specifics", 0)) >= SPECIFIC_MIN
    ):
        return {"verdict": "Author", "rule": "author"}
    return {"verdict": "Inconclusive", "rule": "inconclusive"}


def verdict_conditions(inputs: dict) -> list[str]:
    """What would change this project verdict, from the decision inputs.

    Every line names a concrete threshold and the current value, so a reader
    can see what evidence would move the verdict without re-running the rules.
    """
    decision = decide_project(inputs)
    rule = decision["rule"]
    verdict = decision["verdict"]
    verified = int(inputs.get("verified", 0))
    contradicted = int(inputs.get("contradicted", 0))
    ownership = int(inputs.get("ownership_level", 0))
    specifics = int(inputs.get("specifics", 0))
    conditions: list[str] = []
    if verdict == "Author":
        conditions.append(
            "Author is lost if one more claim is contradicted, ownership drops below level 3, "
            "or verified claims fall below %d (currently %d)."
            % (AUTHOR_MIN_VERIFIED, verified)
        )
        conditions.append(
            "The current margin is %d verified claim(s), ownership level %d and %d identifier(s)."
            % (verified, ownership, specifics)
        )
        return conditions
    if rule in ("no_answer", "no_answer_no_repo"):
        if not inputs.get("repo_attached"):
            conditions.append("Attach a repository that matches this resume project by name, URL or scope.")
        conditions.append("Record at least one graded answer for this project.")
        return conditions
    if rule == "interview_inconclusive":
        conditions.append(
            "Ownership at level 3 (currently %d) and at least one other area at level 2 would make this project Author."
            % ownership
        )
        return conditions
    if rule == "interview_author":
        conditions.append(
            "An ownership answer below level 3, or no second area at level 2, would make this project Inconclusive."
        )
        return conditions
    if rule in ("not_author_contradictions", "not_author_material"):
        conditions.append(
            "Resolving contradictions so fewer than %d remain would remove Not Author (currently %d)."
            % (NOT_AUTHOR_CONTRADICTIONS, contradicted)
        )
        if not inputs.get("ownership_level_three"):
            conditions.append(
                "Ownership at level 3 (currently %d) would turn a single material contradiction into Inconclusive instead of Not Author; "
                "two contradictions stay Not Author regardless of ownership." % ownership
            )
        conditions.append("A contradicted claim must become verified or unverifiable; verified claims cannot outvote it.")
        return conditions
    if rule == "inconclusive_contradiction":
        conditions.append(
            "Resolving the contradicted claim, then reaching %d verified claims (currently %d), ownership level 3 "
            "(currently %d) and %d identifier(s) (currently %d) would make this project Author."
            % (AUTHOR_MIN_VERIFIED, verified, ownership, SPECIFIC_MIN, specifics)
        )
        conditions.append("A second contradicted claim would make this project Not Author.")
        return conditions
    needed: list[str] = []
    if not inputs.get("repo_attached"):
        needed.append("a matched repository (currently none)")
    if verified < AUTHOR_MIN_VERIFIED:
        needed.append("%d verified claim(s) (need %d, currently %d)" % (AUTHOR_MIN_VERIFIED - verified, AUTHOR_MIN_VERIFIED, verified))
    if not inputs.get("ownership_present"):
        needed.append("an ownership answer at level 3")
    elif ownership < 3:
        needed.append("ownership level 3 (currently %d)" % ownership)
    if specifics < SPECIFIC_MIN:
        needed.append("%d more identifier(s) from the candidate's own code (need %d, currently %d)" % (SPECIFIC_MIN - specifics, SPECIFIC_MIN, specifics))
    if needed:
        conditions.append("Author needs: " + "; ".join(needed) + ".")
    conditions.append(
        "One contradicted claim would keep this project Inconclusive; %d would make it Not Author."
        % NOT_AUTHOR_CONTRADICTIONS
    )
    return conditions


def project_verdict(
    project: ResumeProject,
    repo: RepoFacts | None,
    verdicts: list[ClaimVerdict],
    turns: list[TurnRecord],
    history: list,
    role=None,
) -> dict:
    contradicted = [verdict for verdict in verdicts if verdict.status == CONTRADICTED]
    verified = [verdict for verdict in verdicts if verdict.status == VERIFIED]
    own_turns = [turn for turn in turns if turn.project == project.name]
    answered = [turn for turn in own_turns if turn.level is not None]
    ownership = [turn for turn in own_turns if turn.area == "ownership"]
    ownership_level = max((turn.level or 0 for turn in ownership), default=0)

    code_evidence: list[dict] = []
    if repo is not None and repo.commits:
        code_evidence.append({"type": "commit", "repo": repo.name, "commit": repo.commits[0].sha})
    for verdict in contradicted if contradicted else verified:
        code_evidence.extend(verdict.evidence)
    answer_evidence: list[dict] = []
    for turn in answered:
        answer_evidence.extend(turn.evidence)
    evidence = _dedupe(answer_evidence + code_evidence)[:12]

    inputs = project_decision_inputs(project, repo, verdicts, turns, role)
    decision = decide_project(inputs)
    rule = decision["rule"]
    verdict = decision["verdict"]
    decision_payload = {"rule": rule, "inputs": inputs}

    def result(extra: dict | None = None) -> dict:
        payload = {
            "name": project.name,
            "repo": repo.name if repo is not None else None,
            "verdict": verdict,
            "evidence": evidence,
            "decision": decision_payload,
            "change_verdict": verdict_conditions(inputs),
        }
        if extra:
            payload.update(extra)
        return payload

    if rule in ("no_answer", "no_answer_no_repo"):
        why = (
            "No repository matched this project and no answer was recorded, so authorship cannot be checked."
            if rule == "no_answer_no_repo"
            else "No answer was recorded for this project, so authorship is not established."
        )
        return result({"reason": why})

    if rule == "interview_author":
        return result({"evidence_basis": "interview"})
    if rule == "interview_inconclusive":
        return result(
            {
                "evidence_basis": "interview",
                "reason": (
                    "This role is judged from the interview, and the answers did not establish "
                    "both ownership and a second area at level 2 or above."
                ),
            }
        )

    if rule in ("not_author_contradictions", "not_author_material"):
        details = "; ".join(item.explanation for item in contradicted[:3] if item.explanation)
        if rule == "not_author_contradictions":
            why = "%d claims are contradicted by the code (needs fewer than %d)." % (
                len(contradicted),
                NOT_AUTHOR_CONTRADICTIONS,
            )
        else:
            why = "A material claim is contradicted by the code and ownership was not established (ownership level %d, needs 3)." % ownership_level
        if details:
            why = "%s %s" % (why, details)
        return result({"reason": why})

    if rule == "inconclusive_contradiction":
        return result(
            {"reason": "One claim is contradicted by the code, so authorship is not established for this project."}
        )

    if rule == "author":
        return result()

    why = "Ownership was not established strongly enough (needs %d identifiers from the candidate's own code)." % SPECIFIC_MIN
    if ownership and ownership_level < 3:
        why = "The ownership answer reached level %d, below the level 3 the question asked for." % ownership_level
    if not owned_claims_exist(verdicts):
        why = (
            "No repository was matched, so claims cannot be verified from code."
            if repo is None
            else "No claim could be verified from the code."
        )
    elif len(verified) < AUTHOR_MIN_VERIFIED:
        why = "Only %d claim(s) were verified from the code; Author needs %d." % (
            len(verified),
            AUTHOR_MIN_VERIFIED,
        )
    if repo is None and not ownership:
        why = "No repository was matched and ownership was not probed, so authorship cannot be verified."
    elif repo is None and ownership and ownership_level < 3:
        why = "No repository was matched and the ownership answer reached level %d, below level 3." % ownership_level
    return result({"reason": why})


def _serious_contradiction(verdict: ClaimVerdict) -> bool:
    """Whether a contradiction is more than a numeric mismatch.

    A test-count mismatch alone is an overstatement that the candidate may be
    able to explain. A technology denial, a build failure or a missing artefact
    is material. When the verdict carries no checks (a synthetic test), it is
    treated as material.
    """
    if not verdict.checks:
        return True
    return any(check.kind != "number" for check in verdict.checks if check.status == CONTRADICTED)


def owned_claims_exist(verdicts: list[ClaimVerdict]) -> bool:
    return any(verdict.status == VERIFIED for verdict in verdicts)


def decide_overall(project_verdicts: list[str], any_answered: bool) -> dict:
    """Re-derive the overall verdict and its rule from project verdicts."""
    # A contradicted project is decisive even when the candidate gave no
    # scorable answer: silence does not cancel evidence from the repository.
    if any(verdict == "Not Author" for verdict in project_verdicts):
        return {"verdict": "Not Author", "rule": "not_author_project"}
    if not any_answered:
        return {"verdict": "Inconclusive", "rule": "no_answer"}
    if project_verdicts and all(verdict == "Author" for verdict in project_verdicts):
        return {"verdict": "Author", "rule": "all_author"}
    return {"verdict": "Inconclusive", "rule": "inconclusive_mixed"}


def overall_verdict(project_reports: list[dict], turns: list[TurnRecord]) -> str:
    verdicts = [report["verdict"] for report in project_reports]
    return decide_overall(verdicts, any(turn.level is not None for turn in turns))["verdict"]


def notes_from(verdicts_by_project: dict[str, list[ClaimVerdict]], turns: list[TurnRecord], projects: list[ResumeProject]) -> dict:
    verified: list[dict] = []
    contradicted: list[dict] = []
    unclear: list[dict] = []
    for project in projects:
        verdicts = verdicts_by_project.get(project.name, [])
        project_answers = [item for turn in turns if turn.project == project.name for item in turn.evidence]
        for verdict in verdicts:
            text = "%s: %s" % (project.name, verdict.explanation)
            if verdict.status == VERIFIED:
                if turns and not project_answers:
                    unclear.append(
                        {
                            "text": "Repository-verified but not yet discussed in the interview. " + text,
                            "evidence": verdict.evidence,
                        }
                    )
                    continue
                evidence = _dedupe(verdict.evidence + project_answers[:1])
                verified.append({"text": text, "evidence": evidence})
            elif verdict.status == CONTRADICTED:
                evidence = _dedupe(verdict.evidence + project_answers[:1])
                contradicted.append({"text": text, "evidence": evidence})
            else:
                unclear.append({"text": text, "evidence": verdict.evidence})
    for turn in turns:
        if turn.level is None:
            unclear.append(
                {
                    "text": "Turn %d asked about %s but the answer did not reach the rubric (%s)."
                    % (turn.number, turn.project, turn.assessment),
                    "evidence": turn.evidence,
                }
            )
        elif turn.level >= 3:
            # A job-description question has no repository evidence, so its
            # answer stays in the report's skill level, job fit and turn list
            # but not as a repository-verified note.
            if any(item.get("type") in ("code", "commit", "build") for item in turn.evidence):
                verified.append(
                    {
                        "text": "Turn %d reached level %d on %s: %s"
                        % (turn.number, turn.level, turn.area, turn.assessment),
                        "evidence": turn.evidence,
                    }
                )
    if not turns:
        unclear.append({"text": "No answer was recorded, so no interview evidence exists.", "evidence": []})
    return {"verified": verified[:20], "contradicted": contradicted[:20], "unclear": unclear[:20]}


def _heuristics(project_facts: list[tuple[ResumeProject, RepoFacts | None]]) -> list[dict]:
    entries: list[dict] = [
        {
            "name": "Rubric coverage needed to grant a probe's level",
            "raw_value": RUBRIC_PASS,
            "threshold": RUBRIC_PASS,
            "verdict": "An answer at or above this share of rubric concepts is granted the probe's level.",
            "source": "Declared in app/engine/scoring.py; chosen so a single lucky keyword cannot pass.",
        },
        {
            "name": "Rubric points needed to grant a probe's level",
            "raw_value": RUBRIC_MIN_HITS,
            "threshold": RUBRIC_MIN_HITS,
            "verdict": "At least this many distinct rubric points must be stated; on a two-point probe, one hit is partial, not a pass.",
            "source": "Declared in app/engine/scoring.py; prevents a single keyword from passing a small rubric.",
        },
        {
            "name": "Rubric coverage needed for one level below the probe",
            "raw_value": RUBRIC_PARTIAL,
            "threshold": RUBRIC_PARTIAL,
            "verdict": "Between this and the pass threshold, one level below is granted; below it, no level.",
            "source": "Declared in app/engine/scoring.py.",
        },
        {
            "name": "Code identifiers named but absent from the question",
            "raw_value": SPECIFIC_MIN,
            "threshold": SPECIFIC_MIN,
            "verdict": "At least this many repository-specific identifiers must appear in an ownership answer to count as corroboration.",
            "source": "Declared in app/engine/scoring.py; identifiers come from source files on main.",
        },
        {
            "name": "Verified claims needed for an Author verdict",
            "raw_value": AUTHOR_MIN_VERIFIED,
            "threshold": AUTHOR_MIN_VERIFIED,
            "verdict": "A project needs this many independently verified claims before Author is possible.",
            "source": "Declared in app/engine/scoring.py.",
        },
        {
            "name": "Contradicted claims that force a Not Author verdict",
            "raw_value": NOT_AUTHOR_CONTRADICTIONS,
            "threshold": NOT_AUTHOR_CONTRADICTIONS,
            "verdict": "This many contradicted claims, or one material contradiction with no ownership answer at level 3, produce Not Author; one contradicted claim with established ownership, or one test-count mismatch alone, keeps the project Inconclusive.",
            "source": "Declared in app/engine/scoring.py; a single weak claim is not treated as fraud.",
        },
        {
            "name": "Minimum answer words to score an answer",
            "raw_value": MIN_ANSWER_WORDS,
            "threshold": MIN_ANSWER_WORDS,
            "verdict": "An answer below this word count is not scored; silence or a fragment earns no level.",
            "source": "Declared in app/engine/scoring.py; stops a two-word guess from earning credit.",
        },
        {
            "name": "Ownership answer level needed to corroborate authorship",
            "raw_value": 3,
            "threshold": 3,
            "verdict": "Ownership must reach level 3; a lower ownership answer leaves the project Inconclusive unless a contradiction decides it.",
            "source": "Declared in app/engine/scoring.py and the skill scale in the problem statement.",
        },
        {
            "name": "Other skill area level needed for an interview-only Author verdict",
            "raw_value": 2,
            "threshold": 2,
            "verdict": "On a role with no code expectation, ownership level 3 plus one other area at level 2 or above gives Author from the interview.",
            "source": "Declared in app/engine/scoring.py.",
        },
        {
            "name": "Distinctive-term share needed to verify a claim",
            "raw_value": COVERAGE_VERIFIED,
            "threshold": COVERAGE_VERIFIED,
            "verdict": "At or above this share of a claim's distinctive terms, with enough term hits, the claim is verified.",
            "source": "Declared in app/engine/verify.py; README prose is not positive evidence.",
        },
        {
            "name": "Distinctive-term hits needed to verify a claim",
            "raw_value": MIN_TERM_HITS,
            "threshold": MIN_TERM_HITS,
            "verdict": "At least this many distinct terms must occur in source or manifests; one coincidence is not enough.",
            "source": "Declared in app/engine/verify.py.",
        },
        {
            "name": "Distinctive-term share recorded as unclear instead of unmatched",
            "raw_value": 0.35,
            "threshold": 0.35,
            "verdict": "Between this share and the verify share the claim stays unverifiable with the matched lines cited.",
            "source": "Declared in app/engine/verify.py.",
        },
        {
            "name": "Test-count tolerance multiplier",
            "raw_value": TEST_TOLERANCE,
            "threshold": TEST_TOLERANCE,
            "verdict": "A claimed test count is contradicted only when it is above the real count times this multiplier plus the slack.",
            "source": "Declared in app/engine/verify.py; a small counting difference is not treated as fraud.",
        },
        {
            "name": "Test-count tolerance slack",
            "raw_value": TEST_SLACK,
            "threshold": TEST_SLACK,
            "verdict": "Added to the multiplied real test count before a claimed count becomes contradicted.",
            "source": "Declared in app/engine/verify.py.",
        },
        {
            "name": "Indirect job-fit coverage share",
            "raw_value": RUBRIC_PASS,
            "threshold": RUBRIC_PASS,
            "verdict": "An answer not asked about a requirement can credit it at up to level 3 when this share of the requirement terms is stated.",
            "source": "Declared in app/engine/scoring.py; capped at level 3 because it was not asked directly.",
        },
        {
            "name": "Shared-history commit share for ownership probing",
            "raw_value": 0.6,
            "threshold": 0.6,
            "verdict": "Below this candidate commit share on a multi-author history, the ownership question names the shared history explicitly.",
            "source": "Declared in app/engine/probes.py.",
        },
        {
            "name": "Bulk-commit probe threshold",
            "raw_value": "largest commit adds at least 50% of files within 6 commits",
            "threshold": "0.5 file share and at most 6 commits",
            "verdict": "A history this concentrated cannot show the order of work, so the ownership probe asks the candidate.",
            "source": "Declared in app/engine/probes.py and app/engine/verify.py.",
        },
        {
            "name": "Topic probe occurrence threshold",
            "raw_value": 3,
            "threshold": 3,
            "verdict": "A design topic needs at least this many matching source or test lines to become a level-3 probe.",
            "source": "Declared in app/engine/probes.py.",
        },
        {
            "name": "Literal constant probe score threshold",
            "raw_value": 2,
            "threshold": 2,
            "verdict": "A numeric constant must score at least this much (config path, comment, ratio or tuning name) to become a design probe.",
            "source": "Declared in app/engine/probes.py.",
        },
        {
            "name": "Job-description requirement match share",
            "raw_value": 0.34,
            "threshold": 0.34,
            "verdict": "A requirement line must share at least this share of its terms with the repository or role concept to become a job-fit probe.",
            "source": "Declared in app/engine/probes.py.",
        },
        {
            "name": "AI-only early-stop rule",
            "raw_value": "all planned skill areas and every project have graded evidence",
            "threshold": "ownership, understanding, design_reasoning, job_fit (when planned) and one graded ownership answer per project",
            "verdict": "In AI-only mode the system returns no further question once this evidence is complete; copilot mode never stops the interviewer.",
            "source": "Declared in app/copilot.py; uses the same level thresholds as scoring.",
        },
    ]
    for project, repo in project_facts:
        if repo is None:
            continue
        entries.append(
            {
                "name": "Commit authorship share for %s" % project.name,
                "raw_value": 0.0,
                "threshold": 0.5,
                "verdict": "Below 0.5 the history is treated as shared and ownership is probed explicitly.",
                "source": "git log author field on main.",
            }
        )
        entries.append(
            {
                "name": "Largest commit share of files in %s" % project.name,
                "raw_value": round(repo.bulk_ratio(), 2),
                "threshold": "0.5 file share and at most 6 commits",
                "verdict": "At or above 0.5 with at most 6 commits the history cannot show the order of work, so the candidate is asked.",
                "source": "git log --numstat on main.",
            }
        )
        entries.append(
            {
                "name": "Test functions counted in %s" % project.name,
                "raw_value": repo.test_function_count(),
                "threshold": "claimed count",
                "verdict": "Compared with any test count the resume states; a claim above 1.5x plus 3 is contradicted.",
                "source": "Counted from test files on main by language-specific patterns.",
            }
        )
    return entries


def heuristics_for(project_facts: list[tuple[ResumeProject, RepoFacts | None]], candidate_name: str) -> list[dict]:
    entries = _heuristics(project_facts)
    for project, repo in project_facts:
        if repo is None:
            continue
        for entry in entries:
            if entry["name"] == "Commit authorship share for %s" % project.name:
                entry["raw_value"] = round(repo.author_share(candidate_name), 2)
    return entries


def _dedupe(items: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for item in items:
        key = repr(sorted(item.items()))
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def ranking_key(report: dict, candidate: str) -> tuple:
    """Lexicographic, deterministic, and blind to resume length and fluency.

    Lower tuples sort first, so the components are negated where higher is
    better. The candidate id is the final tie-break, ascending, so the same
    reports always produce the same order.
    """
    verdict_rank = {"Author": 2, "Inconclusive": 1, "Not Author": 0}
    projects = report.get("projects", [])
    total = max(1, len(projects))
    authored = sum(1 for project in projects if project.get("verdict") == "Author")
    contradicted = sum(1 for project in projects if project.get("verdict") == "Not Author")
    skills = report.get("skills", {})
    levels = sorted(
        (skills.get(area, {}).get("level") or 0) for area in ("ownership", "understanding", "design_reasoning")
    )
    job_levels = sorted((entry.get("level") or 0) for entry in report.get("job_fit", []))
    return (
        -verdict_rank.get(report.get("verdict"), 0),
        # A share, not a count: a longer resume with more projects must not
        # move a candidate up. Two authored projects out of two is the same
        # as three out of three.
        -round(authored / total, 4),
        -sum(levels),
        -sum(job_levels),
        contradicted,
        candidate,
    )


def ranking_reason(report: dict) -> str:
    skills = report.get("skills", {})
    levels = "/".join(str(skills.get(area, {}).get("level") or "-") for area in ("ownership", "understanding", "design_reasoning"))
    job = [entry.get("level") for entry in report.get("job_fit", []) if entry.get("level")]
    verdict = report.get("verdict", "Inconclusive")
    if verdict == "Not Author":
        return "Contradicted claims outrank the interview: skill levels %s, job fit %s." % (
            levels,
            "/".join(str(level) for level in job) or "-",
        )
    if verdict == "Inconclusive":
        reason = next(
            (project.get("reason") for project in report.get("projects", []) if project.get("reason")),
            "",
        )
        detail = reason or "the evidence does not settle authorship for every project."
        return "Inconclusive: %s Skill levels %s, job fit %s." % (
            detail.rstrip(".") + ".",
            levels,
            "/".join(str(level) for level in job) or "-",
        )
    return "Ownership verified; skill levels %s, job fit %s, no contradicted claim." % (
        levels,
        "/".join(str(level) for level in job) or "-",
    )
