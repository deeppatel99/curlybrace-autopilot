"""Reach helpers: the publication's own performance data and the launch kit."""
from __future__ import annotations

from pathlib import Path

import yaml


def performance_prompt(cfg) -> str:
    """topics/performance.yaml as a short list for the planner and writer prompts."""
    path = Path(cfg.root) / (cfg.get("virality.performance_file") or "topics/performance.yaml")
    if not path.exists():
        return "(no performance data yet)"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out = []
    for w in data.get("winners") or []:
        stats = f"{w.get('claps', '?')} claps" + (f", {w['responses']} responses" if w.get("responses") else "")
        out.append(f"+ {w.get('title')} ({stats}): {w.get('pattern', '')}")
    for l in data.get("losers") or []:
        out.append(f"- weak: {l.get('pattern')}")
    for m in data.get("market") or []:
        out.append(f"* market: {m}")
    for l in data.get("lessons") or []:
        out.append(f"> {l}")
    return "\n".join(out) or "(no performance data yet)"
