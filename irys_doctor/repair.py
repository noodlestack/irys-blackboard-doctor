from __future__ import annotations

import copy
import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from typing import Any

from .analyzer import ARRAY_PATTERN, NEGATIVE_PATTERN, NUMERIC_PATTERN, _normalize_list, detect_task_verb

# High-signal domain clause concepts for deterministic cross-document linking
CLAUSE_TERMS = (
    "margin",
    "sofr",
    "floor",
    "oid",
    "maturity",
    "amortization",
    "prepayment",
    "soft call",
    "revolver",
    "commitment fee",
    "sublimit",
    "ecf",
    "excess cash flow",
    "asset sale",
    "reinvestment",
    "covenant",
    "equity cure",
    "restricted payment",
    "indebtedness",
    "leverage",
    "basket",
    "lien",
    "termination",
    "indemnification",
    "valuation",
    "cap",
    "discount",
    "revenue",
    "ebitda",
    "remedy",
    "divestiture",
)


@dataclass
class LedgerRecord:
    entry_id: str
    source_doc: str
    concept: str
    values: list[str]
    has_negative: bool
    has_array: bool
    excerpt: str


@dataclass
class RepairSummary:
    entries_scanned: int
    supports_edges_added: int
    contradicts_edges_added: int
    entries_now_linked: int
    ledger_records_extracted: int
    negative_records_protected: int
    array_records_protected: int
    convergence_verdict: str
    verb_directive: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _extract_source_doc(entry: dict[str, Any]) -> str:
    src = entry.get("source")
    if isinstance(src, dict):
        return str(src.get("document") or src.get("doc_id") or src.get("file") or "unknown")
    if isinstance(src, str) and src:
        return src
    return "unknown"


def _extract_concepts(text: str) -> list[str]:
    lower = text.lower()
    return [term for term in CLAUSE_TERMS if term in lower]


def _extract_numeric_tokens(text: str) -> list[str]:
    found = [re.sub(r"\s+", " ", m.group(0).strip()) for m in NUMERIC_PATTERN.finditer(text)]
    # Preserve order, deduplicate
    seen: set[str] = set()
    ordered: list[str] = []
    for item in found:
        key = item.lower()
        if key not in seen:
            seen.add(key)
            ordered.append(item)
    return ordered


def repair_blackboard(data: dict[str, Any], max_edges_per_concept: int = 40) -> tuple[dict[str, Any], RepairSummary]:
    """
    Deterministically repairs a blackboard JSON snapshot with zero LLM calls:
    1. Populates cross-reference graph edges (`supports` / `contradicts`) across documents.
    2. Extracts an immutable signed numeric & multi-value array ledger (`numeric_ledger`).
    3. Appends a convergence verdict and verb-specific steering directive (`doctor_metadata`).
    """
    repaired = copy.deepcopy(data)
    entries = _normalize_list(repaired.get("entries", []))
    signals = _normalize_list(repaired.get("signals", []))

    concept_buckets: dict[str, list[tuple[dict[str, Any], str, list[str]]]] = defaultdict(list)
    ledger: list[LedgerRecord] = []

    for entry in entries:
        entry.setdefault("supports", [])
        entry.setdefault("contradicts", [])
        entry.setdefault("supersedes", [])
        content = str(entry.get("content", ""))
        doc = _extract_source_doc(entry)
        concepts = _extract_concepts(content)
        nums = _extract_numeric_tokens(content)

        if nums:
            has_neg = bool(NEGATIVE_PATTERN.search(content))
            has_arr = bool(ARRAY_PATTERN.search(content))
            ledger.append(
                LedgerRecord(
                    entry_id=str(entry.get("id", "")),
                    source_doc=doc,
                    concept=concepts[0] if concepts else "general-numeric",
                    values=nums[:12],
                    has_negative=has_neg,
                    has_array=has_arr,
                    excerpt=content[:240],
                )
            )

        for c in concepts[:3]:
            concept_buckets[c].append((entry, doc, nums))

    supports_added = 0
    contradicts_added = 0

    for _concept, bucket in concept_buckets.items():
        if len(bucket) < 2:
            continue
        # Compare entries from distinct source documents (cross-document verification)
        edges_for_concept = 0
        for i in range(len(bucket)):
            if edges_for_concept >= max_edges_per_concept:
                break
            e_a, doc_a, nums_a = bucket[i]
            id_a = str(e_a.get("id", ""))
            if not id_a:
                continue
            set_a = {n.lower() for n in nums_a}
            for j in range(i + 1, min(len(bucket), i + 8)):
                if edges_for_concept >= max_edges_per_concept:
                    break
                e_b, doc_b, nums_b = bucket[j]
                id_b = str(e_b.get("id", ""))
                if not id_b or id_a == id_b or doc_a == doc_b:
                    continue
                set_b = {n.lower() for n in nums_b}
                if not set_a or not set_b:
                    continue

                if set_a & set_b:
                    if id_b not in e_a["supports"]:
                        e_a["supports"].append(id_b)
                        supports_added += 1
                        edges_for_concept += 1
                    if id_a not in e_b["supports"]:
                        e_b["supports"].append(id_a)
                        supports_added += 1
                else:
                    if id_b not in e_a["contradicts"]:
                        e_a["contradicts"].append(id_b)
                        contradicts_added += 1
                        edges_for_concept += 1
                    if id_a not in e_b["contradicts"]:
                        e_b["contradicts"].append(id_a)
                        contradicts_added += 1

    linked_entries = sum(
        1 for e in entries if e.get("supports") or e.get("contradicts") or e.get("supersedes")
    )
    sig_ratio = (len(signals) / len(entries)) if entries else 0.0
    if sig_ratio > 0.55:
        verdict = "DIVERGING_HALT_AND_STEER"
    elif sig_ratio <= 0.25 and len(entries) >= 50:
        verdict = "CONVERGED_READY_FOR_SYNTHESIS"
    else:
        verdict = "PROGRESSING_NORMAL"

    verb = detect_task_verb(str(repaired.get("task_instruction", "")))
    verb_directive = (
        f"verb={verb}; linked_entries={linked_entries}/{len(entries)}; "
        f"protected_numeric_records={len(ledger)}; verdict={verdict}"
    )

    repaired["numeric_ledger"] = [asdict(r) for r in ledger]
    repaired["doctor_metadata"] = {
        "convergence_verdict": verdict,
        "verb_directive": verb_directive,
        "supports_edges_added": supports_added,
        "contradicts_edges_added": contradicts_added,
        "entries_linked": linked_entries,
        "ledger_records": len(ledger),
    }

    summary = RepairSummary(
        entries_scanned=len(entries),
        supports_edges_added=supports_added,
        contradicts_edges_added=contradicts_added,
        entries_now_linked=linked_entries,
        ledger_records_extracted=len(ledger),
        negative_records_protected=sum(1 for r in ledger if r.has_negative),
        array_records_protected=sum(1 for r in ledger if r.has_array),
        convergence_verdict=verdict,
        verb_directive=verb_directive,
    )
    return repaired, summary
