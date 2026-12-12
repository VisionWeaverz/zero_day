"""Synthetic bank activity logs, shaped like CMU CERT r4.2 plus bank context.

Produces four tables:
  employees      one row per staff member (pseudonymised id, role, branch)
  customers      customer records, a few of them canary records
  relationships  which employee has a work reason to touch which customer
  events         the unified event log every other module reads

Two attacks are planted so the demo always has something to find:
  * BOB-style mailbox takeover (one loud night, a few minutes long)
  * low-and-slow insider (small daily leak over ~20 days)
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import numpy as np
import pandas as pd

from app import config

ROLES = {
    # role: (share of staff, usual customer records opened per workday)
    "teller": (0.30, 15),
    "loan_officer": (0.25, 25),
    "relationship_manager": (0.25, 30),
    "auditor": (0.10, 35),
    "it_admin": (0.10, 2),
}
BRANCHES = ["Mysuru", "Bengaluru", "Mangaluru", "Hubballi", "Belagavi"]
FIRST = ["Asha", "Ravi", "Meena", "Kiran", "Suresh", "Divya", "Arjun", "Pooja", "Naveen", "Lakshmi",
         "Rahul", "Sneha", "Vikram", "Anita", "Manoj", "Kavya", "Prakash", "Shilpa", "Ganesh", "Rekha"]
LAST = ["Rao", "Shetty", "Gowda", "Hegde", "Kulkarni", "Nayak", "Patil", "Iyer", "Bhat", "Joshi"]
PARTNER_DOMAINS = ["cibil.com", "rbi.org.in", "npci.org.in", "kpmg.com"]
EVENT_COLUMNS = ["ts", "user_id", "event_type", "device", "city", "customer_id", "records",
                 "bytes", "external", "recipient", "attachment", "detail"]


@dataclass
class Dataset:
    employees: pd.DataFrame
    customers: pd.DataFrame
    relationships: pd.DataFrame
    events: pd.DataFrame
    start: date
    end: date
    scenarios: dict[str, str]  # scenario name -> user_id, for tests and the demo


def pseudonym(user_id: str) -> str:
    """Stable pseudonym shown to analysts until a high-risk alert unmasks the person."""
    return "user-" + hashlib.sha256(user_id.encode()).hexdigest()[:6]


def _employees(rng: np.random.Generator, n: int) -> pd.DataFrame:
    roles = []
    for role, (share, _) in ROLES.items():
        roles += [role] * max(1, round(share * n))
    roles = (roles * 2)[:n]
    rng.shuffle(roles)
    rows = []
    for i in range(n):
        uid = f"E{i + 1:03d}"
        branch = BRANCHES[i % len(BRANCHES)]
        rows.append({
            "user_id": uid,
            # One standard staff name per person, unique, used everywhere in the demo.
            "name": (name := f"{FIRST[i % len(FIRST)]} {LAST[(i * 7 + i // len(FIRST)) % len(LAST)]}"),
            "pseudonym": name,
            "role": roles[i],
            "branch": branch,
            "home_city": branch,
            "usual_device": f"WS-{branch[:3].upper()}-{i + 1:03d}",
        })
    return pd.DataFrame(rows)


def _customers(rng: np.random.Generator, n: int = 3000, canaries: int = 5) -> pd.DataFrame:
    rows = [{"customer_id": f"C{i:05d}", "branch": BRANCHES[int(rng.integers(len(BRANCHES)))],
             "canary": False} for i in range(n)]
    # Canary records: look real, belong to nobody's portfolio. Any access is a near-certain alarm.
    rows += [{"customer_id": f"C9{i:04d}", "branch": BRANCHES[i % len(BRANCHES)], "canary": True}
             for i in range(canaries)]
    return pd.DataFrame(rows)


def _relationships(rng: np.random.Generator, emp: pd.DataFrame, cust: pd.DataFrame) -> pd.DataFrame:
    """Need-to-know links: loans, RM portfolios, and branch scope for tellers/auditors."""
    real = cust[~cust.canary]
    rows = []
    for e in emp.itertuples():
        local = real[real.branch == e.branch].customer_id.to_numpy()
        if e.role in ("loan_officer", "relationship_manager"):
            picks = rng.choice(local, size=min(150, len(local)), replace=False)
            reason = "loan" if e.role == "loan_officer" else "rm_portfolio"
            rows += [{"user_id": e.user_id, "customer_id": c, "reason": reason} for c in picks]
        elif e.role in ("teller", "auditor"):
            rows += [{"user_id": e.user_id, "customer_id": c, "reason": "branch_scope"} for c in local]
    return pd.DataFrame(rows)


def _at(day: date, hour: float) -> datetime:
    return datetime.combine(day, time()) + timedelta(hours=hour)


def _ev(ts, user_id, event_type, device, city, **kw) -> dict:
    row = dict.fromkeys(EVENT_COLUMNS)
    row.update(ts=ts, user_id=user_id, event_type=event_type, device=device, city=city,
               records=0, bytes=0, external=False)
    row.update(kw)
    return row


def _normal_day(rng, e, day: date, portfolio: np.ndarray, all_cust: np.ndarray) -> list[dict]:
    weekend = day.weekday() >= 5
    if weekend and rng.random() > 0.15:
        return []
    out = []
    dev, city, uid = e.usual_device, e.home_city, e.user_id
    start = 9 + rng.random() * 1.2
    out.append(_ev(_at(day, start), uid, "logon", dev, city, detail="workstation logon"))
    # Customer-record access: mostly own portfolio, a little legitimate noise.
    usual = ROLES[e.role][1] * (0.4 if weekend else 1.0)
    n = int(rng.poisson(usual))
    for _ in range(n):
        pool = portfolio if (len(portfolio) and rng.random() < 0.97) else all_cust
        out.append(_ev(_at(day, 10 + rng.random() * 7.5), uid, "record_access", dev, city,
                       customer_id=str(rng.choice(pool)), records=1))
    # Mail: internal plus the odd partner mail.
    for _ in range(int(rng.integers(4, 14))):
        external = rng.random() < 0.08
        to = f"{rng.choice(PARTNER_DOMAINS)}" if external else config.BANK_DOMAIN
        att = "statement.pdf" if rng.random() < 0.15 else None
        out.append(_ev(_at(day, 9.5 + rng.random() * 8), uid, "email_send", dev, city,
                       external=external, recipient=f"someone@{to}", attachment=att,
                       bytes=int(rng.integers(20_000, 400_000)) if att else int(rng.integers(2_000, 20_000))))
    for _ in range(int(rng.poisson(1.2))):
        out.append(_ev(_at(day, 10 + rng.random() * 7), uid, "file_download", dev, city,
                       bytes=int(rng.integers(50_000, 3_000_000)), detail="report download"))
    if e.role == "it_admin" and rng.random() < 0.3:
        # Admins legitimately work late sometimes: a realistic false-positive source.
        out.append(_ev(_at(day, 21 + rng.random() * 2), uid, "logon", dev, city, detail="maintenance window"))
    out.append(_ev(_at(day, 18 + rng.random()), uid, "logoff", dev, city))
    return out


def bob_attack_events(e, day: date, rng: np.random.Generator, others: np.ndarray,
                      canary: str) -> list[dict]:
    """The Bank of Baroda pattern: stolen mailbox, forward rule, mass access, zip, mail out.

    Timestamps match the replay on the pitch deck (00:32 -> 00:44).
    """
    uid, dev, city = e.user_id, "UNKNOWN-LAPTOP-9F", "Frankfurt"
    drop = "archive.backup@protonmail.com"
    out = [
        _ev(_at(day, 32 / 60), uid, "logon", dev, city, detail="mailbox login, new device and city"),
        _ev(_at(day, 36 / 60), uid, "mail_rule", dev, city, external=True, recipient=drop,
            detail="forward all mail to external address"),
    ]
    picks = rng.choice(others, size=1200, replace=False)
    for i, c in enumerate(picks):
        out.append(_ev(_at(day, (37 + 4 * i / len(picks)) / 60), uid, "record_access", dev, city,
                       customer_id=str(c), records=1))
    out += [
        _ev(_at(day, 42 / 60), uid, "archive_create", dev, city, attachment="customers_export.zip",
            bytes=480_000_000, detail="zip of exported customer records"),
        _ev(_at(day, 43 / 60), uid, "email_send", dev, city, external=True, recipient=drop,
            attachment="customers_export.zip", bytes=24_000_000),
        _ev(_at(day, 44 / 60), uid, "record_access", dev, city, customer_id=canary, records=1),
    ]
    return out


def _slow_leak_events(e, day: date, rng, others: np.ndarray) -> list[dict]:
    uid, dev, city = e.user_id, e.usual_device, e.home_city
    out = [_ev(_at(day, 11 + rng.random() * 6), uid, "record_access", dev, city,
               customer_id=str(c), records=1)
           for c in rng.choice(others, size=int(rng.integers(35, 60)), replace=False)]
    if day.toordinal() % 3 == 0:
        out.append(_ev(_at(day, 17.5), uid, "email_send", dev, city, external=True,
                       recipient="personal.backup@gmail.com", attachment="clients.xlsx",
                       bytes=int(rng.integers(2_000_000, 4_000_000))))
    return out


def snooping_teller_events(e, day: date, rng, others: np.ndarray, n: int = 750) -> list[dict]:
    """A teller browses hundreds of customers from other branches in one evening, then pulls a report.
    One stage only (collection): strong, but not a theft in progress, so it lands at High, not Critical."""
    uid, dev, city = e.user_id, e.usual_device, e.home_city
    out = [_ev(_at(day, 18.2), uid, "logon", dev, city, detail="logon after the branch closed")]
    picks = rng.choice(others, size=n, replace=False)
    out += [_ev(_at(day, 18.3 + 2.2 * i / n), uid, "record_access", dev, city, customer_id=str(c), records=1)
            for i, c in enumerate(picks)]
    out.append(_ev(_at(day, 20.6), uid, "file_download", dev, city, bytes=9_500_000,
                   detail="customer contact report download"))
    return out


def leaving_officer_events(e, day: date, rng, others: np.ndarray, portfolio: np.ndarray) -> list[dict]:
    """A loan officer who has resigned zips client details and mails them to a personal address.
    Collection, staging and sending out on one day, but small (about 8 MB): High, not Critical."""
    uid, dev, city = e.user_id, e.usual_device, e.home_city
    drop = "my.clients.2026@gmail.com"
    picks = list(rng.choice(others, size=220, replace=False)) + list(portfolio[:40])
    out = [_ev(_at(day, 16 + 1.2 * i / len(picks)), uid, "record_access", dev, city, customer_id=str(c), records=1)
           for i, c in enumerate(picks)]
    out += [
        _ev(_at(day, 17.3), uid, "archive_create", dev, city, attachment="my_clients.zip",
            bytes=8_200_000, detail="zip of client contact sheet"),
        _ev(_at(day, 17.4), uid, "email_send", dev, city, external=True, recipient=drop,
            attachment="my_clients.zip", bytes=8_200_000),
    ]
    return out


def generate(seed: int = config.SEED, n_employees: int = config.N_EMPLOYEES,
             n_days: int = config.N_DAYS, end: date = config.END_DATE) -> Dataset:
    rng = np.random.default_rng(seed)
    emp = _employees(rng, n_employees)
    cust = _customers(rng)
    rel = _relationships(rng, emp, cust)
    start = end - timedelta(days=n_days - 1)
    real_ids = cust[~cust.canary].customer_id.to_numpy()
    portfolios = rel.groupby("user_id").customer_id.apply(lambda s: s.to_numpy()).to_dict()

    bob = emp[emp.role == "loan_officer"].iloc[min(3, (emp.role == "loan_officer").sum() - 1)]
    slow = emp[emp.role == "relationship_manager"].iloc[-1]

    events: list[dict] = []
    for d in range(n_days):
        day = start + timedelta(days=d)
        for e in emp.itertuples():
            port = portfolios.get(e.user_id, np.array([]))
            events += _normal_day(rng, e, day, port, real_ids)
            if e.user_id == slow.user_id and d >= n_days - 20 and day.weekday() < 5:
                others = np.setdiff1d(real_ids, port)
                events += _slow_leak_events(e, day, rng, others)
    others = np.setdiff1d(real_ids, portfolios.get(bob.user_id, np.array([])))
    canary = cust[cust.canary].customer_id.iloc[0]
    events += bob_attack_events(bob, end, rng, others, canary)

    # Two High-level cases (separate random stream, so the scenarios above stay exactly as they were).
    rng2 = np.random.default_rng(seed + 1)
    tellers = emp[emp.role == "teller"]
    snoop = tellers.iloc[min(2, len(tellers) - 1)]
    # A loan officer (not the planted takeover victim, not the first officer used in the employee demo).
    los = emp[(emp.role == "loan_officer") & ~emp.user_id.isin([bob.user_id, emp.user_id.iloc[0]])]
    leaver = los.iloc[min(2, len(los) - 1)]
    snoop_port = portfolios.get(snoop.user_id, np.array([]))
    events += snooping_teller_events(snoop, end - timedelta(days=2), rng2, np.setdiff1d(real_ids, snoop_port))
    leaver_port = portfolios.get(leaver.user_id, np.array([]))
    events += leaving_officer_events(leaver, end - timedelta(days=4), rng2, np.setdiff1d(real_ids, leaver_port), leaver_port)

    ev = pd.DataFrame(events, columns=EVENT_COLUMNS).sort_values("ts").reset_index(drop=True)
    ev["event_id"] = np.arange(len(ev))
    data = Dataset(emp, cust, rel, ev, start, end,
                   {"bob_mailbox_takeover": bob.user_id, "low_and_slow": slow.user_id,
                    "snooping_teller": snoop.user_id, "leaving_officer": leaver.user_id})
    from app import bank_data  # real Kaggle customers when SENTRA_BANK_CSV is set

    return bank_data.apply(data, seed)
