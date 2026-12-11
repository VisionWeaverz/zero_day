# Jury demo: attacker LLM vs learning defender

About 6 to 8 minutes on stage. Two laptops: one is the **bank** (ZeroLeak + defender), the
other is the **attacker** (an LLM that plans data theft). The jury watches the dashboard's
**Red team** page: records stolen go down as the defender learns from what it missed.

Everything is synthetic: 60 made-up staff, 3,005 made-up customers, 30 days of logs. No real
bank data, nothing leaves the bank laptop except attack plans and verdicts.

```
 Laptop B: ATTACKER                              Laptop A: BANK (main project)
 Ollama + granite4                               ZeroLeak backend + dashboard
 attacker console (python -m app.redteam ui)
   or python -m app.redteam remote  ── plans ──▶ /redteam API → learning defender
                               ◀── verdicts ──   (Tier 0 rules → Tier 1 ML → Tier 2 LLM)
                                                 Red team page on the projector
```

## The attacker console (laptop B)

One command on laptop B opens a web page where you choose and launch attacks and watch them
unfold live. No Node or npm needed: it is served by the same Python backend code.

```bash
cd backend && source .venv/bin/activate
python -m app.redteam ui --open          # http://localhost:8800
# optional: pre-fill the form
export REDTEAM_SERVER=http://10.42.0.15:8000 REDTEAM_API_KEY=<key>
```

![Attacker console after a 3-round run](img/attacker-console.png)

On the page (left column, top to bottom):

1. **Target bank server**: laptop A's address and the shared key, then *Test connection*. It
   shows the defender's name and the bank's size.
2. **Attacker brain**: *AI attacker* (Ollama, pick the model), *Rule-based attacker* (no LLM),
   or *Replay a recorded run* (the backup: re-sends the exact plans of an earlier AI run).
3. **Opening attacks**: tick ready-made attacks for round 1 (stolen login at night, slow drip
   insider, fake tickets, service account at night, office-hours takeover, read-only insider),
   or *Design your own attack* with the same knobs the LLM uses. Tick none and the attacker
   chooses from round 1. From round 2 the attacker always adapts to what got caught.
4. **Run**: rounds, attacks per round, defender (*ZeroLeak (learning)* or *Fixed rules
   (baseline)*), a run name, then **Launch attack**. **Stop** ends the run at the next step.

The right side starts with **What is happening now**, a 7-step bar that lights up the current
step: *Study results* (what got caught last round), *Thinking*, *Write plan*, *Check plan*,
*Send plans*, *Judge* (on the bank: events checked, ML wake-ups, LLM reviews, filled in with the
real numbers when the round lands) and *Learn* (limits the defender tightened). Each attack card
shows **Thinking…** with a timer and what the attacker is doing: reading the bank summary,
looking at earlier attempts, waiting for the model to start, writing, checking the plan. Each
round opens with **What the attacker learned so far** (what was caught and which rules gave it
away). On a laptop CPU the wait for the model is the long part, so this is what the jury sees.

![Attacker thinking](img/attacker-console-thinking.png)

Then, live: the LLM writing each plan (its raw output scrolling in a dark box),
the plan as plain chips (account, way in, days, hours, records a day, how data leaves), then the
bank's verdict per attack: **Caught by ZeroLeak**, **Caught too late** (flagged only after every
record was taken, typical of the fixed-rules baseline, which acts at the end of the day) or **Got through**, the day and time it was
caught, records taken before that out of records opened, the rules that gave it away, and a
step-by-step timeline with a green line "ZeroLeak stopped the attack here" (later steps struck
out). Tiles and a per-round chart add it all up. Reloading the page keeps the run.

Only plans and verdicts cross the network: the console asks the bank for a compact step summary
(counts and fixed labels, no customer ids or raw events). The console listens on this laptop
only; add `--host 0.0.0.0` to open it from another device. The run also appears on laptop A's
Red team page, and every round is saved under `backend/runs/remote/<run_id>/` as with the CLI.

---

## 1. The day before (do all of it, it is the backup plan too)

**Both laptops**

- [ ] `git clone https://github.com/VisionWeaverz/zero_day && cd zero_day` (branch with this file)
- [ ] `cd backend && python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
- [ ] Phone hotspot charged. Campus Wi-Fi often blocks laptop-to-laptop traffic.

**Laptop A, the bank**

- [ ] `cd frontend && npm install` (once)
- [ ] Optional, for the defender's LLM: `ollama pull granite4`. If Ollama is not running the
      defender uses its heuristics automatically and the page says "heuristic".
- [ ] Pick a key: `python -c "import secrets; print(secrets.token_urlsafe(16))"`, write it on paper.
- [ ] Open the firewall: `sudo firewall-cmd --add-port=8000/tcp` (Fedora) or `sudo ufw allow 8000/tcp`.

**Laptop B, the attacker**

- [ ] `ollama pull granite4`, then `cd backend && python -m app.redteam check`.
      It times one plan and estimates a round. If one plan takes over a minute, use
      `ollama pull granite4:micro-h` and add `--model granite4:micro-h` below (or pick it in the
      console's model list).
- [ ] `python -m app.redteam ui --open`, fill in laptop A's address and key, *Test connection*.

**Dress rehearsal (records the backup runs)**, with both laptops on the hotspot:

```bash
# Laptop A
cd backend && export REDTEAM_API_KEY=<key>
uvicorn app.main:app --host 0.0.0.0 --port 8000
# second terminal
cd frontend && npm run dev            # dashboard: http://localhost:5173/redteam
hostname -I                           # note the IP, e.g. 10.42.0.15

# Laptop B
cd backend && export REDTEAM_API_KEY=<key>
python -m app.redteam remote --server http://10.42.0.15:8000 --rounds 4 --per-round 3 \
    --defender pipeline --label "rehearsal: LLM vs old pipeline"
python -m app.redteam remote --server http://10.42.0.15:8000 --rounds 4 --per-round 3 \
    --label "rehearsal: LLM vs learning defender"
```

Or do both rehearsal runs from the attacker console: same settings, defender *Fixed rules
(baseline)* for the first, *ZeroLeak (learning)* for the second.

- [ ] Each run is saved on laptop B in `backend/runs/remote/<run_id>/`. **Copy both folders to a
      USB stick and to laptop A.** These are the recorded LLM attacks for the backup plan.
- [ ] Write down the real numbers from the page (records stolen per round, LLM calls, limits
      tightened). Say those on stage, not the example numbers below.
- [ ] Note how long a round took. If a round is over 2 minutes, use `--per-round 2` on stage or
      go straight to the replay (section 4).
- [ ] Screenshot the Red team page of both runs (last resort backup).

---

## 2. Just before you go on

1. Both laptops on the hotspot. Laptop A: start the backend and `npm run dev` as above.
   Restart the backend so the page starts empty (runs live only in memory).
2. Projector shows `http://localhost:5173/redteam` on laptop A. It refreshes every 5 seconds.
3. Laptop B: run `curl http://<A-ip>:8000/health`. It must answer. If not, see section 4.
4. Laptop B: attacker console open (`python -m app.redteam ui --open`), connection tested, on a
   second screen if you have one (the jury likes seeing the LLM think). Zoom the browser to 125%.

---

## 3. On stage: script

**Step 1. The problem (30 s, Overview page).**
> "Bank of Baroda's 2026 incident started from one employee's mailbox. A stolen login looks
> exactly like the employee. ZeroLeak watches metadata only: who opened which kind of record,
> when, from where, and whether a ticket explains it."

**Step 2. Efficient AI (30 s, still Overview or Red team page tiles).**
> "Cheap rules check every event. The machine-learning model wakes only for accounts that
> crossed a limit, and the LLM only for the few grey-zone cases. The 'AI wake-ups' tile shows
> how rarely that happens."

Be exact: the tile shows the share of account-days where Tier 1 woke up. It is about 3% at the
default limits and rises to about 6-7% after learning in our test runs. The deck's 2% is a
design target, not this measurement.

**Step 3. Show the attacker (1 min, laptop B).**
> "To test ourselves we built a second LLM, an attacker, on a separate laptop. It is IBM
> Granite 4 running locally in Ollama. It does not see our code or limits. It only sees what a
> real attacker could learn: the bank's size and roles, and after each round which of its
> attacks were caught and which rules gave it away."

Start it from the attacker console (laptop B): *AI attacker*, tick one opening attack (e.g.
*Stolen login, one loud night*) so round 1 is fast and easy to explain, 4 rounds, 3 attacks per
round, run name "live", **Launch attack**. Terminal alternative:

```bash
python -m app.redteam remote --server http://<A-ip>:8000 --rounds 4 --per-round 3 --label "live"
```

While the first plan is being written, point at the dark box:
> "This is the attacker LLM writing its plan right now. Then the bank judges it. Here: caught on
> day 1 at 00:41, after 0 of 1,300 records. The green line is where ZeroLeak stopped it."

> "The LLM never writes logs itself. It picks values for 14 bounded knobs: which role to
> impersonate, how many records a day, office hours or night, how much from the employee's own
> customers, email or download. A compiler turns that into log events."

**Step 4. Round 1 lands (1 min, projector).** Point at the tiles and the first point on the chart.
> "Round 1: caught X of 3. Each detection is at the exact event, not at the end of the day.
> Look at 'What the defender learned': it missed (or caught late) this one, so it proposed
> tighter limits."

**Step 5. The defender learns (1-2 min, as rounds 2-4 arrive).**
Point at "What the defender learned" and "Limits now vs defaults".
> "After each round the defender's own LLM reads a structured summary of the attacks it missed
> (numbers only, no text from the attacker) and proposes new limits. The code does not trust
> it: every change is bounded, can tighten at most 40% per round, can never loosen, and is
> tested against a separate bank of normal employees. If it would raise false alarms on
> innocent staff it is halved or dropped. You can see the dropped ones here, with the reason."

Then the chart:
> "Records stolen before detection, per round. The attacker keeps adapting, and the number
> still goes down because the defender closes the gaps it finds."

**Step 6. The baseline (30 s, run selector at the top).** Switch to the rehearsal run "vs old
pipeline".
> "Same attacker against our first version, which never learns: the attacker keeps getting
> richer. Against the learning defender it is pushed into smaller and smaller thefts."

**Step 7. Close (30 s).**
> "Two LLMs, one attacking and one defending, both local, both with code-enforced limits. The
> AI runs only when the rules say something is wrong."

### Example numbers (heuristic attacker, 6 attacks per round, our test machine)

These come from the built-in no-LLM attacker, so they are reproducible. LLM runs will differ.

| Round | Old pipeline (never learns): records stolen | Learning defender: records stolen | Caught (learning) |
|---|---|---|---|
| 1 | 2,818 | 255 | 6/6 |
| 2 | 1,240 | 273 | 4/6 |
| 3 | 2,223 | 122 | 6/6 |
| 4 | 2,633 | 115 | 6/6 |
| 5 | 3,369 | 106 | 6/6 |
| 6 | 3,404 | 120 | 6/6 |

The learning defender tightened 14 limits over rounds 1-2, kept false alarms on the hold-out
staff within budget (0-1 accounts), and changed nothing in rounds 3-6 because nothing was missed.
Rounds take 1-6 seconds on the bank laptop plus the LLM's time.

Reproduce in about a minute with no Ollama on either side (laptop A running as above):

```bash
python -m app.redteam remote --server http://localhost:8000 --backend heuristic --rounds 6 --defender pipeline --label "baseline"
python -m app.redteam remote --server http://localhost:8000 --backend heuristic --rounds 6 --label "learning"
```

---

## 4. When something breaks

| Problem | What to do | What to say |
|---|---|---|
| Laptop B cannot reach A | Both on the phone hotspot; check `--host 0.0.0.0` and the firewall. Still nothing: **one-laptop mode** below | "Campus Wi-Fi isolates laptops, so we'll run both sides on one machine." |
| Ollama on B is slow | `--per-round 2`, or Ctrl-C and replay the rehearsal (next row) | "On a CPU each plan takes a while, so here is the run we recorded yesterday." |
| Ollama on B is down | The attacker fills in with its heuristic and labels each plan `heuristic-fallback` (the "Plans by the attacker LLM" tile shows it). Or replay | Say it is the heuristic attacker. Don't call it the LLM. |
| Show the recorded LLM run, from the console | Attacker console: *Replay a recorded run*, pick the rehearsal run, **Launch attack**. | Same words as the row below. |
| Show the recorded LLM run | On B (or A): `python -m app.redteam remote --server http://<A-ip>:8000 --replay runs/remote/<run_id> --label "recorded LLM attack"` | "These are the exact plans the LLM wrote yesterday. The defender is judging them live right now." That is true: only the attacker side is recorded. |
| Defender LLM on A is down or slow | Nothing to do. `DEFENDER_LLM=auto` falls back to heuristics, the page shows "heuristic". To force it: `export DEFENDER_LLM=off` before starting the backend | "The defender runs fine without its LLM. The rules and the false-alarm check do the safety work." |
| Backend crashed | Restart uvicorn, then replay | |
| Nothing works | Screenshots from the rehearsal, plus `python -m app.redteam run --backend heuristic --rounds 5` (offline, prints a table in the terminal) | |

**One-laptop mode** (laptop A only): start the backend and dashboard as above, then in a third
terminal `python -m app.redteam remote --server http://localhost:8000 --rounds 4 --per-round 3`
(with Ollama on A), or `--replay <folder>` with the rehearsal run, or `--backend heuristic`.

---

## 5. Keep the claims honest

Say:
- "Synthetic bank, 60 staff, 30 days. These numbers show the method works, not field results."
- "The attacker is offline and only for testing. Live monitoring never calls it."
- "The defender's LLM proposes; code bounds and tests every change."
- "Detection time is the exact event time in the replayed logs."

Don't say:
- That the AI runs on under 2% of activity (we measure about 3% at defaults, 6-7% after
  learning).
- That we catch everything. An insider reading only their own customers at their normal pace
  is not detectable from metadata, and we don't claim it.
- That the defender LLM decides containment. It recommends; the rule-based responder does only
  reversible steps; humans do the rest.
- That IBM has nothing like this. QRadar UBA and Guardium exist. Our difference is need-to-know
  per read, AI only on trigger, and a red-team loop that tunes limits under a false-alarm cap.

## 6. Likely jury questions

- **"Isn't the defender just overfitting to that attacker?"** Limits are per-account ratios, not
  rules for one user. Every change is tested on a separate bank of normal staff the learner
  never saw, and limits have hard floors.
- **"What stops the attacker LLM from poisoning the defender?"** The defender never reads text
  from the attacker, only counts from the logs. The learner can only tighten. Loosening happens
  only when the false-alarm check rejects a change.
- **"Why is round 2 sometimes worse?"** The attacker adapts too. The trend over rounds is what
  matters; each round has only a few attacks.
- **"Why local LLMs?"** Bank data never leaves the bank, and it runs on a laptop. In production
  the investigator would be IBM Granite on watsonx.ai, as in the deck.
- **"What does the LLM see?"** Investigator: role, risk score, rule ids, counts (e.g. "records
  today vs usual busiest day"). Tuner: current limits with bounds, and per missed attack the
  value each limit would have needed. No names, no document text.
