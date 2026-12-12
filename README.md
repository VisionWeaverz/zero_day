# Sentra

**Catching insider and stolen-account data theft in banks before the data leaves.**
Team ZeroDay · HACKKSHETRA 3.0

Sentra links logins, mailbox activity and customer-record access into one risk score, then acts
before data leaves. It is built around the Bank of Baroda pattern (July 2026): one employee mailbox
taken over, customer records pulled, zipped and mailed out, while core banking was never touched.

It answers the two questions existing SIEM / UEBA / DLP tools miss:

1. **Should this person be touching this customer's data?** (need-to-know check, canary records)
2. **How much has already left?** (data-at-risk meter, 30-day risk memory)

## Quick start

### Docker (everything)

```bash
docker compose up --build
```

- UI: http://localhost:5173
- API docs (Swagger): http://localhost:8000/docs
- Postgres: `localhost:5433`, user / password / db `zeroleak` (tables and views: [docs/DATABASE.md](docs/DATABASE.md))
- Sign in with `manager@bankofdemo.in`, `analyst@bankofdemo.in` or a staff login such as
  `asha.rao@bankofdemo.in`. Set `ZEROLEAK_DEMO_PASSWORD` in `.env` first: it is the password for all demo logins.

The UI calls `/api/...` on its own origin; nginx forwards it to the API container, so it works from
any machine on the network.

### Without Docker (fastest while hacking)

```bash
# terminal 1: API (Python 3.11+)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
ZEROLEAK_DEMO_PASSWORD=<pick one> uvicorn app.main:app --reload   # http://localhost:8000/docs

# terminal 2: UI (Node 20+)
cd frontend
npm install
npm run dev                              # http://localhost:5173 (proxies /api to :8000)
```

No database is needed locally: with `DATABASE_URL` unset, results stay in memory.

### Tests

```bash
cd backend && pytest -q
```

## What works today

| Area | Status |
| --- | --- |
| Synthetic bank logs (60 staff, 30 days, ~47k events) with two planted attacks | ✅ `backend/app/synth.py` |
| CMU CERT r4.2 loader (logon / email / file / device CSVs) | ✅ stub, `backend/app/cert_loader.py` |
| Per-user-day features with Pandas, peer-group (role) baseline | ✅ `features.py` |
| Isolation Forest per role + SHAP reasons ("1,200 records vs usual 22") | ✅ `detect.py` |
| Need-to-know, canary, forwarding-rule, zip, outside-mail rules mapped to MITRE ATT&CK | ✅ `detect.py` |
| Attack-chain scoring, 30-day decayed risk memory, data-at-risk per person | ✅ `risk.py` |
| Simulated auto-containment + incident report draft (CERT-In / DPDP deadlines) | ✅ `response.py` |
| Live attack replay streamed as NDJSON | ✅ `replay.py`, `/replay/stream` |
| Results written to Postgres when `DATABASE_URL` is set | ✅ `store.py` |
| Real customers and 1M real transactions from a Kaggle bank dataset (optional, `SENTRA_BANK_CSV`) | ✅ `bank_data.py`, [docs/REAL-DATA.md](docs/REAL-DATA.md) |
| Three workspaces after sign-in: Manager (overview, locks, reports), Analyst (incident queue, investigation), Employee (own approved work) | ✅ `frontend/` |
| Password sign-in (scrypt hashes) with roles checked by the server on every request | ✅ `auth.py` |
| Account lock and unlock with separate manager and employee reasons; automatic lock when the work check holds a request | ✅ `locks.py` |
| Staff, customers, activity logs, alerts, locks and logins stored in Postgres | ✅ `store.py`, [docs/DATABASE.md](docs/DATABASE.md) |

### Planted scenarios (so the demo always has something to find)

- **BoB-style mailbox takeover** (one loan officer, last night 00:32 to 00:44): login from new device
  and city, forward rule to an outside address, 1,200 unlinked records, zip, outside mail, canary hit.
  Expected: top **critical attack-chain** alert.
- **Low-and-slow insider** (one relationship manager, last 20 workdays): 35 to 60 unlinked records a
  day plus an occasional spreadsheet to a personal Gmail. No single day is loud.
  Expected: **low-and-slow** alert from the 30-day risk memory.

Everyone else is normal noise (including IT admins working late) and should not alert.

## Architecture

```
 Log sources              Ingest & features        Detection engine          Risk engine               Response
 ─────────────            ─────────────────        ────────────────          ───────────               ────────
 Mailbox audit  ─┐                                 Isolation Forest          Attack-chain linking      React dashboard
 Logins / VPN   ─┤──▶     FastAPI + Pandas   ──▶   (one per role)      ──▶   30-day risk memory   ──▶  Auto-containment
 Record access  ─┤        per-user-day             Need-to-know rules        MITRE ATT&CK tags         Incident report
 File / USB     ─┘        features                 Canary records            Data-at-risk              (Granite later)
                                                   SHAP reasons
```

Pipeline (`backend/app/pipeline.py`): **collect → tag events → user-day features → detect → score → alerts**.
It runs once at API start-up and again on `POST /pipeline/run`.

### Scoring in one paragraph

Each user-day gets an ML score (0-100) from an Isolation Forest trained on that person's peer group
(role). Rules add points (canary +60, need-to-know up to +40, forwarding rule +25, odd login +25,
zip +15, outside attachments). Walking 3+ attack-chain stages in one day multiplies the score
(×1.3, ×1.5 for 4+), and the result is passed through a saturating curve so it stays under 100.
The 30-day risk memory is a decayed sum (7-day half-life) of daily scores, so small daily leaks add
up. Alerts: an attack chain at ≥ 50, any other single day at ≥ 65, or 30-day memory at ≥ 60.
All thresholds live in `backend/app/config.py` and `backend/app/risk.py`.

## API

| Method | Path | What |
| --- | --- | --- |
| GET | `/health`, `/ready` | liveness / readiness (+ DB ping) |
| GET | `/overview` | KPIs, daily risk trend, alerts by stage, riskiest people |
| GET | `/alerts?severity=&kind=&status=&q=` | alert list with facets |
| GET | `/alerts/{id}` | alert + reasons + attack-chain graph + report draft |
| GET | `/employees?q=&sort=risk\|data\|id` | everyone with risk and data-at-risk |
| GET | `/employees/{id}` | timeline, alerts, flagged events, containment |
| POST | `/employees/{id}/contain`, `/employees/{id}/release` | simulated containment |
| GET | `/replay/stream?step_seconds=` | NDJSON live attack replay |
| POST | `/pipeline/run?seed=` | regenerate data and re-score |
| GET | `/meta/rules` | detection rules with MITRE mapping |

## Red team: attacker LLM vs learning defender (offline)

The default defender is `app/defender/` (see [docs/redteam-contract.md](docs/redteam-contract.md#the-learning-defender)):
it learns tighter limits from every attack it missed, within hard bounds and a false-alarm check.
Jury demo script: [docs/DEMO.md](docs/DEMO.md).


An attacker LLM served locally by **Ollama** (default `granite4`) plans synthetic attacks on the
synthetic bank, the detection pipeline scores them, and the attacker adapts to what was caught.
The headline number per round is **records stolen before detection**. It runs offline only, never
in live monitoring, and produces metadata-only events in the same schema as the rest of the app.

```bash
cd backend
ollama pull granite4 && python -m app.redteam check
python -m app.redteam run --rounds 5 --per-round 6 --out runs/redteam   # add --backend heuristic for no LLM
```

Normally the attacker runs on **another laptop** and talks to this backend over the Wi-Fi:
start the backend with `REDTEAM_API_KEY` set and `--host 0.0.0.0`, then on the attacker laptop
run `python -m app.redteam remote --server http://<server-ip>:8000 --api-key <key>`. Results show
up live on the dashboard's **Red team** page.

The attacker/defender data contract (scenario and feedback JSON, plug-in interface for the
defender side) is in [docs/redteam-contract.md](docs/redteam-contract.md), with JSON Schemas in
`docs/redteam/`.

## Repo layout

```
backend/
  app/
    main.py          FastAPI routes
    config.py        env settings and thresholds
    synth.py         synthetic bank logs + planted attacks
    cert_loader.py   CMU CERT r4.2 CSV loader
    features.py      event tagging + per-user-day features
    detect.py        Isolation Forest, SHAP reasons, rules (MITRE)
    risk.py          attack-chain score, 30-day memory, data-at-risk, alerts
    response.py      containment, incident report, attack-chain graph
    replay.py        NDJSON live replay
    pipeline.py      orchestration + in-memory state
    store.py         optional Postgres persistence
    redteam/         offline attacker LLM (Ollama), attacker/defender contract, red-team loop
    defender/        learning defender: streaming Tier 0 rules, Tier 1 on trigger, LLM investigator + tuner
  tests/
frontend/
  src/
    components/      AppShell, AlertBell, DataTable, SeverityBadge, FilterChip, SortSelect,
                     TabStrip, RiskMeter, StatTile, Charts (Chart.js), AttackChainGraph (@xyflow/react)
    pages/           Overview, Alerts, AlertDetail, Employees, EmployeeDetail, Replay
    lib/api.ts       typed API client + NDJSON reader
  docker/            nginx same-origin /api proxy, runtime config.js
docker-compose.yml   postgres + api + ui
data/cert/           put CERT r4.2 CSVs here (git-ignored)
```

Some UI kit pieces, the graph canvas, the nginx `/api` proxy and the NDJSON streaming pattern are
adapted from the team's earlier netraom CSPM demo. Its AI chat assistant was intentionally left out.

## Using the CERT r4.2 dataset

1. Download r4.2 from CMU's KiltHub page and unzip `logon.csv`, `email.csv`, `file.csv`,
   `device.csv` into `data/cert/`.
2. Set `CERT_DIR=/data/cert` in `.env` (see `.env.example`) and `docker compose up`.

CERT has no bank customers, so need-to-know and canary checks stay quiet on it; the model and mail
signals still run. For measuring detection rate / false alerts per 1,000 staff a day / time to
detect, join the CERT `answers/` insider list against the alert list (TODO).

## Next steps for the 24 hours

- [ ] Measure on CERT r4.2: detection rate, false alerts per 1,000 staff a day, time to detect
- [ ] Ticket links in the need-to-know check (synthetic ticket table)
- [ ] IBM Granite summary in `response.incident_report` (currently a template)
- [ ] Export alerts to QRadar (syslog / LEEF)
- [ ] Real containment connectors (IdP session revoke, mail rule removal)
- [ ] Autoencoder as a second detector, compare with Isolation Forest

## Work verification in Attack test

The existing **Attack test** tab (`/redteam`) now includes **Check the work before
records leave**. It reuses this bank's fictional loan-officer identities and
customer relationships to demonstrate trusted work scope and a three-record
shared allowance across two participating record routes, officers and sessions.
Held requests return no records and appear in Alerts and Summary.

The real Ollama attacker, defender investigator/tuner, training feedback and
historical detection scores retain their existing behavior. This panel is a
separate prevention test, not a claim that historical accesses were blocked.
The earlier standalone loan-document assistant and stage model are not carried
over: the existing agent receives structured metadata, not loan documents, and
has no external-report delivery tools. No additional LLM or Guardian model is
introduced. See [the feasibility decision, manual tests and API](docs/Work-Verification-Integration.md).
