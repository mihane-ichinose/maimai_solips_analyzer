import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests


PROJECT_DIR = Path(__file__).resolve().parent.parent
SONGS_FILE = PROJECT_DIR / "data" / "maimai-songs.json"
THUMBNAILS_DIR = PROJECT_DIR / "img" / "thumbnails"
JACKET_URL = "https://solips.app/images/maimai/jackets/{}.webp"
MAX_WORKERS = 4
MAX_ATTEMPTS = 3

thread_local = threading.local()


def get_session() -> requests.Session:
    if not hasattr(thread_local, "session"):
        session = requests.Session()
        session.headers.update({"User-Agent": "maimai-solips-analyzer"})
        thread_local.session = session
    return thread_local.session


def load_song_ids() -> list[int]:
    with SONGS_FILE.open("r", encoding="utf-8") as file:
        songs = json.load(file)

    if isinstance(songs, dict):
        song_records = songs.values()
    elif isinstance(songs, list):
        song_records = songs
    else:
        raise ValueError("Unexpected song database format")

    song_ids = set()
    for song in song_records:
        if not isinstance(song, dict):
            continue
        try:
            song_id = int(song.get("song_id"))
        except (TypeError, ValueError):
            continue
        if song_id > 0:
            song_ids.add(song_id)

    if not song_ids:
        raise ValueError(f"No song IDs found in {SONGS_FILE}")
    return sorted(song_ids)


def is_webp(path: Path) -> bool:
    try:
        with path.open("rb") as file:
            header = file.read(12)
    except FileNotFoundError:
        return False
    return header[:4] == b"RIFF" and header[8:12] == b"WEBP"


def download_thumbnail(song_id: int) -> tuple[str, int, str]:
    destination = THUMBNAILS_DIR / f"{song_id}.webp"
    if is_webp(destination):
        return "skipped", song_id, ""

    error_message = ""
    for attempt in range(MAX_ATTEMPTS):
        try:
            response = get_session().get(
                JACKET_URL.format(song_id),
                timeout=(10, 30),
            )
            response.raise_for_status()
            content = response.content
            if content[:4] != b"RIFF" or content[8:12] != b"WEBP":
                raise ValueError("Response is not a WebP image")

            temporary = destination.with_name(f".{destination.name}.tmp")
            temporary.write_bytes(content)
            temporary.replace(destination)
            return "downloaded", song_id, ""
        except (requests.RequestException, ValueError) as error:
            error_message = str(error)
            if attempt + 1 < MAX_ATTEMPTS:
                time.sleep(0.5 * (2**attempt))

    return "failed", song_id, error_message


def main() -> None:
    song_ids = load_song_ids()
    THUMBNAILS_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Downloading thumbnails for {len(song_ids)} songs to {THUMBNAILS_DIR}")

    counts = {"downloaded": 0, "skipped": 0}
    failures = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [
            executor.submit(download_thumbnail, song_id)
            for song_id in song_ids
        ]
        for completed, future in enumerate(as_completed(futures), start=1):
            status, song_id, error = future.result()
            if status == "failed":
                failures.append((song_id, error))
            else:
                counts[status] += 1

            if completed % 100 == 0 or completed == len(futures):
                print(
                    f"Progress: {completed}/{len(futures)} "
                    f"(downloaded {counts['downloaded']}, "
                    f"skipped {counts['skipped']}, "
                    f"failed {len(failures)})"
                )

    if failures:
        print("\nFailed song IDs:")
        for song_id, error in failures:
            print(f"  {song_id}: {error}")
        raise SystemExit(1)

    print(
        f"Complete: downloaded {counts['downloaded']}, "
        f"skipped {counts['skipped']}"
    )


if __name__ == "__main__":
    main()
