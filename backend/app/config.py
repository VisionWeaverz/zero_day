"""Runtime settings, all from environment variables so docker-compose can set them."""

from __future__ import annotations

import os
from datetime import date

# Postgres is optional. Empty means "keep results in memory only".
DATABASE_URL = os.getenv("DATABASE_URL", "")

# Folder with CMU CERT r4.2 CSVs (logon.csv, email.csv, file.csv, device.csv).
# Empty means "use the synthetic bank generator".
CERT_DIR = os.getenv("CERT_DIR", "")

# Synthetic data knobs.
SEED = int(os.getenv("ZEROLEAK_SEED", "42"))
N_EMPLOYEES = int(os.getenv("ZEROLEAK_EMPLOYEES", "60"))
N_DAYS = int(os.getenv("ZEROLEAK_DAYS", "30"))
END_DATE = date.fromisoformat(os.getenv("ZEROLEAK_END_DATE", "2026-12-10"))

# Risk engine knobs.
ALERT_CHAIN_THRESHOLD = 50  # one bad day that walks 3+ attack-chain stages
ALERT_DAILY_THRESHOLD = 65  # one bad day without a chain
ALERT_CUMULATIVE_THRESHOLD = 60  # low-and-slow over 30 days
RISK_HALF_LIFE_DAYS = 7.0

# Seconds between steps of the live attack replay.
REPLAY_STEP_SECONDS = float(os.getenv("REPLAY_STEP_SECONDS", "1.2"))

BANK_DOMAIN = "bankofdemo.in"
