import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes, useParams } from "react-router-dom";

import { HomeFor, RequireRole, WorkspaceShell } from "@/components/Workspace";
import { AlertDetailPage } from "@/pages/AlertDetailPage";
import { CasesPage } from "@/pages/CasesPage";
import { EmployeeDetailPage } from "@/pages/EmployeeDetailPage";
import { EmployeesPage } from "@/pages/EmployeesPage";
import { ProofPage } from "@/pages/ProofPage";
import { RedTeamPage } from "@/pages/RedTeamPage";
import { ReplayPage } from "@/pages/ReplayPage";
import { EscalationsPage, ManagerOverviewPage, ManagerReportsPage } from "@/pages/ManagerPages";
import { AssetsPage, EventSearchPage, MyAccessPage, MyReportsPage, ReportIncidentPage } from "@/pages/OtherWorkspacePages";
import { SignInPage } from "@/pages/SignInPage";
import type { WorkspaceRole } from "@/lib/session";

const qc = new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false } } });

/** Old links (/alerts/…, /employees/…) keep working. */
function Moved({ to }: { to: string }) {
  const { id = "" } = useParams();
  return <Navigate replace to={id ? `${to}/${encodeURIComponent(id)}` : to} />;
}

/** Managers and analysts share case, staff and proof screens. Client-side only (demo mode). */
const STAFF: WorkspaceRole[] = ["manager", "analyst"];
const only = (roles: WorkspaceRole[], el: React.ReactNode) => <RequireRole roles={roles}>{el}</RequireRole>;

export function App() {
  return (
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <Routes>
          <Route path="sign-in" element={<SignInPage />} />
          <Route element={<WorkspaceShell />}>
            <Route index element={<HomeFor manager={<ManagerOverviewPage />} />} />
            <Route path="escalations" element={only(["manager"], <EscalationsPage />)} />
            <Route path="reports" element={only(["manager"], <ManagerReportsPage />)} />
            <Route path="cases" element={only(STAFF, <CasesPage />)} />
            <Route path="cases/:alertId" element={only(STAFF, <AlertDetailPage />)} />
            <Route path="staff" element={only(STAFF, <EmployeesPage />)} />
            <Route path="staff/:userId" element={only(STAFF, <EmployeeDetailPage />)} />
            <Route path="events" element={only(["analyst"], <EventSearchPage />)} />
            <Route path="assets" element={only(["analyst"], <AssetsPage />)} />
            <Route path="proof" element={only(STAFF, <ProofPage />)} />
            <Route path="proof/watch" element={only(STAFF, <ReplayPage />)} />
            <Route path="proof/results" element={only(STAFF, <RedTeamPage />)} />
            <Route path="report" element={only(["employee"], <ReportIncidentPage />)} />
            <Route path="my-reports" element={only(["employee"], <MyReportsPage />)} />
            <Route path="my-access" element={only(["employee"], <MyAccessPage />)} />
            <Route path="alerts" element={<Moved to="/cases" />} />
            <Route path="alerts/:id" element={<Moved to="/cases" />} />
            <Route path="employees" element={<Moved to="/staff" />} />
            <Route path="employees/:id" element={<Moved to="/staff" />} />
            <Route path="replay" element={<Navigate replace to="/proof/watch" />} />
            <Route path="redteam" element={<Navigate replace to="/proof/results" />} />
            <Route path="*" element={<Navigate replace to="/" />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
