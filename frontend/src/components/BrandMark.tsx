import type { BrandMarkProps } from "../types/components"

export function BrandMark({ size = "md" }: BrandMarkProps) {
  const box = size === "sm" ? "h-6 w-6 rounded-[7px]" : "h-7 w-7 rounded-[8px]"
  const icon = size === "sm" ? "h-3.5 w-3.5" : "h-4 w-4"
  return (
    <span className="inline-flex items-center gap-2.5 select-none">
      <span
        className={`${box} inline-flex shrink-0 items-center justify-center bg-ev-accent text-white shadow-sm`}
        aria-hidden="true"
      >
        <svg viewBox="0 0 24 24" className={icon} fill="none" stroke="currentColor" strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round">
          <path d="M5 12.5l4.5 4.5L19 7.5" />
          <circle cx="19" cy="17.5" r="1.8" fill="currentColor" stroke="none" />
        </svg>
      </span>
      <span className="text-[16px] font-semibold tracking-[-0.35px] text-foreground">
        Evident
      </span>
    </span>
  )
}
