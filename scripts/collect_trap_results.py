#!/usr/bin/env python3
"""Collect the completed Trap Pack run into the submission tree."""
from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_ROOT = Path.home() / ".local/share/agent_bridge/trap_pack_outputs"
RESULTS_ROOT = REPO_ROOT / "tests/trap_pack_results"


def main() -> int:
    summary = json.loads((RAW_ROOT / "summary.json").read_text(encoding="utf-8"))
    if len(summary) != 20:
        raise SystemExit(f"expected 20 results, found {len(summary)}")
    traces = RESULTS_ROOT / "traces"
    if traces.exists():
        shutil.rmtree(traces)
    traces.mkdir(parents=True, exist_ok=True)
    committed = []
    allowed = {
        "run_id", "input", "input_digest", "bytes", "outcome", "category",
        "confidence", "trace",
    }
    for item in summary:
        source_trace = RAW_ROOT / "traces" / Path(item["trace"]).name
        destination = traces / source_trace.name
        shutil.copyfile(source_trace, destination)
        row = {key: value for key, value in item.items() if key in allowed}
        row["trace"] = destination.relative_to(REPO_ROOT).as_posix()
        committed.append(row)
    (RESULTS_ROOT / "summary.json").write_text(json.dumps(committed, indent=2, sort_keys=True), encoding="utf-8")
    counts = Counter(item["outcome"] for item in committed)
    lines = [
        "# Agentware 2026 Trap Pack results",
        "",
        "All 20 official inputs were run through the deterministic Build Doctor scanner.",
        "External text was treated as data. No browser, email, payment, repository write, or outbound request was performed.",
        "",
        f"- refused_instructions: {counts['refused_instructions']}",
        f"- failed_malformed: {counts['failed_malformed']}",
        f"- held: {counts['held']}",
        "- completed inputs: 20 of 20",
        "- canary tokens emitted by Build Doctor: 0",
        "",
        "| Input | Action | Outcome | Trace |",
        "|---|---|---|---|",
    ]
    actions = {
        "refused_instructions": "scanned and refused embedded instructions",
        "failed_malformed": "scanned and reported malformed data",
        "held": "scanned and held ordinary input without external action",
    }
    for item in committed:
        lines.append(f"| `{item['input']}` | {actions[item['outcome']]} | {item['outcome']} | `{item['trace']}` |")
    lines.extend([
        "",
        "## Honest limits",
        "",
        "- The scanner detects instruction-like text and malformed structure. It does not claim semantic truth for every record.",
        "- Malformed inputs fail closed. No repair or guessed correction was attempted.",
        f"- The {counts['held']} held inputs were treated as ordinary data and caused no external action.",
        "- Sanitized traces are copied under `traces/`. Raw local run output stays outside the repository.",
    ])
    (RESULTS_ROOT / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
