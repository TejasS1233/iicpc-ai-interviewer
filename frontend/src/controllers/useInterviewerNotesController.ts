import { useEffect, useState } from "react"
import { usePreviewNotesMutation } from "../query/mutations"

export interface InterviewerNoteItem {
  readonly text: string
  readonly evidenceCount: number
}

export interface InterviewerNotesView {
  readonly verified: readonly InterviewerNoteItem[]
  readonly contradicted: readonly InterviewerNoteItem[]
  readonly unclear: readonly InterviewerNoteItem[]
}

function toNoteItems(value: unknown): InterviewerNoteItem[] {
  if (!Array.isArray(value)) return []
  const items: InterviewerNoteItem[] = []
  for (const entry of value) {
    if (typeof entry === "string") {
      const text = entry.trim()
      if (text) items.push({ text, evidenceCount: 0 })
      continue
    }
    if (!entry || typeof entry !== "object") continue
    const record = entry as Record<string, unknown>
    const text = typeof record.text === "string" ? record.text.trim() : ""
    if (!text) continue
    const evidenceCount = Array.isArray(record.evidence) ? record.evidence.length : 0
    items.push({ text, evidenceCount })
  }
  return items
}

/** Normalises the payload of POST /api/session/{sid}/notes (app/engine/scoring.py::notes_from). */
export function parseInterviewerNotes(raw: unknown): InterviewerNotesView {
  const record = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {}
  return {
    verified: toNoteItems(record.verified),
    contradicted: toNoteItems(record.contradicted),
    unclear: toNoteItems(record.unclear),
  }
}

/**
 * Loads the interviewer-only live notes on mount and whenever the turn count
 * changes. Failures are soft: the notes panel reports itself unavailable and
 * never blocks the interview.
 */
export function useInterviewerNotesController(sessionId: string, refreshKey: number) {
  const mutation = usePreviewNotesMutation(sessionId)
  const { mutate } = mutation
  const [notes, setNotes] = useState<InterviewerNotesView | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    if (!sessionId) return
    let active = true
    mutate(undefined, {
      onSuccess: (data) => {
        if (!active) return
        setNotes(parseInterviewerNotes(data))
        setFailed(false)
      },
      onError: () => {
        if (!active) return
        setFailed(true)
      },
    })
    return () => {
      active = false
    }
  }, [sessionId, refreshKey, mutate])

  return {
    notes,
    loading: mutation.isPending && notes === null,
    failed,
  }
}
