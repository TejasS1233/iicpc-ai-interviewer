import { NotebookIcon } from "@phosphor-icons/react"
import { useInterviewerNotesController } from "../controllers/useInterviewerNotesController"
import type { InterviewerNoteItem, InterviewerNotesView } from "../controllers/useInterviewerNotesController"

const NOTE_SECTIONS: ReadonlyArray<{ readonly key: keyof InterviewerNotesView; readonly label: string }> = [
  { key: "verified", label: "Verified" },
  { key: "contradicted", label: "Contradicted" },
  { key: "unclear", label: "Unclear" },
]

const MAX_NOTE_CHARS = 180

function truncateNote(text: string): string {
  if (text.length <= MAX_NOTE_CHARS) return text
  return `${text.slice(0, MAX_NOTE_CHARS - 1).trimEnd()}…`
}

function NoteList({ items }: { readonly items: readonly InterviewerNoteItem[] }) {
  if (items.length === 0) {
    return <p className="mt-1 text-[12px] text-muted-foreground/80">None yet</p>
  }
  return (
    <ul className="mt-1.5 space-y-1.5">
      {items.map((item, index) => (
        <li
          key={index}
          className="rounded-lg border border-border bg-background px-2.5 py-1.5 text-[12px] leading-relaxed text-foreground/90"
        >
          <p>{truncateNote(item.text)}</p>
          {item.evidenceCount > 0 && (
            <span className="mt-1 inline-block text-[11px] text-muted-foreground">
              {item.evidenceCount} evidence {item.evidenceCount === 1 ? "item" : "items"}
            </span>
          )}
        </li>
      ))}
    </ul>
  )
}

/**
 * Interviewer-only live notes (verified / contradicted / unclear points from
 * the engine's notes_from). Never rendered for the viewee.
 */
export function InterviewerNotes({
  sessionId,
  refreshKey,
}: {
  readonly sessionId: string
  readonly refreshKey: number
}) {
  const { notes, loading, failed } = useInterviewerNotesController(sessionId, refreshKey)
  const total = notes
    ? notes.verified.length + notes.contradicted.length + notes.unclear.length
    : 0

  return (
    <section
      aria-labelledby="interviewer-notes-title"
      className="rounded-xl border border-border bg-card p-5 space-y-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2
          id="interviewer-notes-title"
          className="inline-flex items-center gap-2 text-[14px] font-semibold text-foreground"
        >
          <NotebookIcon weight="fill" className="h-4 w-4 text-ev-lav" aria-hidden="true" />
          Interviewer notes
          <span className="rounded bg-ev-selected px-1.5 py-0.5 text-[10.5px] font-medium uppercase tracking-wide text-ev-lav">
            Live
          </span>
        </h2>
        {notes && (
          <span className="text-[11.5px] text-muted-foreground tabular-nums">
            {total} {total === 1 ? "note" : "notes"}
          </span>
        )}
      </div>
      <p className="text-[12px] leading-relaxed text-muted-foreground">
        Private to the interviewer. Refreshes after each recorded answer.
      </p>

      {loading && !notes && (
        <p className="text-[12.5px] text-muted-foreground" role="status">
          Loading notes…
        </p>
      )}
      {failed && (
        <p className="text-[12.5px] text-muted-foreground" role="status">
          Notes unavailable
        </p>
      )}

      {notes && (
        <div className="space-y-3">
          {NOTE_SECTIONS.map(({ key, label }) => {
            const items = notes[key]
            return (
              <div key={key}>
                <div className="flex items-center justify-between gap-2 text-[12px] font-medium text-muted-foreground">
                  <span>{label}</span>
                  <span className="tabular-nums">{items.length}</span>
                </div>
                <NoteList items={items} />
              </div>
            )
          })}
        </div>
      )}

      {!notes && !loading && !failed && (
        <p className="text-[12.5px] text-muted-foreground">Notes appear as answers are recorded.</p>
      )}
    </section>
  )
}
