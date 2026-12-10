# Research dossier — AI Interviewer track

**Read this first.** This is raw research material: sources, facts, and what they imply. It is *not*
`RESEARCH.md`. The problem statement says `RESEARCH.md` and `SOLUTION.md` must be written by you, and
that AI-drafted versions are a disqualification. Use this to skim the field, then follow the links,
form your own view, and write the file yourself in your own words.

Scope: ~60 sources across hiring science, AI-interview products, code analysis, LLM evaluation,
security, and employment law. Every claim below has a link. Where I could not verify a date or a
number, it is marked **[verify]**.

---

## 0. The one-paragraph insight

Technical interviews have spent 120 years cycling through proxies — trivia, brainteasers, whiteboard
algorithms — and each cycle collapsed when the proxy stopped predicting the job. The most valid
selection method we know is the **structured, job-analysis-derived, behaviourally anchored
interview** (r ≈ .42, the highest of any method in the 2022 re-analysis), and almost nobody runs it
because it is expensive to build per candidate. Meanwhile the actual 2025–26 crisis is not interview
quality but **candidate fraud**: proxy interviewers, invisible AI copilots, deepfakes, and résumés
with hidden prompt injections (~1% of ~200k real résumés). So the market has a hole: nobody verifies
**authorship** against the code, at scale, with evidence. That is the product.

---

## 1. Chronology

### 1900s–1980s — the trivia era
- Edison's job interviews were arcane trivia ("Where is the Sargasso Sea?"), used as a proxy for
  general knowledge. *[HackerRank, 2022](https://www.hackerrank.com/blog/past-present-future-technical-interview)*
- Mid-century: unstructured "chat" interviews dominate; validity was never measured.

### 1990s–2000s — brainteasers and the Microsoft/Google template
- Brainteasers ("how many golf balls fit in a 747") spread from Microsoft to Google and then to
  every startup that copied them. Purpose: probe reasoning under novelty, since specific tech could
  be learned on the job.
- Google's internal analysis later found brainteaser performance **did not correlate with job
  performance**; the company publicly walked away from them around 2013.
  *[Quartz, 2013](https://qz.com/378228/google-is-over-those-ridiculous-brainteasers-but-some-employees-didnt-get-the-memo)*
  *[dev.to history](https://dev.to/jotafeldmann/a-brief-history-of-tech-interviews-1618)*

### 2005–2010 — the "smart and gets things done" era
- Joel Spolsky's *Guerrilla Guide to Interviewing* and *The Phone Screen* formalised the
  "hire for aptitude, screen for passion" doctrine that shaped a generation of loops. (Widely cited;
  see [Joel on Software](https://www.joelonsoftware.com/2006/10/25/the-guerrilla-guide-to-interviewing-version-30/) **[verify URL]**.)
- Google's internal "unpuzzling" analysis and the famous claim that GPAs/transcripts didn't predict
  performance pushed the industry toward work-sample thinking.

### 2010–2015 — whiteboards and algorithms
- Standardisation: the same algorithmic loop applied to every candidate, run by a hiring committee.
- "Data-driven hiring" becomes doctrine, but the data is mostly *interviewer scores*, not job
  performance.
- **2015: LeetCode is founded** and becomes the de facto SAT for programmers; prep and interview
  problems co-evolve into a self-reinforcing equilibrium.
  *[Wikipedia](https://en.wikipedia.org/wiki/LeetCode)* *[30-year arc](https://techinterview.org/post/3233474771/brainteasers-leetcode-takehomes-30-year-arc)*

### 2017–2019 — the backlash
- 2017: engineers publicly confess they'd fail their own whiteboard interviews (the "coding sins"
  tweetstorm). *[The Outline, 2017](https://theoutline.com/post/1166/programmers-are-confessing-their-coding-sins-to-protest-a-broken-job-interview-process)*
- 2018: a Dice survey found 42% of developers named the whiteboard as the most dreaded part of
  hiring. *[Dice, 2018](https://insights.dice.com/2018/10/17/whiteboard-interview-tech-pros-survey/)*
- 2018: Amazon scraps an internal recruiting model that penalised women's résumés — the canonical
  example of a hiring model learning the wrong signal. *[Reuters, 2018](https://www.reuters.com/article/us-amazon-com-jobs-automation-insight-idUSKCN1MK08G)*
- **2019: EPIC files an FTC complaint against HireVue**, alleging opaque, unvalidated algorithmic
  video scoring. *[EPIC](https://epic.org/documents/in-re-hirevue/)*

### 2020–2022 — remote hiring, asynchronous video, and the first retreat
- COVID moves interviews online; **asynchronous video interviews (AVI)** scale screening.
- **Jan 2021: HireVue removes facial analysis from all new assessments**, after years of criticism
  and its own audit. *[HireVue press release](https://hirevue.com/press-release/hirevue-drops-facial-monitoring-amid-a-i-algorithm-audit)* *[Wired](https://www.wired.com/story/job-screening-service-halts-facial-analysis-applicants/)*
- Research converges on a damning finding for AVIs: verbal content predicts interview performance;
  facial/voice features add little, and personality inference from video converges only weakly with
  human ratings (r ≈ .29 in one study). *[Computers in Human Behavior, 2023](https://sciencedirect.com/science/article/pii/S074756322300479X)*
- **2022: Sackett, Zhang, Berry & Lievens re-analyse 100 years of selection research** and deflate
  almost every validity estimate. Structured interviews come out **top-ranked at ~.42**; unstructured
  interviews fall to **~.19**. *[Psychological Bulletin / PubMed](https://pubmed.ncbi.nlm.nih.gov/34968080/)*
  *[summary table](https://annualreviews.org/content/table/10.1146/annurev-orgpsych-020924-072127.t1)*
- **Sept 2022**: a large AVI study shows LLMs can rate interview performance from transcripts, but
  with the usual caveats (validity/reliability/fairness all partial).
  *[VU Amsterdam PDF](https://research.vu.nl/files/382311438/Can_Large_Language_Models_Assess_Personality_From_Asynchronous_Video_Interviews_A_Comprehensive_Evaluation_of_Validity_Reliability_Fairness_and_Rating_Patterns.pdf)*

### 2023 — regulation catches up
- **May 2023**: EEOC technical guidance — an algorithmic tool with **adverse impact** violates Title
  VII unless it is job-related and consistent with business necessity.
  *[EEOC](https://eeoc.gov/laws/guidance/select-issues-assessing-adverse-impact-software-algorithms-and-artificial)*
- **Jul 2023**: NYC Local Law 144 enforcement begins — annual independent **bias audit** + published
  summary + candidate notice for "automated employment decision tools".
  *[NYC DCWP](https://www.nyc.gov/site/dca/about/automated-employment-decision-tools.page)*
- **Aug 2023**: *EEOC v. iTutorGroup* settles for **$365,000** — the first AI-hiring discrimination
  settlement; software auto-rejected women ≥55 and men ≥60.
  *[EEOC](https://www.eeoc.gov/newsroom/itutorgroup-pay-365000-settle-eeoc-discriminatory-hiring-suit)*
- **Dec 2023**: EU AI Act political agreement; recruitment/selection systems land in **Annex III,
  high-risk**.

### 2024 — the AI-interview market forms
- **May 2024**: Colorado AI Act (SB 24-205) — duty of care, impact assessments, algorithmic
  discrimination.
- **Aug 2024**: Illinois HB 3773 amends the Human Rights Act to cover AI-driven employment decisions
  (effective **1 Jan 2026**), with notice obligations.
  *[Ogletree](https://ogletree.com/insights-resources/blog-posts/illinois-steps-up-ai-regulation-in-employment-key-takeaways-for-employers/)*
- **Sept 2024**: Mercor's AI interviewer has vetted ~300k candidates; $250M valuation.
  *[Forbes](https://forbes.com/sites/alexkonrad/2024/09/18/mercor-ai-interviewer-reaches-250-million-valuation)*
- Academic scrutiny of "AI interviewer" as a method begins in earnest — modular LLM interviewers for
  semi-structured psychological interviews, and comparisons of AI-led vs human-led chat interviews.
  *[Nature Sci. Reports, 2026](https://nature.com/articles/s41598-026-46517-7)*
  *[arXiv, 2026](https://arxiv.org/abs/2610.23149)*

### 2025 — scale, and the fraud counter-wave
- **Apr–May 2025**: HackerRank ships an "AI Interviewer"; CodeSignal ships AI-assisted and AI-led
  interview modes; Karat launches "NextGen" human+AI interviewing. The category mainstreams.
  *[HackerRank release notes](https://www.hackerrank.com/release/april-2025)*
  *[Karat](https://karat.com/)*
- **Jul 2025**: Nikkei reports hidden prompt injections in résumés; the "white text" attack becomes
  public. *[summary](https://www.searchenginejournal.com/prompt-injection-just-proved-something-seo-has-known-for-25-years/586405/)*
- **Sept 2025**: University of Chicago + Erasmus field study, ~67,000 applicants, ~50 roles: AI-led
  interviews increased offers (+12%), offer-to-start (+18%), and retention, and applicants were
  **71% more likely** to rate the experience positively; AI interviews covered a median of 9 topics
  vs 5 for recruiters. *[The Batch summary](https://deeplearning.ai/the-batch/study-shows-ai-agent-interviewers-improve-hiring-retention-in-customer-service-jobs)*
  *[SSRN paper](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=5395709)*
- **Sept 2025**: Thinking Machines publishes "Defeating Nondeterminism in LLM Inference" — inference
  is not bitwise reproducible even at temperature 0, because of reduction-order and batching effects,
  and the fix is kernel-level determinism, not seeding.
  *[Thinking Machines](https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/)*
  *[earlier analysis](https://arxiv.org/html/2408.04667v5)*
- **Dec 2025**: NY State Comptroller audit of Local Law 144 enforcement concludes it is
  **"ineffective"**; DCWP reviewed 32 posted bias audits and found one violation.
  *[Comptroller](https://osc.ny.gov/state-agencies/audits/2025/12/02/enforcement-local-law-144-automated-employment-decision-tools)*

### 2026 — fraud is the story, not interview quality
- **A large real-world measurement: ~1% of 196,682 résumés contain hidden prompt injections**, and
  prevalence is rising; single- and multi-injection settings both work against LLM screeners.
  *[arXiv](https://arxiv.org/html/2606.27287)* *[measurement paper](https://www.alphaxiv.org/abs/2605.28999)*
  *[ResumeShield](https://arxiv.org/abs/2609.20188)*
- **Deepfake and proxy-candidate fraud scales.** Pindrop reports DPRK-linked applicants rising from
  **1 in 343 to 1 in 47** year-on-year (~630%), with ~1 in 4 using deepfakes in live interviews.
  *[Pindrop](https://www.pindrop.com/resources/report/fake-job-candidates)*
  *[The Register](https://theregister.com/security/2026/09/18/north-koreas-fake-job-interviews-infected-30000-devices/5297461)*
- **AI copilots are the default candidate strategy.** Cluely, Interview Coder, Final Round, Parakeet,
  LockedIn; vendor audits claim large shares of AI-conducted interviews contain assisted cheating.
  Treat vendor numbers as marketing, but the tooling is real.
  *[overview](https://interviewersignal.com/blog/ai-interview-cheating-tools-explained)*
  *[detection claims](https://honorlock.com/blog/interview-fraud-prevention)*
- **Candidate perception is lukewarm**: Greenhouse reports ~63% of job seekers have faced an AI
  interview and "most haven't had a good one". *[Greenhouse](https://greenhouse.com/newsroom/63-of-job-seekers-have-faced-an-ai-interview-most-havent-had-a-good-one-yet)*
- **EU AI Act high-risk obligations for Annex III were pushed from 2 Aug 2026 to 2 Dec 2027** by
  Regulation (EU) 2026/1744; Article 50 transparency obligations still bite on 2 Aug 2026. **[verify]**
  *[summary](https://knowledge-foundry.com/regulations/eu-ai-act-high-risk-ai-in-employment)*
  *[contrarian summary](https://fontvera.eu/intelligence/eu-ai-act-august-2026-deadline-requirements)*
- **Micro1 hits a $4B valuation** on an AI-interviewer-to-data-marketplace pipeline. *[Forbes](https://forbes.com/sites/annatong/2026/09/22/this-25-year-old-raised-over-100-million-for-his-ai-data-startup-at-a-4-billion-valuation)*

---

## 2. What the science says actually predicts job performance

| Method | Validity (Sackett 2022 re-analysis) | Takeaway for you |
|---|---|---|
| **Structured interview** | **~.42 — top ranked** | Your output should *be* a structured interview, not a conversation |
| Job knowledge tests | ~.40 | Explaining your own code is a job-knowledge test |
| Work sample tests | ~.33–.54 (older estimates higher) | "Extend this project" = work sample; level 4 |
| Unstructured interview | **~.19** | The default AI interview is this, automated |
| Years of experience | ~.10–.18 | Résumé length must not lift anyone — the rubric says so |

Sources: *[Sackett et al. 2022](https://pubmed.ncbi.nlm.nih.gov/34968080/)*,
*[review table](https://annualreviews.org/content/table/10.1146/annurev-orgpsych-020924-072127.t1)*,
*[Schmidt & Hunter 1998 baseline](https://doi.apa.org/doi/10.1037/0033-2909.124.2.262)*.

**The mechanism behind structure:** job analysis → defined competencies → the *same* questions for
everyone → **behaviourally anchored rating scales (BARS)** where each score point is described by
observable behaviour → multiple independent raters → aggregation. BARS is what makes scoring
replicable between raters. *[BARS explainer](https://letscatapult.org/resources/glossary/bars/)*
*[ETS methods paper](https://onlinelibrary.wiley.com/doi/full/10.1002/ets2.12152)*

**Implication:** your four-level scale *is* a BARS ladder if and only if each level has an observable
criterion tied to the candidate's own code. The problem statement gives you the ladder; you supply
the anchors. That's the difference between an opinion and a measurement.

---

## 3. The learning-science basis for the skill scale

The four levels map cleanly onto established constructs:

| Level | Construct | Literature |
|---|---|---|
| 1 "what it does" | Declarative knowledge / recall | — |
| 2 "how it works" | **Self-explanation** — explaining mechanisms to oneself | Chi et al., 1989/1994: high self-explainers solve 78% vs 61% of problems; the gap widens on harder items *[PDF](https://mrbartonmaths.com/resourcesnew/8.%20Research/Self%20explanations/Self%20Explaining%20(Chi).pdf)* |
| 3 "why the trade-off" | **Elaborative interrogation** — asking "why is this true?" | O'Reilly et al., 1998: self-explanation beat elaborative interrogation and repetition on cued recall *[PubMed](https://pubmed.ncbi.nlm.nih.gov/9769186)* |
| 4 "extend it" | **Transfer** — near vs far, per Barnett & Ceci's taxonomy | Barnett & Ceci, 2002, *Psych. Bulletin* 128:612–637, 3,850+ citations *[PDF](https://pdf.retrievalpractice.org/transfer/Barnett_Ceci_2002.pdf)* |

Consequences:
- **Level 2 is answerable by anyone who read the code**, so it is weak evidence of authorship.
- **Level 3 requires having made the decision** — this is where ownership separates.
- **Level 4 is a transfer test**, the strongest and the hardest to fake; also the most job-relevant.
- Socratic scaffolding research shows LLM tutors tend to **"reveal"** rather than scaffold
  (*scaffolding collapse*), which is exactly the failure mode of an interviewer that answers its own
  question. *[Socratic tutor evaluation](https://arxiv.org/pdf/2611.20061)* *[scaffolding collapse](https://arxiv.org/html/2607.19371v1)*
- LLM question generation *can* hit targeted cognitive levels (Bloom-style prompting works), which
  supports generating level-2/3/4 probes deliberately rather than hoping.
  *[Bloom-level QG](https://arxiv.org/html/2408.04394v1)* *[evaluation](https://aclanthology.org/2024.bea-1.1.pdf)*

---

## 4. How machines read code (and why RAG is not enough)

| Approach | Evidence | Verdict for you |
|---|---|---|
| **Vector RAG over chunks** | CodeRAG-Bench: retrieval helps, but gains are modest and highly sensitive to the retriever; "relevant" ≠ "sufficient" context *[arXiv](https://arxiv.org/abs/2406.14497)* | Fine for résumé↔JD matching; not for line-exact claims |
| **Structural graphs** | RepoGraph (ICLR 2025): a repository-level graph of defs/refs/imports materially improves repo-level tasks; line-level granularity *[PDF](https://proceedings.iclr.cc/paper_files/paper/2025/file/4a4a3c197deac042461c677219efd36c-Paper-Conference.pdf)*; independent "no embeddings, no LLM" AST graph servers exist *[example](https://github.com/MartinCastroAlvarez/repo-graph-mcp)* | ✅ Primary substrate |
| **Code property graphs** | Joern/CodeQL: AST + control flow + data flow, queryable; no compilation needed for Joern *[Joern docs](https://docs.joern.io/code-property-graph)* *[CPG overview](https://itechfaqs.com/enhancing-code-analysis-with-code-graphs-uses-tools-and-trade-offs)* | ✅ Use for "why" questions (locking, error paths, data flow) |
| **Clone detection** | MOSS (winnowing), JPlag (token-based), Dolos (tree-sitter, ~30 languages) *[Dolos](https://dolos.ugent.be/docs/)* *[history](https://codequiry.com/blog/a-short-history-of-ai-generated-code-detection)* | ✅ Cheap plagiarism/copy signal |
| **Authorship attribution** | Long literature; stylometry + commit metadata; but attribution is probabilistic and adversarial *[survey](https://www.mdpi.com/2073-431X/15/11/843)* | ⚠️ Use as *signal with a declared threshold*, never as the verdict |
| **Fabricated git history** | Virus Bulletin 2026: metadata-only method separates fabricated from ~10k legitimate commits *[abstract](https://virusbulletin.com/conference/vb2026/abstracts/manufactured-credibility-detecting-fabricated-git-history-active-software-supply-chain-campaign/)*; a case study shows commit flags can be forged *[forensics note](https://peritinformatic.com/en/blog/historial-de-git-como-prueba/)* | ✅ History is evidence **and** attack surface |

Also relevant: clone detectors fail on competitive-programming-style code, and LLM-rewritten code
defeats token/AST matching. So **similarity is a weak instrument**; *behavioural* verification
(questions only an author can answer) is the strong one.

---

## 5. The product landscape (as of late 2026)

| Segment | Players | What they do | Weakness you can exploit |
|---|---|---|---|
| **Enterprise AVI** | HireVue, Modern Hire, Harver, Vervoe, XOR | Recorded video + ML scoring | Dropped facial analysis; scored on delivery, not code |
| **AI interview agents** | Micro1 (Zara), Mercor, Apriora, Paradox, Eightfold | Conversational screen, transcript + report | Questions generated from *self-reported skills*, not from the code they claim |
| **Technical assessment** | HackerRank, CodeSignal, Codility, Karat, CodeSubmit | Tests, live pair programming, AI interviewer modes | Job-relevant but **synthetic**; nothing about the candidate's own repos |
| **Proctoring / fraud** | Honorlock, InterviewGuard, Pindrop, Persona | Identity, deepfake, copilot detection | Verifies *who* is speaking, not *whether they wrote the code* |
| **Sourcing** | SeekOut, GitHub sourcing tools | Find candidates by public repos | Human still reads the code |

**The empty quadrant:** *verify authorship of the specific claimed work, from the code, with
citable evidence, and then interview from that evidence.* Nobody in the table does it. The
fraud vendors verify identity; the assessment vendors verify skill; the interview vendors verify
conversation. Your thesis is that **identity ≠ skill ≠ authorship**, and authorship is the one the
résumé is actually asserting.

---

## 6. Why LLMs make bad judges (and what to do instead)

Documented biases in LLM-as-a-judge:
- **Verbosity bias** — longer answers win *[Justice or Prejudice?](https://arxiv.org/html/2410.02736v1)*
- **Position bias** — first/last slot wins *[ACL 2025](https://aclanthology.org/2025.ijcnlp-long.18.pdf)*
- **Self-preference** — a model favours its own generations *[PDF](https://arxiv.org/pdf/2604.22891)*
- **Style/format bias** — confident, well-formatted prose scores higher regardless of content
- **Calibration drift** — the same judge shifts over a session

And a 2026 systematic evaluation found judges can be *reliable without being valid* — consistent
scores on the wrong construct. *[arXiv 2606.19544](https://arxiv.org/html/2606.19544v1)*

This is the scientific justification for the architecture choice: **if the LLM emits the score, you
inherit verbosity + style bias, which directly violates the fairness requirement** ("a genuine author
who answers nervously, briefly or in imperfect English should get the same result"). If instead the
LLM only extracts atomic propositions from an answer and a rule engine scores coverage against
pre-computed code facts, bias has nowhere to enter.

Related: **claim verification** has a mature pattern — decompose into atomic claims, attach evidence,
assign Supported / Refuted / Not Enough Evidence. *[Survey](https://arxiv.org/html/2407.02351v2)*
*[FactDetect](https://arxiv.org/html/2407.18367v1)*. Your brief is exactly this task, with the twist
that the evidence is a git repo. Three verdicts map to the harness's `verified` / `contradicted` /
`unverifiable`.

---

## 7. Reproducibility is an inference problem, not a prompt problem

- Temperature 0 does **not** give determinism: batching changes reduction order in GPU kernels, and
  the same prompt can yield different tokens run to run.
  *[Thinking Machines, Sept 2025](https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/)*
  *[analysis](https://arxiv.org/html/2408.04667v5)* *[Microsoft llm-42 docs](https://github.com/microsoft/llm-42/blob/main/docs/advanced_features/deterministic_inference.md)*
- Constrained decoding guarantees *structure*, not *truth*: a schema-valid JSON can still be
  hallucinated. *[guidance/llguidance](https://github.com/guidance-ai/llguidance)* *[benchmark](https://arxiv.org/html/2501.10868v1)*
- Therefore: determinism in a judged system comes from **(a) not calling the model on the hot path,
  (b) caching every call content-addressed, (c) canonical, sorted serialisation**. The harness's
  `repro` command compares replies exactly, so this is testable, not aspirational.

---

## 8. Prompt injection: the two boundaries the problem statement names

- **Indirect prompt injection** was coined by Greshake et al. (2023): untrusted content that carries
  instructions, executed by the model that reads it.
  *[risk atlas entry](https://riskatlas.principle.sg/cases/greshake-indirect-injection)*
- **In hiring, it is not hypothetical.** ~1% of ~200k real résumés contain hidden injections
  (white text, zero font, metadata); attackers also target peer review and other AI readers.
  *[arXiv 2606.27287](https://arxiv.org/html/2606.27287)* *[ResumeShield](https://arxiv.org/abs/2609.20188)*
- Defenses that actually reduce risk, in ascending strength:
  1. **Spotlighting / delimiting** — mark untrusted spans, never place them in an instruction slot
     *[Hines et al.](https://arxiv.org/pdf/2403.14720)*
  2. **Instruction hierarchy** — system > developer > user > tool/data priority training
     *[OpenAI](https://arxiv.org/abs/2404.13208)*
  3. **Architectural containment (CaMeL)** — treat the model as an untrusted planner; a separate,
     capability-limited interpreter executes only whitelisted operations
     *[arXiv 2503.18813](https://arxiv.org/html/2503.18813v1)*
  4. **Ingestion sanitation** — strip invisible characters, zero-width, tiny fonts, HTML comments
- Key insight for your build: *any* defense that relies on the model "ignoring" the text is
  probabilistic. The deterministic version is that **the repo text never reaches a prompt as
  instructions at all** — you extract code facts into typed records with `(path, lines)` provenance,
  and only those records enter the model's context.

---

## 9. Legal and normative constraints (why "fair" is a hard requirement)

| Instrument | Obligation | Consequence for the design |
|---|---|---|
| **EEOC (2023)** | Adverse impact ⇒ must be job-related, business necessity | Score only job-relevant constructs; document the link |
| **NYC LL 144 (2023)** | Annual independent bias audit; publish results; notify candidates | Keep an audit trail; no protected attributes as features |
| **Illinois HB 3773 (eff. Jan 2026)** | No discriminatory effect; notice when AI is used | Name/gender/college/location must be unrepresentable inputs |
| **Colorado AI Act (2024, eff. 2026)** | Duty of care, impact assessments, risk programme | Declared heuristics + logging = your "impact assessment" |
| **EU AI Act Annex III 4(a)** | Recruitment/selection AI = high-risk; human oversight, logging, transparency; dates shifted to Dec 2027 **[verify]** | Human-in-the-loop is the *default*, not a feature |
| **GDPR Art. 22** | Right not to be subject to solely automated decisions with significant effects; human intervention, contest, explanation | `Inconclusive` + evidence trail + human decision = compliant shape |

Sources: *[EEOC guidance](https://eeoc.gov/laws/guidance/select-issues-assessing-adverse-impact-software-algorithms-and-artificial)*,
*[NYC DCWP](https://www.nyc.gov/site/dca/about/automated-employment-decision-tools.page)*,
*[Comptroller audit](https://osc.ny.gov/state-agencies/audits/2025/12/02/enforcement-local-law-144-automated-employment-decision-tools)*,
*[Illinois](https://ogletree.com/insights-resources/blog-posts/illinois-steps-up-ai-regulation-in-employment-key-takeaways-for-employers/)*,
*[EU AI Act employment](https://knowledge-foundry.com/regulations/eu-ai-act-high-risk-ai-in-employment)*,
*[GDPR Art 22](https://gdpr-info.eu/art-22-gdpr/)*.

**Design reading:** the regulation converges on four properties — *job-relatedness, transparency,
human oversight, and auditability*. Your report format already demands all four (job_fit per
requirement, evidence everywhere, Inconclusive, heuristics declared). So compliance and the rubric
point the same way. Say that in SOLUTION.md; it's a strong argument.

---

## 10. Failure modes of AI interviews, from the literature

1. **Judging delivery, not knowledge.** AVI research: verbal content dominates; visual/voice add
   little and invite bias. *[CHB 2023](https://sciencedirect.com/science/article/pii/S074756322300479X)*
2. **Weak construct validity.** LLM personality ratings from video converge only r ≈ .29 with human
   ratings. *[UCT study](https://open.uct.ac.za/items/d1ae0bad-3838-429a-b50a-17cb1f2e9ec9)*
3. **Unstructured drift.** Without a fixed question set and anchored rubric, interviews become
   .19-validity chats. *[Sackett](https://pubmed.ncbi.nlm.nih.gov/34968080/)*
4. **Scaffolding collapse.** LLM interviewers/tutors leak answers and lose the thread over turns.
   *[arXiv](https://arxiv.org/html/2607.19371v1)*
5. **Gaming.** Candidates already run copilots; AVI-specific AI cheating is studied and effective.
   *[IJSA](https://onlinelibrary.wiley.com/doi/full/10.1111/ijsa.12491)*
6. **Applicant backlash.** Majority of candidates have now met an AI interview and rate it poorly on
   fairness/relevance. *[Greenhouse](https://greenhouse.com/newsroom/63-of-job-seekers-have-faced-an-ai-interview-most-havent-had-a-good-one-yet)*
   *[cross-cultural study](https://onlinelibrary.wiley.com/doi/full/10.1002/hrm.22303)*

Counter-evidence worth citing for balance: the UChicago/Erasmus field study found AI-led interviews
*improved* offer rates, starts, retention, and applicant satisfaction in high-volume entry-level
hiring — but the authors explicitly limit the claim to that setting.
*[The Batch](https://deeplearning.ai/the-batch/study-shows-ai-agent-interviewers-improve-hiring-retention-in-customer-service-jobs)*

---

## 11. Gap analysis → what your system should do that nobody does

| Observed gap | Source | Your move |
|---|---|---|
| Vendors verify identity or skill, never **authorship** | §5 | Verify claims against code + history first; interview second |
| AI interviews are **unstructured conversation**, the low-validity form | §2 | Compile a structured interview per candidate: fixed areas, anchored levels, budgeted plan |
| Questions come from **self-reported skills**, not the repo | §5 | Generate probes from specific code artifacts; each probe carries its rubric |
| LLM judges inherit **verbosity/style bias**, which the rules forbid | §6 | LLM extracts propositions; rules score; fluency is never a feature |
| "Determinism" is claimed via temperature 0, which is false | §7 | Compile at prep, cache by content hash, canonical serialisation, `repro` green |
| Repo text is treated as **trusted context** | §8 | Typed extraction with provenance; untrusted text never in an instruction position |
| Heuristics are hidden | §9 | Emit every threshold in `heuristics[]` with raw value and source |
| No calibrated **abstention** | §6, §9 | `Inconclusive` as a first-class outcome with an explicit evidence threshold |
| Ranking is vibes | — | Lexicographic, deterministic, uncertainty-aware ordering over report fields |

---

## 12. Design decisions this research supports (the "why chosen / why rejected" table)

| Decision | Chosen because | Rejected alternative and why |
|---|---|---|
| Structural code map + git forensics as substrate | RepoGraph/Joern evidence; line-exact citations required by harness | Vector RAG: fuzzy, cannot guarantee line-exact quotes |
| Compile the interview at `start` | 20 s/turn; determinism; BARS needs pre-anchored questions | Per-turn agent loop: latency, drift, non-determinism |
| Question + rubric co-generation | LLM QG works at targeted cognitive levels; grading then needs no judge | Holistic LLM scoring: verbosity/style bias, violates fairness |
| Deterministic scoring rules | LLM-judge bias literature; EEOC/LL144 auditability | Fine-tuned judge: cost, no explainability, still biased |
| `Inconclusive` band | Selective prediction / abstention literature; "false accusations cost more" | Forcing a binary verdict: unfair, and explicitly penalised |
| Local small model, narrow calls | Efficiency points; T4 constraint; injection containment | 7B+ free-form: slow, uncontained, unquotable |
| Docker, offline, pinned | Reproducibility requirement; `--network none` enforced | Hosted API: forbidden; notebook-only: 12 GB RAM limit |

---

## 13. Things to verify before you write RESEARCH.md

- [ ] Exact wording and effective dates of the EU AI Act delay (Reg. 2026/1744) — the sources disagree.
- [ ] Whether HackerRank/CodeSignal AI interviewer products generate questions from a codebase or
      only from role/skill metadata (read their docs, not the blog).
- [ ] HireVue's current audit disclosures — what they publish now vs 2021.
- [ ] Whether any vendor already does repo-authorship verification (I found none; check
      CodeSignal's "AI-assisted" positioning and Mercor's "portfolio" claims).
- [ ] The AVI cheating paper's effect sizes, if you want to quote numbers.
- [ ] Local numbers you must produce yourself: model choice on a T4, tokens/turn, latency, VRAM.

---

## 14. Reading order if you only have two hours

1. Sackett 2022 (abstract + table) — why structure wins.
2. HackerRank's history post — the 120-year cycle.
3. The Batch summary of the 67k-applicant field study — the strongest pro-AI-interview evidence.
4. Resume prompt-injection measurement paper — the threat you are actually solving.
5. LLM-judge bias paper — why the model must not score.
6. Thinking Machines nondeterminism post — why `repro` is an architecture problem.
7. Joern CPG docs + RepoGraph — how to read a repo without embeddings.
8. Barnett & Ceci taxonomy — why level 4 is the real test.
