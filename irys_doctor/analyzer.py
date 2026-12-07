from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

# Matches signed numbers, currencies, percentages, basis points, and ratios
NUMERIC_PATTERN = re.compile(
    r"(?<!\w)(?:[-−]\s*)?(?:\$\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:million|billion|thousand|M|B|K))?|\d[\d,]*(?:\.\d+)?\s*(?:%|bps|basis points|x|days|months|years|business days))",
    re.IGNORECASE,
)
NEGATIVE_PATTERN = re.compile(
    r"(?:(?<!\w)-\s*\$?\d[\d,]*(?:\.\d+)?|\(\s*\$?\d[\d,]*(?:\.\d+)?%?\s*\)|negative\s+\d)",
    re.IGNORECASE,
)
ARRAY_PATTERN = re.compile(
    r"(?:\b\d+(?:\.\d+)?%\s*(?:,|/|->|to)\s*\d+(?:\.\d+)?%|\[\s*-?\d+(?:\.\d+)?(?:\s*,\s*-?\d+(?:\.\d+)?)+\s*\])"
)

TASK_VERBS = ("compare", "identify", "extract", "draft", "analyze")


@dataclass
class BlackboardAudit:
    file_path: str
    task_verb: str
    iteration: int
    total_entries: int
    total_signals: int
    entry_type_counts: dict[str, int]
    strategy_density_pct: float
    signals_per_entry: float
    signal_status_counts: dict[str, int]
    signal_resolution_rate_pct: float
    entries_with_cross_refs: int
    cross_ref_density_pct: float
    truncated_risk_entries: int
    numeric_entries_count: int
    negative_value_entries: int
    multi_value_array_entries: int
    low_confidence_entries: int
    total_tokens_used: int
    token_budget: int
    budget_utilization_pct: float
    risk_flags: list[str]
    steering_recommendation: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def detect_task_verb(task_instruction: str) -> str:
    lower = task_instruction.strip().lower()
    first_words = lower.split()[:8]
    for verb in TASK_VERBS:
        if verb in first_words:
            return verb
    for verb in TASK_VERBS:
        if re.search(rf"\b{verb}\b", lower):
            return verb
    return "general"


def _normalize_list(obj: Any) -> list[dict[str, Any]]:
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    if isinstance(obj, dict):
        return [v for v in obj.values() if isinstance(v, dict)]
    return []


def audit_blackboard(data: dict[str, Any], file_path: str = "<memory>") -> BlackboardAudit:
    task_instruction = str(data.get("task_instruction", ""))
    task_verb = detect_task_verb(task_instruction)
    iteration = int(data.get("iteration", 0))
    entries = _normalize_list(data.get("entries", []))
    signals = _normalize_list(data.get("signals", []))

    type_counts = Counter(str(e.get("type", "unknown")) for e in entries)
    signal_counts = Counter(str(s.get("status", "unknown")) for s in signals)

    total_entries = len(entries)
    total_signals = len(signals)
    strategy_count = type_counts.get("strategy", 0)
    strategy_density = round((strategy_count / total_entries) * 100, 2) if total_entries else 0.0
    signals_per_entry = round(total_signals / total_entries, 4) if total_entries else 0.0

    addressed = signal_counts.get("addressed", 0) + signal_counts.get("resolved", 0)
    sig_res_rate = round((addressed / total_signals) * 100, 2) if total_signals else 0.0

    cross_refs = 0
    trunc_risk = 0
    numeric_count = 0
    neg_count = 0
    array_count = 0
    low_conf = 0

    for entry in entries:
        content = str(entry.get("content", ""))
        has_ref = bool(
            entry.get("supports")
            or entry.get("contradicts")
            or entry.get("supersedes")
            or entry.get("supports_entries")
            or entry.get("contradicts_entries")
        )
        if has_ref:
            cross_refs += 1
        if len(content) > 400:
            trunc_risk += 1
        if NUMERIC_PATTERN.search(content):
            numeric_count += 1
        if NEGATIVE_PATTERN.search(content):
            neg_count += 1
        if ARRAY_PATTERN.search(content):
            array_count += 1
        conf = entry.get("confidence", 1.0)
        try:
            if float(conf) < 0.4:
                low_conf += 1
        except (TypeError, ValueError):
            pass

    cross_ref_density = round((cross_refs / total_entries) * 100, 2) if total_entries else 0.0
    tokens_used = int(data.get("total_tokens_used", 0) or 0)
    token_budget = int(data.get("token_budget", 3_000_000) or 3_000_000)
    budget_util = round((tokens_used / token_budget) * 100, 2) if token_budget else 0.0

    risk_flags: list[str] = []
    if strategy_density < 8.0:
        risk_flags.append(
            f"LOW_STRATEGY_DENSITY ({strategy_density}% < 8.0% pass threshold; FAILURE_ANALYSIS §31)"
        )
    if cross_ref_density == 0.0 and total_entries > 0:
        risk_flags.append(
            f"EMPTY_CROSS_REFERENCE_GRAPH (0/{total_entries} linked entries; FAILURE_ANALYSIS §47/§136)"
        )
    if signals_per_entry > 0.55:
        risk_flags.append(
            f"SIGNAL_DIVERGENCE ({signals_per_entry} signals/entry > 0.55 failure threshold; FAILURE_ANALYSIS §78)"
        )
    if trunc_risk > 0:
        risk_flags.append(
            f"TRUNCATION_EXPOSURE ({trunc_risk} entries > 400 chars vulnerable to lossy curation; FAILURE_ANALYSIS §41)"
        )
    if neg_count > 0 or array_count > 0:
        risk_flags.append(
            f"NUMERIC_SIGN_OR_ARRAY_RISK ({neg_count} negative-value, {array_count} multi-value entries; FAILURE_ANALYSIS §178)"
        )
    if task_verb in {"identify", "compare", "extract"}:
        risk_flags.append(
            f"NON_DRAFT_VERB_RISK (verb='{task_verb}'; requires verb-specific checklist & cross-doc steering; FAILURE_ANALYSIS §37/§69)"
        )

    steering_map = {
        "compare": "Force side-by-side clause alignment across all documents, populate contradicts/supports edges, and emit immutable signed numeric ledger before synthesis.",
        "identify": "Switch workers to linear clause-by-clause enumeration checklist with explicit negative confirmation for absent clauses.",
        "extract": "Pin all exact numeric spans, signs, and multi-value stepdown arrays in immutable sidecar ledger; bypass 400-char paraphrase truncation.",
        "draft": "Maintain strategy density >=8% and route through multi-file monolithic synthesis rather than fragmented sectioned synthesis.",
        "analyze": "Trigger analytical_steering() every 4th iteration to convert raw observations into cross-referenced analyses and calculations.",
        "general": "Verify strategy density >=8%, run cross-reference linker, and monitor signals_per_entry <=0.55 for early convergence.",
    }

    return BlackboardAudit(
        file_path=file_path,
        task_verb=task_verb,
        iteration=iteration,
        total_entries=total_entries,
        total_signals=total_signals,
        entry_type_counts=dict(type_counts),
        strategy_density_pct=strategy_density,
        signals_per_entry=signals_per_entry,
        signal_status_counts=dict(signal_counts),
        signal_resolution_rate_pct=sig_res_rate,
        entries_with_cross_refs=cross_refs,
        cross_ref_density_pct=cross_ref_density,
        truncated_risk_entries=trunc_risk,
        numeric_entries_count=numeric_count,
        negative_value_entries=neg_count,
        multi_value_array_entries=array_count,
        low_confidence_entries=low_conf,
        total_tokens_used=tokens_used,
        token_budget=token_budget,
        budget_utilization_pct=budget_util,
        risk_flags=risk_flags,
        steering_recommendation=steering_map[task_verb],
    )


def audit_blackboard_file(path: Path) -> BlackboardAudit:
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return audit_blackboard(data, file_path=str(path))
