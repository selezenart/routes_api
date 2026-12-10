"""Summarize Vercel runtime logs (vercel logs --json) of /internal/collect runs.

Usage: python _tools/collect_log_summary.py logs.jsonl
Prints one line per collection run: duration, stations saved / failed / out of time,
plus warnings that are not per-station (rollup, legs). No log text is printed in full.
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from datetime import datetime

runs: dict[str, list[dict]] = defaultdict(list)
for line in open(sys.argv[1]):
    rec = json.loads(line)
    if rec.get("type") != "log":
        continue
    d = rec["data"]
    if d.get("requestPath") == "/internal/collect":
        runs[d["requestId"]].append(d)

saved_re = re.compile(r"^collect .* \((\d+)\): (\d+) stops saved")
for rid, logs in sorted(runs.items(), key=lambda kv: min(x["timestamp"] for x in kv[1])):
    ts = sorted(datetime.fromisoformat(x["timestamp"].replace("Z", "+00:00")) for x in logs)
    msgs = [x["message"] for x in logs]
    saved = [m for m in msgs if saved_re.match(m)]
    oot = [m for m in msgs if "out of time" in m]
    failed = [m for m in msgs if " failed: " in m and m.startswith(("collect", "plan"))]
    other = sorted({re.sub(r"\d+", "N", m)[:120] for m in msgs
                    if not saved_re.match(m) and "out of time" not in m and m not in failed})
    regions = {x.get("region") for x in logs}
    print(f"{ts[0]:%H:%M:%S}Z run {(ts[-1]-ts[0]).total_seconds():5.0f}s  saved={len(saved):3d} "
          f"out_of_time={len(oot):3d} failed={len(failed):2d} stops={sum(int(saved_re.match(m)[2]) for m in saved)} regions={regions}")
    for m in failed[:3]:
        print("   fail:", m[:140])
    for m in other[:8]:
        print("   other:", m)
