import { MinusCircleIcon, QuotesIcon } from "@phosphor-icons/react"
import { useMemo } from "react"
import { parseSafeMarkdown } from "../lib/job-description"
import type { JobDescriptionCitationViewProps } from "../types/components"
import type { SafeMarkdownInline } from "../types/domain"

function renderInlines(inlines: readonly SafeMarkdownInline[]) {
  return inlines.map((token, idx) => {
    switch (token.kind) {
      case "bold":
        return (
          <strong key={idx} className="font-semibold text-foreground">
            {token.value}
          </strong>
        )
      case "code":
        return (
          <code
            key={idx}
            className="rounded bg-secondary px-1.5 py-0.5 font-mono text-[12px] text-foreground"
          >
            {token.value}
          </code>
        )
      case "text":
        return <span key={idx}>{token.value}</span>
    }
  })
}

export function JobDescriptionCitationView({
  context,
  fullText,
  showFullDocument,
  onToggleFullDocument,
}: JobDescriptionCitationViewProps) {
  const blocks = useMemo(() => parseSafeMarkdown(fullText), [fullText])
  const visibleBlocks = blocks[0]?.kind === "heading" && blocks[0].level === 1
    ? blocks.slice(1)
    : blocks
  const hasFullDoc = visibleBlocks.length > 0

  return (
    <div className="space-y-[20px] [overflow-wrap:anywhere]">
      {/* Role header row */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h3 className="text-[21px] font-[550] leading-[29px] tracking-[-0.4px] text-foreground">
            {context.meta.title}
          </h3>
          {context.meta.subtitle && (
            <p className="mt-[5px] text-[14px] leading-[21px] text-muted-foreground">{context.meta.subtitle}</p>
          )}
        </div>
        {hasFullDoc && (
          <button
            type="button"
            onClick={onToggleFullDocument}
            className="shrink-0 py-[4px] text-[14px] font-medium text-ev-lav transition-colors hover:underline"
          >
            {showFullDocument ? "Back to citation" : "View full document"}
          </button>
        )}
      </div>

      {showFullDocument && hasFullDoc ? (
        <div className="max-h-[340px] overflow-y-auto space-y-[14px] pr-3 text-[15px] leading-[23px] text-foreground/90">
          {visibleBlocks.map((block, idx) => {
            if (block.kind === "heading") {
              if (block.level === 1) {
                return (
                  <h4 key={idx} className="pt-1 text-[16px] font-semibold text-foreground">
                    {renderInlines(block.inlines)}
                  </h4>
                )
              }
              if (block.level === 2) {
                return (
                  <h5 key={idx} className="pt-2 text-[14.5px] font-semibold text-foreground">
                    {renderInlines(block.inlines)}
                  </h5>
                )
              }
              return (
                <h6 key={idx} className="pt-1 text-[15px] leading-[22px] font-semibold text-foreground">
                  {renderInlines(block.inlines)}
                </h6>
              )
            }
            if (block.kind === "list") {
              return (
                <ul key={idx} className="list-disc space-y-1.5 pl-5 text-foreground/90">
                  {block.items.map((item, itemIdx) => (
                    <li key={itemIdx}>{renderInlines(item)}</li>
                  ))}
                </ul>
              )
            }
            return (
              <p key={idx} className="text-foreground/90">
                {renderInlines(block.inlines)}
              </p>
            )
          })}
        </div>
      ) : (
        <>
          {/* Violet quoted selected requirement */}
          {context.selectedRequirement ? (
            <blockquote className="flex items-start gap-[12px] rounded-r-[9px] border-l-[3px] border-ev-violet bg-ev-selected px-[18px] py-[15px] dark:bg-[#2e263f] dark:border-[#a47af7]">
              <QuotesIcon
                weight="fill"
                className="mt-0.5 size-[22px] shrink-0 text-ev-lav"
                aria-hidden="true"
              />
              <p className="text-[17px] font-[490] leading-[26px] tracking-[-0.26px] text-foreground">
                {context.selectedRequirement}
              </p>
            </blockquote>
          ) : hasFullDoc ? (
            <div className="rounded-xl border border-border bg-background p-4 text-[13.5px] text-muted-foreground">
              Select “View full document” to read the saved job description.
            </div>
          ) : null}

          {/* Other related requirements */}
          {context.relatedRequirements.length > 0 && (
            <div className="space-y-[12px] pt-[3px]">
              <h4 className="text-[15px] leading-[22px] font-semibold text-foreground">
                {context.relatedHeading}
              </h4>
              <ul className="list-disc space-y-[12px] pl-[26px] text-[15px] leading-[23px] text-foreground/85 marker:text-muted-foreground">
                {context.relatedRequirements.map((req, idx) => (
                  <li key={idx}>{req}</li>
                ))}
              </ul>
            </div>
          )}

          {/* Metadata strip (priority, assessment, count) */}
          {(context.priority || context.assessmentLabel || context.positionLabel) && (
            <div className="flex flex-wrap items-center justify-between gap-4 pt-[2px] text-[14px] text-muted-foreground">
              <span>{context.priority ?? ""}</span>
              {context.assessmentLabel && (
                <span className="inline-flex items-center gap-1.5 text-foreground/90">
                  <MinusCircleIcon weight="fill" className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
                  <span>{context.assessmentLabel}</span>
                </span>
              )}
              <span className="tabular-nums">{context.positionLabel ?? ""}</span>
            </div>
          )}
        </>
      )}
    </div>
  )
}
