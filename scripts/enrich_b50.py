import json
import math
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "data"

# ==========================================
# B50 Configuration
# ==========================================

CURRENT_VERSION = "PRiSM PLUS"

B35_COUNT = 35
B15_COUNT = 15

# Old PRiSM-era formula: no AP/AP+ bonus.
AP_BONUS = 0

# Achievement threshold -> rating coefficient
RATING_TABLE = [
    (100.5, 22.4),
    (100.0, 21.6),
    (99.5, 21.1),
    (99.0, 20.8),
    (98.0, 20.3),
    (97.0, 20.0),
    (94.0, 16.8),
    (90.0, 15.2),
    (80.0, 13.6),
    (75.0, 12.0),
    (70.0, 11.2),
    (60.0, 9.6),
    (50.0, 8.0),
    (40.0, 6.4),
    (30.0, 4.8),
    (20.0, 3.2),
    (10.0, 1.6),
    (0.0, 0.0),
]

GRADE_TABLE = [
    (100.5, "SSS+"),
    (100.0, "SSS"),
    (99.5, "SS+"),
    (99.0, "SS"),
    (98.0, "S+"),
    (97.0, "S"),
    (94.0, "AAA"),
    (90.0, "AA"),
    (80.0, "A"),
    (75.0, "BBB"),
    (70.0, "BB"),
    (60.0, "B"),
    (50.0, "C"),
    (0.0, "D"),
]

COMBO_STATUS = {
    0: "UNKNOWN",
    1: "NONE",
    2: "FC",
    3: "FC+",
    4: "AP",
    5: "AP+",
}

# ==========================================
# Helpers
# ==========================================

def latest_snapshot():
    snapshots = sorted(
        [
            p for p in DATA_DIR.iterdir()
            if p.is_dir()
            and p.name.isdigit()
            and (p / "maimai-enriched-playlog.json").exists()
        ],
        reverse=True,
    )

    if not snapshots:
        raise FileNotFoundError(
            "No maimai-enriched-playlog.json found."
        )

    return snapshots[0]


def get_grade(achievement):
    for threshold, grade in GRADE_TABLE:
        if achievement >= threshold:
            return grade
    return "D"


def get_rating(achievement, internal_level):
    capped_achievement = min(achievement, 100.5)

    for threshold, coefficient in RATING_TABLE:
        if capped_achievement >= threshold:
            return math.floor(
                internal_level
                * coefficient
                * capped_achievement
                / 100
            )

    return 0


def get_song_version(song):
    return song.get("version") or "Unknown"


def load_json(path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


# ==========================================
# Load data
# ==========================================

snapshot = latest_snapshot()

playlog_path = snapshot / "maimai-enriched-playlog.json"
songs_path = DATA_DIR / "maimai-songs.json"

print("Using Playlog:", playlog_path)
print("Using Songs:  ", songs_path)

playlog_data = load_json(playlog_path)
songs_data = load_json(songs_path)

if isinstance(songs_data, dict):
    songs = list(songs_data.values())
else:
    songs = songs_data

song_lookup = {
    int(song["song_id"]): song
    for song in songs
    if isinstance(song, dict) and song.get("song_id") is not None
}

version_counts = Counter(
    song.get("version", "Unknown")
    for song in songs
    if isinstance(song, dict)
)

print("\n=== Available Versions ===")
for version, count in version_counts.most_common():
    print(f"{version}: {count}")

if CURRENT_VERSION not in version_counts:
    raise ValueError(
        f"\nCURRENT_VERSION '{CURRENT_VERSION}' not found "
        f"in song library.\n"
        f"Please update CURRENT_VERSION in this script."
    )

# ==========================================
# Build best record per chart
# ==========================================

best_charts = {}

items = playlog_data.get("items", [])

for record in items:
    info = record.get("info") or {}
    song_id = info.get("musicId")

    if song_id is None:
        continue

    song_id = int(song_id)

    song = song_lookup.get(song_id) or record.get("song") or {}

    if not song:
        continue

    difficulty = record.get("difficulty_name")

    if not difficulty:
        difficulty = (record.get("chart") or {}).get("difficulty")

    if not difficulty:
        continue

    chart = record.get("chart") or {}

    if not chart:
        chart = next(
            (
                c for c in song.get("charts", [])
                if c.get("difficulty") == difficulty
            ),
            {},
        )

    internal_level = chart.get("internal_level")

    if internal_level is None:
        continue

    achievement = record.get("achievement")

    if achievement is None:
        achievement = info.get("score", 0) / 10000

    achievement = float(achievement)
    internal_level = float(internal_level)

    rating = get_rating(achievement, internal_level)
    grade = get_grade(achievement)

    song_type = song.get("type", "unknown")
    version = get_song_version(song)

    # A chart is identified by song + type + difficulty.
    chart_key = (
        song_id,
        song_type,
        difficulty,
    )

    combo_code = info.get("comboStatus")

    entry = {
        "song_id": song_id,
        "song": song.get("name", "Unknown"),
        "artist": song.get("artist", "Unknown"),
        "type": song_type,
        "category": song.get("category"),
        "version": version,
        "difficulty": difficulty,
        "level": chart.get("level"),
        "internal_level": internal_level,
        "notes_designer": chart.get("notes_designer"),
        "max_notes": chart.get("max_notes"),
        "achievement": achievement,
        "grade": grade,
        "rating": rating,
        "combo_status": COMBO_STATUS.get(
            combo_code, f"UNKNOWN ({combo_code})"
        ),
        "combo_code": combo_code,
        "dx_score": info.get("dxScore", 0),
        "is_new_record": info.get("isNewRecord", False),
        "play_date": info.get("userPlayDate"),
        "playlog_id": record.get("playlogApiId"),
    }

    previous = best_charts.get(chart_key)

    # Keep the highest achievement for each chart.
    if (
        previous is None
        or entry["achievement"] > previous["achievement"]
        or (
            entry["achievement"] == previous["achievement"]
            and entry["rating"] > previous["rating"]
        )
    ):
        best_charts[chart_key] = entry

# ==========================================
# Split B35 and B15
# ==========================================

b15_candidates = []
b35_candidates = []

for entry in best_charts.values():
    if entry["version"] == CURRENT_VERSION:
        b15_candidates.append(entry)
    else:
        b35_candidates.append(entry)


def sort_charts(charts):
    return sorted(
        charts,
        key=lambda x: (
            x["rating"],
            x["achievement"],
            x["internal_level"],
        ),
        reverse=True,
    )


b35_candidates = sort_charts(b35_candidates)
b15_candidates = sort_charts(b15_candidates)

b35 = b35_candidates[:B35_COUNT]
b15 = b15_candidates[:B15_COUNT]

# Add ranking positions.
for index, entry in enumerate(b35, start=1):
    entry["position"] = index
    entry["group"] = "B35"

for index, entry in enumerate(b15, start=1):
    entry["position"] = index
    entry["group"] = "B15"

b50 = b35 + b15

# ==========================================
# Statistics
# ==========================================

b35_rating = sum(x["rating"] for x in b35)
b15_rating = sum(x["rating"] for x in b15)
total_rating = b35_rating + b15_rating

all_selected = b50

difficulty_counts = Counter(
    x["difficulty"] for x in all_selected
)

grade_counts = Counter(
    x["grade"] for x in all_selected
)

combo_counts = Counter(
    x["combo_status"] for x in all_selected
)

result = {
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "snapshot": snapshot.name,
    "algorithm": "PRiSM-era B50",
    "current_version": CURRENT_VERSION,
    "ap_bonus": AP_BONUS,
    "source_records": len(items),
    "unique_charts": len(best_charts),
    "b35": {
        "count": len(b35),
        "target": B35_COUNT,
        "rating": b35_rating,
        "charts": b35,
    },
    "b15": {
        "count": len(b15),
        "target": B15_COUNT,
        "rating": b15_rating,
        "charts": b15,
    },
    "b50": {
        "count": len(b50),
        "rating": total_rating,
        "average_rating": (
            round(total_rating / len(b50), 2)
            if b50 else 0
        ),
        "difficulty_distribution": dict(difficulty_counts),
        "grade_distribution": dict(grade_counts),
        "combo_distribution": dict(combo_counts),
        "charts": b50,
    },
    "candidates": {
        "b35_available": len(b35_candidates),
        "b15_available": len(b15_candidates),
    },
}

output_path = snapshot / "maimai-b50.json"

with output_path.open("w", encoding="utf-8") as f:
    json.dump(
        result,
        f,
        ensure_ascii=False,
        indent=2,
    )

# ==========================================
# Report
# ==========================================

print("\n========== B50 Enrichment Complete ==========")
print("Version:           ", CURRENT_VERSION)
print("Source records:    ", len(items))
print("Unique charts:     ", len(best_charts))

print("\nB35")
print("Available charts:  ", len(b35_candidates))
print("Selected charts:   ", len(b35))
print("Rating:            ", b35_rating)

print("\nB15")
print("Available charts:  ", len(b15_candidates))
print("Selected charts:   ", len(b15))
print("Rating:            ", b15_rating)

print("\nB50")
print("Selected charts:   ", len(b50))
print("Total Rating:      ", total_rating)
print(
    "Average Rating:   ",
    round(total_rating / len(b50), 2) if b50 else 0,
)

print("\nDifficulty Distribution:")
for name, count in difficulty_counts.most_common():
    print(f"  {name}: {count}")

print("\nGrade Distribution:")
for name, count in grade_counts.most_common():
    print(f"  {name}: {count}")

print("\nCombo Distribution:")
for name, count in combo_counts.most_common():
    print(f"  {name}: {count}")

print("\nOutput:", output_path)

if len(b35) < B35_COUNT or len(b15) < B15_COUNT:
    print("\nWARNING:")
    print("Not enough records to fill all 50 slots.")
    print("This is a Playlog-based B50, not a complete historical Best Score B50.")
