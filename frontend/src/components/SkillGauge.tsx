import { ArrowUpRightIcon } from "@phosphor-icons/react"
import type { SkillGaugeProps } from "../types/components"

export function SkillGauge({ label, level, sourceLabel, onSourceClick }: SkillGaugeProps) {
  return <div className="skill">
    <div className="dial">
      <svg viewBox="0 0 98 98" aria-hidden="true">
        {[0,1,2,3].map(i => <path key={i} transform={`rotate(${i*90} 49 49)`} d="M55 5.5 A44 44 0 0 1 92.5 43"
          fill="none" stroke={i < (level ?? 0) ? "var(--ev-violet)" : "var(--track)"} strokeWidth="9" strokeLinecap="round" />)}
      </svg>
      <span><strong>{level ?? "—"}</strong> / 4</span>
    </div>
    <h3>{label}</h3>
    {sourceLabel && onSourceClick ? <button onClick={onSourceClick}>{sourceLabel} <ArrowUpRightIcon weight="fill"/></button> : <small>{level == null ? "Not assessed" : ""}</small>}
  </div>
}
