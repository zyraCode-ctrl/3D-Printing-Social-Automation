#!/usr/bin/env python3
"""Offline tests for the regular trend cache. Never calls YouTube, Pinterest, or Google."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="zyra-trends-"))
FAILURES: list[str] = []


def check(name: str, condition: bool, detail: object = "") -> None:
    print(f"{'PASS' if condition else 'FAIL'} {name}" + (f" — {detail}" if not condition and detail != "" else ""))
    if not condition:
        FAILURES.append(name)


def load_server():
    (TMP / "config").mkdir()
    shutil.copy(ROOT / "config" / "settings.json", TMP / "config" / "settings.json")
    shutil.copy(ROOT / "config" / "trends.json", TMP / "config" / "trends.json")
    os.environ.update(
        {
            "APP_ROOT": str(TMP),
            "DB_PATH": str(TMP / "db" / "tracking.sqlite"),
            "SCHEMA_PATH": str(ROOT / "db" / "schema.sql"),
            "CONFIG_PATH": str(TMP / "config" / "settings.json"),
            "SCHEDULE_PATH": str(TMP / "config" / "schedule.json"),
            "TRENDS_PATH": str(TMP / "config" / "trends.json"),
            "PROMPTS_DIR": str(TMP / "config" / "prompts"),
            "SAMPLES_DIR": str(TMP / "samples"),
            "MEDIA_DIR": str(TMP / "media"),
            "PREVIEWS_DIR": str(TMP / "previews"),
            "LOGS_DIR": str(TMP / "logs"),
            "DRY_RUN": "true",
            "SCHEDULER_ENABLED": "false",
        }
    )
    spec = importlib.util.spec_from_file_location("tracking_server_trends", ROOT / "services" / "tracking-api" / "server.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    for folder in (module.MEDIA_DIR, module.PREVIEWS_DIR, module.LOGS_DIR, module.DB_PATH.parent):
        folder.mkdir(parents=True, exist_ok=True)
    module.init_db()
    return module


def main() -> None:
    server = load_server()
    cfg = server.load_trends_config()
    check("trends config enabled", cfg.get("enabled") is True)
    check("refresh every 12 hours", cfg.get("refresh_hours") == 12)
    due = server.trend_snapshot_status()
    check("empty cache is due", due.get("due") is True)

    saved = server.save_trend_snapshot(
        {
            "youtube": {
                "ok": True,
                "markets": {
                    "US": {
                        "ok": True,
                        "most_popular": [
                            {
                                "id": "abc123",
                                "title": "Desk setup tour",
                                "channel": "Studio",
                                "tags": ["desk", "setup"],
                                "access_token": "should-not-be-stored",
                            }
                        ],
                    }
                },
            },
            "pinterest": {
                "ok": True,
                "markets": {
                    "US": {
                        "ok": True,
                        "region": "US",
                        "trends": [{"keyword": "desk organizer", "pct_growth_wow": 12.5, "secret": "nope"}],
                    }
                },
            },
        }
    )
    blob = json.dumps(saved)
    check("snapshot saved", saved.get("ok") is True)
    check("youtube keyword kept", saved["youtube"]["markets"]["US"]["most_popular"][0]["title"] == "Desk setup tour")
    check("niche shorts default empty", saved["youtube"]["markets"]["US"]["niche_shorts"] == [])
    check("pinterest keyword kept", saved["pinterest"]["markets"]["US"]["trends"][0]["keyword"] == "desk organizer")
    check("secrets stripped", "should-not-be-stored" not in blob and "nope" not in blob)
    check("pinterest posting stays off", saved.get("pinterest_posting_enabled") is False)
    check("google trends still invite only", saved["google_trends"]["available"] is False)
    fresh = server.trend_snapshot_status()
    check("fresh cache is not due", fresh.get("due") is False)
    check("fresh youtube ok", fresh.get("youtube_ok") is True)
    check("fresh pinterest ok", fresh.get("pinterest_ok") is True)

    workflow = json.loads((ROOT / "n8n" / "workflows" / "19-trends-refresh.json").read_text(encoding="utf-8"))
    blob = json.dumps(workflow)
    check("workflow id", workflow.get("id") == "3dprTrendsRef019")
    check("no pin create", "/v5/pins" not in blob)
    check("no youtube upload", "videos.insert" not in blob)

    if FAILURES:
        raise SystemExit("FAILED: " + ", ".join(FAILURES))
    print("All trend cache tests passed.")


if __name__ == "__main__":
    main()
