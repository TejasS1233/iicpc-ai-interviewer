import {
  ArrowUpRightIcon,
  CodeIcon, BriefcaseIcon,
  FileTextIcon,
  GitCommitIcon,
  ChatTextIcon,
} from "@phosphor-icons/react"
import { classifyCitationKind, formatEvidenceChipLabel } from "../lib/citations"
import type { EvidenceChipProps } from "../types/components"

export function EvidenceChip({ reference, label, onClick }: EvidenceChipProps) {
  const kind = classifyCitationKind(reference)
  const text = label ?? formatEvidenceChipLabel(reference)
  const Icon =
    kind === "job_description" ? BriefcaseIcon : kind === "commit"
      ? GitCommitIcon
      : kind === "answer"
        ? ChatTextIcon
        : kind === "code"
          ? CodeIcon
          : FileTextIcon

  return (
    <button
      type="button"
      onClick={() => onClick(reference)}
      className="inline-flex items-center gap-1.5 rounded-md border border-border bg-secondary/70 px-2.5 py-1 text-[12px] font-medium text-foreground transition-colors hover:border-ev-violet/60 hover:bg-ev-selected"
    >
      <Icon weight="fill" className="h-3.5 w-3.5 shrink-0 text-ev-lav" aria-hidden="true" />
      <span className="truncate max-w-[260px]">{text}</span>
      <ArrowUpRightIcon weight="fill" className="h-3 w-3 shrink-0 text-muted-foreground" aria-hidden="true" />
    </button>
  )
}
