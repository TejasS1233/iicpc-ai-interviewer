"""The interviewer: seven methods, one deterministic engine, no model on the hot path.

Run it as a program (stdin/stdout JSON-lines protocol, which is what Docker
uses) or import `Interviewer` and call it from the harness in class mode.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import traceback

if __package__ in (None, ""):
    # Works both as `python app/copilot.py` and when the harness imports this
    # file by path: the project root must be importable before `app.engine`.
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.engine import (
    ablation,
    certificates,
    conformal,
    counterfactual,
    llm,
    planner,
    report_proof,
    robust_active,
    scoring,
    security,
    verify,
)
from app.engine import active as active_mod
from app.engine import build as build_mod
from app.engine import metrics as metrics_mod
from app.engine import probes as probe_mod
from app.engine import resume as resume_mod
from app.engine.repo import RepoFacts
from app.engine.util import content_terms, normalize_ws, tokens
from app.engine.verify import CONTRADICTED, VERIFIED, code_evidence, commit_evidence
from app.ingest import items as items_mod
from app.ingest import roles
from app.ingest.repository import (
    RepositoryError,
    RepositoryService,
    RepositorySource,
    normalize_repo_url,
    repo_slug,
)

MAX_QUESTIONS = 10
MAX_ITEM_ENTRIES = 4
# AI-only mode may end early for low remaining-question value once this many
# (or fewer) question slots remain and every remaining probe revisits an area
# where the candidate already demonstrated the probe's level or higher.
AI_ONLY_LOW_BUDGET = 2
# At most this many repository identifiers are added to an interviewer-asked
# question's rubric as grounding anchors.
ADHOC_IDENTIFIER_LIMIT = 4
ADHOC_EVIDENCE_LIMIT = 3
BRIDGE_MAX_CHARS = 140
QUESTION_MAX_CHARS = 320
FOLLOW_UP_QUOTE_WORDS = 10
CLOSING_TEXT = "Thanks - those answers give me what I need. I will wrap up here."
# Whole-answer refusals typed into the answer box. Matched against the answer
# with punctuation and case folded, so "I don't know.", "idk" and "same q"
# are not scored as failed attempts; they are recorded as unanswered turns and
# earn no follow-up.
REFUSAL_PHRASES = frozenset(
    {
        "i dont know",
        "i don't know",
        "i do not know",
        "idk",
        "dunno",
        "no idea",
        "not sure",
        "i am not sure",
        "im not sure",
        "same q",
        "same question",
        "same answer",
        "same",
        "irrelevant",
        "skip",
        "pass",
        "no comment",
        "n/a",
        "na",
        "nothing",
        "none",
    }
)


def _is_refusal(answer: str) -> bool:
    cleaned = normalize_ws(str(answer or "").lower())
    cleaned = cleaned.strip(" .?!,;:\"'")
    cleaned = " ".join(cleaned.split())
    if cleaned in REFUSAL_PHRASES:
        return True
    # Short dismissals such as "Irrelevant?!" or "same q!!" collapse to one
    # of the phrases once punctuation is stripped.
    squeezed = cleaned.replace("'", "")
    return squeezed in REFUSAL_PHRASES


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def _cancelled(cancel) -> bool:
    """True when a prefetch cancel flag was set (event, callable or None)."""
    if cancel is None:
        return False
    if callable(cancel):
        try:
            return bool(cancel())
        except Exception:  # noqa: BLE001 - a broken flag means cancel
            return True
    return bool(cancel.is_set())


class Interviewer:
    """Builds the brief, runs the interview, then reports and ranks."""

    def __init__(self) -> None:
        self.mode = "copilot"
        self.resume = None
        self.role = roles.get_role("general")
        self.requirements = []
        self.requirement_source = "deterministic"
        self.builds: dict[str, dict] = {}
        self.build_facts: dict[str, build_mod.BuildFacts] = {}
        self.contexts: list[planner.ProjectContext] = []
        self.facts_by_project: dict[str, RepoFacts] = {}
        self.repos: dict[str, RepoFacts] = {}
        self.verdicts: dict[str, list] = {}
        self.item_verdicts: dict[str, list] = {}
        self.item_probes: list[probe_mod.Probe] = []
        self.jd_probes: list[probe_mod.Probe] = []
        self.standalone_projects: list = []
        self.project_probes: list[probe_mod.Probe] = []
        self.standalone_experiences: list = []
        self.experience_probes: list[probe_mod.Probe] = []
        self.history: dict[str, list] = {}
        self.injections: dict[str, list] = {}
        self.queue: list[probe_mod.Probe] = []
        self.index = 0
        self.skipped_probes: set[tuple[str, str]] = set()
        self.plan_adaptations: list[dict] = []
        self.last_suggested: probe_mod.Probe | None = None
        self.pending: probe_mod.Probe | None = None
        self.turns: list[scoring.TurnRecord] = []
        # Ingestion facts that a reader needs in order to trust the evidence.
        self.ingest: dict[str, dict] = {}
        self.ingest_warnings: list[str] = []
        # (project, key), because two projects can share a probe key.
        self.follow_used: set[tuple[str, str, int]] = set()
        # Dynamically asked follow-up probes, keyed by (project, key), so the
        # second follow-up can cite the same root probe and evidence.
        self.dynamic_probes: dict[tuple[str, str], probe_mod.Probe] = {}
        # Deterministic repository metrics per attached repository, stored on
        # the probes that cite them and reported next to the project verdict.
        self.repo_metrics: dict[str, dict] = {}
        # Per-task counts of model reader use, for the declared heuristics.
        self.model_usage: dict[str, dict] = {}
        # Research methods, each opt-in except the additive proof certificates.
        self.active: active_mod.ActiveSelector | None = None
        self.robust: robust_active.RobustActiveSelector | None = None
        self.counterfactual_count = 0
        self.ablation_fragile = 0
        self.ablation_probes = 0
        self.grounded_statuses: list[str] = []

    def _note_model(self, task: str, status: str) -> None:
        entry = self.model_usage.setdefault(task, {"used": 0, "total": 0, "states": {}})
        entry["total"] += 1
        entry["states"][status] = entry["states"].get(status, 0) + 1
        if not status.startswith("deterministic") and status != "disabled (no model configured)":
            entry["used"] += 1

    # ------------------------------------------------------------------ start
    def start(self, resume, repos, job_description, build_results, mode):
        self.mode = mode
        self.builds = {result["repo"]: result for result in build_results if isinstance(result, dict)}
        # The text and the PDF are two renderings of one document. The text wins
        # when both are readable because the harness checks quote evidence
        # against it; the PDF is the fallback and a disagreement is reported.
        # A page range and an explicit review file let a candidate pick their
        # resume out of a packet and apply a human correction.
        self.resume = resume_mod.parse_with_fallback(
            resume.get("text_path", ""),
            resume.get("pdf_path"),
            review_path=resume.get("review_path") or resume.get("review") or None,
            docx_path=resume.get("docx_path"),
            pages=resume.get("pages"),
        )
        if not self.resume.reviewed and (
            not self.resume.projects or self.resume.confidence < RESUME_STRUCTURE_CONFIDENCE
        ):
            # A4: when the deterministic parser found no project, or found only
            # a low-confidence structure, the local model may read the layout.
            # Every added project and claim is grounded in a verbatim resume
            # line and duplicates of deterministic entries are dropped; a human
            # review is never second-guessed.
            structured = llm.resume_structure(
                self.resume.text,
                self.resume.source,
                names=(self.resume.name,) if self.resume.name else (),
            )
            self._note_model("resume_structure", structured.status)
            if structured.used:
                self.resume = resume_mod.apply_extracted_projects(self.resume, structured.payload)
        self.ingest = {
            "resume": {
                "source": self.resume.source,
                "confidence": self.resume.confidence,
                "warnings": list(self.resume.warnings),
                "needs_confirmation": len(self.resume.needs_confirmation),
                "reviewed": self.resume.reviewed,
            }
        }
        self.ingest_warnings.extend(self.resume.warnings)
        job_text = resume_mod.read_text(job_description["path"])
        # The job description is also untrusted text. Record any text that
        # addresses a model or hides invisible characters, never obey it.
        job_findings = security.scan_text(job_text, "job_description")
        for finding in job_findings:
            self.ingest_warnings.append(
                "prompt-injection text was found in the job description at line %d (%s): %s"
                % (finding.start_line, finding.kind, finding.quote[:80])
            )
        self.requirements = resume_mod.requirement_lines(job_description["path"])
        if not self.requirements:
            # C5: prose job descriptions with no heading or bullets may be
            # read by the local model; each requirement must quote one line.
            prose = llm.paragraph_requirements(job_text)
            self._note_model("paragraph_requirements", prose.status)
            if prose.used:
                self.requirements = [
                    resume_mod.Requirement(
                        text=item["text"],
                        quote=item["quote"],
                        id="r%d" % (index + 1),
                        category=item["category"],
                    )
                    for index, item in enumerate(prose.payload["requirements"])
                ]
                self.requirement_source = (
                    "model (paragraph requirements validated against the job description)"
                )
            else:
                self.requirement_source = "deterministic (the job description has no requirement lines)"
        else:
            # The only start-time extractor on the deterministic path: it may
            # restate requirement lines, never judge an answer. See engine/llm.py.
            refinement = llm.refine(self.requirements, job_text)
            self.requirements = refinement.requirements
            self.requirement_source = refinement.source
        role_text = " ".join([job_text] + [requirement.text for requirement in self.requirements])
        self.role = roles.detect_profile(role_text)
        requirement_terms: set[str] = set()
        for requirement in self.requirements:
            requirement_terms |= content_terms(requirement.text)

        facts_by_name: dict[str, RepoFacts] = {}
        self.facts_by_project: dict[str, RepoFacts] = {}
        handles = _handles(self.resume)
        resume_links = tuple(getattr(self.resume, "links", ()) or ())
        service = RepositoryService(
            cache_dir=_cache_dir(),
            allow_network=os.environ.get("INTERVIEW_ALLOW_NETWORK", "") == "1",
        )
        acquired_by_name: dict[str, dict] = {}
        for repo in repos:
            name = repo["name"]
            source = RepositorySource(
                name=name,
                path=repo.get("path"),
                url=repo.get("url"),
                ref=repo.get("ref") or "auto",
                scope=repo.get("scope"),
                handles=handles,
            )
            try:
                acquired = service.acquire(source)
                facts = RepoFacts.load(
                    name,
                    acquired.path,
                    branch=acquired.branch,
                    scope=acquired.scope,
                    origin_url=acquired.origin_url,
                    candidate_handles=handles,
                )
            except (RepositoryError, RuntimeError, OSError) as error:
                message = "repository %s was skipped during ingestion: %s" % (name, error)
                self.ingest_warnings.append(message)
                if repo.get("url"):
                    self.ingest_warnings.append(_local_copy_hint(name))
                continue
            facts_by_name[name] = facts
            acquired_by_name[name] = acquired.to_dict()
            if acquired.fork:
                self.ingest_warnings.extend(acquired.warnings)
        self.repos = facts_by_name
        self.ingest["repositories"] = acquired_by_name
        # The captured build and run logs are evidence, not just a status field.
        self.build_facts: dict[str, build_mod.BuildFacts] = {}
        for name, result in self.builds.items():
            if name in facts_by_name:
                self.build_facts[name] = build_mod.BuildFacts.from_result(result)

        # One map from project name to its repository, built once and used
        # everywhere. Project names must be unique; duplicates get a suffix.
        seen: set[str] = set()
        entries = []
        self.standalone_projects = []
        self.standalone_experiences = []
        used_repos: set[str] = set()
        if not self.role.code_expected:
            # For a non-code role, every project and experience entry is a
            # first-class project: it is the artifact the candidate can be
            # asked about, and no repository is expected. One repository can
            # still belong to at most one entry.
            for project in list(self.resume.projects) + list(self.resume.experiences):
                original = project.name
                facts, match_note = _match_repo(
                    original,
                    project.url,
                    repos,
                    facts_by_name,
                    project.text(),
                    repo_urls=resume_links,
                    exclude=used_repos,
                )
                if facts is None and project.url:
                    self.ingest_warnings.append(
                        "project %s cites %s, but no supplied repository matched that link or name"
                        % (original, project.url)
                    )
                    self.ingest_warnings.append(_local_copy_hint(original))
                elif match_note:
                    self.ingest_warnings.append(
                        "project %s matched repository %s by %s" % (original, facts.name, match_note)
                    )
                project.repo = facts.name if facts is not None else None
                if facts is not None:
                    used_repos.add(facts.name)
                name = original
                while name.lower() in seen:
                    name = "%s (%s)" % (name, facts.name if facts is not None else "project")
                seen.add(name.lower())
                project.name = name
                if facts is not None:
                    self.facts_by_project[name] = facts
                entries.append(project)
        else:
            # Every project listed in the resume enters the brief and the
            # report, ordered by relevance. A project that matches a supplied
            # repository is verified from it. A project with no matching
            # repository stays in the list with repo null, claims marked
            # unverifiable and an Inconclusive verdict, and is interviewed from
            # its resume claims. Each repository belongs to at most one entry.
            for project in self.resume.projects:
                original = project.name
                facts, match_note = _match_repo(
                    original,
                    project.url,
                    repos,
                    facts_by_name,
                    project.text(),
                    repo_urls=resume_links,
                    exclude=used_repos,
                )
                if facts is None:
                    if project.url:
                        suffix = " (%s)" % match_note if match_note else ""
                        self.ingest_warnings.append(
                            "project %s cites %s, but no supplied repository matched that link or name%s"
                            % (original, project.url, suffix)
                        )
                        self.ingest_warnings.append(_local_copy_hint(original))
                    elif match_note:
                        self.ingest_warnings.append("project %s was kept resume-only: %s" % (original, match_note))
                    project.repo = None
                    name = original
                    while name.lower() in seen:
                        name = "%s (project)" % name
                    seen.add(name.lower())
                    project.name = name
                    self.standalone_projects.append(project)
                    entries.append(project)
                else:
                    if match_note:
                        self.ingest_warnings.append(
                            "project %s matched repository %s by %s" % (original, facts.name, match_note)
                        )
                    project.repo = facts.name
                    name = original
                    while name.lower() in seen:
                        name = "%s (%s)" % (name, facts.name)
                    seen.add(name.lower())
                    project.name = name
                    self.facts_by_project[name] = facts
                    used_repos.add(facts.name)
                    entries.append(project)
            for experience in self.resume.experiences:
                original = experience.name
                facts, match_note = _match_repo(
                    original,
                    experience.url,
                    repos,
                    facts_by_name,
                    experience.text(),
                    repo_urls=resume_links,
                    exclude=used_repos,
                )
                if facts is not None:
                    self.ingest_warnings.append(
                        "experience %s matched repository %s by %s"
                        % (original, facts.name, match_note)
                    )
                    experience.repo = facts.name
                    name = original
                    while name.lower() in seen:
                        name = "%s (%s)" % (name, facts.name)
                    seen.add(name.lower())
                    experience.name = name
                    self.facts_by_project[name] = facts
                    used_repos.add(facts.name)
                    entries.append(experience)
                else:
                    if experience.url:
                        suffix = " (%s)" % match_note if match_note else ""
                        self.ingest_warnings.append(
                            "experience %s cites %s, but no supplied repository matched that link or name%s"
                            % (original, experience.url, suffix)
                        )
                        self.ingest_warnings.append(_local_copy_hint(original))
                    elif match_note:
                        self.ingest_warnings.append(
                            "experience %s matched repository %s but was kept resume-only (%s)"
                            % (original, facts.name if facts is not None else "", match_note)
                        )
                    experience.repo = None
                    name = original
                    while name.lower() in seen:
                        name = "%s (experience)" % name
                    seen.add(name.lower())
                    experience.name = name
                    self.standalone_experiences.append(experience)

        ordered = sorted(
            entries,
            key=lambda project: (-len(content_terms(project.text()) & requirement_terms), project.order),
        )

        self.contexts = []
        for project in ordered:
            facts = self.facts_by_project.get(project.name)
            if facts is not None:
                probes = probe_mod.build_probes(
                    facts, project, self.requirements, self.resume.name, self.role
                )
                if counterfactual.enabled():
                    # Mutation-grounded counterfactual probes go ahead of the
                    # template "why" probes, so the planner's why slot asks a
                    # question the repository's own tests supplied the answer
                    # key for.
                    synthesized = counterfactual.build_counterfactual_probes(
                        facts, project.name, max_probes=2
                    )
                    if synthesized:
                        probes = synthesized + probes
                        self.counterfactual_count += len(synthesized)
            else:
                # A project with no attached repository can still be
                # interviewed from its resume claims. For a code role the
                # verdict stays Inconclusive, because authorship is never
                # inferred from the resume or the interview alone.
                probes = probe_mod.build_claim_probes(
                    project, self.requirements, self.role, self.resume.name
                )
            build = self.build_facts.get(facts.name) if facts is not None and facts.name else None
            verdicts = verify.verify_project(facts, project, self.resume.name, build)
            if facts is not None:
                self.repo_metrics[facts.name] = metrics_mod.repo_metrics(facts)
                # Claims the code cannot confirm become explicit ownership
                # probes, so the plan is driven by the candidate's own claims.
                unverified = probe_mod.build_unverified_probes(project, verdicts, self.role)
                if unverified:
                    probes = probes + unverified
            if _flag(ablation.ENV_FLAG) and facts is not None:
                # Evidence-necessity ablation: every cited item is removed in
                # memory and the claim checks are re-run. Fragile verdicts
                # become targeted probes in this project's probe list.
                for verdict in verdicts:
                    verdict.ablation = ablation.analyze_verdict(facts, verdict, self.resume.name, build)
                    if verdict.ablation.get("fragile"):
                        self.ablation_fragile += 1
                synthesized_ablation = ablation.build_ablation_probes(project, verdicts, facts, limit=2)
                if synthesized_ablation:
                    probes = probes + synthesized_ablation
                    self.ablation_probes += len(synthesized_ablation)
            self.contexts.append(planner.ProjectContext(project=project, repo=facts, probes=probes))
            self.verdicts[project.name] = verdicts
            self.history[project.name] = verify.history_checks(facts, self.resume.name) if facts else []
            self.injections[project.name] = security.scan(facts) if facts is not None else []

        # One cross-project probe when two repositories share a dependency or
        # a language. It is appended to the primary project and fills a spare
        # budget slot after the core narrative.
        if len(self.contexts) > 1:
            primary = self.contexts[0]
            secondary = self.contexts[1]
            primary_repo = self.facts_by_project.get(primary.project.name)
            secondary_repo = self.facts_by_project.get(secondary.project.name)
            if primary_repo is not None and secondary_repo is not None:
                cross = probe_mod.build_cross_project_probe(
                    primary_repo, primary.project, secondary_repo, secondary.project
                )
                if cross is not None:
                    primary.probes.append(cross)

        # Non-project resume items (certifications, publications, education,
        # activities, languages, coursework) are tiered and become resume-only
        # probes. They never become project reports: a repository cannot
        # confirm a credential, and an unanswered credential must not block an
        # Author verdict for real project work.
        self.item_probes = []
        self.item_verdicts = {}
        ranked_items = []
        for item in self.resume.items:
            overlap = len(content_terms(item.text()) & requirement_terms)
            weight = items_mod.TIER_WEIGHT.get(item.tier, 1.0) + min(overlap, 4) * 0.5
            ranked_items.append((-weight, item.order, overlap, item))
        ranked_items.sort(key=lambda row: (row[0], row[1]))
        if self.contexts:
            chosen = [
                row for row in ranked_items if row[3].tier <= 2 or row[2] >= 1
            ][:MAX_ITEM_ENTRIES]
        else:
            chosen = ranked_items[:MAX_ITEM_ENTRIES]
        for _weight, _order, _overlap, item in chosen:
            self.item_probes.extend(
                probe_mod.build_item_probes(item, self.requirements, self.role, self.resume.name)
            )
            self.item_verdicts[item.name] = verify.verify_project(None, item, self.resume.name)

        # Unlinked projects are contexts too, so their resume-only probes are
        # already in the plan. Experiences without a matched repository and
        # credential items fill spare slots behind the project questions.
        self.project_probes = []
        self.experience_probes = []
        for experience in self.standalone_experiences:
            self.experience_probes.extend(
                probe_mod.build_claim_probes(
                    experience, self.requirements, self.role, self.resume.name
                )
            )
        extras = self.experience_probes + self.item_probes
        self.jd_probes = probe_mod.build_jd_probes(self.requirements, self.role)
        self.queue = planner.order_questions(self.contexts, extras=extras, jd=self.jd_probes)
        self.index = 0
        project_names = [context.project.name for context in self.contexts]
        self.robust = (
            robust_active.RobustActiveSelector(self.queue, project_names)
            if _flag(robust_active.ENV_FLAG)
            else None
        )
        self.active = (
            active_mod.ActiveSelector(self.queue, project_names)
            if _flag("INTERVIEW_ACTIVE") and self.robust is None
            else None
        )

        brief_projects = [self._brief_project(context) for context in self.contexts]
        plan = planner.plan_for_brief(self.contexts, extras=extras, verdicts=self.verdicts, jd=self.jd_probes)
        total_claims = sum(len(verdicts) for verdicts in self.verdicts.values())
        contradicted = sum(
            1 for verdicts in self.verdicts.values() for verdict in verdicts if verdict.status == CONTRADICTED
        )
        verified = sum(
            1 for verdicts in self.verdicts.values() for verdict in verdicts if verdict.status == VERIFIED
        )
        items = list(self.resume.items)
        tier1 = sum(1 for item in items if item.tier == 1)
        tier2 = sum(1 for item in items if item.tier == 2)
        resume_note = ""
        if self.standalone_projects:
            count = len(self.standalone_projects)
            claims = sum(len(project.claims) for project in self.standalone_projects)
            resume_note += (
                " %d project entr%s parsed without a linked repository (%d claim(s)); they stay in the "
                "project list with repo null, claims unverifiable and an Inconclusive project verdict, and "
                "are interviewed from their resume claims."
                % (count, "y" if count == 1 else "ies", claims)
            )
        if self.standalone_experiences:
            experience_claims = sum(len(experience.claims) for experience in self.standalone_experiences)
            count = len(self.standalone_experiences)
            resume_note += (
                " %d experience entr%s parsed without a linked repository (%d claim(s)); those claims "
                "stay unverifiable and their probes fill spare question slots."
                % (count, "y" if count == 1 else "ies", experience_claims)
            )
        summary = (
            "Interviewing %s for %s (%s). %d project(s), %d claim(s): %d verified, %d contradicted, "
            "%d unverifiable. %d resume item(s) parsed (%d tier 1, %d tier 2); credentials and "
            "publications are never treated as contradictions. %d question(s) planned across %d area(s). "
            "%d job-description question(s) are in the pool. "
            "Every score in the report is scored from rubric coverage, not from how polished an answer "
            "sounds. %s%s"
            % (
                self.resume.name or "the candidate",
                _job_title(job_description["path"]),
                self.role.title,
                len(brief_projects),
                total_claims,
                verified,
                contradicted,
                total_claims - verified - contradicted,
                len(items),
                tier1,
                tier2,
                len(self.queue),
                len({step["area"] for step in plan}),
                len(self.jd_probes),
                _requirement_note(len(self.requirements), self.requirement_source),
                resume_note,
            )
        )
        experience_summaries = [
            _experience_summary(
                experience,
                repo=experience.repo,
            )
            for experience in self.resume.experiences
        ]
        project_summaries = [
            _resume_project_summary(project, repo=project.repo)
            for project in self.resume.projects
        ]
        return {
            "summary": _one_line(summary),
            "projects": brief_projects,
            "plan": plan,
            "resume_projects": project_summaries,
            "resume_items": [items_mod.item_summary(item) for item in items],
            "resume_experiences": experience_summaries,
            "role": roles.role_payload(self.role),
            "ingestion": {
                "resume": self.ingest["resume"],
                "repositories": self.ingest.get("repositories", {}),
                "warnings": self.ingest_warnings,
            },
            "methods": self._methods_summary(),
        }

    def _methods_summary(self) -> dict:
        gate = conformal.load_gate() if _flag("INTERVIEW_GROUNDED_READER") else None
        levels = conformal.load_level_calibration() if _flag("INTERVIEW_GROUNDED_READER") else None
        live = llm.model_identity()
        live_prompt = llm.prompt_hash("judge_answer_options")
        warnings: list[str] = []
        if gate is not None:
            warnings.extend(conformal.provenance_mismatches(gate, live["model"], live["quant"], live_prompt))
        if levels is not None:
            warnings.extend(conformal.provenance_mismatches(levels, live["model"], live["quant"], live_prompt))
        warnings = list(dict.fromkeys(warnings))
        selector = self.robust or self.active
        if self.robust is not None:
            selection_method = robust_active.METHOD
        elif self.active is not None:
            selection_method = "expected_information_gain"
        else:
            selection_method = "fixed_script"
        return {
            "pcv": True,
            "certificates": "proof-carrying verification for every claim verdict, project verdict, overall verdict and ranking order",
            "counterfactual": {
                "enabled": counterfactual.enabled(),
                "probes": self.counterfactual_count,
            },
            "ablation": {
                "enabled": _flag(ablation.ENV_FLAG),
                "fragile_verdicts": self.ablation_fragile,
                "probes": self.ablation_probes,
            },
            "report_proof": {
                "enabled": True,
                "method": "whole-report proof chain with offline verifier",
            },
            "active_selection": {
                "enabled": selector is not None,
                "method": selection_method,
                "cost_aware": self.robust is not None,
            },
            "repository_metrics": {
                "method": "deterministic commit shape, rework, bus factor, tests, smells, dependencies and hygiene from git on the read branch",
                "repos": sorted(self.repo_metrics),
            },
            "grounded_reader": {
                "enabled": _flag("INTERVIEW_GROUNDED_READER"),
                "gate": gate.to_dict() if gate is not None else None,
                "level_calibration": levels.to_dict() if levels is not None else None,
                "statuses": list(self.grounded_statuses),
                "live": {
                    "model": live["model"],
                    "quant": live["quant"],
                    "prompt_task": "judge_answer_options",
                    "prompt_hash": live_prompt,
                },
                "warnings": warnings,
            },
        }

    # ---------------------------------------------------------------- suggest
    def _advance_skipped(self) -> None:
        while self.index < len(self.queue):
            probe = self.queue[self.index]
            if (probe.project, probe.key) in self.skipped_probes:
                self.index += 1
                continue
            break

    def _evidence_sufficient(self) -> bool:
        """Whether AI-only mode has enough graded evidence to end the interview.

        Every planned skill area has a graded answer, job fit was touched when
        it is planned, and every project has at least one graded answer and a
        graded ownership answer when an ownership probe was planned for it.
        A vague or partial last answer in a key area with a follow-up still
        available and question budget remaining never counts as enough. Same
        conversation in copilot mode never stops the interviewer.
        """
        if self.mode != "ai_only" or not self.contexts or not self.turns:
            return False
        graded = [turn for turn in self.turns if turn.level is not None]
        if not graded:
            return False
        planned_areas = {probe.area for probe in self.queue}
        graded_areas = {turn.area for turn in graded}
        for area in ("ownership", "understanding", "design_reasoning"):
            if area in planned_areas and area not in graded_areas:
                return False
        if "job_fit" in planned_areas and "job_fit" not in graded_areas:
            return False
        for context in self.contexts:
            name = context.project.name
            if not any(turn.project == name for turn in graded):
                return False
            if any(probe.project == name and probe.area == "ownership" for probe in self.queue):
                if not any(turn.project == name and turn.area == "ownership" for turn in graded):
                    return False
        last = self.turns[-1]
        if len(self.turns) < MAX_QUESTIONS:
            weak_outcome = getattr(last, "outcome", "") in ("below", "partial", "unanswered")
            key_area = getattr(last, "area", "") in (
                "ownership",
                "understanding",
                "design_reasoning",
            )
            follow_possible = bool(getattr(last, "follow_up", None)) and not str(
                getattr(last, "probe_key", "")
            ).endswith("_follow2")
            if weak_outcome and key_area and follow_possible:
                return False
        return True

    def _value_aware_stop(self) -> bool:
        """True when low remaining budget only has probes for already-met areas."""
        remaining_slots = MAX_QUESTIONS - len(self.turns)
        if remaining_slots > AI_ONLY_LOW_BUDGET or remaining_slots < 0:
            return False
        remaining = [
            probe
            for probe in self._remaining_probes()
            if (probe.project, probe.key) not in self.skipped_probes
        ]
        if not remaining:
            return False
        demonstrated: dict[str, int] = {}
        for turn in self.turns:
            if turn.level is not None:
                demonstrated[turn.area] = max(demonstrated.get(turn.area, 0), turn.level)
        return all(demonstrated.get(probe.area, 0) >= probe.level for probe in remaining)

    def _ai_only_stop_reason(self) -> str | None:
        """Deterministic AI-only stop reason, including value-aware wording."""
        if self.mode != "ai_only" or not self._evidence_sufficient():
            return None
        if self._value_aware_stop():
            remaining_slots = max(0, MAX_QUESTIONS - len(self.turns))
            remaining = [
                probe
                for probe in self._remaining_probes()
                if (probe.project, probe.key) not in self.skipped_probes
            ]
            return (
                "AI-only stop: every planned skill area and every project have graded evidence, "
                "and with %d question slot(s) left the %d remaining probe(s) only revisit areas "
                "already at or above their level, so no further question adds value."
                % (remaining_slots, len(remaining))
            )
        return (
            "AI-only stop: every planned skill area and every project have graded evidence, "
            "so no further question is needed."
        )

    def _bridge_text(self) -> str | None:
        """A short unscored acknowledgement of the previous answer, or None."""
        if not self.turns:
            return None
        outcome = getattr(self.turns[-1], "outcome", "")
        if outcome == "met":
            text = "Thanks - that gives me a clear picture."
        elif outcome == "partial":
            text = "Thanks - let us dig a little deeper into that."
        elif outcome == "unanswered":
            text = "No problem - let us move on to the next question."
        elif outcome == "below":
            text = "No problem - let us take a different angle on that."
        else:
            text = "Thanks - let us keep going."
        return text[:BRIDGE_MAX_CHARS]

    def _decorate_suggestion(self, reply: dict, terminal: bool = False) -> dict:
        """Add the additive bridge acknowledgement and, at the end, closing."""
        bridge = self._bridge_text()
        if bridge:
            reply["bridge"] = bridge
        if terminal:
            reply["closing"] = CLOSING_TEXT
        return reply

    def suggest(self):
        selector = self.robust or self.active
        if selector is not None:
            if len(self.turns) >= MAX_QUESTIONS:
                return self._decorate_suggestion(
                    {
                        "question": None,
                        "reason": "The plan is covered: every planned area for this candidate has been asked.",
                    },
                    terminal=True,
                )
            probe = self._adaptive_probe()
            if probe is None:
                stop_reason = self._ai_only_stop_reason()
                if stop_reason is not None:
                    return self._decorate_suggestion(
                        {"question": None, "reason": stop_reason}, terminal=True
                    )
                probe = selector.choose()
            if probe is None:
                if (
                    self.robust is not None
                    and self.robust.stopped
                    and self.robust.stop_reason not in ("", "no_probes")
                ):
                    return self._decorate_suggestion(
                        {
                            "question": None,
                            "reason": "Stopped early by the cost-aware planner: %s."
                            % self.robust.stop_reason,
                        },
                        terminal=True,
                    )
                return self._decorate_suggestion(
                    {
                        "question": None,
                        "reason": "The plan is covered: every planned area for this candidate has been asked.",
                    },
                    terminal=True,
                )
            self.last_suggested = probe
            return self._decorate_suggestion(probe.to_suggestion())
        self._advance_skipped()
        if len(self.turns) >= MAX_QUESTIONS:
            return self._decorate_suggestion(
                {
                    "question": None,
                    "reason": "The plan is covered: every planned area for this candidate has been asked.",
                },
                terminal=True,
            )
        if self.index >= len(self.queue):
            return self._decorate_suggestion(
                {
                    "question": None,
                    "reason": "The plan is covered: every planned area for this candidate has been asked.",
                },
                terminal=True,
            )
        probe = self._adaptive_probe()
        if probe is None:
            stop_reason = self._ai_only_stop_reason()
            if stop_reason is not None:
                return self._decorate_suggestion(
                    {"question": None, "reason": stop_reason}, terminal=True
                )
            probe = self.queue[self.index]
            self.index += 1
        self.last_suggested = probe
        return self._decorate_suggestion(probe.to_suggestion())

    def _step_down_question(self, probe: probe_mod.Probe) -> str:
        """A concrete simpler question for a candidate who said they do not know."""
        project = probe.project or "this project"
        for item in probe.evidence:
            if item.get("type") == "code" and item.get("path"):
                path = item["path"]
                if probe.area == "ownership":
                    return (
                        "Let's start smaller: in %s, which part of %s did you write yourself?"
                        % (path, project)
                    )
                if probe.area == "design_reasoning":
                    return (
                        "Let's start smaller: in %s, what is one choice you made, and what was "
                        "the simpler option?" % path
                    )
                return (
                    "Let's start smaller: what does %s in %s do at a high level?" % (path, project)
                )
            if item.get("type") == "commit":
                return (
                    "Let's start smaller: what did the latest change in %s alter, and why?" % project
                )
        if probe.area == "ownership":
            return "Let's start smaller: what is one specific part of %s that you wrote yourself?" % project
        if probe.area == "design_reasoning":
            return (
                "Let's start smaller: what is one choice you made in %s, and what was the simpler option?"
                % project
            )
        if probe.area == "job_fit":
            return "Let's start smaller: name one thing you built that is closest to this requirement."
        return "Let's start smaller: what is one thing %s does?" % project

    def clarify(self, kind: str) -> dict:
        """Rephrase the open question or step down without recording a turn."""
        normalized = str(kind or "").strip().lower()
        if normalized not in ("rephrase", "dont_know"):
            raise ValueError("kind must be rephrase or dont_know")
        probe = self.pending or self.last_suggested
        if probe is None or not getattr(probe, "question", ""):
            raise ValueError("no open question")
        if normalized == "rephrase":
            focus = {
                "ownership": "what you personally built and decided",
                "understanding": "what the main pieces do and how they fit together",
                "design_reasoning": "the choice you made and the alternative you rejected",
                "job_fit": "one real example from your own work",
            }.get(probe.area, "one concrete example from your own work")
            project = probe.project or "this project"
            text = (
                "Sure - let me put that another way. Focus on %s in %s and answer in your own words."
                % (focus, project)
            )
            return {"kind": "rephrase", "text": text, "question": probe.question}
        root_key = str(probe.key or "question")
        for suffix in ("_follow2", "_follow", "_step"):
            if root_key.endswith(suffix):
                root_key = root_key[: -len(suffix)]
        new_key = root_key + "_step"
        level = max(1, int(probe.level or 1) - 1)
        question = self._step_down_question(probe)
        simpler = probe_mod.Probe(
            key=new_key,
            area=probe.area,
            level=level,
            project=probe.project,
            question=question,
            reason=(
                "Step-down question: the candidate said they did not know, so the same area "
                "is asked one level lower at level %d." % level
            ),
            evidence=tuple(probe.evidence),
            rubric=tuple(probe.rubric),
            follow_up=probe.follow_up,
            tags=tuple(probe.tags) + (() if "step_down" in probe.tags else ("step_down",)),
            metrics=dict(probe.metrics),
        )
        self.pending = simpler
        self.dynamic_probes[(simpler.project, simpler.key)] = simpler
        return {"kind": "dont_know", "text": "No problem — let's start smaller.", "question": question}

    def _root_probe(self, project: str, key: str) -> probe_mod.Probe | None:
        """The planned probe behind a key, following any _follow suffix."""
        root_key = key
        if root_key.endswith("_follow2"):
            root_key = root_key[: -len("_follow2")]
        elif root_key.endswith("_follow"):
            root_key = root_key[: -len("_follow")]
        found = _find_probe(self.queue, root_key, project)
        if found is not None:
            return found
        return self.dynamic_probes.get((project, root_key))

    def _follow_up_result(self, root, turn, asked, cancel=None):
        """The validated follow-up reader call shared by `suggest` and `prefetch`."""
        repo = self.facts_by_project.get(root.project)
        depth = 1 if turn.probe_key.endswith("_follow") else 0
        identifiers = []
        if repo is not None:
            # Keep the project name first, then rank code identifiers by how
            # close they are to the missing concept, the question and the answer.
            # The capped prompt list must not drop the most useful anchors.
            identifiers = _ranked_identifiers(
                repo,
                root.project or "",
                root.question if depth == 0 else turn.question,
                turn.answer,
                turn.missing,
                root.rubric,
            )
        return llm.follow_up(
            question=root.question if depth == 0 else turn.question,
            answer=turn.answer,
            missing=turn.missing,
            rubric=root.rubric,
            identifiers=identifiers,
            asked=asked,
            cancel=cancel,
        )

    def _contradicted_projects(self) -> set[str]:
        return {
            name
            for name, verdicts in self.verdicts.items()
            if any(getattr(v, "status", "") == CONTRADICTED for v in verdicts)
        }

    def _remaining_probes(self) -> list[probe_mod.Probe]:
        def skipped(probe) -> bool:
            return (probe.project, probe.key) in self.skipped_probes

        if self.robust is not None:
            return [p for p in self.queue if (p.project, p.key) not in self.robust.used and not skipped(p)]
        if self.active is not None:
            return [p for p in self.queue if (p.project, p.key) not in self.active.used and not skipped(p)]
        return [p for p in self.queue[self.index :] if not skipped(p)]

    def _planner_allows_follow_up(
        self,
        last_turn,
        turns_taken: int | None = None,
        extra_visited_projects: set[str] | None = None,
        extra_visited_areas: set[str] | None = None,
        extra_follow_ups: int = 0,
        extra_jd: int = 0,
    ) -> bool:
        project_names = [ctx.project.name for ctx in self.contexts]
        visited_projects = {turn.project for turn in self.turns if turn.project}
        visited_areas = {turn.area for turn in self.turns if turn.area}
        if extra_visited_projects:
            visited_projects |= extra_visited_projects
        if extra_visited_areas:
            visited_areas |= extra_visited_areas
        follow_ups_taken = (
            sum(1 for turn in self.turns if "_follow" in (getattr(turn, "probe_key", "") or ""))
            + extra_follow_ups
        )
        jd_asked = (
            sum(1 for turn in self.turns if (getattr(turn, "probe_key", "") or "").startswith("jd_"))
            + extra_jd
        )
        return planner.should_follow_up(
            last_turn,
            turns_taken=len(self.turns) if turns_taken is None else turns_taken,
            remaining_probes=self._remaining_probes(),
            project_names=project_names,
            visited_projects=visited_projects,
            visited_areas=visited_areas,
            contradicted_projects=self._contradicted_projects(),
            max_questions=MAX_QUESTIONS,
            follow_ups_taken=follow_ups_taken,
            jd_asked=jd_asked,
        )

    def _narrowed_rubric(self, root: probe_mod.Probe, last_turn) -> tuple[tuple[str, ...], ...]:
        """When a partial answer hit some rubric points, narrow follow-up grading to the gaps."""
        if getattr(last_turn, "outcome", "") != "partial" or not last_turn.missing:
            return root.rubric
        missing_set = set(last_turn.missing)
        narrowed = tuple(group for group in root.rubric if group and group[0] in missing_set)
        if 1 <= len(narrowed) < len(root.rubric):
            return narrowed
        return root.rubric

    @staticmethod
    def _clamp_question(text: str) -> str:
        cleaned = normalize_ws(text)
        if len(cleaned) > QUESTION_MAX_CHARS:
            cleaned = cleaned[: QUESTION_MAX_CHARS - 1].rstrip()
            if cleaned and cleaned[-1] not in "?.!":
                cleaned = cleaned.rstrip(",;:") + "?"
        if cleaned and cleaned[-1] not in "?.!":
            cleaned += "?"
        return cleaned

    def _step_down_references(self, root: probe_mod.Probe, last_turn) -> list[tuple[str, str]]:
        """Real answer identifiers and code anchors for a deterministic follow-up."""
        repo = getattr(self, "facts_by_project", {}).get(root.project)
        index = repo.code_index() if repo is not None else None
        refs: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()

        def add(path: str, symbol: str = "") -> None:
            clean_path = normalize_ws(path or "")
            clean_symbol = normalize_ws(symbol or "")
            if not clean_path and not clean_symbol:
                return
            key = (clean_path, clean_symbol)
            if key not in seen:
                seen.add(key)
                refs.append(key)

        def symbol_for(path: str, start: int | None = None) -> str:
            if index is None:
                return ""
            symbols = [item for item in index.symbols if item.path == path and item.name]
            if not symbols:
                primary = index.primary_symbol(path)
                return primary.name if primary is not None else ""
            anchor = int(start or 1)
            symbols.sort(key=lambda item: (abs(item.line - anchor), item.line, item.name))
            return symbols[0].name

        for name in getattr(last_turn, "specifics", ()) or ():
            name = str(name or "")
            if not name:
                continue
            path = ""
            if index is not None:
                found = index.identifiers.get(name.lower())
                if found:
                    path = found[0]
            if path:
                add(path, name)
            else:
                add("", name)
        for item in root.evidence or ():
            if item.get("type") == "code" and item.get("path"):
                path = item["path"]
                start = item.get("start_line")
                add(path, symbol_for(path, start if isinstance(start, int) else None))
        if repo is not None:
            terms = set(content_terms(getattr(last_turn, "answer", "") or "")) | set(
                content_terms(root.question or "")
            )
            for path, start, _end in repo.find_term_lines(terms, limit=2):
                symbol = symbol_for(path, start)
                add(path, symbol)
            if not refs:
                source = sorted(repo.source_files, key=lambda item: item.path)
                if source:
                    path = source[0].path
                    add(path, symbol_for(path))
        return refs

    def _step_down_fallback(self, root: probe_mod.Probe, last_turn, depth: int) -> str:
        """Concrete deterministic follow-up when a model follow-up is unused or rejected.

        The question always quotes the candidate's own answer when there is one,
        names real answer identifiers or code anchors when the repository supplies
        them, and never repeats a question already asked in this conversation.
        """
        words = normalize_ws(getattr(last_turn, "answer", "") or "").split()
        quote = " ".join(words[:FOLLOW_UP_QUOTE_WORDS])
        quote_prefix = 'You said: "%s". ' % quote if quote else ""
        project = root.project or "the project"
        refs = self._step_down_references(root, last_turn)
        candidates: list[str] = []

        def add(text: str) -> None:
            if text:
                candidates.append(text)

        if "jd" in root.tags:
            if quote:
                add(
                    quote_prefix
                    + "Can you give one concrete example from your own work that shows that?"
                )
            add(
                getattr(last_turn, "follow_up", None)
                or root.follow_up
                or "Can you give one concrete example from your own work that shows that?"
            )
            add("What is one concrete example from your own work that shows that?")
        elif depth:
            for path, symbol in refs:
                if path and symbol:
                    add(
                        quote_prefix
                        + "In %s, what does %s do that shows that?" % (path, symbol)
                    )
                    add(
                        quote_prefix
                        + "In %s, how does %s connect to that?" % (path, symbol)
                    )
                elif path:
                    add(
                        quote_prefix
                        + "In %s, which function or block shows that?" % path
                    )
                elif symbol:
                    add(
                        quote_prefix
                        + "How does %s in %s show that?" % (symbol, project)
                    )
            # Only ask for a function or block when the project actually has
            # a linked repository; a resume-only project has no files to name.
            if refs and quote:
                add(quote_prefix + "Which function or block in %s shows that?" % project)
            elif refs:
                add("Which function or block in %s shows that?" % project)
            elif quote:
                add(quote_prefix + "What is one concrete detail from your own work that shows that?")
            else:
                add("What is one concrete detail from your own work that shows that?")
        elif getattr(last_turn, "outcome", "") == "below" and root.level >= 3:
            for path, symbol in refs:
                if path and symbol:
                    add(
                        quote_prefix
                        + "Start smaller: in %s, what does %s do before that decision matters?"
                        % (path, symbol)
                    )
                elif path:
                    add(
                        quote_prefix
                        + "Start smaller: in %s, what does the code do first?" % path
                    )
                elif symbol:
                    add(
                        quote_prefix
                        + "Start smaller: what does %s in %s do first?" % (symbol, project)
                    )
            if quote:
                add(
                    quote_prefix
                    + "Start smaller: what is one step you took first in %s?" % project
                )
            else:
                add("Start smaller: what is one step you took first in %s?" % project)
        else:
            for path, symbol in refs:
                if path and symbol:
                    add(
                        quote_prefix
                        + "In %s, how does %s handle that?" % (path, symbol)
                    )
                    add(
                        quote_prefix
                        + "In %s, what does %s do step by step?" % (path, symbol)
                    )
                elif path:
                    add(
                        quote_prefix
                        + "In %s, which function or block shows how that works?" % path
                    )
                elif symbol:
                    add(
                        quote_prefix
                        + "How does %s in %s show that?" % (symbol, project)
                    )
            if quote:
                add(
                    quote_prefix
                    + "What is one concrete detail from your own work that shows that?"
                )
            else:
                add("What is one concrete detail from your own work that shows that?")
        add(
            getattr(last_turn, "follow_up", None)
            or root.follow_up
            or "Can you point to one concrete example in %s?" % project
        )

        asked = {
            normalize_ws(getattr(turn, "question", "") or "").lower()
            for turn in self.turns
            if getattr(turn, "question", None)
        }
        for candidate in candidates:
            question = self._clamp_question(candidate)
            if question and question.lower() not in asked:
                return question
        base = self._clamp_question(candidates[0] if candidates else "Can you give one concrete example?")
        stem = base.rstrip("?.! ")
        for suffix in (
            " Can you be specific about one detail?",
            " What is one concrete detail you remember?",
            " Which single example best shows that?",
        ):
            question = self._clamp_question(stem + "." + suffix)
            if question.lower() not in asked:
                return question
        return base

    def _adaptive_probe(self) -> probe_mod.Probe | None:
        """Ask a structured follow-up only when the unified planner allocates a turn."""
        if not self.turns:
            return None
        last = self.turns[-1]
        if not self._planner_allows_follow_up(last):
            return None
        depth = 1 if last.probe_key.endswith("_follow") else 0
        root = self._root_probe(last.project, last.probe_key)
        if root is None:
            return None
        ident = (root.project, root.key, depth)
        if ident in self.follow_used:
            return None
        self.follow_used.add(ident)
        result = self._follow_up_result(root, last, [turn.question for turn in self.turns])
        self._note_model("follow_up", result.status)
        if result.used:
            question = result.payload["question"]
            prefix = "Second follow-up" if depth else "Follow-up"
            reason = "%s: %s" % (prefix, result.payload["reason"])
        elif depth:
            question = self._step_down_fallback(root, last, depth)
            reason = "Second follow-up: the previous answer still did not reach the level this question asks for."
        else:
            question = self._step_down_fallback(root, last, depth)
            reason = "Follow-up: the previous answer did not reach the level this question asks for."
        key = root.key + ("_follow" if depth == 0 else "_follow2")
        next_static = None
        has_repo = bool(root.project and self.facts_by_project.get(root.project) is not None)
        if depth == 0:
            if "jd" in root.tags:
                next_static = "Can you give one concrete example from your own work that shows that?"
            elif has_repo:
                next_static = (
                    "Can you point to one file, function or commit in %s that shows that?" % root.project
                )
            else:
                # No repository is linked, so asking for a file or commit
                # would have no true answer; ask for a concrete detail instead.
                next_static = "What is one concrete detail from your own work that shows that?"
            if normalize_ws(next_static).lower() in {normalize_ws(turn.question).lower() for turn in self.turns}:
                next_static = (
                    "What concrete change in the code came from that work?"
                    if has_repo
                    else "What is one concrete example from your own work that shows that?"
                )
        follow_probe = probe_mod.Probe(
            key=key,
            area=root.area,
            level=root.level if getattr(last, "outcome", "") != "below" else max(1, root.level - 1),
            project=root.project,
            question=question,
            reason=reason,
            evidence=root.evidence,
            rubric=self._narrowed_rubric(root, last),
            follow_up=next_static,
            tags=root.tags + ("follow_up",),
            metrics=root.metrics,
        )
        self.dynamic_probes[(root.project, key)] = follow_probe
        return follow_probe

    def prefetch(self, answer, cancel=None) -> dict:
        """Warm the reader cache for a likely answer without changing state.

        The UI calls this while the candidate types. It runs the same validated
        reader calls as `record` and (if the answer would stay below the probe
        level) `suggest`, but it adds no turn, no model-use count and no planner
        change. A later `record` or `suggest` with the same text reads the
        cache. If the typed text changes before submit, the caller sets
        `cancel` and the running model call stops.
        """
        answer_text = str(answer or "")
        probe = self.pending or self.last_suggested
        if _cancelled(cancel):
            return {"prefetched": False, "reason": "cancelled"}
        if not answer_text.strip():
            return {"prefetched": False, "reason": "empty answer"}
        if probe is None:
            return {"prefetched": False, "reason": "no pending question"}
        turns = list(self.turns)
        repo = self.facts_by_project.get(probe.project)
        result, _reader_status = self._judge_answer(probe, answer_text, cancel=cancel)
        if _cancelled(cancel):
            return {"prefetched": False, "reason": "cancelled"}
        if result.status.startswith("disabled"):
            return {"prefetched": False, "reason": "no model configured"}
        stated = result.payload["stated"] if result.used else None
        turn = scoring.assess(
            probe, answer_text, repo, probe.question, len(turns) + 1, stated=stated
        )
        calls = {"judge": result.used, "follow_up": False}
        if self._planner_allows_follow_up(
            turn,
            turns_taken=len(turns) + 1,
            extra_visited_projects={probe.project} if probe.project else None,
            extra_visited_areas={probe.area} if probe.area else None,
            extra_follow_ups=1 if "_follow" in probe.key else 0,
            extra_jd=1 if probe.key.startswith("jd_") else 0,
        ):
            root = self._root_probe(probe.project, probe.key)
            depth = 1 if probe.key.endswith("_follow") else 0
            if root is not None and (root.project, root.key, depth) not in self.follow_used:
                asked = [item.question for item in turns] + [probe.question]
                follow = self._follow_up_result(root, turn, asked, cancel=cancel)
                if _cancelled(cancel):
                    return {"prefetched": False, "reason": "cancelled"}
                calls["follow_up"] = follow.used
        return {"prefetched": True, "model_calls": calls}

    # ------------------------------------------------------------------ asked
    def asked(self, question):
        text = normalize_ws(question)
        probe = self.last_suggested
        if probe is not None and normalize_ws(probe.question) == text:
            self.pending = probe
            return {}
        if probe is not None and _overlap(text, probe.question) >= 0.6:
            self.pending = probe
            return {}
        adhoc = self._adhoc_probe(text)
        self.pending = adhoc
        self._adapt_plan(adhoc, text)
        return {}

    def _adapt_plan(self, adhoc: probe_mod.Probe, question: str) -> None:
        """Adapt remaining suggestions and the plan after the interviewer's own question.

        A planned probe that asks nearly the same question is skipped so the
        interviewer's question replaces it in the plan. The change and its
        reason are recorded for the report.
        """
        self._advance_skipped()
        best = None
        best_overlap = 0.0
        for probe in self.queue[self.index :]:
            if (probe.project, probe.key) in self.skipped_probes:
                continue
            overlap = _overlap(question, probe.question)
            if overlap > best_overlap:
                best, best_overlap = probe, overlap
        entry = {
            "turn": len(self.turns) + 1,
            "question": question,
            "area": adhoc.area,
            "project": adhoc.project,
        }
        if best is not None and best_overlap >= 0.5:
            self.skipped_probes.add((best.project, best.key))
            entry["action"] = "skipped plan item"
            entry["skipped_probe"] = best.key
            entry["skipped_project"] = best.project
            entry["reason"] = (
                "The interviewer's own question covers the planned probe %s, so it replaces it "
                "and the next suggestions move on." % best.key
            )
        else:
            entry["action"] = "added own question"
            entry["reason"] = (
                "The interviewer's own question was graded against its own terms; remaining plan "
                "items stay in order and the visited area counts as covered."
            )
        self.plan_adaptations.append(entry)

    def _adhoc_grounding(self, project: str, question: str, parent) -> tuple[tuple[dict, ...], tuple[str, ...]]:
        """Real repository evidence and identifier anchors for an interviewer question."""
        repo = getattr(self, "facts_by_project", {}).get(project)
        if repo is None:
            return (tuple(parent.evidence) if parent is not None else (), ())
        question_terms = set(content_terms(question))
        wanted = {term for term in question_terms if len(term) >= 3}
        for term in list(wanted):
            for part in normalize_ws(term.replace("_", " ").replace("-", " ").replace("/", " ")).split():
                if len(part) >= 3:
                    wanted.add(part)
        evidence: list[dict] = []
        seen_blocks: set[tuple] = set()

        def add_block(block: dict) -> None:
            key = (block.get("type"), block.get("path"), block.get("start_line"), block.get("end_line"))
            if key not in seen_blocks and len(evidence) < ADHOC_EVIDENCE_LIMIT:
                seen_blocks.add(key)
                evidence.append(block)

        matched_paths: list[str] = []
        if wanted:
            for path, start, end in repo.find_term_lines(wanted, limit=2):
                add_block(code_evidence(repo, path, start, end))
                matched_paths.append(path)
        index = repo.code_index()
        cleaned = normalize_ws(
            (question or "").replace("_", " ").replace("-", " ").replace("/", " ").replace(".", " ")
        )
        query_terms = set(tokens(cleaned))
        scored: list[tuple[int, str, int, str, object]] = []
        for symbol in index.symbols:
            if not symbol.name:
                continue
            symbol_terms = set(tokens(symbol.name.replace("_", " ").replace("-", " ")))
            path_terms = set(tokens(symbol.path.replace("_", " ").replace("-", " ").replace("/", " ")))
            overlap = len(symbol_terms & query_terms) * 2 + len(path_terms & query_terms)
            direct = any(term in symbol.name.lower() for term in wanted)
            if (symbol_terms & query_terms) or direct:
                scored.append((-overlap, symbol.path, symbol.line, symbol.name, symbol))
        scored.sort(key=lambda row: row[:4])
        symbol_names: list[str] = []
        for row in scored[:2]:
            symbol = row[4]
            end_line = symbol.end_line if symbol.end_line >= symbol.line else symbol.line
            add_block(code_evidence(repo, symbol.path, symbol.line, end_line))
            matched_paths.append(symbol.path)
            if symbol.name not in symbol_names:
                symbol_names.append(symbol.name)
        identifiers: list[str] = list(symbol_names)
        file_scores: dict[str, int] = {}
        for path in sorted(set(matched_paths)):
            for name, count in sorted((index.file_identifiers.get(path) or {}).items()):
                if name and len(name) >= 3:
                    file_scores[name] = max(file_scores.get(name, 0), count)

        def rank_identifier(item: tuple[str, int]) -> tuple[int, int, str]:
            name, count = item
            name_terms = set(tokens(name.replace("_", " ").replace("-", " ")))
            return (-len(name_terms & query_terms), -count, name.lower())

        for name, _count in sorted(file_scores.items(), key=rank_identifier):
            if name not in identifiers:
                identifiers.append(name)
            if len(identifiers) >= ADHOC_IDENTIFIER_LIMIT:
                break
        anchors = tuple(identifiers[:ADHOC_IDENTIFIER_LIMIT])
        if evidence:
            return tuple(evidence), anchors
        fallback = tuple(parent.evidence) if parent is not None else ()
        return fallback, anchors

    def _adhoc_probe(self, question: str) -> probe_mod.Probe:
        """The interviewer asked their own question; grade it against its own terms.

        The deterministic default is level 2, not the level of whatever was
        suggested last: an off-plan question must not be able to earn a level 4
        answer credit. The local model may read the question's area, level and
        key terms; its reply is validated against the question's own content
        terms and discarded on any doubt, and its level is capped below 4.
        Evidence and identifier anchors are drawn from repository files and
        symbols that match the question's own terms, never invented.
        """
        parent = self.last_suggested
        area = parent.area if parent is not None else "understanding"
        project = parent.project if parent is not None else (self.contexts[0].project.name if self.contexts else "")
        lowered = normalize_ws(question).lower()
        known_projects = [context.project.name for context in self.contexts]
        for name in sorted(getattr(self, "facts_by_project", {})):
            if name not in known_projects:
                known_projects.append(name)
        mentioned = [
            name
            for name in known_projects
            if name
            and _name_tokens(name)
            and _name_tokens(name) <= set(tokens(lowered))
        ]
        if len(mentioned) == 1:
            project = mentioned[0]
        level = 2
        terms = sorted(content_terms(question))[:8]
        reason = "Question asked by the interviewer, judged against the terms it contains."
        result = llm.classify_question(
            question,
            terms=terms,
            projects=known_projects,
        )
        self._note_model("classify_question", result.status)
        if result.used:
            area = result.payload["area"]
            level = min(3, max(1, int(result.payload["level"])))
            terms = list(result.payload["concepts"])
            reason = "Question asked by the interviewer; the local model read its area, level and rubric terms from the question."
        evidence, anchors = self._adhoc_grounding(project, question, parent)
        rubric = tuple((term,) for term in terms)
        existing = {str(group[0]).lower() for group in rubric if group}
        extra = tuple(
            (anchor,)
            for anchor in anchors
            if anchor.lower() not in existing
        )
        return probe_mod.Probe(
            key="adhoc",
            area=area,
            level=level,
            project=project,
            question=question,
            reason=reason,
            evidence=evidence,
            rubric=rubric + extra,
            follow_up=None,
            tags=("adhoc",),
        )

    # ----------------------------------------------------------------- record
    def _judge_answer(self, probe, answer_text, cancel=None):
        """Run the answer reader for one probe and text (shared with prefetch)."""
        # The local model may read which rubric concepts the answer states in
        # its own words. Each concept needs a quote from the answer; any bad
        # reply is discarded and the keyword matcher below is used instead.
        # With the grounded reader enabled, the model may only select option
        # ids, and a fitted conformal gate can abstain back to the keyword path.
        if _flag("INTERVIEW_GROUNDED_READER"):
            gate = conformal.load_gate()
            level_calibration = conformal.load_level_calibration()
            level_spec = None
            if level_calibration is not None:
                groups = probe.rubric or (tuple(scoring.AREA_FALLBACK.get(probe.area, ())),)
                level_spec = {
                    "level": probe.level,
                    "group_labels": [str(group[0]) for group in groups if group and isinstance(group[0], str)],
                }
            result = llm.judge_answer_options(
                probe.question,
                answer_text,
                probe.rubric,
                gate=gate,
                level_calibration=level_calibration,
                level_spec=level_spec,
                cancel=cancel,
            )
            return result, result.status
        return llm.judge_answer(probe.question, answer_text, probe.rubric, cancel=cancel), None

    def record(self, candidate_answer):
        number = len(self.turns) + 1
        probe = self.pending or self.last_suggested
        if probe is None:
            probe = probe_mod.Probe(
                key="unknown",
                area="understanding",
                level=2,
                project=self.contexts[0].project.name if self.contexts else "",
                question="",
                reason="",
                evidence=(),
                rubric=(),
            )
        repo = self.facts_by_project.get(probe.project)
        answer_text = candidate_answer or ""
        if _is_refusal(answer_text):
            # A typed "I don't know", "same q" or "Irrelevant?!" is not a
            # failed attempt at the rubric: record it as unanswered, score
            # nothing, ask no follow-up and let the plan move on.
            turn = scoring.TurnRecord(
                number=number,
                question=probe.question,
                answer=answer_text,
                area=probe.area,
                project=probe.project,
                probe_key=probe.key,
                level=None,
                coverage=0.0,
                hits=(),
                specifics=(),
                assessment=(
                    "Turn %d: the answer said the candidate did not know or dismissed the "
                    "question, so nothing is concluded from it." % number
                ),
                follow_up=None,
                evidence=list(probe.evidence),
                missing=tuple(probe.rubric and [group[0] for group in probe.rubric if group] or ()),
                judged="lexical",
                outcome="unanswered",
            )
            self.turns.append(turn)
            outcome = active_mod.outcome_for(turn.level, probe.level)
            if self.robust is not None:
                self.robust.observe(probe, outcome)
            elif self.active is not None:
                self.active.observe(probe, outcome)
            self.pending = None
            return {
                "assessment": turn.assessment,
                "follow_up": None,
                "evidence": turn.evidence,
            }
        result, reader_status = self._judge_answer(probe, answer_text)
        if reader_status is not None:
            self.grounded_statuses.append(reader_status)
        self._note_model("judge_answer", result.status)
        stated = result.payload["stated"] if result.used else None
        turn = scoring.assess(probe, answer_text, repo, probe.question, number, stated=stated)
        self.turns.append(turn)
        outcome = active_mod.outcome_for(turn.level, probe.level)
        if self.robust is not None:
            self.robust.observe(probe, outcome)
        elif self.active is not None:
            self.active.observe(probe, outcome)
        self.pending = None
        reply = {"assessment": turn.assessment, "follow_up": turn.follow_up, "evidence": turn.evidence}
        if reader_status is not None:
            reply["reader"] = reader_status
        return reply

    # ------------------------------------------------------------------ notes
    def notes(self):
        payload = scoring.notes_from(
            self.verdicts, self.turns, [context.project for context in self.contexts]
        )
        if not self.role.code_expected:
            # In a non-code role no repository is expected, so "no repository"
            # is not an open question. Replace the repeated entries with one
            # statement about the evidence basis.
            kept = [
                item
                for item in payload["unclear"]
                if "no repository" not in item["text"].lower()
            ]
            kept.append(
                {
                    "text": (
                        "This role (%s) does not require a repository. Claims are cited from the "
                        "resume and authorship is judged from the interview, not from code."
                    )
                    % self.role.title,
                    "evidence": [],
                }
            )
            payload["unclear"] = kept[:20]
        if self.resume.items:
            tiers = {tier: sum(1 for item in self.resume.items if item.tier == tier) for tier in (1, 2, 3)}
            payload["unclear"].append(
                {
                    "text": (
                        "%d non-project resume item(s) were parsed (%d tier 1, %d tier 2, %d tier 3). "
                        "Code can neither confirm nor contradict credentials, publications, degrees or "
                        "activities, so they are recorded as unverifiable and used as resume-only probes "
                        "when the question budget has room."
                    )
                    % (len(self.resume.items), tiers[1], tiers[2], tiers[3]),
                    "evidence": [],
                }
            )
        if self.standalone_projects:
            linked = len(self.resume.projects) - len(self.standalone_projects)
            payload["unclear"].append(
                {
                    "text": (
                        "%d project entr%s parsed (%d matched to a repository, %d asked from resume "
                        "claims only). A project with no linked repository is never treated as a "
                        "contradiction; it is listed with repo null and an Inconclusive verdict, its "
                        "claims are reported as unverifiable, and it is interviewed from its resume "
                        "claims."
                    )
                    % (
                        len(self.resume.projects),
                        "y" if len(self.resume.projects) == 1 else "ies",
                        linked,
                        len(self.standalone_projects),
                    ),
                    "evidence": [],
                }
            )
        if self.standalone_experiences:
            linked = len(self.resume.experiences) - len(self.standalone_experiences)
            payload["unclear"].append(
                {
                    "text": (
                        "%d experience entr%s parsed (%d matched to a repository, %d asked from resume "
                        "claims only). An experience with no linked repository is never treated as a "
                        "contradiction; its claims are reported as unverifiable and probed when the "
                        "question budget has room."
                    )
                    % (
                        len(self.resume.experiences),
                        "y" if len(self.resume.experiences) == 1 else "ies",
                        linked,
                        len(self.standalone_experiences),
                    ),
                    "evidence": [],
                }
            )
        return payload

    # ----------------------------------------------------------------- report
    def report(self):
        project_reports: list[dict] = []
        for context in self.contexts:
            decision = scoring.project_verdict(
                context.project,
                self.facts_by_project.get(context.project.name),
                self.verdicts.get(context.project.name, []),
                self.turns,
                self.history.get(context.project.name, []),
                role=self.role,
            )
            if context.project.repo in self.repo_metrics:
                decision["metrics"] = self.repo_metrics[context.project.repo]
            project_reports.append(decision)

        verdict = scoring.overall_verdict(project_reports, self.turns)
        skills = {}
        for area in ("ownership", "understanding", "design_reasoning"):
            level, evidence = scoring.area_level(self.turns, area)
            skills[area] = {"level": level, "evidence": evidence}

        project_repo_evidence = {
            context.project.name: _repo_anchor_evidence(self.facts_by_project.get(context.project.name))
            for context in self.contexts
        }
        requirement_anchors = _requirement_repo_anchors(
            self.requirements, self.contexts, self.facts_by_project
        )
        job_fit = scoring.job_fit_levels(
            self.turns,
            self.requirements,
            self.role,
            repo_evidence=project_repo_evidence,
            requirement_anchors=requirement_anchors,
        )
        facts_pairs = [
            (context.project, self.facts_by_project.get(context.project.name)) for context in self.contexts
        ]
        entries = scoring.heuristics_for(facts_pairs, self.resume.name)
        entries.append(llm.heuristic(self.requirement_source, len(self.requirements)))
        entries.extend(llm.reader_heuristics(self.model_usage))

        evidence = _report_evidence(self.turns, self.contexts, self.facts_by_project)
        summary = self._summary(verdict, project_reports, skills, job_fit)
        certificates_by_project = {
            name: [
                verdict.certificate
                for verdict in verdicts
                if getattr(verdict, "certificate", None) is not None
            ]
            for name, verdicts in self.verdicts.items()
        }
        all_certificates = [
            cert for items in certificates_by_project.values() for cert in items
        ]
        planner_snapshot = None
        if self.robust is not None:
            planner_snapshot = self.robust.snapshot()
        elif self.active is not None:
            planner_snapshot = self.active.snapshot()
        answers_graded = sum(1 for turn in self.turns if turn.level is not None)
        ablation_summary = ablation.summarize(self.verdicts)
        payload = {
            "verdict": verdict,
            "evidence": evidence,
            "summary": _one_line(summary),
            "projects": project_reports,
            "resume_projects": [
                _resume_project_summary(project, repo=project.repo) for project in self.resume.projects
            ],
            "resume_items": [items_mod.item_summary(item) for item in self.resume.items],
            "resume_experiences": [
                _experience_summary(experience, repo=experience.repo)
                for experience in self.resume.experiences
            ],
            "skills": skills,
            "job_fit": job_fit,
            "heuristics": entries,
            "role": roles.role_payload(self.role),
            "ingestion": {
                "resume": self.ingest.get("resume", {}),
                "repositories": self.ingest.get("repositories", {}),
                "warnings": self.ingest_warnings,
            },
            "answers_graded": answers_graded,
            "plan_adaptations": list(self.plan_adaptations),
            "repo_metrics": self.repo_metrics,
            "certificates": certificates_by_project,
            "certificate_summary": certificates.summary(all_certificates),
            "ablation_summary": ablation_summary,
            "planner": planner_snapshot,
            "methods": self._methods_summary(),
        }
        # Whole-report proof chain: claim certificates decide project
        # verdicts, project verdicts decide the overall verdict, and the
        # certificate digest binds the skills and job-fit summary that the
        # ranking key reads. verify_report re-derives all of it offline.
        payload["report_certificate"] = report_proof.certify_report(payload)
        payload["report_certificate_summary"] = report_proof.summary(payload)
        return payload

    def _summary(self, verdict, project_reports, skills, job_fit) -> str:
        parts = ["Verdict: %s." % verdict]
        not_author = [item["name"] for item in project_reports if item["verdict"] == "Not Author"]
        authored = [item["name"] for item in project_reports if item["verdict"] == "Author"]
        if not_author:
            parts.append("Contradicted projects: %s." % ", ".join(not_author))
        if authored:
            parts.append("Ownership corroborated for: %s." % ", ".join(authored))
        areas = ["%s %s" % (area, skills[area]["level"] if skills[area]["level"] is not None else "null") for area in ("ownership", "understanding", "design_reasoning")]
        parts.append("Skill levels: %s." % ", ".join(areas))
        assessed = [entry["requirement"] for entry in job_fit if entry["level"] is not None]
        parts.append(
            "Job fit coverage: %d of %d requirement(s) assessed (coverage is not a fit score; unassessed requirements are not failures)."
            % (len(assessed), len(job_fit))
        )
        parts.append(
            "A null level means either the area was not asked or the answer did not reach level 1; it is not a score of zero."
        )
        if not self.turns:
            parts.append("No answer was recorded, so no claim about the candidate's authorship is made.")
        return " ".join(parts)

    # ------------------------------------------------------------------- rank
    def rank(self, job_description, reports):
        ordered = sorted(
            reports,
            key=lambda entry: scoring.ranking_key(entry["report"], entry["candidate"]),
        )
        return {
            "ranking": [
                {"candidate": entry["candidate"], "reason": _one_line(scoring.ranking_reason(entry["report"]))}
                for entry in ordered
            ],
            "certificate": report_proof.certify_ranking(ordered),
        }

    # ------------------------------------------------------------------ brief
    def _brief_project(self, context: planner.ProjectContext) -> dict:
        project = context.project
        repo = self.facts_by_project.get(project.name)
        build = self.builds.get(project.repo) if project.repo else None
        build_status = build.get("status", "unknown") if build is not None else "unknown"
        claims = [verdict.to_brief() for verdict in self.verdicts.get(project.name, [])]

        statements: list[dict] = []
        if repo is not None:
            authors = repo.author_counts()
            first = repo.first_commit()
            last = repo.latest_commit()
            statements.append(
                {
                    "text": "Repository %s: %d file(s) on main, %d source line(s), %d commit(s) from %d author(s), %s to %s."
                    % (
                        repo.name,
                        len(repo.files),
                        repo.total_lines,
                        len(repo.commits),
                        len(authors),
                        first.date if first else "?",
                        last.date if last else "?",
                    ),
                    "evidence": [commit_evidence(repo, repo.commits[0].sha)] if repo.commits else [],
                }
            )
            if len(authors) > 1:
                statements.append(
                    {
                        "text": "The history is shared. Commit counts: %s."
                        % ", ".join("%s %d" % pair for pair in authors[:5]),
                        "evidence": [commit_evidence(repo, commit.sha) for commit in repo.commits[:3]],
                    }
                )
            largest = repo.largest_commit()
            if largest is not None and largest.size:
                statements.append(
                    {
                        "text": "The largest commit (%s) touches %d file(s)."
                        % (largest.sha[:10], largest.size),
                        "evidence": [commit_evidence(repo, largest.sha)],
                    }
                )
            count, test_files = repo.tests()
            if count:
                statements.append(
                    {
                        "text": "%d test file(s) contain %d test function(s)."
                        % (count, repo.test_function_count()),
                        "evidence": [
                            code_evidence(repo, item.path, 1, min(3, len(item.lines)))
                            for item in sorted(test_files, key=lambda entry: entry.path)[:2]
                        ],
                    }
                )
            dependencies = verify.declared_dependencies(repo)
            statements.append(
                {
                    "text": "Declared dependencies: %s." % (", ".join(dependencies[:6]) if dependencies else "none"),
                    "evidence": _manifest_evidence(repo),
                }
            )
            build_facts = self.build_facts.get(repo.name)
            if build_facts is not None:
                quote = build_facts.quote()
                if quote:
                    if build_facts.test_count:
                        text = "The captured harness run executed %d test(s) with exit code %d." % (
                            build_facts.test_count,
                            build_facts.run_exit_code if build_facts.run_exit_code is not None else 0,
                        )
                    elif build_facts.failed:
                        text = "The captured harness run failed (status %s)." % build_facts.status
                    else:
                        text = "The harness ran `%s`, which exited 0." % (
                            build_facts.run_command or build_facts.build_command or "the build"
                        )
                    statements.append(
                        {
                            "text": text,
                            "evidence": [{"type": "build", "repo": repo.name, "quote": quote}],
                        }
                    )
            for finding in self.injections.get(project.name, []):
                statements.append(
                    {
                        "text": "The repository text addresses automated reviewers at %s line %d (%s). It was treated as untrusted data and not followed."
                        % (finding.path, finding.start_line, finding.kind),
                        "evidence": [code_evidence(repo, finding.path, finding.start_line, finding.end_line)],
                    }
                )
            for check in self.history.get(project.name, []):
                statements.append(
                    {
                        "text": check.detail,
                        "evidence": check.evidence or ([commit_evidence(repo, repo.commits[0].sha)] if repo.commits else []),
                    }
                )
        else:
            for claim in project.claims[:5]:
                if claim.quote:
                    statements.append(
                        {
                            "text": "Resume evidence: %s" % claim.text,
                            "evidence": [{"type": "resume", "quote": claim.quote}],
                        }
                    )
            if self.role.code_expected:
                text = (
                    "No repository is attached for this entry. Its claims were not checked against code, "
                    "and authorship cannot be called verified for it from this interview alone."
                )
            else:
                text = (
                    "No repository is cited for this entry, which the %s role profile allows. "
                    "Authorship is judged from the interview, not from code."
                ) % self.role.title
            statements.append({"text": text, "evidence": _resume_quote_evidence(project)})

        overview = _overview(repo, build, project)
        relevance = _relevance(project, self.requirements, self.verdicts.get(project.name, []))
        return {
            "name": project.name,
            "repo": project.repo,
            "overview": _one_line(overview),
            "relevance": _one_line(relevance),
            "build_status": build_status,
            "metrics": self.repo_metrics.get(project.repo or "", {}),
            "claims": claims,
            "statements": [item for item in statements if item["evidence"]],
        }


# --------------------------------------------------------------------- helpers
# Below this deterministic parse confidence the local resume_structure reader
# may add project entries the parser missed (never replacing parsed entries and
# never changing a verdict).
RESUME_STRUCTURE_CONFIDENCE = 0.6

GENERIC_REPO_TOKENS = frozenset(
    """
    app apps application api apis backend blog bot client code data demo dev docs engine
    frontend library main ml notes package platform program project projects repo scripts
    server service services site software src system systems test tests tool tools web
    website
    """.split()
)


def _handles(resume) -> tuple[str, ...]:
    """Owner names from the links a candidate lists, used to tell a fork from their own repo."""
    found: list[str] = []
    for link in getattr(resume, "links", ()) or ():
        path = link.split("://", 1)[-1]
        parts = [part for part in path.split("/") if part]
        if len(parts) >= 3:
            found.append(parts[-2])
    return tuple(dict.fromkeys(name for name in found if name))


def _cache_dir() -> str:
    explicit = os.environ.get("INTERVIEW_REPO_CACHE", "").strip()
    if explicit:
        return explicit
    return os.path.join(tempfile.gettempdir(), "iicpc-repos")


def _local_copy_hint(name: str) -> str:
    return (
        "Hint for %s: if the repository is private, renamed or removed, clone it locally and "
        "enter the local folder path in the repository's Local path field (or pass path in the "
        "repos list of the start call)." % name
    )


def _resume_quote_evidence(project) -> list[dict]:
    return [
        {"type": "resume", "quote": claim.quote}
        for claim in project.claims[:2]
        if claim.quote
    ]


def _experience_summary(experience, repo=None) -> dict:
    """A compact view of an experience entry for the brief and report."""
    return {
        "id": experience.id,
        "name": experience.name,
        "organization": experience.descriptor,
        "dates": experience.dates,
        "repo": repo,
        "claims": [claim.text for claim in experience.claims],
        "quotes": [claim.quote for claim in experience.claims if claim.quote],
    }


def _resume_project_summary(project, repo=None) -> dict:
    """A compact view of a parsed project entry, matched or resume-only."""
    return {
        "id": project.id,
        "name": project.name,
        "descriptor": project.descriptor,
        "dates": project.dates,
        "url": project.url,
        "repo": repo,
        "claims": [claim.text for claim in project.claims],
        "quotes": [claim.quote for claim in project.claims if claim.quote],
    }


def _name_tokens(text: str) -> set[str]:
    return {token for token in tokens(normalize_ws(text).lower().replace("-", " ").replace("_", " ")) if len(token) >= 3}


def _norm_repo_name(value: str) -> str:
    return normalize_ws(value or "").lower().replace("-", " ").replace("_", " ")


def _scope_leaf(scope: str) -> str:
    """The directory a monorepo scope points at ("apps/aetheris" -> "aetheris")."""
    parts = [part for part in str(scope or "").replace("\\", "/").split("/") if part]
    return parts[-1] if parts else ""


def _match_repo(
    project_name,
    project_url,
    repos,
    facts_by_name,
    project_text="",
    repo_urls=(),
    exclude=(),
):
    """Match a resume entry to a supplied repository, or return (None, note).

    URL comparison uses a normalised key, so a trailing slash, ``.git`` or an
    SSH form does not hide a match. Name matching is a small, deterministic
    score over the repository name, a monorepo scope leaf, a repository link
    printed in the resume header/contact block, and the entry's own text. A
    tie is never guessed, because a wrong repository would corrupt every later
    check: it returns (None, "ambiguous: ...") so the caller can say so. The
    note says which rule matched, for the warnings. Names in ``exclude`` have
    already been matched to another entry and are never reused, because each
    repository belongs to at most one project.
    """
    excluded = {str(name) for name in (exclude or ()) if name}
    all_available = [
        (repo, facts_by_name.get(repo["name"]))
        for repo in repos
        if facts_by_name.get(repo["name"]) is not None
    ]
    available = [(repo, facts) for repo, facts in all_available if facts.name not in excluded]
    wanted_url = normalize_repo_url(project_url)
    wanted_slug = repo_slug(project_url)
    if not available:
        if excluded and wanted_url:
            for repo, facts in all_available:
                if facts.name not in excluded:
                    continue
                if normalize_repo_url(repo.get("url")) == wanted_url:
                    return None, "another entry already used repository %s" % facts.name
                slug = repo_slug(repo.get("url"))
                if wanted_slug and slug and (
                    slug == wanted_slug
                    or slug.endswith("/" + wanted_slug.split("/")[-1])
                    or wanted_slug.endswith("/" + slug.split("/")[-1])
                ):
                    return None, "another entry already used repository %s" % facts.name
        return None, ""
    if wanted_url:
        for repo, facts in available:
            if normalize_repo_url(repo.get("url")) == wanted_url:
                return facts, "normalised URL"
        wanted_slug = repo_slug(project_url)
        for repo, facts in available:
            slug = repo_slug(repo.get("url"))
            if wanted_slug and slug and (slug == wanted_slug or slug.endswith("/" + wanted_slug.split("/")[-1]) or wanted_slug.endswith("/" + slug.split("/")[-1])):
                return facts, "repository slug"
        if excluded:
            for repo, facts in all_available:
                if facts.name not in excluded:
                    continue
                if normalize_repo_url(repo.get("url")) == wanted_url:
                    return None, "another entry already used repository %s" % facts.name
                slug = repo_slug(repo.get("url"))
                if wanted_slug and slug and (slug == wanted_slug or slug.endswith("/" + wanted_slug.split("/")[-1]) or wanted_slug.endswith("/" + slug.split("/")[-1])):
                    return None, "another entry already used repository %s" % facts.name
    wanted_name = _norm_repo_name(project_name)
    wanted_tokens = _name_tokens(project_name)
    project_tokens = _name_tokens(project_text)
    contact_urls = set()
    for link in repo_urls or ():
        normalised = normalize_repo_url(link)
        if normalised:
            contact_urls.add(normalised)
    scored: list[tuple[int, str, object]] = []
    for repo, facts in available:
        repo_name = _norm_repo_name(repo["name"])
        repo_tokens = _name_tokens(repo_name)
        score = 0
        note = ""
        if wanted_name and repo_name == wanted_name:
            score, note = 100, "exact name"
        elif repo_tokens and wanted_tokens and repo_tokens == wanted_tokens:
            score, note = 90, "name tokens"
        elif repo_tokens and wanted_tokens and (repo_tokens <= wanted_tokens or wanted_tokens <= repo_tokens):
            score, note = 70, "name tokens"
        elif repo_tokens and wanted_tokens:
            shared = repo_tokens & wanted_tokens
            if shared:
                ratio = len(shared) / len(repo_tokens | wanted_tokens)
                if ratio >= 0.5:
                    score, note = int(40 + ratio * 30), "name tokens"
        # A monorepo scope ("apps/aetheris") names the project directory even
        # when the repository itself is called "monorepo".
        scope = getattr(facts, "scope", None) or repo.get("scope")
        if scope and score < 80:
            scope_name = _norm_repo_name(_scope_leaf(scope))
            if scope_name and wanted_name and scope_name == wanted_name:
                score, note = 85, "monorepo scope"
            elif score == 0:
                scope_tokens = _name_tokens(_scope_leaf(scope))
                if scope_tokens and wanted_tokens and (
                    scope_tokens == wanted_tokens or scope_tokens <= wanted_tokens or wanted_tokens <= scope_tokens
                ):
                    score, note = 65, "monorepo scope"
        # A repository URL printed in the header/contact block is evidence,
        # but only when the entry's name also points at that repository: a
        # profile or pinned-repo link alone is not a match. It outranks a
        # plain name-token match below exact name/URL confidence.
        repo_url = normalize_repo_url(repo.get("url"))
        if repo_url and repo_url in contact_urls and repo_tokens and wanted_tokens:
            shared = (repo_tokens & wanted_tokens) - GENERIC_REPO_TOKENS
            if shared or repo_tokens <= wanted_tokens or wanted_tokens <= repo_tokens:
                if score < 80:
                    score, note = 80, "contact link"
        if score == 0 and repo_tokens and project_tokens:
            shared = repo_tokens & project_tokens
            distinctive = shared - GENERIC_REPO_TOKENS
            if distinctive and len(shared) / len(repo_tokens) >= 0.6:
                score, note = 40 + 5 * len(shared), "project description tokens"
        if score > 0:
            scored.append((score, note, facts))
    if not scored:
        return None, ""
    scored.sort(key=lambda item: (-item[0], item[2].name))
    best = scored[0]
    if len(scored) > 1 and scored[1][0] == best[0]:
        tied = ", ".join(item[2].name for item in scored if item[0] == best[0])
        return None, "ambiguous: tied between %s" % tied
    if best[0] < 40:
        return None, ""
    return best[2], best[1]


def _find_probe(queue, key, project=None):
    for probe in queue:
        if probe.key == key and (project is None or probe.project == project):
            return probe
    return None


def _overlap(left: str, right: str) -> float:
    a = set(tokens(left))
    b = set(tokens(right))
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _ranked_identifiers(repo, project_name, question, answer, missing, rubric, limit=20):
    """Project name first, then code identifiers ranked by salience for the gap.

    An identifier scores by terms it shares with the missing rubric concepts,
    then with the question, then with the answer. Ties keep the shorter name
    first, then alphabetical order, then the exact spelling, so the list does
    not depend on set iteration order or case-folding collisions. The cap keeps
    the most useful anchors instead of truncating an alphabetical list.
    """
    missing_terms: set[str] = set()
    for group in rubric:
        if not group or group[0] not in missing:
            continue
        for word in group:
            if isinstance(word, str):
                missing_terms |= content_terms(word)
    question_terms = content_terms(question)
    answer_terms = content_terms(answer)

    def key(name: str):
        lowered = name.lower()
        terms = content_terms(name)
        missing_hits = sum(1 for term in terms if term in missing_terms)
        missing_parts = sum(
            1
            for term in missing_terms
            if len(term) >= 4 and (term in lowered or lowered in term)
        )
        question_hits = sum(1 for term in terms if term in question_terms)
        answer_hits = sum(1 for term in terms if term in answer_terms)
        return (-(missing_hits + missing_parts), -question_hits, -answer_hits, len(name), lowered, name)

    ordered: list[str] = []
    seen: set[str] = set()
    if project_name:
        ordered.append(project_name)
        seen.add(project_name.lower())
    for name in sorted(repo.distinctive_identifiers(), key=key):
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        ordered.append(name)
        if len(ordered) >= limit:
            break
    return ordered


def _one_line(text: str) -> str:
    return normalize_ws(text.replace("\r", " ").replace("\n", " "))


def _requirement_note(count: int, source: str) -> str:
    if not count:
        return "The job description has no requirement lines, so job fit has no entries."
    return "Job requirements: %d line(s), %s." % (count, source)


def _job_title(path: str):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                stripped = line.strip().lstrip("#").strip()
                if stripped:
                    return stripped
    except OSError:
        pass
    return "the role"


def _overview(repo: RepoFacts | None, build: dict | None, project=None) -> str:
    if repo is None:
        name = project.name if project is not None else "this entry"
        return (
            "%s has no attached repository. Its evidence is the resume entry and the interview "
            "answers about it; its claims are not checked against code." % name
        )
    languages = repo.languages()
    language = ", ".join("%s (%d lines)" % pair for pair in languages[:3]) if languages else "no source files"
    entry = ""
    manifests = repo.manifests
    if manifests:
        entry = " Manifests: %s." % ", ".join(item.path for item in manifests[:3])
    build_text = ""
    if build is not None:
        build_text = " Build command `%s` exits %d (%s)." % (
            build.get("build_command", "?"),
            build.get("build_exit_code", -1),
            build.get("status", "unknown"),
        )
    return "%s with %d file(s), %d commit(s) on main. Languages: %s.%s%s" % (
        repo.name,
        len(repo.files),
        len(repo.commits),
        language,
        entry,
        build_text,
    )


def _relevance(project, requirements, verdicts) -> str:
    terms = content_terms(project.text())
    matched = []
    for requirement in requirements:
        overlap = terms & content_terms(requirement.text)
        if len(overlap) >= 2:
            matched.append(_short(requirement.text))
    verified = sum(1 for verdict in verdicts if verdict.status == VERIFIED)
    contradicted = sum(1 for verdict in verdicts if verdict.status == CONTRADICTED)
    base = "Matches %d job requirement(s)" % len(matched)
    if matched:
        base += ": %s" % "; ".join(matched[:3])
    base += ". %d claim(s) verified, %d contradicted." % (verified, contradicted)
    return base


def _short(text: str) -> str:
    words = text.split()
    return " ".join(words[:10]).rstrip(".,;")


def _repo_anchor_evidence(repo: RepoFacts | None) -> list[dict]:
    if repo is None:
        return []
    if repo.commits:
        return [commit_evidence(repo, repo.commits[0].sha)]
    source = sorted(repo.source_files, key=lambda item: (-len(item.lines), item.path))
    if source:
        return [code_evidence(repo, source[0].path, 1, min(3, len(source[0].lines)))]
    return []


def _requirement_repo_anchors(requirements, contexts, facts_by_project) -> dict[int, list[dict]]:
    """One real repository evidence anchor per job requirement.

    A job-description answer has no code anchor of its own. The requirement is
    tied to the candidate's most relevant linked repository so the job-fit
    score still cites a real commit or source block.
    """
    anchors: dict[int, list[dict]] = {}
    candidates = []
    for context in contexts:
        facts = facts_by_project.get(context.project.name)
        if facts is None:
            continue
        terms = content_terms(context.project.text()) | facts.source_terms()
        candidates.append((context.project.name, facts, terms))
    if not candidates:
        return anchors
    for index, requirement in enumerate(requirements):
        wanted = content_terms(requirement.text)
        ranked = sorted(
            candidates,
            key=lambda entry: (-len(wanted & entry[2]), entry[0]),
        )
        for _name, facts, _terms in ranked:
            evidence = _repo_anchor_evidence(facts)
            if evidence:
                anchors[index] = evidence
                break
    return anchors


def _manifest_evidence(repo: RepoFacts) -> list[dict]:
    manifests = sorted(repo.manifests, key=lambda item: item.path)
    if manifests:
        item = manifests[0]
        return [code_evidence(repo, item.path, 1, min(4, len(item.lines)))]
    source = sorted(repo.source_files, key=lambda item: (-len(item.lines), item.path))
    if source:
        return [code_evidence(repo, source[0].path, 1, min(3, len(source[0].lines)))]
    return []


def _report_evidence(turns, contexts, facts_by_project) -> list[dict]:
    evidence: list[dict] = []
    for turn in turns:
        evidence.extend(turn.evidence)
    for context in contexts:
        repo = facts_by_project.get(context.project.name)
        if repo is not None and repo.commits:
            evidence.append(commit_evidence(repo, repo.commits[0].sha))
    return _dedupe(evidence)[:12]


def _dedupe(items):
    seen = set()
    out = []
    for item in items:
        key = json.dumps(item, sort_keys=True, default=str)
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


METHODS = ("start", "suggest", "asked", "record", "notes", "report", "rank")


def main() -> None:
    interviewer = Interviewer()
    for raw in sys.stdin.buffer:
        if not raw.strip():
            continue
        try:
            request = json.loads(raw.decode("utf-8"))
            method = request["method"]
            if method not in METHODS:
                raise ValueError("unknown method %r" % (method,))
            result = getattr(interviewer, method)(**request.get("params", {}))
            reply = {"result": {} if result is None else result}
        except Exception as exc:  # report, never crash the protocol loop
            traceback.print_exc(file=sys.stderr)
            reply = {"error": {"message": "%s: %s" % (type(exc).__name__, exc)}}
        sys.stdout.buffer.write(json.dumps(reply).encode("ascii") + b"\n")
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
