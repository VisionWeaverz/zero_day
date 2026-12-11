/**
 * Turns cases into short, plain facts for bank staff who are not security experts.
 * Everything here only rephrases what the backend sends; no numbers are invented.
 */
import type { Alert, DataAtRisk, EmployeeDetail, EmployeeRef } from "@/lib/api";
import { roleLabel } from "@/lib/api";

type Ev = EmployeeDetail["recent_events"][number];

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** "Arjun Gowda" or the privacy code name. */
export function personName(p: Partial<EmployeeRef> & { pseudonym?: string }) {
  return p.unmasked && p.name ? p.name : p.pseudonym ?? "Unknown";
}

/** "Loan officer, Bengaluru" */
export function personRole(p: Pick<EmployeeRef, "role" | "branch">) {
  const place = p.branch && !/demo/i.test(p.branch) ? `, ${p.branch}` : "";
  return `${cap(roleLabel(p.role))}${place}`;
}

const num = (n: number | undefined) => Math.round(n ?? 0).toLocaleString();

function firstNumber(s: string) {
  const m = s.replace(/,/g, "").match(/\d+(\.\d+)?/);
  return m ? Number(m[0]) : undefined;
}

function ruleNumber(a: Alert, rule: string) {
  const r = a.rules.find((x) => x.rule_id === rule);
  return r ? firstNumber(r.evidence) : undefined;
}

const hourOf = (e?: Ev) => (e ? Number(e.ts.slice(11, 13)) : NaN);
function whenWord(e?: Ev, offHours?: boolean) {
  const h = hourOf(e);
  if (!Number.isNaN(h)) return h < 6 || h >= 21 ? "at night" : offHours ? "out of hours" : "";
  return offHours ? "at night" : "";
}

/** The case as 2–4 short facts, e.g. ["New device, Frankfurt, at night", "Opened 1,200 files", "Sent 24 MB outside"]. */
export function facts(a: Alert, risk?: DataAtRisk, events: Ev[] = []): string[] {
  if (a.kind === "workgate_hold") return ["Asked for files without approved work", "Blocked: no files left"];
  if (a.kind === "low_and_slow") {
    const out = ["Slow leak over 30 days"];
    if (risk?.records_at_risk) out.push(`${num(risk.records_at_risk)} files opened with no reason`);
    if (risk?.mb_sent_out) out.push(`${risk.mb_sent_out} MB sent outside`);
    return out;
  }
  if (a.kind !== "attack_chain") return ["Very different from normal work"];
  const day = events.filter((e) => e.ts.startsWith(a.day));
  const out: string[] = [];
  if (a.stages.includes("initial_access")) {
    const login = day.find((e) => e.event_type === "logon" && e.new_device) ?? day.find((e) => e.new_device);
    const offHours = a.rules.some((r) => r.stage === "initial_access" && /off-?hours/i.test(r.evidence));
    out.push(["New device", login?.city, whenWord(login, offHours)].filter(Boolean).join(", "));
  }
  if (a.stages.includes("persistence")) out.push("Mail forwarded outside");
  if (a.stages.includes("collection")) {
    const n = ruleNumber(a, "need_to_know") ?? risk?.records_at_risk;
    out.push(n ? `Opened ${num(n)} files with no reason` : "Opened files with no reason");
  }
  if (a.stages.includes("exfiltration")) {
    const mb = ruleNumber(a, "external_send");
    out.push(mb ? `Sent ${mb} MB outside` : "Sent data outside");
  }
  return out;
}

/** One line for places that need plain text (tooltips, alert bell). */
export const headline = (a: Alert, risk?: DataAtRisk, events?: Ev[]) => facts(a, risk, events).join(" · ");

/** Short label by level. */
export const URGENCY: Record<string, string> = {
  critical: "Act now",
  high: "Check today",
  medium: "This week",
  low: "For information",
};

export type Step = { time?: string; text: string; bad: boolean };

const STAGE_EVENT: Record<string, (e: Ev) => boolean> = {
  initial_access: (e) => e.event_type === "logon" && (e.new_device || e.off_hours),
  persistence: (e) => e.event_type === "mail_rule",
  collection: (e) => e.event_type === "record_access" && !e.linked,
  staging: (e) => e.event_type === "archive_create" || !!e.attachment?.endsWith(".zip"),
  exfiltration: (e) => e.event_type === "email_send" && !!e.recipient && !/\.(in|bank)$/i.test(e.recipient),
};

const RULE_STEP: Record<string, (ev: string, e?: Ev) => string> = {
  suspicious_login: (ev, e) => ["Logged in from a new device", e?.city, whenWord(e, /off-?hours/i.test(ev))].filter(Boolean).join(", "),
  takeover_login: (_, e) => `New device and new city${e?.city ? ` (${e.city})` : ""}: likely stolen password`,
  new_location: (_, e) => `Logged in from a new city${e?.city ? ` (${e.city})` : ""}`,
  offhours_login: () => "Logged in at an odd hour",
  forward_rule: (_, e) => `Mail set to forward outside${e?.recipient ? ` (${e.recipient})` : ""}`,
  need_to_know: (ev) => `Opened ${firstNumber(ev)?.toLocaleString() ?? "many"} files with no reason`,
  canary: () => "Opened a trap file (a fake customer)",
  volume_day: () => "Opened far more files than normal today",
  volume_7d: () => "Opened far more files than normal this week",
  fake_ticket: () => "Used fake ticket numbers to open files",
  archive: (_, e) => `Zipped the files${e?.attachment ? ` (${e.attachment})` : ""}`,
  external_send: (ev, e) => `Sent ${firstNumber(ev) ?? "data"} MB outside${e?.recipient ? ` to ${e.recipient}` : ""}`,
  download_volume: () => "Downloaded far more than normal",
  outbound_30d: () => "Sent far more out this month than normal",
  data_at_risk_30d: () => "Too many files with no reason over 30 days",
};

/** The case as a short timeline, in the order it happened. */
export function steps(a: Alert, events: Ev[] = []): Step[] {
  const day = events.filter((e) => e.ts.startsWith(a.day));
  const out: Step[] = [];
  for (const r of a.rules) {
    const match = STAGE_EVENT[r.stage];
    const e = match ? day.filter(match).sort((x, y) => x.ts.localeCompare(y.ts))[0] : undefined;
    const make = RULE_STEP[r.rule_id];
    // The login itself may be older than the recent-events window; borrow the city from that night's new-device events, but not the time.
    const ctx = e ?? (r.stage === "initial_access" ? day.find((x) => x.new_device) : undefined);
    out.push({ time: e ? e.ts.slice(11, 16) : undefined, text: make ? make(r.evidence, ctx) : r.evidence, bad: true });
  }
  if (!out.length) for (const r of a.reasons) out.push({ text: r.text, bad: true });
  return out.sort((x, y) => (x.time && y.time ? x.time.localeCompare(y.time) : 0));
}

export function niceDay(d: string) {
  const dt = new Date(`${d}T12:00:00`);
  return Number.isNaN(dt.getTime()) ? d : dt.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
