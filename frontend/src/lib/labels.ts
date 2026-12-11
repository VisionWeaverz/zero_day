/**
 * Plain-language names for the technical terms the backend sends.
 * The dashboard is read by branch managers, compliance and risk officers, not engineers.
 */

export const SEVERITY_LABEL: Record<string, string> = {
  critical: "Critical",
  high: "High",
  medium: "Medium",
  low: "Low",
};

export const SEVERITY_HELP: Record<string, string> = {
  critical: "Act now: likely data theft in progress.",
  high: "Look today: strong signs of misuse.",
  medium: "Review this week.",
  low: "For information.",
};

export const ALERT_KIND_LABEL: Record<string, string> = {
  attack_chain: "Step-by-step theft",
  low_and_slow: "Slow leak over weeks",
  anomaly: "Unusual behaviour",
  workgate_hold: "Held before records returned",
};

/** How an attacker in the attack test got into the account. */
export const ENTRY_LABEL: Record<string, string> = {
  stolen_session: "Stolen login, from another city",
  stolen_session_local: "Stolen login, from the same city",
  insider: "The employee themself (insider)",
};

/** What the defender did with a borderline case. */
export const ACTION_LABEL: Record<string, string> = {
  recheck_mfa: "Asked the user to prove their identity again",
  freeze_downloads: "Froze downloads",
  end_session: "Logged the user out",
  none: "No action",
};

export const VERDICT_LABEL: Record<string, string> = {
  alert: "Alert raised",
  escalate: "Sent to a person to review",
  monitor: "Kept watching",
};

/** Detection checks (rule ids from the backend). */
export const RULE_LABEL: Record<string, string> = {
  canary: "A trap (decoy) customer record was opened",
  forward_rule: "Mail set to forward outside the bank",
  suspicious_login: "Login from a device this person never used",
  new_location: "Login from a city this person never used",
  takeover_login: "New device and new city on the same day (likely stolen login)",
  offhours_login: "Login at an unusual hour",
  need_to_know: "Records opened today with no work reason",
  data_at_risk_30d: "Too many records opened without a work reason in 30 days",
  volume_day: "Far more records opened today than normal",
  volume_7d: "Far more records opened this week than normal",
  fake_ticket: "Records opened quoting a ticket that does not exist",
  archive: "Files zipped up for sending",
  external_send: "Attachments emailed outside the bank",
  download_volume: "Far more downloaded than normal",
  outbound_30d: "Far more data sent out this month than normal",
};

export const ruleLabel = (id: string) => RULE_LABEL[id] ?? id.replace(/_/g, " ");

/** The defender's adjustable limits, in plain words. */
export const LIMIT_LABEL: Record<string, string> = {
  vol_day_mult: "Daily records limit (times the person's normal busiest day)",
  vol_floor: "Daily records limit, never lower than",
  vol_7d_mult: "Weekly records limit (times the person's normal busiest week)",
  unlinked_day: "Records a day opened with no work reason",
  unlinked_30d: "Records in 30 days opened with no work reason",
  fake_ticket_day: "Records a day opened quoting a fake ticket",
  ext_mb_day: "MB a day emailed outside the bank",
  dl_day_mult: "Daily download limit (times the person's normal)",
  dl_floor_mb: "Daily download limit, never lower than (MB)",
  out_30d_mult: "Data sent out in 30 days (times a normal month)",
  alert_points: "Risk score that raises an alert",
  watch_points: "Risk score that asks the AI to take a closer look",
};

export const limitLabel = (k: string) => LIMIT_LABEL[k] ?? k.replace(/_/g, " ");

export const EVENT_LABEL: Record<string, string> = {
  logon: "Logged in",
  logoff: "Logged out",
  record_access: "Opened a customer record",
  mail_rule: "Changed a mail rule",
  email_send: "Sent an email",
  file_download: "Downloaded a file",
};

export const eventLabel = (t: string) => EVENT_LABEL[t] ?? t.replace(/_/g, " ");

/** "LLM vs learning defender" style run labels come from the attacker laptop. */
export function runKindLabel(kind: string | undefined) {
  return kind === "pipeline" ? "Old system (doesn't learn)" : "ZeroLeak (learns)";
}

/** Alert titles come from the backend in analyst wording; show them in plain words. */
const TITLE_WORDS: [string, string][] = [
  ["Attack chain: ", "Data theft in steps: "],
  ["Odd login", "Unusual login"],
  ["Mail forwarding", "Mail forwarded outside"],
  ["Mass / unlinked access", "Records opened without reason"],
  ["Zip", "Files zipped"],
  ["Sent outside", "Data sent outside"],
  ["Low-and-slow leak building over 30 days", "Slow leak building up over 30 days"],
];

export function plainTitle(t: string) {
  if (!t.startsWith("Attack chain: ")) return TITLE_WORDS.reduce((s, [a, b]) => (s === a ? b : s), t);
  return t
    .split(" → ")
    .map((part) => TITLE_WORDS.reduce((s, [a, b]) => (s.endsWith(a) ? s.slice(0, s.length - a.length) + b : s.startsWith(a) ? b + s.slice(a.length) : s), part))
    .join(" → ");
}
