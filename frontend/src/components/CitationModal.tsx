import {
  ArrowRightIcon,
  BriefcaseIcon,
  ChatTextIcon,
  ClockCounterClockwiseIcon,
  CodeIcon,
  FileTextIcon,
  GitCommitIcon,
  XIcon,
} from "@phosphor-icons/react"
import { useEffect } from "react"
import { citationKindTitle } from "../lib/citations"
import type { CitationModalProps } from "../types/components"
import { JobDescriptionCitationView } from "./JobDescriptionCitationView"
import { Button } from "./ui/button"

export function CitationModal({
  open,
  request,
  showContext,
  showFullDocument = false,
  jobDescriptionContext = null,
  evidence,
  isLoading,
  errorMessage,
  onToggleContext,
  onToggleFullDocument,
  onClose,
}: CitationModalProps) {
  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose()
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [open, onClose])

  if (!open || !request) return null

  const isJobDescription = request.kind === "job_description"
  const kindTitle = citationKindTitle(request.kind)
  const errorText = errorMessage || (evidence && "error" in evidence ? evidence.error : null)

  const headerSubLabel = isJobDescription
    ? jobDescriptionContext?.meta.basename ?? null
    : request.label

  const HeaderIcon =
    request.kind === "job_description"
      ? BriefcaseIcon
      : request.kind === "commit"
        ? GitCommitIcon
        : request.kind === "answer"
          ? ChatTextIcon
          : request.kind === "code"
            ? CodeIcon
            : FileTextIcon

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-label={kindTitle}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div
        className={`flex max-h-[85vh] w-full flex-col overflow-hidden rounded-xl border border-border bg-popover shadow-2xl ${
          isJobDescription ? "max-w-[742px] px-[16px] sm:px-[28px] dark:bg-[#1d1d1e] dark:border-[#363636] sm:rounded-[18px]" : "max-w-2xl"
        }`}
      >
        <div className={`flex shrink-0 items-center justify-between border-b border-border ${isJobDescription ? "h-[72px] dark:border-[#363636]" : "px-6 py-4"}`}>
          <div className="flex min-w-0 items-center gap-2.5">
            {isJobDescription ? (
              <BriefcaseIcon weight="fill" className="size-[22px] shrink-0 text-ev-lav" aria-hidden="true" />
            ) : (
              <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-ev-selected text-ev-lav">
                <HeaderIcon weight="fill" className="h-4 w-4" aria-hidden="true" />
              </span>
            )}
            <div className="flex min-w-0 items-baseline gap-2">
              <h2 className={`shrink-0 font-semibold text-foreground ${isJobDescription ? "text-[18px] tracking-[-0.45px]" : "text-[15px]"}`}>{kindTitle}</h2>
              {headerSubLabel && (
                <span className="truncate text-[13px] text-muted-foreground">/ {headerSubLabel}</span>
              )}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close citation"
            className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-secondary/70 text-foreground/80 hover:bg-secondary hover:text-foreground"
          >
            <XIcon weight="fill" className="h-3.5 w-3.5" />
          </button>
        </div>

        <div className={`flex-1 overflow-y-auto ${isJobDescription ? "py-[23px]" : "px-6 py-5"}`}>
          {isLoading ? (
            <div className="space-y-2.5 py-6">
              <div className="h-4 w-1/3 animate-pulse rounded bg-secondary" />
              <div className="h-32 w-full animate-pulse rounded-lg bg-secondary" />
            </div>
          ) : errorText ? (
            <div className="rounded-lg border border-ev-bad/30 bg-ev-bad/10 px-4 py-3 text-[13.5px] text-ev-bad">
              {errorText}
            </div>
          ) : isJobDescription && jobDescriptionContext ? (
            <JobDescriptionCitationView
              context={jobDescriptionContext}
              fullText={
                evidence && "kind" in evidence && evidence.kind === "job_description"
                  ? evidence.text
                  : ""
              }
              showFullDocument={showFullDocument}
              onToggleFullDocument={onToggleFullDocument ?? (() => undefined)}
            />
          ) : evidence && "kind" in evidence && evidence.kind === "code" ? (
            <div className="overflow-x-auto rounded-lg border border-border bg-background">
              <div className="flex items-center justify-between border-b border-border px-3.5 py-2 text-[12px] text-muted-foreground">
                <span className="truncate font-medium text-foreground">{evidence.title}</span>
                <button
                  type="button"
                  onClick={onToggleContext}
                  className="whitespace-nowrap text-ev-lav hover:underline"
                >
                  {showContext ? "Hide context" : "Show context"}
                </button>
              </div>
              <pre className="py-2 font-mono text-[12.5px] leading-[1.6]">
                {evidence.lines.map((line) => {
                  const [hlStart, hlEnd] = evidence.highlight
                  const isCited = line.number >= hlStart && line.number <= hlEnd
                  if (!showContext && !isCited) return null
                  return (
                    <div
                      key={line.number}
                      className={`flex px-3.5 ${
                        isCited ? "bg-ev-selected/85 text-foreground" : "text-muted-foreground"
                      }`}
                    >
                      <span className="mr-4 w-9 shrink-0 select-none text-right opacity-60 tabular-nums">
                        {line.number}
                      </span>
                      <span className="whitespace-pre">{line.text}</span>
                    </div>
                  )
                })}
              </pre>
            </div>
          ) : evidence && "kind" in evidence && evidence.kind === "answer" ? (
            <div className="space-y-4">
              {evidence.question && (
                <div>
                  <div className="mb-1 text-[12px] font-medium text-muted-foreground">Question</div>
                  <p className="text-[14px] font-medium text-foreground">{evidence.question}</p>
                </div>
              )}
              <div className="rounded-lg border border-border bg-background p-4">
                <div className="mb-1 text-[12px] font-medium text-muted-foreground">Candidate answer</div>
                <p className="whitespace-pre-wrap text-[13.5px] leading-relaxed text-foreground">
                  {evidence.answer}
                </p>
              </div>
              {evidence.assessment && (
                <div>
                  <div className="mb-1 text-[12px] font-medium text-muted-foreground">Assessment</div>
                  <p className="text-[13.5px] text-muted-foreground">{evidence.assessment}</p>
                </div>
              )}
            </div>
          ) : evidence && "kind" in evidence ? (
            <div className="space-y-3">
              {evidence.highlight_quote && (
                <blockquote className="rounded-lg border-l-2 border-ev-violet bg-ev-selected/50 px-4 py-2.5 text-[13.5px] text-foreground">
                  {evidence.highlight_quote}
                </blockquote>
              )}
              <div className="overflow-x-auto rounded-lg border border-border bg-background">
                <div className="border-b border-border px-3.5 py-2 text-[12px] font-medium text-foreground">
                  {evidence.title}
                </div>
                <pre className="whitespace-pre-wrap p-4 font-mono text-[12.5px] leading-relaxed text-muted-foreground">
                  {evidence.text}
                </pre>
              </div>
            </div>
          ) : (
            <pre className="overflow-x-auto rounded-lg border border-border bg-background p-4 text-[12.5px] text-muted-foreground">
              {JSON.stringify(request.reference, null, 2)}
            </pre>
          )}
        </div>

        <div className={`flex shrink-0 items-center justify-between gap-4 border-t border-border text-muted-foreground ${isJobDescription ? "min-h-[76px] text-[13px] dark:border-[#363636]" : "px-6 py-3.5 text-[12.5px]"}`}>
          {isJobDescription ? (
            <>
              <span className="inline-flex items-center gap-2">
                <ClockCounterClockwiseIcon weight="fill" className="h-3.5 w-3.5" aria-hidden="true" />
                <span>
                  {"Saved with this " + (request.scope === "run" ? "report" : "interview")}
                  {jobDescriptionContext?.meta.savedDateLabel
                    ? ` · ${jobDescriptionContext.meta.savedDateLabel}`
                    : ""}
                </span>
              </span>
              <Button
                type="button"
                onClick={onClose}
                className="h-[36px] gap-[8px] rounded-[8px] bg-ev-accent px-[14px] text-[14px] font-medium text-white hover:bg-ev-accent-hover"
              >
                <span>{request.scope === "run" ? "Back to job fit" : "Back to interview"}</span>
                <ArrowRightIcon weight="fill" className="size-[16px]" aria-hidden="true" />
              </Button>
            </>
          ) : (
            <>
              <span>
                {request.reference.repo ? String(request.reference.repo) : "Saved with this workspace"}
                {request.reference.commit ? ` · ${String(request.reference.commit).slice(0, 7)}` : ""}
              </span>
              <button
                type="button"
                onClick={onClose}
                className="rounded-md bg-secondary px-3 py-1.5 text-[12.5px] font-medium text-foreground hover:bg-secondary/80"
              >
                Done
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
