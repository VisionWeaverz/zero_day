"""Turn the raw event log into one feature row per employee per day (Pandas)."""

from __future__ import annotations

import pandas as pd

OFF_HOURS = (7, 21)  # before 07:00 or from 21:00

# Feature columns the model sees, with a plain-English label for alerts.
FEATURES: dict[str, str] = {
    "logins": "logins",
    "offhours_logins": "logins outside 07:00-21:00",
    "new_device_logins": "logins from a new device",
    "new_city_logins": "logins from a new city",
    "records": "customer records opened",
    "unlinked_records": "records with no loan, ticket or branch link",
    "records_vs_peer": "records vs peer-group median (x)",
    "canary_hits": "canary records opened",
    "ext_emails": "emails to outside addresses",
    "ext_attach_mb": "MB attached to outside emails",
    "archives": "zip archives created or sent",
    "forward_rules": "mail forwarding rules to outside",
    "download_mb": "MB downloaded",
}


def tag_events(events: pd.DataFrame, employees: pd.DataFrame, customers: pd.DataFrame,
               relationships: pd.DataFrame) -> pd.DataFrame:
    """Add per-event flags (need-to-know, canary, new device...) used by features and rules."""
    ev = events.merge(employees[["user_id", "usual_device", "home_city"]], on="user_id", how="left")
    ev["day"] = pd.to_datetime(ev.ts).dt.date
    hour = pd.to_datetime(ev.ts).dt.hour
    ev["off_hours"] = (hour < OFF_HOURS[0]) | (hour >= OFF_HOURS[1])
    ev["new_device"] = ev.device != ev.usual_device
    ev["new_city"] = ev.city != ev.home_city

    canaries = set(customers.loc[customers.canary, "customer_id"])
    ev["canary"] = ev.customer_id.isin(canaries)
    links = set(zip(relationships.user_id, relationships.customer_id))
    is_access = ev.event_type == "record_access"
    ev["linked"] = [
        (u, c) in links if acc else True
        for u, c, acc in zip(ev.user_id, ev.customer_id, is_access)
    ]
    ev["is_zip"] = ev.attachment.fillna("").str.endswith(".zip")
    return ev.drop(columns=["usual_device", "home_city"])


def user_day_features(tagged: pd.DataFrame, employees: pd.DataFrame) -> pd.DataFrame:
    ev = tagged
    logon = ev.event_type == "logon"
    access = ev.event_type == "record_access"
    ext_mail = (ev.event_type == "email_send") & ev.external.astype(bool)
    parts = {
        "logins": logon,
        "offhours_logins": logon & ev.off_hours,
        "new_device_logins": logon & ev.new_device,
        "new_city_logins": logon & ev.new_city,
        "records": access,
        "unlinked_records": access & ~ev.linked.astype(bool) & ~ev.canary,
        "canary_hits": access & ev.canary,
        "ext_emails": ext_mail,
        "archives": (ev.event_type == "archive_create") | (ext_mail & ev.is_zip),
        "forward_rules": (ev.event_type == "mail_rule") & ev.external.astype(bool),
    }
    frame = pd.DataFrame({k: v.astype(int) for k, v in parts.items()})
    frame["ext_attach_mb"] = (ev.bytes.where(ext_mail & ev.attachment.notna(), 0) / 1e6)
    frame["download_mb"] = ev.bytes.where(ev.event_type == "file_download", 0) / 1e6
    frame["user_id"] = ev.user_id
    frame["day"] = ev.day

    feats = frame.groupby(["user_id", "day"], as_index=False).sum()
    feats = feats.merge(employees[["user_id", "role"]], on="user_id", how="left")
    # Peer-group baseline: compare against the median of the same role.
    peer = feats[feats.records > 0].groupby("role").records.median().rename("peer_median")
    feats = feats.merge(peer, on="role", how="left")
    feats["records_vs_peer"] = (feats.records / feats.peer_median.fillna(1).clip(lower=1)).round(2)
    feats = feats.drop(columns=["peer_median"])
    for col in ("ext_attach_mb", "download_mb"):
        feats[col] = feats[col].round(2)
    return feats[["user_id", "day", "role", *FEATURES.keys()]].sort_values(["day", "user_id"]).reset_index(drop=True)
