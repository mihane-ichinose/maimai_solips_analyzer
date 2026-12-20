
import json
from pathlib import Path
from collections import Counter

if __package__:
    from .time_utils import now_eastern
else:
    from time_utils import now_eastern

if __package__:
    from .rating_calculator import get_rating
else:
    from rating_calculator import get_rating


# ============================================================
# Paths
# ============================================================

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "data"
SONGS_FILE = DATA_DIR / "maimai-songs.json"

DIFFICULTY_MAP = {
    0: "unknown",
    1: "basic",
    2: "advanced",
    3: "expert",
    4: "master",
    5: "remaster",
    6: "utage",
}


# ============================================================
# Helpers
# ============================================================

def load_json(path: Path):
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as f:
        json.dump(
            data,
            f,
            ensure_ascii=False,
            indent=2
        )


def find_latest_playlog():
    """Find the latest dated Playlog snapshot."""

    candidates = []

    for date_dir in DATA_DIR.iterdir():
        if not date_dir.is_dir():
            continue

        playlog_file = date_dir / "maimai-playlog.json"

        if playlog_file.exists():
            candidates.append((date_dir.name, playlog_file))

    if not candidates:
        raise FileNotFoundError(
            f"No maimai-playlog.json found under {DATA_DIR}"
        )

    # Date folders use YYYYMMDD, so lexical sorting works.
    candidates.sort(key=lambda item: item[0], reverse=True)

    return candidates[0]


def normalize_song_id(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def get_difficulty_name(difficulty):
    try:
        return DIFFICULTY_MAP.get(int(difficulty), "unknown")
    except (TypeError, ValueError):
        return "unknown"


def get_chart(song, difficulty_name):
    if not song:
        return None

    charts = song.get("charts") or []

    for chart in charts:
        if chart.get("difficulty") == difficulty_name:
            return chart

    return None


def calculate_achievement(score):
    """
    maimai achievement:
    1,000,000 score = 100.0000%
    """

    try:
        return round(int(score) / 10000, 4)
    except (TypeError, ValueError):
        return None


# ============================================================
# Main
# ============================================================

def main():

    if not SONGS_FILE.exists():
        raise FileNotFoundError(
            f"Song database not found: {SONGS_FILE}"
        )

    date, playlog_file = find_latest_playlog()

    output_file = (
        playlog_file.parent / "maimai-enriched-playlog.json"
    )

    print(f"Using Playlog: {playlog_file}")
    print(f"Using Songs:   {SONGS_FILE}")

    # --------------------------------------------------------
    # Load data
    # --------------------------------------------------------

    playlog_data = load_json(playlog_file)
    songs_data = load_json(SONGS_FILE)

    records = playlog_data.get("items", [])

    # Support either a list or a dictionary keyed by song ID.
    if isinstance(songs_data, dict):
        songs = list(songs_data.values())
    elif isinstance(songs_data, list):
        songs = songs_data
    else:
        raise ValueError("Unexpected song database format")

    # --------------------------------------------------------
    # Build song lookup
    # --------------------------------------------------------

    song_lookup = {}

    for song in songs:
        song_id = normalize_song_id(song.get("song_id"))

        if song_id is not None:
            song_lookup[song_id] = song

    # --------------------------------------------------------
    # Enrich records
    # --------------------------------------------------------

    enriched = []

    unmatched_songs = Counter()
    missing_charts = Counter()

    for record in records:

        info = record.get("info") or {}

        music_id = normalize_song_id(
            info.get("musicId")
        )

        difficulty = info.get("difficulty")

        difficulty_name = get_difficulty_name(
            difficulty
        )

        song = song_lookup.get(music_id)

        chart = get_chart(
            song,
            difficulty_name
        )

        if song is None:
            unmatched_songs[music_id] += 1

        elif chart is None:
            missing_charts[
                f"chart:{difficulty}:{difficulty_name}"
            ] += 1

        achievement = calculate_achievement(info.get("score"))
        internal_level = chart.get("internal_level") if chart else None
        rating = (
            get_rating(float(achievement), float(internal_level))
            if achievement is not None and internal_level is not None
            else None
        )

        enriched_record = dict(record)

        enriched_record["difficulty_name"] = difficulty_name
        enriched_record["song"] = song
        enriched_record["chart"] = chart
        enriched_record["achievement"] = achievement
        enriched_record["rating"] = rating

        enriched.append(enriched_record)

    # --------------------------------------------------------
    # Save output
    # --------------------------------------------------------

    output_data = {
        "generatedAt": now_eastern().isoformat(),
        "sourceDate": date,
        "profile": playlog_data.get("profile", {}),
        "totalRecords": len(records),
        "matchedSongs": len(records) - sum(unmatched_songs.values()),
        "unmatchedSongs": sum(unmatched_songs.values()),
        "missingCharts": sum(missing_charts.values()),
        "items": enriched,
    }

    save_json(output_file, output_data)

    # --------------------------------------------------------
    # Report
    # --------------------------------------------------------

    print("\n========== Enrichment Complete ==========")

    print(f"Date:            {date}")
    print(f"Playlog records: {len(records)}")
    print(f"Matched songs:   {output_data['matchedSongs']}")
    print(f"Unmatched songs: {output_data['unmatchedSongs']}")
    print(f"Missing charts:  {output_data['missingCharts']}")

    print(f"\nSaved: {output_file}")

    if unmatched_songs:
        print("\n========== Unmatched Songs ==========")

        for music_id, count in unmatched_songs.most_common(20):
            print(f"musicId={music_id}, records={count}")

    if missing_charts:
        print("\n========== Missing Charts Breakdown ==========")

        for key, count in missing_charts.most_common():
            print(f"{key}: {count}")

    # --------------------------------------------------------
    # Missing chart samples
    # --------------------------------------------------------

    print("\n========== Missing Chart Samples ==========")

    shown = 0

    for record in enriched:

        if record["chart"] is not None:
            continue

        info = record.get("info") or {}
        song = record.get("song")

        available_charts = [
            chart.get("difficulty")
            for chart in (song.get("charts") or [])
        ] if song else []

        print({
            "musicId": info.get("musicId"),
            "difficulty": info.get("difficulty"),
            "difficulty_name": record.get("difficulty_name"),
            "song": song.get("name") if song else None,
            "available_charts": available_charts,
        })

        shown += 1

        if shown >= 20:
            break


if __name__ == "__main__":
    main()