import {
  ArrowLeftIcon,
  ArrowRightIcon,
  ArrowsClockwiseIcon,
  BriefcaseIcon,
  CaretDownIcon,
  CheckCircleIcon,
  CheckIcon,
  FileArrowUpIcon,
  UploadSimpleIcon,
  FileTextIcon,
  FolderOpenIcon,
  GitBranchIcon,
  LinkSimpleIcon,
  LockKeyIcon,
  PencilSimpleIcon,
  PlayIcon,
  PlusIcon,
  SlidersHorizontalIcon,
  StackIcon,
  TrashIcon,
  XIcon,
} from "@phosphor-icons/react"
import { useRef } from "react"
import resumeUpload from "../assets/resume-upload.svg"
import jobUpload from "../assets/job-upload.svg"
import { useNavigate } from "react-router-dom"
import { Button } from "../components/ui/button"
import { useSetupController } from "../controllers/useSetupController"
import { reposFromResume } from "../machines/setup"
import {
  extractJobSubtitleFromPreview,
  extractResumeProjectMeta,
  filterSetupWarnings,
  groupJobRequirements,
  splitRequirement,
} from "../lib/setup-format"

const STEPS = [
  { key: "resume", num: 1, label: "Resume" },
  { key: "job", num: 2, label: "Job description" },
  { key: "repos", num: 3, label: "Repositories" },
  { key: "review", num: 4, label: "Review" },
] as const

const METHODS = [
  { key: "upload", label: "Upload file", icon: FileArrowUpIcon },
  { key: "paste", label: "Paste text", icon: FileTextIcon },
  { key: "path", label: "Local path", icon: FolderOpenIcon },
] as const

function fileDisplayName(originalName: string, path: string, fallback: string): string {
  if (originalName.trim()) return originalName.trim()
  const leaf = path.split(/[\\/]/).filter(Boolean).pop()
  return leaf || fallback
}

function formatSize(chars: number): string {
  if (!chars) return "0 KB"
  const kb = Math.max(1, Math.round(chars / 1024))
  return `${kb} KB`
}

function fileTypeLabel(name: string, fallback: string): string {
  const lower = name.toLowerCase()
  if (lower.endsWith(".pdf")) return "PDF document"
  if (lower.endsWith(".docx")) return "Word document"
  if (lower.endsWith(".md")) return "Markdown"
  if (lower.endsWith(".txt")) return "Text document"
  return fallback
}

export function SetupPage() {
  const navigate = useNavigate()
  const ctrl = useSetupController()
  const { state } = ctrl
  const resumeFileRef = useRef<HTMLInputElement>(null)
  const jobFileRef = useRef<HTMLInputElement>(null)

  const busy =
    state.phase.kind === "uploading_resume" ||
    state.phase.kind === "parsing_resume" ||
    state.phase.kind === "uploading_job" ||
    state.phase.kind === "parsing_job" ||
    state.phase.kind === "starting_session"

  const resumeLinkedRepos = reposFromResume(state.parsedResume)
  const hasResumeRepoLinks = resumeLinkedRepos.length > 0
  // Keep the repositories step visible even when links were auto-filled from
  // the resume: a resume can point at the wrong repository (or at the app
  // itself), and the candidate needs a clear place to edit or remove it.
  const steps = STEPS
  const stepIndex = steps.findIndex((s) => s.key === state.step)
  const hideDemoButton =
    (state.step === "resume" && Boolean(state.parsedResume)) ||
    (state.step === "job" && Boolean(state.parsedJob))

  const resumeDisplayFile = fileDisplayName(
    state.draft.resumeFileName,
    state.draft.resumePath,
    "Pasted resume",
  )
  const jobDisplayFile = fileDisplayName(
    state.draft.jobFileName,
    state.draft.jobPath,
    "Job description",
  )

  const filteredWarnings = filterSetupWarnings(state.parsedResume?.warnings ?? [])
  const groupedReqs = groupJobRequirements(state.parsedJob?.requirements ?? [])
  const jobTotalCount = (state.parsedJob?.requirements ?? []).length
  const jobSubtitle = extractJobSubtitleFromPreview(state.parsedJob?.text_preview ?? "")

  return (
    <div className="flex min-h-[calc(100svh-152px)] lg:min-h-[calc(100svh-59px)] flex-col">
      {/* Header */}
      <header className="mb-[26px] lg:mb-[53px] lg:pt-[6px] flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-[27px] leading-[36px] font-[570] tracking-[-0.75px] text-foreground">
          New interview
        </h1>
        <div className="flex items-center gap-2">
          {ctrl.hasDemoSample && !hideDemoButton && (
            <Button
              variant="outline"
              size="sm"
              disabled={busy}
              onClick={() => void ctrl.useDemoInputs()}
              className="h-[36px] border-border bg-card px-3 text-[13px] text-foreground hover:bg-secondary"
            >
              <StackIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
              Use demo inputs
            </Button>
          )}
          <Button
            variant="ghost"
            size="sm"
            onClick={() => navigate("/")}
            className="h-[36px] px-3 text-[13px] text-muted-foreground hover:text-foreground"
          >
            <XIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            Cancel
          </Button>
        </div>
      </header>

      {/* 796px centered workflow column with flexible footer */}
      <div className="mx-auto flex w-full max-w-[796px] flex-1 flex-col">
        <ol className="mb-[44px] flex items-center justify-between gap-3 sm:gap-[17px]" aria-label="Setup steps">
          {steps.map((s, idx) => {
            const active = s.key === state.step
            const done = stepIndex >= 0 && idx < stepIndex
            return (
              <li key={s.key} className="flex min-w-0 flex-1 items-center gap-3 sm:flex-auto sm:gap-[17px] last:flex-none">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => ctrl.goStep(s.key)}
                  aria-label={s.label}
                  aria-current={active ? "step" : undefined}
                  className="flex shrink-0 items-center gap-2.5 text-[14px] transition-colors disabled:opacity-50"
                >
                  <span
                    className={`inline-flex h-[24px] w-[24px] shrink-0 items-center justify-center rounded-full text-[12px] font-semibold ${
                      active
                        ? "bg-ev-accent text-white"
                        : done
                          ? "bg-ev-selected text-ev-lav"
                          : "bg-secondary text-muted-foreground"
                    }`}
                  >
                    {done ? <CheckIcon weight="fill" className="h-3 w-3" /> : idx + 1}
                  </span>
                  <span
                    className={`hidden sm:inline ${
                      active ? "font-medium text-foreground" : "text-muted-foreground"
                    }`}
                  >
                    {s.label}
                  </span>
                </button>
                {idx < steps.length - 1 && (
                  <div
                    className={`h-px flex-1 sm:max-w-[95px] ${done ? "bg-ev-violet/60" : "bg-border"}`}
                    aria-hidden="true"
                  />
                )}
              </li>
            )
          })}
        </ol>

        {state.phase.kind === "error" && (
          <div className="mb-6 rounded-xl border border-ev-bad/40 bg-ev-bad/10 px-4 py-3 text-[14px] text-ev-bad">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="font-medium">{state.phase.message}</p>
                {state.phase.needsPages && (
                  <div className="mt-2.5 flex items-center gap-2">
                    <input
                      type="text"
                      placeholder="e.g. 1-2"
                      aria-label="PDF page range"
                      value={state.draft.resumePages}
                      onChange={(e) => ctrl.updateDraft({ resumePages: e.target.value })}
                      className="h-8 w-32 rounded-md border border-border bg-background px-2.5 text-[13px] text-foreground"
                    />
                    <Button
                      size="sm"
                      disabled={busy || !state.draft.resumePath}
                      onClick={() =>
                        void ctrl.parseResumeFromPath(state.draft.resumePath, state.draft.resumePages)
                      }
                    >
                      Parse pages
                    </Button>
                  </div>
                )}
              </div>
              <button
                type="button"
                onClick={ctrl.dismissError}
                aria-label="Dismiss error"
                className="text-ev-bad/80 hover:text-ev-bad"
              >
                <XIcon weight="fill" className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}

        {/* STEP 1A: UPLOAD RESUME (Frame 07) */}
        {state.step === "resume" && !state.parsedResume && (
          <section className="flex flex-1 flex-col">
            <div>
              <h2 className="text-[25px] font-[570] leading-[34px] tracking-[-0.8px] text-foreground">
                Add a resume
              </h2>
              <p className="mt-1.5 text-[14px] text-muted-foreground">
                Upload a file or enter the resume directly to identify skills and projects.
              </p>
            </div>

            <div className="mt-[26px] flex flex-wrap gap-2">
              {METHODS.map(({ key, label, icon: Icon }) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => ctrl.setResumeMethod(key)}
                  className={`inline-flex h-[38px] items-center gap-2 rounded-lg px-3.5 text-[14px] font-medium transition-colors ${
                    state.draft.resumeMethod === key
                      ? "bg-secondary text-foreground"
                      : "text-muted-foreground hover:bg-card hover:text-foreground"
                  }`}
                >
                  <Icon weight="fill" className="h-4 w-4" aria-hidden="true" />
                  <span>{label}</span>
                </button>
              ))}
            </div>

            <div className="mt-[16px]">
              {state.draft.resumeMethod === "upload" && (
                <div
                  onDragOver={(e) => {
                    e.preventDefault()
                    ctrl.setResumeDrag(true)
                  }}
                  onDragLeave={() => ctrl.setResumeDrag(false)}
                  onDrop={(e) => {
                    e.preventDefault()
                    ctrl.setResumeDrag(false)
                    const file = e.dataTransfer.files[0]
                    if (file) void ctrl.handleResumeFile(file)
                  }}
                  className={`flex h-[270px] flex-col items-center justify-center rounded-[16px] border border-dashed px-6 text-center transition-colors ${
                    state.resumeDragOver
                      ? "border-ev-violet bg-ev-selected/50"
                      : "border-ev-violet/50 bg-ev-surface dark:border-[#594b6a] dark:bg-[#19191c]"
                  }`}
                >
                  <img src={resumeUpload} alt="" width="120" height="86" className="mb-[12px]" />
                  <p className="text-[18px] leading-[24px] tracking-[-0.45px] font-[550] text-foreground">Drop your resume here</p>
                  <p className="mt-1.5 text-[14px] text-muted-foreground">
                    PDF, DOCX, TXT or Markdown · Up to 25 MB
                  </p>
                  <input
                    ref={resumeFileRef}
                    type="file"
                    accept=".pdf,.docx,.txt,.md"
                    className="sr-only"
                    tabIndex={-1}
                    onChange={(e) => {
                      const file = e.target.files?.[0]
                      if (file) void ctrl.handleResumeFile(file)
                      e.target.value = ""
                    }}
                  />
                  <Button
                    type="button"
                    disabled={busy}
                    onClick={() => resumeFileRef.current?.click()}
                    className="mt-5 h-[36px] rounded-lg bg-ev-accent px-4 text-[14px] font-medium text-white hover:bg-ev-accent-hover"
                  >
                    <UploadSimpleIcon weight="fill" className="mr-1.5 h-4 w-4" aria-hidden="true" />
                    {busy ? "Processing…" : "Choose file"}
                  </Button>
                </div>
              )}

              {state.draft.resumeMethod === "paste" && (
                <div className="space-y-3 rounded-xl border border-border bg-card p-5">
                  <textarea
                    rows={8}
                    value={state.draft.resumeText}
                    onChange={(e) => ctrl.updateDraft({ resumeText: e.target.value })}
                    placeholder="Paste the candidate's resume text here…"
                    className="w-full rounded-lg border border-border bg-background p-3 text-[14px] text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring/40"
                  />
                  <div className="flex justify-end">
                    <Button
                      disabled={busy || !state.draft.resumeText.trim()}
                      onClick={() => void ctrl.handleResumeTextParse()}
                      className="h-[36px] bg-ev-accent text-white hover:bg-ev-accent-hover"
                    >
                      {busy ? "Parsing…" : "Parse resume"}
                    </Button>
                  </div>
                </div>
              )}

              {state.draft.resumeMethod === "path" && (
                <div className="flex flex-col gap-3 rounded-xl border border-border bg-card p-5 sm:flex-row">
                  <input
                    type="text"
                    value={state.draft.resumePath}
                    onChange={(e) => ctrl.updateDraft({ resumePath: e.target.value })}
                    placeholder="Absolute path to resume (.pdf, .docx, .txt, .md)"
                    className="h-[38px] flex-1 rounded-lg border border-border bg-background px-3 text-[14px] text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring/40"
                  />
                  <Button
                    disabled={busy || !state.draft.resumePath.trim()}
                    onClick={() =>
                      void ctrl.parseResumeFromPath(state.draft.resumePath.trim(), state.draft.resumePages)
                    }
                    className="h-[38px] bg-ev-accent text-white hover:bg-ev-accent-hover"
                  >
                    {busy ? "Parsing…" : "Parse"}
                  </Button>
                </div>
              )}
            </div>

            <div className="mt-4">
              <button
                type="button"
                onClick={ctrl.toggleAdvanced}
                className="inline-flex items-center gap-2 text-[14px] font-medium text-muted-foreground transition-colors hover:text-foreground"
              >
                <SlidersHorizontalIcon weight="fill" className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Advanced options</span>
                <CaretDownIcon
                  weight="fill"
                  className={`h-3 w-3 transition-transform ${state.advancedOpen ? "rotate-180" : ""}`}
                  aria-hidden="true"
                />
              </button>
              {state.advancedOpen && (
                <div className="mt-3 grid gap-3 rounded-xl border border-border bg-card p-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <label htmlFor="resume-pages" className="text-[12.5px] text-muted-foreground">
                      PDF page range (optional)
                    </label>
                    <input
                      id="resume-pages"
                      type="text"
                      placeholder="e.g. 1-2"
                      value={state.draft.resumePages}
                      onChange={(e) => ctrl.updateDraft({ resumePages: e.target.value })}
                      className="h-9 w-full rounded-lg border border-border bg-background px-3 text-[13px] text-foreground"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <label htmlFor="resume-review-path" className="text-[12.5px] text-muted-foreground">
                      Reviewed JSON path (optional)
                    </label>
                    <input
                      id="resume-review-path"
                      type="text"
                      placeholder="Optional review file path"
                      value={state.draft.resumeReviewPath}
                      onChange={(e) => ctrl.updateDraft({ resumeReviewPath: e.target.value })}
                      className="h-9 w-full rounded-lg border border-border bg-background px-3 text-[13px] text-foreground"
                    />
                  </div>
                </div>
              )}
            </div>

            <footer className="mt-auto flex items-center justify-between border-t border-border pt-[21px] pb-[8px]">
              <span className="inline-flex items-center gap-2 text-[14px] text-muted-foreground">
                <LockKeyIcon weight="fill" className="h-4 w-4" aria-hidden="true" />
                Files stay in your local workspace.
              </span>
              <Button
                disabled
                className="h-[38px] rounded-lg bg-ev-selected px-4 text-[14px] font-medium text-muted-foreground disabled:opacity-100"
              >
                Continue
                <ArrowRightIcon weight="fill" className="ml-1.5 h-3.5 w-3.5" />
              </Button>
            </footer>
          </section>
        )}

        {/* STEP 1B: PARSED RESUME (Frame 08) */}
        {state.step === "resume" && state.parsedResume && (
          <section className="flex flex-1 flex-col space-y-[22px]">
            <div>
              <h2 className="text-[25px] font-[570] leading-[34px] tracking-[-0.8px] text-foreground">
                Check the resume
              </h2>
              <p className="mt-1.5 text-[14px] text-muted-foreground">
                Confirm the candidate details and projects before adding the job description.
              </p>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-4 rounded-[14px] bg-card dark:bg-[#191919] px-[22px] py-[15px]">
              <div className="flex min-w-0 items-center gap-3.5">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-ev-selected text-ev-lav">
                  <FileTextIcon weight="fill" className="h-5 w-5" aria-hidden="true" />
                </span>
                <div className="min-w-0">
                  <div className="truncate text-[14px] font-semibold text-foreground">
                    {resumeDisplayFile}
                  </div>
                  <div className="text-[12.5px] text-muted-foreground">
                    {fileTypeLabel(resumeDisplayFile, "Text input")} · {formatSize(state.parsedResume.text_chars)}
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-3">
                <span className="inline-flex items-center gap-1.5 text-[13px] font-medium text-ev-good">
                  <CheckCircleIcon weight="fill" className="h-4 w-4" aria-hidden="true" />
                  <span>Parsed</span>
                </span>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={busy}
                  onClick={ctrl.clearResume}
                  className="border border-border bg-secondary/70 hover:bg-secondary"
                >
                  <ArrowsClockwiseIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  Replace
                </Button>
              </div>
            </div>

            <div className="space-y-1">
              <h3 className="text-[20px] font-semibold tracking-[-0.4px] text-foreground">
                {state.parsedResume.name || "Unnamed candidate"}
              </h3>
              <p className="text-[14px] text-muted-foreground">
                {state.parsedResume.contact || `Parsed confidence ${Math.round(state.parsedResume.confidence * 100)}%`}
              </p>
            </div>

            {state.parsedResume.skills.length > 0 && (
              <div className="space-y-2.5">
                <h4 className="text-[14px] font-semibold text-foreground">Skills</h4>
                <div className="flex flex-wrap gap-2">
                  {state.parsedResume.skills.map((skill) => (
                    <span
                      key={skill}
                      className="rounded-[6px] bg-secondary dark:bg-[#262626] px-[9px] py-[4px] text-[13px] text-foreground/90"
                    >
                      {skill}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {state.parsedResume.projects.length > 0 && (
              <div className="space-y-3">
                <h4 className="text-[14px] font-semibold text-foreground">Projects</h4>
                <ul className="space-y-[4px]">
                  {state.parsedResume.projects.map((proj, idx) => {
                    const meta = extractResumeProjectMeta(proj, idx)
                    return (
                      <li key={`${meta.name}-${idx}`} className="flex items-center justify-between gap-4 py-[7px]">
                        <div className="flex min-w-0 items-center gap-2.5">
                          <GitBranchIcon
                            weight="fill"
                            className="mt-1 h-4 w-4 shrink-0 text-muted-foreground"
                            aria-hidden="true"
                          />
                          <div className="min-w-0">
                            <div className="text-[14px] font-semibold text-foreground">{meta.name}</div>
                            {meta.subtitle && (
                              <p className="mt-0.5 text-[13.5px] text-muted-foreground">{meta.subtitle}</p>
                            )}
                          </div>
                        </div>
                        {meta.primaryTech && (
                          <span className="inline-flex shrink-0 items-center gap-1.5 text-[13px] text-muted-foreground">
                            <span className={`h-2 w-2 rounded-full ${meta.dotClass}`} aria-hidden="true" />
                            {meta.primaryTech}
                          </span>
                        )}
                      </li>
                    )
                  })}
                </ul>
              </div>
            )}

            {filteredWarnings.length > 0 && (
              <div className="rounded-xl border border-ev-warn/35 bg-ev-warn/10 px-4 py-3 text-[13px] text-ev-warn">
                {filteredWarnings.join(" · ")}
              </div>
            )}

            <footer className="mt-auto flex items-center justify-between border-t border-border pt-[21px] pb-[8px]">
              <Button variant="ghost" onClick={ctrl.clearResume} className="h-[38px] text-[14px]">
                <ArrowLeftIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" />
                Back
              </Button>
              <Button
                disabled={busy}
                onClick={() => ctrl.goStep("job")}
                className="h-[38px] rounded-lg bg-ev-accent px-4 text-[14px] font-medium text-white hover:bg-ev-accent-hover"
              >
                Continue to job description
                <ArrowRightIcon weight="fill" className="ml-1.5 h-3.5 w-3.5" />
              </Button>
            </footer>
          </section>
        )}

        {/* STEP 2A: UPLOAD JOB DESCRIPTION (Frame 09) */}
        {state.step === "job" && !state.parsedJob && (
          <section className="flex flex-1 flex-col">
            <div>
              <h2 className="text-[25px] font-[570] leading-[34px] tracking-[-0.8px] text-foreground">
                Add a job description
              </h2>
              <p className="mt-1.5 text-[14px] text-muted-foreground">
                {state.parsedResume?.name
                  ? `Use the job requirements to guide questions for ${state.parsedResume.name}.`
                  : "Use the job requirements to guide interview questions and job fit."}
              </p>
            </div>

            <div className="mt-[26px] flex flex-wrap gap-2">
              {METHODS.map(({ key, label, icon: Icon }) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => ctrl.setJobMethod(key)}
                  className={`inline-flex h-[38px] items-center gap-2 rounded-lg px-3.5 text-[14px] font-medium transition-colors ${
                    state.draft.jobMethod === key
                      ? "bg-secondary text-foreground"
                      : "text-muted-foreground hover:bg-card hover:text-foreground"
                  }`}
                >
                  <Icon weight="fill" className="h-4 w-4" aria-hidden="true" />
                  <span>{label}</span>
                </button>
              ))}
            </div>

            <div className="mt-[16px]">
              {state.draft.jobMethod === "upload" && (
                <div
                  onDragOver={(e) => {
                    e.preventDefault()
                    ctrl.setJobDrag(true)
                  }}
                  onDragLeave={() => ctrl.setJobDrag(false)}
                  onDrop={(e) => {
                    e.preventDefault()
                    ctrl.setJobDrag(false)
                    const file = e.dataTransfer.files[0]
                    if (file) void ctrl.handleJobFile(file)
                  }}
                  className={`flex h-[270px] flex-col items-center justify-center rounded-[16px] border border-dashed px-6 text-center transition-colors ${
                    state.jobDragOver
                      ? "border-ev-violet bg-ev-selected/50"
                      : "border-ev-violet/50 bg-ev-surface dark:border-[#594b6a] dark:bg-[#19191c]"
                  }`}
                >
                  <img src={jobUpload} alt="" width="120" height="86" className="mb-[12px]" />
                  <p className="text-[18px] leading-[24px] tracking-[-0.45px] font-[550] text-foreground">
                    Drop your job description here
                  </p>
                  <p className="mt-1.5 text-[14px] text-muted-foreground">
                    TXT or Markdown · Up to 25 MB
                  </p>
                  <input
                    ref={jobFileRef}
                    type="file"
                    accept=".txt,.md,.pdf,.docx"
                    className="sr-only"
                    tabIndex={-1}
                    onChange={(e) => {
                      const file = e.target.files?.[0]
                      if (file) void ctrl.handleJobFile(file)
                      e.target.value = ""
                    }}
                  />
                  <Button
                    type="button"
                    disabled={busy}
                    onClick={() => jobFileRef.current?.click()}
                    className="mt-5 h-[36px] rounded-lg bg-ev-accent px-4 text-[14px] font-medium text-white hover:bg-ev-accent-hover"
                  >
                    <UploadSimpleIcon weight="fill" className="mr-1.5 h-4 w-4" aria-hidden="true" />
                    {busy ? "Processing…" : "Choose file"}
                  </Button>
                </div>
              )}

              {state.draft.jobMethod === "paste" && (
                <div className="space-y-3 rounded-xl border border-border bg-card p-5">
                  <textarea
                    rows={8}
                    value={state.draft.jobText}
                    onChange={(e) => ctrl.updateDraft({ jobText: e.target.value })}
                    placeholder="Paste the job description here…"
                    className="w-full rounded-lg border border-border bg-background p-3 text-[14px] text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring/40"
                  />
                  <div className="flex justify-end">
                    <Button
                      disabled={busy || !state.draft.jobText.trim()}
                      onClick={() => void ctrl.handleJobTextParse()}
                      className="h-[36px] bg-ev-accent text-white hover:bg-ev-accent-hover"
                    >
                      {busy ? "Parsing…" : "Parse job description"}
                    </Button>
                  </div>
                </div>
              )}

              {state.draft.jobMethod === "path" && (
                <div className="flex flex-col gap-3 rounded-xl border border-border bg-card p-5 sm:flex-row">
                  <input
                    type="text"
                    value={state.draft.jobPath}
                    onChange={(e) => ctrl.updateDraft({ jobPath: e.target.value })}
                    placeholder="Absolute path to job description"
                    className="h-[38px] flex-1 rounded-lg border border-border bg-background px-3 text-[14px] text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring/40"
                  />
                  <Button
                    disabled={busy || !state.draft.jobPath.trim()}
                    onClick={() => void ctrl.parseJobFromPath(state.draft.jobPath.trim())}
                    className="h-[38px] bg-ev-accent text-white hover:bg-ev-accent-hover"
                  >
                    {busy ? "Parsing…" : "Parse"}
                  </Button>
                </div>
              )}
            </div>

            <p className="mt-4 inline-flex items-center gap-2 text-[14px] text-muted-foreground">
              <LockKeyIcon weight="fill" className="h-4 w-4" aria-hidden="true" />
              Files stay in your local workspace.
            </p>

            <footer className="mt-auto flex items-center justify-between border-t border-border pt-[21px] pb-[8px]">
              <Button variant="ghost" onClick={() => ctrl.goStep("resume")} className="h-[38px] text-[14px]">
                <ArrowLeftIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" />
                Back
              </Button>
              <Button
                disabled
                className="h-[38px] rounded-lg bg-ev-selected px-4 text-[14px] font-medium text-muted-foreground disabled:opacity-100"
              >
                Continue
                <ArrowRightIcon weight="fill" className="ml-1.5 h-3.5 w-3.5" />
              </Button>
            </footer>
          </section>
        )}

        {/* STEP 2B: PARSED JOB DESCRIPTION (Frame 10) */}
        {state.step === "job" && state.parsedJob && (
          <section className="flex flex-1 flex-col space-y-[22px]">
            <div>
              <h2 className="text-[25px] font-[570] leading-[34px] tracking-[-0.8px] text-foreground">
                Check the job requirements
              </h2>
              <p className="mt-1.5 text-[14px] text-muted-foreground">
                Evident found {groupedReqs.required.length} required and {groupedReqs.preferred.length} preferred skill{jobTotalCount === 1 ? "" : "s"}.
                {jobTotalCount > 0 && (
                  <button
                    type="button"
                    onClick={ctrl.toggleRequirements}
                    aria-expanded={state.requirementView === "full"}
                    aria-controls="job-requirements"
                    className="ml-3 hidden text-ev-lav hover:underline sm:inline"
                  >
                    {state.requirementView === "full" ? "Show summary" : "Show full text"}
                  </button>
                )}
              </p>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-4 rounded-[14px] bg-card dark:bg-[#191919] px-[22px] py-[15px]">
              <div className="flex min-w-0 items-center gap-3.5">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-ev-selected text-ev-lav">
                  <FileTextIcon weight="fill" className="h-5 w-5" aria-hidden="true" />
                </span>
                <div className="min-w-0">
                  <div className="truncate text-[14px] font-semibold text-foreground">
                    {jobDisplayFile}
                  </div>
                  <div className="text-[12.5px] text-muted-foreground">
                    {fileTypeLabel(jobDisplayFile, "Text input")} · {formatSize(state.parsedJob.text_chars)}
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-3">
                <span className="inline-flex items-center gap-1.5 text-[13px] font-medium text-ev-good">
                  <CheckCircleIcon weight="fill" className="h-4 w-4" aria-hidden="true" />
                  <span>Parsed</span>
                </span>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={busy}
                  onClick={ctrl.clearJob}
                  className="border border-border bg-secondary/70 hover:bg-secondary"
                >
                  <ArrowsClockwiseIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  Replace
                </Button>
              </div>
            </div>

            <div className="space-y-1">
              <h3 className="text-[20px] font-semibold tracking-[-0.4px] text-foreground">
                {state.parsedJob.title}
              </h3>
              {jobSubtitle && (
                <p className="text-[14px] text-muted-foreground">{jobSubtitle}</p>
              )}
            </div>

            {jobTotalCount > 0 && (
              <div id="job-requirements" className="grid gap-[32px] sm:grid-cols-2">
                {(["required", "preferred"] as const).map((category) => {
                  const items = groupedReqs[category]
                  if (!items.length) return null
                  return (
                    <div key={category} className="min-w-0 space-y-[12px]">
                      <h4 className="text-[15px] font-semibold">
                        {category === "required" ? "Required" : "Preferred"}
                      </h4>
                      <ul className="space-y-[12px]">
                        {items.map((req, idx) => {
                          const { heading, detail } = splitRequirement(req.text)
                          return (
                            <li key={idx} className="flex items-center gap-[12px]">
                              <CheckCircleIcon weight="fill" className="size-[16px] shrink-0 text-ev-lav" aria-hidden="true" />
                              <div className="min-w-0 [overflow-wrap:anywhere]">
                                {heading && <div className="text-[15px] font-semibold">{heading}</div>}
                                <p className={`${heading ? "mt-[2px] text-[13px] text-muted-foreground" : "text-[14px]"} ${
                                  state.requirementView === "full" ? "" : heading ? "sm:truncate" : "sm:line-clamp-2"
                                }`}>
                                  {detail}
                                </p>
                              </div>
                            </li>
                          )
                        })}
                      </ul>
                    </div>
                  )
                })}
              </div>
            )}

            {state.parsedJob.injection.length > 0 && (
              <div className="rounded-xl border border-ev-warn/35 bg-ev-warn/10 px-4 py-3 text-[13px] text-ev-warn">
                {state.parsedJob.injection.length} prompt-injection pattern(s) flagged and quarantined.
              </div>
            )}

            <footer className="mt-auto flex items-center justify-between border-t border-border pt-[21px] pb-[8px]">
              <Button variant="ghost" onClick={ctrl.clearJob} className="h-[38px] text-[14px]">
                <ArrowLeftIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" />
                Back
              </Button>
              <Button
                disabled={busy}
                onClick={() => ctrl.goStep("repos")}
                className="h-[38px] rounded-lg bg-ev-accent px-4 text-[14px] font-medium text-white hover:bg-ev-accent-hover"
              >
                Continue to repositories
                <ArrowRightIcon weight="fill" className="ml-1.5 h-3.5 w-3.5" />
              </Button>
            </footer>
          </section>
        )}

        {/* STEP 3A: ADD / EDIT REPOSITORY (Frame 11) */}
        {state.step === "repos" && (state.draft.repos.length === 0 || state.repoForm.open) && (
          <section className="flex flex-1 flex-col space-y-6">
            <div>
              <h2 className="text-[25px] font-semibold leading-[34px] tracking-[-0.55px] text-foreground">
                {state.repoForm.editingIndex !== null ? "Edit repository" : "Add repositories"}
              </h2>
              <p className="mt-1.5 text-[14px] text-muted-foreground">
                Connect code to the projects on the resume, or skip this step for a resume-only interview.
              </p>
            </div>

            <div className="space-y-4">
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => ctrl.updateRepoForm({ method: "path" })}
                  className={`inline-flex h-[38px] items-center gap-2 rounded-lg px-3.5 text-[14px] font-medium transition-colors ${
                    state.repoForm.method === "path"
                      ? "bg-secondary text-foreground"
                      : "text-muted-foreground hover:bg-card hover:text-foreground"
                  }`}
                >
                  <FolderOpenIcon weight="fill" className="h-4 w-4" aria-hidden="true" />
                  <span>Local folder</span>
                </button>
                <button
                  type="button"
                  onClick={() => ctrl.updateRepoForm({ method: "url" })}
                  className={`inline-flex h-[38px] items-center gap-2 rounded-lg px-3.5 text-[14px] font-medium transition-colors ${
                    state.repoForm.method === "url"
                      ? "bg-secondary text-foreground"
                      : "text-muted-foreground hover:bg-card hover:text-foreground"
                  }`}
                >
                  <LinkSimpleIcon weight="fill" className="h-4 w-4" aria-hidden="true" />
                  <span>Repository URL</span>
                </button>
              </div>

              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  ctrl.commitRepoForm()
                }}
                className="space-y-5 rounded-xl border border-border bg-card p-6"
              >
                <div className="space-y-1.5">
                  <label htmlFor="repo-target" className="text-[13px] font-medium text-foreground">
                    {state.repoForm.method === "url" ? "Repository URL" : "Local repository path"}
                  </label>
                  <div className="flex flex-col gap-3 sm:flex-row">
                    <div className="relative flex-1">
                      {state.repoForm.method === "url" ? (
                        <LinkSimpleIcon
                          weight="fill"
                          className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                          aria-hidden="true"
                        />
                      ) : (
                        <FolderOpenIcon
                          weight="fill"
                          className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-muted-foreground"
                          aria-hidden="true"
                        />
                      )}
                      <input
                        id="repo-target"
                        type="text"
                        value={state.repoForm.target}
                        onChange={(e) => ctrl.updateRepoForm({ target: e.target.value })}
                        placeholder={
                          state.repoForm.method === "url"
                            ? "https://github.com/owner/repo"
                            : "D:/projects/my-repo"
                        }
                        className="h-[40px] w-full rounded-lg border border-border bg-background pl-9 pr-3 text-[13.5px] text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring/40"
                      />
                    </div>
                    <Button
                      type="submit"
                      className="h-[40px] shrink-0 rounded-lg bg-ev-accent px-4 text-[13.5px] font-medium text-white hover:bg-ev-accent-hover"
                    >
                      <GitBranchIcon weight="fill" className="mr-1.5 h-4 w-4" aria-hidden="true" />
                      <span>
                        {state.repoForm.editingIndex !== null ? "Save changes" : "Add repository"}
                      </span>
                    </Button>
                  </div>
                  {state.repoForm.error && (
                    <p className="text-[12.5px] text-ev-bad">{state.repoForm.error}</p>
                  )}
                </div>

                <div className="grid gap-3 sm:grid-cols-3">
                  <div className="space-y-1.5">
                    <label htmlFor="repo-name" className="text-[12.5px] font-medium text-muted-foreground">
                      Project name
                    </label>
                    <input
                      id="repo-name"
                      type="text"
                      value={state.repoForm.name}
                      onChange={(e) => ctrl.updateRepoForm({ name: e.target.value })}
                      placeholder="Optional"
                      className="h-[38px] w-full rounded-lg border border-border bg-background px-3 text-[13.5px] text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring/40"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <label htmlFor="repo-ref" className="text-[12.5px] font-medium text-muted-foreground">
                      Branch or tag
                    </label>
                    <input
                      id="repo-ref"
                      type="text"
                      value={state.repoForm.ref}
                      onChange={(e) => ctrl.updateRepoForm({ ref: e.target.value })}
                      placeholder="Default branch"
                      className="h-[38px] w-full rounded-lg border border-border bg-background px-3 text-[13.5px] text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring/40"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <label htmlFor="repo-scope" className="text-[12.5px] font-medium text-muted-foreground">
                      Monorepo scope
                    </label>
                    <input
                      id="repo-scope"
                      type="text"
                      value={state.repoForm.scope}
                      onChange={(e) => ctrl.updateRepoForm({ scope: e.target.value })}
                      placeholder="Optional subfolder"
                      className="h-[38px] w-full rounded-lg border border-border bg-background px-3 text-[13.5px] text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring/40"
                    />
                  </div>
                </div>

                <p className="inline-flex items-center gap-2 text-[12.5px] text-muted-foreground">
                  <LockKeyIcon weight="fill" className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>
                    {state.repoForm.method === "url"
                      ? "Remote URLs are cloned when URL cloning is enabled in Review."
                      : "Local folders are read directly. No network access is needed."}
                  </span>
                </p>
              </form>
            </div>

            <footer className="mt-auto flex items-center justify-between border-t border-border pt-[22px] pb-2">
              <Button
                variant="ghost"
                onClick={() =>
                  state.draft.repos.length > 0 ? ctrl.cancelRepoEdit() : ctrl.goStep("job")
                }
                className="h-[38px] text-[14px]"
              >
                <ArrowLeftIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" />
                Back
              </Button>
              <Button
                onClick={() =>
                  state.draft.repos.length > 0 ? ctrl.cancelRepoEdit() : ctrl.goStep("review")
                }
                className="h-[38px] rounded-lg bg-secondary px-4 text-[14px] font-medium text-foreground hover:bg-secondary/80"
              >
                {state.draft.repos.length > 0 ? "View added repositories" : "Skip repositories"}
                <ArrowRightIcon weight="fill" className="ml-1.5 h-3.5 w-3.5" />
              </Button>
            </footer>
          </section>
        )}

        {/* STEP 3B: CHECK REPOSITORIES (Frame 12) */}
        {state.step === "repos" && state.draft.repos.length > 0 && !state.repoForm.open && (
          <section className="flex flex-1 flex-col space-y-6">
            <div>
              <h2 className="text-[25px] font-semibold leading-[34px] tracking-[-0.55px] text-foreground">
                Check repositories
              </h2>
              <p className="mt-1.5 text-[14px] text-muted-foreground">
                Review the folders matched to each project before starting the interview.
              </p>
            </div>

            <div className="space-y-3.5">
              <div className="flex items-center justify-between gap-3">
                <span className="inline-flex items-center gap-2 text-[13.5px] font-medium text-ev-good">
                  <CheckCircleIcon weight="fill" className="h-4 w-4" aria-hidden="true" />
                  <span>
                    {state.draft.repos.length} repositor{state.draft.repos.length === 1 ? "y" : "ies"} added
                  </span>
                </span>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={() => ctrl.updateRepoForm({ open: true, editingIndex: null, error: null })}
                  className="h-9 border border-border bg-card px-3 text-[13px] hover:bg-secondary"
                >
                  <PlusIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                  Add repository
                </Button>
              </div>

              {state.draft.repos.map((repo, idx) => {
                const isRemote = Boolean(repo.url)
                const target = isRemote ? repo.url : repo.path
                return (
                  <div
                    key={`${repo.name}-${idx}`}
                    className="space-y-4 rounded-xl border border-border bg-card p-5"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-4">
                      <div className="flex min-w-0 items-center gap-3.5">
                        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-ev-selected text-ev-lav">
                          <GitBranchIcon weight="fill" className="h-5 w-5" aria-hidden="true" />
                        </span>
                        <div className="min-w-0">
                          <div className="truncate text-[14.5px] font-semibold text-foreground">
                            {repo.name}
                          </div>
                          <div className="truncate text-[12.5px] text-muted-foreground">
                            {target}
                          </div>
                        </div>
                      </div>
                      <div className="flex items-center gap-2.5">
                        <span className="inline-flex items-center gap-1.5 text-[13px] font-medium text-ev-good">
                          <CheckCircleIcon weight="fill" className="h-4 w-4" aria-hidden="true" />
                          <span>{isRemote ? "URL added" : "Matched"}</span>
                        </span>
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          onClick={() => ctrl.editRepo(idx)}
                          className="h-8 border border-border bg-secondary/70 px-2.5 text-[12.5px] hover:bg-secondary"
                        >
                          <PencilSimpleIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                          Edit
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() => ctrl.removeRepo(idx)}
                          aria-label={`Remove ${repo.name}`}
                          className="h-8 w-8 p-0 text-muted-foreground hover:text-ev-bad"
                        >
                          <TrashIcon weight="fill" className="h-4 w-4" aria-hidden="true" />
                        </Button>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-5 text-[12.5px] text-muted-foreground">
                      <span className="inline-flex items-center gap-1.5">
                        <GitBranchIcon weight="fill" className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>{repo.ref || "auto"}</span>
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <FolderOpenIcon weight="fill" className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>{repo.scope || "Entire repository"}</span>
                      </span>
                    </div>
                  </div>
                )
              })}

              <p className="inline-flex items-center gap-2 pt-1 text-[13px] text-muted-foreground">
                <CheckCircleIcon weight="fill" className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
                <span>Evident checks resume claims against the code and commit history when you start.</span>
              </p>
            </div>

            <footer className="mt-auto flex items-center justify-between border-t border-border pt-[22px] pb-2">
              <Button variant="ghost" onClick={() => ctrl.goStep("job")} className="h-[38px] text-[14px]">
                <ArrowLeftIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" />
                Back
              </Button>
              <Button
                onClick={() => ctrl.goStep("review")}
                className="h-[38px] rounded-lg bg-ev-accent px-4 text-[14px] font-medium text-white hover:bg-ev-accent-hover"
              >
                Review interview
                <ArrowRightIcon weight="fill" className="ml-1.5 h-3.5 w-3.5" />
              </Button>
            </footer>
          </section>
        )}

        {/* STEP 4: REVIEW (Frame 13) */}
        {state.step === "review" && (
          <section className="flex flex-1 flex-col space-y-6">
            <div>
              <h2 className="text-[25px] font-semibold leading-[34px] tracking-[-0.55px] text-foreground">
                Review and start
              </h2>
              <p className="mt-1.5 text-[14px] text-muted-foreground">
                Confirm the inputs and choose how to ask up to {ctrl.meta?.max_questions ?? 10} questions.
              </p>
            </div>

            {/* Summary card matching Frame 13 */}
            <div className="divide-y divide-border rounded-xl border border-border bg-card">
              <div className="flex items-center justify-between gap-4 px-5 py-4">
                <div className="flex min-w-0 items-center gap-4">
                  <span className="flex w-36 shrink-0 items-center gap-2.5 text-[14px] font-medium text-foreground">
                    <FileTextIcon weight="fill" className="h-4 w-4 shrink-0 text-ev-lav" aria-hidden="true" />
                    <span>Resume</span>
                  </span>
                  <span className="truncate text-[14px] text-muted-foreground">
                    {state.parsedResume?.name || "—"}
                    {state.parsedResume ? ` · ${state.parsedResume.projects.length} project${state.parsedResume.projects.length === 1 ? "" : "s"}` : ""}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => ctrl.goStep("resume")}
                  className="inline-flex shrink-0 items-center gap-1.5 text-[13px] font-medium text-muted-foreground hover:text-foreground"
                >
                  <PencilSimpleIcon weight="fill" className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Edit</span>
                </button>
              </div>

              <div className="flex items-center justify-between gap-4 px-5 py-4">
                <div className="flex min-w-0 items-center gap-4">
                  <span className="flex w-36 shrink-0 items-center gap-2.5 text-[14px] font-medium text-foreground">
                    <BriefcaseIcon weight="fill" className="h-4 w-4 shrink-0 text-ev-lav" aria-hidden="true" />
                    <span>Job description</span>
                  </span>
                  <span className="truncate text-[14px] text-muted-foreground">
                    {state.parsedJob?.title || "—"}
                    {state.parsedJob ? ` · ${jobTotalCount} requirement${jobTotalCount === 1 ? "" : "s"}` : ""}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => ctrl.goStep("job")}
                  className="inline-flex shrink-0 items-center gap-1.5 text-[13px] font-medium text-muted-foreground hover:text-foreground"
                >
                  <PencilSimpleIcon weight="fill" className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Edit</span>
                </button>
              </div>

              <div className="flex items-center justify-between gap-4 px-5 py-4">
                <div className="flex min-w-0 items-center gap-4">
                  <span className="flex w-36 shrink-0 items-center gap-2.5 text-[14px] font-medium text-foreground">
                    <GitBranchIcon weight="fill" className="h-4 w-4 shrink-0 text-ev-lav" aria-hidden="true" />
                    <span>Repositories</span>
                  </span>
                  <span className="truncate text-[14px] text-muted-foreground">
                    {state.draft.repos.length === 0
                      ? "None attached"
                      : state.draft.repos.length === 1
                        ? state.draft.repos[0].name
                        : state.draft.repos.length === 2
                          ? `${state.draft.repos[0].name} and ${state.draft.repos[1].name}`
                          : state.draft.repos.map((r) => r.name).join(", ")}
                    {hasResumeRepoLinks ? " · from resume links" : ""}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => ctrl.goStep("repos")}
                  className="inline-flex shrink-0 items-center gap-1.5 text-[13px] font-medium text-muted-foreground hover:text-foreground"
                >
                  <PencilSimpleIcon weight="fill" className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Edit</span>
                </button>
              </div>
            </div>

            {/* Interview mode radio cards matching Frame 13 */}
            <div className="space-y-3">
              <h3 className="text-[14px] font-semibold text-foreground">Interview mode</h3>
              <div className="grid gap-3 sm:grid-cols-2">
                {(
                  [
                    {
                      key: "copilot",
                      title: "Copilot",
                      desc: "An interviewer reviews and asks each question; the viewee answers.",
                    },
                    {
                      key: "ai_only",
                      title: "AI only",
                      desc: "AI is the interviewer and asks automatically. The viewee answers.",
                    },
                  ] as const
                ).map((modeOpt) => {
                  const selected = state.draft.mode === modeOpt.key
                  return (
                    <button
                      key={modeOpt.key}
                      type="button"
                      onClick={() => ctrl.updateDraft({ mode: modeOpt.key })}
                      className={`flex items-start gap-3 rounded-xl border p-4 text-left transition-colors ${
                        selected
                          ? "border-ev-violet/70 bg-ev-selected"
                          : "border-border bg-card hover:bg-secondary/40"
                      }`}
                    >
                      <span
                        className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
                          selected ? "border-ev-violet" : "border-muted-foreground/60"
                        }`}
                        aria-hidden="true"
                      >
                        {selected && <span className="h-2 w-2 rounded-full bg-ev-violet" />}
                      </span>
                      <div>
                        <div className="text-[14px] font-semibold text-foreground">{modeOpt.title}</div>
                        <div className="mt-0.5 text-[13px] text-muted-foreground">{modeOpt.desc}</div>
                      </div>
                    </button>
                  )
                })}
              </div>
            </div>

            {/* Role picker: copilot needs a human interviewer; AI-only has only the viewee */}
            {state.draft.mode === "copilot" ? (
              <div className="space-y-3">
                <h3 className="text-[14px] font-semibold text-foreground">Your role</h3>
                <div className="grid gap-3 sm:grid-cols-2">
                  {(
                    [
                      {
                        key: "interviewer",
                        title: "Interviewer",
                        desc: "Review, edit and ask questions. Wait for the viewee answer.",
                      },
                      {
                        key: "viewee",
                        title: "Viewee",
                        desc: "Open the candidate view and answer the asked questions.",
                      },
                    ] as const
                  ).map((roleOpt) => {
                    const selected = state.draft.role === roleOpt.key
                    return (
                      <button
                        key={roleOpt.key}
                        type="button"
                        onClick={() => ctrl.updateDraft({ role: roleOpt.key })}
                        className={`flex items-start gap-3 rounded-xl border p-4 text-left transition-colors ${
                          selected
                            ? "border-ev-violet/70 bg-ev-selected"
                            : "border-border bg-card hover:bg-secondary/40"
                        }`}
                      >
                        <span
                          className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
                            selected ? "border-ev-violet" : "border-muted-foreground/60"
                          }`}
                          aria-hidden="true"
                        >
                          {selected && <span className="h-2 w-2 rounded-full bg-ev-violet" />}
                        </span>
                        <div>
                          <div className="text-[14px] font-semibold text-foreground">{roleOpt.title}</div>
                          <div className="mt-0.5 text-[13px] text-muted-foreground">{roleOpt.desc}</div>
                        </div>
                      </button>
                    )
                  })}
                </div>
              </div>
            ) : (
              <div className="rounded-xl border border-border bg-card px-4 py-3 text-[13px] text-muted-foreground">
                <span className="font-semibold text-foreground">Role: Viewee.</span> The AI asks the
                questions. No human interviewer is needed.
              </div>
            )}

            {/* Interview settings: timers, extra time, media and practice */}
            <div className="space-y-3 rounded-xl border border-border bg-card p-4">
              <div>
                <h3 className="text-[14px] font-semibold text-foreground">Interview settings</h3>
                <p className="mt-0.5 text-[12.5px] text-muted-foreground">
                  Limits are written into the brief, so both sides see the plan. Flags stay beside the
                  verdict and never change the score.
                </p>
              </div>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <label className="space-y-1 text-[12.5px] text-muted-foreground">
                  <span className="block font-medium text-foreground">Question limit (seconds)</span>
                  <input
                    type="number"
                    min={30}
                    max={3600}
                    value={state.draft.questionLimitSeconds}
                    onChange={(e) => ctrl.updateDraft({ questionLimitSeconds: Number(e.target.value) || 180 })}
                    className="h-9 w-full rounded-lg border border-border bg-background px-2.5 text-[13px] text-foreground tabular-nums focus:outline-none focus:ring-2 focus:ring-ring/40"
                  />
                </label>
                <label className="space-y-1 text-[12.5px] text-muted-foreground">
                  <span className="block font-medium text-foreground">Total limit (minutes)</span>
                  <input
                    type="number"
                    min={1}
                    max={360}
                    value={state.draft.totalLimitMinutes}
                    onChange={(e) => ctrl.updateDraft({ totalLimitMinutes: Number(e.target.value) || 30 })}
                    className="h-9 w-full rounded-lg border border-border bg-background px-2.5 text-[13px] text-foreground tabular-nums focus:outline-none focus:ring-2 focus:ring-ring/40"
                  />
                </label>
                <label className="space-y-1 text-[12.5px] text-muted-foreground">
                  <span className="block font-medium text-foreground">Extra time (accessibility, %)</span>
                  <input
                    type="number"
                    min={0}
                    max={100}
                    value={state.draft.extraTimePercent}
                    onChange={(e) => ctrl.updateDraft({ extraTimePercent: Math.max(0, Math.min(100, Number(e.target.value) || 0)) })}
                    className="h-9 w-full rounded-lg border border-border bg-background px-2.5 text-[13px] text-foreground tabular-nums focus:outline-none focus:ring-2 focus:ring-ring/40"
                  />
                </label>
                <label className="space-y-1 text-[12.5px] text-muted-foreground">
                  <span className="block font-medium text-foreground">Link valid (hours)</span>
                  <input
                    type="number"
                    min={1}
                    max={168}
                    value={state.draft.linkTtlHours}
                    onChange={(e) => ctrl.updateDraft({ linkTtlHours: Number(e.target.value) || 24 })}
                    className="h-9 w-full rounded-lg border border-border bg-background px-2.5 text-[13px] text-foreground tabular-nums focus:outline-none focus:ring-2 focus:ring-ring/40"
                  />
                </label>
              </div>
              <div className="flex flex-wrap gap-x-5 gap-y-2 text-[13px] text-foreground">
                <label className="inline-flex cursor-pointer items-center gap-2 select-none">
                  <input
                    type="checkbox"
                    checked={state.draft.cameraEnabled}
                    onChange={(e) => ctrl.updateDraft({ cameraEnabled: e.target.checked })}
                  />
                  Camera snapshots (local)
                </label>
                <label className="inline-flex cursor-pointer items-center gap-2 select-none">
                  <input
                    type="checkbox"
                    checked={state.draft.sttEnabled}
                    onChange={(e) => ctrl.updateDraft({ sttEnabled: e.target.checked })}
                  />
                  Voice recording with local speech-to-text
                </label>
                <label className="inline-flex cursor-pointer items-center gap-2 select-none">
                  <input
                    type="checkbox"
                    checked={state.draft.practice}
                    onChange={(e) => ctrl.updateDraft({ practice: e.target.checked })}
                  />
                  Practice run (no score)
                </label>
              </div>
            </div>

            <div className="rounded-xl border border-border bg-card px-4 py-3 text-[12.5px] leading-relaxed text-muted-foreground">
              <span className="font-semibold text-foreground">What is logged: </span>
              the viewee sees a notice before the first question. The interview logs time per question,
              draft history, tab switches and time away, fullscreen exits, paste and copy events,
              typing speed and idle time. Camera, microphone and speech-to-text data are logged only
              when those options are on. All of it stays on this machine.
            </div>

            {/* Allow cloning toggle matching Frame 13 */}
            <label className="inline-flex cursor-pointer items-center gap-3 text-[13.5px] text-foreground select-none">
              <button
                type="button"
                role="switch"
                aria-checked={state.draft.fetchRemote}
                onClick={() => ctrl.updateDraft({ fetchRemote: !state.draft.fetchRemote })}
                className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors ${
                  state.draft.fetchRemote ? "bg-ev-accent" : "bg-secondary"
                }`}
              >
                <span
                  className={`inline-block h-3.5 w-3.5 transform rounded-full bg-white transition-transform ${
                    state.draft.fetchRemote ? "translate-x-[18px]" : "translate-x-[3px]"
                  }`}
                />
              </button>
              <span>Allow cloning repository URLs for this interview</span>
            </label>

            <footer className="mt-auto flex items-center justify-between border-t border-border pt-[22px] pb-2">
              <Button variant="ghost" onClick={() => ctrl.goStep("repos")} className="h-[38px] text-[14px]">
                <ArrowLeftIcon weight="fill" className="mr-1.5 h-3.5 w-3.5" />
                Back
              </Button>
              <Button
                disabled={busy}
                onClick={() => void ctrl.startInterview()}
                className="h-[38px] rounded-lg bg-ev-accent px-4 text-[14px] font-medium text-white hover:bg-ev-accent-hover"
              >
                <PlayIcon weight="fill" className="mr-2 h-3.5 w-3.5" aria-hidden="true" />
                <span>
                  {busy
                    ? "Starting…"
                    : state.draft.mode === "copilot"
                      ? `Start as ${state.draft.role}`
                      : "Start as viewee"}
                </span>
              </Button>
            </footer>
          </section>
        )}
      </div>
    </div>
  )
}
