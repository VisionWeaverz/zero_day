import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes } from "react-router-dom";

import { AppShell } from "@/components/AppShell";
import { AlertDetailPage } from "@/pages/AlertDetailPage";
import { AlertsPage } from "@/pages/AlertsPage";
import { EmployeeDetailPage } from "@/pages/EmployeeDetailPage";
import { EmployeesPage } from "@/pages/EmployeesPage";
import { OverviewPage } from "@/pages/OverviewPage";
import { RedTeamPage } from "@/pages/RedTeamPage";
import { ReplayPage } from "@/pages/ReplayPage";

const qc = new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false } } });

export function App() {
  return (
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route index element={<OverviewPage />} />
            <Route path="alerts" element={<AlertsPage />} />
            <Route path="alerts/:alertId" element={<AlertDetailPage />} />
            <Route path="employees" element={<EmployeesPage />} />
            <Route path="employees/:userId" element={<EmployeeDetailPage />} />
            <Route path="replay" element={<ReplayPage />} />
            <Route path="redteam" element={<RedTeamPage />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
