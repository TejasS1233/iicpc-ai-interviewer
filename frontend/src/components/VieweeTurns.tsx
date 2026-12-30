import { formatDuration } from "../lib/integrity"
import type { TurnDto } from "../types/api"

/**
 * Candidate-facing list of their own submitted answers. Deliberately shows only
 * the question, their answer text and (optional) time taken — never the level,
 * assessment, coverage, evidence or follow-up hints.
 */
export function VieweeTurns({ turns }: { readonly turns: readonly TurnDto[] }) {
  if (turns.length === 0) return null

  return (
    <section className="space-y-3" aria-labelledby="your-answers-title">
      <div className="flex items-baseline justify-between gap-3">
        <h2 id="your-answers-title" className="text-[14px] font-semibold text-foreground">
          Your answers
        </h2>
        <span className="text-[12px] text-muted-foreground tabular-nums">
          {turns.length} submitted
        </span>
      </div>
      <ol className="space-y-2.5">
        {turns.map((turn, index) => {
          const answer = (turn.answer ?? "").trim()
          const seconds =
            typeof turn.seconds === "number"
              ? turn.seconds
              : typeof turn.duration_seconds === "number"
                ? turn.duration_seconds
                : null
          return (
            <li
              key={turn.number || index}
              className="rounded-xl border border-border bg-card p-4 space-y-2"
            >
              <div className="flex items-baseline justify-between gap-3">
                <span className="text-[13.5px] font-medium text-foreground">
                  {turn.number || index + 1}. {turn.question}
                </span>
                {seconds !== null && (
                  <span className="shrink-0 text-[11.5px] text-muted-foreground tabular-nums">
                    {formatDuration(seconds)}
                  </span>
                )}
              </div>
              {answer ? (
                <p className="whitespace-pre-wrap break-words text-[13px] leading-relaxed text-foreground/90">
                  {answer}
                </p>
              ) : (
                <p className="text-[13px] italic text-muted-foreground">No answer submitted.</p>
              )}
            </li>
          )
        })}
      </ol>
    </section>
  )
}
