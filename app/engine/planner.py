"""Question budget: choose which probes to ask, in which order.

Ten questions, four areas, all attached projects (not just two). The planner
guarantees breadth first (every attached project gets oriented and probed for
ownership before depth turns consume the budget), reserves room for job-fit,
and decides centrally whether a follow-up earns a turn out of the remaining
budget.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .probes import Probe
from .resume import ResumeProject
from .verify import UNVERIFIABLE

MAX_QUESTIONS = 10
MAX_JD_QUESTIONS = 3
# At most this many follow-up turns earn a slot in one interview. Follow-ups
# are depth, not breadth: the fixed plan (every project, ownership, design
# reasoning, job fit) is reserved first and a follow-up only spends slack.
MAX_FOLLOW_UPS = 2
# Turns kept back so job-description requirements are covered on their own,
# not only through one repository job-fit probe.
JD_MIN_QUESTIONS = MAX_JD_QUESTIONS
# Areas the plan must touch before follow-ups may spend the remaining budget.
RESERVED_AREAS = ("ownership", "design_reasoning", "job_fit")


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
    jd: list[Probe] | None = None,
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
    """
    extras = [probe for probe in (extras or []) if probe is not None]
    jd = [probe for probe in (jd or []) if probe is not None]
    if not contexts:
        script: list[Probe] = []
        if extras:
            first = extras[0]
            if not first.asked:
                first.asked = True
                _add(script, first)
        _take_jd(script, jd)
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
    rest = contexts[2:]

    script: list[Probe] = []

    def take(context: ProjectContext | None, *keys: str) -> None:
        if context is None:
            return
        probe = context.take(*keys)
        if probe is not None:
            _add(script, probe)

    # Phase 1: Orient every attached project first so no linked repo is skipped.
    take(primary, "what")
    take(secondary, "what")
    for ctx in rest:
        take(ctx, "what")

    # Phase 2: Core mechanism, ownership, and at least one job-fit probe across
    # all attached projects (so job_fit is never starved when primary has none).
    take(primary, "how")
    take(primary, "ownership_history")
    take(primary, "claim_unverified_")
    before_job = len(script)
    take(primary, "job_")
    if len(script) == before_job:
        for ctx in [secondary, *rest]:
            if ctx is None:
                continue
            take(ctx, "job_")
            if len(script) > before_job:
                break
    take(secondary, "ownership_history")
    for ctx in rest:
        take(ctx, "ownership_history")
    if len(contexts) == 1:
        # Keep the first resume-only project or experience ahead of the
        # job-description questions, so a single linked repository does not
        # hide another project the candidate listed.
        for probe in extras:
            if probe.asked or probe.key.startswith("item_") or probe.project == primary.project.name:
                continue
            probe.asked = True
            _add(script, probe)
            break
    # One job-description question here keeps job fit in the early plan; the
    # rest wait until after the design-reasoning slot, so every skill area is
    # covered before the budget can run out.
    _take_jd(script, jd, limit=1)

    # Phase 3: Design reasoning (prefer real AST constants when present, then topics), tests, adapt.
    take(primary, "why_literal", "why_topic_", "why")
    _take_jd(script, jd)
    take(primary, "tests")
    take(primary, "adapt")
    take(secondary, "job_")
    for ctx in rest:
        take(ctx, "job_")
    take(secondary, "how")
    take(secondary, "why_literal", "why_topic_", "why")
    take(secondary, "tests")
    for ctx in rest:
        take(ctx, "how")
        take(ctx, "why_literal", "why_topic_", "why")
        take(ctx, "tests")

    # Deeper probes fill remaining slots, preferring rework hotspots & cross-project.
    take(primary, "metric_rework", "cross")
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


def _take_jd(script: list[Probe], probes: list[Probe], limit: int = MAX_JD_QUESTIONS) -> None:
    taken = sum(1 for item in script if item.key.startswith("jd_"))
    for probe in probes:
        if taken >= limit or len(script) >= MAX_QUESTIONS:
            break
        if probe.asked:
            continue
        suffix = probe.key[len("jd_") :] if probe.key.startswith("jd_") else ""
        if suffix and any(item.key == "job_" + suffix for item in script):
            probe.asked = True
            continue
        probe.asked = True
        before = len(script)
        _add(script, probe)
        if len(script) > before:
            taken += 1


def _add(script: list[Probe], probe: Probe | None) -> None:
    if probe is None or len(script) >= MAX_QUESTIONS:
        return
    # Two projects can point at the same job requirement. Ask it once.
    if probe.key.startswith("job_") and any(item.key == probe.key for item in script):
        return
    script.append(probe)


def should_follow_up(
    last_turn,
    turns_taken: int,
    remaining_probes: list[Probe],
    project_names: list[str],
    visited_projects: set[str],
    visited_areas: set[str],
    contradicted_projects: set[str] | None = None,
    max_questions: int = MAX_QUESTIONS,
    follow_ups_taken: int = 0,
    jd_asked: int = 0,
) -> bool:
    """Budget-aware planner decision on whether a follow-up earns the next turn.

    Follow-ups never steal turns from unvisited linked projects, uncovered
    skill areas (ownership, design reasoning, job fit) or the job-description
    requirements the plan reserves, and never chase unanswered/skipped replies.
    A whole interview gets at most ``MAX_FOLLOW_UPS`` follow-up turns. When
    coverage is satisfied and budget has slack, deeper follow-ups (up to depth
    2) are permitted.
    """
    if last_turn is None or not getattr(last_turn, "follow_up", None):
        return False
    probe_key = getattr(last_turn, "probe_key", "")
    if probe_key.endswith("_follow2"):
        return False
    outcome = getattr(last_turn, "outcome", "")
    if outcome == "unanswered":
        return False
    if outcome == "met":
        return False
    if not outcome and getattr(last_turn, "level", None) is not None:
        return False
    if follow_ups_taken >= MAX_FOLLOW_UPS:
        return False
    remaining_slots = max_questions - turns_taken
    if remaining_slots <= 0:
        return False

    depth = 1 if probe_key.endswith("_follow") else 0
    unvisited_projects = [
        name
        for name in project_names
        if name not in visited_projects and any(p.project == name for p in remaining_probes)
    ]
    uncovered_areas = [
        area
        for area in RESERVED_AREAS
        if area not in visited_areas and any(p.area == area for p in remaining_probes)
    ]
    jd_remaining = sum(1 for p in remaining_probes if p.key.startswith("jd_"))
    jd_needed = min(jd_remaining, max(0, JD_MIN_QUESTIONS - max(0, jd_asked)))
    reserved = len(unvisited_projects) + len(uncovered_areas) + jd_needed

    # Never spend a turn following up on a project already contradicted when
    # other projects still have no turns or coverage areas are still open.
    if contradicted_projects and last_turn.project in contradicted_projects:
        if reserved > 0:
            return False

    # Require strict slack above reserved coverage slots before spending a turn
    # on a follow-up.
    slack = remaining_slots - reserved
    if slack <= 0:
        return False

    primary = project_names[0] if project_names else None
    # When only one spare turn exists, reserve it for the lead project's
    # follow-up instead of spending it on a secondary project.
    if slack == 1 and primary and getattr(last_turn, "project", "") != primary:
        return False
    # A second follow-up on a non-primary project needs at least two spare
    # turns; one spare turn belongs to the lead project's depth.
    if depth >= 1 and primary and getattr(last_turn, "project", "") != primary and slack <= 1:
        return False

    # When 3+ projects share the fixed budget, cap follow-ups at depth 1 so one
    # project cannot monopolize the interview. The one exception is a weak
    # answer on the lead project once every other project and job-fit area is
    # already covered (reserved == 0) and the remaining budget still has slack.
    if len(project_names) >= 3 and depth >= 1:
        outcome = getattr(last_turn, "outcome", "")
        weak = outcome in ("below", "partial")
        if not (primary and getattr(last_turn, "project", "") == primary and weak and reserved == 0):
            return False

    return True


def plan_for_brief(
    contexts: list[ProjectContext],
    extras: list[Probe] | None = None,
    verdicts: dict[str, list] | None = None,
    jd: list[Probe] | None = None,
) -> list[dict]:
    """The four-area plan, phrased around this candidate's actual projects."""
    plan: list[dict] = []
    primary = contexts[0] if contexts else None
    secondary = contexts[1] if len(contexts) > 1 else None
    if primary is None:
        if extras:
            name = extras[0].project
            return _with_jd(
                [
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
                ],
                jd,
            )
        return _with_jd(
            [
                {"area": "understanding", "focus": "Ask what the project does and how it works."},
                {"area": "ownership", "focus": "Ask which parts the candidate wrote and compare with the history."},
                {"area": "design_reasoning", "focus": "Ask why the code is built the way it is."},
                {"area": "job_fit", "focus": "Ask how the project meets the job requirements."},
            ],
            jd,
        )

    repo = primary.repo
    if repo is not None:
        focus = "Start with what %s does, then the code path in %s." % (
            primary.project.name,
            _core_path(primary),
        )
    else:
        focus = "Start with what %s does; there is no repository to cite." % primary.project.name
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
    return _with_jd(plan, jd)


def _with_jd(plan: list[dict], jd: list[Probe] | None) -> list[dict]:
    probes = [probe for probe in (jd or []) if probe is not None][:MAX_JD_QUESTIONS]
    if not probes or not plan:
        return plan
    for entry in reversed(plan):
        if entry.get("area") == "job_fit":
            entry["focus"] = "%s %d job-description question(s) probe requirement lines directly." % (
                entry["focus"],
                len(probes),
            )
            break
    return plan


def _core_path(context: ProjectContext) -> str:
    for probe in context.probes:
        if probe.key == "how":
            for item in probe.evidence:
                if item.get("type") == "code":
                    return item.get("path", "")
    return ""
