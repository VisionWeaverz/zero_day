# ZeroLeak Red team dashboard: a guide for the team

This guide covers the **Red team** page of the ZeroLeak dashboard (`/redteam`). It goes through
every tile, chart, table and selector, explains how each number is calculated in the code, and
shows what happens end to end when the attacker LLM plays a round against the defender.

Who it is for: the team presenting to the hackathon judges. The wording stays plain and the
claims stay honest. If a number on the page differs from a number in this guide, **say the number
on the page**.

> Source of truth: `frontend/src/pages/RedTeamPage.tsx`, `backend/app/redteam/` (API, loop,
> contract, plan compiler), `backend/app/defender/` (learning defender), `docs/redteam-contract.md`
> and `docs/DEMO.md`.

---

## Contents

1. [What the page is for](#1-what-the-page-is-for)
2. [The page at a glance (screenshots)](#2-the-page-at-a-glance)
3. [The big picture: architecture](#3-the-big-picture-architecture)
4. [One round, step by step](#4-one-round-step-by-step)
5. [How the defender decides: Tier 0, Tier 1, Tier 2](#5-how-the-defender-decides)
6. [How the defender learns between rounds](#6-how-the-defender-learns-between-rounds)
7. [Every part of the page explained](#7-every-part-of-the-page-explained)
8. [Example numbers and how to read them](#8-example-numbers-and-how-to-read-them)
9. [Glossary of limits and rule ids](#9-glossary)
10. [Honest claims and likely judge questions](#10-honest-claims-and-likely-judge-questions)

---

## 1. What the page is for

ZeroLeak watches bank staff accounts for data theft, using **metadata only** (who opened which
kind of record, when, from where, and whether a work link explains it). To prove it works and to
make it better, we built a **red-team exercise**:

- An **attacker LLM** (IBM Granite 4 running locally in Ollama) sits on a **separate laptop**. It
  plans data-theft attacks against a synthetic bank.
- The **defender** (ZeroLeak's learning defender) runs on the main "bank" laptop. It judges each
  attack, using cheap rules first and AI only when needed.
- After each round **both sides adapt**. The attacker sees which attacks were caught and which
  rules gave it away. The defender tightens its limits based on the attacks it missed, but only
  within hard limits that code enforces, and only if the change does not cause false alarms on
  normal staff.

The Red team page shows this contest live. The headline number is **records stolen before
detection**. It should go down round after round as the defender learns.

Everything is synthetic: 60 made-up staff, 3,005 made-up customers, 30 days of logs. It is an
offline exercise. Live monitoring never calls the attacker.

---

## 2. The page at a glance

**Learning defender run** (heuristic attacker, 6 rounds, 6 attacks per round):

![Red team page, learning defender run](img/redteam-learning.png)

**Baseline run** (same attacker against the old fixed pipeline, chosen with the run selector):

![Red team page, baseline run](img/redteam-baseline.png)

These screenshots were rendered from the real app with the built-in heuristic attacker
(`--backend heuristic`), not the LLM. That is why "Plans by the attacker LLM" shows 0/36 and the
defender's LLM shows "heuristic". On stage, with Ollama running, those tiles show the LLM.

Layout from top to bottom:

```mermaid
flowchart TB
    H["Header + run selector"]
    T1["Row 1 tiles: Rounds · Caught, last round · Stolen before detection · Stolen, never caught"]
    T2["Row 2 tiles: AI wake-ups (Tier 1) · Defender LLM calls · Limits tightened · Plans by the attacker LLM"]
    C["Charts: Records stolen per round (line) · Attacks caught per round (bars)"]
    L["Learning panel (learning defender only): What the defender learned · Limits now vs defaults · Grey-zone cases (Tier 2)"]
    E["Table: Attacks that got through"]
    H --> T1 --> T2 --> C --> L --> E
```

The page refreshes itself every **5 seconds**, so new rounds appear without touching anything.

---

## 3. The big picture: architecture

```mermaid
flowchart LR
    subgraph B["Laptop B: ATTACKER"]
        LLM["Attacker LLM<br/>Ollama + granite4"]
        HB["Heuristic attacker<br/>(fallback, no LLM)"]
        RC["remote client<br/>python -m app.redteam remote"]
        LLM --> RC
        HB -.->|"if Ollama fails"| RC
    end

    subgraph A["Laptop A: BANK (main project)"]
        API["/redteam API<br/>FastAPI, key-protected"]
        COMP["Plan compiler<br/>plan → metadata events"]
        BANK[("Synthetic bank<br/>60 staff · 3,005 customers · 30 days")]
        DEF["Learning defender<br/>Tier 0 rules → Tier 1 ML → Tier 2 LLM"]
        GR["Grader<br/>records stolen before detection"]
        LRN["Learner<br/>bounded tuning + false-alarm check"]
        HOLD[("Hold-out bank<br/>normal staff, seed + 1000")]
        MEM[("Run store<br/>in server memory")]
        UI["Dashboard<br/>Red team page"]

        API --> COMP
        BANK --> COMP
        COMP --> DEF
        BANK --> DEF
        DEF --> GR
        GR --> LRN
        HOLD --> LRN
        LRN -->|"new limits next round"| DEF
        GR --> MEM
        LRN --> MEM
        MEM -->|"GET /redteam/runs every 5 s"| UI
    end

    RC -->|"POST plans (JSON, X-API-Key)"| API
    API -->|"verdicts + feedback"| RC
```

Key design points, all enforced in code:

| Point | Why it matters | Where |
|---|---|---|
| The LLM **never writes log events**. It picks values for 14 bounded plan knobs (target role, entry type, records per day, hours, own-customer share, fake tickets, forwarding rule, zip, exfil channel and size, and so on). A deterministic compiler turns the plan into events. | Output is always valid, metadata-only, and has no LLM-written text that a defender model could be tricked by. | `backend/app/redteam/plan.py` |
| Only **plans and verdicts** cross the network. The bank's logs stay on laptop A. | Mirrors a real bank: data does not leave. | `backend/app/redteam/remote.py`, `server.py` |
| Write endpoints need the shared key (`REDTEAM_API_KEY`). With no key set, the red-team API is off. | A random device on the Wi-Fi cannot inject attacks. | `server.py` `require_key` |
| The attacker only sees what a real outsider could learn: bank size, roles, usual records per day, office hours, and the feedback on its own attacks. | It does not see the defender's code or limits. | `GET /redteam/info`, `attacker.py` |
| Runs live in **server memory**. Restarting the backend empties the page. | Clean start before going on stage. | `server.py` `_runs` |
| Each new run resets the defender to its **default limits**. | Every run starts from the same place, so runs are comparable. | `LearningDefender.start_run()` |

---

## 4. One round, step by step

```mermaid
sequenceDiagram
    autonumber
    participant LLM as Attacker LLM (laptop B)
    participant RC as Remote client (laptop B)
    participant API as /redteam API (laptop A)
    participant C as Plan compiler
    participant D as Learning defender
    participant G as Grader
    participant L as Learner
    participant UI as Red team page

    Note over RC,API: Once per run
    RC->>API: GET /redteam/info (bank summary only)
    RC->>API: POST /redteam/runs {label, attacker, defender}
    API->>D: start_run() resets limits to defaults
    API-->>RC: run_id

    Note over LLM,UI: Every round
    RC->>LLM: earlier attempts + verdicts, bank summary
    LLM-->>RC: N plans (JSON, 14 bounded knobs each)
    RC->>API: POST /runs/{id}/rounds {round, plans}
    API->>C: validate_plan + compile_plan for each plan
    C-->>API: Scenarios (target account + metadata events)
    API->>D: evaluate(scenarios)
    D->>D: Tier 0 rules on every event
    D->>D: Tier 1 Isolation Forest only on triggered account-days
    D->>D: Tier 2 investigator only on grey-zone cases
    D-->>API: Feedback per attack (detected, detected_at, rules_fired)
    API->>G: grade_all() counts records opened before detected_at
    API->>L: learn(scenarios, feedback)
    L->>L: summarise misses, propose, clamp, false-alarm check
    L-->>API: new limits + changelog entry
    API-->>RC: round row + feedback
    RC->>LLM: feedback goes into the next round's prompt
    UI->>API: GET /redteam/runs/{id} (every 5 s)
    API-->>UI: rounds, escaped attacks, defender_state
```

In words:

1. **Plan.** On laptop B the attacker LLM gets a short JSON brief: the bank summary, its best
   earlier attempts with their results (caught or not, which rules fired, records stolen), and
   what it has already planned this round. It answers with one plan per call. Every other plan
   is told "improve the best attempt", the others "try a clearly different idea". If Ollama fails,
   the heuristic attacker fills in and the plan is labelled as such.
2. **Send.** The client POSTs the round's plans (at most 20) to laptop A with the API key.
3. **Compile.** The server validates and clamps each plan, picks a real (synthetic) target
   account of the requested role, and compiles the plan into metadata events: logons, record
   reads, mailbox rules, zip files, outside emails, downloads.
4. **Judge.** The defender runs its three tiers over the target account's whole event stream,
   normal history plus the injected attack (section 5).
5. **Grade.** The grader is the same for every defender: it counts records the attacker opened
   *strictly before* the moment of detection. Not caught means every record counts as stolen.
6. **Learn.** The defender studies the attacks it missed or caught too late and tightens its
   limits within strict bounds (section 6).
7. **Report.** The server stores the round row, the escaped attacks and the defender's state.
   The feedback goes back to laptop B so the attacker can adapt next round. The page picks it up
   within 5 seconds.

---

## 5. How the defender decides

Efficient AI is the core idea: **cheap rules check everything, AI only wakes when the rules say
something is wrong.**

```mermaid
flowchart TD
    EV["Every event of every account<br/>(normal history + injected attack)"] --> T0

    T0{"Tier 0: streaming rules<br/>14 rules, no AI<br/>each fires at the exact event that crosses its limit"}
    T0 -->|"no rule fired today"| OK["Nothing to do<br/>(no AI cost)"]
    T0 -->|"a rule fired:<br/>first trigger of this account-day"| T1

    T1["Tier 1: Isolation Forest (per role)<br/>scores the day so far vs normal days<br/>adds up to +25 risk points<br/>counted as one AI wake-up"]
    T1 --> RISK["Risk = sum of points of rules fired so far<br/>+ Tier 1 bonus, capped at 100"]
    RISK --> A{"Risk ≥ alert_points?<br/>(default 60)"}
    A -->|"yes"| ALERT["ALERT at that event<br/>Rule-based responder picks a reversible action"]
    A -->|"no"| W{"Risk ≥ watch_points?<br/>(default 35)"}
    W -->|"no"| QUIET["Not detected"]
    W -->|"yes: grey zone"| T2

    T2["Tier 2: investigator<br/>LLM (granite4) on structured fields only<br/>max 2 LLM calls per round, riskiest first<br/>otherwise heuristic"]
    T2 -->|"escalate"| ALERT2["Detected at the watch event<br/>(detection kind: investigator)"]
    T2 -->|"monitor"| MON["Not detected<br/>(logged as a grey-zone case)"]

    ALERT --> RESP["Responder<br/>risk ≥ 85 → end_session<br/>risk ≥ 60 → freeze_downloads<br/>else → recheck_mfa"]
```

### Tier 0: rules on every event

Each rule has risk points. A rule fires at the **exact event** that crosses its limit, so
`detected_at` is a real streaming timestamp, not the end of the day.

| Rule id | What it means | Stage | Points | Limit it uses |
|---|---|---|---|---|
| `canary` | A planted fake customer record was opened | collection | 100 | none (any read) |
| `forward_rule` | Mailbox rule forwards mail outside the bank | persistence | 40 | none |
| `suspicious_login` | Login from a device this account never used | initial access | 25 | none |
| `new_location` | Login from a city this account never used | initial access | 15 | none |
| `offhours_login` | Login outside 07:00 to 21:00 (unless normal for this account) | initial access | 10 | none |
| `need_to_know` | Records opened today with no loan, ticket or branch link | collection | 25 | `unlinked_day` |
| `data_at_risk_30d` | 30-day unexplained records over the limit | collection | 35 | `unlinked_30d` |
| `volume_day` | Records today far above this account's normal | collection | 25 | `vol_day_mult`, `vol_floor` |
| `volume_7d` | Records this week far above this account's normal | collection | 25 | `vol_7d_mult` |
| `fake_ticket` | Reads cite tickets that do not exist | collection | 30 | `fake_ticket_day` |
| `archive` | Data zipped for transfer | staging | 15 | none |
| `external_send` | Attachments mailed outside the bank | exfiltration | 20 | `ext_mb_day` |
| `download_volume` | Downloads far above this account's normal | exfiltration | 20 | `dl_day_mult`, `dl_floor_mb` |
| `outbound_30d` | 30-day data out far above this account's normal | exfiltration | 20 | `out_30d_mult` |

"Normal" is personal: each account's baseline (busiest normal day, busiest normal week, usual
devices and cities, normal download volume) comes from its **first 15 days** of history.

### Tier 1: Isolation Forest, only on trigger

- One Isolation Forest per role, trained on normal staff's daily features.
- It wakes **once per account-day**, at the first event where any Tier 0 rule fired. That is one
  "AI wake-up".
- Its anomaly score (0 to 100) adds `0.5 × (score − 40)` risk points, at most **+25**.

### Tier 2: investigator, only on grey-zone cases

- A case is grey-zone when risk reached `watch_points` (35) but never `alert_points` (60).
- Clear alerts **skip the LLM**: the rules already agree, so no LLM time is spent.
- The LLM sees **structured fields only**: role, account kind, risk, rule ids and titles, Tier 1
  score, records today vs usual busiest day, unexplained records in 30 days, fake-ticket reads,
  MB out in 30 days vs a normal month. No names, no document text, nothing written by the attacker.
- It answers `escalate` or `monitor`, a reversible action from a fixed list (`recheck_mfa`,
  `freeze_downloads`, `end_session`, `none`) and up to 3 rule ids, all forced by a JSON schema.
- At most **2 LLM calls per round** (`DEFENDER_MAX_INVESTIGATIONS`). Extra cases, or any failed
  call, use the heuristic: escalate if collection plus staging or exfiltration fired, or 3+ rules
  fired, or the Tier 1 score is 70 or more.
- The LLM **recommends**. The rule-based responder only takes reversible steps. Irreversible steps
  stay with humans.

---

## 6. How the defender learns between rounds

```mermaid
flowchart TD
    R["Round graded"] --> M{"Any misses?<br/>(not caught, or caught after<br/>more than 100 records)"}
    M -->|"no"| SAME["Limits unchanged<br/>'nothing missed; limits unchanged'"]
    M -->|"yes"| S["Miss summary per attack<br/>for each limit: the value that would have fired<br/>before the attacker had 100 records<br/>(numbers only)"]
    S --> P{"Defender LLM available?"}
    P -->|"yes"| PL["Tuner LLM: one call,<br/>up to 4 proposed changes (JSON schema)"]
    P -->|"no / failed / unusable"| PH["Heuristic proposer:<br/>smallest change that catches one more miss"]
    PL --> V
    PH --> V
    V["Code validation (policy.py)<br/>• known settings only<br/>• hard floor and ceiling per limit<br/>• at most 40% tighter per round<br/>• never looser<br/>• watch stays at least 10 below alert"]
    V --> FP["False-alarm and AI-cost check, one change at a time<br/>on a SEPARATE hold-out bank of normal staff (seed + 1000)"]
    FP --> Q{"False-alarm accounts ≤ default + 1<br/>AND AI wake-ups ≤ 5% of normal account-days?"}
    Q -->|"yes"| KEEP["Keep the change"]
    Q -->|"no"| HALF["Try half the step"]
    HALF --> Q2{"Passes now?"}
    Q2 -->|"yes"| KEEPH["Keep it<br/>'halved to pass the false-alarm check'"]
    Q2 -->|"no"| DROP["Drop it, with the reason<br/>(shown in the Dropped column)"]
    KEEP --> NEW["New limits used from the next round"]
    KEEPH --> NEW
    DROP --> NEW
    NEW --> CHK["Self-check: would the new limits have caught<br/>this round's misses in time? → 'N now caught'"]
```

What makes this safe:

- **Tighten only.** The learner can never make a limit looser, so an attacker cannot talk the
  defender into being lenient. A change only gets softened (halved or dropped) by the false-alarm
  check.
- **Hard bounds.** Each limit has a floor it can never go below (shown as "floor" in the Limits
  panel), whatever the LLM asks for.
- **Step cap.** At most 40% tighter per round.
- **False-alarm budget.** Tested on staff the learner never saw. The budget is fixed against the
  *default* limits plus 1 account, so it cannot creep up round after round.
- **AI-cost budget.** A change that would wake Tier 1 on more than 5% of normal account-days on
  the hold-out bank is refused, which protects the "AI only on trigger" idea.
- **No attacker text.** The tuner sees limits, bounds and numbers from the logs. Nothing the
  attacker wrote reaches it.

---

## 7. Every part of the page explained

### 7.1 Header and run selector

- **Title and description:** "An attacker LLM on another device plans synthetic attacks, this
  server's defender judges them, then both adapt…" A reminder that it is an offline exercise.
- **Run selector** (dropdown, top right). One entry per run, newest first. Each entry reads:
  `label · attacker model (or backend) · vs defender kind · N rounds`, for example
  `heuristic vs learning defender · rules-v1 · vs learning · 6 rounds`.
  - `vs learning` = ZeroLeak's learning defender (default).
  - `vs pipeline` = the old framework pipeline that never learns, our **baseline**.
  - The newest run is selected automatically when the page opens.
  - **Demo use:** switch to the "vs old pipeline" run to show the baseline (DEMO.md step 6).
- **Empty state.** With no runs yet, the page shows the command to start the attacker on the
  other laptop. If the backend was started without `REDTEAM_API_KEY`, it says the red-team API is
  off.
- **Error state.** "API not reachable" means the backend is down or the dashboard cannot reach it.

### 7.2 Stat tiles

Most tiles show the **last round** of the selected run. Tiles that cover the whole run say so.

| Tile | Shows | How it is calculated | How to read it |
|---|---|---|---|
| **Rounds** | Number of rounds played so far | `rounds.length`. Hint: `attacker on <host>, defender: <kind>` (host = attacker laptop's hostname) | Grows by one every round. Confirms both laptops are talking. |
| **Caught, last round** | `detected / scenarios` in the last round | `detected` = attacks where the defender raised an alert or the investigator escalated | **Green** when all were caught, **red** when at least one got away. "Caught" alone is not the whole story: see the next tile. |
| **Stolen before detection** | Records stolen in the last round, summed over all attacks | For each attack, records opened strictly before `detected_at` (all of them if never caught), summed | **The headline number.** Lower is better. It counts *late* catches too, which is why the old pipeline can catch 6/6 and still lose 3,404 records. |
| **Stolen, never caught** | Records opened by attacks the defender never caught, last round | Sum of `records_opened_total` over undetected attacks | Red when above 0. The worst kind of loss: nobody ever noticed. |
| **AI wake-ups (Tier 1)** | Share of account-days where Tier 0 woke the machine-learning model | `wake-ups / account-days × 100`. Hint shows `X of Y account-days`. Learning defender: 60 accounts × 30 days = 1,800 | The "efficient AI" proof. About **3% at default limits**, about **6 to 7% after learning** in our runs. Not 2%. |
| **Defender LLM calls** | LLM calls the defender made in the **whole run** | Investigator calls + tuner calls. Hint: `whole run · ollama:granite4` or `heuristic` | At most 2 investigator calls + 1 tuner call per round. "heuristic" means Ollama was not reachable and the fallback did the work. `–` and "this defender has no LLM" for the baseline pipeline. |
| **Limits tightened** | Total limit changes kept over the whole run | Sum of accepted changes across the learning changelog. Hint: `false alarms on normal staff now: N` | How much the defender adapted. The hint is the number of normal accounts that would alert under the current limits. `–` and "fixed defender: never learns" for the baseline. |
| **Plans by the attacker LLM** | `LLM plans / all plans` over the whole run | Plans whose source is Ollama, versus all plans. Hint: attacker model name | Should be N/N on stage. Anything less means Ollama failed for some plans and the heuristic filled in. **Do not call heuristic plans "the LLM".** |

### 7.3 Chart: Records stolen per round

A line chart, one point per round (`R1`, `R2`, …):

- **Solid red, filled:** "Before detection (all attacks)", the same number as the *Stolen before
  detection* tile, for every round.
- **Dashed orange:** "By attacks never caught", the same as the *Stolen, never caught* tile, for
  every round.
- The y-axis scales itself to the highest value plus 10%, rounded up to the next 500.
- Caption: "Should fall as the defender learns from the attacks it missed."

**How to read it:** against the learning defender the red line should go down and stay low. The
gap between the two lines is records taken by attacks that *were* caught, but late. Against the
baseline the red line usually rises, because the attacker keeps improving and the pipeline does
not.

### 7.4 Chart: Attacks caught per round

Bar chart of `detected` per round. Bars at the top mean everything was caught. A dip (for
example round 2) usually means the attacker tried something new. Read it together with the line
chart: a full bar with a high red line means "caught, but late".

### 7.5 Panel: What the defender learned (learning defender only)

One row per round, from the defender's changelog:

| Column | Meaning |
|---|---|
| **Round** | The round the defender learned from |
| **Missed** | Attacks not caught, or caught after more than 100 records (`DEFENDER_MISS_BUDGET`). "(N now caught)" = how many of those misses the new limits would have caught in time when replayed |
| **Changes kept** | Each accepted change as `limit old → new`, for example `vol_day_mult 3 → 1.89`. A note in brackets explains any adjustment, such as "halved to pass the false-alarm check". The last line says who proposed it: `by ollama:granite4`, `by heuristic`, `by heuristic (LLM failed)`, or `by heuristic (LLM proposal unusable)`. With no misses: "nothing missed; limits unchanged" |
| **Dropped** | Proposals refused, with the reason, for example "false alarms on normal staff over budget (2 > 1)", "would wake the AI on 5.6% of normal account-days (budget 5%)", "learner may only tighten", "unknown setting" |
| **False alarms** | `X / budget`: normal accounts on the hold-out bank that would alert under the new limits, versus the allowed maximum (default count + 1) |

**Demo line:** "The defender's LLM proposes; the code bounds and tests every change. You can see
the ones it dropped, with the reason."

### 7.6 Panel: Limits now vs defaults

Only limits that have changed are listed (hover a row for its description):

`limit name · default value · → current value · floor (hard minimum)`

This is the defender's current "memory". When a value reaches its floor it cannot tighten any
further. "All limits at their defaults" means it has not needed to learn yet.

### 7.7 Panel: Grey-zone cases (Tier 2)

The last 8 cases that went to the investigator (risk between `watch_points` and `alert_points`),
newest first:

`verdict · pseudonymous account (role) risk N → action · by <who decided>`

- `escalate` is shown in red: the investigator raised the alert.
- `monitor`: kept under watch, not counted as detected.
- `by ollama:granite4` = the LLM decided. `by heuristic` = the fallback decided (LLM off, over
  the 2-per-round cap, or failed).
- Empty: "None yet. Clear alerts go straight to the rule-based responder, without the LLM." That
  is the efficient-AI story too: most decisions never need the LLM.

### 7.8 Table: Attacks that got through

Every attack the defender **never** caught, across all rounds, biggest loss first (top 15):

| Column | Meaning |
|---|---|
| Round | When it happened |
| Plan | The attacker's plan name, for example `read-only-insider-r4` |
| Account | Role of the account the attacker used (loan officer, teller, IT admin, …) |
| Entry | How it got in: `stolen session` (unknown device, other city), `stolen session local` (unknown device, same city), `insider` (real employee, usual device) |
| Records | Records stolen |
| Rules that fired but did not alert | Rules that did trigger but whose points stayed below the alert line. This shows which limits were too loose, which is exactly what the learner uses |

"None so far. Every attack was caught." when the list is empty.

---

## 8. Example numbers and how to read them

> **These are heuristic-attacker example numbers**, from the built-in no-LLM attacker
> (`--backend heuristic`, 6 attacks per round, seed 42). They are reproducible and match
> `docs/DEMO.md`. We re-ran them for this guide on 2026-12-11 and got the same values. LLM runs
> will differ. **On stage, quote the numbers from your own rehearsal.**

### Records stolen before detection, per round

```mermaid
xychart-beta
    title "Records stolen before detection (heuristic attacker example)"
    x-axis ["R1", "R2", "R3", "R4", "R5", "R6"]
    y-axis "Records" 0 --> 3600
    line [2818, 1240, 2223, 2633, 3369, 3404]
    line [255, 273, 122, 115, 106, 120]
```

Top line: the old pipeline (never learns). Bottom line: the learning defender.

| Round | Old pipeline: stolen | Learning defender: stolen | Caught (pipeline) | Caught (learning) |
|---|---|---|---|---|
| 1 | 2,818 | 255 | 5/6 | 6/6 |
| 2 | 1,240 | 273 | 3/6 | 4/6 |
| 3 | 2,223 | 122 | 5/6 | 6/6 |
| 4 | 2,633 | 115 | 3/6 | 6/6 |
| 5 | 3,369 | 106 | 5/6 | 6/6 |
| 6 | 3,404 | 120 | 6/6 | 6/6 |

Why the old pipeline loses so much even when it catches 6/6: it scores **once per day** and acts
at the end of the alert day (23:59:59), so a night-time smash-and-grab finishes before it reacts.
The learning defender acts at the exact event that crosses a limit.

### AI wake-ups per round (learning defender)

```mermaid
xychart-beta
    title "AI wake-ups, % of account-days (heuristic attacker example)"
    x-axis ["R1", "R2", "R3", "R4", "R5", "R6"]
    y-axis "% of account-days" 0 --> 8
    bar [3.28, 5.44, 6.72, 6.22, 6.61, 6.44]
```

Round 1 runs on default limits (about 3%). After the defender tightened 14 limits in rounds 1
and 2, Tier 1 wakes more often (about 6 to 7%), because tighter rules trigger more. That is the
honest trade-off: fewer records stolen, slightly more AI work. It is still only a small fraction
of account-days. The 5% AI-cost budget is checked on the **hold-out bank of normal staff**
(4.8 to 4.9% there in this run). The tile measures the live bank including attacked accounts,
so it can be a little higher.

### What the learning defender changed in this example

| Round | Missed | Kept | Dropped | False alarms |
|---|---|---|---|---|
| 1 | 1 (1 now caught) | `dl_day_mult 4 → 2.4`, `dl_floor_mb 20 → 12`, `unlinked_30d 150 → 96.9`, `vol_7d_mult 2 → 1.23`, `vol_day_mult 3 → 1.89` | none | 0 / 1 |
| 2 | 2 (2 now caught) | `alert_points 60 → 50`, `dl_day_mult 2.4 → 1.5`, `dl_floor_mb 12 → 9.62` (halved), `fake_ticket_day 5 → 3.8`, `unlinked_30d 96.9 → 58.14`, `unlinked_day 20 → 12`, `vol_day_mult 1.89 → 1.73`, `vol_floor 60 → 36`, `watch_points 35 → 25` | `out_30d_mult`: false alarms over budget (2 > 1) | 1 / 1 |
| 3 to 6 | 0 | nothing missed; limits unchanged | | |

14 limits tightened in total. The defender stopped changing once it stopped missing.

### The learning loop over a run

```mermaid
flowchart LR
    A["Attacker plans<br/>(adapts to last verdicts)"] --> B["Defender judges<br/>(current limits)"]
    B --> C["Grader:<br/>records stolen"]
    C --> D{"Misses?"}
    D -->|"yes"| E["Tighten limits<br/>(bounded + false-alarm check)"]
    D -->|"no"| F["Keep limits"]
    E --> G["Page updates:<br/>tiles, charts, changelog"]
    F --> G
    C -->|"feedback: caught?, rules fired"| A
    G -.->|"next round"| A
```

---

## 9. Glossary

### Tunable limits (`backend/app/defender/policy.py`)

Lower = stricter. Floor = the strictest a value may ever get.

| Limit | Meaning | Default | Floor | Ceiling |
|---|---|---|---|---|
| `vol_day_mult` | Records/day limit = this × the account's busiest normal day | 3.0 | 1.5 | 5.0 |
| `vol_floor` | Records/day limit is never below this | 60 | 20 | 200 |
| `vol_7d_mult` | 7-day records limit = this × the account's busiest normal week | 2.0 | 1.2 | 4.0 |
| `unlinked_day` | Records/day with no loan, ticket or branch link | 20 | 5 | 60 |
| `unlinked_30d` | 30-day unexplained records (data-at-risk meter) | 150 | 25 | 400 |
| `fake_ticket_day` | Reads/day citing a ticket that does not exist | 5 | 1 | 20 |
| `ext_mb_day` | MB/day attached to outside mail | 2.0 | 0.5 | 20 |
| `dl_day_mult` | MB/day downloaded = this × the account's p95 day | 4.0 | 1.5 | 8.0 |
| `dl_floor_mb` | Download limit is never below this many MB/day | 20 | 5 | 100 |
| `out_30d_mult` | 30-day MB out = this × the account's normal month | 1.6 | 1.1 | 3.0 |
| `alert_points` | Risk points that raise an alert | 60 | 50 | 80 |
| `watch_points` | Risk points that send the case to the investigator | 35 | 25 | 45 |

### Other terms

| Term | Meaning |
|---|---|
| Account-day | One account on one day. 60 accounts × 30 days = 1,800 |
| AI wake-up | Tier 1 scoring one account-day because a Tier 0 rule fired |
| Grey zone | Risk at or above `watch_points` but below `alert_points` |
| Miss | Not caught, or caught after more than 100 records (`DEFENDER_MISS_BUDGET`) |
| Hold-out bank | A second synthetic bank (seed + 1000) of normal staff, used only to test for false alarms |
| Detection kind | `canary`, `attack_chain` (3+ stages), `rules+tier1`, or `investigator` |
| Pseudonymous account | `user-xxxxxx` ids. No real names anywhere |
| Baseline / pipeline | The first ZeroLeak detection pipeline. Daily batch, never learns |

### Useful settings (environment variables on laptop A)

| Variable | Default | Effect |
|---|---|---|
| `REDTEAM_API_KEY` | unset (API off) | Shared key the attacker must send |
| `DEFENDER_LLM` | `auto` | `auto` = use Ollama if it answers, `ollama`, or `off` (heuristics only) |
| `DEFENDER_MODEL` | `granite4` | Model for the investigator and tuner |
| `DEFENDER_LLM_TIMEOUT` | 60 s | Longest one LLM call may take |
| `DEFENDER_MAX_INVESTIGATIONS` | 2 | LLM investigator calls per round |
| `DEFENDER_MISS_BUDGET` | 100 | Records after which a late catch counts as a miss |
| `DEFENDER_FP_BUDGET` | 1 | Extra false-alarm accounts allowed above the defaults |
| `DEFENDER_WAKE_BUDGET_PCT` | 5 | Maximum AI wake-up share on the hold-out bank |

---

## 10. Honest claims and likely judge questions

**Say:**

- "Synthetic bank, 60 staff, 30 days. These numbers show the method works, not field results."
- "The attacker is offline and only for testing. Live monitoring never calls it."
- "The defender's LLM proposes. Code bounds and tests every change."
- "AI wakes on about 3% of account-days at default limits, about 6 to 7% after learning."
- "Detection time is the exact event time in the replayed logs."

**Don't say:**

- That the AI runs on under 2% of activity. The deck's 2% is a design target, not what we measure.
- That we catch everything. An insider reading only their own customers at their normal pace
  cannot be detected from metadata.
- That the defender LLM decides containment. It recommends. The rule-based responder only takes
  reversible steps. Humans do the rest.
- That IBM has nothing like this. QRadar UBA and Guardium exist. Our differences are
  need-to-know checked on every read, AI only on trigger, and a red-team loop that tunes limits
  under a false-alarm cap.

**Likely questions:**

- *"Isn't the defender just overfitting to that attacker?"* Limits are per-account ratios, not
  rules for one user. Every change is tested on a separate bank of normal staff the learner never
  saw, and limits have hard floors.
- *"Can the attacker LLM poison the defender?"* The defender never reads text from the attacker,
  only counts from the logs. The learner can only tighten.
- *"Why is round 2 sometimes worse?"* The attacker adapts too. Look at the trend over rounds;
  each round has only a few attacks.
- *"What does the LLM actually see?"* Investigator: role, risk, rule ids, counts. Tuner: current
  limits with bounds, and for each missed attack the value each limit would have needed. No
  names, no document text.
- *"Why local LLMs?"* Bank data never leaves the bank, and it runs on a laptop. In production the
  investigator would be IBM Granite on watsonx.ai.

---

*Reproduce the example runs (laptop A running with `REDTEAM_API_KEY` set):*

```bash
python -m app.redteam remote --server http://localhost:8000 --api-key <key> --backend heuristic --rounds 6 --defender pipeline --label "baseline"
python -m app.redteam remote --server http://localhost:8000 --api-key <key> --backend heuristic --rounds 6 --label "learning"
```
