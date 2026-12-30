import { CaretDownIcon, CaretRightIcon, TrashIcon } from "@phosphor-icons/react"
import { useEffect, useId, useState } from "react"
import { filterFlags, flagCounts, formatClock, formatDuration, groupFlags, sortFlags } from "../lib/integrity"
import type { IntegrityPanelProps, IntegritySeverityFilter } from "../lib/integrity"
import type { IntegrityFlagDto, IntegrityQuestionDto, TurnDto } from "../types/api"

function DraftReplay({ history }: { readonly history: readonly { readonly ms: number; readonly text: string }[] }) {
  const [index, setIndex] = useState(history.length - 1)
  const [playing, setPlaying] = useState(false)
  useEffect(() => {
    if (!playing || index >= history.length - 1) return
    const timer = window.setTimeout(() => {
      const next = Math.min(history.length - 1, index + 1)
      setIndex(next)
      if (next >= history.length - 1) setPlaying(false)
    }, 350)
    return () => window.clearTimeout(timer)
  }, [playing, index, history.length])
  const current = history[Math.max(0, Math.min(history.length - 1, index))]
  if (!current) return null
  return (
    <div className="mt-2 space-y-1.5 rounded-md border border-border bg-background p-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11.5px] text-muted-foreground">
        <span>
          Draft replay: step {index + 1} of {history.length} · {Math.round(current.ms / 100) / 10} s · {current.text.length} chars
        </span>
        <span className="flex gap-2">
          <button
            type="button"
            className="rounded border border-border px-2 py-0.5 text-[11.5px] text-foreground"
            onClick={() => setIndex(0)}
          >
            Start
          </button>
          <button
            type="button"
            className="rounded border border-border px-2 py-0.5 text-[11.5px] text-foreground"
            onClick={() => {
              if (!playing && index >= history.length - 1) setIndex(0)
              setPlaying((value) => !value)
            }}
          >
            {playing ? "Pause" : "Replay typing"}
          </button>
        </span>
      </div>
      <pre className="max-h-32 overflow-y-auto whitespace-pre-wrap break-words font-mono text-[11.5px] text-foreground/90">
        {current.text || "(empty)"}
      </pre>
    </div>
  )
}

function SeverityBadge({ severity }: { readonly severity: string }) {
  const tone =
    severity === "flag"
      ? "bg-ev-bad/15 text-ev-bad"
      : severity === "notice"
        ? "bg-ev-warn/15 text-ev-warn"
        : "bg-secondary text-muted-foreground"
  return (
    <span className={`inline-flex rounded px-1.5 py-0.5 text-[11px] font-medium uppercase tracking-wide ${tone}`}>
      {severity}
    </span>
  )
}

function FlagRow({
  flag,
  busy,
  onReview,
}: {
  readonly flag: IntegrityFlagDto
  readonly busy: boolean
  readonly onReview: IntegrityPanelProps["onReview"]
}) {
  const [note, setNote] = useState(flag.review?.note ?? "")
  const [saving, setSaving] = useState(false)
  const helperId = useId()
  const status = flag.review?.status ?? "open"
  const savedNote = flag.review?.note ?? ""
  const statusLabel = status === "acknowledged" ? "Acknowledged" : status === "dismissed" ? "Dismissed" : "Open"
  const currentStatus: "acknowledged" | "dismissed" = status === "dismissed" ? "dismissed" : "acknowledged"
  const disabled = busy || saving

  const apply = async (next: "open" | "acknowledged" | "dismissed") => {
    setSaving(true)
    try {
      await onReview(flag.id, { status: next, note })
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="rounded-lg border border-border bg-card p-3.5 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <SeverityBadge severity={flag.severity} />
          <span className="text-[13.5px] font-medium text-foreground">{flag.title}</span>
          {flag.turn != null && <span className="text-[12px] text-muted-foreground">Question {flag.turn}</span>}
        </div>
        {flag.time && <span className="font-mono text-[11.5px] text-muted-foreground">{flag.time.slice(0, 19).replace("T", " ")}</span>}
      </div>
      <p className="text-[12.5px] leading-relaxed text-muted-foreground">{flag.detail}</p>
      <div className="grid gap-1 text-[12px] text-muted-foreground sm:grid-cols-2">
        <span>
          Observed: <span className="text-foreground/90">{typeof flag.observed === "object" ? JSON.stringify(flag.observed) : String(flag.observed ?? "—")}</span>
        </span>
        <span>
          Threshold: <span className="text-foreground/90">{typeof flag.threshold === "object" ? JSON.stringify(flag.threshold) : String(flag.threshold ?? "—")}</span>
        </span>
      </div>
      <div className="space-y-1.5 pt-1">
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={note}
            maxLength={500}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Reviewer note (optional)"
            aria-label={`Reviewer note for ${flag.title}`}
            aria-describedby={helperId}
            disabled={saving}
            className="h-8 min-w-[180px] flex-1 rounded-md border border-border bg-background px-2.5 text-[12.5px] text-foreground focus:outline-none focus:ring-2 focus:ring-ring/40 disabled:opacity-60"
          />
          {(["acknowledged", "dismissed"] as const).map((next) => (
            <button
              key={next}
              type="button"
              disabled={disabled}
              onClick={() => void apply(next)}
              aria-pressed={status === next}
              className={`h-8 rounded-md border px-2.5 text-[12px] font-medium transition-colors disabled:opacity-60 ${
                status === next
                  ? "border-ev-violet/70 bg-ev-selected text-ev-lav"
                  : "border-border text-muted-foreground hover:text-foreground"
              }`}
            >
              {next === "acknowledged" ? "Acknowledge" : "Dismiss"}
            </button>
          ))}
          {status !== "open" && (
            <button
              type="button"
              disabled={disabled}
              onClick={() => void apply(currentStatus)}
              className="h-8 rounded-md border border-border px-2.5 text-[12px] font-medium text-foreground hover:text-ev-lav disabled:opacity-60"
            >
              Update note
            </button>
          )}
          {status !== "open" && (
            <button
              type="button"
              disabled={disabled}
              onClick={() => void apply("open")}
              className="h-8 rounded-md border border-border px-2.5 text-[12px] font-medium text-muted-foreground hover:text-foreground disabled:opacity-60"
            >
              Reopen
            </button>
          )}
        </div>
        <p id={helperId} className="text-[11.5px] leading-relaxed text-muted-foreground">
          Acknowledge or Dismiss saves the note together with the status. Use Update note to change a saved note without reopening.
        </p>
        <p className="text-[11.5px] text-muted-foreground" aria-live="polite">
          Status: <span className="font-medium text-foreground/90">{statusLabel}</span>
          {savedNote && status !== "open" ? (
            <> · Saved note: <span className="text-foreground/90">{savedNote}</span></>
          ) : null}
          {saving ? " · Saving…" : ""}
        </p>
      </div>
    </div>
  )
}

function QuestionRow({
  row,
  turn,
  snapshotUrl,
}: {
  readonly row: IntegrityQuestionDto
  readonly turn?: TurnDto
  readonly snapshotUrl: (name: string) => string
}) {
  const [open, setOpen] = useState(false)
  const draftHistory = Array.isArray(turn?.draft_history) ? turn.draft_history : []
  return (
    <>
      <tr>
        <td className="py-2 pr-2 tabular-nums">{row.turn}</td>
        <td className="py-2 pr-2 tabular-nums">{formatClock(row.duration_seconds)}</td>
        <td className="py-2 pr-2 tabular-nums">{row.limit_seconds ? formatClock(row.limit_seconds) : "—"}</td>
        <td className="py-2 pr-2 tabular-nums">{row.word_count ?? "—"}</td>
        <td className="py-2 pr-2 tabular-nums">{row.wpm ?? "—"}</td>
        <td className="py-2 pr-2 tabular-nums">{row.paste_count ?? 0}</td>
        <td className="py-2 pr-2 tabular-nums">{row.tab_switches ?? 0}</td>
        <td className="py-2 pr-2 tabular-nums">{row.timed_out ? "yes" : "no"}</td>
        <td className="py-2">
          <button type="button" className="inline-flex items-center gap-1 text-[12px] text-ev-lav" onClick={() => setOpen((v) => !v)} aria-expanded={open}>
            {open ? <CaretDownIcon aria-hidden="true" /> : <CaretRightIcon aria-hidden="true" />}
            Details
          </button>
        </td>
      </tr>
      {open && (
        <tr>
          <td colSpan={9} className="pb-3">
            <div className="rounded-lg border border-border bg-card p-3 text-[12px] leading-relaxed text-muted-foreground space-y-1">
              <p className="text-foreground/90">{row.question}</p>
              <p>
                Reading time {row.first_keystroke_seconds != null ? `${row.first_keystroke_seconds} s` : "—"} · typing{" "}
                {row.typing_seconds != null ? `${row.typing_seconds} s` : "—"} · idle{" "}
                {row.idle_seconds != null ? `${row.idle_seconds} s` : "—"} · pasted {row.pasted_chars ?? 0} chars · edits{" "}
                {row.edit_count ?? 0} · deletes {row.delete_count ?? 0} · copies {row.copy_count ?? 0} · time away{" "}
                {row.time_away_seconds ?? 0} s · waiting before next question{" "}
                {row.waiting_seconds != null ? `${row.waiting_seconds} s` : "—"}
              </p>
              {row.large_delete_rewrite && <p className="text-ev-warn">Large delete then quick rewrite was detected.</p>}
              {row.speech_text && (
                <p>
                  Speech text: {row.speech_text} (overlap {row.speech_overlap != null ? Math.round(row.speech_overlap * 100) + "%" : "—"})
                </p>
              )}
              {row.audio && <p>Microphone: {JSON.stringify(row.audio)}</p>}
              {row.snapshot && (
                <div className="pt-1">
                  <img
                    src={snapshotUrl(row.snapshot)}
                    alt={`Camera snapshot for question ${row.turn}`}
                    className="h-28 w-auto rounded-md border border-border"
                  />
                  {row.snapshot_faces != null && <p>Local face count: {row.snapshot_faces}</p>}
                </div>
              )}
              {draftHistory.length > 1 && <DraftReplay history={draftHistory} />}
            </div>
          </td>
        </tr>
      )}
    </>
  )
}

const FILTERS: readonly { readonly key: IntegritySeverityFilter; readonly label: string }[] = [
  { key: "all", label: "All" },
  { key: "flags", label: "Flags" },
  { key: "notices", label: "Notices" },
]

/**
 * The report's Interview integrity block: separate from the verdict and skill
 * levels. Flags are facts beside the verdict; they never change the score.
 * The compact summary is always visible; the detailed reviewer view is on demand.
 */
export function IntegrityPanel(props: IntegrityPanelProps) {
  const { integrity, turns, origin, practice, busyFlag, deleting, fileUrl, snapshotUrl, onReview, onDelete } = props
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [detailOpen, setDetailOpen] = useState(false)
  const [filter, setFilter] = useState<IntegritySeverityFilter>("all")
  const [noticesOpen, setNoticesOpen] = useState(false)
  const detailId = useId()
  const noticesId = useId()

  if (!integrity) {
    return (
      <section className="rounded-xl border border-border bg-card p-5 space-y-2">
        <h2 className="text-[17px] font-semibold text-foreground">Interview integrity</h2>
        <p className="text-[13px] text-muted-foreground">
          No integrity data was recorded for this run. Old runs and harness runs do not carry timing or signal data.
        </p>
      </section>
    )
  }
  const summary = (integrity.summary ?? {}) as Record<string, unknown>
  const counts = flagCounts(integrity)
  const flags = sortFlags(integrity.flags)
  const filteredGroups = groupFlags(filterFlags(flags, filter))
  const secondary = [...filteredGroups.notices, ...filteredGroups.info]
  const questions = integrity.questions ?? []
  const timeline = integrity.timeline ?? []
  const notes = integrity.notes ?? []
  const settings = integrity.settings ?? {}
  const compactStats: readonly (readonly [string, string | number])[] = [
    ["Flags", counts.flagged],
    ["Notices", counts.notices],
    ["Questions", String(summary.total_questions ?? 0)],
    ["Avg per question", formatClock(summary.average_question_seconds as number | null)],
  ]

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-[17px] font-semibold text-foreground">Interview integrity</h2>
          <p className="mt-1 max-w-3xl text-[12.5px] leading-relaxed text-muted-foreground">
            {integrity.rank_policy || "Flags are facts beside the verdict. They never change the verdict, the skill levels or the ranking."}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a
            className="inline-flex h-8 items-center rounded-md border border-border px-3 text-[12px] font-medium text-foreground hover:text-ev-lav"
            href={fileUrl("events.json")}
            download
          >
            events.json
          </a>
          <a
            className="inline-flex h-8 items-center rounded-md border border-border px-3 text-[12px] font-medium text-foreground hover:text-ev-lav"
            href={fileUrl("events.csv")}
            download
          >
            events.csv
          </a>
          <a
            className="inline-flex h-8 items-center rounded-md border border-border px-3 text-[12px] font-medium text-foreground hover:text-ev-lav"
            href={fileUrl("integrity.json")}
            download
          >
            integrity.json
          </a>
          {origin === "ui" && (
            <button
              type="button"
              disabled={deleting}
              onClick={() => {
                if (!confirmDelete) {
                  setConfirmDelete(true)
                  return
                }
                void onDelete()
              }}
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-ev-bad/40 px-3 text-[12px] font-medium text-ev-bad hover:bg-ev-bad/10"
            >
              <TrashIcon weight="fill" className="h-3.5 w-3.5" aria-hidden="true" />
              {deleting ? "Deleting…" : confirmDelete ? "Confirm delete" : "Delete this session"}
            </button>
          )}
        </div>
      </div>

      {practice && (
        <p className="rounded-lg border border-border bg-card px-3 py-2 text-[12.5px] text-muted-foreground">
          This is a practice run. It is not scored and it stays out of the ranking.
        </p>
      )}

      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Integrity summary">
        {compactStats.map(([label, value]) => (
          <span
            key={label}
            className="inline-flex items-baseline gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-[12px] text-muted-foreground"
          >
            {label}{" "}
            <strong className="text-[14px] font-medium text-foreground tabular-nums">{String(value)}</strong>
          </span>
        ))}
        <button
          type="button"
          aria-expanded={detailOpen}
          aria-controls={detailId}
          onClick={() => setDetailOpen((value) => !value)}
          className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border px-3 text-[12px] font-medium text-foreground hover:text-ev-lav"
        >
          {detailOpen ? <CaretDownIcon aria-hidden="true" /> : <CaretRightIcon aria-hidden="true" />}
          {detailOpen ? "Hide integrity details" : "Show integrity details"}
        </button>
      </div>

      {detailOpen && (
        <div id={detailId} className="space-y-4">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-6">
            {[
              ["Flags", counts.flagged],
              ["Notices", counts.notices],
              ["Questions", summary.total_questions ?? 0],
              ["Avg per question", formatClock(summary.average_question_seconds as number | null)],
              ["Total answer time", formatDuration(summary.total_answer_seconds as number | null)],
              ["Total time", formatDuration(summary.total_seconds as number | null)],
              ["Tab switches", summary.tab_switches ?? 0],
              ["Time away", formatDuration(summary.time_away_seconds as number | null)],
              ["Paste events", summary.paste_events ?? 0],
              ["Pasted chars", summary.pasted_chars ?? 0],
              ["Copy events", summary.copy_events ?? 0],
              ["Timed out", Array.isArray(summary.timed_out_turns) ? summary.timed_out_turns.length : 0],
              ["Paused", formatDuration(summary.paused_seconds as number | null)],
              ["Added time", formatDuration(summary.extended_seconds as number | null)],
              ["Breaks", summary.breaks_used ?? 0],
              ["Fullscreen exits", summary.fullscreen_exits ?? 0],
              ["Offline events", summary.offline_events ?? 0],
              ["Device changes", summary.device_changes ? "yes" : "no"],
            ].map(([label, value]) => (
              <div key={String(label)} className="rounded-lg border border-border bg-card px-3 py-2">
                <div className="text-[11.5px] text-muted-foreground">{String(label)}</div>
                <div className="mt-0.5 text-[15px] font-medium text-foreground tabular-nums">{String(value)}</div>
              </div>
            ))}
          </div>

          <div className="rounded-xl border border-border bg-card p-4 text-[12px] text-muted-foreground">
            Plan: {formatDuration(settings.question_limit_seconds)} per question limit ·{" "}
            {formatDuration(settings.total_limit_seconds)} total · extra time {settings.extra_time_percent ?? 0}%
            {settings.allow_pause ? " · pause allowed" : ""} · link valid {settings.link_ttl_hours ?? 24} h
          </div>

          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-[14px] font-semibold text-foreground">Flags and notices</h3>
              {flags.length > 0 && (
                <div
                  role="group"
                  aria-label="Filter integrity signals"
                  className="inline-flex rounded-md border border-border bg-card p-0.5"
                >
                  {FILTERS.map(({ key, label }) => (
                    <button
                      key={key}
                      type="button"
                      aria-pressed={filter === key}
                      onClick={() => {
                        setFilter(key)
                        if (key === "notices") setNoticesOpen(true)
                        if (key === "flags") setNoticesOpen(false)
                      }}
                      className={`rounded px-2.5 py-1 text-[12px] font-medium transition-colors ${
                        filter === key ? "bg-ev-selected text-ev-lav" : "text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              )}
            </div>
            {flags.length === 0 ? (
              <p className="text-[13px] text-muted-foreground">No integrity signals recorded.</p>
            ) : (
              <div className="space-y-3">
                {filteredGroups.flags.length > 0 && (
                  <div className="space-y-2" aria-label="Flag-severity signals">
                    {filteredGroups.flags.map((flag) => (
                      <FlagRow
                        key={`${flag.id}:${flag.review?.status ?? "open"}:${flag.review?.note ?? ""}`}
                        flag={flag}
                        busy={busyFlag === flag.id}
                        onReview={onReview}
                      />
                    ))}
                  </div>
                )}
                {filter === "flags" && filteredGroups.flags.length === 0 && (
                  <p className="text-[12.5px] text-muted-foreground">No flag-severity signals were recorded.</p>
                )}
                {secondary.length > 0 && (
                  <div className="space-y-2">
                    <button
                      type="button"
                      aria-expanded={noticesOpen}
                      aria-controls={noticesId}
                      onClick={() => setNoticesOpen((value) => !value)}
                      className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium text-foreground hover:text-ev-lav"
                    >
                      {noticesOpen ? <CaretDownIcon aria-hidden="true" /> : <CaretRightIcon aria-hidden="true" />}
                      Notices ({secondary.length})
                    </button>
                    {noticesOpen && (
                      <div id={noticesId} className="space-y-2 rounded-lg border border-border/70 bg-background/40 p-2">
                        {secondary.map((flag) => (
                          <FlagRow
                            key={`${flag.id}:${flag.review?.status ?? "open"}:${flag.review?.note ?? ""}`}
                            flag={flag}
                            busy={busyFlag === flag.id}
                            onReview={onReview}
                          />
                        ))}
                      </div>
                    )}
                  </div>
                )}
                {filter === "notices" && secondary.length === 0 && (
                  <p className="text-[12.5px] text-muted-foreground">No notices were recorded.</p>
                )}
              </div>
            )}
          </div>

          {questions.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-[14px] font-semibold text-foreground">Per-question timing</h3>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[720px] text-left text-[12.5px] text-foreground [&_th]:pb-2 [&_th]:pr-2 [&_th]:text-[11.5px] [&_th]:font-medium [&_th]:text-muted-foreground">
                  <thead>
                    <tr className="border-b border-border">
                      <th>Turn</th>
                      <th>Time</th>
                      <th>Limit</th>
                      <th>Words</th>
                      <th>WPM</th>
                      <th>Pastes</th>
                      <th>Tab switches</th>
                      <th>Timed out</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {questions.map((row) => (
                      <QuestionRow
                        key={row.turn}
                        row={row}
                        turn={turns.find((item) => item.number === row.turn)}
                        snapshotUrl={snapshotUrl}
                      />
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {timeline.length > 0 && (
            <div className="space-y-2">
              <h3 className="text-[14px] font-semibold text-foreground">Timeline</h3>
              <div className="max-h-64 overflow-y-auto rounded-lg border border-border bg-card p-3">
                <ul className="space-y-1 text-[12px] text-muted-foreground">
                  {timeline.map((row, index) => (
                    <li key={`${row.at}-${row.type}-${index}`} className="flex flex-wrap gap-2">
                      <span className="font-mono tabular-nums">{row.at.slice(11, 19)}</span>
                      <span className="text-foreground/90">{row.label}</span>
                      {row.turn != null && <span>turn {row.turn}</span>}
                      {row.detail && <span>{row.detail}</span>}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          {notes.length > 0 && (
            <ul className="list-disc space-y-1 pl-5 text-[12px] text-muted-foreground">
              {notes.map((note, index) => (
                <li key={index}>{note}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  )
}
