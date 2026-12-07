# irys-blackboard-doctor

Zero-LLM-cost diagnostic, cross-reference graph linker, and sign-preserving numeric ledger for **[Irys Stateful Swarms](https://github.com/dl1683/irys-stateful-swarms)** blackboards — built for **IRYS Presents Prove & Build (Irys AI Olympiad)**.

## Problem Solved (Directly from `FAILURE_ANALYSIS.md`)
1. **Empty Cross-Reference Graph (§47, §136)**: `0/27,549` entries have `supports` or `contradicts` links. `irys-doctor repair` deterministically links corroborating and conflicting clauses across source documents.
2. **Lossy Numeric & Sign Compression (§41, §178)**: 400-char entry truncation and curation paraphrasing cause 52.2% of calculation failures, 0/12 passes on negative values, and 0/17 passes on multi-value arrays. `irys-doctor` extracts an immutable `numeric_ledger` preserving exact signs, currencies, basis points, and stepdown arrays.
3. **Signal Divergence & Non-Draft Verb Drift (§30, §69, §78)**: Computes live `signals_per_entry` velocity against the 0.55 divergence threshold and emits verb-specific steering directives (`compare`, `identify`, `extract`, `draft`, `analyze`).

## Usage
```bash
uv run --python 3.12 python -m irys_doctor.cli audit path/to/blackboard_iter_12_final.json
uv run --python 3.12 python -m irys_doctor.cli repair path/to/blackboard_iter_12_final.json --out repaired.json
uv run --python 3.12 python -m irys_doctor.cli benchmark path/to/irys-stateful-swarms/examples --out benchmark_report.json
```
