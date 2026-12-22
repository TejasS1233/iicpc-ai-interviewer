"""Question budget: choose which probes to ask, in which order.

Ten questions, four areas, at most two projects. The order is a narrative:
what the project is, how it works, what the candidate personally did, then the
trade-offs, the tests, the job link, and finally an adaptation question.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .probes import Probe
from .resume import ResumeProject

MAX_QUESTIONS = 10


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


def order_questions(contexts: list[ProjectContext], extras: list[Probe] | None = None) -> list[Probe]:
    """A deterministic interview script, truncated to the question budget.

    The narrative is fixed: what the work is, how it works, what the candidate
    personally did, then the decisions, the tests, the adaptation, and the job
    link. Slots are filled greedily but every area gets its turn before the
    budget runs out.

    ``extras`` are resume-only probes for tiered non-project items (a
    certification, a publication, a degree). They never displace the core
    project narrative: when the budget is full, at most one high-tier item
    probe takes the last slot; when there are spare slots (or no projects at
    all) several item probes are asked.
    """
    extras = [probe for probe in (extras or []) if probe is not None]
    if not contexts:
        script: list[Probe] = []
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
    take(primary, "job_")
    take(primary, "why")
    take(primary, "tests")
    take(primary, "adapt")
    take(secondary, "ownership_history")
    take(primary, "job_")
    take(secondary, "job_")
    take(secondary, "how")
    take(secondary, "why")
    take(secondary, "tests")

    # Reserve room for tiered non-project items. A full script gives one slot
    # to the best credential/publication; a script with spare slots naturally
    # has room for more below.
    qualifying = [
        probe
        for probe in extras
        if not probe.asked
        and not probe.key.startswith("job_")
        and any(tag in ("tier1", "tier2") for tag in probe.tags)
    ]
    if qualifying:
        if len(script) >= MAX_QUESTIONS:
            reserved = qualifying[:1]
            while script and len(script) > MAX_QUESTIONS - len(reserved):
                script.pop()
        else:
            reserved = qualifying[:2]
            reserved = reserved[: max(0, MAX_QUESTIONS - len(script))]
        for probe in reserved:
            if probe.asked:
                continue
            probe.asked = True
            _add(script, probe)

    # Any remaining probe, in repo order, fills the rest of the budget.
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


def plan_for_brief(contexts: list[ProjectContext], extras: list[Probe] | None = None) -> list[dict]:
    """The four-area plan, phrased around this candidate's actual projects."""
    plan: list[dict] = []
    primary = contexts[0] if contexts else None
    secondary = contexts[1] if len(contexts) > 1 else None
    if primary is None:
        if extras:
            name = extras[0].project
            return [
                {
                    "area": "understanding",
                    "focus": "Start with what %s is; it comes from the resume and has no repository to cite." % name,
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
            {"area": "understanding", "focus": "Ask what the project does and how it works."},
            {"area": "ownership", "focus": "Ask which parts the candidate wrote and compare with the history."},
            {"area": "design_reasoning", "focus": "Ask why the code is built the way it is."},
            {"area": "job_fit", "focus": "Ask how the project meets the job requirements."},
        ]

    repo = primary.repo
    if repo is not None:
        focus = "Start with what %s does, then the code path in %s." % (
            primary.project.name,
            _core_path(primary),
        )
    else:
        focus = "Start with what %s does; there is no repository to cite." % primary.project.name
    plan.append({"area": "understanding", "focus": focus})

    if repo is not None and getattr(repo, "commits", None):
        authors = repo.author_counts()
        detail = "The history has %d commit(s)" % len(repo.commits)
        if len(authors) > 1:
            detail += " from %d authors" % len(authors)
        plan.append(
            {
                "area": "ownership",
                "focus": "%s. Ask which parts the candidate wrote and compare with %s."
                % (detail, repo.commits[0].sha[:10]),
            }
        )
    else:
        plan.append({"area": "ownership", "focus": "Ask which parts of %s the candidate wrote." % primary.project.name})

    if repo is not None:
        plan.append(
            {
                "area": "design_reasoning",
                "focus": "Probe the decisions in %s and the trade-offs behind them."
                % (_core_path(primary) or primary.project.name),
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


def _core_path(context: ProjectContext) -> str:
    for probe in context.probes:
        if probe.key == "how":
            for item in probe.evidence:
                if item.get("type") == "code":
                    return item.get("path", "")
    return ""
