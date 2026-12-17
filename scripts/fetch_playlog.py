
import json
import time
from datetime import datetime
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "data"

API_URL = "https://solips.app/api/trpc/maimai.playlog"
PROFILE_API_URL = "https://solips.app/api/trpc/maimai.profile"
DETAIL_API_URL = "https://solips.app/api/trpc/maimai.playlogDetail"

DETAIL_CACHE_FILE = DATA_DIR / "maimai-playlog-details.json"

DETAIL_DELAY = 0.2
PAGE_DELAY = 0.2
TIMEOUT = 30

def create_session():
    session = requests.Session()

    retry = Retry(
        total=3,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )

    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)

    cookie_file = PROJECT_DIR / ".solips_cookie"

    if not cookie_file.exists():
        raise FileNotFoundError(
            "Missing .solips_cookie in project root. "
            "Please add your Solips login Cookie."
        )

    cookie = cookie_file.read_text(encoding="utf-8").strip()

    if not cookie:
        raise ValueError(".solips_cookie is empty.")

    session.headers.update({
        "User-Agent": "Mozilla/5.0",
        "Referer": "https://solips.app/maimai/profile/playlog",
        "Origin": "https://solips.app",
        "Accept": "application/json",
        "Cookie": cookie,
    })

    return session

def unwrap_response(response):
    data = response

    if isinstance(data, list):
        if not data:
            raise ValueError("Empty API response")
        data = data[0]

    if isinstance(data, dict) and "error" in data:
        raise RuntimeError(f"API error: {data['error']}")

    if isinstance(data, dict) and "result" in data:
        data = data["result"]

    if isinstance(data, dict) and "data" in data:
        data = data["data"]

    if isinstance(data, dict) and "json" in data:
        data = data["json"]

    if not isinstance(data, dict):
        raise ValueError(f"Unexpected response type: {type(data)}")

    return data

def fetch_page(session, page):
    params = {
        "batch": "1",
        "input": json.dumps(
            {"0": {"json": {"page": page}}},
            separators=(",", ":"),
        ),
    }

    response = session.get(API_URL, params=params, timeout=TIMEOUT)
    response.raise_for_status()

    return unwrap_response(response.json())

def load_detail_cache():
    if not DETAIL_CACHE_FILE.exists():
        return {}

    with DETAIL_CACHE_FILE.open("r", encoding="utf-8") as f:
        return json.load(f)

def save_detail_cache(cache):
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    temp_file = DETAIL_CACHE_FILE.with_suffix(".json.tmp")

    temp_file.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    temp_file.replace(DETAIL_CACHE_FILE)

def fetch_playlog_detail(session, playlog_id):
    params = {
        "batch": "1",
        "input": json.dumps(
            {
                "0": {
                    "json": {
                        "playlogId": playlog_id,
                    }
                }
            },
            separators=(",", ":"),
        ),
    }

    response = session.get(
        DETAIL_API_URL,
        params=params,
        timeout=TIMEOUT,
    )
    response.raise_for_status()

    return unwrap_response(response.json())

def enrich_playlog_details(session, items):
    cache = load_detail_cache()

    print(f"\nLoaded detail cache: {len(cache)} records")

    success = 0
    skipped = 0
    failed = 0

    total = len(items)

    for index, item in enumerate(items, start=1):
        playlog_id = item.get("playlogApiId")

        if not playlog_id:
            failed += 1
            continue

        # Already cached: no API request needed.
        if playlog_id in cache:
            item["playlogDetail"] = cache[playlog_id]
            skipped += 1
            continue

        try:
            detail = fetch_playlog_detail(
                session,
                playlog_id,
            )

            cache[playlog_id] = detail
            item["playlogDetail"] = detail

            success += 1

            # Save periodically so interrupted runs can resume.
            if success % 10 == 0:
                save_detail_cache(cache)

            time.sleep(DETAIL_DELAY)

        except Exception as exc:
            item["playlogDetail"] = None
            failed += 1

            print(
                f"Detail failed [{index}/{total}] "
                f"{playlog_id}: {exc}"
            )

        if index % 50 == 0 or index == total:
            print(
                f"Progress: {index}/{total} | "
                f"New: {success} | "
                f"Cached: {skipped} | "
                f"Failed: {failed}"
            )

    # Save remaining successful records.
    save_detail_cache(cache)

    print("\n========== Detail Fetch Complete ==========")
    print(f"New details:    {success}")
    print(f"Cached details: {skipped}")
    print(f"Failed:         {failed}")
    print(f"Cache total:    {len(cache)}")

    return items

def fetch_profile(session):
    params = {
        "batch": "1",
        "input": json.dumps(
            {
                "0": {
                    "json": None,
                    "meta": {
                        "values": ["undefined"],
                        "v": 1,
                    },
                }
            },
            separators=(",", ":"),
        ),
    }

    response = session.get(
        PROFILE_API_URL,
        params=params,
        timeout=TIMEOUT,
    )
    response.raise_for_status()

    data = unwrap_response(response.json())

    user_name = data.get("userName")

    if not user_name:
        raise RuntimeError(
            f"Could not retrieve Solips username: {data}"
        )

    return {
        "userName": user_name,
    }

def main():
    # Use one date for the entire run.
    today = datetime.now().astimezone().strftime("%Y%m%d")
    output_dir = DATA_DIR / today
    output_dir.mkdir(parents=True, exist_ok=True)

    output_file = output_dir / "maimai-playlog.json"

    session = create_session()

    print("Fetching Solips profile...")
    profile = fetch_profile(session)

    print(f"Player: {profile['userName']}")

    print("\nFetching maimai Playlog...")
    
    print(f"Date folder: {output_dir}")

    first_page = fetch_page(session, 1)

    if first_page.get("status") != "ready":
        raise RuntimeError(
            f"Playlog is not ready: {first_page.get('status')}"
        )

    total_pages = int(first_page["totalPages"])
    all_items = list(first_page.get("items", []))

    print(f"Total pages: {total_pages}")
    print(f"Page 1: {len(all_items)} records")

    for page in range(2, total_pages + 1):
        data = fetch_page(session, page)

        if data.get("status") != "ready":
            raise RuntimeError(f"Page {page} is not ready")

        items = data.get("items", [])
        all_items.extend(items)

        print(
            f"Page {page}/{total_pages}: "
            f"{len(items)} records "
            f"(total: {len(all_items)})"
        )

        time.sleep(PAGE_DELAY)

    all_items = enrich_playlog_details(
        session,
        all_items,
    )

    result = {
        "fetchedAt": datetime.now().astimezone().isoformat(),
        "profile": profile,
        "status": "ready",
        "totalPages": total_pages,
        "totalRecords": len(all_items),
        "items": all_items,
    }

    temp_file = output_file.with_suffix(".json.tmp")
    temp_file.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temp_file.replace(output_file)

    print("\n========== Complete ==========")
    print(f"Pages: {total_pages}")
    print(f"Records: {len(all_items)}")
    print(f"Saved: {output_file}")


if __name__ == "__main__":
    main()
