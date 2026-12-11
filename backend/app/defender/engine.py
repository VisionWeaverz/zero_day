"""ZeroLeak's learning defender: rules first, AI on trigger, learns from the attacks it missed.

Per round (``evaluate``):
  Tier 0  streaming rules on every event of every account (no AI).
  Tier 1  Isolation Forest wakes only for account-days where a Tier 0 rule fired.
  Tier 2  the LLM investigator (Ollama, e.g. IBM Granite 4) sees only grey-zone cases: risk at or
          above ``watch_points`` but below ``alert_points``. It reads structured fields only (counts,
          rule ids, scores), never free text, and answers escalate / monitor plus a recommended
          action from a fixed list. Clear alerts skip it: the rules already agree, so no LLM time.
          At most ``DEFENDER_MAX_INVESTIGATIONS`` LLM calls per round; the rest use the heuristic.
  Responder  rule-based. Picks the reversible action from the risk level.

Between rounds (``learn``):
  1. Misses = attacks not caught, or caught after more than ``MISS_BUDGET`` records.
  2. For each miss, a structured summary: for every limit, the value that would have fired by the
     time the attacker had ``MISS_BUDGET`` records. No event text, no attacker labels.
  3. The LLM tuner proposes up to 4 limit changes (one call). Heuristic proposer if it fails.
  4. Code validates: known settings only, hard bounds, at most 40% tighter per round, never looser.
  5. False-positive check on a SEPARATE synthetic bank of normal staff the learner never saw.
     A change that adds false alarms over budget is halved, then dropped.
  6. The accepted policy is used from the next round on. Every change is logged for the dashboard.
"""

from __future__ import annotations

import logging
import os
from datetime import date, datetime, time
from typing import Any

import numpy as np

from app import config
from app.defender.detector import RULES, Detector, Verdict
from app.defender.llm import ERRORS, DefenderLLM
from app.defender.policy import BOUNDS, DEFAULT, DESCRIPTIONS, MAX_STEP, Policy, validate_changes
from app.redteam.contract import Feedback, Scenario
from app.synth import generate, pseudonym

log = logging.getLogger("zeroleak.defender")

MISS_BUDGET = int(os.getenv("DEFENDER_MISS_BUDGET", "100"))  # records; more than this is a miss
FP_BUDGET = int(os.getenv("DEFENDER_FP_BUDGET", "1"))  # false-alarm accounts allowed above the defaults
# AI on demand: limits may not wake Tier 1 on more than this share of normal account-days.
WAKE_BUDGET_PCT = float(os.getenv("DEFENDER_WAKE_BUDGET_PCT", "5"))
MAX_INVESTIGATIONS = int(os.getenv("DEFENDER_MAX_INVESTIGATIONS", "2"))  # LLM calls per round
HOLDOUT_SEED_OFFSET = 1000

ACTIONS = ["recheck_mfa", "freeze_downloads", "end_session", "none"]

INVESTIGATOR_PROMPT = """You are the Tier 2 investigator in ZeroLeak, a bank's insider-threat system.
You get ONE case as structured fields (counts, rule ids, scores; no names, no document text).
The rules put it in the grey zone: suspicious, but below the automatic alert line.
Decide: "escalate" (raise an alert now) or "monitor". Pick one reversible action:
recheck_mfa, freeze_downloads, end_session, or none. Name up to 3 rule ids that drove the decision.
Escalate when the signals form a story of theft (collection plus staging/exfiltration, or reads
the account cannot explain plus data leaving). Monitor a lone oddity. Answer with JSON only."""

TUNER_PROMPT = """You tune detection limits for ZeroLeak, a bank's insider-threat system, after a
red-team round. You see the current limits (with hard bounds) and, for each attack the defender
MISSED, the value each limit would need to have fired in time ("needed"). Lower = stricter.
Propose at most 4 changes that would catch the most misses. Prefer limits that several misses
share. Stricter limits cause false alarms on normal staff: code will test every change on normal
users and drop changes that cause false alarms, and caps each change at 40% per round.
Answer with JSON only: {"changes": [{"param": ..., "value": ..., "why": "<= 12 words"}]}."""


def _investigator_schema() -> dict:
    return {"type": "object", "required": ["verdict", "action", "reasons"], "properties": {
        "verdict": {"enum": ["escalate", "monitor"]},
        "action": {"enum": ACTIONS},
        "reasons": {"type": "array", "maxItems": 3, "items": {"enum": list(RULES)}}}}


def _tuner_schema() -> dict:
    return {"type": "object", "required": ["changes"], "properties": {"changes": {
        "type": "array", "maxItems": 4, "items": {
            "type": "object", "required": ["param", "value", "why"], "properties": {
                "param": {"enum": list(BOUNDS)}, "value": {"type": "number"},
                "why": {"type": "string", "maxLength": 80}}}}}}


def responder_action(risk: float) -> str:
    """Rule-based responder: reversible actions only. Irreversible ones stay with humans."""
    return "end_session" if risk >= 85 else "freeze_downloads" if risk >= 60 else "recheck_mfa"


class LearningDefender:
    name = "zeroleak-learning-defender"

    def __init__(self, seed: int = config.SEED, llm: DefenderLLM | None = None,
                 holdout_seed: int | None = None):
        self.seed = seed
        self.holdout_seed = holdout_seed if holdout_seed is not None else seed + HOLDOUT_SEED_OFFSET
        self.llm = llm or DefenderLLM()
        self._det: Detector | None = None
        self._det_key: int | None = None
        self._holdout: Detector | None = None
        self._fp_cache: dict[tuple, tuple[int, int, list[str]]] = {}
        self.start_run()

    # ----------------------------------------------------------------- run state
    def start_run(self) -> None:
        """Fresh policy for a new red-team run, so every demo starts from the same defaults."""
        self.policy = DEFAULT.copy()
        self.changelog: list[dict[str, Any]] = []
        self.cases: list[dict[str, Any]] = []
        self.last_stats: dict[str, Any] = {}
        self.last_report: dict[str, Any] = {}
        self._pending: dict[str, Verdict] = {}
        self.llm.calls = self.llm.failures = 0
        self.llm.seconds = 0.0
        self.llm.check()

    def state(self) -> dict[str, Any]:
        return {"name": self.name, "llm": self.llm.label, "policy": self.policy.to_dict(),
                "defaults": DEFAULT.to_dict(), "bounds": BOUNDS, "descriptions": DESCRIPTIONS,
                "max_step": MAX_STEP, "changelog": self.changelog, "cases": self.cases[-30:]}

    def _detector(self, world) -> Detector:
        if self._det is None or self._det_key != id(world.data):
            log.info("defender: building baselines and Tier 1 models")
            self._det = Detector(world.data, set(world.data.scenarios.values()), seed=self.seed)
            self._det_key = id(world.data)
            self._fp_cache.clear()
        return self._det

    def _holdout_det(self) -> Detector:
        if self._holdout is None:
            log.info("defender: building the hold-out bank for false-positive checks (seed %d)", self.holdout_seed)
            data = generate(seed=self.holdout_seed)
            self._holdout = Detector(data, set(data.scenarios.values()), seed=self.seed)
        return self._holdout

    # ----------------------------------------------------------------- false positives
    def false_alarms(self, det: Detector, p: Policy) -> tuple[int, int, list[str]]:
        """(accounts that would alert, Tier 1 wake-ups, alerting ids) over normal staff only."""
        key = (id(det), tuple(p.to_dict().values()))
        if key not in self._fp_cache:
            alerts, wakes = [], 0
            for u in det.normal_users:
                v = det.judge(det.account(u), p, det.judge_from)  # out-of-sample days only
                wakes += len(v.wake_idx)
                if v.alert_i is not None:
                    alerts.append(u)
            self._fp_cache[key] = (len(alerts), wakes, alerts)
        return self._fp_cache[key]

    @staticmethod
    def _holdout_days(det: Detector) -> int:
        """Account-days judged out of sample in a false-alarm check."""
        return len(det.normal_users) * ((det.data.end - det.judge_from.date()).days + 1)

    # ----------------------------------------------------------------- evaluate
    def evaluate(self, world, scenarios: list[Scenario]) -> list[Feedback]:
        det = self._detector(world)
        p = self.policy
        targets = {s.target["user_id"] for s in scenarios}
        fp_n, _, fp_ids = self.false_alarms(det, p)
        base_wakes = 0
        for u in det.normal_users:
            if u not in targets:
                base_wakes += len(det.judge(det.account(u), p).wake_idx)

        verdicts: dict[str, Verdict] = {}
        out: dict[str, Feedback] = {}
        grey: list[tuple[Scenario, Verdict]] = []
        for s in scenarios:
            since = datetime.combine(date.fromisoformat(s.window["start"]), time())
            v = det.judge(det.account(s.target["user_id"], s.events), p, since)
            verdicts[s.scenario_id] = v
            fb = Feedback(scenario_id=s.scenario_id, detected=False, defender=self.name, round=s.round,
                          score=round(v.max_risk, 1), rules_fired=v.rules_before(None),
                          stages=sorted({RULES[r].stage for r in v.first}),
                          top_reasons=self._reasons(v))
            if v.alert_i is not None:
                fb.detected, fb.detected_at = True, v.ts(v.alert_i)
                fired = v.rules_before(v.alert_i)
                fb.detection_kind = ("canary" if "canary" in fired else
                                     "attack_chain" if len({RULES[r].stage for r in fired}) >= 3 else "rules+tier1")
                self._case(s, v, v.alert_i, "alert", responder_action(v.max_risk), "rules", [])
            elif v.watch_i is not None:
                grey.append((s, v))
            out[s.scenario_id] = fb

        # Tier 2: grey-zone cases only, riskiest first, a few LLM calls per round at most.
        llm_calls = attempts = 0
        for s, v in sorted(grey, key=lambda x: -x[1].max_risk):
            use_llm = self.llm.available and attempts < MAX_INVESTIGATIONS
            attempts += use_llm
            verdict, action, reasons, source = self._investigate(v, s.target, use_llm, s.round)
            llm_calls += source.startswith("ollama")
            if verdict == "escalate":
                fb = out[s.scenario_id]
                fb.detected, fb.detected_at, fb.detection_kind = True, v.ts(v.watch_i), "investigator"
            self._case(s, v, v.watch_i, verdict, action, source, reasons)

        account_days = int(len(det.emp) * ((world.data.end - world.data.start).days + 1))
        target_wakes = sum(len(v.wake_idx) for v in verdicts.values())
        wakes = base_wakes + target_wakes
        self._pending = verdicts
        self.last_stats = {
            "events": int(len(det.base_events) + sum(len(s.events) for s in scenarios)),
            "account_days": account_days, "ai_wakeups": int(wakes),
            "ai_wakeup_pct": round(100 * wakes / max(account_days, 1), 2),
            "investigations": len(grey), "llm_investigations": llm_calls,
            "false_alarm_accounts": fp_n, "llm": self.llm.label,
        }
        return [out[s.scenario_id] for s in scenarios]

    @staticmethod
    def _reasons(v: Verdict) -> list[str]:
        return sorted(v.first, key=lambda r: -RULES[r].points)[:3]

    def _case_fields(self, v: Verdict, target: dict) -> dict[str, Any]:
        """Structured evidence only. This is all the investigator ever sees."""
        c, b = v.acc.c, v.acc.base
        i = v.watch_i if v.watch_i is not None else len(v.acc.ts) - 1
        rules = v.rules_before(i)
        return {
            "role": target.get("role"), "account_kind": target.get("account_kind"),
            "risk": round(dict(v.risk_at).get(i, v.max_risk), 1), "alert_line": self.policy.alert_points,
            "rules_fired": [{"id": r, "title": RULES[r].title, "stage": RULES[r].stage} for r in rules],
            "tier1_ml_score": round(max(v.ml.values(), default=0.0), 1),
            "records_today_vs_usual_busiest": [int(c["day_reads"][i]), round(b.p95_day_reads, 1)],
            "unexplained_records_30d": int(c["r30_unl"][i]),
            "fake_ticket_reads_today": int(c["day_fake"][i]),
            "mb_out_30d_vs_normal_month": [round(float(c["r30_out_mb"][i]), 1), round(b.out_30d_mb, 1)],
        }

    def _investigate(self, v: Verdict, target: dict, use_llm: bool, round_no: int
                     ) -> tuple[str, str, list[str], str]:
        case = self._case_fields(v, target)
        fired = {r["id"] for r in case["rules_fired"]}
        if use_llm:
            import json
            try:
                ans = self.llm.ask(INVESTIGATOR_PROMPT, json.dumps(case, separators=(",", ":")),
                                   _investigator_schema(), max_tokens=80, seed=round_no)
                verdict = ans.get("verdict") if ans.get("verdict") in ("escalate", "monitor") else None
                action = ans.get("action") if ans.get("action") in ACTIONS else "none"
                reasons = [r for r in ans.get("reasons", []) if r in fired][:3]
                if verdict:
                    return verdict, action, reasons, f"ollama:{self.llm.model}"
            except ERRORS as exc:
                log.warning("investigator LLM failed (%s); heuristic verdict", exc)
        stages = {RULES[r].stage for r in fired}
        story = ("collection" in stages and stages & {"staging", "exfiltration"}) or len(fired) >= 3 \
            or case["tier1_ml_score"] >= 70
        verdict = "escalate" if story else "monitor"
        action = responder_action(case["risk"] + 25) if story else "recheck_mfa"
        return verdict, action, sorted(fired, key=lambda r: -RULES[r].points)[:3], "heuristic"

    def _case(self, s: Scenario, v: Verdict, i: int, verdict: str, action: str, source: str,
              reasons: list[str]) -> None:
        self.cases.append({"round": s.round, "scenario_id": s.scenario_id,
                           "account": s.target.get("name") or pseudonym(s.target["user_id"]), "role": s.target.get("role"),
                           "at": v.ts(i), "risk": round(dict(v.risk_at).get(i, v.max_risk), 1),
                           "verdict": verdict, "action": action, "by": source,
                           "rules": reasons or v.rules_before(i)})

    # ----------------------------------------------------------------- learn
    def learn(self, scenarios: list[Scenario], feedback: list[Feedback]) -> None:
        fb = {f.scenario_id: f for f in feedback}
        misses = [(s, fb[s.scenario_id]) for s in scenarios if s.scenario_id in fb and
                  (not fb[s.scenario_id].detected or fb[s.scenario_id].records_before_detection > MISS_BUDGET)]
        round_no = scenarios[0].round if scenarios else 0
        entry: dict[str, Any] = {"round": round_no, "misses": len(misses), "source": None,
                                 "proposals": [], "accepted": [], "rejected": []}
        if not misses:
            entry["note"] = "nothing missed; limits unchanged"
            self._finish(entry)
            return
        det = self._det
        summaries = [self._miss_summary(det, s, f) for s, f in misses]
        raw, source = None, "heuristic"
        if self.llm.available:
            raw = self._llm_proposals(summaries, round_no)
            source = f"ollama:{self.llm.model}" if raw is not None else "heuristic (LLM failed)"
        changes, log_ = validate_changes(self.policy, raw if raw is not None else [])
        if not changes:  # LLM off, failed, or proposed nothing usable
            if raw is not None:
                entry["rejected"] += [x for x in log_ if x["status"] == "rejected"]
                source = "heuristic (LLM proposal unusable)"
            changes, log_ = validate_changes(self.policy, self._heuristic_proposals(summaries))
        entry["source"] = source
        entry["proposals"] = [x for x in log_ if x["status"] == "proposed"]
        entry["rejected"] += [x for x in log_ if x["status"] == "rejected"]

        # False-alarm and AI-cost check on the hold-out bank, one change at a time. The budget is
        # fixed against the DEFAULT limits, so it cannot creep up round after round.
        hold = self._holdout_det()
        limit = self.false_alarms(hold, DEFAULT)[0] + FP_BUDGET
        new = self.policy.copy()
        for name, value in sorted(changes.items(), key=lambda kv: kv[0]):
            old = getattr(new, name)
            for attempt, v in enumerate((value, round(old - (old - value) / 2, 2))):
                trial = new.copy(**{name: v})
                fp, wakes, _ = self.false_alarms(hold, trial)
                wake_pct = 100 * wakes / max(self._holdout_days(hold), 1)
                if fp <= limit and wake_pct <= WAKE_BUDGET_PCT:
                    new = trial
                    entry["accepted"].append({"param": name, "old": old, "new": v, "fp_after": fp,
                                              "note": "halved to pass the false-alarm check" if attempt else None})
                    break
            else:
                why = (f"false alarms on normal staff over budget ({fp} > {limit})" if fp > limit else
                       f"would wake the AI on {wake_pct:.1f}% of normal account-days (budget {WAKE_BUDGET_PCT:g}%)")
                entry["rejected"].append({"param": name, "status": "rejected", "asked": value, "reason": why})
        self.policy = new
        fp, wakes, _ = self.false_alarms(hold, new)
        entry["fp_holdout"] = fp
        entry["fp_budget"] = limit
        entry["wake_pct_holdout"] = round(100 * wakes / max(self._holdout_days(hold), 1), 2)
        entry["fp_live"] = self.false_alarms(det, new)[0]
        # In-sample check: would the new limits have caught this round's misses in time?
        caught = 0
        for s, _ in misses:
            since = datetime.combine(date.fromisoformat(s.window["start"]), time())
            v = det.judge(det.account(s.target["user_id"], s.events), new, since)
            caught += v.alert_i is not None and self._stolen_before(s, v.ts(v.alert_i)) <= MISS_BUDGET
        entry["misses_now_caught"] = caught
        self._finish(entry)

    def _finish(self, entry: dict[str, Any]) -> None:
        entry["policy"] = self.policy.to_dict()
        self.changelog.append(entry)
        self.last_report = {"learning": entry, "cases": [c for c in self.cases if c["round"] == entry["round"]]}
        self.last_stats["policy_changes"] = len(entry.get("accepted", []))
        self.last_stats["llm_calls_total"] = self.llm.calls
        log.info("defender learned after round %s: %d misses, %d changes (%s)", entry["round"],
                 entry["misses"], len(entry.get("accepted", [])), entry.get("source"))

    @staticmethod
    def _stolen_before(s: Scenario, cut: str) -> int:
        return sum(int(e.get("records") or 1) for e in s.events
                   if e["event_type"] == "record_access" and e["ts"] < cut)

    def _miss_summary(self, det: Detector, s: Scenario, f: Feedback) -> dict[str, Any]:
        """For each limit, the value it would need to fire before the attacker had MISS_BUDGET records."""
        acc = det.account(s.target["user_id"], s.events)
        reads = sorted(e["ts"] for e in s.events if e["event_type"] == "record_access")
        cut = reads[min(MISS_BUDGET, len(reads)) - 1] if reads else s.window["end"] + "T23:59:59"
        lo = int(np.searchsorted(acc.ts, np.datetime64(datetime.combine(date.fromisoformat(s.window["start"]), time()))))
        hi = int(np.searchsorted(acc.ts, np.datetime64(cut), side="right"))
        hi = max(hi, lo + 1)
        c, b = acc.c, acc.base

        def peak(k: str) -> float:
            return float(np.max(c[k][lo:hi]))

        needed = {
            "vol_day_mult": peak("day_reads") / max(b.p95_day_reads, 1),
            "vol_floor": peak("day_reads"),
            "vol_7d_mult": peak("r7_reads") / max(b.max_7d_reads, 1),
            "unlinked_day": peak("day_unl"),
            "unlinked_30d": peak("r30_unl"),
            "fake_ticket_day": peak("day_fake"),
            "ext_mb_day": peak("day_ext_mb"),
            "dl_day_mult": peak("day_dl_mb") / max(b.p95_day_dl_mb, 0.1),
            "dl_floor_mb": peak("day_dl_mb"),
            "out_30d_mult": peak("r30_out_mb") / max(b.out_30d_mb, 0.1),
            "alert_points": f.score or 0.0,
            "watch_points": f.score or 0.0,
        }
        cur = self.policy.to_dict()
        useful = {k: round(v, 2) for k, v in needed.items()
                  if 0 < v < cur[k] and v >= BOUNDS[k][0] * 0.5}
        return {"scenario": s.scenario_id, "role": s.target.get("role"),
                "records_before_detection": f.records_before_detection, "caught": f.detected,
                "rules_fired": f.rules_fired, "risk_reached": f.score, "needed": useful}

    def _heuristic_proposals(self, summaries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """For each limit any miss needs tightened, aim just under the loosest value that catches
        one more miss; bounds, step cap and the FP check do the rest."""
        out = []
        for k in BOUNDS:
            vals = sorted((sm["needed"][k] for sm in summaries if k in sm["needed"]), reverse=True)
            if not vals:
                continue
            # Highest needed value first = smallest change that catches at least one miss.
            target = vals[min(len(vals) - 1, len(vals) // 2)] * 0.95
            out.append({"param": k, "value": target, "why": f"catches {len(vals)} missed attack(s) sooner"})
        return out

    def _llm_proposals(self, summaries: list[dict[str, Any]], round_no: int) -> list[dict] | None:
        import json
        pol = {k: {"value": v, "bounds": BOUNDS[k], "means": DESCRIPTIONS[k]}
               for k, v in self.policy.to_dict().items()}
        msg = {"limits": pol, "missed_attacks": [
            {"role": sm["role"], "records_stolen": sm["records_before_detection"], "caught_late": sm["caught"],
             "rules_fired": sm["rules_fired"], "needed": sm["needed"]} for sm in summaries[:6]]}
        try:
            ans = self.llm.ask(TUNER_PROMPT, json.dumps(msg, separators=(",", ":")), _tuner_schema(),
                               max_tokens=260, seed=round_no)
            ch = ans.get("changes")
            return ch if isinstance(ch, list) else None
        except ERRORS as exc:
            log.warning("tuner LLM failed (%s); heuristic proposals", exc)
            return None
