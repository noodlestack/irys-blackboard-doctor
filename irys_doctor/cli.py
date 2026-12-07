from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .analyzer import audit_blackboard, audit_blackboard_file
from .repair import repair_blackboard


def run_benchmark(examples_dir: Path) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    for bb_path in sorted(examples_dir.rglob("blackboard_iter_12_final.json")):
        task_name = bb_path.parent.parent.name
        with bb_path.open("r", encoding="utf-8") as fh:
            raw = json.load(fh)
        before = audit_blackboard(raw, file_path=str(bb_path))
        repaired, repair_summary = repair_blackboard(raw)
        after = audit_blackboard(repaired, file_path=f"{bb_path} (repaired)")
        results.append(
            {
                "task": task_name,
                "task_verb": before.task_verb,
                "entries": before.total_entries,
                "signals": before.total_signals,
                "signals_per_entry": before.signals_per_entry,
                "strategy_density_pct": before.strategy_density_pct,
                "cross_ref_before_pct": before.cross_ref_density_pct,
                "cross_ref_after_pct": after.cross_ref_density_pct,
                "supports_edges_added": repair_summary.supports_edges_added,
                "contradicts_edges_added": repair_summary.contradicts_edges_added,
                "ledger_records_protected": repair_summary.ledger_records_extracted,
                "negative_records_protected": repair_summary.negative_records_protected,
                "array_records_protected": repair_summary.array_records_protected,
                "truncated_risk_entries": before.truncated_risk_entries,
                "convergence_verdict": repair_summary.convergence_verdict,
                "risk_flags": before.risk_flags,
            }
        )

    total_entries = sum(r["entries"] for r in results)
    total_linked_after = sum(
        round(r["entries"] * r["cross_ref_after_pct"] / 100) for r in results
    )
    return {
        "tasks_evaluated": len(results),
        "total_entries_audited": total_entries,
        "total_supports_edges_added": sum(r["supports_edges_added"] for r in results),
        "total_contradicts_edges_added": sum(r["contradicts_edges_added"] for r in results),
        "total_ledger_records_protected": sum(r["ledger_records_protected"] for r in results),
        "total_negative_records_protected": sum(r["negative_records_protected"] for r in results),
        "total_array_records_protected": sum(r["array_records_protected"] for r in results),
        "estimated_linked_entries_after": total_linked_after,
        "tasks": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="irys-doctor",
        description="Audit and repair Irys Stateful Swarms blackboard JSON snapshots.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_audit = sub.add_parser("audit", help="Audit a single blackboard JSON file.")
    p_audit.add_argument("path", type=Path)

    p_repair = sub.add_parser("repair", help="Repair a blackboard JSON file and emit summary.")
    p_repair.add_argument("path", type=Path)
    p_repair.add_argument("--out", type=Path, required=True)

    p_bench = sub.add_parser("benchmark", help="Audit and repair all example blackboards in a directory.")
    p_bench.add_argument("examples_dir", type=Path)
    p_bench.add_argument("--out", type=Path)

    args = parser.parse_args(argv)

    if args.cmd == "audit":
        report = audit_blackboard_file(args.path)
        print(json.dumps(report.to_dict(), indent=2))
        return 0

    if args.cmd == "repair":
        with args.path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        repaired, summary = repair_blackboard(data)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("w", encoding="utf-8") as fh:
            json.dump(repaired, fh, indent=2)
        print(json.dumps(summary.to_dict(), indent=2))
        return 0

    if args.cmd == "benchmark":
        report = run_benchmark(args.examples_dir)
        rendered = json.dumps(report, indent=2)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(rendered, encoding="utf-8")
        print(rendered)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
