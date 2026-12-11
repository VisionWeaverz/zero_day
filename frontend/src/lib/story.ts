/**
 * Turns alerts into short plain-English stories for bank staff who are not security experts.
 * Everything here only rephrases what the backend sends; no numbers are invented.
 */
import type { Alert, DataAtRisk, EmployeeDetail, EmployeeRef } from "@/lib/api";
import { roleLabel } from "@/lib/api";

const ROLE_ARTICLE = (r: string) => (/^[aeiou]/i.test(r) ? "An" : "A");

/** "Arjun Gowda, a loan officer in Bengaluru" or "A loan officer in Bengaluru" (name hidden). */
export function who(p: Pick<EmployeeRef, "role" | "branch"> & Partial<EmployeeRef>, capital = true) {
  const role = roleLabel(p.role);
  const place = p.branch && !/demo/i.test(p.branch) ? ` in ${p.branch}` : "";
  if (p.unmasked && p.name) return `${p.name}, ${ROLE_ARTICLE(role).toLowerCase()} ${role}${place},`;
  const art = ROLE_ARTICLE(role);
  return `${capital ? art : art.toLowerCase()} ${role}${place}`;
}

const num = (n: number | undefined) => Math.round(n ?? 0).toLocaleString();

/** One sentence: who did what. Used on case cards and at the top of a case. */
export function headline(a: Alert, risk?: DataAtRisk, person?: Partial<EmployeeRef>) {
  const p = { role: a.role, branch: a.branch, ...person };
  const subject = who(p);
  const recs = risk?.records_at_risk;
  const mb = risk?.mb_sent_out;
  if (a.kind === "workgate_hold")
    return `Someone asked for customer files without an approved piece of work. ZeroLeak held the files back before any left the system.`;
  if (a.kind === "low_and_slow")
    return `${subject} has been quietly opening customer files with no work reason for weeks${recs ? `: ${num(recs)} so far` : ""}${mb ? `, and ${mb} MB has been emailed outside the bank` : ""}.`;
  if (a.kind === "attack_chain") {
    const parts: string[] = [];
    if (a.stages.includes("initial_access")) parts.push("logged in from an unfamiliar device and city");
    if (a.stages.includes("persistence")) parts.push("set mail to forward outside the bank");
    const unlinked = evidenceNumber(a, "need_to_know") ?? recs;
    if (a.stages.includes("collection")) parts.push(`opened ${unlinked ? num(unlinked) + " " : ""}customer files with no work reason`);
    if (a.stages.includes("staging")) parts.push("zipped them up");
    const sent = evidenceNumber(a, "external_send");
    if (a.stages.includes("exfiltration")) parts.push(`emailed ${sent ? sent + " MB" : "them"} outside the bank`);
    return `${subject} ${joinAnd(parts)}${a.day ? ` on ${niceDay(a.day)}` : ""}.`;
  }
  return `${subject} behaved very differently from their normal work on ${niceDay(a.day)}.`;
}

/** What it means, in one short line, by level. */
export const URGENCY: Record<string, string> = {
  critical: "Likely data theft. Act now.",
  high: "Strong signs of misuse. Look today.",
  medium: "Worth a look this week.",
  low: "For information only.",
};

export type Step = { time?: string; text: string; bad: boolean };

const STAGE_EVENT: Record<string, (e: EmployeeDetail["recent_events"][number]) => boolean> = {
  initial_access: (e) => e.event_type === "logon" && (e.new_device || e.off_hours),
  persistence: (e) => e.event_type === "mail_rule",
  collection: (e) => e.event_type === "record_access" && !e.linked,
  staging: (e) => e.event_type === "archive_create" || !!e.attachment?.endsWith(".zip"),
  exfiltration: (e) => e.event_type === "email_send" && !!e.recipient && !/\.(in|bank)$/i.test(e.recipient),
};

const RULE_STEP: Record<string, (ev: string, a: Alert, e?: EmployeeDetail["recent_events"][number]) => string> = {
  suspicious_login: (_, __, e) => `Logged in from a device this person never used${e?.city ? `, in ${e.city}` : ""}${e?.off_hours ? ", in the middle of the night" : ""}`,
  takeover_login: (_, __, e) => `Logged in from a new device and a new city${e?.city ? ` (${e.city})` : ""}: probably a stolen password`,
  new_location: (_, __, e) => `Logged in from a city this person never works from${e?.city ? ` (${e.city})` : ""}`,
  offhours_login: () => "Logged in at an unusual hour",
  forward_rule: (_, __, e) => `Set their mailbox to forward mail outside the bank${e?.recipient ? ` (${e.recipient})` : ""}`,
  need_to_know: (ev) => `Opened ${firstNumber(ev)?.toLocaleString() ?? "many"} customer files with no loan, ticket or branch visit behind them`,
  canary: () => "Opened a trap file: a fake customer that no real work ever needs",
  volume_day: () => "Opened far more customer files than on their busiest normal day",
  volume_7d: () => "Opened far more customer files this week than normal",
  fake_ticket: () => "Quoted support tickets that do not exist to open files",
  archive: (_, __, e) => `Zipped the files into one archive${e?.attachment ? ` (${e.attachment})` : ""}`,
  external_send: (ev, _, e) => `Emailed ${firstNumber(ev) ?? "the"} MB of attachments outside the bank${e?.recipient ? ` to ${e.recipient}` : ""}`,
  download_volume: () => "Downloaded far more than normal",
  outbound_30d: () => "Sent far more data out this month than normal",
  data_at_risk_30d: () => "Built up too many files opened without a reason over 30 days",
};

/** The case as a timeline of plain sentences, in the order a theft happens. */
export function steps(a: Alert, events: EmployeeDetail["recent_events"] = []): Step[] {
  const day = events.filter((e) => e.ts.startsWith(a.day));
  const out: Step[] = [];
  for (const r of a.rules) {
    const match = STAGE_EVENT[r.stage];
    const e = match ? day.filter(match).sort((x, y) => x.ts.localeCompare(y.ts))[0] : undefined;
    const make = RULE_STEP[r.rule_id];
    out.push({ time: e ? e.ts.slice(11, 16) : undefined, text: make ? make(r.evidence, a, e) : r.evidence, bad: true });
  }
  if (!out.length) for (const r of a.reasons) out.push({ text: r.text, bad: true });
  // Theft order first, then by time.
  return out.sort((x, y) => (x.time && y.time ? x.time.localeCompare(y.time) : 0));
}

function evidenceNumber(a: Alert, rule: string) {
  const r = a.rules.find((x) => x.rule_id === rule);
  return r ? firstNumber(r.evidence) : undefined;
}

function firstNumber(s: string) {
  const m = s.replace(/,/g, "").match(/\d+(\.\d+)?/);
  return m ? Number(m[0]) : undefined;
}

function joinAnd(parts: string[]) {
  if (parts.length <= 1) return parts.join("");
  return `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
}

export function niceDay(d: string) {
  const dt = new Date(`${d}T12:00:00`);
  return Number.isNaN(dt.getTime()) ? d : dt.toLocaleDateString(undefined, { day: "numeric", month: "long" });
}
