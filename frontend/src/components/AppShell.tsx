import {
  DesktopIcon,
  FileTextIcon,
  FolderIcon,
  GearSixIcon,
  MagnifyingGlassIcon,
  MoonIcon,
  PlusSquareIcon,
  ScalesIcon,
  SquaresFourIcon,
  SunIcon,
} from "@phosphor-icons/react"
import { NavLink, Outlet, useNavigate } from "react-router-dom"
import { useAppShellController } from "../controllers/useAppShellController"
import { useCommandPaletteController } from "../controllers/useCommandPaletteController"
import { useThemeController } from "../controllers/useThemeController"
import { BrandMark } from "./BrandMark"
import { CommandPalette } from "./CommandPalette"

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: SquaresFourIcon, end: true },
  { to: "/new", label: "New interview", icon: PlusSquareIcon, end: false },
  { to: "/runs", label: "Runs", icon: FolderIcon, end: false },
  { to: "/compare", label: "Compare", icon: ScalesIcon, end: false },
] as const

const MOBILE_TABS = [
  { to: "/", label: "Overview", icon: SquaresFourIcon, end: true },
  { to: "/runs", label: "Runs", icon: FolderIcon, end: false },
  { to: "/compare", label: "Compare", icon: ScalesIcon, end: false },
  { to: "/help", label: "Help", icon: GearSixIcon, end: false },
] as const

export function AppShell() {
  const navigate = useNavigate()
  const { theme, toggleTheme } = useThemeController()
  const palette = useCommandPaletteController(toggleTheme)
  const { recentRuns, activeSession, workspaceOnline } = useAppShellController()

  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground lg:flex-row">
      {/* Desktop sidebar (222px matching Sheet redesign) */}
      <aside
        className="hidden lg:flex lg:w-[222px] lg:shrink-0 lg:flex-col lg:border-r lg:border-sidebar-border lg:bg-sidebar lg:sticky lg:top-0 lg:h-screen lg:px-[14px] lg:pb-[16px]"
        aria-label="Primary navigation"
      >
        <div className="flex h-[76px] items-center px-[10px]">
          <NavLink to="/" aria-label="Evident home">
            <BrandMark />
          </NavLink>
        </div>

        <button
          type="button"
          onClick={palette.openPalette}
          className="mb-[20px] flex h-[36px] w-full items-center gap-[10px] rounded-[8px] bg-secondary/70 px-[10px] text-[14px] tracking-[-0.15px] text-muted-foreground transition-colors hover:bg-ev-selected hover:text-foreground"
        >
          <MagnifyingGlassIcon weight="fill" className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
          <span className="flex-1 text-left">Search</span>
          <kbd className="text-[12px] font-normal text-muted-foreground">Ctrl K</kbd>
        </button>

        <nav className="flex flex-col gap-[3px]" aria-label="Main">
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `flex h-[36px] items-center gap-[10px] rounded-[8px] px-[10px] text-[14px] leading-[20px] tracking-[-0.15px] transition-colors ${
                  isActive
                    ? "bg-ev-selected font-medium text-foreground"
                    : "text-sidebar-foreground hover:bg-ev-selected/70 hover:text-foreground"
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <Icon
                    weight="fill"
                    className={`h-[18px] w-[18px] shrink-0 ${isActive ? "text-ev-lav" : "text-muted-foreground"}`}
                    aria-hidden="true"
                  />
                  <span>{label}</span>
                </>
              )}
            </NavLink>
          ))}
          {activeSession && (
            <NavLink
              to={`/interview/${encodeURIComponent(activeSession.id)}`}
              className={({ isActive }) =>
                `flex h-[36px] items-center gap-[10px] rounded-[8px] px-[10px] text-[14px] leading-[20px] tracking-[-0.15px] transition-colors ${
                  isActive
                    ? "bg-ev-selected font-medium text-foreground"
                    : "text-ev-lav hover:bg-ev-selected/70"
                }`
              }
            >
              <span className="flex h-[18px] w-[18px] shrink-0 items-center justify-center" aria-hidden="true">
                <span className="h-2 w-2 rounded-full bg-ev-violet" />
              </span>
              <span className="truncate">Resume interview</span>
            </NavLink>
          )}
        </nav>

        <div className="mt-[30px] flex-1 overflow-y-auto">
          <div className="mb-[10px] px-[10px] text-[12px] font-medium text-muted-foreground">
            Recent reports
          </div>
          {recentRuns.length === 0 ? (
            <p className="px-[10px] text-[13px] text-muted-foreground/75">No reports yet</p>
          ) : (
            <div className="flex flex-col gap-[3px]">
              {recentRuns.map((run) => (
                <button
                  key={run.id}
                  type="button"
                  onClick={() => navigate(`/report/${encodeURIComponent(run.id)}`)}
                  className="flex h-[36px] w-full items-center gap-[10px] rounded-[8px] px-[10px] text-left text-[14px] leading-[20px] tracking-[-0.15px] text-sidebar-foreground transition-colors hover:bg-ev-selected/70 hover:text-foreground"
                  title={run.name}
                >
                  <FileTextIcon weight="fill" className="h-[18px] w-[18px] shrink-0 text-muted-foreground" aria-hidden="true" />
                  <span className="truncate">{run.name}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="mt-4 flex flex-col gap-[3px]">
          <button
            type="button"
            onClick={toggleTheme}
            className="flex h-[36px] items-center gap-[10px] rounded-[8px] px-[10px] text-[14px] leading-[20px] tracking-[-0.15px] text-sidebar-foreground transition-colors hover:bg-ev-selected/70 hover:text-foreground"
          >
            {theme === "dark" ? (
              <SunIcon weight="fill" className="h-[18px] w-[18px] shrink-0 text-muted-foreground" aria-hidden="true" />
            ) : (
              <MoonIcon weight="fill" className="h-[18px] w-[18px] shrink-0 text-muted-foreground" aria-hidden="true" />
            )}
            <span>Appearance</span>
          </button>
          <NavLink
            to="/help"
            className={({ isActive }) =>
              `flex h-[36px] items-center gap-[10px] rounded-[8px] px-[10px] text-[14px] leading-[20px] tracking-[-0.15px] transition-colors ${
                isActive
                  ? "bg-ev-selected font-medium text-foreground"
                  : "text-sidebar-foreground hover:bg-ev-selected/70 hover:text-foreground"
              }`
            }
          >
            {({ isActive }) => (
              <>
                <GearSixIcon
                  weight="fill"
                  className={`h-[18px] w-[18px] shrink-0 ${isActive ? "text-ev-lav" : "text-muted-foreground"}`}
                  aria-hidden="true"
                />
                <span>Help &amp; settings</span>
              </>
            )}
          </NavLink>
          <div className="mt-[12px] border-t border-sidebar-border pt-[12px]">
            <div className="flex h-[36px] items-center gap-[10px] px-[10px] text-[14px] leading-[20px] tracking-[-0.15px] text-sidebar-foreground">
              <DesktopIcon weight="fill" className="h-[18px] w-[18px] shrink-0 text-muted-foreground" aria-hidden="true" />
              <span className="truncate">Local workspace</span>
              <span
                className={`ml-auto h-2 w-2 shrink-0 rounded-full ${
                  workspaceOnline ? "bg-ev-good" : "bg-ev-bad"
                }`}
                title={workspaceOnline ? "Connected to local server" : "Server unreachable"}
              />
            </div>
          </div>
        </div>
      </aside>

      {/* Tablet / Phone top bar */}
      <header className="flex h-14 items-center justify-between border-b border-border bg-sidebar px-4 lg:hidden">
        <NavLink to="/" aria-label="Evident home">
          <BrandMark size="sm" />
        </NavLink>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={palette.openPalette}
            aria-label="Search"
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-background/60 px-2.5 text-[12.5px] text-muted-foreground hover:text-foreground"
          >
            <MagnifyingGlassIcon weight="fill" className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">Search</span>
          </button>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle appearance"
            className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-border bg-background/60 text-muted-foreground hover:text-foreground"
          >
            {theme === "dark" ? (
              <SunIcon weight="fill" className="h-4 w-4" aria-hidden="true" />
            ) : (
              <MoonIcon weight="fill" className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
        </div>
      </header>

      {/* Main content */}
      <main className="min-w-0 flex-1 px-4 pt-5 pb-24 sm:px-6 lg:px-10 lg:py-8">
        <div className="mx-auto w-full max-w-[1138px]">
          <Outlet />
        </div>
      </main>

      {/* Tablet / Phone bottom tab bar */}
      <nav
        aria-label="Mobile navigation"
        className="fixed inset-x-0 bottom-0 z-40 flex h-16 items-center justify-around border-t border-border bg-sidebar/95 backdrop-blur lg:hidden"
      >
        {MOBILE_TABS.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            className={({ isActive }) =>
              `flex flex-col items-center gap-1 px-3 py-1.5 text-[11.5px] transition-colors ${
                isActive ? "font-medium text-ev-lav" : "text-muted-foreground"
              }`
            }
          >
            {({ isActive }) => (
              <>
                <Icon
                  weight="fill"
                  className={`h-5 w-5 ${isActive ? "text-ev-lav" : "text-muted-foreground"}`}
                  aria-hidden="true"
                />
                <span>{label}</span>
              </>
            )}
          </NavLink>
        ))}
      </nav>

      <CommandPalette
        open={palette.open}
        query={palette.query}
        items={palette.items}
        activeIndex={palette.activeIndex}
        onClose={palette.closePalette}
        onQueryChange={palette.setQuery}
        onSelectIndex={palette.setIndex}
        onSelectItem={palette.selectItem}
      />
    </div>
  )
}
