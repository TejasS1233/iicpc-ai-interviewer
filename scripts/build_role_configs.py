"""Generate the validated role configs in app/roles/.

The ontology is authored here once, then emitted as JSON so the runtime loader
can validate data rather than import code. Run:

    .venv\\Scripts\\python.exe scripts/build_role_configs.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "app" / "roles"

SOFTWARE_RUBRICS = {
    "understanding": [["step", "first", "then"], ["input", "output", "result"], ["test", "tests", "tested"]],
    "ownership": [["wrote", "built", "implemented"], ["first", "then", "later"], ["changed", "fixed", "refactored"]],
    "design_reasoning": [["because", "reason", "chose"], ["trade", "cost", "alternative"], ["scale", "load", "limit"]],
    "job_fit": [["code", "project", "built"], ["test", "tests", "testing"]],
}

CLAIM_RUBRICS = {
    "understanding": [["goal", "problem", "result"], ["step", "first", "then"], ["check", "test", "review"]],
    "ownership": [["wrote", "built", "led"], ["first", "then", "later"], ["changed", "fixed", "improved"]],
    "design_reasoning": [["because", "reason", "chose"], ["trade", "alternative", "constraint"], ["cost", "time", "risk"]],
    "job_fit": [["skill", "project", "work"], ["team", "deliver", "result"]],
}


def software_probes(topic: str) -> dict:
    return {
        "understanding": [
            {
                "key": "role_what",
                "level": 1,
                "template": "In a few sentences, what is {project}, and which part of it is your own work?",
                "reason": "Level 1: establish what the project is and where the candidate's part begins.",
            },
            {
                "key": "role_how",
                "level": 2,
                "template": "Walk me through how {project} works, from the input it receives to the result it produces.",
                "reason": "Level 2: a concrete mechanism, not a summary of the README.",
            },
        ],
        "ownership": [
            {
                "key": "role_ownership",
                "level": 3,
                "template": "Which parts of {project} did you write yourself, and which parts did someone else contribute?",
                "reason": "Ownership: separate the candidate's work from the rest of the artifact.",
            }
        ],
        "design_reasoning": [
            {
                "key": "role_why",
                "level": 3,
                "template": "What was the most consequential decision in {project}, and which alternative did you reject?",
                "reason": "Level 3: a trade-off with a real alternative, in the candidate's own words.",
            }
        ],
        "adapt": [
            {
                "key": "role_adapt",
                "level": 4,
                "template": "Suppose {focus}. What breaks first in {project}, and what would you change?",
                "reason": "Level 4: extend the work under a constraint it was not designed for.",
            }
        ],
    }


def claim_probes() -> dict:
    return {
        "understanding": [
            {
                "key": "role_what",
                "level": 1,
                "template": "In a few sentences, what is {project}, and what was your role in it?",
                "reason": "Level 1: establish the artifact and the candidate's part in it.",
            },
            {
                "key": "role_how",
                "level": 2,
                "template": "Walk me through how you approached {project}, from the brief to the finished result.",
                "reason": "Level 2: a concrete process, not a summary of the description.",
            },
        ],
        "ownership": [
            {
                "key": "role_ownership",
                "level": 3,
                "template": "Which parts of {project} did you produce yourself, and which parts did someone else contribute?",
                "reason": "Ownership: separate the candidate's work from the rest of the artifact.",
            }
        ],
        "design_reasoning": [
            {
                "key": "role_why",
                "level": 3,
                "template": "What was the hardest decision in {project}, and which alternative did you reject?",
                "reason": "Level 3: a trade-off with a real alternative, in the candidate's own words.",
            }
        ],
        "adapt": [
            {
                "key": "role_adapt",
                "level": 4,
                "template": "Suppose {focus}. What would you change first in {project}, and why?",
                "reason": "Level 4: extend the work under a constraint it was not designed for.",
            }
        ],
    }


ROLES = [
    {
        "id": "backend",
        "title": "Backend Engineer",
        "family": "software",
        "keywords": [
            ("backend", 4), ("back-end", 4), ("back end", 4), ("api", 2), ("rest", 3),
            ("server", 2), ("database", 2), ("distributed", 2), ("microservice", 2),
            ("service", 1), ("python", 1),
        ],
        "evidence": {"required": ["code", "commit"], "preferred": ["tests", "build"], "code_expected": True},
        "concepts": {
            "api_design": ["api", "rest", "endpoint", "http", "graphql", "grpc"],
            "persistence": ["database", "sql", "postgres", "postgresql", "sqlite", "mysql", "storage", "persistence"],
            "caching": ["cache", "redis", "memcache", "ttl"],
            "async_work": ["queue", "worker", "job", "async", "kafka", "rabbitmq", "celery"],
            "concurrency": ["thread", "lock", "mutex", "concurrent", "atomic", "race"],
            "testing": ["test", "tests", "pytest", "unittest", "junit", "coverage"],
            "deployment": ["docker", "kubernetes", "deploy", "ci", "cd", "terraform"],
            "observability": ["log", "logging", "metric", "monitor", "trace", "alert"],
        },
        "rubrics": SOFTWARE_RUBRICS,
        "constraints": [
            "the service receives ten times as many requests at once",
            "the database doubles in size every month",
            "one dependency becomes unavailable for a minute at a time",
        ],
        "probes": software_probes("backend"),
    },
    {
        "id": "frontend",
        "title": "Frontend Engineer",
        "family": "software",
        "keywords": [
            ("frontend", 4), ("front-end", 4), ("front end", 4), ("react", 3), ("vue", 3),
            ("angular", 3), ("ui", 2), ("css", 2), ("accessibility", 2), ("browser", 2), ("javascript", 1),
        ],
        "evidence": {"required": ["code", "commit"], "preferred": ["tests", "build"], "code_expected": True},
        "concepts": {
            "components": ["component", "react", "vue", "angular", "jsx", "template"],
            "state_management": ["state", "store", "redux", "context", "signal", "reducer"],
            "accessibility": ["accessibility", "a11y", "aria", "keyboard", "screen reader", "contrast"],
            "performance": ["performance", "render", "bundle", "lazy", "paint", "layout shift"],
            "styling": ["css", "style", "layout", "responsive", "flexbox", "grid"],
            "build_tooling": ["webpack", "vite", "build", "bundler", "npm", "eslint"],
            "testing": ["test", "tests", "jest", "vitest", "playwright", "testing library"],
        },
        "rubrics": SOFTWARE_RUBRICS,
        "constraints": [
            "the page must stay usable on a low-end phone with a slow connection",
            "every interactive control has to work from the keyboard alone",
            "the list grows to ten thousand items on screen",
        ],
        "probes": software_probes("frontend"),
    },
    {
        "id": "fullstack",
        "title": "Full Stack Engineer",
        "family": "software",
        "keywords": [
            ("full stack", 5), ("fullstack", 5), ("full-stack", 5), ("end to end", 2),
            ("frontend", 2), ("backend", 2), ("web application", 2),
        ],
        "evidence": {"required": ["code", "commit"], "preferred": ["tests", "build"], "code_expected": True},
        "concepts": {
            "api_design": ["api", "rest", "endpoint", "http", "graphql"],
            "persistence": ["database", "sql", "postgres", "postgresql", "sqlite", "storage", "orm"],
            "components": ["component", "react", "vue", "template", "ui"],
            "state_management": ["state", "store", "redux", "context", "session"],
            "testing": ["test", "tests", "pytest", "jest", "e2e", "coverage"],
            "deployment": ["docker", "deploy", "ci", "cd", "hosting", "vercel"],
        },
        "rubrics": SOFTWARE_RUBRICS,
        "constraints": [
            "the same feature has to work offline and then sync",
            "the user count goes from ten to ten thousand",
            "one page has to render in under a second on a mid-range phone",
        ],
        "probes": software_probes("full stack"),
    },
    {
        "id": "data",
        "title": "Data Engineer",
        "family": "data",
        "keywords": [
            ("data engineer", 5), ("data pipeline", 4), ("etl", 4), ("elt", 4), ("warehouse", 3),
            ("sql", 3), ("analytics", 2), ("data quality", 3), ("airflow", 3), ("spark", 2),
            ("data", 2),
        ],
        "evidence": {"required": ["code", "commit"], "preferred": ["tests", "build"], "code_expected": True},
        "concepts": {
            "pipelines": ["pipeline", "etl", "elt", "ingest", "extract", "transform"],
            "data_modeling": ["schema", "model", "star", "normalise", "dimension", "table"],
            "sql": ["sql", "query", "join", "window", "postgres", "postgresql", "warehouse"],
            "quality": ["quality", "validation", "null", "duplicate", "reconcile", "test"],
            "orchestration": ["airflow", "dag", "schedule", "orchestrate", "retry"],
            "visualization": ["dashboard", "chart", "report", "visualisation", "tableau"],
        },
        "rubrics": SOFTWARE_RUBRICS,
        "constraints": [
            "a source starts sending duplicate rows every day",
            "the daily run has to finish in half the time",
            "one upstream column changes type without warning",
        ],
        "probes": software_probes("data"),
    },
    {
        "id": "ml",
        "title": "Machine Learning Engineer",
        "family": "data",
        "keywords": [
            ("machine learning", 5), ("ml engineer", 5), ("deep learning", 4), ("model", 1),
            ("pytorch", 3), ("tensorflow", 3), ("scikit", 3), ("nlp", 3), ("computer vision", 3),
        ],
        "evidence": {"required": ["code", "commit"], "preferred": ["tests", "build"], "code_expected": True},
        "concepts": {
            "modeling": ["model", "network", "regression", "classifier", "transformer", "embedding"],
            "evaluation": ["accuracy", "precision", "recall", "f1", "validation", "cross-validation", "auc"],
            "data_preparation": ["dataset", "feature", "cleaning", "augmentation", "split", "label"],
            "deployment": ["inference", "serving", "deploy", "batch", "latency", "onnx"],
            "experiments": ["experiment", "baseline", "ablation", "hyperparameter", "seed"],
        },
        "rubrics": SOFTWARE_RUBRICS,
        "constraints": [
            "the model has to run on a CPU in under 100 milliseconds",
            "the training data doubles and half of it is mislabelled",
            "the same model must work on a new language",
        ],
        "probes": software_probes("machine learning"),
    },
    {
        "id": "devops",
        "title": "DevOps or Site Reliability Engineer",
        "family": "infrastructure",
        "keywords": [
            ("devops", 5), ("sre", 5), ("site reliability", 5), ("kubernetes", 3), ("terraform", 3),
            ("ci/cd", 3), ("infrastructure", 3), ("on-call", 3), ("observability", 3),
        ],
        "evidence": {"required": ["code", "commit"], "preferred": ["build"], "code_expected": True},
        "concepts": {
            "infrastructure_as_code": ["terraform", "cloudformation", "ansible", "iac", "provision"],
            "ci_cd": ["ci", "cd", "pipeline", "github actions", "jenkins", "deploy"],
            "containers": ["docker", "kubernetes", "container", "helm", "pod"],
            "monitoring": ["monitor", "metric", "log", "alert", "dashboard", "trace"],
            "reliability": ["slo", "sli", "uptime", "incident", "rollback", "backup"],
            "security": ["secret", "iam", "permission", "tls", "scan"],
        },
        "rubrics": SOFTWARE_RUBRICS,
        "constraints": [
            "a deployment fails halfway through and must roll back",
            "traffic triples for one hour with no extra budget",
            "the primary region becomes unavailable",
        ],
        "probes": software_probes("infrastructure"),
    },
    {
        "id": "mobile",
        "title": "Mobile Engineer",
        "family": "software",
        "keywords": [
            ("mobile", 4), ("android", 4), ("ios", 4), ("flutter", 3), ("react native", 4),
            ("swift", 3), ("kotlin", 3), ("app store", 3), ("play store", 3),
        ],
        "evidence": {"required": ["code", "commit"], "preferred": ["tests", "build"], "code_expected": True},
        "concepts": {
            "platform": ["android", "ios", "swift", "kotlin", "flutter", "react native"],
            "offline_storage": ["offline", "sqlite", "room", "core data", "cache", "sync"],
            "ui": ["screen", "layout", "navigation", "animation", "responsive"],
            "release": ["release", "app store", "play store", "version", "signing"],
            "performance": ["performance", "memory", "battery", "frame", "startup"],
            "testing": ["test", "tests", "espresso", "xctest", "widget test"],
        },
        "rubrics": SOFTWARE_RUBRICS,
        "constraints": [
            "the app is opened with no network connection",
            "the device rotates and the process is killed in the background",
            "the app has to support an older OS version",
        ],
        "probes": software_probes("mobile"),
    },
    {
        "id": "security",
        "title": "Security Engineer",
        "family": "software",
        "keywords": [
            ("security engineer", 5), ("security", 5), ("appsec", 5), ("penetration", 4),
            ("threat", 3), ("vulnerability", 4), ("secure", 2), ("cryptography", 3), ("soc", 3),
            ("authentication", 4), ("authorization", 4), ("injection", 3), ("audit", 2),
        ],
        "evidence": {"required": ["code", "commit"], "preferred": ["tests"], "code_expected": True},
        "concepts": {
            "threat_modeling": ["threat", "attack", "surface", "abuse", "risk"],
            "authentication": ["auth", "oauth", "jwt", "session", "password", "mfa"],
            "cryptography": ["encrypt", "crypto", "hash", "signature", "tls", "key"],
            "monitoring": ["monitor", "log", "alert", "detect", "audit"],
            "secure_sdlc": ["review", "sast", "dependency", "patch", "policy"],
            "testing": ["test", "fuzz", "scanner", "pentest", "regression"],
        },
        "rubrics": SOFTWARE_RUBRICS,
        "constraints": [
            "an attacker controls the input and can replay requests",
            "a dependency is disclosed as vulnerable today",
            "the same system must pass an external audit",
        ],
        "probes": software_probes("security"),
    },
    {
        "id": "design",
        "title": "Product Designer",
        "family": "design",
        "keywords": [
            ("designer", 5), ("ux", 4), ("user experience", 4), ("figma", 3), ("interaction design", 4),
            ("visual design", 4), ("design system", 3), ("user research", 3), ("prototype", 2),
        ],
        "evidence": {"required": ["resume", "artifact"], "preferred": ["job_description"], "code_expected": False},
        "concepts": {
            "user_research": ["research", "interview", "usability", "user testing", "survey"],
            "interaction_design": ["flow", "interaction", "wireframe", "prototype", "journey"],
            "visual_design": ["visual", "typography", "colour", "layout", "hierarchy"],
            "prototyping": ["prototype", "figma", "sketch", "framer", "mockup"],
            "design_systems": ["design system", "component library", "token", "pattern"],
            "accessibility": ["accessibility", "a11y", "contrast", "keyboard", "screen reader"],
        },
        "rubrics": {
            "understanding": [["brief", "goal", "user"], ["sketch", "prototype", "iteration"], ["feedback", "research", "test"]],
            "ownership": [["designed", "created", "wrote"], ["first", "then", "later"], ["revised", "changed", "refined"]],
            "design_reasoning": [["because", "reason", "chose"], ["trade", "constraint", "alternative"], ["user", "accessibility", "usability"]],
            "job_fit": [["design", "system", "component"], ["research", "user", "test"]],
        },
        "constraints": [
            "the same flow has to work for a first-time user on a small screen",
            "the team has half the time and cannot build a custom component",
            "the design must pass an accessibility review",
        ],
        "probes": claim_probes(),
    },
    {
        "id": "product",
        "title": "Product Manager",
        "family": "product",
        "keywords": [
            ("product manager", 5), ("product owner", 5), ("roadmap", 4), ("discovery", 3),
            ("user story", 3), ("prioritise", 3), ("prioritize", 3), ("priority", 3),
            ("stakeholder", 3), ("go-to-market", 3),
        ],
        "evidence": {"required": ["resume", "artifact"], "preferred": ["job_description"], "code_expected": False},
        "concepts": {
            "discovery": ["discovery", "interview", "problem", "user need", "research"],
            "prioritisation": ["prioritise", "prioritize", "roadmap", "trade-off", "scope", "backlog"],
            "metrics": ["metric", "kpi", "retention", "conversion", "north star", "experiment"],
            "stakeholders": ["stakeholder", "engineering", "design", "sales", "alignment"],
            "delivery": ["launch", "release", "deliver", "rollout", "milestone"],
        },
        "rubrics": {
            "understanding": [["problem", "user", "goal"], ["metric", "measure", "result"], ["shipped", "launched", "delivered"]],
            "ownership": [["led", "decided", "wrote"], ["first", "then", "later"], ["changed", "cut", "revised"]],
            "design_reasoning": [["because", "reason", "chose"], ["trade", "priority", "cost"], ["evidence", "data", "feedback"]],
            "job_fit": [["roadmap", "discovery", "metric"], ["stakeholder", "team", "delivery"]],
        },
        "constraints": [
            "engineering capacity is cut in half mid-quarter",
            "the main metric moves in the wrong direction after launch",
            "two important customers ask for opposite things",
        ],
        "probes": claim_probes(),
    },
    {
        "id": "writing",
        "title": "Writer or Content Strategist",
        "family": "content",
        "keywords": [
            ("writer", 5), ("editor", 4), ("editing", 4),
            ("edit", 4), ("copywriter", 5), ("content strategist", 5), ("editorial", 4),
            ("journalism", 4), ("content", 2), ("blog", 2), ("publish", 3), ("essay", 3),
            ("article", 3), ("audience", 3), ("tone", 2), ("draft", 2),
        ],
        "evidence": {"required": ["resume", "artifact"], "preferred": ["publication"], "code_expected": False},
        "concepts": {
            "research": ["research", "source", "interview", "fact-check", "reference"],
            "structure": ["structure", "outline", "narrative", "argument", "section"],
            "editing": ["edit", "revise", "cut", "proofread", "style guide"],
            "audience": ["audience", "reader", "tone", "voice", "brief"],
            "publishing": ["publish", "deadline", "cms", "seo", "distribution"],
        },
        "rubrics": {
            "understanding": [["piece", "story", "argument"], ["structure", "section", "draft"], ["audience", "reader", "purpose"]],
            "ownership": [["wrote", "edited", "researched"], ["first", "then", "later"], ["revised", "cut", "rewrote"]],
            "design_reasoning": [["because", "reason", "chose"], ["constraint", "length", "tone"], ["reader", "audience", "clarity"]],
            "job_fit": [["writing", "editing", "research"], ["audience", "brief", "deadline"]],
        },
        "constraints": [
            "the piece has to be cut to half its length",
            "the audience changes from experts to beginners",
            "a key source withdraws the day before publication",
        ],
        "probes": claim_probes(),
    },
    {
        "id": "research",
        "title": "Researcher",
        "family": "research",
        "keywords": [
            ("researcher", 5), ("research scientist", 5), ("research question", 5),
            ("research", 2), ("phd", 4), ("publication", 3), ("experiment", 3), ("study", 2),
            ("methodology", 3), ("method", 3), ("literature review", 4), ("findings", 3),
            ("qualitative", 4), ("quantitative", 4), ("hypothesis", 4), ("analyse", 3),
            ("analyze", 3), ("participants", 3),
        ],
        "evidence": {"required": ["resume", "publication"], "preferred": ["artifact"], "code_expected": False},
        "concepts": {
            "question": ["question", "hypothesis", "gap", "aim"],
            "method": ["method", "design", "sample", "protocol", "measure"],
            "analysis": ["analysis", "statistic", "coding", "model", "result"],
            "validity": ["validity", "bias", "confound", "limitation", "reliability"],
            "dissemination": ["publication", "paper", "conference", "talk", "review"],
        },
        "rubrics": {
            "understanding": [["question", "hypothesis", "study"], ["method", "sample", "measure"], ["result", "finding", "analysis"]],
            "ownership": [["designed", "ran", "wrote"], ["first", "then", "later"], ["revised", "replicated", "checked"]],
            "design_reasoning": [["because", "reason", "chose"], ["validity", "bias", "limit"], ["alternative", "trade", "sample"]],
            "job_fit": [["method", "analysis", "publication"], ["question", "evidence", "review"]],
        },
        "constraints": [
            "the sample cannot be collected again",
            "a reviewer challenges the main result",
            "the study has to be repeated by someone else from your notes",
        ],
        "probes": claim_probes(),
    },
    {
        "id": "general",
        "title": "General Candidate",
        "family": "general",
        "keywords": [
            ("graduate", 2), ("intern", 2), ("junior", 2), ("entry level", 3), ("trainee", 2),
            ("systems software", 4), ("storage engine", 4), ("embedded", 3), ("firmware", 3),
            ("compiler", 3), ("operating system", 3),
        ],
        "evidence": {"required": ["resume"], "preferred": ["code", "commit", "artifact"], "code_expected": False},
        "concepts": {
            "problem_solving": ["problem", "solve", "debug", "analyse", "analyze"],
            "communication": ["explain", "write", "present", "document", "communicate"],
            "collaboration": ["team", "review", "pair", "feedback", "handover"],
            "delivery": ["deadline", "ship", "deliver", "plan", "scope"],
            "learning": ["learn", "course", "practice", "improve", "study"],
        },
        "rubrics": CLAIM_RUBRICS,
        "constraints": [
            "the deadline moves forward by a week",
            "a teammate leaves and you inherit their part",
            "the scope doubles but the budget does not",
        ],
        "probes": claim_probes(),
    },
]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    written = 0
    for role in ROLES:
        payload = {"version": 1, **role}
        payload["detect"] = {
            "keywords": [{"word": word, "weight": weight} for word, weight in payload.pop("keywords")]
        }
        path = OUT / ("%s.json" % role["id"])
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written += 1
    print("wrote %d role configs to %s" % (written, OUT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
