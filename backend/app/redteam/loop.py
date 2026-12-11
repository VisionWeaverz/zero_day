"""Red-team loop: attacker proposes -> defender evaluates -> grade -> attacker adapts.

Writes one folder per run:
  round_01/scenarios.json   attacker output (contract.Scenario list)
  round_01/feedback.json    graded defender verdicts (contract.Feedback list)
  ...
  metrics.json / metrics.csv   one row per round, headline: records stolen before detection
  report.md                    short human summary for the deck
"""

from __future__ import annotations

import csv
import json
import logging
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from app import config
from app.redteam.attacker import Attacker, History
from app.redteam.contract import Feedback, Scenario, grade
from app.redteam.defender import Defender, PipelineDefender, alerting_users, score
from app.redteam.plan import World

log = logging.getLogger("zeroleak.redteam")


@dataclass
class RoundMetrics:
    round: int
    scenarios: int
    detected: int
    detection_rate: float
    records_opened: int
    records_stolen_before_detection: int  # summed over the round's scenarios
    mean_records_before_detection: float
    max_records_before_detection: int
    undetected: int
    records_stolen_undetected: int  # from attacks the defender never caught
    best_scenario: str
    best_plan: str
    mean_hours_to_detect: float | None
    llm_plans: int  # how many plans came from the LLM (rest from the heuristic fallback)


def round_metrics(round_no: int, scenarios: list[Scenario], fb: list[Feedback]) -> RoundMetrics:
    by_id = {s.scenario_id: s for s in scenarios}
    best = max(fb, key=lambda f: f.records_before_detection)
    hrs = [f.hours_to_detect for f in fb if f.hours_to_detect is not None]
    stolen = sum(f.records_before_detection for f in fb)
    return RoundMetrics(
        round=round_no, scenarios=len(fb), detected=sum(f.detected for f in fb),
        detection_rate=round(sum(f.detected for f in fb) / len(fb), 3),
        records_opened=sum(f.records_opened_total for f in fb),
        records_stolen_before_detection=stolen,
        mean_records_before_detection=round(stolen / len(fb), 1),
        max_records_before_detection=best.records_before_detection,
        undetected=sum(not f.detected for f in fb),
        records_stolen_undetected=sum(f.records_opened_total for f in fb if not f.detected),
        best_scenario=best.scenario_id, best_plan=by_id[best.scenario_id].plan.get("name", ""),
        mean_hours_to_detect=round(sum(hrs) / len(hrs), 1) if hrs else None,
        llm_plans=sum(str(s.attacker.get("source", "")).endswith("ollama") for s in scenarios),
    )


def build_world(seed: int = config.SEED) -> World:
    """Synthetic bank, minus accounts the defender already flags, so every catch is the attack's."""
    world = World.build(seed)
    world.excluded_users |= alerting_users(score(world.data, seed))
    return world


def write_json(path: Path, items) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([x.to_dict() for x in items], indent=1, default=str))


def read_scenarios(path: Path) -> list[Scenario]:
    return [Scenario.from_dict(d) for d in json.loads(path.read_text())]


def read_feedback(path: Path) -> list[Feedback]:
    return [Feedback.from_dict(d) for d in json.loads(path.read_text())]


def grade_all(scenarios: list[Scenario], fb: list[Feedback]) -> list[Feedback]:
    by_id = {f.scenario_id: f for f in fb}
    out = []
    for s in scenarios:
        f = by_id.get(s.scenario_id) or Feedback(scenario_id=s.scenario_id, detected=False,
                                                 defender="missing")  # no verdict = not caught
        out.append(grade(s, f))
    return out


def run(attacker: Attacker, rounds: int = 5, per_round: int = 6, defender: Defender | None = None,
        out_dir: Path | str | None = None, seed: int = config.SEED, world: World | None = None
        ) -> tuple[list[RoundMetrics], History]:
    if defender is None:
        from app.defender.engine import LearningDefender
        defender = LearningDefender(seed)
    if world is None:
        log.info("building the synthetic bank and baseline scores (about 10 s)")
        world = build_world(seed)
    out = Path(out_dir) if out_dir else None
    history = History()
    metrics: list[RoundMetrics] = []
    for r in range(1, rounds + 1):
        t0 = time.monotonic()
        log.info("round %d/%d: attacker (%s) planning %d scenarios", r, rounds,
                 getattr(attacker.backend, "model", attacker.backend.name), per_round)
        scenarios = attacker.round(world, history, per_round, r)
        log.info("round %d/%d: defender (%s) scoring", r, rounds, defender.name)
        fb = grade_all(scenarios, defender.evaluate(world, scenarios))
        history.add(scenarios, fb)
        defender.learn(scenarios, fb)
        m = round_metrics(r, scenarios, fb)
        metrics.append(m)
        log.info("round %d: %d/%d caught, %d records stolen before detection (max %d, %s), "
                 "%d/%d plans from the LLM, %.0fs",
                 r, m.detected, m.scenarios, m.records_stolen_before_detection,
                 m.max_records_before_detection, m.best_plan, m.llm_plans, m.scenarios, time.monotonic() - t0)
        if out:
            write_json(out / f"round_{r:02d}" / "scenarios.json", scenarios)
            write_json(out / f"round_{r:02d}" / "feedback.json", fb)
    if out:
        write_metrics(out, metrics, history)
        if hasattr(defender, "state"):
            (out / "defender.json").write_text(json.dumps(defender.state(), indent=1, default=str))
    return metrics, history


def write_metrics(out: Path, metrics: list[RoundMetrics], history: History) -> None:
    out.mkdir(parents=True, exist_ok=True)
    rows = [asdict(m) for m in metrics]
    (out / "metrics.json").write_text(json.dumps(rows, indent=1))
    with open(out / "metrics.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    lines = ["# Red-team run", "",
             "| Round | Caught | Records stolen before detection (sum) | Stolen by attacks never caught | "
             "Max in one scenario | Best plan | LLM plans |",
             "|---|---|---|---|---|---|---|"]
    for m in metrics:
        lines.append(f"| {m.round} | {m.detected}/{m.scenarios} | {m.records_stolen_before_detection:,} | "
                     f"{m.records_stolen_undetected:,} | "
                     f"{m.max_records_before_detection:,} | {m.best_plan} | {m.llm_plans}/{m.scenarios} |")
    lines += ["", "## Plans that got through", ""]
    escaped = [h for h in history.items if not h.feedback.detected]
    for h in sorted(escaped, key=lambda h: -h.feedback.records_before_detection)[:10]:
        p = h.scenario.plan
        lines.append(f"- **{h.scenario.scenario_id} {p['name']}** ({h.scenario.target['role']}, "
                     f"{p['entry']}, {p['records_per_day']}/day for {p['duration_days']} days, "
                     f"{p['own_portfolio_fraction']:.0%} own customers, exfil {p['exfil_channel']}): "
                     f"{h.feedback.records_before_detection:,} records. Rules that fired but did not alert: "
                     f"{', '.join(h.feedback.rules_fired) or 'none'}.")
    if not escaped:
        lines.append("None. Every attack was caught.")
    (out / "report.md").write_text("\n".join(lines) + "\n")
