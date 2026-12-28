import type {
  AskedResponseDto,
  FinishSessionResponse,
  QuestionSuggestionDto,
  SessionDetailResponse,
  TurnDto,
} from "../types/api"

/**
 * Pure cache reconcilers for partial session mutation responses.
 * Preserves authoritative fields (id, brief, inputs, turns, metadata) and
 * never overwrites a full SessionDetailResponse with a partial payload.
 */
export function applySuggestionToSession(
  existing: SessionDetailResponse | undefined,
  suggestion: QuestionSuggestionDto,
): SessionDetailResponse | undefined {
  if (!existing) return existing
  return {
    ...existing,
    suggestion,
  }
}

export function applyAskedToSession(
  existing: SessionDetailResponse | undefined,
  asked: AskedResponseDto,
): SessionDetailResponse | undefined {
  if (!existing) return existing
  return {
    ...existing,
    question: asked.question,
  }
}

export function applyRecordedTurnToSession(
  existing: SessionDetailResponse | undefined,
  turn: TurnDto,
): SessionDetailResponse | undefined {
  if (!existing) return existing
  const alreadyPresent = existing.turns.some((t) => t.number === turn.number)
  const turns = alreadyPresent
    ? existing.turns.map((t) => (t.number === turn.number ? turn : t))
    : [...existing.turns, turn]
  return {
    ...existing,
    turns,
    question: null,
    suggestion: null,
  }
}

export function applyFinishedToSession(
  existing: SessionDetailResponse | undefined,
  finished: FinishSessionResponse,
): SessionDetailResponse | undefined {
  if (!existing) return existing
  return {
    ...existing,
    status: finished.status || "finished",
    run_id: finished.run_id,
    report: finished.report ?? existing.report,
    notes: finished.notes ?? existing.notes,
  }
}
