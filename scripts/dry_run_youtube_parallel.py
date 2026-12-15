#!/usr/bin/env python3
"""DRY_RUN verification for parallel YouTube catch-up + new daily YouTube.

Does not upload or publish. Confirms local dry_run, workflow wiring, and backlog plan.
"""

from __future__ import annotations

import json
import math
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
TRACKING = "http://127.0.0.1:8081"
DASHBOARD = "https://zyracode-ctrl.github.io/3D-Printing-Social-Automation/data.json"


def get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    cfg = get_json(TRACKING + "/config")
    local_summary = get_json(TRACKING + "/youtube/pending-summary")
    schedule = json.loads((ROOT / "config" / "schedule.json").read_text(encoding="utf-8"))
    backfill = json.loads((ROOT / "config" / "youtube_backfill.json").read_text(encoding="utf-8"))
    daily = json.loads((ROOT / "n8n" / "workflows" / "01-daily-publisher.json").read_text(encoding="utf-8"))
    yt_enabled = next(n for n in daily["nodes"] if n["name"] == "YouTube Enabled?")
    cond = yt_enabled["parameters"]["conditions"]["conditions"][0]["leftValue"]

    checks = []
    checks.append(("local_dry_run", bool(cfg.get("dry_run")) is True, f"dry_run={cfg.get('dry_run')}"))
    checks.append(("youtube_not_disabled", "youtube" not in (cfg.get("disabled_platforms") or []), cfg.get("disabled_platforms")))
    checks.append(("catchup_schedule_on", bool(backfill.get("schedule")) is True, backfill))
    checks.append(("parallel_new_on", bool(backfill.get("parallel_new")) is True, backfill))
    checks.append(("daily_youtube_not_blocked_by_backlog", "has_pending" not in cond, cond[:160]))
    checks.append(("no_youtube_backlog_node", all(n["name"] != "YouTube Backlog" for n in daily["nodes"]), True))

    prod = get_json(DASHBOARD + "?t=dryrun")
    products = prod.get("products") or []
    pending = [
        p.get("product_id")
        for p in products
        if p.get("media_type") == "video"
        and p.get("instagram_status") == "published"
        and p.get("facebook_status") == "published"
        and p.get("youtube_status") not in ("published", "skipped")
        and not p.get("youtube_post_id")
    ]
    times = schedule.get("publish_times") or []
    per_day = max(1, len(times))
    days = math.ceil(len(pending) / per_day) if pending else 0
    tz = ZoneInfo(schedule.get("timezone") or "Asia/Kolkata")
    start = datetime.now(tz).date() + timedelta(days=1)
    plan = []
    idx = 0
    day = start
    while idx < len(pending):
        for t in times:
            if idx >= len(pending):
                break
            plan.append({"slot": f"{day.isoformat()}T{t}", "product_id": pending[idx]})
            idx += 1
        day += timedelta(days=1)

    report = {
        "mode": "DRY_RUN_VERIFY_ONLY",
        "published_anything": False,
        "local": {"dry_run": cfg.get("dry_run"), "pending_summary": local_summary},
        "production_pending_count": len(pending),
        "production_pending_next": pending[:10],
        "slots_per_day": per_day,
        "estimated_days_to_clear_backlog": days,
        "sample_slot_plan": plan[:8],
        "behavior": {
            "old_pending": "one YouTube catch-up Short per 18:00/22:00 slot",
            "new_content": "Daily Publisher posts Instagram and YouTube together for the queue head",
        },
        "checks": [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks],
        "ok": all(ok for _, ok, _ in checks),
    }
    out = ROOT / ".tmp" / "dry_run_youtube_parallel.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    for item in report["checks"]:
        print(("PASS" if item["ok"] else "FAIL"), item["name"], "-", item["detail"])
    print("production_pending", report["production_pending_count"], "days", days)
    print("report", out)
    print("DRY_RUN_OK" if report["ok"] else "DRY_RUN_FAILED")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
