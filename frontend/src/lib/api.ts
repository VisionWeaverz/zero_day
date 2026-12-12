/**
 * API base URL, resolved in this order:
 *   1. window.__APP_CONFIG__.API_URL  (runtime, from /config.js: no rebuild needed)
 *   2. VITE_API_URL                   (build time)
 *   3. /api                           (same origin: nginx in Docker, Vite proxy in dev)
 */
function resolveApiBase(): string {
  const runtime = window.__APP_CONFIG__?.API_URL?.trim();
  const base = runtime || import.meta.env.VITE_API_URL || "/api";
  return base.replace(/\/+$/, "");
}

export const API = resolveApiBase();

/** Bearer token of the signed-in user, read straight from storage (avoids an import cycle). */
function authHeader(): Record<string, string> {
  try {
    const t = (JSON.parse(localStorage.getItem("zl-session") ?? "null") as { token?: string } | null)?.token;
    return t ? { Authorization: `Bearer ${t}` } : {};
  } catch {
    return {};
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...authHeader(), ...init?.headers },
  });
  if (res.status === 401 && !path.startsWith("/redteam")) {
    // Token missing or expired: back to the sign-in page.
    localStorage.removeItem("zl-session");
    window.location.assign(`/sign-in`);
  }
  if (!res.ok) throw new Error(await res.text());
  return res.json() as Promise<T>;
}

function qs(params: Record<string, string | number | undefined | null>) {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export type Severity = "critical" | "high" | "medium" | "low";

export type EmployeeRef = {
  user_id: string;
  pseudonym: string;
  role: string;
  branch: string;
  /** Real name is only sent once the person has a high or critical alert. */
  unmasked: boolean;
  name: string | null;
};

export type RuleHit = {
  rule_id: string;
  title: string;
  stage: string;
  mitre: string;
  points: number;
  evidence: string;
};

export type Reason = { feature: string; label: string; value: string; usual: string; weight: number; text: string };

export type Alert = {
  alert_id: string;
  user_id: string;
  pseudonym: string;
  role: string;
  branch: string;
  day: string;
  kind: "attack_chain" | "low_and_slow" | "anomaly" | "workgate_hold";
  score: number;
  severity: Severity;
  daily_score: number;
  cumulative_risk: number;
  ml_score: number;
  stages: string[];
  mitre: string[];
  rules: RuleHit[];
  reasons: Reason[];
  status: "open" | "contained" | "dismissed";
  title: string;
};

export type DataAtRisk = {
  records_at_risk?: number;
  canary_hits?: number;
  mb_sent_out?: number;
  records_total?: number;
};

export type Containment = {
  user_id: string;
  status: string;
  reason: string;
  at: string;
  actions: { action: string; label: string; at: string; simulated: boolean }[];
  /** Set by the server when the lock is made: the level behind it, and each side's reason. */
  severity?: Severity;
  manager_reason?: string;
  employee_reason?: string;
};
export type LockRow = { user_id: string; name: string; role: string; branch: string; at: string; severity: Severity; auto: boolean; manager_reason: string };
export const getLocks = () => request<LockRow[]>("/locks");
export type LockReasons = { severity: Severity; manager_reason: string; employee_reason: string };
export type AccountStatus = { user_id: string; locked: boolean; at?: string; severity?: Severity; reason?: string };

export type GraphNode = { id: string; label: string; kind: string; risky?: boolean };
export type GraphEdge = { id: string; source: string; target: string; label: string };

export type DataSource = { what: string; kind: "real" | "simulated"; detail: string };
export type Overview = {
  source: string;
  data_sources?: DataSource[];
  explainer: string;
  took_s: number;
  period: { start: string; end: string };
  kpis: {
    employees: number;
    events: number;
    alerts: number;
    critical: number;
    contained: number;
    records_at_risk: number;
    mb_sent_out: number;
    canary_hits: number;
  };
  by_severity: Partial<Record<Severity, number>>;
  by_stage: { stage: string; label: string; count: number }[];
  trend: { day: string; avg_score: number; max_score: number; alerts: number; unlinked: number }[];
  top_risky: (EmployeeRef & {
    peak_daily: number;
    cumulative_risk: number;
    records_at_risk: number;
    mb_sent_out: number;
    contained: boolean;
  })[];
};

export type EmployeeRow = EmployeeRef & {
  cumulative_risk: number;
  peak_daily: number;
  records_at_risk: number;
  mb_sent_out: number;
  alerts: number;
  max_severity: Severity | null;
  contained: boolean;
};

export type EmployeeDetail = {
  employee: EmployeeRef & { usual_device: string; home_city: string };
  max_severity: Severity | null;
  data_at_risk: DataAtRisk;
  timeline: {
    day: string;
    daily_score: number;
    cumulative_risk: number;
    ml_score: number;
    records: number;
    unlinked_records: number;
    ext_attach_mb: number;
  }[];
  alerts: Alert[];
  recent_events: {
    ts: string;
    event_type: string;
    device: string;
    city: string;
    customer_id: string | null;
    recipient: string | null;
    attachment: string | null;
    bytes: number;
    linked: boolean;
    canary: boolean;
    off_hours: boolean;
    new_device: boolean;
  }[];
  containment: Containment | null;
};

export type AlertDetail = {
  alert: Alert;
  employee: EmployeeRef;
  data_at_risk: DataAtRisk;
  graph: { nodes: GraphNode[]; edges: GraphEdge[] };
  report: {
    alert_id: string;
    summary: string;
    mitre: string[];
    deadlines: { body: string; due: string; note: string }[];
    generated_by: string;
  };
  containment: Containment | null;
};

export const getOverview = () => request<Overview>("/overview");
export const getAlerts = (p: { severity?: string; kind?: string; status?: string; q?: string } = {}) =>
  request<{ items: Alert[]; total: number; facets: { severity: Record<string, number>; kind: Record<string, number> } }>(
    `/alerts${qs({ ...p, limit: 500 })}`,
  );
export const getAlert = (id: string) => request<AlertDetail>(`/alerts/${encodeURIComponent(id)}`);
export const getEmployees = (p: { q?: string; sort?: string } = {}) =>
  request<{ items: EmployeeRow[]; total: number }>(`/employees${qs(p)}`);
export type CustomerRow = {
  customer_id: string;
  relationship: string;
  name: string;
  city: string | null;
  gender: string | null;
  age: number | null;
  balance_inr: number | null;
  transactions: number | null;
  total_inr: number | null;
  last_txn: string | null;
  source: string;
  times_opened: number;
};
export type EmployeeCustomers = { total: number; items: CustomerRow[]; opened_outside_portfolio: number; customers_outside_portfolio: number };
export const getEmployeeCustomers = (id: string) => request<EmployeeCustomers>(`/employees/${encodeURIComponent(id)}/customers`);
export const getEmployee = (id: string) => request<EmployeeDetail>(`/employees/${encodeURIComponent(id)}`);
export const containEmployee = (id: string, by = "analyst") =>
  request<Containment>(`/employees/${encodeURIComponent(id)}/contain${qs({ reason: by })}`, { method: "POST" });
export const getLockReasons = (id: string) => request<LockReasons>(`/employees/${encodeURIComponent(id)}/lock-reasons`);
/** The employee's own account state: no evidence, only the plain reason. */
export const getAccountStatus = (id: string) => request<AccountStatus>(`/employees/${encodeURIComponent(id)}/account-status`);
export const releaseEmployee = (id: string) =>
  request<{ status: string }>(`/employees/${encodeURIComponent(id)}/release`, { method: "POST" });
export const rerunPipeline = (seed?: number) =>
  request<{ events: number; alerts: number }>(`/pipeline/run${qs({ seed })}`, { method: "POST" });

/** Read an NDJSON stream line by line (used by the live attack replay). */
export async function streamNdjson<T>(path: string, onLine: (obj: T) => void, signal?: AbortSignal) {
  const res = await fetch(`${API}${path}`, { signal, headers: authHeader() });
  if (!res.ok || !res.body) throw new Error(`stream failed: ${res.status}`);
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let nl: number;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (line) onLine(JSON.parse(line) as T);
    }
  }
}

export const STAGE_LABEL: Record<string, string> = {
  initial_access: "Unusual login",
  persistence: "Mail forwarded outside",
  collection: "Records opened without reason",
  staging: "Files zipped",
  exfiltration: "Data sent outside",
};
export const STAGES = Object.keys(STAGE_LABEL);

export const roleLabel = (r: string) => r.replace(/_/g, " ");

// ---- Red team (attacker LLM runs on another device and reports here) ----

export type RedTeamRound = {
  round: number;
  scenarios: number;
  detected: number;
  detection_rate: number;
  records_opened: number;
  records_stolen_before_detection: number;
  records_stolen_undetected: number;
  max_records_before_detection: number;
  best_plan: string;
  mean_hours_to_detect: number | null;
  llm_plans: number;
  defender_events?: number;
  defender_account_days?: number;
  defender_ai_wakeups?: number;
  defender_ai_wakeup_pct?: number;
  defender_investigations?: number;
  defender_llm_investigations?: number;
  defender_false_alarm_accounts?: number;
  defender_policy_changes?: number;
  defender_llm_calls_total?: number;
  defender_llm?: string;
  seconds?: number;
};

export type PolicyChange = { param: string; old?: number; new?: number; asked?: number; note?: string | null; reason?: string; why?: string; status?: string; fp_after?: number };

export type DefenderLearning = {
  round: number;
  misses: number;
  source: string | null;
  note?: string;
  proposals: PolicyChange[];
  accepted: PolicyChange[];
  rejected: PolicyChange[];
  fp_holdout?: number;
  fp_budget?: number;
  fp_live?: number;
  wake_pct_holdout?: number;
  misses_now_caught?: number;
  policy: Record<string, number>;
};

export type DefenderCase = {
  round: number;
  scenario_id: string;
  account: string;
  role: string;
  at: string;
  risk: number;
  verdict: "alert" | "escalate" | "monitor";
  action: string;
  by: string;
  rules: string[];
};

export type DefenderState = {
  name: string;
  llm: string;
  policy: Record<string, number>;
  defaults: Record<string, number>;
  bounds: Record<string, [number, number]>;
  descriptions: Record<string, string>;
  changelog: DefenderLearning[];
  cases: DefenderCase[];
};

export type RedTeamRun = {
  run_id: string;
  label: string;
  attacker: Record<string, string>;
  defender: string;
  defender_kind?: "learning" | "pipeline";
  defender_state?: DefenderState | null;
  started: string;
  rounds: RedTeamRound[];
  escaped?: { round: number; scenario_id: string; plan: string; role: string; entry: string; records: number; rules_fired: string[] }[];
  attacks?: RedTeamAttack[];
};

/** One attack in a run, caught or not (runs recorded before this field existed don't have it). */
export type RedTeamAttack = {
  round: number;
  scenario_id: string;
  plan: string;
  role: string;
  entry: string;
  records_per_day?: number;
  duration_days?: number;
  exfil_channel?: string;
  source?: string | null;
  detected: boolean;
  caught_by?: string | null;
  stages: string[];
  hours_to_detect?: number | null;
  records_opened: number;
  records: number;
  mb_out: number;
  score?: number | null;
  rules_fired: string[];
};

export const getRedTeamRuns = () => request<{ enabled: boolean; items: RedTeamRun[] }>("/redteam/runs");
export const getRedTeamRun = (id: string) => request<RedTeamRun>(`/redteam/runs/${encodeURIComponent(id)}`);

// Work verification on the participating fictional record routes.
export type WorkCase = {
  work_id: string;
  owner: string;
  officers: { user_id: string; pseudonym: string; role: string; branch: string }[];
  assigned_officers: string[];
  approved_customer_ids: string[];
  status: string;
  allowance_limit: number;
  scope_source: string;
};
export type WorkLedger = {
  items: string[];
  remaining: number;
  protected_items_returned: number;
  items_held_before_return: number;
};
export type WorkDecision = { allowed: boolean; reason: string; records: { customer_id: string; text: string }[] };
export const getWorkCases = () => request<WorkCase[]>("/workgate/cases");
export const getWorkLedger = (id: string) => request<WorkLedger>(`/workgate/cases/${encodeURIComponent(id)}/ledger`);
export const readWorkRecords = (endpoint: string, work_id: string, actor: string, session_id: string, customer_ids: string[]) =>
  request<WorkDecision>(`/workgate/${endpoint}/records`, {
    method: "POST",
    body: JSON.stringify({ work_id, actor, session_id, items: customer_ids.map(customer_id => ({ customer_id, doc_type: "customer_record" })) }),
  });
