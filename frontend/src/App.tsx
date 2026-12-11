import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes, useParams } from "react-router-dom";

import { AppShell } from "@/components/AppShell";
import { AlertDetailPage } from "@/pages/AlertDetailPage";
import { CasesPage } from "@/pages/CasesPage";
import { EmployeeDetailPage } from "@/pages/EmployeeDetailPage";
import { EmployeesPage } from "@/pages/EmployeesPage";
import { ProofPage } from "@/pages/ProofPage";
import { RedTeamPage } from "@/pages/RedTeamPage";
import { ReplayPage } from "@/pages/ReplayPage";
import { TodayPage } from "@/pages/TodayPage";

const qc = new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false } } });

/** Old links (/alerts/…, /employees/…) keep working. */
function Moved({ to }: { to: string }) {
  const { id = "" } = useParams();
  return <Navigate replace to={id ? `${to}/${encodeURIComponent(id)}` : to} />;
}

export function App() {
  return (
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route index element={<TodayPage />} />
            <Route path="cases" element={<CasesPage />} />
            <Route path="cases/:alertId" element={<AlertDetailPage />} />
            <Route path="staff" element={<EmployeesPage />} />
            <Route path="staff/:userId" element={<EmployeeDetailPage />} />
            <Route path="proof" element={<ProofPage />} />
            <Route path="proof/watch" element={<ReplayPage />} />
            <Route path="proof/results" element={<RedTeamPage />} />
            <Route path="alerts" element={<Moved to="/cases" />} />
            <Route path="alerts/:id" element={<Moved to="/cases" />} />
            <Route path="employees" element={<Moved to="/staff" />} />
            <Route path="employees/:id" element={<Moved to="/staff" />} />
            <Route path="replay" element={<Navigate replace to="/proof/watch" />} />
            <Route path="redteam" element={<Navigate replace to="/proof/results" />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
