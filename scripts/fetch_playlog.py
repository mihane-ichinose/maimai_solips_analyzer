
import argparse
import json
import os
import time
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

if __package__:
    from .time_utils import now_eastern
else:
    from time_utils import now_eastern

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "data"

API_URL = "https://solips.app/api/trpc/maimai.playlog"
DETAIL_API_URL = "https://solips.app/api/trpc/maimai.playlogDetail"
PROFILE_API_URL = "https://solips.app/api/trpc/maimai.profile"

DETAIL_CACHE_FILE = DATA_DIR / "maimai-playlog-details.json"
DETAIL_DELAY = 0.2
PAGE_DELAY = 0.2
TIMEOUT = 30


class AuthenticationError(RuntimeError):
    pass


def _contains_auth_error(data):
    if isinstance(data, dict):
        code = data.get("code")
        status = data.get("httpStatus")
        if (
            (isinstance(code, str) and code.upper() in {"UNAUTHORIZED", "FORBIDDEN"})
            or status in (401, 403)
        ):
            return True
        return any(_contains_auth_error(value) for value in data.values())
    if isinstance(data, list):
        return any(_contains_auth_error(value) for value in data)
    return False


def raise_for_status(response):
    if response.status_code in (401, 403):
        raise AuthenticationError(
            f"Solips rejected the session with HTTP {response.status_code}."
        )
    response.raise_for_status()


def create_session(cookie=None):
    session = requests.Session()

    retry = Retry(
        total=3,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )

    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)

    if cookie is None:
        cookie = os.environ.get("SOLIPS_COOKIE")
        if cookie is None:
            cookie_file = PROJECT_DIR / ".solips_cookie"
            if not cookie_file.exists():
                raise FileNotFoundError(
                    "Missing SOLIPS_COOKIE environment variable or "
                    ".solips_cookie in project root."
                )
            cookie = cookie_file.read_text(encoding="utf-8")
    cookie = cookie.strip()

    if not cookie:
        raise ValueError("Solips cookie is empty.")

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
        if _contains_auth_error(data["error"]):
            raise AuthenticationError("Solips rejected the current session.")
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
    raise_for_status(response)

    return unwrap_response(response.json())


def write_json_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_file = path.with_suffix(path.suffix + ".tmp")
    temp_file.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temp_file.replace(path)


def load_detail_cache():
    detail_cache = {}
    if DETAIL_CACHE_FILE.exists():
        with DETAIL_CACHE_FILE.open("r", encoding="utf-8") as f:
            cached_details = json.load(f)
        if not isinstance(cached_details, dict):
            raise ValueError(
                f"Invalid detail cache format: {DETAIL_CACHE_FILE}"
            )
        detail_cache.update(
            {
                str(playlog_id): detail
                for playlog_id, detail in cached_details.items()
                if detail
            }
        )

    for path in sorted(
        DATA_DIR.glob("*/maimai-playlog.json"),
        reverse=True,
    ):
        with path.open("r", encoding="utf-8") as f:
            snapshot_items = json.load(f).get("items", [])

        for item in snapshot_items:
            playlog_id = item.get("playlogApiId")
            detail = item.get("playlogDetail")
            if playlog_id is not None and detail:
                detail_cache.setdefault(str(playlog_id), detail)

    return detail_cache


def save_detail_cache(detail_cache):
    write_json_atomic(DETAIL_CACHE_FILE, detail_cache)


def fetch_playlog_detail(session, playlog_id):
    params = {
        "batch": "1",
        "input": json.dumps(
            {"0": {"json": {"playlogId": playlog_id}}},
            separators=(",", ":"),
        ),
    }

    response = session.get(DETAIL_API_URL, params=params, timeout=TIMEOUT)
    raise_for_status(response)
    return unwrap_response(response.json())


def enrich_playlog_details(session, items, detail_cache):
    fetched = 0
    reused = 0
    failed_ids = []

    for index, item in enumerate(items, start=1):
        playlog_id = item.get("playlogApiId")
        if playlog_id is None:
            if not item.get("playlogDetail"):
                failed_ids.append(f"record at index {index}")
                print(
                    f"Detail skipped [{index}/{len(items)}]: "
                    "missing playlogApiId"
                )
            continue

        cache_key = str(playlog_id)
        existing_detail = item.get("playlogDetail")
        if existing_detail:
            detail_cache[cache_key] = existing_detail
            continue

        cached_detail = detail_cache.get(cache_key)
        if cached_detail:
            item["playlogDetail"] = cached_detail
            reused += 1
            continue

        try:
            detail = fetch_playlog_detail(session, playlog_id)
            if not detail:
                raise ValueError("Empty playlog detail response")
        except (requests.RequestException, RuntimeError, ValueError) as exc:
            item["playlogDetail"] = None
            failed_ids.append(cache_key)
            print(
                f"Detail failed [{index}/{len(items)}] "
                f"{cache_key}: {exc}"
            )
            continue

        detail_cache[cache_key] = detail
        item["playlogDetail"] = detail
        fetched += 1
        if fetched % 10 == 0:
            save_detail_cache(detail_cache)
        time.sleep(DETAIL_DELAY)

    save_detail_cache(detail_cache)
    print("\n========== Detail Fetch Complete ==========")
    print(f"New details:    {fetched}")
    print(f"Reused details: {reused}")
    print(f"Failed details: {len(failed_ids)}")
    print(f"Cache total:    {len(detail_cache)}")
    return failed_ids


def sync_details_into_snapshots(detail_cache):
    updated_files = 0
    updated_records = 0

    for path in sorted(DATA_DIR.glob("*/maimai-playlog.json")):
        with path.open("r", encoding="utf-8") as f:
            snapshot = json.load(f)

        changed = False
        for item in snapshot.get("items", []):
            playlog_id = item.get("playlogApiId")
            if playlog_id is None:
                continue

            detail = detail_cache.get(str(playlog_id))
            if detail and item.get("playlogDetail") != detail:
                item["playlogDetail"] = detail
                changed = True
                updated_records += 1

        if changed:
            write_json_atomic(path, snapshot)
            updated_files += 1

    print(
        "Synced cached details into Playlog snapshots: "
        f"{updated_records} records across {updated_files} files"
    )
    return updated_files, updated_records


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
    raise_for_status(response)

    data = unwrap_response(response.json())

    user_name = data.get("userName")

    if not user_name:
        raise AuthenticationError("Could not retrieve the Solips username.")

    return {
        "userName": user_name,
    }


def get_latest_playlog_id():
    snapshots = sorted(
        DATA_DIR.glob("*/maimai-playlog.json"),
        key=lambda path: path.parent.name,
        reverse=True,
    )
    if not snapshots:
        return None

    with snapshots[0].open("r", encoding="utf-8") as file:
        snapshot = json.load(file)
    items = snapshot.get("items", [])
    if not items:
        return None

    playlog_id = items[0].get("playlogApiId")
    return str(playlog_id) if playlog_id is not None else None


def set_github_output(name, value):
    output_file = os.environ.get("GITHUB_OUTPUT")
    if not output_file:
        return
    with Path(output_file).open("a", encoding="utf-8") as file:
        file.write(f"{name}={value}\n")


def main(force=False):
    session = create_session()

    print("\nFetching maimai Playlog...")
    first_page = fetch_page(session, 1)

    if first_page.get("status") != "ready":
        raise RuntimeError(
            f"Playlog is not ready: {first_page.get('status')}"
        )

    first_items = list(first_page.get("items", []))
    latest_playlog_id = (
        str(first_items[0].get("playlogApiId"))
        if first_items and first_items[0].get("playlogApiId") is not None
        else None
    )
    previous_playlog_id = get_latest_playlog_id()

    if not first_items or (
        not force
        and latest_playlog_id is not None
        and latest_playlog_id == previous_playlog_id
    ):
        print("No new Playlog. Nothing was saved.")
        set_github_output("updated", "false")
        return

    total_pages = int(first_page["totalPages"])
    all_items = first_items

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

    print("\nFetching Solips profile...")
    profile = fetch_profile(session)
    print(f"Player: {profile['userName']}")

    detail_cache = load_detail_cache()
    failed_detail_ids = enrich_playlog_details(
        session,
        all_items,
        detail_cache,
    )

    fetched_at = now_eastern()
    result = {
        "fetchedAt": fetched_at.isoformat(),
        "profile": profile,
        "status": "ready",
        "totalPages": total_pages,
        "totalRecords": len(all_items),
        "items": all_items,
    }

    today = fetched_at.strftime("%Y%m%d")
    output_file = DATA_DIR / today / "maimai-playlog.json"
    write_json_atomic(output_file, result)
    sync_details_into_snapshots(detail_cache)

    print("\n========== Complete ==========")
    print(f"Pages: {total_pages}")
    print(f"Records: {len(all_items)}")
    print(f"Saved: {output_file}")
    set_github_output("updated", "true")
    if failed_detail_ids:
        raise RuntimeError(
            f"Failed to fetch details for {len(failed_detail_ids)} records. "
            "Successful details are saved; rerun to retry missing records."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--force",
        action="store_true",
        help="Fetch all pages even if the latest Playlog ID is unchanged.",
    )
    main(force=parser.parse_args().force)
