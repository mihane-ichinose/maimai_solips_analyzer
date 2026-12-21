from __future__ import annotations

import base64
import hashlib
import html
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote
from zipfile import ZipFile

import pandas as pd
import plotly.express as px
import requests
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

if __package__:
    from .time_utils import EASTERN_TIMEZONE, format_eastern_timestamp
else:
    from time_utils import EASTERN_TIMEZONE, format_eastern_timestamp


# ============================================================
# Configuration
# ============================================================

ROOT = Path(__file__).resolve().parents[1]
THUMBNAILS_DIR = ROOT / "img" / "thumbnails"

JACKET_URL = "https://solips.app/images/maimai/jackets/{}.webp"


@st.cache_data(ttl=900, show_spinner=False)
def sync_private_data(repo: str, branch: str, token: str) -> str:
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    cache_id = hashlib.sha256(f"{repo}@{branch}".encode()).hexdigest()[:16]
    data_root = Path(tempfile.gettempdir()) / "maimai-solips-data" / cache_id
    data_root.parent.mkdir(parents=True, exist_ok=True)
    archive_path = None
    downloaded_paths = set()
    archive_url = (
        f"https://api.github.com/repos/{repo}/zipball/"
        f"{quote(branch, safe='')}"
    )

    try:
        with tempfile.NamedTemporaryFile(
            dir=data_root.parent, suffix=".zip", delete=False
        ) as archive_file:
            archive_path = Path(archive_file.name)
            with requests.get(
                archive_url,
                headers=headers,
                timeout=(30, 180),
                stream=True,
            ) as response:
                response.raise_for_status()
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        archive_file.write(chunk)

        with ZipFile(archive_path) as archive:
            for entry in archive.infolist():
                if entry.is_dir():
                    continue
                archive_parts = PurePosixPath(entry.filename).parts
                if len(archive_parts) < 3 or archive_parts[0] in (".", ".."):
                    continue

                relative_path = PurePosixPath(*archive_parts[1:])
                if relative_path.is_absolute() or ".." in relative_path.parts:
                    raise ValueError("Invalid path in private data repository.")
                is_json = (
                    relative_path.parts[0] == "data"
                    and relative_path.suffix.lower() == ".json"
                )
                is_thumbnail = (
                    relative_path.parts[:2] == ("img", "thumbnails")
                    and relative_path.suffix.lower() == ".webp"
                )
                if not (is_json or is_thumbnail):
                    continue

                destination = data_root.joinpath(*relative_path.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as source, destination.open("wb") as target:
                    shutil.copyfileobj(source, target)
                downloaded_paths.add(relative_path.as_posix())
    finally:
        if archive_path is not None:
            archive_path.unlink(missing_ok=True)

    songs_path = data_root / "data" / "maimai-songs.json"
    if not songs_path.is_file():
        raise FileNotFoundError(
            "data/maimai-songs.json is missing from the private data repository."
        )

    for subdirectory, suffix in (("data", ".json"), ("img/thumbnails", ".webp")):
        existing_root = data_root / subdirectory
        if not existing_root.exists():
            continue
        for existing_path in existing_root.rglob(f"*{suffix}"):
            relative_path = existing_path.relative_to(data_root).as_posix()
            if relative_path not in downloaded_paths:
                existing_path.unlink()

    return str(data_root)


def get_private_data_root() -> Path:
    secret_names = ("DATA_REPO", "DATA_BRANCH", "DATA_REPO_TOKEN")
    try:
        configured = [name in st.secrets for name in secret_names]
    except StreamlitSecretNotFoundError:
        return ROOT
    if not any(configured):
        return ROOT
    if not all(configured):
        raise RuntimeError(
            "Configure DATA_REPO, DATA_BRANCH, and DATA_REPO_TOKEN "
            "together in Streamlit Secrets."
        )

    repo = str(st.secrets["DATA_REPO"])
    if len(repo.split("/")) != 2 or not all(repo.split("/")):
        raise ValueError("DATA_REPO must use the owner/repository format.")

    with st.spinner("Loading private score data and thumbnails..."):
        data_root = Path(sync_private_data(
            repo,
            str(st.secrets["DATA_BRANCH"]),
            str(st.secrets["DATA_REPO_TOKEN"]),
        ))
    return data_root


PRIVATE_DATA_ROOT = get_private_data_root()
DATA_DIR = PRIVATE_DATA_ROOT / "data"
SONGS_PATH = DATA_DIR / "maimai-songs.json"
THUMBNAILS_DIR = PRIVATE_DATA_ROOT / "img" / "thumbnails"


@st.cache_data(ttl=60, show_spinner=False)
def get_private_data_commit(repo: str, branch: str, token: str) -> str:
    response = requests.get(
        f"https://api.github.com/repos/{repo}/commits/{quote(branch, safe='')}",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        timeout=30,
    )
    response.raise_for_status()
    return str(response.json()["sha"])


@st.fragment(run_every=300)
def refresh_private_data_if_changed() -> None:
    secret_names = ("DATA_REPO", "DATA_BRANCH", "DATA_REPO_TOKEN")
    try:
        configured = [name in st.secrets for name in secret_names]
    except StreamlitSecretNotFoundError:
        return
    if not all(configured):
        return

    repo = str(st.secrets["DATA_REPO"])
    branch = str(st.secrets["DATA_BRANCH"])
    token = str(st.secrets["DATA_REPO_TOKEN"])
    try:
        commit_sha = get_private_data_commit(repo, branch, token)
    except requests.RequestException as error:
        print(f"Could not check the private data repository: {error}")
        return

    state_key = "_private_data_commit"
    previous_commit = st.session_state.get(state_key)
    if previous_commit is None:
        st.session_state[state_key] = commit_sha
        return
    if previous_commit == commit_sha:
        return

    sync_private_data.clear()
    st.session_state[state_key] = commit_sha
    st.rerun()


refresh_private_data_if_changed()

DIFFICULTY_MAP = {
    1: "BASIC", 2: "ADVANCED", 3: "EXPERT",
    4: "MASTER", 5: "Re:MASTER", 6: "UTAGE",
}
DIFFICULTY_ORDER = [
    "BASIC", "ADVANCED", "EXPERT", "MASTER", "Re:MASTER", "UTAGE",
]
DIFFICULTY_COLORS = {
    "BASIC": "#249b62", "ADVANCED": "#bd941b", "EXPERT": "#c94343",
    "MASTER": "#7544b8", "Re:MASTER": "#bd69bd", "UTAGE": "#b83e62",
}
GRADE_ORDER = [
    "SSS+", "SSS", "SS+", "SS", "S+", "S",
    "AAA", "AA", "A", "BBB", "BB", "B", "C", "D",
]


# ============================================================
# Page configuration and CSS
# ============================================================

st.set_page_config(
    page_title="maimai DX Analyzer",
    page_icon="🎵",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1rem;
        padding-bottom: 2rem;
        max-width: 1800px;
    }

    div[data-testid="stMetric"] {
        background: rgba(128,128,128,0.08);
        border: 1px solid rgba(128,128,128,0.15);
        padding: 12px 14px;
        border-radius: 12px;
    }

    .rating-card-link {
        display: block;
        width: 100%;
        text-decoration: none !important;
        color: inherit !important;
        border-radius: 10px;
        outline: none;
    }

    .rating-card {
        container-type: inline-size;
        width: 100%;
        aspect-ratio: 1.55 / 1;
        box-sizing: border-box;
        border-radius: 10px;
        padding: 4%;
        color: white;
        overflow: hidden;
        box-shadow: 0 2px 5px rgba(0,0,0,.2);
        transition:
            transform 180ms ease,
            box-shadow 180ms ease,
            filter 180ms ease,
            outline-color 180ms ease;
        outline: 1px solid transparent;
        outline-offset: 1px;
    }

    .rating-card-link:hover .rating-card {
        transform: translateY(-5px);
        box-shadow: 0 12px 28px rgba(0,0,0,.32);
        filter: brightness(1.08);
        outline-color: rgba(255,255,255,.72);
    }

    .rating-card-link:active .rating-card {
        transform: translateY(-1px) scale(.99);
    }

    .rating-card * {
        color: white !important;
        box-sizing: border-box;
    }

    .rating-card-top {
        display: flex;
        justify-content: space-between;
        align-items: center;
        height: 13%;
        margin-bottom: 2%;
    }

    .rating-card-type {
        background: rgba(255,255,255,.95);
        color: #d83c45 !important;
        border-radius: 4px;
        padding: 1% 3%;
        font-size: 3.2cqw;
        font-weight: 900;
        letter-spacing: .3px;
    }

    .rating-card-constant {
        background: rgba(0,0,0,.25);
        border-radius: 5px;
        padding: 1% 3%;
        font-size: 5cqw;
        font-weight: 900;
    }

    .rating-card-song {
        font-size: 5.5cqw;
        font-weight: 900;
        line-height: 1.3;
        height: 14%;
        overflow: hidden;
        white-space: nowrap;
        text-overflow: ellipsis;
        margin-bottom: 2%;
    }

    .rating-card-content {
        display: flex;
        gap: 4%;
        height: 65%;
        align-items: center;
    }

    .rating-card img,
    .rating-card-no-image {
        flex: 0 0 42%;
        width: 42%;
        height: auto;
        aspect-ratio: 1 / 1;
        object-fit: cover;
        border-radius: 4px;
        background: rgba(0,0,0,.2);
    }

    .rating-card-no-image {
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 3.5cqw;
    }

    .rating-card-info {
        flex: 1;
        min-width: 0;
        height: 90%;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
    }

    .rating-card-badges {
        display: flex;
        align-items: center;
        gap: 3%;
        font-size: 6.5cqw;
        font-weight: 1000;
        min-width: 0;
        overflow: hidden;
    }

    .rating-card-grade {
        font-size: inherit;
        font-weight: 1000;
        white-space: nowrap;
        -webkit-text-stroke: .7px #000;
        paint-order: stroke fill;
    }

    .grade-yellow { color: #FFD84A !important; }
    .grade-blue { color: #55BFFF !important; }
    .grade-red { color: #FF5555 !important; }

    .rating-card-combo {
        color: #66ed9b !important;
        white-space: nowrap;
        font-size: .78em;
        font-weight: 900;
    }

    .rating-card-achievement {
        font-size: 5.8cqw;
        font-weight: 900;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }

    .rating-card-bottom {
        display: flex;
        justify-content: space-between;
        align-items: flex-end;
        gap: 2%;
    }

    .rating-card-difficulty {
        font-size: 4.8cqw;
        font-weight: 900;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }

    .rating-card-rating {
        font-size: 9cqw;
        line-height: 1;
        font-weight: 1000;
        white-space: nowrap;
    }

    .rating-section {
        margin-top: 12px;
        margin-bottom: 8px;
    }

    @media (max-width: 600px) {
        .block-container {
            padding-left: 8px;
            padding-right: 8px;
        }
    }

    .record-info-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 12px;
        margin: 16px 0 28px;
    }

    .record-info-card {
        background: rgba(128,128,128,.06);
        border: 1px solid rgba(128,128,128,.15);
        border-radius: 10px;
        padding: 14px 16px;
        min-width: 0;
    }

    .record-info-label {
        color: #999;
        font-size: 13px;
        margin-bottom: 8px;
    }

    .record-info-value {
        font-size: 16px;
        font-weight: 600;
        overflow-wrap: anywhere;
    }

    .judge-matrix-wrapper {
        width: 100%;
        overflow-x: auto;
        margin-top: 12px;
    }

    .judge-matrix {
        width: 100%;
        border-collapse: separate;
        border-spacing: 0;
        border-radius: 12px;
        overflow: hidden;
        background: rgba(128,128,128,.06);
        border: 1px solid rgba(128,128,128,.16);
    }

    .judge-matrix th {
        padding: 15px 10px;
        text-align: center;
        font-size: 13px;
        font-weight: 700;
        white-space: nowrap;
        background: rgba(128,128,128,.12);
        border-bottom: 1px solid rgba(128,128,128,.18);
    }

    .judge-matrix th:first-child,
    .judge-matrix .note-type {
        text-align: left;
        padding-left: 18px;
    }

    .judge-matrix td {
        padding: 17px 10px;
        text-align: center;
        border-bottom: 1px solid rgba(128,128,128,.12);
    }

    .judge-matrix tr:last-child td { border-bottom: none; }

    .judge-matrix .note-type {
        font-size: 15px;
        font-weight: 700;
    }

    .judge-number {
        font-size: 19px;
        font-weight: 800;
        font-variant-numeric: tabular-nums;
    }

    .judge-summary-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 12px;
        margin-top: 16px;
    }

    .judge-summary-card {
        padding: 16px;
        border-radius: 10px;
        background: rgba(128,128,128,.08);
        border: 1px solid rgba(128,128,128,.15);
        min-width: 0;
    }

    .judge-summary-label {
        font-size: 13px;
        opacity: .75;
        margin-bottom: 8px;
    }

    .judge-summary-value {
        font-size: 26px;
        font-weight: 800;
        font-variant-numeric: tabular-nums;
    }

    @media (max-width: 700px) {
        .record-info-grid,
        .judge-summary-grid {
            grid-template-columns: repeat(2, minmax(0, 1fr));
        }
        .judge-matrix th { font-size: 11px; padding: 12px 6px; }
        .judge-matrix td { padding: 13px 6px; }
        .judge-number { font-size: 15px; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ============================================================
# Helpers
# ============================================================

def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value) if value is not None else default
    except (ValueError, TypeError):
        return default


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value) if value is not None else default
    except (ValueError, TypeError):
        return default


def extract_playlog_detail_payload(playlog_detail: Any) -> dict:
    if isinstance(playlog_detail, list):
        playlog_detail = playlog_detail[0] if playlog_detail else {}
    if not isinstance(playlog_detail, dict):
        return {}

    if "result" not in playlog_detail:
        return playlog_detail

    result = playlog_detail.get("result")
    if not isinstance(result, dict):
        return {}
    data = result.get("data")
    if not isinstance(data, dict):
        return {}
    payload = data.get("json")
    return payload if isinstance(payload, dict) else {}


def format_number(value: Any) -> str:
    return f"{safe_int(value):,}"


def get_display_level(internal_level: Any) -> str:
    if internal_level is None or pd.isna(internal_level):
        return "?"
    value = round(float(internal_level), 1)
    base_level = int(value)
    if base_level >= 7 and value - base_level >= 0.6:
        return f"{base_level}+"
    return str(base_level)


def get_difficulty(value: Any) -> str:
    if isinstance(value, str):
        normalized = value.strip().lower()
        mapping = {
            "basic": "BASIC",
            "advanced": "ADVANCED",
            "expert": "EXPERT",
            "master": "MASTER",
            "remaster": "Re:MASTER",
            "re:master": "Re:MASTER",
            "utage": "UTAGE",
        }
        if normalized in mapping:
            return mapping[normalized]
        try:
            value = int(value)
        except (ValueError, TypeError):
            return value.upper()
    try:
        return DIFFICULTY_MAP.get(int(value), "UNKNOWN")
    except (ValueError, TypeError):
        return "UNKNOWN"


def get_grade(achievement: float) -> str:
    if achievement >= 100.5: return "SSS+"
    if achievement >= 100: return "SSS"
    if achievement >= 99.5: return "SS+"
    if achievement >= 99: return "SS"
    if achievement >= 98: return "S+"
    if achievement >= 97: return "S"
    if achievement >= 94: return "AAA"
    if achievement >= 90: return "AA"
    if achievement >= 80: return "A"
    if achievement >= 75: return "BBB"
    if achievement >= 70: return "BB"
    if achievement >= 60: return "B"
    if achievement >= 50: return "C"
    return "D"


def get_combo_label(value: Any) -> str:
    if value is None:
        return ""
    value = str(value).strip().upper()
    mapping = {
        "0": "", "1": "", "2": "FC", "3": "FC+",
        "NONE": "", "FC": "FC",
        "MAIMAI_COMBO_STATUS_NONE": "",
        "FULL_COMBO": "FC",
        "MAIMAI_COMBO_STATUS_FULL_COMBO": "FC",
        "FC+": "FC+", "FULL_COMBO_PLUS": "FC+",
        "MAIMAI_COMBO_STATUS_FULL_COMBO_PLUS": "FC+",
        "AP": "AP", "ALL_PERFECT": "AP",
        "MAIMAI_COMBO_STATUS_ALL_PERFECT": "AP",
        "AP+": "AP+", "ALL_PERFECT_PLUS": "AP+",
        "MAIMAI_COMBO_STATUS_ALL_PERFECT_PLUS": "AP+",
    }
    return mapping.get(value, value if value not in ("", "0") else "")


def get_song_name(record: dict) -> str:
    song = record.get("song") or {}
    info = record.get("info") or {}
    return (
        song.get("name")
        or record.get("song_name")
        or info.get("musicName")
        or "Unknown"
    )


def get_snapshots() -> list[Path]:
    if not DATA_DIR.exists():
        return []
    return sorted(
        [
            p for p in DATA_DIR.iterdir()
            if p.is_dir() and (p / "maimai-enriched-playlog.json").exists()
        ],
        key=lambda p: p.name,
        reverse=True,
    )


def format_play_date(value: Any) -> str:
    if pd.isna(value):
        return "—"
    return format_eastern_timestamp(value)


# ============================================================
# Song database
# ============================================================

@st.cache_data
def load_song_database(path_string: str) -> dict:
    path = Path(path_string)
    if not path.exists():
        return {}
    try:
        songs = read_json(path)
    except Exception as e:
        print(f"Failed to load song database: {e}")
        return {}

    if isinstance(songs, dict):
        song_items = []
        for key, value in songs.items():
            if isinstance(value, dict):
                item = dict(value)
                item.setdefault("song_id", key)
                song_items.append(item)
        songs = song_items

    if not isinstance(songs, list):
        print("Unexpected song database format.")
        return {}

    lookup = {}
    for song in songs:
        if not isinstance(song, dict):
            continue
        song_id = safe_int(song.get("song_id"))
        if not song_id:
            continue
        for chart in song.get("charts", []):
            if not isinstance(chart, dict):
                continue
            difficulty = get_difficulty(chart.get("difficulty"))
            lookup[(song_id, difficulty)] = {
                "type": song.get("type", ""),
                "name": song.get("name", ""),
                "artist": song.get("artist", ""),
                "version": song.get("version", ""),
                "level": chart.get("level"),
                "internal_level": chart.get("internal_level"),
                "max_notes": chart.get("max_notes"),
                "notes_designer": chart.get("notes_designer"),
            }

    print(f"Loaded {len(lookup)} chart entries from song database.")
    return lookup


song_database = load_song_database(str(SONGS_PATH))


# ============================================================
# Playlog
# ============================================================

def flatten_record(record: dict) -> dict:
    info = record.get("info") or {}
    song = record.get("song") or {}
    chart = record.get("chart") or {}
    judge = record.get("judge") or {}
    detail_payload = extract_playlog_detail_payload(
        record.get("playlogDetail")
    )
    detail_info = detail_payload.get("info")
    if not isinstance(detail_info, dict):
        detail_info = {}
    track = info.get("track")
    if track is None:
        track = detail_info.get("track")

    difficulty = get_difficulty(
        record.get("difficulty_name")
        or chart.get("difficulty")
        or info.get("difficulty")
    )
    achievement = safe_float(
        record.get("achievement"),
        safe_float(info.get("achievement")),
    )

    return {
        "song": get_song_name(record),
        "music_id": safe_int(info.get("musicId")),
        "artist": song.get("artist", ""),
        "type": song.get("type", ""),
        "category": song.get("category", ""),
        "version": song.get("version", ""),
        "difficulty": difficulty,
        "level": get_display_level(chart.get("internal_level")),
        "internal_level": safe_float(chart.get("internal_level"), None),
        "achievement": achievement,
        "score": safe_int(info.get("score")),
        "dx_score": safe_int(info.get("dxScore")),
        "rating": safe_int(record.get("rating")),
        "grade": get_grade(achievement),
        "is_new_record": bool(info.get("isNewRecord")),
        "is_dx_record": bool(info.get("isDxRecord")),
        "combo_status": info.get("comboStatus"),
        "sync_status": info.get("syncStatus"),
        "play_date": info.get("userPlayDate", ""),
        "track": track,
        "max_notes": chart.get("max_notes"),
        "notes_designer": chart.get("notes_designer", ""),
        "judge": judge,
        "playlog_api_id": record.get("playlogApiId"),
        "playlog_detail": record.get("playlogDetail"),
    }


def load_playlog(path: Path) -> tuple[dict, pd.DataFrame]:
    data = read_json(path)
    records = data.get("items", [])

    source_path = path.with_name("maimai-playlog.json")
    source_paths = [source_path]
    source_paths.extend(
        candidate
        for candidate in sorted(
            path.parent.parent.glob("*/maimai-playlog.json"),
            reverse=True,
        )
        if candidate != source_path
    )
    missing_ids = {
        str(record["playlogApiId"])
        for record in records
        if not record.get("playlogDetail")
        and record.get("playlogApiId") is not None
    }
    detail_by_id = {}

    for candidate in source_paths:
        if not missing_ids or not candidate.exists():
            continue

        source_records = read_json(candidate).get("items", [])
        for source_record in source_records:
            playlog_id = source_record.get("playlogApiId")
            detail = source_record.get("playlogDetail")
            if (
                playlog_id is not None
                and str(playlog_id) in missing_ids
                and detail
            ):
                detail_by_id[str(playlog_id)] = detail
                missing_ids.remove(str(playlog_id))

    for record in records:
        if not record.get("playlogDetail"):
            playlog_id = record.get("playlogApiId")
            if playlog_id is not None:
                record["playlogDetail"] = detail_by_id.get(
                    str(playlog_id)
                )

    df = pd.DataFrame([flatten_record(record) for record in records])

    if not df.empty:
        df["play_date"] = pd.to_datetime(
            df["play_date"], errors="coerce", utc=True
        ).dt.tz_convert(EASTERN_TIMEZONE)
        for col in [
            "internal_level",
            "achievement",
            "score",
            "dx_score",
            "track",
        ]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return data, df


def build_rating_history(records: pd.DataFrame) -> pd.DataFrame:
    ordered_records = (
        records.dropna(subset=["play_date"])
        .sort_values("play_date", kind="stable")
        .reset_index(drop=True)
    )
    rating_points = []
    for record in ordered_records.itertuples(index=False):
        detail_payload = extract_playlog_detail_payload(
            record.playlog_detail
        )
        detail = detail_payload.get("detail")
        if not isinstance(detail, dict):
            continue

        before_rating = pd.to_numeric(
            detail.get("beforeRating"), errors="coerce"
        )
        after_rating = pd.to_numeric(
            detail.get("afterRating"), errors="coerce"
        )
        if (
            pd.isna(before_rating)
            or pd.isna(after_rating)
            or before_rating == after_rating
        ):
            continue

        rating_points.append(
            {
                "play_date": record.play_date,
                "rating": after_rating,
                "song": record.song,
                "difficulty": record.difficulty,
                "before_rating": before_rating,
                "after_rating": after_rating,
            }
        )

    history = pd.DataFrame(rating_points)
    if history.empty:
        return history

    history["rating"] = pd.to_numeric(history["rating"], errors="coerce")
    return (
        history.dropna(subset=["play_date", "rating"])
        .sort_values("play_date", kind="stable")
        .reset_index(drop=True)
    )


def build_daily_pc_counts(records: pd.DataFrame) -> pd.DataFrame:
    history = records.dropna(subset=["play_date"]).copy()
    history["track"] = pd.to_numeric(history["track"], errors="coerce")
    history = (
        history.sort_values("play_date", kind="stable")
        .reset_index(drop=True)
    )
    if history.empty:
        return pd.DataFrame(columns=["date", "pc", "songs", "duration"])

    session_ids = []
    session_id = -1
    previous_time: pd.Timestamp | None = None
    previous_track: int | None = None

    for record in history.itertuples(index=False):
        play_time = pd.Timestamp(record.play_date)
        track_value = pd.to_numeric(record.track, errors="coerce")
        track = None if pd.isna(track_value) else int(track_value)
        time_gap_seconds = (
            (play_time - previous_time).total_seconds()
            if previous_time is not None
            else 0
        )
        starts_new_session = (
            session_id < 0
            or time_gap_seconds > 30 * 60
            or (
                track is not None
                and (
                    track == 1
                    or (previous_track is not None and track <= previous_track)
                )
            )
        )
        if starts_new_session:
            session_id += 1
        session_ids.append(session_id)
        previous_time = play_time
        previous_track = track

    history["pc_session"] = session_ids
    history["date"] = (
        history["play_date"]
        .dt.tz_convert(EASTERN_TIMEZONE)
        .dt.tz_localize(None)
        .dt.date
    )
    sessions = history.groupby("pc_session", as_index=False).agg(
        date=("date", "first"),
        songs=("song", "size"),
        first_play=("play_date", "min"),
        last_play=("play_date", "max"),
    )
    sessions["duration_seconds"] = (
        sessions["last_play"] - sessions["first_play"]
    ).dt.total_seconds()
    daily_pc = (
        sessions.groupby("date", as_index=False)
        .agg(
            pc=("pc_session", "size"),
            songs=("songs", "sum"),
            duration_seconds=("duration_seconds", "sum"),
        )
    )
    duration_minutes = daily_pc["duration_seconds"].floordiv(60).astype(int)
    daily_pc["duration"] = duration_minutes.map(
        lambda minutes: f"{minutes // 60}h{minutes % 60:02d}m"
    )
    return daily_pc.drop(columns="duration_seconds").sort_values(
        "date", kind="stable"
    ).reset_index(drop=True)


def build_music_id_lookup(records: list[dict]) -> dict:
    lookup = {}
    for record in records:
        info = record.get("info") or {}
        chart = record.get("chart") or {}
        music_id = safe_int(info.get("musicId"))
        song_name = get_song_name(record)
        difficulty = get_difficulty(
            record.get("difficulty_name")
            or chart.get("difficulty")
            or info.get("difficulty")
        )
        if music_id and song_name:
            lookup[(song_name, difficulty)] = music_id
    return lookup


# ============================================================
# B50 processing
# ============================================================

def load_b50(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return read_json(path)
    except Exception as e:
        st.error(f"Failed to read B50 JSON: {e}")
        return None


def get_b50_charts(
    section: dict | None,
    music_id_lookup: dict,
) -> pd.DataFrame:
    if not section:
        return pd.DataFrame()

    rows = []
    for chart in section.get("charts", []):
        song_name = chart.get("song") or chart.get("name") or "Unknown"
        difficulty = get_difficulty(chart.get("difficulty"))

        music_id = safe_int(
            chart.get("music_id")
            or chart.get("musicId")
            or chart.get("musicID")
        )
        if not music_id:
            music_id = music_id_lookup.get((song_name, difficulty), 0)

        chart_type = (
            chart.get("type") or chart.get("song_type") or ""
        )
        song_id = safe_int(chart.get("song_id") or chart.get("songId"))
        db_info = song_database.get((song_id, difficulty), {})

        if not chart_type:
            chart_type = db_info.get("type", "")
        chart_type = str(chart_type).strip().lower()

        if chart_type in ("dx", "deluxe"):
            type_label = "DX"
        elif chart_type in ("std", "standard", "standard chart"):
            type_label = "STD"
        else:
            type_label = "?"

        achievement = safe_float(chart.get("achievement"))
        rows.append({
            "rank": chart.get("rank"),
            "song": song_name,
            "song_id": song_id,
            "playlog_id": chart.get("playlog_id"),
            "music_id": music_id,
            "artist": chart.get("artist") or db_info.get("artist", ""),
            "version": chart.get("version") or db_info.get("version", ""),
            "type": chart_type,
            "type_label": type_label,
            "difficulty": difficulty,
            "level": get_display_level(chart.get("internal_level")),
            "internal_level": safe_float(
                chart.get("internal_level")
                if chart.get("internal_level") is not None
                else db_info.get("internal_level")
            ),
            "achievement": achievement,
            "rating": safe_int(chart.get("rating")),
            "grade": chart.get("grade") or get_grade(achievement),
            "combo": get_combo_label(
                chart.get("combo_status")
                or chart.get("combo")
                or chart.get("combo_status_label")
            ),
            "combo_code": chart.get("combo_code"),
            "dx_score": chart.get("dx_score", chart.get("dxScore")),
            "max_notes": chart.get("max_notes", db_info.get("max_notes")),
            "notes_designer": chart.get(
                "notes_designer", db_info.get("notes_designer", "")
            ),
        })

    df = pd.DataFrame(rows)
    if not df.empty:
        df["difficulty"] = pd.Categorical(
            df["difficulty"],
            categories=DIFFICULTY_ORDER,
            ordered=True,
        )
        df = df.sort_values(
            ["rating", "achievement"],
            ascending=[False, False],
        ).reset_index(drop=True)
        if "rank" not in df.columns or df["rank"].isna().all():
            df["rank"] = range(1, len(df) + 1)
    return df


# ============================================================
# Rating card renderer
# ============================================================

def make_grade_html(grade: str) -> str:
    if grade in ("SSS", "SSS+"):
        colors = ["yellow", "blue", "red"]
        if grade == "SSS+":
            colors.append("yellow")
        return "".join(
            f'<span class="grade-{color}">{html.escape(char)}</span>'
            for char, color in zip(grade, colors)
        )
    return (
        f'<span class="grade-yellow">{html.escape(grade)}</span>'
    )


def get_jacket_src(music_id: int) -> str:
    jacket_path = THUMBNAILS_DIR / f"{music_id}.webp"
    if jacket_path.is_file():
        image_data = base64.b64encode(jacket_path.read_bytes()).decode("ascii")
        return f"data:image/webp;base64,{image_data}"
    return JACKET_URL.format(music_id)


def render_rating_cards(df: pd.DataFrame, columns: int = 3):
    if df.empty:
        st.info("No charts available.")
        return

    for start in range(0, len(df), columns):
        batch = df.iloc[start:start + columns]
        card_columns = st.columns(columns, gap="small")

        for col, (_, chart) in zip(card_columns, batch.iterrows()):
            with col:
                music_id = safe_int(chart.get("music_id"))
                difficulty = str(chart.get("difficulty"))
                color = DIFFICULTY_COLORS.get(difficulty, "#666666")
                song_name = html.escape(str(chart.get("song", "Unknown")))
                type_label = html.escape(str(chart.get("type_label", "?")))
                grade_html = make_grade_html(str(chart.get("grade", "")))
                combo = html.escape(str(chart.get("combo", "")))
                rating = safe_int(chart.get("rating"))

                # Keep displaying the chart constant (Internal Level) on B50 cards.
                internal_level = chart.get("internal_level")
                level_text = (
                    f"{safe_float(internal_level):.1f}"
                    if pd.notna(internal_level) else "?"
                )
                achievement_text = (
                    f"{safe_float(chart.get('achievement')):.4f}%"
                )

                if music_id:
                    image_html = (
                        f'<img src="{get_jacket_src(music_id)}" '
                        f'alt="{song_name}" loading="lazy">'
                    )
                else:
                    image_html = (
                        '<div class="rating-card-no-image">No Jacket</div>'
                    )

                card_html = f"""
                <div class="rating-card" style="background:{color};">
                    <div class="rating-card-top">
                        <span class="rating-card-type">{type_label}</span>
                        <span class="rating-card-constant">{level_text}</span>
                    </div>
                    <div class="rating-card-song">{song_name}</div>
                    <div class="rating-card-content">
                        {image_html}
                        <div class="rating-card-info">
                            <div class="rating-card-badges">
                                <span class="rating-card-grade">{grade_html}</span>
                                <span class="rating-card-combo">{combo}</span>
                            </div>
                            <div class="rating-card-achievement">
                                {achievement_text}
                            </div>
                            <div class="rating-card-bottom">
                                <span class="rating-card-difficulty">
                                    {html.escape(difficulty)}
                                </span>
                                <span class="rating-card-rating">{rating}</span>
                            </div>
                        </div>
                    </div>
                </div>
                """

                # playlog_id in B50 JSON maps to Playlog playlogApiId.
                playlog_id = chart.get("playlog_id")
                if playlog_id:
                    href = (
                        f"?view=records&record_id="
                        f"{quote(str(playlog_id), safe='')}"
                    )
                    st.html(
                        f'<a class="rating-card-link" '
                        f'href="{html.escape(href, quote=True)}" '
                        f'title="Open this Playlog record">'
                        f'{card_html}</a>'
                    )
                else:
                    st.html(card_html)


# ============================================================
# B50 PNG export (unchanged card content; no click behavior in PNG)
# ============================================================

def export_b50_png(
    b35_df: pd.DataFrame,
    b15_df: pd.DataFrame,
    snapshot: str,
    b35_rating: int,
    b15_rating: int,
    total_rating: int,
    player_name: str,
) -> bytes:
    from playwright.sync_api import sync_playwright

    def render_card(chart: Any) -> str:
        music_id = safe_int(chart.get("music_id"))
        difficulty = str(chart.get("difficulty", ""))
        color = DIFFICULTY_COLORS.get(difficulty, "#666666")
        song_name = html.escape(str(chart.get("song", "Unknown")))
        type_label = html.escape(str(chart.get("type_label", "?")))
        grade_html = make_grade_html(str(chart.get("grade", "")))
        combo = html.escape(str(chart.get("combo", "")))
        rating = safe_int(chart.get("rating"))

        internal_level = chart.get("internal_level")
        level_text = (
            f"{safe_float(internal_level):.1f}"
            if pd.notna(internal_level) else "?"
        )
        achievement_text = (
            f"{safe_float(chart.get('achievement')):.4f}%"
        )

        if music_id:
            image_html = (
                f'<img src="{get_jacket_src(music_id)}" alt="{song_name}">'
            )
        else:
            image_html = '<div class="rating-card-no-image">No Jacket</div>'

        return f"""
        <div class="rating-card" style="background:{color}">
            <div class="rating-card-top">
                <span class="rating-card-type">{type_label}</span>
                <span class="rating-card-constant">{level_text}</span>
            </div>
            <div class="rating-card-song">{song_name}</div>
            <div class="rating-card-content">
                {image_html}
                <div class="rating-card-info">
                    <div class="rating-card-badges">
                        <span class="rating-card-grade">{grade_html}</span>
                        <span class="rating-card-combo">{combo}</span>
                    </div>
                    <div class="rating-card-achievement">{achievement_text}</div>
                    <div class="rating-card-bottom">
                        <span class="rating-card-difficulty">
                            {html.escape(difficulty)}
                        </span>
                        <span class="rating-card-rating">{rating}</span>
                    </div>
                </div>
            </div>
        </div>
        """

    def render_section(title: str, df: pd.DataFrame) -> str:
        cards = "".join(render_card(row) for _, row in df.iterrows())
        return f"""
        <section>
            <h2>{html.escape(title)}</h2>
            <div class="card-grid">{cards}</div>
        </section>
        """

    document = f"""
    <!DOCTYPE html>
    <html>
    <head>
    <meta charset="UTF-8">
    <style>
        * {{ box-sizing: border-box; }}
        body {{
            margin: 0; padding: 36px; background: #171717; color: white;
            font-family: Arial, "Noto Sans SC", sans-serif; width: 1800px;
        }}
        .header {{
            margin-bottom: 28px; padding-bottom: 20px;
            border-bottom: 1px solid #444;
        }}
        h1 {{ font-size: 38px; margin: 0 0 12px; }}
        .summary {{ font-size: 22px; color: #ccc; }}
        h2 {{ font-size: 28px; margin: 28px 0 18px; }}
        .card-grid {{
            display: grid;
            grid-template-columns: repeat(5, minmax(0, 1fr));
            gap: 14px;
        }}
        .rating-card {{
            container-type: inline-size; width: 100%; aspect-ratio: 1.55 / 1;
            border-radius: 10px; padding: 4%; color: white; overflow: hidden;
        }}
        .rating-card * {{ box-sizing: border-box; color: white; }}
        .rating-card-top {{
            display: flex; justify-content: space-between; align-items: center;
            height: 13%; margin-bottom: 2%;
        }}
        .rating-card-type {{
            background: rgba(255,255,255,.95); color: #d83c45 !important;
            border-radius: 4px; padding: 1% 3%; font-size: 3.2cqw;
            font-weight: 900;
        }}
        .rating-card-constant {{
            background: rgba(0,0,0,.25); border-radius: 5px;
            padding: 1% 3%; font-size: 5cqw; font-weight: 900;
        }}
        .rating-card-song {{
            font-size: 5.5cqw; font-weight: 900; line-height: 1.3;
            height: 14%; overflow: hidden; white-space: nowrap;
            text-overflow: ellipsis; margin-bottom: 2%;
        }}
        .rating-card-content {{
            display: flex; gap: 4%; height: 65%; align-items: center;
        }}
        .rating-card img, .rating-card-no-image {{
            flex: 0 0 42%; width: 42%; height: auto; aspect-ratio: 1 / 1;
            object-fit: cover; border-radius: 4px; background: rgba(0,0,0,.2);
        }}
        .rating-card-no-image {{
            display: flex; align-items: center; justify-content: center;
            font-size: 3.5cqw;
        }}
        .rating-card-info {{
            flex: 1; min-width: 0; height: 90%; display: flex;
            flex-direction: column; justify-content: space-between;
        }}
        .rating-card-badges {{
            display: flex; align-items: center; gap: 3%; font-size: 6.5cqw;
            font-weight: 1000; min-width: 0; overflow: hidden;
        }}
        .rating-card-grade {{
            font-size: inherit; font-weight: 1000; white-space: nowrap;
            -webkit-text-stroke: .7px #000; paint-order: stroke fill;
        }}
        .grade-yellow {{ color: #FFD84A !important; }}
        .grade-blue {{ color: #55BFFF !important; }}
        .grade-red {{ color: #FF5555 !important; }}
        .rating-card-combo {{
            color: #66ed9b !important; white-space: nowrap;
            font-size: .78em; font-weight: 900;
        }}
        .rating-card-achievement {{
            font-size: 5.8cqw; font-weight: 900; white-space: nowrap;
            overflow: hidden; text-overflow: ellipsis;
        }}
        .rating-card-bottom {{
            display: flex; justify-content: space-between;
            align-items: flex-end; gap: 2%;
        }}
        .rating-card-difficulty {{
            font-size: 4.8cqw; font-weight: 900; white-space: nowrap;
            overflow: hidden; text-overflow: ellipsis;
        }}
        .rating-card-rating {{
            font-size: 9cqw; line-height: 1; font-weight: 1000;
            white-space: nowrap;
        }}
    </style>
    </head>
    <body>
        <div class="header">
            <h1>maimai DX — {html.escape(player_name)} — Best 50</h1>
            <div class="summary">
                Snapshot: {html.escape(snapshot)}
                &nbsp; | &nbsp; B50: {total_rating:,}
                &nbsp; | &nbsp; B35: {b35_rating:,}
                &nbsp; | &nbsp; B15: {b15_rating:,}
            </div>
        </div>
        {render_section("B35 — Previous Versions", b35_df)}
        {render_section("B15 — PRiSM PLUS", b15_df)}
    </body>
    </html>
    """

    with sync_playwright() as p:
        if not Path(p.chromium.executable_path).is_file():
            install = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "playwright",
                    "install",
                    "chromium",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if install.returncode != 0:
                details = (install.stderr or install.stdout).strip()
                raise RuntimeError(
                    "Playwright Chromium is missing and could not be "
                    "installed automatically. Run "
                    "`python -m playwright install chromium` in the app "
                    f"environment. {details}"
                )
            if not Path(p.chromium.executable_path).is_file():
                raise RuntimeError(
                    "Playwright Chromium installation completed, but its "
                    "executable is still missing."
                )

        browser = p.chromium.launch()
        page = browser.new_page(
            viewport={"width": 1800, "height": 1200},
            device_scale_factor=2,
        )
        page.set_content(document, wait_until="networkidle")
        page.wait_for_function(
            "Array.from(document.images).every(img => img.complete)"
        )
        png = page.locator("body").screenshot(
            type="png", animations="disabled"
        )
        browser.close()
    return png


def render_rating_summary(
    section: dict | None,
    df: pd.DataFrame,
    title: str,
):
    section = section or {}
    rating = safe_int(section.get("rating"))
    count = safe_int(section.get("count"), len(df))
    target = safe_int(section.get("target"), len(df))
    average = (
        safe_float(section.get("average_rating"))
        if section.get("average_rating") is not None
        else (df["rating"].mean() if not df.empty else 0)
    )

    c1, c2, c3 = st.columns(3)
    c1.metric(f"{title} Rating", format_number(rating))
    c2.metric("Charts", f"{count} / {target}" if target else count)
    c3.metric("Average Rating", f"{average:.2f}")


# ============================================================
# Load snapshot and sidebar
# ============================================================

snapshots = get_snapshots()
if not snapshots:
    st.error(
        "No enriched Playlog found. Check the private data repository "
        "configuration or run scripts/enrich_playlog.py."
    )
    st.stop()

st.sidebar.title("🎵 maimai DX Analyzer")

snapshot_names = [p.name for p in snapshots]
selected_snapshot = st.sidebar.selectbox(
    "Playlog Snapshot", snapshot_names, index=0
)
snapshot_dir = DATA_DIR / selected_snapshot
playlog_path = snapshot_dir / "maimai-enriched-playlog.json"
source_playlog_path = snapshot_dir / "maimai-playlog.json"
b50_path = snapshot_dir / "maimai-b50.json"

metadata, df_all = load_playlog(playlog_path)
source_metadata = (
    read_json(source_playlog_path) if source_playlog_path.is_file() else {}
)
fetched_at = source_metadata.get("fetchedAt")
if not isinstance(fetched_at, str):
    fetched_at = "Unknown"
profile = metadata.get("profile") or {}
player_name = profile.get("userName", "Unknown Player")
raw_playlog = metadata.get("items", [])
music_id_lookup = build_music_id_lookup(raw_playlog)
b50_data = load_b50(b50_path)

st.sidebar.caption(f"Records: {len(df_all):,}")
if b50_data:
    generated_at = format_eastern_timestamp(
        b50_data.get("generated_at") or "Unknown"
    )
    st.sidebar.caption(f"B50 generated: {generated_at}")
else:
    st.sidebar.warning("B50 JSON not found for this snapshot.")


# ============================================================
# Sidebar filters
# ============================================================

st.sidebar.divider()
st.sidebar.subheader("Playlog Filters")
df = df_all.copy()

if not df.empty:
    available_difficulties = [
        d for d in DIFFICULTY_ORDER
        if d in df["difficulty"].dropna().unique()
    ]
    selected_difficulties = st.sidebar.multiselect(
        "Difficulty",
        available_difficulties,
        default=available_difficulties,
    )
    if selected_difficulties:
        df = df[df["difficulty"].isin(selected_difficulties)]

    search_song = st.sidebar.text_input("Song name")
    if search_song:
        df = df[
            df["song"].str.contains(search_song, case=False, na=False)
        ]

    min_achievement = st.sidebar.number_input(
        "Minimum Achievement (%)",
        min_value=0.0,
        max_value=101.0,
        value=0.0,
        step=0.1,
    )
    df = df[df["achievement"] >= min_achievement]

    only_new_records = st.sidebar.checkbox(
        "Only New Records", value=False
    )
    if only_new_records:
        df = df[df["is_new_record"]]


# ============================================================
# Prepare B35 / B15
# ============================================================

b35_section = {}
b15_section = {}
b50_section = {}
b35_df = pd.DataFrame()
b15_df = pd.DataFrame()

if b50_data:
    b35_section = b50_data.get("b35", {})
    b15_section = b50_data.get("b15", {})
    b50_section = b50_data.get("b50", {})
    b35_df = get_b50_charts(b35_section, music_id_lookup)
    b15_df = get_b50_charts(b15_section, music_id_lookup)


# ============================================================
# Header and deep-link-aware navigation
# ============================================================

st.title(f"🎵 maimai DX Score Analyzer — {player_name}")
st.caption(
    f"Snapshot: {selected_snapshot} · "
    f"Last fetched: "
    f"{format_eastern_timestamp(fetched_at)}"
)

query_record_id = st.query_params.get("record_id")

# Consume the B50 deep-link parameter once. If it remains in the URL,
# every Streamlit rerun would force the radio back to Records and make
# the other navigation options appear unresponsive.
if query_record_id:
    st.session_state["main_view"] = "📋 Records"
    st.session_state["record_table_link_id"] = str(query_record_id)
    st.session_state["record_table_generation"] = (
        st.session_state.get("record_table_generation", 0) + 1
    )
    st.query_params["view"] = "records"
    del st.query_params["record_id"]
elif "main_view" not in st.session_state:
    query_view = st.query_params.get("view", "overview")
    st.session_state["main_view"] = {
        "overview": "📊 Overview",
        "b50": "🏆 B50",
        "records": "📋 Records",
    }.get(query_view, "📊 Overview")

# Button-style navigation. The active page uses Streamlit's primary button style.
nav_items = [
    ("📊 Overview", "overview"),
    ("🏆 B50", "b50"),
    ("📋 Records", "records"),
]
nav_columns = st.columns(3, gap="small")
for nav_column, (nav_label, nav_value) in zip(nav_columns, nav_items):
    if nav_column.button(
        nav_label,
        key=f"nav_{nav_value}",
        type="primary" if st.session_state["main_view"] == nav_label else "secondary",
        use_container_width=True,
    ):
        st.session_state["main_view"] = nav_label
        st.query_params["view"] = nav_value
        st.rerun()

selected_view_label = st.session_state["main_view"]
if (
    selected_view_label != "📋 Records"
    and st.session_state.get("record_table_link_id") is not None
):
    del st.session_state["record_table_link_id"]
    st.session_state["record_table_generation"] = (
        st.session_state.get("record_table_generation", 0) + 1
    )


# ============================================================
# Overview
# ============================================================

if selected_view_label == "📊 Overview":
    if df.empty:
        st.info("No records match the current filters.")
    else:
        st.subheader("Overview")
        daily_pc = build_daily_pc_counts(df_all)
        total_pc = int(daily_pc["pc"].sum()) if not daily_pc.empty else 0
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Total PC", format_number(total_pc))
        c2.metric("Total Plays", format_number(len(df)))
        c3.metric("Unique Songs", format_number(df["song"].nunique()))
        c4.metric("Average Achievement", f"{df['achievement'].mean():.4f}%")
        c5.metric("Best Achievement", f"{df['achievement'].max():.4f}%")

        st.divider()
        st.subheader("Achievement Distribution")
        rating_history = build_rating_history(df_all)
        if rating_history.empty:
            st.info("No detailed rating history is available for this snapshot.")
        else:
            fig = px.line(
                rating_history,
                x="play_date",
                y="rating",
                line_shape="linear",
                custom_data=[
                    "song",
                    "difficulty",
                    "before_rating",
                    "after_rating",
                ],
                title="Rating Progression (Rating Changes)",
                labels={
                    "play_date": "Play Time",
                    "rating": "Rating",
                },
            )
            fig.update_traces(
                hovertemplate=(
                    "<b>%{customdata[0]}</b> · %{customdata[1]}<br>"
                    "%{x|%Y-%m-%d %H:%M:%S}<br>"
                    "Before: %{customdata[2]:,.0f}<br>"
                    "After: %{customdata[3]:,.0f}<extra></extra>"
                )
            )
            fig.update_yaxes(tickformat=",d")
            st.plotly_chart(fig, use_container_width=True)

        c1, c2 = st.columns(2)

        with c1:
            fig = px.histogram(
                df, x="achievement", nbins=35,
                title="Achievement Histogram",
                labels={"achievement": "Achievement (%)"},
            )
            st.plotly_chart(fig, use_container_width=True)

        with c2:
            grade_counts = (
                df["grade"].value_counts()
                .reindex(GRADE_ORDER, fill_value=0)
                .reset_index()
            )
            grade_counts.columns = ["Grade", "Count"]
            grade_counts = grade_counts[grade_counts["Count"] > 0]
            fig = px.bar(
                grade_counts, x="Grade", y="Count",
                title="Grade Distribution",
                category_orders={"Grade": GRADE_ORDER},
                text="Count",
            )
            st.plotly_chart(fig, use_container_width=True)

        st.divider()
        st.subheader("Difficulty Analysis")
        c1, c2 = st.columns(2)

        difficulty_counts = (
            df["difficulty"].value_counts()
            .reindex(DIFFICULTY_ORDER, fill_value=0)
            .reset_index()
        )
        difficulty_counts.columns = ["Difficulty", "Count"]
        difficulty_counts = difficulty_counts[
            difficulty_counts["Count"] > 0
        ]

        with c1:
            fig = px.bar(
                difficulty_counts,
                x="Difficulty",
                y="Count",
                color="Difficulty",
                color_discrete_map=DIFFICULTY_COLORS,
                category_orders={"Difficulty": DIFFICULTY_ORDER},
                title="Plays by Difficulty",
                text="Count",
            )
            fig.update_layout(showlegend=False)
            st.plotly_chart(fig, use_container_width=True)

        with c2:
            avg_difficulty = (
                df.groupby("difficulty", observed=False)["achievement"]
                .mean()
                .reindex(DIFFICULTY_ORDER)
                .dropna()
                .reset_index()
            )
            fig = px.bar(
                avg_difficulty,
                x="difficulty",
                y="achievement",
                color="difficulty",
                color_discrete_map=DIFFICULTY_COLORS,
                category_orders={"difficulty": DIFFICULTY_ORDER},
                title="Average Achievement by Difficulty",
                labels={
                    "difficulty": "Difficulty",
                    "achievement": "Average Achievement (%)",
                },
            )
            fig.update_layout(showlegend=False)
            st.plotly_chart(fig, use_container_width=True)

        st.divider()
        st.subheader("Level Analysis")
        c1, c2 = st.columns(2)

        with c1:
            level_counts = (
                df.groupby("level", dropna=False)
                .size()
                .reset_index(name="count")
            )
            if not level_counts.empty:
                fig = px.bar(
                    level_counts, x="level", y="count",
                    title="Charts by Level",
                    labels={"level": "Level", "count": "Count"},
                )
                st.plotly_chart(fig, use_container_width=True)

        with c2:
            level_avg = (
                df.groupby("level", dropna=False)
                .agg(
                    achievement=("achievement", "mean"),
                    sort_level=("internal_level", "min"),
                )
                .reset_index()
            )
            if not level_avg.empty:
                # Keep display labels (e.g. 12 and 12+) but order them by
                # their actual chart constants instead of lexicographically.
                level_avg["level"] = (
                    level_avg["level"].fillna("?").astype(str)
                )
                level_avg = level_avg.sort_values(
                    ["sort_level", "level"],
                    na_position="last",
                    kind="stable",
                )
                level_order = level_avg["level"].tolist()
                fig = px.line(
                    level_avg,
                    x="level",
                    y="achievement",
                    markers=True,
                    category_orders={"level": level_order},
                    title="Average Achievement by Level",
                    labels={
                        "level": "Level",
                        "achievement": "Average Achievement (%)",
                    },
                )
                fig.update_xaxes(type="category")
                st.plotly_chart(fig, use_container_width=True)

        # Keep the precise Internal Level constant for this analysis.
        st.divider()
        st.subheader("Level & Constant Analysis")
        internal_df = df.dropna(
            subset=["internal_level", "achievement"]
        ).copy()

        if not internal_df.empty:
            fig = px.scatter(
                internal_df,
                x="internal_level",
                y="achievement",
                color="difficulty",
                color_discrete_map=DIFFICULTY_COLORS,
                category_orders={"difficulty": DIFFICULTY_ORDER},
                hover_name="song",
                hover_data=["internal_level", "score", "rating"],
                labels={
                    "internal_level": "Level Constant",
                    "achievement": "Achievement (%)",
                    "difficulty": "Difficulty",
                },
            )
            fig.update_layout(
                yaxis=dict(range=[80, 101.5], title="Achievement (%)"),
                xaxis_title="Level Constant",
                legend_title_text="Difficulty",
            )
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No records available for Level & Constant Analysis.")

        st.divider()
        st.subheader("Play History")
        if not daily_pc.empty:
            fig = px.bar(
                daily_pc,
                x="date",
                y="pc",
                custom_data=["songs", "duration"],
                title="Daily PC Count",
                labels={"date": "Date", "pc": "PC"},
            )
            fig.update_traces(
                hovertemplate=(
                    "Date: %{x|%Y-%m-%d}<br>"
                    "PC: %{y}<br>"
                    "Songs: %{customdata[0]}<br>"
                    "Duration: %{customdata[1]}<extra></extra>"
                )
            )
            fig.update_yaxes(dtick=1, tickformat=",d")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No play session data available.")

        st.divider()
        st.subheader("Top Achievements")
        top_records = (
            df.sort_values("achievement", ascending=False)[
                [
                    "song", "difficulty", "level", "achievement",
                    "grade", "play_date",
                ]
            ].head(15)
        )
        top_records["play_date"] = top_records["play_date"].map(
            format_play_date
        )
        st.dataframe(
            top_records, use_container_width=True, hide_index=True
        )


# ============================================================
# B50
# ============================================================

elif selected_view_label == "🏆 B50":
    if not b50_data:
        st.warning(
            "B50 data not found. Run scripts/enrich_b50.py first."
        )
    else:
        current_version = b50_data.get("current_version", "Unknown")
        generated_at = format_eastern_timestamp(
            b50_data.get("generated_at") or "Unknown"
        )
        st.subheader("🏆 Best 50 Rating")
        st.caption(
            f"Algorithm: {b50_data.get('algorithm', 'Unknown')} · "
            f"Current Version: {current_version} · "
            f"Generated: {generated_at}"
        )

        total_rating = safe_int(b50_section.get("rating"))
        b35_rating = safe_int(b35_section.get("rating"))
        b15_rating = safe_int(b15_section.get("rating"))
        average_rating = safe_float(b50_section.get("average_rating"))

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("B50 Rating", format_number(total_rating))
        c2.metric("B35 Rating", format_number(b35_rating))
        c3.metric("B15 Rating", format_number(b15_rating))
        c4.metric("Average Rating", f"{average_rating:.2f}")

        st.divider()
        st.subheader("🖼️ Export B50")
        if st.button(
            "Generate Full B50 PNG",
            key="export_b50_png",
            type="primary",
        ):
            try:
                with st.spinner("Rendering 50 cards into PNG..."):
                    png_data = export_b50_png(
                        b35_df=b35_df,
                        b15_df=b15_df,
                        snapshot=selected_snapshot,
                        b35_rating=b35_rating,
                        b15_rating=b15_rating,
                        total_rating=total_rating,
                        player_name=player_name,
                    )
                st.download_button(
                    "⬇️ Download B50 PNG",
                    data=png_data,
                    file_name=f"maimai-b50-{selected_snapshot}.png",
                    mime="image/png",
                    key="download_b50_png",
                )
                st.success("PNG generated successfully!")
            except Exception as e:
                st.error(f"PNG export failed: {e}")

        st.divider()
        st.subheader(f"📚 B35 — Previous Versions ({len(b35_df)})")
        st.caption("35 highest-rated charts from previous versions.")
        render_rating_summary(b35_section, b35_df, "B35")
        st.markdown(
            '<div class="rating-section"></div>',
            unsafe_allow_html=True,
        )
        render_rating_cards(b35_df, columns=5)

        st.divider()
        st.subheader(f"🆕 B15 — {current_version} ({len(b15_df)})")
        st.caption(f"15 highest-rated charts from {current_version}.")
        render_rating_summary(b15_section, b15_df, "B15")
        st.markdown(
            '<div class="rating-section"></div>',
            unsafe_allow_html=True,
        )
        render_rating_cards(b15_df, columns=5)

        st.divider()
        st.subheader("B50 Difficulty Distribution")
        combined_df = pd.concat(
            [b35_df, b15_df], ignore_index=True
        )
        if not combined_df.empty:
            difficulty_counts = (
                combined_df["difficulty"].value_counts()
                .reindex(DIFFICULTY_ORDER, fill_value=0)
                .reset_index()
            )
            difficulty_counts.columns = ["Difficulty", "Count"]
            difficulty_counts = difficulty_counts[
                difficulty_counts["Count"] > 0
            ]
            fig = px.pie(
                difficulty_counts,
                names="Difficulty",
                values="Count",
                color="Difficulty",
                color_discrete_map=DIFFICULTY_COLORS,
                title="B50 Difficulty Distribution",
            )
            st.plotly_chart(fig, use_container_width=True)

            fig = px.histogram(
                combined_df,
                x="rating",
                nbins=20,
                title="B50 Rating Distribution",
                labels={"rating": "Rating"},
            )
            st.plotly_chart(fig, use_container_width=True)


# ============================================================
# Records
# ============================================================

elif selected_view_label == "📋 Records":
    st.subheader("Playlog Records")

    # Keep the B50-linked record available even if it is filtered out.
    linked_record_id = st.session_state.get("record_table_link_id")
    records_df = df_all if linked_record_id else df
    st.caption(
        f"Showing {len(records_df):,} of {len(df_all):,} records."
    )

    if records_df.empty:
        st.info("No records match the current filters.")
    else:
        sort_options = {
            "Play Date (Newest)": ("play_date", False),
            "Play Date (Oldest)": ("play_date", True),
            "Achievement (Highest)": ("achievement", False),
            "Achievement (Lowest)": ("achievement", True),
            "Level (Highest)": ("internal_level", False),
            "Rating (Highest)": ("rating", False),
        }
        selected_sort = st.selectbox(
            "Sort Records", list(sort_options.keys())
        )
        sort_column, ascending = sort_options[selected_sort]
        sorted_df = records_df.sort_values(
            sort_column, ascending=ascending, na_position="last"
        ).reset_index(drop=True)

        default_index = 0
        linked_record_found = False
        if linked_record_id and "playlog_api_id" in sorted_df.columns:
            matches = sorted_df.index[
                sorted_df["playlog_api_id"].astype(str)
                == str(linked_record_id)
            ].tolist()
            if matches:
                default_index = matches[0]
                linked_record_found = True
            else:
                st.warning(
                    "Could not find the Playlog record linked from this B50 "
                    f"card: {linked_record_id}"
                )

        table_df = sorted_df
        if linked_record_found and default_index:
            table_df = pd.concat(
                [
                    sorted_df.iloc[[default_index]],
                    sorted_df.drop(index=default_index),
                ],
                ignore_index=True,
            )
            default_index = 0

        # Keep BOTH the game display level and exact internal constant.
        display_columns = [
            "song",
            "difficulty",
            "level",
            "internal_level",
            "achievement",
            "rating",
            "grade",
            "score",
            "dx_score",
            "is_new_record",
            "play_date",
        ]
        table_data = table_df[display_columns].copy()
        table_data["play_date"] = table_data["play_date"].map(
            format_play_date
        )
        table_key = (
            f"playlog_cell_records_{selected_snapshot}_"
            f"{st.session_state.get('record_table_generation', 0)}"
        )
        stored_selection = st.session_state.get(table_key, {}).get(
            "selection", {}
        )
        stored_cells = stored_selection.get("cells", [])
        highlighted_index = stored_cells[0][0] if stored_cells else default_index
        table_display = table_data.style.apply(
            lambda row: [
                "background-color: rgba(255, 75, 75, 0.18)"
                if row.name == highlighted_index
                else ""
                for _ in row
            ],
            axis=1,
        )

        column_config = {
            "song": st.column_config.TextColumn("Song", width="large"),
            "difficulty": st.column_config.TextColumn("Difficulty"),
            "achievement": st.column_config.NumberColumn(
                "Achievement", format="%.4f%%"
            ),
            "level": st.column_config.TextColumn("Level"),
            "internal_level": st.column_config.NumberColumn(
                "Internal Level", format="%.1f"
            ),
            "rating": st.column_config.NumberColumn("Rating"),
            "play_date": st.column_config.TextColumn("Play Date"),
        }

        table_state = st.dataframe(
            table_display,
            use_container_width=True,
            hide_index=True,
            key=table_key,
            on_select="rerun",
            selection_mode="single-cell",
            selection_default={
                "selection": {
                    "cells": [[default_index, display_columns[0]]]
                }
            },
            column_config=column_config,
        )

        csv_data = sorted_df[display_columns].copy()
        csv_data["play_date"] = csv_data["play_date"].map(format_play_date)
        csv = csv_data.to_csv(
            index=False
        ).encode("utf-8-sig")
        st.download_button(
            "⬇️ Download CSV",
            data=csv,
            file_name=f"maimai-records-{selected_snapshot}.csv",
            mime="text/csv",
        )

        st.subheader("Record Details")
        selected_cells = table_state.selection.cells
        selected_index = selected_cells[0][0] if selected_cells else default_index
        selected_record = table_df.iloc[selected_index]

        detail_payload = extract_playlog_detail_payload(
            selected_record.get("playlog_detail")
        )

        detail = detail_payload.get("detail") or {}
        detail_info = detail_payload.get("info") or {}

        c1, c2, c3, c4 = st.columns(4)
        c1.metric(
            "Achievement",
            f"{selected_record['achievement']:.4f}%",
        )
        c2.metric("Rating", format_number(selected_record["rating"]))
        c3.metric("DX Score", format_number(selected_record["dx_score"]))
        c4.metric("Grade", selected_record["grade"])

        record_details = [
            ("Song", selected_record["song"]),
            ("Artist", selected_record["artist"]),
            ("Difficulty", selected_record["difficulty"]),
            ("Level", selected_record["level"]),
            ("Internal Level", selected_record["internal_level"]),
            ("Version", selected_record["version"]),
            ("Notes Designer", selected_record["notes_designer"]),
            ("Play Date", format_play_date(selected_record["play_date"])),
            (
                "New Record",
                "Yes" if selected_record["is_new_record"] else "No",
            ),
            (
                "DX Record",
                "Yes" if selected_record["is_dx_record"] else "No",
            ),
            (
                "Combo",
                get_combo_label(
                    detail_info.get("comboStatus")
                    or selected_record.get("combo_status")
                ) or "—",
            ),
        ]

        detail_cards = ""
        for label, value in record_details:
            if value is None or pd.isna(value):
                value = "—"
            detail_cards += f"""
            <div class="record-info-card">
                <div class="record-info-label">
                    {html.escape(str(label))}
                </div>
                <div class="record-info-value">
                    {html.escape(str(value))}
                </div>
            </div>
            """
        st.html(
            f'<div class="record-info-grid">{detail_cards}</div>'
        )

        st.subheader("Judge Breakdown")
        if not detail:
            st.info("No detailed judgment data available for this play.")
        else:
            judge_categories = [
                ("Critical Perfect", "criticalPerfect", "#F2B400"),
                ("Perfect", "perfect", "#EF7900"),
                ("Great", "great", "#ED008C"),
                ("Good", "good", "#00A64F"),
                ("Miss", "miss", "#647080"),
            ]
            note_types = [
                ("Tap", "judgeTap", "tap"),
                ("Hold", "judgeHold", "hold"),
                ("Slide", "judgeSlide", "slide"),
                ("Touch", "judgeTouch", "touch"),
                ("Break", "judgeBreak", "break"),
            ]

            rows_html = ""
            for note_label, detail_key, prefix in note_types:
                note_data = detail.get(detail_key) or {}
                rows_html += (
                    f'<tr><td class="note-type">'
                    f'{html.escape(note_label)}</td>'
                )
                for _, suffix, color in judge_categories:
                    key = f"{prefix}{suffix[0].upper() + suffix[1:]}"
                    value = safe_int(note_data.get(key))
                    rows_html += (
                        f'<td><span class="judge-number" '
                        f'style="color:{color}">{value:,}</span></td>'
                    )
                rows_html += "</tr>"

            headers_html = "<th>Note Type</th>"
            for label, _, color in judge_categories:
                headers_html += (
                    f'<th style="color:{color}">'
                    f'{html.escape(label)}</th>'
                )

            matrix_html = f"""
            <div class="judge-matrix-wrapper">
                <table class="judge-matrix">
                    <thead><tr>{headers_html}</tr></thead>
                    <tbody>{rows_html}</tbody>
                </table>
            </div>
            """

            fast_count = safe_int(detail.get("fastCount"))
            late_count = safe_int(detail.get("lateCount"))
            max_combo = safe_int(detail.get("maxCombo"))
            total_combo = safe_int(detail.get("totalCombo"))
            max_sync = safe_int(detail.get("maxSync"))

            summary_items = [
                ("Fast", fast_count, "#1765F5"),
                ("Late", late_count, "#F00018"),
                ("Max Combo", max_combo, "#50D890"),
                ("Total Combo", total_combo, "#50D890"),
            ]
            summary_html = '<div class="judge-summary-grid">'
            for label, value, color in summary_items:
                summary_html += f"""
                <div class="judge-summary-card">
                    <div class="judge-summary-label">
                        {html.escape(label)}
                    </div>
                    <div class="judge-summary-value" style="color:{color}">
                        {value:,}
                    </div>
                </div>
                """
            summary_html += "</div>"

            st.html(matrix_html + summary_html)

            detail_c1, detail_c2, detail_c3 = st.columns(3)
            detail_c1.metric("Max Sync", format_number(max_sync))
            detail_c2.metric(
                "Rating Before", format_number(detail.get("beforeRating"))
            )
            detail_c3.metric(
                "Rating After", format_number(detail.get("afterRating"))
            )
