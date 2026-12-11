"""Red-team CLI. Run from backend/:

  python -m app.redteam check                       is Ollama up, is the model pulled?
  python -m app.redteam run --rounds 5 --per-round 6 --out runs/redteam
  python -m app.redteam run --backend heuristic     no LLM needed
  python -m app.redteam remote --server http://192.168.1.20:8000 --api-key KEY   attacker on this laptop
  python -m app.redteam ui                          attacker console (web UI) on http://localhost:8800
  python -m app.redteam attack --dir runs/x --round 2    write round_02/scenarios.json only
  python -m app.redteam grade  --dir runs/x --round 2    built-in defender -> round_02/feedback.json
  python -m app.redteam schema --out ../docs/redteam     dump the JSON Schemas of the contract

`attack` + an external defender writing feedback.json + `attack` again is the file-based loop
for a defender that lives in another process (see docs/redteam-contract.md).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from app import config


def _attacker(atk, a):
    opts = {}
    if a.timeout:
        opts.update(plan_timeout=a.timeout, timeout=max(a.timeout, atk.OLLAMA_TIMEOUT))
    if a.history is not None:
        opts["history_k"] = a.history
    return atk.make_attacker(a.backend, a.model, seed=a.seed, strict=a.strict, **opts)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.redteam")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, out_flag="--out"):
        p.add_argument("--backend", default="ollama", choices=["ollama", "heuristic"])
        p.add_argument("--model", default=None, help="Ollama model (default $OLLAMA_MODEL or granite4)")
        p.add_argument("--seed", type=int, default=config.SEED, help="synthetic bank seed")
        p.add_argument("--per-round", type=int, default=6)
        p.add_argument("--timeout", type=float, default=None,
                       help="seconds one LLM plan may take (default $OLLAMA_PLAN_TIMEOUT or 900)")
        p.add_argument("--history", type=int, default=None,
                       help="earlier attempts shown to the LLM (default $OLLAMA_HISTORY or 4)")
        p.add_argument("--strict", action="store_true",
                       help="stop if Ollama fails instead of filling in with heuristic plans")

    p = sub.add_parser("run", help="full loop on this machine (defender: learning by default)")
    common(p)
    p.add_argument("--defender", default="learning", choices=["learning", "pipeline"],
                   help="learning = ZeroLeak's learning defender; pipeline = fixed framework baseline")
    p.add_argument("--rounds", type=int, default=5)
    p.add_argument("--out", default="runs/redteam")

    p = sub.add_parser("remote", help="attacker here, defender on the ZeroLeak server over the network")
    common(p)
    p.add_argument("--server", required=True, help="e.g. http://192.168.1.20:8000")
    p.add_argument("--api-key", default=os.getenv("REDTEAM_API_KEY", ""),
                   help="shared key (default $REDTEAM_API_KEY)")
    p.add_argument("--rounds", type=int, default=5)
    p.add_argument("--label", default="")
    p.add_argument("--out", default="runs/remote", help="local copy of each round's results")
    p.add_argument("--defender", default="learning", choices=["learning", "pipeline"],
                   help="which defender the server should use for this run")
    p.add_argument("--replay", default=None,
                   help="re-send the plans of a recorded run (runs/remote/<run_id>), no LLM needed")

    p = sub.add_parser("ui", help="attacker console: pick and launch attacks, watch them live in the browser")
    p.add_argument("--host", default="127.0.0.1", help="127.0.0.1 = this laptop only (default)")
    p.add_argument("--port", type=int, default=8800)
    p.add_argument("--open", action="store_true", help="open the browser")

    p = sub.add_parser("attack", help="write one round of scenarios using earlier feedback in --dir")
    common(p)
    p.add_argument("--dir", required=True)
    p.add_argument("--round", type=int, required=True)

    p = sub.add_parser("grade", help="score a round with the built-in defender, or grade external feedback")
    p.add_argument("--dir", required=True)
    p.add_argument("--round", type=int, required=True)
    p.add_argument("--seed", type=int, default=config.SEED)
    p.add_argument("--external", action="store_true",
                   help="feedback.json already written by another defender: only fill the metrics")

    p = sub.add_parser("check", help="check Ollama and time one plan")
    p.add_argument("--model", default=None)
    p.add_argument("--no-generate", action="store_true", help="only check the server and model")
    sub.add_parser("schema", help="write JSON Schemas").add_argument("--out", default="../docs/redteam")

    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")

    from app.redteam import attacker as atk, loop
    from app.redteam.contract import FEEDBACK_SCHEMA, SCENARIO_SCHEMA
    from app.redteam.defender import PipelineDefender
    from app.redteam.plan import plan_schema

    if a.cmd == "check":
        b = atk.OllamaBackend(model=a.model or atk.OLLAMA_MODEL)
        try:
            models = b.ping()
        except Exception as exc:  # noqa: BLE001
            print(f"Ollama not reachable at {b.url}: {exc}\nStart it with `ollama serve`.")
            return 1
        ok = any(m == b.model or m.split(":")[0] == b.model for m in models)
        print(f"Ollama up at {b.url}. Models: {', '.join(models) or 'none'}")
        if not ok:
            print(f"Model {b.model} missing: run `ollama pull {b.model}`")
            return 1
        print("Model ready.")
        if a.no_generate:
            return 0
        import time
        print("Timing one attack plan (the first call also loads the model)...")
        world = loop.build_world(config.SEED)
        t0 = time.monotonic()
        try:
            plan = b.propose_one(world, atk.History(), 1, 0, 1, [])
        except Exception as exc:  # noqa: BLE001
            print(f"Generation failed: {exc}")
            return 1
        secs = time.monotonic() - t0
        print(f"OK in {secs:.0f}s: {plan.name} ({plan.target_role}, {plan.entry}, {plan.records_per_day}/day)")
        print(f"A round of 6 plans will take about {secs * 6 / 60:.0f} min plus ~7 s of scoring."
              + (" Consider a smaller model (see docs/redteam-contract.md) or --per-round 3." if secs > 60 else ""))
        return 0

    if a.cmd == "schema":
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        for name, s in {"scenario": SCENARIO_SCHEMA, "feedback": FEEDBACK_SCHEMA,
                        "attack-plan": plan_schema()}.items():
            (out / f"{name}.schema.json").write_text(json.dumps(s, indent=2) + "\n")
        print(f"wrote schemas to {out}")
        return 0

    if a.cmd == "ui":
        from app.redteam.console import serve
        serve(a.host, a.port, a.open)
        return 0

    if a.cmd == "remote":
        from app.redteam.remote import Server, run_remote
        if not a.api_key:
            print("Pass --api-key or set REDTEAM_API_KEY (the same key the server was started with).")
            return 2
        try:
            run_remote(_attacker(atk, a) if not a.replay else atk.make_attacker("heuristic"),
                       Server(a.server, a.api_key), rounds=a.rounds, per_round=a.per_round, label=a.label,
                       out_dir=a.out, defender=a.defender, replay=a.replay)
        except RuntimeError as exc:
            print(exc)
            return 1
        return 0

    if a.cmd == "run":
        dfn = PipelineDefender(a.seed) if a.defender == "pipeline" else None  # None = learning
        metrics, _ = loop.run(_attacker(atk, a), rounds=a.rounds, defender=dfn,
                              per_round=a.per_round, out_dir=a.out, seed=a.seed)
        print((Path(a.out) / "report.md").read_text())
        return 0

    d = Path(a.dir)
    rdir = d / f"round_{a.round:02d}"
    if a.cmd == "attack":
        world = loop.build_world(a.seed)
        history = atk.History()
        for r in range(1, a.round):
            prev = d / f"round_{r:02d}"
            if (prev / "feedback.json").exists():
                sc = loop.read_scenarios(prev / "scenarios.json")
                history.add(sc, loop.grade_all(sc, loop.read_feedback(prev / "feedback.json")))
        scenarios = _attacker(atk, a).round(world, history, a.per_round, a.round)
        loop.write_json(rdir / "scenarios.json", scenarios)
        print(f"wrote {len(scenarios)} scenarios to {rdir / 'scenarios.json'}")
        return 0

    if a.cmd == "grade":
        scenarios = loop.read_scenarios(rdir / "scenarios.json")
        if a.external:
            fb = loop.read_feedback(rdir / "feedback.json")
        else:
            fb = PipelineDefender(a.seed).evaluate(loop.build_world(a.seed), scenarios)
        fb = loop.grade_all(scenarios, fb)
        loop.write_json(rdir / "feedback.json", fb)
        m = loop.round_metrics(a.round, scenarios, fb)
        print(json.dumps(m.__dict__, indent=1))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
