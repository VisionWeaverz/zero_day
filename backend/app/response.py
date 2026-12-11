"""Response: simulated auto-containment, incident report draft, attack-chain graph."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd

from app.risk import STAGE_LABEL

# What containment does. In the demo these are simulated; real connectors would call
# the IdP (MFA / session revoke), the mail server (rules) and the DLP / proxy (downloads).
CONTAINMENT_STEPS = [
    ("mfa_recheck", "Forced MFA re-check on the account"),
    ("freeze_downloads", "Froze downloads and record exports"),
    ("kill_sessions", "Ended all active sessions"),
    ("remove_forward_rules", "Removed mail forwarding rules to outside addresses"),
    ("notify_soc", "Alerted the SOC on-call analyst"),
]


def contain(user_id: str, reason: str = "manual") -> dict:
    now = datetime.now(timezone.utc)
    return {
        "user_id": user_id,
        "status": "contained",
        "reason": reason,
        "at": now.isoformat(),
        "actions": [
            {"action": a, "label": label, "at": (now + timedelta(milliseconds=300 * i)).isoformat(),
             "simulated": True}
            for i, (a, label) in enumerate(CONTAINMENT_STEPS)
        ],
    }


def incident_report(alert: dict, employee: dict, at_risk: dict) -> dict:
    """Template report. The deck mentions an IBM Granite summary; plug it in here later."""
    detected = datetime.now(timezone.utc)
    lines = [
        f"ZeroLeak detected a {alert['severity']} {alert['kind'].replace('_', ' ')} on {alert['day']} "
        f"for {employee['pseudonym']} ({employee['role'].replace('_', ' ')}, {employee['branch']} branch).",
        f"Risk score {alert['score']}/100. Stages seen: "
        + (", ".join(STAGE_LABEL[s] for s in alert["stages"]) or "none") + ".",
        f"In the last 30 days this account opened {int(at_risk.get('records_at_risk', 0)):,} customer records with no "
        f"work link and sent {at_risk.get('mb_sent_out', 0)} MB outside the bank.",
    ]
    lines += [f"- {r['evidence']} ({r['mitre']})" for r in alert["rules"]]
    lines += [f"- {r['text']}" for r in alert["reasons"]]
    return {
        "alert_id": alert["alert_id"],
        "summary": "\n".join(lines),
        "mitre": alert["mitre"],
        "deadlines": [
            {"body": "CERT-In", "due": (detected + timedelta(hours=6)).isoformat(),
             "note": "Report cyber incidents within 6 hours of noticing them"},
            {"body": "Data Protection Board (DPDP Act)", "due": (detected + timedelta(hours=72)).isoformat(),
             "note": "Detailed breach intimation; confirm timelines with your compliance team"},
        ],
        "generated_by": "template",
    }


def attack_graph(tagged: pd.DataFrame, user_id: str, day: str) -> dict:
    """Nodes and edges for the @xyflow/react attack-chain view."""
    ev = tagged[(tagged.user_id == user_id) & (tagged.day.astype(str) == day)]
    nodes, edges = [], []

    def node(nid, label, kind, **props):
        nodes.append({"id": nid, "label": label, "kind": kind, **props})

    def edge(src, dst, label):
        edges.append({"id": f"{src}->{dst}", "source": src, "target": dst, "label": label})

    user = f"user:{user_id}"
    node(user, user_id, "identity")
    odd = ev[(ev.event_type == "logon") & ev.new_device]
    prev = user
    if len(odd):
        r = odd.iloc[0]
        node("login", f"{r.device} ({r.city}) {pd.Timestamp(r.ts):%H:%M}", "login", risky=True)
        edge(user, "login", "logged in")
        prev = "login"
    rules = ev[ev.event_type == "mail_rule"]
    if len(rules):
        node("rule", f"Forward rule → {rules.iloc[0].recipient}", "mail_rule", risky=True)
        edge(prev, "rule", "created")
    access = ev[ev.event_type == "record_access"]
    unlinked = int((~access.linked.astype(bool) & ~access.canary).sum())
    if len(access):
        node("records", f"{len(access):,} records ({unlinked:,} unlinked)", "records", risky=unlinked >= 20)
        edge(prev, "records", "opened")
    if access.canary.any():
        node("canary", "Canary record", "canary", risky=True)
        edge(prev, "canary", "opened")
    zips = ev[ev.event_type == "archive_create"]
    if len(zips):
        node("zip", zips.iloc[0].attachment, "archive", risky=True)
        edge("records", "zip", "zipped") if len(access) else edge(prev, "zip", "zipped")
    out = ev[(ev.event_type == "email_send") & ev.external.astype(bool) & ev.attachment.notna()]
    for i, rcpt in enumerate(out.recipient.dropna().unique()[:4]):
        nid = f"ext{i}"
        node(nid, rcpt, "external", risky=not str(rcpt).endswith((".gov.in", ".org.in")))
        src = "zip" if len(zips) else ("records" if len(access) else prev)
        edge(src, nid, "emailed")
    return {"nodes": nodes, "edges": edges}
