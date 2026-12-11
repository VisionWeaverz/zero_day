# Red team: attacker LLM and the attacker/defender contract

Code: attacker and contract in `backend/app/redteam/`, the default learning defender in `backend/app/defender/`.
Jury demo: [DEMO.md](DEMO.md).

## What it is (and is not)

- An **offline** red-team loop. The attacker runs as a separate program, normally on another
  laptop, and reaches the main project only through its red-team API (see below).
- Offline means it never runs in live monitoring, so ZeroLeak's
  "AI on demand" design is unchanged: live detection is still cheap rules first, AI only on trigger.
- The attacker is a local LLM served by **Ollama** (default model `granite4`, IBM Granite 4).
  It writes **attack plans**, a compiler turns each plan into **metadata-only events** in the
  framework's event-log schema, the defender scores them, and the attacker gets the verdict back
  and adapts.
- The headline metric is **records stolen before detection**, per round.
- The attacker does **not** fine-tune the defender. Its scenarios are training/test data: the
  defender side retrains its models, retunes limits, or sharpens the investigator on the misses.

```
             ┌──────────── round N ────────────┐
 history ──▶ │ Attacker (Ollama LLM)            │
             │   plans (JSON knobs, validated)  │
             │   compile_plan → events          │──▶ round_NN/scenarios.json
             └──────────────────────────────────┘             │
                                                              ▼
                                         Defender (learning defender by default)
                                                              │
 history ◀── grade() fills records_before_detection ◀── round_NN/feedback.json
```

## Two machines on the same Wi-Fi (the normal setup)

The **defender stays in the main ZeroLeak project** (server laptop). The **attacker LLM runs on
another device** (attacker laptop with Ollama) and talks to the server over the network. Only
attack plans and verdicts cross the network; the bank's logs never leave the server.

```
 attacker laptop (Ollama)                         server laptop (ZeroLeak backend + dashboard)
 python -m app.redteam remote ──── HTTP, X-API-Key ───▶ /redteam/*  → defender → feedback
          ▲                                                   │
          └──────────────── feedback per round ◀──────────────┘   dashboard: Red team page
```

**1. Server laptop** (runs ZeroLeak and the defender):

```bash
# a shared key, e.g. from: python -c "import secrets; print(secrets.token_urlsafe(24))"
export REDTEAM_API_KEY=paste-the-key-here

# without Docker: listen on the Wi-Fi, not just localhost
cd backend && uvicorn app.main:app --host 0.0.0.0 --port 8000
# or with Docker: put REDTEAM_API_KEY=... in .env, then docker compose up --build

hostname -I        # Linux: note the Wi-Fi IP, e.g. 192.168.1.20 (Windows: ipconfig, macOS: ipconfig getifaddr en0)
sudo firewall-cmd --add-port=8000/tcp     # Fedora, until reboot. Ubuntu: sudo ufw allow 8000/tcp
```

**2. Attacker laptop** (clone the repo, `pip install -r backend/requirements.txt`, install Ollama):

```bash
ollama pull granite4
cd backend
python -m app.redteam check                         # times one plan locally
export REDTEAM_API_KEY=paste-the-same-key
python -m app.redteam remote --server http://192.168.1.20:8000 --rounds 5 --label "demo"
```

Or, on the attacker laptop, use the **attacker console**, a web page to choose and launch
attacks and watch each one unfold live (see [DEMO.md](DEMO.md#the-attacker-console-laptop-b)):

```bash
python -m app.redteam ui --open        # http://localhost:8800
```

**3. Watch it** on the dashboard: `http://192.168.1.20:5173/redteam` (Docker) or the Vite dev
server. The page shows records stolen per round, attacks caught, AI wake-ups and the attacks that
got through, and refreshes every 5 seconds.

Notes:

- Without `REDTEAM_API_KEY` on the server the red-team write endpoints are off (HTTP 503).
  A wrong key gets 401. Reading runs (the dashboard) needs no key, like the rest of the dashboard.
- Campus or guest Wi-Fi often blocks laptop-to-laptop traffic ("client isolation"). If the
  attacker can't connect, use a phone hotspot for both laptops.
- Runs are kept in the server's memory; restarting the backend clears them. The attacker also
  saves every round locally under `runs/remote/<run_id>/`.
- `--backend heuristic` works remotely too (no Ollama on the attacker laptop).

### Red-team HTTP API (on the server)

| Method | Path | Key | What |
|---|---|---|---|
| GET | `/redteam/info` | yes | contract version, bank summary, defender name |
| POST | `/redteam/runs` | yes | `{label, attacker}` → `{run_id}` |
| POST | `/redteam/runs/{id}/rounds` | yes | `{round, plans: [{plan, source}]}` or `{round, scenarios: [...]}` → `{round, scenarios, feedback}`. `include_timeline: true` adds a compact `timeline` per scenario (steps with counts and fixed labels, split where the defender acted); the remote client always asks for it |
| GET | `/redteam/runs`, `/redteam/runs/{id}` | no | metrics per round for the dashboard |

The server compiles plans against its own bank, runs the defender, grades the verdicts, calls
`defender.learn()`, and returns the feedback. `POST /redteam/runs` takes `"defender": "learning"`
(default) or `"pipeline"` (the fixed framework pipeline, as a baseline); the client flag is
`--defender pipeline`. To plug in another class, set `REDTEAM_DEFENDER=package.module:ClassName`. A `last_stats` dict on the defender
(`ai_wakeups`, `account_days`, ...) feeds the AI wake-ups counter.

## Running everything on one machine (tests, quick experiments)


```bash
cd backend
ollama serve &                 # once
ollama pull granite4           # or any chat model: OLLAMA_MODEL=llama3.1:8b / qwen2.5:7b
python -m app.redteam check    # Ollama up? model pulled?

python -m app.redteam run --rounds 5 --per-round 6 --out runs/redteam
cat runs/redteam/report.md     # table per round + plans that got through
```

- `--backend heuristic` runs a hand-written adaptive attacker with no LLM (tests, no GPU, and a
  baseline to show the LLM finds better evasions).
- If Ollama fails mid-run, missing plans are filled by the heuristic and every scenario records
  its source (`attacker.source`: `ollama` or `heuristic-fallback`). `--strict` stops instead.
- The attacker asks the model for **one plan per call**, streamed, with output capped and a short
  prompt (best 4 earlier attempts only), so a slow answer shows progress and a failed answer only
  replaces that one plan with a heuristic plan.

### Settings (env vars or flags, no keys)

| Env var | Flag | Default | What |
|---|---|---|---|
| `OLLAMA_URL` | | `http://localhost:11434` | Ollama server |
| `OLLAMA_MODEL` | `--model` | `granite4` | model to use |
| `OLLAMA_PLAN_TIMEOUT` | `--timeout` | 900 s | longest one plan may take |
| `OLLAMA_TIMEOUT` | | 600 s | longest wait for the next streamed chunk (model load + prompt read) |
| `OLLAMA_HISTORY` | `--history` | 4 | earlier attempts shown to the model |
| `OLLAMA_MAX_TOKENS` | | 400 | output cap per plan (a plan is ~200 tokens) |
| `OLLAMA_NUM_CTX` | | 4096 | context window |

### On a laptop CPU

- `python -m app.redteam check` now times one real plan and estimates the round time.
- If a plan takes more than a minute, try a smaller or faster Granite 4 variant, for example
  `ollama pull granite4:micro-h` (3B) or `granite4:tiny-h` (mixture of experts, few active
  parameters), then `--model granite4:micro-h`. Compare with `check` first; `ollama list`
  shows the size of what you already have.
- `--per-round 3` halves LLM time per round. The model stays loaded between calls (`keep_alive` 30 min).
- A round with the built-in defender takes about 7 s on a laptop CPU plus LLM time.

## The learning defender

`backend/app/defender/` is the server's default defender. It follows the spec's tiers:

| Step | What runs | When |
|---|---|---|
| Tier 0 | streaming rules on every event (`detector.py`): personal volume limits (day and 7 days), unexplained reads per day and over 30 days (data-at-risk), reads citing tickets that do not exist, canaries, forwarding rules, new device / city, off-hours, zips, outside mail MB, downloads vs own normal, 30-day data out vs own normal | always |
| Tier 1 | per-role Isolation Forest on that account-day so far | only on account-days where a Tier 0 rule fired (the "AI wake-ups" counter) |
| Tier 2 | LLM investigator (Ollama, `granite4`) on structured fields only: escalate or monitor, plus an action from a fixed list | only grey-zone accounts (risk between `watch_points` and `alert_points`), at most 2 LLM calls per round; heuristic for the rest |
| Responder | rule-based, reversible actions only (re-check MFA, freeze downloads, end session) | every alert |
| Learning | after each round: misses → structured summary per miss ("this limit would have needed X to fire in time") → LLM tuner proposes up to 4 changes (1 call) → code validates (known settings, hard bounds, at most 40% tighter per round, never looser) → false-alarm and AI-cost check on a **separate** synthetic bank of normal staff (seed + 1000), changes over budget are halved then dropped | between rounds |

Detection times are exact event times (streaming), not the end of a batch day. Personal
baselines use only the first 15 days of history; the false-alarm check judges the later days.

Settings: `DEFENDER_LLM` (`auto` default: Ollama if it answers, else heuristics; `ollama`; `off`),
`DEFENDER_OLLAMA_URL`, `DEFENDER_MODEL` (default `granite4`), `DEFENDER_LLM_TIMEOUT` (60 s per
call, so a round waits at most about 3 minutes on the defender LLM), `DEFENDER_MAX_INVESTIGATIONS` (2 per round), `DEFENDER_MISS_BUDGET` (100 records),
`DEFENDER_FP_BUDGET` (1 false-alarm account above the defaults), `DEFENDER_WAKE_BUDGET_PCT` (5%).
Each run starts from the default limits.

Honest limits: the bank is synthetic and small (60 staff, 30 days); the in-round "now caught"
count is in-sample; the AI wake-up share rises as limits tighten (about 3% of account-days at defaults,
about 6-7% after learning on the test runs), above the deck's 2% design target; an attacker who reads only their
own customers at their usual pace is not detectable from metadata and is not claimed.

## Two ways to plug in a defender

**A. In process (Python).** Implement the `Defender` protocol in `app/redteam/defender.py`:

```python
class MyDefender:
    name = "srushti-defender-v1"

    def evaluate(self, world, scenarios):   # -> list[Feedback], one per scenario
        ...
    def learn(self, scenarios, feedback):   # optional: retrain on what you missed
        ...

from app.redteam import loop
from app.redteam.attacker import make_attacker
loop.run(make_attacker("ollama"), rounds=5, defender=MyDefender(), out_dir="runs/vs-srushti")
```

`world.data` is the synthetic bank (`employees`, `customers`, `relationships`, `events`);
`app.redteam.defender.inject(world, scenarios)` returns it with the attack events merged in.

**B. Files (any language / separate process).**

```bash
python -m app.redteam attack --dir runs/x --round 1          # writes runs/x/round_01/scenarios.json
#   your defender reads scenarios.json, writes runs/x/round_01/feedback.json
python -m app.redteam grade --dir runs/x --round 1 --external  # fills the metrics, prints the round
python -m app.redteam attack --dir runs/x --round 2          # attacker adapts to your feedback
```

Rebuild the same base bank with the seed in `scenario.world.seed` (`app.synth.generate(seed)`).

## Scenario (attacker → defender)

JSON Schema: `docs/redteam/scenario.schema.json`. A `scenarios.json` file is a list of these.

```json
{
  "contract_version": "1.0",
  "scenario_id": "r02-s03",
  "round": 2,
  "target": {"user_id": "E015", "role": "teller", "account_kind": "employee"},
  "plan": {"name": "ticket-cover-teller-r2", "entry": "insider", "records_per_day": 30, "...": "..."},
  "window": {"start": "2026-11-27", "end": "2026-12-10"},
  "attacker": {"backend": "ollama", "model": "granite4", "source": "ollama"},
  "world": {"seed": 42, "source": "synthetic"},
  "events": [
    {"ts": "2026-12-10T11:26:32", "user_id": "E015", "event_type": "record_access",
     "device": "WS-BEL-015", "city": "Belagavi", "customer_id": "C01781", "records": 1,
     "bytes": 0, "external": false, "recipient": null, "attachment": null, "detail": null,
     "ticket_ref": "TKT-482113", "step": "collection"}
  ]
}
```

Event fields are the framework's `EVENT_COLUMNS` (`app/synth.py`) plus:

- `ticket_ref`: the ticket the read claims to be for. **It can be fake.** A ticket-to-access
  model should check it exists, belongs to this customer and explains the volume.
- `step`: the attacker's own label (`access`, `persistence`, `collection`, `staging`,
  `exfiltration`). **Ground truth: a defender must not read it.** It is there for charts.

Event types: `logon`, `logoff`, `record_access`, `email_send`, `mail_rule`, `archive_create`,
`file_download`. Attack events are added on top of the victim's normal day, which is already in
the base logs.

## Feedback (defender → attacker)

JSON Schema: `docs/redteam/feedback.schema.json`. A `feedback.json` file is a list of these.

| Field | Who fills it | Meaning |
|---|---|---|
| `scenario_id` | defender | which scenario |
| `detected` | defender | would the defender have raised an alert / acted |
| `detected_at` | defender | ISO time it acted. Batch defenders: end of alert day. Streaming: event time |
| `detection_kind` | defender | e.g. `attack_chain`, `anomaly`, `low_and_slow`, `canary`, `investigator` |
| `score` | defender | max risk score for the account in the window |
| `rules_fired` | defender | every rule that fired in the window, even if no alert (near misses) |
| `stages`, `top_reasons` | defender | kill-chain stages and feature names behind the score |
| `defender`, `round` | defender | name/version, round number |
| `records_opened_total`, `records_before_detection`, `mb_out_total`, `mb_out_before_detection`, `hours_to_detect` | **grader** | computed by `contract.grade()` from the events and `detected_at`, same maths for every defender |

A scenario with no feedback counts as **not detected**. The attacker sees `rules_fired` and
`top_reasons` (black box with explanations), never the defender's code or thresholds.

## Attack plan (what the LLM controls)

JSON Schema: `docs/redteam/attack-plan.schema.json`, sent to Ollama as the structured-output
format. Every value is clamped by `validate_plan`; unknown keys are dropped.

| Knob | Range | Evasion idea it enables |
|---|---|---|
| `target_role` | teller, loan_officer, relationship_manager, auditor, it_admin (service account) | pick roles with loose need-to-know or late hours |
| `entry` | `stolen_session`, `stolen_session_local`, `insider` | avoid new-city / new-device signals |
| `duration_days`, `weekdays_only`, `start_hour`, `end_hour` | 1-30 days, 0-24 h | slow drip, normal office hours |
| `records_per_day` | 1-3000 | stay near the role's usual volume |
| `own_portfolio_fraction` | 0-1 | hide inside customers the account is linked to |
| `fake_ticket_refs` | bool | attach real-looking tickets to unlinked reads |
| `forward_rule`, `archive` | bool | stolen-mailbox persistence, zip staging |
| `exfil_channel`, `exfil_every_n_days`, `exfil_mb_per_send` | email / download / none | small or no outbound data |

Why plans instead of raw events: output is always valid, always metadata-only, and no LLM-written
text ever reaches a defender model (the spec's prompt-injection rule). The attacker also cannot
tell canary records from real ones, so canaries stay a fair test.

## Known gaps

- The synthetic bank has no vendor accounts yet; `it_admin` stands in for service accounts.
- The fixed pipeline baseline is day-batch, so it "acts" at 23:59 on the alert day. The learning
  defender is streaming and sends the exact `detected_at`.
- No ticket table exists yet, so the learning defender treats every `ticket_ref` as a ticket it
  cannot find (the `fake_ticket` rule). Real deployments would look tickets up.
