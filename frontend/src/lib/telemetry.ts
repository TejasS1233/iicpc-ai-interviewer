import { sendSessionEvents, sessionToken } from "../api/sessions"
import type { EventBatchRequest, SessionEventDto, TimerStateDto } from "../types/api"

export interface QuestionMetrics {
  readonly typing_seconds?: number
  readonly first_keystroke_seconds?: number
  readonly idle_seconds?: number
  readonly max_idle_seconds?: number
  readonly paste_count: number
  readonly pasted_chars: number
  readonly max_paste_chars: number
  readonly copy_count: number
  readonly edit_count: number
  readonly delete_count: number
  readonly clear_count: number
  readonly pasted_samples: readonly string[]
  readonly draft_history: readonly { readonly ms: number; readonly text: string }[]
}

const DEVICE_KEY = "evident.device.id"
const IDLE_THRESHOLD_MS = 60_000
const MAX_SNAPSHOTS = 120
const SNAPSHOT_MIN_GAP_MS = 400

function deviceId(): string {
  try {
    const existing = window.localStorage.getItem(DEVICE_KEY)
    if (existing) return existing
    const created = `d-${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36)}`
    window.localStorage.setItem(DEVICE_KEY, created)
    return created
  } catch {
    return "d-tab"
  }
}

function deviceInfo() {
  const screen = typeof window !== "undefined" && window.screen
  return {
    ua: typeof navigator !== "undefined" ? navigator.userAgent.slice(0, 200) : "",
    platform: typeof navigator !== "undefined" ? (navigator.platform || "").slice(0, 100) : "",
    screen: screen ? `${screen.width}x${screen.height}` : "",
  }
}

type TelemetryRole = "interviewer" | "viewee" | ""

export class InterviewTelemetry {
  private readonly sessionId: string
  private role: TelemetryRole
  private readonly onNotice?: (message: string) => void
  private readonly onTimerSync?: (state: TimerStateDto) => void
  private queue: Partial<SessionEventDto>[] = []
  private flushTimer: number | null = null
  private attached = false
  private disposed = false
  private currentQuestion = 0
  private active = false
  private startedAtMs = 0
  private lastActivityAt = 0
  private lastKeyAt: number | null = null
  private firstKeyMs: number | null = null
  private typingMs = 0
  private idleMs = 0
  private maxIdleMs = 0
  private edits = 0
  private deletes = 0
  private clears = 0
  private pasteCount = 0
  private pastedChars = 0
  private maxPasteChars = 0
  private pastedSamples: string[] = []
  private copyCount = 0
  private snapshots: { ms: number; text: string }[] = []
  private lastSnapshotText = ""
  private lastSnapshotAt = 0
  private speechText = ""
  private firstSwitchNoticeShown = false

  constructor(options: {
    sessionId: string
    role: TelemetryRole
    onNotice?: (message: string) => void
    onTimerSync?: (state: TimerStateDto) => void
  }) {
    this.sessionId = options.sessionId
    this.role = options.role
    this.onNotice = options.onNotice
    this.onTimerSync = options.onTimerSync
  }

  setRole(role: TelemetryRole): void {
    if (role === this.role) return
    const previous = this.role
    this.role = role
    if (previous && role) {
      this.push({ type: "role_change", role, detail: `${previous} -> ${role}` })
    }
  }

  joined(source: "url" | "session" | "default"): void {
    if (!this.role) return
    this.push({ type: "role_joined", role: this.role, source, detail: `opened as ${this.role} (${source})` })
    if (this.role === "interviewer" && source !== "url") {
      this.push({ type: "yield_view", role: this.role, detail: "opened without a role link" })
    }
    void this.flush()
  }

  consent(): void {
    this.push({ type: "consent", role: this.role })
    void this.flush()
  }

  event(type: string, extra: Record<string, unknown> = {}): void {
    this.push({ type, ...extra })
    void this.flush()
  }

  notify(message: string): void {
    this.onNotice?.(message)
  }

  /* ------------------------------------------------------------ answer capture */
  startQuestion(number: number, text: string): void {
    void text
    this.currentQuestion = number
    this.active = true
    this.startedAtMs = Date.now()
    this.lastActivityAt = this.startedAtMs
    this.lastKeyAt = null
    this.firstKeyMs = null
    this.typingMs = 0
    this.idleMs = 0
    this.maxIdleMs = 0
    this.edits = 0
    this.deletes = 0
    this.clears = 0
    this.pasteCount = 0
    this.pastedChars = 0
    this.maxPasteChars = 0
    this.pastedSamples = []
    this.copyCount = 0
    this.snapshots = []
    this.lastSnapshotText = ""
    this.lastSnapshotAt = 0
    this.speechText = ""
  }

  endQuestion(): void {
    this.active = false
  }

  noteActivity(): void {
    if (!this.active) return
    const now = Date.now()
    const gap = now - this.lastActivityAt
    if (gap >= IDLE_THRESHOLD_MS) {
      this.idleMs += gap
      this.maxIdleMs = Math.max(this.maxIdleMs, gap)
    }
    this.lastActivityAt = now
  }

  noteKey(key?: string): void {
    if (!this.active) return
    const now = Date.now()
    this.noteActivity()
    if (this.firstKeyMs === null) this.firstKeyMs = now - this.startedAtMs
    if (this.lastKeyAt !== null) {
      const delta = now - this.lastKeyAt
      if (delta > 0 && delta <= 3000) this.typingMs += delta
    }
    this.lastKeyAt = now
    if (key === "Backspace" || key === "Delete") this.deletes += 1
  }

  noteInput(previous: string, next: string): void {
    if (!this.active) return
    const now = Date.now()
    this.noteActivity()
    this.edits += 1
    if (next.length === 0 && previous.length > 0) this.clears += 1
    const removed = previous.length - next.length
    const noteDrop = removed >= 40 && previous.length >= 80
    if (next !== this.lastSnapshotText && (now - this.lastSnapshotAt >= SNAPSHOT_MIN_GAP_MS || noteDrop || next.length === 0)) {
      if (this.snapshots.length >= MAX_SNAPSHOTS) {
        this.snapshots = [...this.snapshots.slice(0, 20), ...this.snapshots.slice(-(MAX_SNAPSHOTS - 21))]
      }
      this.snapshots.push({ ms: now - this.startedAtMs, text: next.slice(0, 4000) })
      this.lastSnapshotText = next
      this.lastSnapshotAt = now
    }
  }

  notePaste(text: string): void {
    if (!this.active) return
    this.noteActivity()
    this.pasteCount += 1
    const chars = typeof text === "string" ? text.length : 0
    this.pastedChars += chars
    this.maxPasteChars = Math.max(this.maxPasteChars, chars)
    if (this.pastedSamples.length < 10 && text) this.pastedSamples.push(text.slice(0, 500))
    this.push({ type: "paste", role: this.role, turn: this.currentQuestion, chars })
  }

  noteCopy(): void {
    if (!this.active) return
    this.noteActivity()
    this.copyCount += 1
    this.push({ type: "copy", role: this.role, turn: this.currentQuestion })
  }

  noteSpeech(text: string): void {
    this.speechText = text
  }

  snapshotForSubmit(): QuestionMetrics {
    return {
      typing_seconds: this.typingMs > 0 ? Math.round(this.typingMs / 100) / 10 : undefined,
      first_keystroke_seconds: this.firstKeyMs === null ? undefined : Math.round(this.firstKeyMs / 100) / 10,
      idle_seconds: this.idleMs > 0 ? Math.round(this.idleMs / 1000) : 0,
      max_idle_seconds: this.maxIdleMs > 0 ? Math.round(this.maxIdleMs / 1000) : 0,
      paste_count: this.pasteCount,
      pasted_chars: this.pastedChars,
      max_paste_chars: this.maxPasteChars,
      copy_count: this.copyCount,
      edit_count: this.edits,
      delete_count: this.deletes,
      clear_count: this.clears,
      pasted_samples: [...this.pastedSamples],
      draft_history: [...this.snapshots],
    }
  }

  takeSpeechText(): string {
    const text = this.speechText
    this.speechText = ""
    return text
  }

  /* ---------------------------------------------------------- send and flush */
  private push(event: Partial<SessionEventDto>): void {
    if (this.disposed) return
    this.queue.push({ ...event, at: Date.now() })
    if (this.queue.length > 200) this.queue = this.queue.slice(-200)
    if (this.flushTimer === null) {
      this.flushTimer = window.setTimeout(() => {
        this.flushTimer = null
        void this.flush()
      }, 800)
    }
  }

  async flush(keepalive = false): Promise<void> {
    if (this.flushTimer !== null) {
      window.clearTimeout(this.flushTimer)
      this.flushTimer = null
    }
    if (!this.queue.length) return
    const events = this.queue.slice(0, 200)
    this.queue = this.queue.slice(events.length)
    const payload: EventBatchRequest = {
      role: this.role || undefined,
      device_id: deviceId(),
      device: deviceInfo(),
      events,
    }
    try {
      if (keepalive && typeof fetch !== "undefined") {
        const token = sessionToken(this.sessionId)
        await fetch(`/api/session/${encodeURIComponent(this.sessionId)}/event`, {
          method: "POST",
          keepalive: true,
          headers: {
            "Content-Type": "application/json",
            ...(token ? { "X-Session-Token": token } : {}),
          },
          body: JSON.stringify(payload),
        })
        return
      }
      const reply = await sendSessionEvents(this.sessionId, payload)
      if (reply.warning) this.onNotice?.(reply.warning)
      if (reply.timer_state) this.onTimerSync?.(reply.timer_state)
    } catch {
      // Events are best-effort. A failed batch never blocks the interview.
    }
  }

  attach(): void {
    if (this.attached || typeof window === "undefined") return
    this.attached = true
    document.addEventListener("visibilitychange", this.handleVisibility)
    window.addEventListener("blur", this.handleBlur)
    window.addEventListener("focus", this.handleFocus)
    window.addEventListener("online", this.handleOnline)
    window.addEventListener("offline", this.handleOffline)
    document.addEventListener("fullscreenchange", this.handleFullscreen)
    window.addEventListener("pagehide", this.handlePageHide)
    window.addEventListener("mousemove", this.handleActivity, { passive: true })
  }

  dispose(): void {
    if (this.disposed) return
    this.disposed = true
    if (typeof window !== "undefined") {
      document.removeEventListener("visibilitychange", this.handleVisibility)
      window.removeEventListener("blur", this.handleBlur)
      window.removeEventListener("focus", this.handleFocus)
      window.removeEventListener("online", this.handleOnline)
      window.removeEventListener("offline", this.handleOffline)
      document.removeEventListener("fullscreenchange", this.handleFullscreen)
      window.removeEventListener("pagehide", this.handlePageHide)
      window.removeEventListener("mousemove", this.handleActivity)
    }
    if (this.flushTimer !== null) {
      window.clearTimeout(this.flushTimer)
      this.flushTimer = null
    }
    void this.flush(true)
  }

  private isViewee(): boolean {
    return this.role === "viewee"
  }

  private handleVisibility = (): void => {
    if (!this.isViewee()) return
    if (document.visibilityState === "hidden") {
      this.push({ type: "visibility_hidden", role: this.role, turn: this.active ? this.currentQuestion : undefined })
      if (!this.firstSwitchNoticeShown) {
        this.firstSwitchNoticeShown = true
        this.onNotice?.("The interviewer sees tab switches. Stay on this page while you answer.")
      }
    } else {
      this.push({ type: "visibility_visible", role: this.role })
    }
    void this.flush()
  }

  private handleBlur = (): void => {
    if (!this.isViewee()) return
    this.push({ type: "blur", role: this.role })
  }

  private handleFocus = (): void => {
    if (!this.isViewee()) return
    this.push({ type: "focus_gained", role: this.role })
  }

  private handleOnline = (): void => {
    this.push({ type: "online", role: this.role })
    void this.flush()
  }

  private handleOffline = (): void => {
    this.push({ type: "offline", role: this.role })
  }

  private handleFullscreen = (): void => {
    this.push({
      type: document.fullscreenElement ? "fullscreen_enter" : "fullscreen_exit",
      role: this.role,
    })
    void this.flush()
  }

  private handleActivity = (): void => {
    if (!this.active) return
    this.noteActivity()
  }

  private handlePageHide = (): void => {
    void this.flush(true)
  }
}
