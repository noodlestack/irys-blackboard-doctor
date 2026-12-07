from irys_doctor.analyzer import audit_blackboard
from irys_doctor.repair import repair_blackboard


def _sample_blackboard() -> dict:
    return {
        "task_instruction": "Compare the draft credit agreement against the commitment letter.",
        "iteration": 12,
        "total_tokens_used": 1_200_000,
        "token_budget": 3_000_000,
        "entries": [
            {
                "id": "e1",
                "type": "observation",
                "content": "Term Loan B interest rate margin is SOFR + 4.25% (425 bps) with a 0.50% SOFR floor.",
                "source": {"document": "commitment-letter.docx"},
                "confidence": 0.95,
                "supports": [],
                "contradicts": [],
                "supersedes": [],
            },
            {
                "id": "e2",
                "type": "observation",
                "content": "Draft credit agreement sets Term Loan B interest rate margin at SOFR + 4.75% (475 bps) and changes ECF sweep stepdowns from 50% -> 25% -> 0%.",
                "source": {"document": "draft-credit-agreement.docx"},
                "confidence": 0.95,
                "supports": [],
                "contradicts": [],
                "supersedes": [],
            },
            {
                "id": "e3",
                "type": "calculation",
                "content": "Net EBITDA adjustment shows -12.5% variance ($-4.2 million) across Q3 covenant basket.",
                "source": {"document": "financial-model.xlsx"},
                "confidence": 0.92,
                "supports": [],
                "contradicts": [],
                "supersedes": [],
            },
        ],
        "signals": [
            {"id": "s1", "status": "open", "content": "Verify SOFR margin deviation"},
            {"id": "s2", "status": "addressed", "content": "Check ECF sweep"},
        ],
    }


def test_audit_detects_empty_graph_and_numeric_risks():
    audit = audit_blackboard(_sample_blackboard())
    assert audit.task_verb == "compare"
    assert audit.cross_ref_density_pct == 0.0
    assert audit.negative_value_entries == 1
    assert audit.multi_value_array_entries == 1
    assert any("EMPTY_CROSS_REFERENCE_GRAPH" in f for f in audit.risk_flags)


def test_repair_links_contradictions_and_builds_numeric_ledger():
    repaired, summary = repair_blackboard(_sample_blackboard())
    assert summary.contradicts_edges_added >= 2
    assert summary.entries_now_linked >= 2
    assert summary.ledger_records_extracted == 3
    assert summary.negative_records_protected == 1
    assert summary.array_records_protected == 1
    assert len(repaired["numeric_ledger"]) == 3
