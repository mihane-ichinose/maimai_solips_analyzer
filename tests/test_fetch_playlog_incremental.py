import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from scripts import fetch_playlog
from scripts.time_utils import EASTERN_TIMEZONE

FIXED_NOW = datetime(2025, 12, 31, 22, 30, tzinfo=EASTERN_TIMEZONE)


class FetchPlaylogIncrementalTests(unittest.TestCase):
    def test_same_latest_id_stops_without_creating_today_snapshot(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            previous_snapshot = data_dir / "20200101" / "maimai-playlog.json"
            previous_snapshot.parent.mkdir(parents=True)
            previous_snapshot.write_text(
                json.dumps({"items": [{"playlogApiId": "same-id"}]}),
                encoding="utf-8",
            )
            today_dir = data_dir / "20251231"
            github_output = Path(temp_dir) / "github-output"

            with (
                patch.object(fetch_playlog, "DATA_DIR", data_dir),
                patch.dict(os.environ, {"GITHUB_OUTPUT": str(github_output)}),
                patch.object(fetch_playlog, "create_session", return_value=object()),
                patch.object(
                    fetch_playlog,
                    "fetch_page",
                    return_value={
                        "status": "ready",
                        "totalPages": 5,
                        "items": [{"playlogApiId": "same-id"}],
                    },
                ) as fetch_page,
                patch.object(fetch_playlog, "fetch_profile") as fetch_profile,
            ):
                fetch_playlog.main()

            fetch_page.assert_called_once()
            fetch_profile.assert_not_called()
            self.assertFalse(today_dir.exists())
            self.assertEqual(github_output.read_text(encoding="utf-8"), "updated=false\n")

    def test_new_id_fetches_all_pages_and_reuses_today_snapshot(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            today = "20251231"
            today_dir = data_dir / today
            snapshot_path = today_dir / "maimai-playlog.json"
            today_dir.mkdir(parents=True)
            snapshot_path.write_text(
                json.dumps({"items": [{"playlogApiId": "old-id"}]}),
                encoding="utf-8",
            )
            github_output = Path(temp_dir) / "github-output"
            pages = [
                {
                    "status": "ready",
                    "totalPages": 2,
                    "items": [{"playlogApiId": "new-id"}],
                },
                {
                    "status": "ready",
                    "items": [{"playlogApiId": "old-id"}],
                },
            ]

            with (
                patch.object(fetch_playlog, "DATA_DIR", data_dir),
                patch.object(
                    fetch_playlog,
                    "now_eastern",
                    return_value=FIXED_NOW,
                ),
                patch.dict(os.environ, {"GITHUB_OUTPUT": str(github_output)}),
                patch.object(
                    fetch_playlog,
                    "DETAIL_CACHE_FILE",
                    data_dir / "maimai-playlog-details.json",
                ),
                patch.object(fetch_playlog, "create_session", return_value=object()),
                patch.object(fetch_playlog, "fetch_page", side_effect=pages) as fetch_page,
                patch.object(
                    fetch_playlog,
                    "fetch_profile",
                    return_value={"userName": "test"},
                ),
                patch.object(fetch_playlog, "load_detail_cache", return_value={}),
                patch.object(
                    fetch_playlog,
                    "enrich_playlog_details",
                    return_value=[],
                ),
                patch.object(fetch_playlog, "sync_details_into_snapshots"),
            ):
                fetch_playlog.main()

            self.assertEqual(fetch_page.call_count, 2)
            with snapshot_path.open("r", encoding="utf-8") as file:
                saved_snapshot = json.load(file)
            self.assertEqual(
                [item["playlogApiId"] for item in saved_snapshot["items"]],
                ["new-id", "old-id"],
            )
            self.assertEqual(saved_snapshot["fetchedAt"], "2025-12-31T22:30:00-05:00")
            self.assertEqual(
                [path.name for path in data_dir.iterdir()],
                [today],
            )
            self.assertEqual(github_output.read_text(encoding="utf-8"), "updated=true\n")

    def test_force_bypasses_same_id_no_update_check(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            today = "20251231"
            today_dir = data_dir / today
            snapshot_path = today_dir / "maimai-playlog.json"
            today_dir.mkdir(parents=True)
            snapshot_path.write_text(
                json.dumps({"items": [{"playlogApiId": "same-id"}]}),
                encoding="utf-8",
            )

            with (
                patch.object(fetch_playlog, "DATA_DIR", data_dir),
                patch.object(
                    fetch_playlog,
                    "now_eastern",
                    return_value=FIXED_NOW,
                ),
                patch.object(
                    fetch_playlog,
                    "DETAIL_CACHE_FILE",
                    data_dir / "maimai-playlog-details.json",
                ),
                patch.object(fetch_playlog, "create_session", return_value=object()),
                patch.object(
                    fetch_playlog,
                    "fetch_page",
                    return_value={
                        "status": "ready",
                        "totalPages": 1,
                        "items": [{"playlogApiId": "same-id"}],
                    },
                ) as fetch_page,
                patch.object(
                    fetch_playlog,
                    "fetch_profile",
                    return_value={"userName": "test"},
                ) as fetch_profile,
                patch.object(fetch_playlog, "load_detail_cache", return_value={}),
                patch.object(fetch_playlog, "enrich_playlog_details", return_value=[]),
                patch.object(fetch_playlog, "sync_details_into_snapshots"),
            ):
                fetch_playlog.main(force=True)

            fetch_page.assert_called_once()
            fetch_profile.assert_called_once()
            with snapshot_path.open("r", encoding="utf-8") as file:
                saved_snapshot = json.load(file)
            self.assertEqual(saved_snapshot["items"][0]["playlogApiId"], "same-id")


if __name__ == "__main__":
    unittest.main()
