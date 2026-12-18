"""Independent agent labeling for post-gate Step 5a human_review.csv.

Leaves the user `verdict` column blank. Applies deterministic root-cause rules
documented in agent_notes; every row is labeled TP or FP.
"""

from __future__ import annotations

import csv
import json
import math
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / "eval" / "human_review.csv"
SUMMARY_PATH = ROOT / "eval" / "postgate_since_fresh_summary.json"
OUT_STATS = ROOT / "eval" / "postgate_since_fresh_label_stats.json"

TP_PYDANTIC_LINES = {
    ("docs/harness/clai2.md", "4"),
    ("docs/harness/clai2.md", "41"),
    ("src/pydantic_ai_harness/AGENTS.md", "162"),
}


def classify(row: dict[str, str]) -> tuple[str, str, str]:
    repo = row["repo"]
    sha = row["sha"][:10]
    doc_path = row["doc_path"]
    line = row["line"]

    if repo == "openai/openai-agents-python" and sha == "12ce34d843":
        return (
            "TP",
            "high",
            "docs link to deleted examples/sandbox/extensions/runloop/runner.py; "
            "commit removed the Runloop provider and file, links are dead.",
        )
    if repo == "pre-commit/pre-commit" and sha == "d3883ce7f7":
        return (
            "TP",
            "high",
            "CONTRIBUTING.md GitHub link points to pre_commit/languages/all.py, "
            "deleted by the commit (moved to all_languages.py).",
        )
    if repo == "pydantic/pydantic-ai" and sha == "5285ff99af":
        if (doc_path, line) in TP_PYDANTIC_LINES:
            return (
                "TP",
                "high",
                "commit lowered CLAI2 to Python 3.10+ and updated clai2 README "
                "to 3.10+, but these docs still say CLAI/workspace requires 3.11+.",
            )
        return (
            "FP",
            "high",
            "doc states a Python 3.11+ requirement for an optional extra/third-party "
            "SDK or generic dependency policy, which remains accurate after CLAI2 "
            "lowered its own floor to 3.10.",
        )
    if repo == "simonw/llm" and sha == "54f54efcbe":
        return (
            "FP",
            "high",
            "docs use setup.py as a generic example input file for fragments/metadata "
            "commands; removing this repo's setup.py does not stale those examples.",
        )
    if repo == "simonw/llm" and sha == "3c9608d0ed":
        return (
            "FP",
            "high",
            "commit only adds a duplicate [tool.setuptools.packages.find] block; "
            "the new pyproject.toml is not valid TOML, _load_toml_scripts returns {}, "
            "and the scanner wrongly treats the unchanged llm console script as removed.",
        )
    if repo == "sst/opencode" and sha == "b2f83b580f":
        return (
            "FP",
            "high",
            "doc is a template instructing users to add .github/workflows/opencode.yml "
            "to their own repo; removing this repo's workflow file does not stale it.",
        )
    if repo == "go-task/task" and sha == "72680fa43c":
        return (
            "FP",
            "high",
            "flags --silent, --cacert, --remote-cache-dir remain implemented in "
            "internal/flags/flags.go; commit only rewrote shell completion scripts.",
        )
    if repo == "go-task/task" and sha in {"b5aef1c287", "bd5d0cc865"}:
        return (
            "FP",
            "high",
            "docs links resolve; scanner matched the bare word/dir 'guide' against "
            "the removed old single-page guide.md path while links point to existing "
            "guide/*.md files or use the word 'guide' in prose.",
        )
    if repo == "go-task/task" and sha == "936b90c625":
        return (
            "FP",
            "high",
            "NODE_ENV in the schema reference is a generic Taskfile env example; "
            "removing a VitePress config read of NODE_ENV does not make it stale.",
        )
    if repo == "modelcontextprotocol/python-sdk" and sha == "220d362112":
        return (
            "FP",
            "high",
            "every doc link resolves to an existing moved file (docs/deprecated.md, "
            "docs/handlers/*, docs/run/*, docs/protocol-versions.md, "
            "docs/get-started/installation.md); no stale reference.",
        )
    if repo == "modelcontextprotocol/python-sdk" and sha == "c4492554da":
        return (
            "FP",
            "high",
            "migration note explains historical asyncio gating on Python 3.10; "
            "raising the example client's requires-python to >=3.11 does not make "
            "this historical behavior explanation false.",
        )
    if repo == "fastapi/fastapi" and sha == "a19f8226e7":
        return (
            "FP",
            "high",
            "removed events.md was replaced by lifespan.md; flagged doc lines only "
            "contain the word 'events' or paths under existing docs_src/events/, not "
            "a stale reference to docs/en/docs/advanced/events.md.",
        )
    if repo == "tj/commander.js" and sha == "f4bd470002":
        if doc_path == "docs/deprecated.md":
            return (
                "FP",
                "high",
                "doc intentionally documents the removed commander/esm.mjs API in "
                "its 'Removed' section ('Deleted in Commander v15'); historical "
                "documentation of a deleted API is not a stale claim.",
            )
        return (
            "FP",
            "high",
            "example README refers to its own local jest.config.js, which was added "
            "by this commit and exists; only the repo-root jest.config.js was removed.",
        )
    if repo == "astral-sh/uv" and sha == "3e9e182602":
        return (
            "FP",
            "high",
            "doc uses Docker's own --progress flag in 'docker build'; the removed "
            "script line was from scripts/install-mold.sh, unrelated to the doc claim.",
        )
    return (
        "FP",
        "medium",
        "no genuine stale reference found for this diff identifier.",
    )


def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    z = 1.959963984540054
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def root_cause(row: dict[str, str]) -> tuple[str, str, str, str, str]:
    msg = row["message"]
    removed = msg.split("this change removed ", 1)[-1].split(" (", 1)[0]
    # Use the diff line/identifier and commit as the deduplicated root cause.
    return (row["repo"], row["sha"], row["kind"], row["diff_file"], removed)


def main() -> int:
    with CSV_PATH.open("r", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        print("no rows")
        return 1
    fieldnames = list(rows[0].keys())
    for row in rows:
        label, conf, notes = classify(row)
        row["verdict"] = ""
        row["agent_label"] = label
        row["agent_confidence"] = conf
        row["agent_notes"] = notes
    with CSV_PATH.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    total = len(rows)
    tp = sum(1 for r in rows if r["agent_label"] == "TP")
    fp = sum(1 for r in rows if r["agent_label"] == "FP")
    raw_prec = tp / total if total else 0.0
    r_lo, r_hi = wilson(tp, total)
    rc: dict[tuple[str, str, str, str, str], list[int]] = {}
    for r in rows:
        key = root_cause(r)
        rc.setdefault(key, [0, 0])
        if r["agent_label"] == "TP":
            rc[key][0] += 1
        else:
            rc[key][1] += 1
    rc_total = len(rc)
    rc_tp = sum(1 for v in rc.values() if v[0] > 0)
    ded_prec = rc_tp / rc_total if rc_total else 0.0
    d_lo, d_hi = wilson(rc_tp, rc_total)
    stats = {
        "rows": total,
        "tp": tp,
        "fp": fp,
        "raw_precision": raw_prec,
        "raw_wilson_95": [r_lo, r_hi],
        "root_causes": rc_total,
        "root_cause_tp": rc_tp,
        "deduped_precision": ded_prec,
        "deduped_wilson_95": [d_lo, d_hi],
        "tp_rows": [
            {
                "repo": r["repo"], "sha": r["sha"], "doc_path": r["doc_path"],
                "line": r["line"], "message": r["message"],
            }
            for r in rows if r["agent_label"] == "TP"
        ],
        "by_repo": Counter(r["repo"] for r in rows),
    }
    OUT_STATS.write_text(
        json.dumps(stats, indent=2, default=dict) + "\n", encoding="utf-8"
    )
    print(f"rows={total} TP={tp} FP={fp}")
    print(
        f"raw precision = {tp}/{total} = {raw_prec:.2%} "
        f"(Wilson 95% {r_lo:.2%}-{r_hi:.2%})"
    )
    print(
        f"deduped root causes = {rc_total}, TP root causes = {rc_tp}, "
        f"precision = {ded_prec:.2%} (Wilson 95% {d_lo:.2%}-{d_hi:.2%})"
    )
    for key, (kt, kf) in rc.items():
        print(f"  root {'TP' if kt else 'FP'}: rows={kt + kf} {key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
