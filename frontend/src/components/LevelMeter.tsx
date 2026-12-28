import type { LevelMeterProps } from "../types/components"

export function LevelMeter({ level, size = "sm", labelVariant = "number" }: LevelMeterProps) {
  const isUnassessed = typeof level !== "number" || !Number.isFinite(level)

  if (isUnassessed && size !== "lg") {
    return (
      <span className="text-[13px] text-muted-foreground">
        Unassessed
      </span>
    )
  }

  const clamped = isUnassessed ? 0 : Math.max(0, Math.min(4, Math.round(level)))
  const pipWidth = size === "lg" ? "w-[22.75px]" : "w-[13.25px]"
  const gap = size === "lg" ? "gap-[5px]" : "gap-[5px]"

  return (
    <span className="inline-flex items-center gap-3">
      <span className={`inline-flex items-center ${gap}`} aria-hidden="true">
        {[1, 2, 3, 4].map((step) => (
          <span
            key={step}
            className={`h-[8px] ${pipWidth} rounded-[2px] ${
              step <= clamped ? "bg-[#9a71ef]" : "bg-secondary"
            }`}
          />
        ))}
      </span>
      <span
        className={
          labelVariant === "level"
            ? "w-[85px] text-right text-[13px] text-muted-foreground tabular-nums"
            : "text-[13.5px] font-medium text-foreground tabular-nums"
        }
      >
        {isUnassessed
          ? "Unassessed"
          : labelVariant === "level"
            ? `Level ${clamped}`
            : clamped}
      </span>
    </span>
  )
}
