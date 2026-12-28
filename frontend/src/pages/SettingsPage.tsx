import {
  BookOpenIcon,
  CheckCircleIcon,
  DesktopIcon,
  SealCheckIcon,
  SlidersHorizontalIcon,
  SunIcon,
  WarningCircleIcon,
} from "@phosphor-icons/react"
import { useSettingsController } from "../controllers/useSettingsController"
import { useThemeController } from "../controllers/useThemeController"
import { PROJECT_DOCS, SYSTEM_LIMITS, VERDICT_EXPLANATIONS } from "../lib/settings-content"

const SECTIONS = [
  { key: "workspace", label: "Workspace", icon: DesktopIcon },
  { key: "appearance", label: "Appearance", icon: SunIcon },
  { key: "scoring", label: "Scoring rules", icon: SlidersHorizontalIcon },
  { key: "verdicts", label: "Verdicts", icon: SealCheckIcon },
  { key: "limits", label: "Limits", icon: WarningCircleIcon },
  { key: "documentation", label: "Documentation", icon: BookOpenIcon },
] as const

export function SettingsPage() {
  const ctrl = useSettingsController()
  const { theme, setTheme } = useThemeController()
  const meta = ctrl.meta
  const constants = meta?.constants
  const cacheEntries = typeof ctrl.cacheStats?.entries === "number" ? ctrl.cacheStats.entries : 0
  const cacheMax = typeof ctrl.cacheStats?.max_entries === "number" ? ctrl.cacheStats.max_entries : 5000
  const isOnline = !ctrl.errorMessage

  return (
    <div>
      <header>
        <h1 className="text-[24px] font-semibold tracking-[-0.55px] text-foreground">
          Help &amp; settings
        </h1>
      </header>

      <div className="mt-[35px] flex flex-col items-start gap-8 lg:flex-row lg:gap-[72px]">
        <nav
          className="flex w-full shrink-0 flex-row gap-[3px] overflow-x-auto pb-1 lg:w-[240px] lg:flex-col lg:overflow-visible lg:pb-0"
          aria-label="Settings sections"
        >
          {SECTIONS.map(({ key, label, icon: Icon }) => {
            const active = ctrl.section === key
            return (
              <button
                key={key}
                type="button"
                aria-current={active ? "page" : undefined}
                onClick={() => ctrl.selectSection(key)}
                className={`flex h-[36px] shrink-0 items-center gap-[10px] rounded-[8px] px-[10px] text-[14px] leading-[20px] tracking-[-0.15px] transition-colors ${
                  active
                    ? "bg-ev-selected font-medium text-foreground"
                    : "text-muted-foreground hover:bg-ev-selected/70 hover:text-foreground"
                }`}
              >
                <Icon
                  weight="fill"
                  className={`h-[18px] w-[18px] shrink-0 ${active ? "text-ev-lav" : "text-muted-foreground"}`}
                  aria-hidden="true"
                />
                <span>{label}</span>
              </button>
            )
          })}
        </nav>

        <div className="min-w-0 w-full max-w-[690px]">
          {ctrl.section === "workspace" && (
            <section>
              <h2 className="text-[18px] font-semibold tracking-[-0.2px] text-foreground">
                Workspace
              </h2>

              <div className="mt-[18px] flex items-center justify-between gap-4 rounded-xl border border-border bg-card px-[19px] py-[17px]">
                <div className="flex items-center gap-3">
                  <DesktopIcon
                    weight="fill"
                    className="h-[23px] w-[23px] shrink-0 text-ev-lav"
                    aria-hidden="true"
                  />
                  <span className="text-[14.5px] font-medium text-foreground">Local workspace</span>
                </div>
                <div className="flex items-center gap-3">
                  <span
                    className={`inline-flex items-center gap-2 text-[13.5px] font-medium ${
                      isOnline ? "text-ev-good" : "text-ev-bad"
                    }`}
                  >
                    <span
                      className={`h-2 w-2 rounded-full ${isOnline ? "bg-ev-good" : "bg-ev-bad"}`}
                      aria-hidden="true"
                    />
                    {isOnline ? "Running" : "Offline"}
                  </span>
                  {!isOnline && (
                    <button
                      type="button"
                      onClick={ctrl.retry}
                      className="text-[12.5px] font-medium text-ev-lav hover:underline"
                    >
                      Retry
                    </button>
                  )}
                </div>
              </div>

              <dl className="mt-[7px] divide-y divide-border text-[13.5px]">
                <div className="flex min-h-[45px] items-center justify-between gap-6 py-2.5">
                  <dt className="text-muted-foreground">Server address</dt>
                  <dd className="font-medium text-foreground tabular-nums">
                    {meta?.bind || "127.0.0.1"}
                  </dd>
                </div>
                <div className="flex min-h-[45px] items-center justify-between gap-6 py-2.5">
                  <dt className="shrink-0 text-muted-foreground">Run folder</dt>
                  <dd
                    className="min-w-0 truncate text-right font-medium text-foreground"
                    title={meta?.runs_dir || "ui-runs"}
                  >
                    {meta?.runs_dir || "ui-runs"}
                  </dd>
                </div>
                <div className="flex min-h-[45px] items-center justify-between gap-6 py-2.5">
                  <dt className="text-muted-foreground">Saved interviews</dt>
                  <dd className="font-medium text-foreground tabular-nums">{ctrl.runsCount}</dd>
                </div>
                <div className="flex min-h-[45px] items-center justify-between gap-6 py-2.5">
                  <dt className="text-muted-foreground">Question budget</dt>
                  <dd className="font-medium text-foreground tabular-nums">
                    {meta?.max_questions ?? 10} per interview
                  </dd>
                </div>
                <div className="flex min-h-[45px] items-center justify-between gap-6 py-2.5">
                  <dt className="text-muted-foreground">Model cache</dt>
                  <dd className="font-medium text-foreground tabular-nums">
                    {cacheEntries.toLocaleString()} of {cacheMax.toLocaleString()} entries
                  </dd>
                </div>
              </dl>

              <div className="mt-[28px]">
                <div className="flex items-center justify-between gap-4">
                  <h3 className="text-[16px] font-semibold text-foreground">Local model reader</h3>
                  <span className="text-[13px] text-muted-foreground">
                    {meta?.model.configured ? "On" : "Off"}
                  </span>
                </div>
                <p className="mt-[9px] text-[13.5px] leading-relaxed text-muted-foreground">
                  {meta?.model.configured
                    ? meta.model.hint
                    : "The app uses fixed rules. Set INTERVIEW_MODEL_CMD and restart the server to enable the optional reader. It cannot change the verdict rules."}
                </p>
              </div>
            </section>
          )}

          {ctrl.section === "appearance" && (
            <section>
              <h2 className="text-[18px] font-semibold tracking-[-0.2px] text-foreground">
                Appearance
              </h2>
              <p className="mt-[18px] text-[13.5px] text-muted-foreground">
                Choose a theme for runs, comparisons and reports.
              </p>

              <div className="mt-[21px] grid gap-5 sm:max-w-[612px] sm:grid-cols-2">
                <button
                  type="button"
                  aria-pressed={theme === "dark"}
                  onClick={() => setTheme("dark")}
                  className={`rounded-xl border p-[13px] pb-[16px] text-left transition-colors ${
                    theme === "dark"
                      ? "border-ev-violet bg-card"
                      : "border-border bg-card hover:border-ring/50"
                  }`}
                >
                  <div
                    className="flex h-[145px] overflow-hidden rounded-[9px] bg-[#111]"
                    aria-hidden="true"
                  >
                    <div className="h-full w-[67px] shrink-0 bg-[#202020]" />
                    <div className="min-w-0 flex-1 p-[17px]">
                      <div className="h-[9px] w-[90px] max-w-full rounded-[4px] bg-[#888]" />
                      <div className="mt-[18px] h-[41px] w-[156px] max-w-full rounded-[7px] bg-[#202020]" />
                      <div className="mt-[19px] h-[7px] w-[128px] max-w-full rounded-[3px] bg-[#484848]" />
                      <div className="mt-[10px] h-[7px] w-[87px] max-w-full rounded-[3px] bg-[#b89aff]" />
                    </div>
                  </div>
                  <div className="mt-[14px] flex items-center justify-between gap-2">
                    <span className="text-[14.5px] font-medium text-foreground">Dark</span>
                    {theme === "dark" && (
                      <CheckCircleIcon
                        weight="fill"
                        className="h-5 w-5 text-ev-lav"
                        aria-hidden="true"
                      />
                    )}
                  </div>
                </button>

                <button
                  type="button"
                  aria-pressed={theme === "light"}
                  onClick={() => setTheme("light")}
                  className={`rounded-xl border p-[13px] pb-[16px] text-left transition-colors ${
                    theme === "light"
                      ? "border-ev-violet bg-card"
                      : "border-border bg-card hover:border-ring/50"
                  }`}
                >
                  <div
                    className="flex h-[145px] overflow-hidden rounded-[9px] border border-border/40 bg-white"
                    aria-hidden="true"
                  >
                    <div className="h-full w-[67px] shrink-0 bg-[#ededf0]" />
                    <div className="min-w-0 flex-1 p-[17px]">
                      <div className="h-[9px] w-[90px] max-w-full rounded-[4px] bg-[#939398]" />
                      <div className="mt-[18px] h-[41px] w-[156px] max-w-full rounded-[7px] bg-[#ededf0]" />
                      <div className="mt-[19px] h-[7px] w-[128px] max-w-full rounded-[3px] bg-[#d8d8d9]" />
                      <div className="mt-[10px] h-[7px] w-[87px] max-w-full rounded-[3px] bg-[#8963e8]" />
                    </div>
                  </div>
                  <div className="mt-[14px] flex items-center justify-between gap-2">
                    <span className="text-[14.5px] font-medium text-foreground">Light</span>
                    {theme === "light" && (
                      <CheckCircleIcon
                        weight="fill"
                        className="h-5 w-5 text-ev-lav"
                        aria-hidden="true"
                      />
                    )}
                  </div>
                </button>
              </div>
            </section>
          )}

          {ctrl.section === "scoring" && (
            <section>
              <h2 className="text-[18px] font-semibold tracking-[-0.2px] text-foreground">
                Scoring rules
              </h2>
              <p className="mt-[18px] text-[13.5px] text-muted-foreground">
                These thresholds are fixed in the scoring code.
              </p>

              <dl className="mt-[13px] divide-y divide-border text-[13.5px]">
                <div className="flex min-h-[45px] items-center justify-between gap-6 py-2.5">
                  <dt className="text-muted-foreground">Full rubric coverage threshold</dt>
                  <dd className="font-medium text-foreground tabular-nums">
                    {constants ? `${Math.round(constants.rubric_pass * 100)}%` : "50%"}
                  </dd>
                </div>
                <div className="flex min-h-[45px] items-center justify-between gap-6 py-2.5">
                  <dt className="text-muted-foreground">Partial coverage threshold</dt>
                  <dd className="font-medium text-foreground tabular-nums">
                    {constants ? `${Math.round(constants.rubric_partial * 100)}%` : "25%"}
                  </dd>
                </div>
                <div className="flex min-h-[45px] items-center justify-between gap-6 py-2.5">
                  <dt className="text-muted-foreground">Minimum distinct rubric points</dt>
                  <dd className="font-medium text-foreground tabular-nums">
                    {constants?.rubric_min_hits ?? 2}
                  </dd>
                </div>
                <div className="flex min-h-[45px] items-center justify-between gap-6 py-2.5">
                  <dt className="text-muted-foreground">Code identifiers beyond the question</dt>
                  <dd className="font-medium text-foreground tabular-nums">2</dd>
                </div>
                <div className="flex min-h-[45px] items-center justify-between gap-6 py-2.5">
                  <dt className="text-muted-foreground">Verified claims required for authorship</dt>
                  <dd className="font-medium text-foreground tabular-nums">
                    {constants?.author_min_verified ?? 2}
                  </dd>
                </div>
                <div className="flex min-h-[45px] items-center justify-between gap-6 py-2.5">
                  <dt className="text-muted-foreground">Contradictions that block authorship</dt>
                  <dd className="font-medium text-foreground tabular-nums">
                    {constants?.not_author_contradictions ?? 2}
                  </dd>
                </div>
              </dl>
            </section>
          )}

          {ctrl.section === "verdicts" && (
            <section>
              <h2 className="text-[18px] font-semibold tracking-[-0.2px] text-foreground">
                Verdicts
              </h2>
              <div className="mt-[18px] space-y-[24px]">
                {VERDICT_EXPLANATIONS.map((item) => (
                  <div key={item.title}>
                    <h3 className="text-[14.5px] font-medium text-foreground">{item.title}</h3>
                    <p className="mt-[6px] text-[13.5px] leading-relaxed text-muted-foreground">
                      {item.description}
                    </p>
                  </div>
                ))}
              </div>
            </section>
          )}

          {ctrl.section === "limits" && (
            <section>
              <h2 className="text-[18px] font-semibold tracking-[-0.2px] text-foreground">
                Limits
              </h2>
              <div className="mt-[18px] space-y-[24px]">
                {SYSTEM_LIMITS.map((item) => (
                  <div key={item.title}>
                    <h3 className="text-[14.5px] font-medium text-foreground">{item.title}</h3>
                    <p className="mt-[6px] text-[13.5px] leading-relaxed text-muted-foreground">
                      {item.description}
                    </p>
                  </div>
                ))}
              </div>
            </section>
          )}

          {ctrl.section === "documentation" && (
            <section>
              <h2 className="text-[18px] font-semibold tracking-[-0.2px] text-foreground">
                Documentation
              </h2>

              <div className="mt-[18px] space-y-[24px]">
                <div>
                  <h3 className="text-[14.5px] font-medium text-foreground">Run locally</h3>
                  <p className="mt-[6px] text-[13.5px] leading-relaxed text-muted-foreground">
                    From the project folder, run python -m app.cli ui --port 8770. Add --no-browser
                    to start without opening a tab.
                  </p>
                </div>

                <div>
                  <h3 className="text-[14.5px] font-medium text-foreground">Offline access</h3>
                  <p className="mt-[6px] text-[13.5px] leading-relaxed text-muted-foreground">
                    The interface uses local files. A remote repository is fetched only when you
                    enable fetching for a session.
                  </p>
                </div>

                <div>
                  <h3 className="text-[14.5px] font-medium text-foreground">
                    Project documentation
                  </h3>
                  <dl className="mt-[9px] divide-y divide-border text-[13.5px]">
                    {PROJECT_DOCS.map((doc) => (
                      <div
                        key={doc.path}
                        className="flex min-h-[45px] items-center justify-between gap-6 py-2.5"
                      >
                        <dt className="text-muted-foreground">{doc.path}</dt>
                        <dd className="font-medium text-foreground">{doc.label}</dd>
                      </div>
                    ))}
                  </dl>
                </div>
              </div>
            </section>
          )}
        </div>
      </div>
    </div>
  )
}
