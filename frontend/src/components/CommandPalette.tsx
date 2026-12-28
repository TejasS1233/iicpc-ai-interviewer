import {
  FileTextIcon,
  FolderIcon,
  GearSixIcon,
  LightningIcon,
  MagnifyingGlassIcon,
  PlusSquareIcon,
  ScalesIcon,
  SquaresFourIcon,
  SunIcon,
} from "@phosphor-icons/react"
import { useEffect, useRef } from "react"
import type { CommandPaletteProps, PaletteGroup, PaletteIconProps } from "../types/components"

function PaletteIcon({ kind }: PaletteIconProps) {
  const cls = "h-4 w-4 shrink-0 text-muted-foreground"
  switch (kind) {
    case "overview":
      return <SquaresFourIcon weight="fill" className={cls} />
    case "new":
      return <PlusSquareIcon weight="fill" className={cls} />
    case "runs":
      return <FolderIcon weight="fill" className={cls} />
    case "compare":
      return <ScalesIcon weight="fill" className={cls} />
    case "settings":
      return <GearSixIcon weight="fill" className={cls} />
    case "theme":
      return <SunIcon weight="fill" className={cls} />
    case "session":
      return <LightningIcon weight="fill" className="h-4 w-4 shrink-0 text-ev-lav" />
    case "run":
      return <FileTextIcon weight="fill" className={cls} />
  }
}

export function CommandPalette({
  open,
  query,
  items,
  activeIndex,
  onClose,
  onQueryChange,
  onSelectIndex,
  onSelectItem,
}: CommandPaletteProps) {
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (open) {
      requestAnimationFrame(() => inputRef.current?.focus())
    }
  }, [open])

  if (!open) return null

  const groups: PaletteGroup[] = []
  items.forEach((item, flatIndex) => {
    let group = groups.find((g) => g.name === item.group)
    if (!group) {
      group = { name: item.group, entries: [] }
      groups.push(group)
    }
    group.entries.push({ item, flatIndex })
  })

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/65 px-4 pt-[12vh] backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-label="Command palette"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div className="w-full max-w-xl overflow-hidden rounded-xl border border-border bg-popover shadow-2xl">
        <div className="flex items-center gap-3 border-b border-border px-4 py-3">
          <MagnifyingGlassIcon weight="fill" className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => onQueryChange(e.target.value)}
            placeholder="Search pages, runs, or actions…"
            aria-label="Search commands"
            className="w-full bg-transparent text-[14px] text-foreground placeholder:text-muted-foreground focus:outline-none"
          />
          <button
            type="button"
            onClick={onClose}
            className="rounded border border-border px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground hover:text-foreground"
          >
            Esc
          </button>
        </div>
        <div className="max-h-[380px] overflow-y-auto p-2">
          {groups.length === 0 ? (
            <div className="px-4 py-10 text-center text-[13.5px] text-muted-foreground">
              No matching pages, runs, or actions.
            </div>
          ) : (
            groups.map((group) => (
              <div key={group.name} className="mb-2 last:mb-0">
                <div className="px-2.5 py-1.5 text-[11.5px] font-medium text-muted-foreground">
                  {group.name}
                </div>
                {group.entries.map(({ item, flatIndex }) => {
                  const active = flatIndex === activeIndex
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onMouseEnter={() => onSelectIndex(flatIndex)}
                      onClick={() => onSelectItem(item)}
                      className={`flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left transition-colors ${
                        active ? "bg-ev-selected text-foreground" : "text-foreground/90 hover:bg-secondary/70"
                      }`}
                    >
                      <PaletteIcon kind={item.icon} />
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[13.5px] font-medium">{item.label}</div>
                        <div className="truncate text-[12px] text-muted-foreground">{item.subtitle}</div>
                      </div>
                    </button>
                  )
                })}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  )
}
