import {
  ArrowRightIcon, ArrowUpRightIcon, CheckCircleIcon, MinusCircleIcon, FileCodeIcon, SealCheckIcon, InfoIcon,
  BriefcaseIcon,
  CaretDownIcon,
  CaretRightIcon,
  ChatCircleTextIcon,
  DownloadSimpleIcon,
  FileTextIcon,
  GitBranchIcon,
  ScalesIcon,
  ShieldCheckIcon,
  SquaresFourIcon,
} from "@phosphor-icons/react"
import { useNavigate, useParams } from "react-router-dom"
import { CitationModal } from "../components/CitationModal"
import { EmptyState } from "../components/EmptyState"
import { EvidenceChip } from "../components/EvidenceChip"
import { IntegrityPanel } from "../components/IntegrityPanel"
import { SkillGauge } from "../components/SkillGauge"
import { VerdictBadge } from "../components/VerdictBadge"
import { Button } from "../components/ui/button"
import { useCitationModalController } from "../controllers/useCitationModalController"
import { useReportController } from "../controllers/useReportController"
import { formatFullDate, parseIsoTimestamp } from "../lib/date"
import { formatModeLabel, formatVerdictLabel, normalizeVerdictKey } from "../lib/verdict"

import { IconContext } from "@phosphor-icons/react"
import { capitalizeFirst, selectReport, ruleValue } from "../lib/report"
import { classifyCitationKind, formatEvidenceChipLabel } from "../lib/citations"
import "./report.css"

function meter(count:number,filled:number) {
  return <div className="meter" aria-hidden="true">{Array.from({length:count},(_,i)=><i key={i} className={i<filled?"filled":""}/>)}</div>
}
const TABS = [
  { key: "overview", label: "Overview", icon: SquaresFourIcon },
  { key: "evidence", label: "Evidence & claims", icon: FileTextIcon },
  { key: "job_fit", label: "Job fit", icon: BriefcaseIcon },
  { key: "transcript", label: "Transcript", icon: ChatCircleTextIcon },
  { key: "integrity", label: "Integrity & rules", icon: ShieldCheckIcon },
] as const

export function ReportPage() {
  const { runId = "" } = useParams()
  const navigate = useNavigate()
  const ctrl = useReportController(runId)
  const citation = useCitationModalController("run", runId, ctrl.detail)

  if (ctrl.isLoading) {
    return (
      <div className="space-y-5" aria-busy="true">
        <div className="h-12 w-72 animate-pulse rounded-lg bg-card" />
        <div className="h-[240px] animate-pulse rounded-xl border border-border bg-card" />
        <div className="h-[220px] animate-pulse rounded-xl border border-border bg-card" />
      </div>
    )
  }

  if (ctrl.errorMessage || !ctrl.detail) {
    return (
      <EmptyState
        title="Report not found"
        description={ctrl.errorMessage || "This run could not be loaded from the local workspace."}
        actionLabel="Back to runs"
        onAction={() => navigate("/runs")}
        secondaryLabel="New interview"
        onSecondary={() => navigate("/new")}
      />
    )
  }

  const { run,report,turns,created,sources,validation } = ctrl.detail
  const {
    projects,
    unlinkedProjects,
    unlinkedClaimsCount,
    jobFitTurnsCount,
    hasAnySkillLevel,
    claims,
    requirements,
    assessed,
    rules,
    reader,
    valid,
    duration,
    title,
  } = selectReport(ctrl.detail)
  const {dispatch,view}=ctrl
  const {section}=view
  const integrity = ctrl.detail.integrity ?? report.integrity ?? null
  const practiceRun = Boolean(run.practice || integrity?.practice)
  const visibleRules=rules.filter(r=>r.section===section)
  const input=report.ingestion?.resume
  const notes=[...(input?.warnings??[]),...(reader?.warnings??[])]
  const certificate=valid==null?"unavailable":valid?"valid":"invalid"
  const summary=report.certificate_summary
  const allValid=!!summary?.total && summary.valid===summary.total
  const verdictKey=normalizeVerdictKey(report.verdict)
  const verified=claims.filter(c=>c.status==="verified").length
  const best=assessed[0]
  const claim=claims.find(c=>c.id===view.claimId)??claims[0]
  const refs=claim?.evidence?.filter(e=>classifyCitationKind(e)!=="resume")??[]
  const resume=claim?.evidence?.find(e=>classifyCitationKind(e)==="resume")
  const turn=turns.find(t=>t.number===view.turn)??turns[0]
  const open=citation.openCitation
  return (
    <IconContext.Provider value={{weight:"fill",size:16}}>
    <div className="report-view">
      {/* Header */}
      <header className="mb-5 flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-[24px] font-semibold tracking-[-0.55px] text-foreground">
              {run.candidate || run.id}
            </h1>
            <VerdictBadge verdict={verdictKey} label={formatVerdictLabel(verdictKey, report.verdict)} variant="pill" />
          </div>
          <p className="mt-1 text-[13px] text-muted-foreground">
            {title} · {formatModeLabel(run.interview_mode || run.mode)} · {formatFullDate(parseIsoTimestamp(created))}{duration && " · "+duration}
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <Button variant="outline" size="sm" onClick={() => navigate("/compare")}>
            <ScalesIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Compare
          </Button>
          <div className="relative">
            <Button
              size="sm"
              onClick={() => ctrl.setExportMenuOpen(!ctrl.view.exportMenuOpen)}
              className="bg-ev-accent text-white hover:bg-ev-accent-hover"
            >
              Export report
              <CaretDownIcon weight="fill" className="ml-1.5 h-3 w-3" aria-hidden="true" />
            </Button>
            {ctrl.view.exportMenuOpen && (
              <div className="absolute right-0 z-30 mt-2 w-48 rounded-lg border border-border bg-popover p-1 shadow-xl">
                <a
                  href={ctrl.bundleUrl()}
                  download={`${run.id}-bundle.zip`}
                  onClick={() => ctrl.setExportMenuOpen(false)}
                  className="flex items-center gap-2 rounded-md px-3 py-2 text-[13px] text-foreground hover:bg-secondary"
                >
                  <DownloadSimpleIcon weight="fill" className="h-3.5 w-3.5 text-ev-lav" />
                  Report bundle (.zip)
                </a>
                {["report.json", "brief.json", "transcript.json", "notes.json", "meta.json"].map((file) => (
                  <a
                    key={file}
                    href={ctrl.fileUrl(file)}
                    download={file}
                    onClick={() => ctrl.setExportMenuOpen(false)}
                    className="block rounded-md px-3 py-1.5 text-[12.5px] text-muted-foreground hover:bg-secondary hover:text-foreground"
                  >
                    {file}
                  </a>
                ))}
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Tabs */}
      <nav className="mb-6 flex gap-1 overflow-x-auto border-b border-border" aria-label="Report sections">
        {TABS.map(({ key, label, icon: Icon }) => {
          const active = ctrl.view.activeTab === key
          return (
            <button
              key={key}
              type="button"
              aria-current={active ? "page" : undefined} onClick={() => ctrl.selectTab(key)}
              className={`inline-flex shrink-0 items-center gap-2 border-b-2 px-3 py-2.5 text-[13.5px] font-medium transition-colors ${
                active
                  ? "border-ev-violet text-foreground"
                  : "border-transparent text-muted-foreground hover:text-foreground"
              }`}
            >
              <Icon weight="fill" className={`h-4 w-4 ${active ? "text-ev-lav" : ""}`} aria-hidden="true" />
              <span>{label}</span>
            </button>
          )
        })}
      </nav>

      {ctrl.view.activeTab === "overview" && <>
        <div className="report-split">
          <section className="panel">
            <div className="spread"><h2>Skill levels</h2><button onClick={()=>ctrl.selectTab("transcript")}>View transcript <ArrowRightIcon/></button></div>
            <div className="gauges">{Object.entries({ownership:"Ownership", understanding:"Understanding",design_reasoning:"Design reasoning"}).map(([key,label])=>{
              const skill=report.skills?.[key]
              const n=skill?.evidence?.find(e=>e.turn != null)?.turn
              return <SkillGauge key={key} label={label} level={skill?.level ?? null} sourceLabel={n ? "Question "+n : undefined} onSourceClick={n ? ()=>dispatch({type:"SELECT_TURN",number:n}) : undefined}/>
            })}</div>
            {!hasAnySkillLevel && (
              <p className="mt-4 text-[12.5px] leading-relaxed text-muted-foreground">
                {turns.length > 0
                  ? `${turns.length} ${turns.length === 1 ? "turn was" : "turns were"} recorded, but no answer reached the rubric threshold for Level 1. Not assessed is not a score of zero.`
                  : "No interview answers were recorded."}
              </p>
            )}
          </section>
          <section className="panel">
            <div className="spread"><h2>Job fit</h2><button onClick={()=>ctrl.selectTab("job_fit")}>All requirements <ArrowRightIcon/></button></div>
            <p className="fit-count"><strong>{assessed.length} of {requirements.length}</strong> requirements assessed <span className="muted">— coverage, not a fit score</span></p>
            {meter(requirements.length,assessed.length)}
            {best ? <>
              <div className="spread mt-[28px]"><h3>{best.heading || best.detail}</h3><span className="text-ev-lav shrink-0">Level {best.level} of 4 on this requirement</span></div>
              <p className="mt-2 muted">{best.reason || (best.heading ? best.detail : "")}</p>
            </> : (
              <p className="muted mt-6">
                {!requirements.length
                  ? "No job requirements recorded."
                  : jobFitTurnsCount === 0
                    ? "No job fit questions were asked before the interview ended."
                    : "No requirements were assessed in this interview."}
              </p>
            )}
          </section>
        </div>
        <div className="spread mt-[30px] mb-[14px]">
          <div className="inline-flex items-center gap-4">
            <h2>Project evidence</h2>
            {claims.length + unlinkedClaimsCount > 0 && (
              <small className={verified > 0 ? "positive" : "muted"}>
                {verified > 0 ? <CheckCircleIcon /> : <MinusCircleIcon />}
                {verified} of {claims.length + unlinkedClaimsCount} claims verified
              </small>
            )}
          </div>
          <button onClick={()=>ctrl.selectTab("evidence")}>View all claims <ArrowRightIcon/></button>
        </div>
        <div className="table-scroll">
          <div className="project-row columns">{["Project","Language","Commits","Tests","Verified claims","Verdict"].map(k=><span key={k}>{k}</span>)}</div>
          {projects.map((p,i)=>{
            const vk=normalizeVerdictKey(p.verdict)
            return <button key={i} className="project-row" disabled={!p.claims.length} onClick={()=>dispatch({type:"SELECT_CLAIM",id:p.claims[0].id})}>
              <h3><GitBranchIcon/>{p.name}</h3><span><i className="lang" style={{background:p.language==="Python"?"#80aeef":p.language==="JavaScript"?"#ebc45f":"var(--ev-violet)"}}/>{p.language}</span>
              <span>{p.commits ?? "—"}</span><span>{p.tests ?? "—"}</span><span>{p.claims.length ? p.verified+" of "+p.claims.length : "—"}</span>
              <span><VerdictBadge verdict={vk} variant="pill" label={formatVerdictLabel(vk,p.verdict)}/></span>{!!p.claims.length && <CaretRightIcon/>}
            </button>
          })}
          {unlinkedProjects.map((rp) => (
            <button
              key={`unlinked-${rp.name}`}
              className="project-row"
              onClick={() => ctrl.selectTab("evidence")}
            >
              <h3><GitBranchIcon />{rp.name}</h3>
              <span className="muted">—</span>
              <span className="muted">—</span>
              <span className="muted">—</span>
              <span className="muted">{rp.claims.length ? `0 of ${rp.claims.length}` : "—"}</span>
              <span><VerdictBadge verdict="unknown" variant="pill" label="Unverified" /></span>
              <CaretRightIcon />
            </button>
          ))}
        </div>
        {!projects.length && !unlinkedProjects.length && (
          <p className="muted py-5">No projects recorded.</p>
        )}
        <div className="spread py-[20px]"><small><ShieldCheckIcon className={valid ? "positive":""}/>Report certificate {certificate}</small>
          <button onClick={()=>ctrl.selectTab("integrity")}>Integrity &amp; rules <ArrowRightIcon/></button></div>
      </>}

      {ctrl.view.activeTab==="evidence" && (claims.length > 0 ? <div className="reader">
        <section>
          <div className="spread"><h2>Resume claims</h2><small className="positive"><CheckCircleIcon/>{verified} verified</small></div>
          {projects.map((p,i)=><div key={i}>
            <h3 className="project-title"><GitBranchIcon/>{p.name}</h3>
            {p.claims.map(c=><button key={c.id} className="pick" aria-pressed={claim?.id===c.id} title={c.claim} onClick={()=>dispatch({type:"SELECT_CLAIM",id:c.id})}>
              {c.status==="verified"?<CheckCircleIcon className="positive"/>:<MinusCircleIcon/>}<span className="truncate">{c.claim}</span>
            </button>)}
            {!p.claims.length && <p className="muted">No claims recorded.</p>}
          </div>)}
        </section>
        <article className="panel">
          {claim ? <>
            <div className="spread"><span className="muted">{claim.project} / Claim {claim.number}</span><span className={claim.status==="verified"?"verified":"muted"}>{claim.status==="verified" && <CheckCircleIcon/>}{claim.status || "Unverified"}</span></div>
            <h2 className="quote">{resume ? <button onClick={()=>open(resume)}>“{claim.claim}”</button> : claim.claim}</h2>
            <div className="spread mb-3"><h3>Repository evidence</h3><small>{refs.length} citation{refs.length!==1?"s":""}</small></div>
            {refs.map((e,i)=><button className="source" key={i} onClick={()=>open(e)}>
              <FileCodeIcon className="text-ev-lav"/><span>{e.path || formatEvidenceChipLabel(e)}</span>
              <small>{e.start_line && (e.end_line && e.end_line!==e.start_line ? "Lines "+e.start_line+"–"+e.end_line : "Line "+e.start_line)}<ArrowUpRightIcon/></small>
            </button>)}
            {claim.ablation?.fragile && <p className="text-ev-warn">{claim.ablation.single_point?.effect || "This claim depends on a single piece of evidence."}</p>}
            {claim.certificate != null && <small className="cert"><SealCheckIcon className={allValid?"positive":""}/>Claim certificate {allValid?"valid":"recorded"}</small>}
          </> : "No resume claims recorded."}
        </article>
      </div> : (
        <div className="space-y-5">
          <div className="spread">
            <h2>Resume claims</h2>
            <small className="muted">0 verified · {unlinkedClaimsCount} unverifiable</small>
          </div>
          {unlinkedProjects.length > 0 ? (
            <>
              <p className="text-[13.5px] leading-relaxed text-muted-foreground">
                No repositories were linked to this session, so these resume claims could not be
                checked against code or commit history.
              </p>
              <div className="space-y-4">
                {unlinkedProjects.map((rp) => (
                  <article key={rp.name} className="panel space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h3 className="inline-flex items-center gap-2 text-[15px] font-medium text-foreground">
                          <GitBranchIcon className="text-ev-lav" />
                          {rp.name}
                        </h3>
                        {(rp.descriptor || rp.dates) && (
                          <p className="mt-0.5 text-[12.5px] text-muted-foreground">
                            {[rp.descriptor, rp.dates].filter(Boolean).join(" · ")}
                          </p>
                        )}
                      </div>
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-secondary px-2.5 py-0.5 text-[12px] text-muted-foreground">
                        <MinusCircleIcon className="h-3.5 w-3.5" />
                        No repository linked
                      </span>
                    </div>
                    <ul className="divide-y divide-border border-t border-border">
                      {rp.claims.map((text, idx) => (
                        <li key={idx} className="py-2.5 text-[13.5px] leading-relaxed text-foreground/90">
                          {text}
                        </li>
                      ))}
                    </ul>
                  </article>
                ))}
              </div>
            </>
          ) : (
            <div className="panel">No resume claims recorded.</div>
          )}
        </div>
      ))}

      {ctrl.view.activeTab==="job_fit" && <>
        <div className="spread"><h2>Role requirements</h2><div className="flex items-center gap-4 muted">{assessed.length} of {requirements.length} assessed {meter(requirements.length,assessed.length)}</div></div>
        <p className="muted mt-[9px] mb-[19px]">{!requirements.length?"No job requirements recorded.":assessed.length===requirements.length?"All requirements were assessed.":"Requirements without a score were not assessed during this interview."}</p>
        <div className="table-scroll">
          <div className="job-row columns"><span>Requirement</span><span>Priority</span><span>Assessment</span><span>Evidence</span></div>
          {requirements.map((r,i)=><div key={i} className="job-row">
            <div title={r.requirement}>{r.heading && <h3>{r.heading}</h3>}<p className={r.heading?"muted text-[13px] mt-1":""}>{r.detail}</p></div>
            <span>{r.priority}</span>
            {typeof r.level==="number"?<div className="flex items-center gap-3">{meter(4,r.level)} Level {r.level}</div>:<span className="muted">Not assessed</span>}
            <div className="chips">{r.evidence?.map((e,j)=><EvidenceChip key={j} reference={e} onClick={open}/>)}</div>
          </div>)}
        </div>
      </>}

      {ctrl.view.activeTab==="transcript" && <div className="reader">
        <section>
          <div className="spread mb-[14px]"><h2>Interview transcript</h2><span className="muted">{turns.length} turns</span></div>
          {turns.map(t=><button className="pick turn" key={t.number} title={t.question} aria-pressed={t===turn} onClick={()=>dispatch({type:"SELECT_TURN",number:t.number})}>
            <span className="muted">{t.number}</span><span className="truncate">{t.question}</span><small>{t.level!=null && "L"+t.level}</small>
          </button>)}
        </section>
        <article className="panel">
          {turn ? <>
            <div className="spread"><h3>Question {turn.number} of {turns.length}</h3><span className="muted capitalize">{[turn.area?.replaceAll("_"," "),turn.project].filter(Boolean).join(" · ")}</span></div>
            <h2 className="quote">{turn.question}</h2>
            <h3>Candidate answer</h3>
            <p className="mt-3 mb-6 whitespace-pre-wrap leading-[23px]">{turn.answer || "No answer recorded."}</p>
            {turn.assessment && <p className="muted mb-5">{turn.assessment}</p>}
            <div className="chips">{turn.evidence?.map((e,i)=><EvidenceChip key={i} reference={e} onClick={open}/>)}</div>
          </>:"No answers recorded."}
        </article>
      </div>}
      {ctrl.notice && (
        <div className="mb-4 flex items-center justify-between gap-3 rounded-lg border border-ev-bad/40 bg-ev-bad/10 px-4 py-2 text-[13px] text-ev-bad">
          <span>{ctrl.notice}</span>
          <button type="button" onClick={ctrl.dismissNotice} className="font-medium underline">Dismiss</button>
        </div>
      )}
      {ctrl.view.activeTab==="integrity" && (
        <div className="mb-8 space-y-8">
          <IntegrityPanel
            integrity={integrity}
            turns={turns}
            origin={ctrl.detail.origin}
            practice={practiceRun}
            busyFlag={ctrl.busyFlag}
            deleting={ctrl.deleting}
            fileUrl={ctrl.fileUrl}
            snapshotUrl={ctrl.snapshotUrl}
            onReview={ctrl.reviewFlag}
            onDelete={ctrl.deleteThisRun}
          />
        </div>
      )}
      {ctrl.view.activeTab==="integrity" && <div className="reader integrity">
        <aside className="panel">
          <h2>Integrity checks</h2>
          <dl>
            <div><dt>Report certificate</dt><dd className={valid?"positive":""}>{valid && <CheckCircleIcon/>}{capitalizeFirst(certificate)}</dd></div>
            <div><dt>Claim certificates</dt><dd className={allValid?"positive":""}>{allValid && <CheckCircleIcon/>}{summary ? String(summary.valid)+" of "+String(summary.total)+" valid":"—"}</dd></div>
            <div><dt>Resume confidence</dt><dd>{input?.confidence!=null ? (input.confidence*100).toFixed(1)+"%":"—"}</dd></div>
            <div><dt>Confirmations needed</dt><dd>{input?.needs_confirmation===0?"None":input?.needs_confirmation ?? "—"}</dd></div>
            <div><dt>Scoring</dt><dd>{reader?.enabled==null?"—":reader.enabled?"Model assisted":"Deterministic"}</dd></div>
          </dl>
          <h3>Input notes</h3>
          {notes.length?notes.map((note,i)=><p key={i}><InfoIcon/>{capitalizeFirst(note)}</p>):<p>No warnings recorded.</p>}
          <div className="spread cert"><h3>Role profile</h3><span className="muted">{report.role?.title || title}</span></div>
          {Array.isArray(report.role?.required_evidence) && <p>Required evidence · {capitalizeFirst(report.role.required_evidence.join(", "))}</p>}
        </aside>
        <section>
          <div className="segments">{(["Scoring rules","Repositories","Methods"] as const).map(s=><button key={s} aria-pressed={section===s} onClick={()=>dispatch({type:"SELECT_SECTION",section:s})}>{s}</button>)}</div>
          <h2>{section==="Scoring rules"?"Decision thresholds":section==="Methods"?"Scoring methods":"Repository evidence"}</h2>
          {section==="Repositories" && Object.entries(sources ?? {}).map(([name,src])=><p key={name} className="my-4 break-words"><b>{name}</b> · {src.branch} · {src.commit?.slice(0,12)}<br/>{src.path}</p>)}
          {section==="Methods" && <p className="muted my-3">{Object.keys(validation ?? {}).length} validation checks recorded · {ctrl.detail.origin}</p>}
          <p className="muted mt-2 mb-[16px]">{visibleRules.length?"Select a rule to see its definition and source.":"No rules recorded for this section."}</p>
          {visibleRules.map(rule=><div className="rule" key={rule.index}>
            <button aria-expanded={ctrl.view.rule===rule.index} onClick={()=>dispatch({type:"TOGGLE_RULE",index:rule.index})}>{rule.name}<b>{ruleValue(rule)}</b><CaretRightIcon/></button>
            {ctrl.view.rule===rule.index && <div className="muted pb-5">{rule.verdict}
              {rule.threshold!=null && <p className="mt-2">Threshold · {String(rule.threshold)}</p>}
              <p className="mt-2">{rule.source}</p>
            </div>}
          </div>)}
        </section>
      </div>}
    </div>
      <CitationModal
        open={citation.open}
        request={citation.request}
        showContext={citation.showContext}
        showFullDocument={citation.showFullDocument}
        jobDescriptionContext={citation.jobDescriptionContext}
        evidence={citation.evidence}
        isLoading={citation.isLoading}
        errorMessage={citation.errorMessage}
        onToggleContext={citation.toggleContext}
        onToggleFullDocument={citation.toggleFullDocument}
        onClose={citation.closeCitation}
      />
    </IconContext.Provider>
  )
}
