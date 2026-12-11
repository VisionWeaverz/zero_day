"""Load CMU CERT Insider Threat r4.2 CSVs into ZeroLeak's unified event schema.

Download r4.2 from the CMU KiltHub page, unzip, and set CERT_DIR to the folder holding
logon.csv, email.csv, file.csv and device.csv. CERT has no bank customers, so the
need-to-know and canary checks stay quiet; the Isolation Forest and mail/USB signals still run.
Pass nrows to try it on a slice first (the full set is ~30M rows).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from app import config
from app.synth import EVENT_COLUMNS, Dataset, pseudonym

DATE_FMT = "%m/%d/%Y %H:%M:%S"


def _read(folder: Path, name: str, nrows: int | None) -> pd.DataFrame:
    path = folder / name
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path, nrows=nrows)
    df["ts"] = pd.to_datetime(df["date"], format=DATE_FMT)
    return df


def _frame(df: pd.DataFrame, **cols) -> pd.DataFrame:
    out = pd.DataFrame({"ts": df.ts, "user_id": df.user, "device": df.pc, "city": "unknown"})
    for k, v in cols.items():
        out[k] = v
    return out


def load(folder: str | Path, nrows: int | None = None) -> Dataset:
    folder = Path(folder)
    parts = []
    logon = _read(folder, "logon.csv", nrows)
    if len(logon):
        parts.append(_frame(logon, event_type=np.where(logon.activity == "Logon", "logon", "logoff")))
    email = _read(folder, "email.csv", nrows)
    if len(email):
        to = email["to"].fillna("").str.split(";").str[0]
        att = email["attachments"].fillna(0)
        parts.append(_frame(email, event_type="email_send", recipient=to,
                            external=~to.str.endswith("@dtaa.com"),
                            attachment=np.where(att.astype(float) > 0, "attachment", None),
                            bytes=email["size"].fillna(0).astype(int)))
    files = _read(folder, "file.csv", nrows)
    if len(files):
        parts.append(_frame(files, event_type="file_download", attachment=files.filename))
    device = _read(folder, "device.csv", nrows)
    if len(device):
        parts.append(_frame(device[device.activity == "Connect"], event_type="usb_connect"))

    ev = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=EVENT_COLUMNS)
    for col in EVENT_COLUMNS:
        if col not in ev:
            ev[col] = None
    ev["records"] = ev.records.fillna(0).astype(int)
    ev["bytes"] = ev.bytes.fillna(0).astype(int)
    ev["external"] = ev.external.fillna(False).astype(bool)
    ev = ev[EVENT_COLUMNS].sort_values("ts").reset_index(drop=True)
    ev["event_id"] = np.arange(len(ev))

    users = ev.groupby("user_id").device.agg(lambda s: s.mode().iat[0]).reset_index()
    employees = pd.DataFrame({
        "user_id": users.user_id, "pseudonym": users.user_id.map(pseudonym),
        "name": users.user_id, "role": "staff", "branch": "CERT", "home_city": "unknown",
        "usual_device": users.device,
    })
    customers = pd.DataFrame({"customer_id": pd.Series(dtype=str), "branch": pd.Series(dtype=str),
                              "canary": pd.Series(dtype=bool)})
    rel = pd.DataFrame({"user_id": pd.Series(dtype=str), "customer_id": pd.Series(dtype=str),
                        "reason": pd.Series(dtype=str)})
    start = ev.ts.min().date() if len(ev) else config.END_DATE
    end = ev.ts.max().date() if len(ev) else config.END_DATE
    return Dataset(employees, customers, rel, ev, start, end, {})
