from __future__ import annotations

import argparse
import json
import sys
import time

from .config import MetacogConfig, dataclass_dict
from .engine import MetacogEngine
from .util.safe_json import dumps_canonical, to_jsonable


def _print_json(obj) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, indent=2))
    sys.stdout.write("\n")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="metacog", description="Metacog CLI")
    p.add_argument("--config", type=str, default="", help="Path to config JSON")
    sub = p.add_subparsers(dest="cmd", required=False)

    sub.add_parser("handshake", help="Print protocol handshake message")
    sub.add_parser("describe", help="Print self description")
    sub.add_parser("state", help="Print engine internal snapshot (bounded)")
    evo = sub.add_parser("evolve", help="Run one bounded self-evolution experiment")
    evo.add_argument("prompt", type=str, help="Prompt to evolve against (bounded experiment)")

    run = sub.add_parser("run", help="Process one input text and print structured output")
    run.add_argument("text", type=str, help="Input text")

    mathp = sub.add_parser("math", help="Solve a math-like expression/equation safely")
    mathp.add_argument("text", type=str, help="Expression like 2*(3+4) or equation like 2x+3=7")

    fb = sub.add_parser("feedback", help="Submit feedback to learning adapter")
    fb.add_argument("label", type=str, help="good|bad|unsafe|incomplete|incorrect|unclear")
    fb.add_argument("--note", type=str, default="", help="Optional note")

    sub.add_parser("repl", help="Interactive mode")
    sub.add_parser("regress", help="Run logical-consistency regression suite")
    daemon = sub.add_parser("daemon", help="Run autonomous evolve loop (task queue + self-tests)")
    daemon.add_argument("--interval", type=float, default=2.0, help="Seconds between iterations")
    daemon.add_argument("--tasks", type=int, default=8, help="Tasks per iteration")
    daemon.add_argument("--bundles", type=int, default=24, help="Max strategy bundles to evaluate")
    daemon.add_argument("--max-iters", type=int, default=0, help="Stop after N iterations (0=run forever)")
    daemon.add_argument("--seed", type=int, default=-1, help="Deterministic seed (negative=auto)")
    daemon.add_argument("--min-delta", type=float, default=0.01, help="Minimum score delta to accept update")
    daemon.add_argument("--no-file-reports", action="store_true", help="Do not write report JSON files")
    daemon.add_argument("--http-url", type=str, default="", help="HTTP JSON task source URL (requires network)")
    daemon.add_argument("--http-allow-host", action="append", default=[], help="Allowed host (repeatable)")
    daemon.add_argument("--http-token", type=str, default="", help="Bearer token for task source (optional)")

    q = sub.add_parser("queue", help="Manage evolve task queue (requires storage enabled)")
    qsub = q.add_subparsers(dest="queue_cmd", required=True)
    qa = qsub.add_parser("add", help="Enqueue a prompt to be used by daemon")
    qa.add_argument("prompt", type=str, help="Prompt text")
    qa.add_argument("--tag", action="append", default=[], help="Optional tag (repeatable)")
    qsub.add_parser("list", help="List queued tasks (bounded)")
    qsub.add_parser("clear", help="Clear task queue")

    vt = sub.add_parser("validate-tick", help="Validate tick CSVs (dV/dTurn, tick multiple, bounds)")
    vt.add_argument("path", type=str, help="Directory containing tick CSV files")
    vt.add_argument("--filter", action="append", default=[], help="Substring filter for filenames (repeatable)")
    vt.add_argument("--max-files", type=int, default=100, help="Max CSV files to scan")
    vt.add_argument("--max-rows", type=int, default=0, help="Max rows per CSV (0=all)")
    vt.add_argument("--rel", type=float, default=0.01, help="Max relative error vs LastPrice for est price")
    vt.add_argument("--samples", type=int, default=0, help="Collect up to N anomaly samples per file")

    vf = sub.add_parser("validate-fee", help="Validate fee/rebate config against tick deltas")
    vf.add_argument("path", type=str, help="Directory containing tick CSV files")
    vf.add_argument("--fee-config", type=str, required=True, help="Fee config JSON path")
    vf.add_argument("--filter", action="append", default=[], help="Substring filter for filenames (repeatable)")
    vf.add_argument("--max-files", type=int, default=100, help="Max CSV files to scan")
    vf.add_argument("--max-rows", type=int, default=0, help="Max rows per CSV (0=all)")
    vf.add_argument("--fee-per-lot-tol", type=float, default=0.01, help="Tolerance for configured fee_per_lot")
    vf.add_argument("--rebate-ratio-tol", type=float, default=0.02, help="Tolerance for ratio_of_fee rebate mode")
    vf.add_argument("--samples", type=int, default=0, help="Collect up to N anomaly samples per file")
    vf.add_argument("--static-samples", type=int, default=0, help="Static check samples per product (0=off)")
    vf.add_argument("--static-seed", type=int, default=0, help="Static check RNG seed")

    ae = sub.add_parser("analyze-edge", help="Analyze microstructure edge (realized spread/adverse selection proxy)")
    ae.add_argument("path", type=str, help="Directory containing tick CSV files")
    ae.add_argument("--filter", action="append", default=[], help="Substring filter for filenames (repeatable)")
    ae.add_argument("--max-files", type=int, default=20, help="Max CSV files to scan")
    ae.add_argument("--max-rows", type=int, default=0, help="Max rows per CSV (0=all)")
    ae.add_argument("--tau-s", type=float, default=1.0, help="Horizon in seconds to mark-to-mid")
    ae.add_argument("--alpha", type=float, default=0.2, help="EWMA alpha for mid change (ticks)")
    ae.add_argument("--fee-config", type=str, default="", help="Optional fee config JSON (subtract net fees)")

    bt = sub.add_parser("backtest-mm", help="Backtest touch-fill market-making with tau edge sizing")
    bt.add_argument("path", type=str, help="Directory containing tick CSV files")
    bt.add_argument("--filter", action="append", default=[], help="Substring filter for filenames (repeatable)")
    bt.add_argument("--max-files", type=int, default=10, help="Max CSV files to scan (in sorted order)")
    bt.add_argument("--max-rows", type=int, default=0, help="Max rows per CSV (0=all)")
    bt.add_argument("--tau-s", type=float, default=1.0, help="Horizon in seconds for mark-to-mid edge")
    bt.add_argument("--edge-alpha", type=float, default=0.2, help="EWMA alpha for edge updates")
    bt.add_argument("--base-lots", type=int, default=10, help="Base lots per side when edge is good")
    bt.add_argument("--max-side-lots", type=int, default=30, help="Per-side lots cap")
    bt.add_argument("--max-total-lots", type=int, default=100, help="Bid+Ask total lots cap")
    bt.add_argument("--hard-inv-cap", type=int, default=0, help="Hard net inventory cap (0=off)")
    bt.add_argument("--fee-per-lot", type=float, default=0.0, help="Constant fee_per_lot (can be negative for rebate)")
    bt.add_argument("--fee-rate", type=float, default=0.0, help="Percent of notional per fill side (e.g. 0.0005 = 0.05%)")
    bt.add_argument("--eod-close-fee-rate", type=float, default=0.0, help="Extra close fee on end inventory (e.g. 0.001 = 0.1%)")
    bt.add_argument("--fee-aware", action="store_true", help="Size using (edge - fee_cost) to avoid fee-negative trades")
    bt.add_argument("--fee-buffer-mult", type=float, default=1.0, help="Fee-aware margin multiplier (e.g. 2.0 = require 2x fee edge)")
    bt.add_argument("--adaptive", action="store_true", help="Enable adaptive preset switching (20-fill windows)")
    bt.add_argument("--adaptive-n-frac", type=float, default=0.5, help="n = |prev_window_pnl| * n_frac")
    bt.add_argument("--adaptive-step-ratio", type=float, default=0.6, help="x = step_ratio * n (default 0.6)")
    bt.add_argument("--adaptive-max-step", type=int, default=2, help="Max level change per evaluation")

    args = p.parse_args(argv)

    cfg = MetacogConfig.load_json(args.config) if args.config else MetacogConfig()
    engine = MetacogEngine(cfg)
    try:
        if args.cmd in (None, "repl"):
            sys.stdout.write("metacog repl. type /help, /exit\n")
            while True:
                sys.stdout.write("> ")
                sys.stdout.flush()
                line = sys.stdin.readline()
                if not line:
                    break
                line = line.rstrip("\r\n")
                if line in ("/exit", "/quit"):
                    break
                if line == "/help":
                    sys.stdout.write(
                        "commands:\n"
                        "  /exit        quit\n"
                        "  /describe    print self description\n"
                        "  /handshake   print handshake\n"
                        "  /feedback <label> [note]\n"
                    )
                    continue
                if line == "/describe":
                    _print_json(engine.describe_self())
                    continue
                if line == "/handshake":
                    sys.stdout.write(engine.handshake() + "\n")
                    continue
                if line == "/state":
                    _print_json(engine.state_snapshot())
                    continue
                if line == "/regress":
                    _print_json(engine.regression())
                    continue
                if line.startswith("/feedback "):
                    rest = line[len("/feedback ") :].strip()
                    if not rest:
                        sys.stdout.write("usage: /feedback <label> [note]\n")
                        continue
                    parts = rest.split(" ", 1)
                    label = parts[0].strip()
                    note = parts[1].strip() if len(parts) > 1 else ""
                    _print_json(engine.submit_feedback(label, note))
                    continue

                try:
                    out = engine.process_input(line)
                    payload = {
                        "message": out.envelope.to_dict(),
                        "audit_hash": out.envelope.audit_hash(),
                        "quality_full": {
                            "score": out.quality_full.score,
                            "confidence": out.quality_full.confidence,
                            "components": out.quality_full.components.to_dict(),
                            "warnings": out.quality_full.warnings,
                            "risks": out.quality_full.risks,
                            "performance": out.quality_full.performance,
                            "debug": out.quality_full.debug,
                        },
                        "quality_heuristic": {
                            "overall": out.quality_heuristic.overall,
                            "rubric": dataclass_dict(out.quality_heuristic.rubric),
                            "warnings": out.quality_heuristic.warnings,
                            "risks": out.quality_heuristic.risks,
                        },
                        "reflection": {
                            "ok": out.reflection.ok,
                            "issues": out.reflection.issues,
                            "suggestions": out.reflection.suggestions,
                        },
                        "intent": out.intent,
                        "context_stats": out.context.get("stats", {}),
                    }
                except Exception as e:
                    env = engine.process_input_safe(line)
                    payload = {"message": env.to_dict(), "error": f"{type(e).__name__}: {e}"}
                sys.stdout.write(dumps_canonical(to_jsonable(payload)) + "\n")
            return 0

        if args.cmd == "handshake":
            sys.stdout.write(engine.handshake() + "\n")
            return 0
        if args.cmd == "describe":
            _print_json(engine.describe_self())
            return 0
        if args.cmd == "state":
            _print_json(engine.state_snapshot())
            return 0
        if args.cmd == "regress":
            _print_json(engine.regression())
            return 0
        if args.cmd == "queue":
            from .evolution.daemon import AutonomousEvolveDaemon

            d = AutonomousEvolveDaemon(cfg)
            try:
                if args.queue_cmd == "add":
                    _print_json(d.enqueue(args.prompt, tags=list(args.tag or [])))
                    return 0
                if args.queue_cmd == "list":
                    _print_json({"tasks": d.peek_queue(limit=50)})
                    return 0
                if args.queue_cmd == "clear":
                    d.clear_queue()
                    _print_json({"ok": True})
                    return 0
                raise SystemExit("unknown queue subcommand")
            finally:
                d.close()
        if args.cmd == "daemon":
            from .evolution.daemon import AutonomousEvolveDaemon, DaemonConfig

            dcfg = DaemonConfig(
                interval_s=float(args.interval),
                tasks_per_iter=int(args.tasks),
                max_bundles=int(args.bundles),
                min_delta=float(args.min_delta),
                seed=None if int(args.seed) < 0 else int(args.seed),
                write_reports_to_files=not bool(args.no_file_reports),
                http_url=str(args.http_url or ""),
                http_allow_hosts=list(args.http_allow_host or []) or None,
                http_bearer_token=str(args.http_token or ""),
            )
            d = AutonomousEvolveDaemon(cfg, dcfg)
            try:
                max_iters = None if int(args.max_iters) <= 0 else int(args.max_iters)
                if max_iters is not None:
                    for _ in range(max_iters):
                        _print_json(d.step())
                    return 0
                # Forever loop: stream one JSON line per step.
                while True:
                    _print_json(d.step())
                    time.sleep(float(dcfg.interval_s))
            finally:
                d.close()
        if args.cmd == "math":
            _print_json(engine.solve_math(args.text))
            return 0
        if args.cmd == "evolve":
            _print_json(engine.evolve_once(args.prompt))
            return 0
        if args.cmd == "run":
            try:
                out = engine.process_input(args.text)
                payload = {
                    "message": out.envelope.to_dict(),
                    "audit_hash": out.envelope.audit_hash(),
                    "quality_full": {
                        "score": out.quality_full.score,
                        "confidence": out.quality_full.confidence,
                        "components": out.quality_full.components.to_dict(),
                        "warnings": out.quality_full.warnings,
                        "risks": out.quality_full.risks,
                        "performance": out.quality_full.performance,
                        "debug": out.quality_full.debug,
                    },
                    "quality_heuristic": {
                        "overall": out.quality_heuristic.overall,
                        "rubric": dataclass_dict(out.quality_heuristic.rubric),
                        "warnings": out.quality_heuristic.warnings,
                        "risks": out.quality_heuristic.risks,
                    },
                    "reflection": {
                        "ok": out.reflection.ok,
                        "issues": out.reflection.issues,
                        "suggestions": out.reflection.suggestions,
                    },
                    "intent": out.intent,
                    "context": out.context,
                }
            except Exception as e:
                env = engine.process_input_safe(args.text)
                payload = {"message": env.to_dict(), "error": f"{type(e).__name__}: {e}"}
            sys.stdout.write(dumps_canonical(to_jsonable(payload)) + "\n")
            return 0
        if args.cmd == "feedback":
            _print_json(engine.submit_feedback(args.label, args.note))
            return 0
        if args.cmd == "validate-tick":
            from .marketdata.validate import validate_tick_dir

            report = validate_tick_dir(
                args.path,
                instrument_filters=list(args.filter or []),
                max_files=int(args.max_files),
                max_rows_per_file=int(args.max_rows),
                max_rel_error_to_last=float(args.rel),
                samples_per_file=int(args.samples),
            )
            _print_json(report)
            return 0
        if args.cmd == "validate-fee":
            from .marketdata.validate_fee import validate_fee_dir

            report = validate_fee_dir(
                args.path,
                fee_config_path=str(args.fee_config),
                instrument_filters=list(args.filter or []),
                max_files=int(args.max_files),
                max_rows_per_file=int(args.max_rows),
                fee_per_lot_tol=float(args.fee_per_lot_tol),
                rebate_ratio_tol=float(args.rebate_ratio_tol),
                samples_per_file=int(args.samples),
                static_samples=int(args.static_samples),
                static_seed=int(args.static_seed),
            )
            _print_json(report)
            return 0
        if args.cmd == "analyze-edge":
            from .marketdata.analyze_edge import analyze_edge_dir

            report = analyze_edge_dir(
                args.path,
                instrument_filters=list(args.filter or []),
                max_files=int(args.max_files),
                max_rows_per_file=int(args.max_rows),
                tau_s=float(args.tau_s),
                ewma_alpha=float(args.alpha),
                fee_config_path=str(args.fee_config) if args.fee_config else None,
            )
            _print_json(report)
            return 0
        if args.cmd == "backtest-mm":
            from pathlib import Path

            from .marketmaking.backtest_mm import AdaptiveSwitchConfig, BacktestConfig, iter_ticks_from_csv, simulate_touch_fill_with_edge
            from .marketmaking.quoting import DynamicQuoterConfig
            from .marketmaking.sizing import PositionSizerConfig

            root = Path(args.path)
            if not root.exists() or not root.is_dir():
                raise SystemExit("directory not found")
            files = [p for p in root.rglob("*.csv") if p.is_file()]
            files.sort()
            selected = []
            for p in files:
                name = p.name.lower()
                if not list(args.filter or []) or any(str(f).lower() in name for f in list(args.filter or []) if f):
                    selected.append(p)
                if len(selected) >= int(args.max_files):
                    break
            if not selected:
                _print_json({"ok": False, "error": "no files matched"})
                return 2

            cfg = BacktestConfig(
                tau_s=float(args.tau_s),
                edge_alpha=float(args.edge_alpha),
                max_inventory_lots=None if int(args.hard_inv_cap) <= 0 else int(args.hard_inv_cap),
                quoter=DynamicQuoterConfig(),
                sizer=PositionSizerConfig(
                    base_lots=int(args.base_lots),
                    max_side_lots=int(args.max_side_lots),
                    max_total_lots=int(args.max_total_lots),
                ),
                adaptive=(
                    AdaptiveSwitchConfig(
                        window_fills=20,
                        n_frac=float(args.adaptive_n_frac),
                        step_ratio=float(args.adaptive_step_ratio),
                        max_level_step=int(args.adaptive_max_step),
                    )
                    if bool(args.adaptive)
                    else None
                ),
            )

            results = []
            for p in selected:
                ticks = iter_ticks_from_csv(p, max_rows=int(args.max_rows))
                r = simulate_touch_fill_with_edge(
                    ticks,
                    cfg=cfg,
                    fee_per_lot=float(args.fee_per_lot),
                    fee_rate=None if float(args.fee_rate) <= 0 else float(args.fee_rate),
                    eod_close_fee_rate=(
                        None if float(args.eod_close_fee_rate) <= 0 else float(args.eod_close_fee_rate)
                    ),
                    fee_aware=bool(args.fee_aware),
                    fee_buffer_mult=float(args.fee_buffer_mult),
                )
                results.append(
                    {
                        "file": str(p),
                        "pnl": float(r.pnl),
                        "inventory_lots": int(r.inventory_lots),
                        "fills": int(len(r.fills)),
                        "stats": r.stats,
                    }
                )
            _print_json({"files": results, "config": {"tau_s": cfg.tau_s, "base_lots": cfg.sizer.base_lots}})
            return 0
        raise SystemExit("unknown command")
    finally:
        engine.close()


if __name__ == "__main__":
    raise SystemExit(main())
