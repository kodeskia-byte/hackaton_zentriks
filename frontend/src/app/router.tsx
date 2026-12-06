import { BrowserRouter, Route, Routes } from "react-router-dom";
import { DocsApiPage, DocsPage, DocsSdkPage, HomePage, NotFoundPage, PublicLayout, ToolDetailPage, ToolsPage } from "../landing/Public";
import { MeetingPage } from "../pages/Meeting";
import { Shell } from "../pages/Shell";
import { AgentFormPage, AgentsPage, BlackBoxPage, ComparePage, DemoPage, GatePage, LaunchPage, OverviewPage, RunDetailPage, RunsPage, ScenariosPage, SettingsPage, TerminalPage, TracePage } from "../pages/views";

export function AppRouter() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<PublicLayout />}>
          <Route path="/" element={<HomePage />} />
          <Route path="/tools" element={<ToolsPage />} />
          <Route path="/tools/:slug" element={<ToolDetailPage />} />
          <Route path="/docs" element={<DocsPage />} />
          <Route path="/docs/api" element={<DocsApiPage />} />
          <Route path="/docs/sdk" element={<DocsSdkPage />} />
        </Route>
        <Route path="/app" element={<Shell />}>
          <Route index element={<OverviewPage />} />
          <Route path="agents" element={<AgentsPage />} />
          <Route path="agents/new" element={<AgentFormPage />} />
          <Route path="agents/:id" element={<AgentFormPage />} />
          <Route path="scenarios" element={<ScenariosPage />} />
          <Route path="stress" element={<LaunchPage />} />
          <Route path="chaos" element={<LaunchPage chaosFirst />} />
          <Route path="runs" element={<RunsPage />} />
          <Route path="runs/:id" element={<RunDetailPage />} />
          <Route path="blackbox" element={<BlackBoxPage />} />
          <Route path="blackbox/:id" element={<TracePage />} />
          <Route path="gate" element={<GatePage />} />
          <Route path="compare" element={<ComparePage />} />
          <Route path="demo" element={<DemoPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="terminal" element={<TerminalPage />} />
          <Route path="meeting" element={<MeetingPage />} />
        </Route>
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </BrowserRouter>
  );
}
