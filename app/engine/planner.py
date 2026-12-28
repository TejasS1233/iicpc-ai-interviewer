"""Question budget: choose which probes to ask, in which order.

Ten questions, four areas, at most two projects. The order is a narrative:
what the project is, how it works, what the candidate personally did, then the
trade-offs, the tests, the job link, and finally an adaptation question.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .probes import Probe
from .resume import ResumeProject
from .verify import UNVERIFIABLE

MAX_QUESTIONS = 10
MAX_ROLE_QUESTIONS = 3


@dataclass
class ProjectContext:
    project: ResumeProject
    repo: object | None
    probes: list[Probe] = field(default_factory=list)

    def take(self, *keys: str) -> Probe | None:
        for key in keys:
            for probe in self.probes:
                if probe.key == key or probe.key.startswith(key):
                    if probe.asked:
                        continue
                    probe.asked = True
                    return probe
        return None


def order_questions(
    contexts: list[ProjectContext],
    extras: list[Probe] | None = None,
    general: list[Probe] | None = None,
) -> list[Probe]:
    """A deterministic interview script, truncated to the question budget.

    The narrative is fixed: what the work is, how it works, what the candidate
    personally did, then the decisions, the tests, the adaptation, and the job
    link. Slots are filled greedily but every area gets its turn before the
    budget runs out.

    ``extras`` are resume-only probes for tiered non-project items (a
    certification, a publication, a degree). They never displace the core
    project narrative: they fill only the slots left after the project
    questions, and when there are no project contexts at all they become the
    whole script (up to the budget). The caller passes tier 1 items before
    tier 2 and tier 3, so spare slots go to the strongest credentials first.

    ``general`` are stored role questions that do not depend on a repository
    project. Up to ``MAX_ROLE_QUESTIONS`` of them enter the script after both
    projects' ownership probes, so project verdicts stay intact. When there is
    no project context, the first resume-only extra still opens the interview.
    """
    extras = [probe for probe in (extras or []) if probe is not None]
    general = [probe for probe in (general or []) if probe is not None]
    if not contexts:
        script: list[Probe] = []
        if extras:
            first = extras[0]
            if not first.asked:
                first.asked = True
                _add(script, first)
        for probe in general[:MAX_ROLE_QUESTIONS]:
            if len(script) >= MAX_QUESTIONS:
                break
            if probe.asked:
                continue
            probe.asked = True
            _add(script, probe)
        for probe in extras:
            if len(script) >= MAX_QUESTIONS:
                break
            if probe.asked:
                continue
            probe.asked = True
            _add(script, probe)
        return script
    primary = contexts[0]
    secondary = contexts[1] if len(contexts) > 1 else None

    script: list[Probe] = []

    def take(context: ProjectContext | None, *keys: str) -> None:
        if context is None:
            return
        probe = context.take(*keys)
        if probe is not None:
            _add(script, probe)

    take(primary, "what")
    take(secondary, "what")
    take(primary, "how")
    take(primary, "ownership_history")
    if general:
        take(secondary, "ownership_history")
        # An unconfirmed claim on the primary project is verdict-relevant: keep
        # one such probe ahead of stored role questions. With one project, the
        # first resume-only project or experience probe also stays ahead of
        # them, so a second resume project is still discussed inside the budget.
        take(primary, "claim_unverified_")
        if len(contexts) == 1:
            for probe in extras:
                if probe.asked or probe.key.startswith("item_") or probe.project == primary.project.name:
                    continue
                probe.asked = True
                _add(script, probe)
                break
        for probe in general[:MAX_ROLE_QUESTIONS]:
            if len(script) >= MAX_QUESTIONS:
                break
            if probe.asked:
                continue
            probe.asked = True
            _add(script, probe)
    take(primary, "job_")
    take(primary, "why")
    take(primary, "tests")
    take(primary, "adapt")
    if not general:
        take(secondary, "ownership_history")
    take(primary, "job_")
    take(secondary, "job_")
    take(secondary, "how")
    take(secondary, "why")
    take(secondary, "tests")
    # Deeper probes fill only the slots left after the core narrative and the
    # second project's ownership probe, so a metric question never pushes out
    # a question that decides a verdict.
    take(primary, "cross")
    take(primary, "metric_")
    take(primary, "trace")
    take(primary, "numeric")

    # Any remaining project probe, in repo order, fills the rest of the budget.
    # A full project script leaves no room for resume-only item probes: a
    # credential question must never push out a code-anchored project question.
    for context in contexts:
        for probe in context.probes:
            if len(script) >= MAX_QUESTIONS:
                break
            if probe.asked:
                continue
            probe.asked = True
            _add(script, probe)
    for probe in extras:
        if len(script) >= MAX_QUESTIONS:
            break
        if probe.asked:
            continue
        probe.asked = True
        _add(script, probe)
    return script[:MAX_QUESTIONS]


def _add(script: list[Probe], probe: Probe | None) -> None:
    if probe is None or len(script) >= MAX_QUESTIONS:
        return
    # Two projects can point at the same job requirement. Ask it once.
    if probe.key.startswith("job_") and any(item.key == probe.key for item in script):
        return
    script.append(probe)


def plan_for_brief(
    contexts: list[ProjectContext],
    extras: list[Probe] | None = None,
    verdicts: dict[str, list] | None = None,
    general: list[Probe] | None = None,
) -> list[dict]:
    """The four-area plan, phrased around this candidate's actual projects."""
    plan: list[dict] = []
    primary = contexts[0] if contexts else None
    secondary = contexts[1] if len(contexts) > 1 else None
    role_note = _role_note(general)
    if primary is None:
        if extras:
            name = extras[0].project
            return [
                {
                    "area": "understanding",
                    "focus": "Start with what %s is; it comes from the resume and has no repository to cite.%s" % (name, role_note),
                },
                {
                    "area": "ownership",
                    "focus": "Ask what the candidate personally did for %s and compare with the resume claim." % name,
                },
                {
                    "area": "design_reasoning",
                    "focus": "Ask why %s was done that way and what alternatives were rejected." % name,
                },
                {
                    "area": "job_fit",
                    "focus": "Connect %s to the job's requirements." % name,
                },
            ]
        return [
            {"area": "understanding", "focus": "Ask what the project does and how it works.%s" % role_note},
            {"area": "ownership", "focus": "Ask which parts the candidate wrote and compare with the history."},
            {"area": "design_reasoning", "focus": "Ask why the code is built the way it is."},
            {"area": "job_fit", "focus": "Ask how the project meets the job requirements."},
        ]

    repo = primary.repo
    if repo is not None:
        focus = "Start with what %s does, then the code path in %s.%s" % (
            primary.project.name,
            _core_path(primary),
            role_note,
        )
    else:
        focus = "Start with what %s does; there is no repository to cite.%s" % (primary.project.name, role_note)
    plan.append({"area": "understanding", "focus": focus})

    unverified = [
        verdict
        for verdict in (verdicts or {}).get(primary.project.name, [])
        if getattr(verdict, "status", "") == UNVERIFIABLE
    ]
    unverified_note = ""
    if repo is not None and unverified:
        unverified_note = (
            " %d claim(s) are not confirmed by code; ask which commit or file shows them."
            % len(unverified)
        )
    if repo is not None and getattr(repo, "commits", None):
        authors = repo.author_counts()
        detail = "The history has %d commit(s)" % len(repo.commits)
        if len(authors) > 1:
            detail += " from %d authors" % len(authors)
        plan.append(
            {
                "area": "ownership",
                "focus": "%s. Ask which parts the candidate wrote and compare with %s.%s"
                % (detail, repo.commits[0].sha[:10], unverified_note),
            }
        )
    else:
        plan.append(
            {
                "area": "ownership",
                "focus": "Ask which parts of %s the candidate wrote.%s" % (primary.project.name, unverified_note),
            }
        )

    if repo is not None:
        cross_note = ""
        if secondary is not None:
            cross_note = " Compare the shared parts of %s and %s." % (
                primary.project.name,
                secondary.project.name,
            )
        plan.append(
            {
                "area": "design_reasoning",
                "focus": "Probe the decisions in %s and the trade-offs behind them, using commit shape, rework, dependencies and test ratios.%s"
                % (_core_path(primary) or primary.project.name, cross_note),
            }
        )
    else:
        plan.append({"area": "design_reasoning", "focus": "Ask why %s is built the way it is." % primary.project.name})

    if secondary is not None:
        plan.append(
            {
                "area": "job_fit",
                "focus": "Connect %s and %s to the job's requirements, one requirement at a time."
                % (primary.project.name, secondary.project.name),
            }
        )
    else:
        plan.append({"area": "job_fit", "focus": "Connect %s to the job's requirements." % primary.project.name})
    return plan


def _role_note(general: list[Probe] | None) -> str:
    probes = [probe for probe in (general or []) if probe is not None][:MAX_ROLE_QUESTIONS]
    if not probes:
        return ""
    areas = list(dict.fromkeys(probe.area for probe in probes))
    return " Stored role questions also probe %s." % ", ".join(areas)


def _core_path(context: ProjectContext) -> str:
    for probe in context.probes:
        if probe.key == "how":
            for item in probe.evidence:
                if item.get("type") == "code":
                    return item.get("path", "")
    return ""
