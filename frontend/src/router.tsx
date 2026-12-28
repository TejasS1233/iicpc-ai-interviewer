import { createHashRouter } from "react-router-dom"
import { AppShell } from "./components/AppShell"
import { ComparePage } from "./pages/ComparePage"
import { InterviewPage } from "./pages/InterviewPage"
import { OverviewPage } from "./pages/OverviewPage"
import { ReportPage } from "./pages/ReportPage"
import { RunsPage } from "./pages/RunsPage"
import { SettingsPage } from "./pages/SettingsPage"
import { SetupPage } from "./pages/SetupPage"

export const router = createHashRouter([
  {
    path: "/",
    element: <AppShell />,
    children: [
      { index: true, element: <OverviewPage /> },
      { path: "new", element: <SetupPage /> },
      { path: "interview/:sessionId", element: <InterviewPage /> },
      { path: "runs", element: <RunsPage /> },
      { path: "report/:runId", element: <ReportPage /> },
      { path: "compare", element: <ComparePage /> },
      { path: "help", element: <SettingsPage /> },
      { path: "*", element: <OverviewPage /> },
    ],
  },
])
