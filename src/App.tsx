import { useState } from "react";
import { HashRouter, Navigate, Route, Routes } from "react-router";
import { Sidebar } from "./components/Sidebar";
import { TopBar } from "./components/TopBar";
import { PullModelModal } from "./components/PullModelModal";
import { AppProvider } from "./lib/app-context";
import { HomePage } from "./pages/HomePage";
import { ChatsPage } from "./pages/ChatsPage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { TasksPage } from "./pages/TasksPage";
import { AgentsPage } from "./pages/AgentsPage";
import { AgentRunPage } from "./pages/AgentRunPage";
import { ModelsPage } from "./pages/ModelsPage";
import { MemoryPage } from "./pages/MemoryPage";
import { ToolsPage } from "./pages/ToolsPage";
import { SettingsPage } from "./pages/SettingsPage";

function AppShell() {
  const [collapsed, setCollapsed] = useState(false);

  return (
    <div className="app-canvas flex h-screen w-screen overflow-hidden text-ink">
      <Sidebar
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((value) => !value)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar />
        <main className="min-h-0 flex-1 px-6 pb-6 pt-1 lg:px-8">
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route path="/chats" element={<ChatsPage />} />
            <Route path="/projects" element={<ProjectsPage />} />
            <Route path="/tasks" element={<TasksPage />} />
            <Route path="/agents" element={<AgentsPage />} />
            <Route path="/agents/:runId" element={<AgentRunPage />} />
            <Route path="/models" element={<ModelsPage />} />
            <Route path="/memory" element={<MemoryPage />} />
            <Route path="/tools" element={<ToolsPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>

      <PullModelModal />
    </div>
  );
}

export default function App() {
  return (
    <HashRouter>
      <AppProvider>
        <AppShell />
      </AppProvider>
    </HashRouter>
  );
}
