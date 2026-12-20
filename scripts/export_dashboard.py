#!/usr/bin/env python3
"""Export the local maimai dashboard as a self-contained interactive HTML file."""

from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
THUMBNAILS_DIR = ROOT / "img" / "thumbnails"
DIFFICULTY_MAP = {
    1: "BASIC",
    2: "ADVANCED",
    3: "EXPERT",
    4: "MASTER",
    5: "Re:MASTER",
    6: "UTAGE",
}


def read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def difficulty_name(value: Any) -> str:
    if isinstance(value, str):
        normalized = value.strip().lower()
        names = {
            "basic": "BASIC",
            "advanced": "ADVANCED",
            "expert": "EXPERT",
            "master": "MASTER",
            "remaster": "Re:MASTER",
            "re:master": "Re:MASTER",
            "utage": "UTAGE",
        }
        if normalized in names:
            return names[normalized]
        try:
            value = int(value)
        except (ValueError, TypeError):
            return value.upper()
    try:
        return DIFFICULTY_MAP.get(int(value), "UNKNOWN")
    except (ValueError, TypeError):
        return "UNKNOWN"


def grade_for(achievement: float) -> str:
    for threshold, grade in (
        (100.5, "SSS+"),
        (100, "SSS"),
        (99.5, "SS+"),
        (99, "SS"),
        (98, "S+"),
        (97, "S"),
        (94, "AAA"),
        (90, "AA"),
        (80, "A"),
        (75, "BBB"),
        (70, "BB"),
        (60, "B"),
        (50, "C"),
    ):
        if achievement >= threshold:
            return grade
    return "D"


def combo_label(value: Any) -> str:
    if value is None:
        return ""
    value = str(value).strip().upper()
    labels = {
        "0": "",
        "1": "",
        "2": "FC",
        "3": "FC+",
        "NONE": "",
        "MAIMAI_COMBO_STATUS_NONE": "",
        "FULL_COMBO": "FC",
        "MAIMAI_COMBO_STATUS_FULL_COMBO": "FC",
        "FULL_COMBO_PLUS": "FC+",
        "MAIMAI_COMBO_STATUS_FULL_COMBO_PLUS": "FC+",
        "ALL_PERFECT": "AP",
        "MAIMAI_COMBO_STATUS_ALL_PERFECT": "AP",
        "ALL_PERFECT_PLUS": "AP+",
        "MAIMAI_COMBO_STATUS_ALL_PERFECT_PLUS": "AP+",
    }
    return labels.get(value, value if value not in ("", "0") else "")


def as_number(value: Any, default: float = 0) -> float:
    try:
        return float(value) if value is not None else default
    except (ValueError, TypeError):
        return default


def display_level(internal_level: Any) -> str:
    if internal_level is None:
        return "?"
    value = round(as_number(internal_level, -1), 1)
    if value < 0:
        return "?"
    base = int(value)
    return f"{base}+" if base >= 7 and value - base >= 0.6 else str(base)


def detail_payload(value: Any) -> dict:
    if isinstance(value, list):
        value = value[0] if value else {}
    if not isinstance(value, dict):
        return {}
    result = value.get("result")
    if result is None:
        return value
    if not isinstance(result, dict):
        return {}
    data = result.get("data")
    if not isinstance(data, dict):
        return {}
    payload = data.get("json")
    return payload if isinstance(payload, dict) else {}


def normalize_record(record: dict) -> dict:
    info = record.get("info") or {}
    song = record.get("song") or {}
    chart = record.get("chart") or {}
    detail = detail_payload(record.get("playlogDetail"))
    detail_info = detail.get("info") or {}
    achievement = as_number(
        record.get("achievement"), as_number(info.get("achievement"))
    )
    internal_level = chart.get("internal_level")
    if internal_level is None:
        internal_level = chart.get("internalLevel")
    if internal_level is not None:
        internal_level = as_number(internal_level)
    track = info.get("track", detail_info.get("track"))
    return {
        "id": str(record.get("playlogApiId") or ""),
        "song": (
            song.get("name")
            or record.get("song_name")
            or info.get("musicName")
            or "Unknown"
        ),
        "music_id": int(as_number(info.get("musicId"))),
        "artist": song.get("artist", ""),
        "type": song.get("type", ""),
        "category": song.get("category", ""),
        "version": song.get("version", ""),
        "difficulty": difficulty_name(
            record.get("difficulty_name")
            or chart.get("difficulty")
            or info.get("difficulty")
        ),
        "level": display_level(internal_level),
        "internal_level": internal_level,
        "achievement": achievement,
        "score": int(as_number(info.get("score"))),
        "dx_score": int(as_number(info.get("dxScore"))),
        "rating": int(as_number(record.get("rating"))),
        "grade": grade_for(achievement),
        "is_new_record": bool(info.get("isNewRecord")),
        "is_dx_record": bool(info.get("isDxRecord")),
        "combo_status": info.get("comboStatus"),
        "sync_status": info.get("syncStatus"),
        "play_date": info.get("userPlayDate", ""),
        "track": track,
        "max_notes": chart.get("max_notes"),
        "notes_designer": chart.get("notes_designer", ""),
        "judge": record.get("judge") or {},
        "detail": detail,
    }


def normalize_b50_chart(
    chart: dict, music_ids: dict, song_lookup: dict
) -> dict:
    song = chart.get("song") or chart.get("name") or "Unknown"
    difficulty = difficulty_name(chart.get("difficulty"))
    music_id = chart.get("music_id") or chart.get("musicId") or chart.get("musicID")
    if not music_id:
        music_id = music_ids.get((song, difficulty), 0)
    song_id = chart.get("song_id") or chart.get("songId")
    db_info = song_lookup.get((str(song_id), difficulty), {})
    achievement = as_number(chart.get("achievement"))
    internal_level = chart.get("internal_level")
    if internal_level is None:
        internal_level = db_info.get("internal_level")
    chart_type = str(
        chart.get("type") or chart.get("song_type") or db_info.get("type") or ""
    ).strip().lower()
    type_label = (
        "DX" if chart_type in ("dx", "deluxe")
        else "STD" if chart_type in ("std", "standard", "standard chart")
        else "?"
    )
    return {
        "rank": chart.get("rank"),
        "song": song,
        "song_id": song_id,
        "playlog_id": str(chart.get("playlog_id") or ""),
        "music_id": int(as_number(music_id)),
        "artist": chart.get("artist") or db_info.get("artist", ""),
        "version": chart.get("version") or db_info.get("version", ""),
        "type_label": type_label,
        "difficulty": difficulty,
        "level": display_level(internal_level),
        "internal_level": as_number(internal_level, -1),
        "achievement": achievement,
        "rating": int(as_number(chart.get("rating"))),
        "grade": chart.get("grade") or grade_for(achievement),
        "combo": combo_label(
            chart.get("combo_status")
            or chart.get("combo")
            or chart.get("combo_status_label")
        ),
        "dx_score": chart.get("dx_score", chart.get("dxScore")),
        "max_notes": chart.get("max_notes", db_info.get("max_notes")),
        "notes_designer": chart.get(
            "notes_designer", db_info.get("notes_designer", "")
        ),
    }


def thumbnail_data(music_id: int) -> str:
    path = THUMBNAILS_DIR / f"{music_id}.webp"
    if not music_id or not path.is_file():
        return ""
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/webp;base64,{encoded}"


def load_snapshots() -> list[dict]:
    directories = sorted(
        (
            path
            for path in DATA_DIR.iterdir()
            if path.is_dir()
            and (path / "maimai-enriched-playlog.json").is_file()
        ),
        key=lambda path: path.name,
        reverse=True,
    )
    if not directories:
        raise FileNotFoundError(
            "No enriched Playlog found. Run scripts/enrich_playlog.py first."
        )

    raw_by_snapshot = {
        path.name: read_json(path / "maimai-enriched-playlog.json")
        for path in directories
    }
    detail_by_id: dict[str, Any] = {}
    for directory in directories:
        playlog_path = directory / "maimai-playlog.json"
        if playlog_path.is_file():
            for record in read_json(playlog_path).get("items", []):
                playlog_id = record.get("playlogApiId")
                if playlog_id is not None and record.get("playlogDetail"):
                    detail_by_id[str(playlog_id)] = record["playlogDetail"]

    song_lookup: dict[tuple[str, str], dict] = {}
    songs_path = DATA_DIR / "maimai-songs.json"
    if songs_path.is_file():
        songs = read_json(songs_path)
        if isinstance(songs, dict):
            songs = [
                dict(value, song_id=value.get("song_id", key))
                for key, value in songs.items()
                if isinstance(value, dict)
            ]
        if isinstance(songs, list):
            for song in songs:
                if not isinstance(song, dict):
                    continue
                for chart in song.get("charts", []):
                    if not isinstance(chart, dict):
                        continue
                    song_lookup[
                        (
                            str(song.get("song_id", "")),
                            difficulty_name(chart.get("difficulty")),
                        )
                    ] = {
                        "type": song.get("type", ""),
                        "artist": song.get("artist", ""),
                        "version": song.get("version", ""),
                        "internal_level": chart.get("internal_level"),
                        "max_notes": chart.get("max_notes"),
                        "notes_designer": chart.get("notes_designer", ""),
                    }

    output = []
    for directory in directories:
        metadata = raw_by_snapshot[directory.name]
        records = metadata.get("items", [])
        for record in records:
            if not record.get("playlogDetail"):
                playlog_id = record.get("playlogApiId")
                if playlog_id is not None:
                    record["playlogDetail"] = detail_by_id.get(str(playlog_id))

        music_ids = {}
        for record in records:
            info = record.get("info") or {}
            chart = record.get("chart") or {}
            music_id = int(as_number(info.get("musicId")))
            song_name = (
                (record.get("song") or {}).get("name")
                or record.get("song_name")
                or (info.get("musicName") or "Unknown")
            )
            difficulty = difficulty_name(
                record.get("difficulty_name")
                or chart.get("difficulty")
                or info.get("difficulty")
            )
            if music_id:
                music_ids[(song_name, difficulty)] = music_id

        b50_path = directory / "maimai-b50.json"
        b50_data = read_json(b50_path) if b50_path.is_file() else {}
        b35 = [
            normalize_b50_chart(chart, music_ids, song_lookup)
            for chart in b50_data.get("b35", {}).get("charts", [])
        ]
        b15 = [
            normalize_b50_chart(chart, music_ids, song_lookup)
            for chart in b50_data.get("b15", {}).get("charts", [])
        ]
        for chart in b35 + b15:
            chart["image"] = thumbnail_data(chart["music_id"])

        output.append(
            {
                "name": directory.name,
                "metadata": {
                    "fetchedAt": metadata.get("fetchedAt", "Unknown"),
                    "profile": metadata.get("profile") or {},
                },
                "records": [normalize_record(record) for record in records],
                "b50": {
                    "generated_at": b50_data.get("generated_at", "Unknown"),
                    "current_version": b50_data.get("current_version", "Unknown"),
                    "algorithm": b50_data.get("algorithm", "Unknown"),
                    "b35": b35,
                    "b15": b15,
                    "b35_rating": int(as_number(b50_data.get("b35", {}).get("rating"))),
                    "b15_rating": int(as_number(b50_data.get("b15", {}).get("rating"))),
                    "b50_rating": int(as_number(b50_data.get("b50", {}).get("rating"))),
                    "average_rating": as_number(
                        b50_data.get("b50", {}).get("average_rating")
                    ),
                },
            }
        )
    return output


HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>maimai DX Analyzer — Offline</title>
<style>
:root{color-scheme:dark;--bg:#111318;--panel:#1b1e25;--muted:#a9afbc;--line:#343945;--accent:#ff4b55}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:#f4f5f7;font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
header{position:sticky;top:0;z-index:5;background:#17191feb;backdrop-filter:blur(12px);border-bottom:1px solid var(--line);padding:16px max(20px,calc((100vw - 1500px)/2));}
.head{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap}h1{font-size:21px;margin:0}select,input,button{font:inherit;color:inherit;background:#252934;border:1px solid #444a58;border-radius:8px;padding:9px 11px}button{cursor:pointer}button:hover{border-color:#aab1bf}button.active,.primary{background:#e53e4a;border-color:#e53e4a;color:white}
nav{display:flex;gap:8px;margin-top:14px}.wrap{max-width:1500px;margin:0 auto;padding:20px}.filters,.panel,.metric{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px}.filters{display:flex;gap:16px;flex-wrap:wrap;align-items:end;margin-bottom:18px}.field{display:grid;gap:5px;color:var(--muted);font-size:13px}.field input,.field select{min-width:170px;color:#fff}.field select[multiple]{height:86px}.check{display:flex;gap:8px;align-items:center;padding:10px 0;color:#ddd}
.grid{display:grid;gap:14px}.metrics{grid-template-columns:repeat(auto-fit,minmax(150px,1fr));margin:16px 0}.metric small{color:var(--muted)}.metric strong{display:block;font-size:23px;margin-top:5px}.charts{grid-template-columns:repeat(2,minmax(0,1fr));gap:22px;margin:24px 0}.chart{height:420px;min-height:420px}.wide{grid-column:1/-1}h2{font-size:20px;margin:22px 0 8px}h3{margin:4px 0 10px}.muted{color:var(--muted)}
.cards{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:14px}.rating-card{display:flex;text-align:left;width:100%;height:145px;padding:10px;border:0;border-radius:10px;gap:10px;color:#fff;overflow:hidden}.rating-card img{width:42%;height:100%;object-fit:cover;border-radius:6px}.card-text{display:flex;flex-direction:column;justify-content:space-between;min-width:0}.card-song{font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.card-rating{font-size:28px;font-weight:900}.tag{font-size:12px;opacity:.9}.table-scroll{overflow:auto;max-height:70vh;border:1px solid var(--line);border-radius:10px}table{border-collapse:collapse;width:100%;font-size:13px}th,td{text-align:left;padding:9px 10px;border-bottom:1px solid var(--line);white-space:nowrap}th{position:sticky;top:0;background:#252934;z-index:1}tbody tr{cursor:pointer}tbody tr:hover,tbody tr.selected{background:#ff4b552b}.detail-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;margin:12px 0}.detail-grid .panel{padding:12px}.judge td,.judge th{text-align:center}.judge td:first-child,.judge th:first-child{text-align:left}.notice{padding:16px;color:var(--muted)}.right{margin-left:auto}
@media(max-width:900px){.charts{grid-template-columns:1fr}.cards{grid-template-columns:repeat(5,minmax(220px,1fr));overflow-x:auto}}
@media(max-width:600px){.wrap{padding:12px}header{padding:12px}.chart{height:360px;min-height:360px}}
</style>
</head>
<body>
<header><div class="head"><h1 id="title">maimai DX Score Analyzer</h1><label class="field">Playlog Snapshot<select id="snapshot"></select></label></div><nav><button data-view="overview">📊 Overview</button><button data-view="b50">🏆 B50</button><button data-view="records">📋 Records</button><button id="png" class="right">Download B50 PNG</button></nav></header>
<div class="wrap"><section class="filters">
<label class="field">Difficulty<select id="difficulty" multiple></select></label>
<label class="field">Song name<input id="search" type="search" placeholder="Search songs"></label>
<label class="field">Minimum Achievement (%)<input id="minimum" type="number" min="0" max="101" step="0.1" value="0"></label>
<label class="check"><input id="newOnly" type="checkbox"> Only New Records</label>
<label class="field" id="sortField">Sort Records<select id="sort"><option>Play Date (Newest)</option><option>Play Date (Oldest)</option><option>Achievement (Highest)</option><option>Achievement (Lowest)</option><option>Level (Highest)</option><option>Rating (Highest)</option></select></label>
</section><main id="content"></main></div>
<script id="payload" type="application/json">__DATA__</script>
<script>__PLOTLY__</script>
<script>
const snapshots=JSON.parse(document.getElementById("payload").textContent);
const difficulties=["BASIC","ADVANCED","EXPERT","MASTER","Re:MASTER","UTAGE"];
const colors={BASIC:"#249b62",ADVANCED:"#bd941b",EXPERT:"#c94343",MASTER:"#7544b8","Re:MASTER":"#bd69bd",UTAGE:"#b83e62"};
const state={snapshot:0,view:"overview",search:"",minimum:0,newOnly:false,difficulties:[],sort:"Play Date (Newest)",selectedId:"",jump:false};
const $=id=>document.getElementById(id), esc=value=>String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const data=()=>snapshots[state.snapshot], allRecords=()=>data().records;
function currentRecords(){return allRecords().filter(r=>(!state.difficulties.length||state.difficulties.includes(r.difficulty))&&(!state.search||r.song.toLowerCase().includes(state.search.toLowerCase()))&&r.achievement>=Number(state.minimum||0)&&(!state.newOnly||r.is_new_record))}
function metrics(items){return `<div class="grid metrics">${items.map(([a,b])=>`<div class="metric"><small>${esc(a)}</small><strong>${esc(b)}</strong></div>`).join("")}</div>`}
function fmt(n){return Number(n||0).toLocaleString()}
function dateText(s){if(!s)return "—";const d=new Date(s);if(isNaN(d))return "—";const parts=new Intl.DateTimeFormat("en-US",{timeZone:"America/New_York",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23",timeZoneName:"longOffset"}).formatToParts(d),values=Object.fromEntries(parts.map(p=>[p.type,p.value])),offset=values.timeZoneName.replace(/^GMT([+-])0?(\d{1,2}):(\d{2})$/,"UTC$1$2:$3");return `${values.year}-${values.month}-${values.day} ${values.hour}:${values.minute}:${values.second} (${offset})`}
function dailyPc(records){
 const ordered=records.filter(r=>r.play_date).slice().sort((a,b)=>new Date(a.play_date)-new Date(b.play_date));
 const sessions=[];let session=null,previousTime=null,previousTrack=null;
 for(const r of ordered){const time=new Date(r.play_date),track=r.track!==null&&r.track!==undefined&&Number.isFinite(Number(r.track))?Number(r.track):null,gap=previousTime?(time-previousTime)/1000:0;
  const starts=!session||gap>1800||(track!==null&&(track===1||(previousTrack!==null&&track<=previousTrack)));
  if(starts){session={date:time.toLocaleDateString("en-CA",{timeZone:"America/New_York"}),songs:0,firstTime:time.getTime(),lastTime:time.getTime()};sessions.push(session)}
  session.songs++;session.lastTime=time.getTime();previousTime=time;previousTrack=track;
 }
 const byDate=new Map();for(const s of sessions){const row=byDate.get(s.date)||{date:s.date,pc:0,songs:0,duration:0};row.pc++;row.songs+=s.songs;row.duration+=s.lastTime-s.firstTime;byDate.set(s.date,row)}
 const rows=[...byDate.values()];
 for(const row of rows){const minutes=Math.floor(row.duration/60000);row.duration=`${Math.floor(minutes/60)}h${String(minutes%60).padStart(2,"0")}m`}
 return rows;
}
function comboLabel(value){const v=String(value??"").trim().toUpperCase();return ({"0":"","1":"","2":"FC","3":"FC+","NONE":"","MAIMAI_COMBO_STATUS_NONE":"","FULL_COMBO":"FC","MAIMAI_COMBO_STATUS_FULL_COMBO":"FC","FULL_COMBO_PLUS":"FC+","MAIMAI_COMBO_STATUS_FULL_COMBO_PLUS":"FC+","ALL_PERFECT":"AP","MAIMAI_COMBO_STATUS_ALL_PERFECT":"AP","ALL_PERFECT_PLUS":"AP+","MAIMAI_COMBO_STATUS_ALL_PERFECT_PLUS":"AP+"})[v]??v}
function setupControls(){
 const snap=$("snapshot");snap.innerHTML=snapshots.map((s,i)=>`<option value="${i}">${esc(s.name)}</option>`).join("");snap.value=state.snapshot;
 const available=difficulties.filter(d=>allRecords().some(r=>r.difficulty===d));
 if(!state.difficulties.length)state.difficulties=available;
 $("difficulty").innerHTML=available.map(d=>`<option value="${d}" ${state.difficulties.includes(d)?"selected":""}>${d}</option>`).join("");
 $("search").value=state.search;$("minimum").value=state.minimum;$("newOnly").checked=state.newOnly;$("sort").value=state.sort;
 $("snapshot").onchange=e=>{state.snapshot=Number(e.target.value);state.selectedId="";state.jump=false;setupControls();render()};
 $("difficulty").onchange=e=>{state.difficulties=[...e.target.selectedOptions].map(o=>o.value);render()};
 $("search").oninput=e=>{state.search=e.target.value;clearTimeout(window.searchTimer);window.searchTimer=setTimeout(render,180)};
 $("minimum").oninput=e=>{state.minimum=e.target.value;render()};
 $("newOnly").onchange=e=>{state.newOnly=e.target.checked;render()};
 $("sort").onchange=e=>{state.sort=e.target.value;render()};
 document.querySelectorAll("nav button[data-view]").forEach(b=>b.onclick=()=>{state.view=b.dataset.view;state.jump=false;render()});
 $("png").onclick=downloadB50Png;
}
function plot(id,traces,layout={}){const el=$(id);if(!el)return;const options={paper_bgcolor:"#1b1e25",plot_bgcolor:"#1b1e25",font:{color:"#eee"},margin:{t:66,l:55,r:20,b:55},...layout};if(typeof options.title==="string")options.title={text:options.title,x:0.03,xanchor:"left",font:{size:18,color:"#f4f5f7"}};Plotly.newPlot(el,traces,options,{responsive:true,displaylogo:false})}
function bar(id,x,y,name,title,color){plot(id,[{type:"bar",x,y,name,marker:{color:color||"#d94a55"},text:y,textposition:"auto"}],{title,xaxis:{title:""},yaxis:{title:"Count"}})}
function renderOverview(records){
 if(!records.length){$("content").innerHTML='<div class="notice">No records match the current filters.</div>';return}
 const achievements=records.map(r=>r.achievement), daily=dailyPc(allRecords()),totalPc=daily.reduce((n,r)=>n+r.pc,0);
 const mean=achievements.reduce((a,b)=>a+b,0)/achievements.length;
 $("content").innerHTML=`<h2>Overview</h2>${metrics([["Total PC",fmt(totalPc)],["Total Plays",fmt(records.length)],["Unique Songs",fmt(new Set(records.map(r=>r.song)).size)],["Average Achievement",mean.toFixed(4)+"%"],["Best Achievement",Math.max(...achievements).toFixed(4)+"%"]])}<div class="grid charts">
 <div class="panel chart wide" id="rating-history"></div><div class="panel chart" id="achievement-hist"></div><div class="panel chart" id="grade-dist"></div><div class="panel chart" id="difficulty-count"></div><div class="panel chart" id="difficulty-average"></div><div class="panel chart" id="level-count"></div><div class="panel chart" id="level-average"></div><div class="panel chart wide" id="constant"></div><div class="panel chart wide" id="daily-pc"></div></div><div class="panel"><h3>Top Achievements</h3>${table(records.slice().sort((a,b)=>b.achievement-a.achievement).slice(0,15),["song","difficulty","level","achievement","grade","play_date"],"")}</div>`;
 const history=allRecords().map(r=>{const d=(r.detail||{}).detail||{},before=Number(d.beforeRating),after=Number(d.afterRating);return {r,before,after}}).filter(x=>x.r.play_date&&Number.isFinite(x.before)&&Number.isFinite(x.after)&&x.before!==x.after).sort((a,b)=>new Date(a.r.play_date)-new Date(b.r.play_date));
 if(history.length)plot("rating-history",[{type:"scatter",mode:"lines",x:history.map(x=>x.r.play_date),y:history.map(x=>x.after),customdata:history.map(x=>[x.r.song,x.r.difficulty,x.before,x.after]),hovertemplate:"<b>%{customdata[0]}</b> · %{customdata[1]}<br>%{x}<br>Before: %{customdata[2]}<br>After: %{customdata[3]}<extra></extra>"}],{title:"Rating Progression (Rating Changes)",yaxis:{tickformat:",d"}});
 else $("rating-history").innerHTML='<div class="notice">No detailed rating history is available for this snapshot.</div>';
 plot("achievement-hist",[{type:"histogram",x:records.map(r=>r.achievement),nbinsx:35,marker:{color:"#dd5360"}}],{title:"Achievement Histogram",xaxis:{title:"Achievement (%)"},yaxis:{title:"Count"}});
 const gradeOrder=["SSS+","SSS","SS+","SS","S+","S","AAA","AA","A","BBB","BB","B","C","D"], grades=gradeOrder.map(g=>records.filter(r=>r.grade===g).length).filter((n,i)=>n&&gradeOrder[i]);
 const gradeLabels=gradeOrder.filter(g=>records.some(r=>r.grade===g));bar("grade-dist",gradeLabels,grades,"Count","Grade Distribution");
 const dc=difficulties.map(d=>records.filter(r=>r.difficulty===d).length);bar("difficulty-count",difficulties.filter((d,i)=>dc[i]),dc.filter(Boolean),"Count","Plays by Difficulty",difficulties.filter((d,i)=>dc[i]).map(d=>colors[d]));
 const av=difficulties.map(d=>{const rs=records.filter(r=>r.difficulty===d);return rs.length?rs.reduce((s,r)=>s+r.achievement,0)/rs.length:null});plot("difficulty-average",[{type:"bar",x:difficulties.filter((d,i)=>av[i]!==null),y:av.filter(v=>v!==null),marker:{color:difficulties.filter((d,i)=>av[i]!==null).map(d=>colors[d])}}],{title:"Average Achievement by Difficulty",yaxis:{title:"Average Achievement (%)"}});
 const levels=[...new Set(records.map(r=>r.level))].sort((a,b)=>Number.parseFloat(a)-Number.parseFloat(b));bar("level-count",levels,levels.map(l=>records.filter(r=>r.level===l).length),"Count","Charts by Level");
 const levelAv=levels.map(l=>{const rs=records.filter(r=>r.level===l);return rs.reduce((s,r)=>s+r.achievement,0)/rs.length});plot("level-average",[{type:"scatter",mode:"lines+markers",x:levels,y:levelAv}],{title:"Average Achievement by Level",yaxis:{title:"Average Achievement (%)"},xaxis:{type:"category"}});
 const valid=records.filter(r=>r.internal_level!==null&&r.internal_level!==undefined);plot("constant",difficulties.map(d=>{const rs=valid.filter(r=>r.difficulty===d);return {type:"scatter",mode:"markers",name:d,x:rs.map(r=>r.internal_level),y:rs.map(r=>r.achievement),text:rs.map(r=>r.song),marker:{color:colors[d]}}}),{title:"Level & Constant Analysis",xaxis:{title:"Level Constant"},yaxis:{title:"Achievement (%)",range:[80,101.5]}});
 plot("daily-pc",[{type:"bar",x:daily.map(r=>r.date),y:daily.map(r=>r.pc),customdata:daily.map(r=>[r.songs,r.duration]),hovertemplate:"Date: %{x}<br>PC: %{y}<br>Songs: %{customdata[0]}<br>Duration: %{customdata[1]}<extra></extra>"}],{title:"Daily PC Count",yaxis:{dtick:1,tickformat:",d",title:"PC"}});
}
function table(rows,cols,selectedId){if(!rows.length)return '<p class="muted">No records.</p>';const labels={song:"Song",difficulty:"Difficulty",level:"Level",internal_level:"Internal Level",achievement:"Achievement",rating:"Rating",grade:"Grade",score:"Score",dx_score:"DX Score",is_new_record:"New Record",play_date:"Play Date"};return `<div class="table-scroll"><table><thead><tr>${cols.map(c=>`<th>${labels[c]||c}</th>`).join("")}</tr></thead><tbody>${rows.map(r=>`<tr data-id="${esc(r.id)}" class="${r.id===selectedId?"selected":""}">${cols.map(c=>`<td>${c==="play_date"?esc(dateText(r[c])):c==="achievement"?`${Number(r[c]||0).toFixed(4)}%`:c==="is_new_record"?(r[c]?"Yes":"No"):esc(r[c]??"—")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`}
function sortRows(rows){const key={"Play Date (Newest)":["play_date",-1],"Play Date (Oldest)":["play_date",1],"Achievement (Highest)":["achievement",-1],"Achievement (Lowest)":["achievement",1],"Level (Highest)":["internal_level",-1],"Rating (Highest)":["rating",-1]}[state.sort]||["play_date",-1];return rows.slice().sort((a,b)=>{const x=a[key[0]],y=b[key[0]];if(x==null)return 1;if(y==null)return -1;return (x<y?-1:x>y?1:0)*key[1]})}
function renderRecords(filtered){
 let rows=state.jump&&state.selectedId?allRecords():filtered;rows=sortRows(rows);
 if(!rows.some(r=>r.id===state.selectedId))state.selectedId=rows[0]?.id||"";
 const selected=rows.find(r=>r.id===state.selectedId)||rows[0];
 $("content").innerHTML=`<h2>Playlog Records</h2><p class="muted">Showing ${fmt(rows.length)} of ${fmt(allRecords().length)} records.</p>${table(rows,["song","difficulty","level","internal_level","achievement","rating","grade","score","dx_score","is_new_record","play_date"],selected?.id)}<p><button id="csv">⬇️ Download CSV</button></p><section id="record-detail">${selected?renderDetail(selected):'<p class="muted">No records match the current filters.</p>'}</section>`;
 $("content").querySelectorAll("tbody tr[data-id]").forEach(tr=>tr.onclick=()=>{state.selectedId=tr.dataset.id;state.jump=false;render()});
 $("csv").onclick=()=>downloadCsv(rows);
}
function renderDetail(r){
 const info=r.detail?.info||{},d=r.detail?.detail||{};
 const details=[["Song",r.song],["Artist",r.artist],["Difficulty",r.difficulty],["Level",r.level],["Internal Level",r.internal_level],["Version",r.version],["Notes Designer",r.notes_designer],["Play Date",dateText(r.play_date)],["New Record",r.is_new_record?"Yes":"No"],["DX Record",r.is_dx_record?"Yes":"No"],["Combo",comboLabel(info.comboStatus||r.combo_status)||"—"]];
 const notes=[["Tap","judgeTap","tap"],["Hold","judgeHold","hold"],["Slide","judgeSlide","slide"],["Touch","judgeTouch","touch"],["Break","judgeBreak","break"]];
 const grades=[["Critical Perfect","criticalPerfect","#F2B400"],["Perfect","perfect","#EF7900"],["Great","great","#ED008C"],["Good","good","#00A64F"],["Miss","miss","#647080"]];
 let judge='<p class="muted">No detailed judgment data available for this play.</p>';
 if(Object.keys(d).length){judge=`<div class="table-scroll"><table class="judge"><thead><tr><th>Note Type</th>${grades.map(g=>`<th style="color:${g[2]}">${g[0]}</th>`).join("")}</tr></thead><tbody>${notes.map(([label,key,prefix])=>`<tr><th>${label}</th>${grades.map(g=>`<td>${fmt((d[key]||{})[prefix+g[1][0].toUpperCase()+g[1].slice(1)])}</td>`).join("")}</tr>`).join("")}</tbody></table></div><div class="grid metrics">${[["Fast",d.fastCount],["Late",d.lateCount],["Max Combo",d.maxCombo],["Total Combo",d.totalCombo],["Max Sync",d.maxSync],["Rating Before",d.beforeRating],["Rating After",d.afterRating]].map(([k,v])=>`<div class="metric"><small>${k}</small><strong>${fmt(v)}</strong></div>`).join("")}</div>`}
 return `<h2>Record Details</h2>${metrics([["Achievement",Number(r.achievement).toFixed(4)+"%"],["Rating",fmt(r.rating)],["DX Score",fmt(r.dx_score)],["Grade",r.grade]])}<div class="detail-grid">${details.map(([k,v])=>`<div class="panel"><small class="muted">${esc(k)}</small><div>${esc(v??"—")}</div></div>`).join("")}</div><h3>Judge Breakdown</h3>${judge}`;
}
function downloadCsv(rows){const columns=["song","difficulty","level","internal_level","achievement","rating","grade","score","dx_score","is_new_record","play_date"];const csv=[columns.join(","),...rows.map(r=>columns.map(c=>{let v=c==="is_new_record"?(r[c]?"true":"false"):c==="play_date"&&r[c]?dateText(r[c]):r[c]??"";v=String(v).replaceAll('"','""');return `"${v}"`}).join(","))].join("\r\n");const a=document.createElement("a");a.href=URL.createObjectURL(new Blob(["\ufeff"+csv],{type:"text/csv;charset=utf-8"}));a.download=`maimai-records-${data().name}.csv`;a.click();URL.revokeObjectURL(a.href)}
function ratingCard(c){const bg=colors[c.difficulty]||"#666";return `<button class="rating-card" data-record="${esc(c.playlog_id)}" style="background:${bg}">${c.image?`<img src="${c.image}" alt="">`:""}<span class="card-text"><span class="tag">${esc(c.type_label)} · ${esc(c.level)} (${Number(c.internal_level)>=0?Number(c.internal_level).toFixed(1):"?"})</span><span class="card-song">${esc(c.song)}</span><span>${esc(c.grade)} ${esc(c.combo)}</span><span class="tag">${Number(c.achievement).toFixed(4)}%</span><span class="card-rating">${fmt(c.rating)}</span></span></button>`}
function renderB50(){
 const b=data().b50,combined=[...b.b35,...b.b15];$("content").innerHTML=`<h2>🏆 Best 50 Rating</h2><p class="muted">Algorithm: ${esc(b.algorithm)} · Current Version: ${esc(b.current_version)} · Generated: ${esc(dateText(b.generated_at))}</p>${metrics([["B50 Rating",fmt(b.b50_rating)],["B35 Rating",fmt(b.b35_rating)],["B15 Rating",fmt(b.b15_rating)],["Average Rating",Number(b.average_rating).toFixed(2)]])}<h3>B35 — Previous Versions (${b.b35.length})</h3><div class="cards">${b.b35.map(ratingCard).join("")}</div><h3>B15 — ${esc(b.current_version)} (${b.b15.length})</h3><div class="cards">${b.b15.map(ratingCard).join("")}</div><div class="grid charts"><div class="panel chart" id="b50-diff"></div><div class="panel chart" id="b50-rating"></div></div>`;
 $("content").querySelectorAll("[data-record]").forEach(card=>card.onclick=()=>{if(card.dataset.record){state.selectedId=card.dataset.record;state.jump=true;state.view="records";render()}});
 const counts=difficulties.map(d=>combined.filter(c=>c.difficulty===d).length);plot("b50-diff",[{type:"pie",labels:difficulties.filter((d,i)=>counts[i]),values:counts.filter(Boolean),marker:{colors:difficulties.filter((d,i)=>counts[i]).map(d=>colors[d])}}],{title:"B50 Difficulty Distribution"});
 plot("b50-rating",[{type:"histogram",x:combined.map(c=>c.rating),nbinsx:20,marker:{color:"#d94a55"}}],{title:"B50 Rating Distribution"});
}
function render(){const snap=data(),name=snap.metadata.profile?.userName||"Unknown Player";$("title").textContent=`🎵 maimai DX Score Analyzer — ${name}`;document.querySelectorAll("nav button[data-view]").forEach(b=>b.classList.toggle("active",b.dataset.view===state.view));$("sortField").style.display=state.view==="records"?"grid":"none";const filtered=currentRecords();if(state.view==="overview")renderOverview(filtered);else if(state.view==="b50")renderB50();else renderRecords(filtered);history.replaceState(null,"",`#${state.view}`)}
async function downloadB50Png(){
 const charts=[...data().b50.b35,...data().b50.b15],canvas=document.createElement("canvas"),ctx=canvas.getContext("2d"),cols=5,w=300,h=185,gap=14,rows=Math.ceil(charts.length/cols);
 canvas.width=cols*w+(cols+1)*gap;canvas.height=rows*h+(rows+1)*gap+100;ctx.fillStyle="#171717";ctx.fillRect(0,0,canvas.width,canvas.height);ctx.fillStyle="#fff";ctx.font="bold 26px sans-serif";ctx.fillText(`maimai DX — ${data().metadata.profile?.userName||"Player"} — Best 50`,gap,42);ctx.font="16px sans-serif";ctx.fillStyle="#ccc";ctx.fillText(`Snapshot: ${data().name}  |  B50: ${fmt(data().b50.b50_rating)}  |  B35: ${fmt(data().b50.b35_rating)}  |  B15: ${fmt(data().b50.b15_rating)}`,gap,72);
 for(let i=0;i<charts.length;i++){const c=charts[i],x=gap+(i%cols)*(w+gap),y=100+gap+Math.floor(i/cols)*(h+gap);ctx.fillStyle=colors[c.difficulty]||"#666";ctx.fillRect(x,y,w,h);ctx.fillStyle="#fff";ctx.font="bold 17px sans-serif";ctx.fillText(String(c.song).slice(0,22),x+12,y+25);ctx.font="14px sans-serif";ctx.fillText(`${c.difficulty} · ${Number(c.achievement).toFixed(4)}%`,x+12,y+52);ctx.font="bold 34px sans-serif";ctx.fillText(fmt(c.rating),x+12,y+h-15);if(c.image){await new Promise(resolve=>{const img=new Image();img.onload=()=>{ctx.drawImage(img,x+12,y+62,96,96);resolve()};img.onerror=resolve;img.src=c.image})}ctx.fillStyle="#fff";ctx.font="bold 22px sans-serif";ctx.fillText(c.grade||"",x+122,y+100)}
 canvas.toBlob(blob=>{const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=`maimai-b50-${data().name}.png`;a.click();URL.revokeObjectURL(a.href)},"image/png");
}
const hash=location.hash.slice(1);if(["overview","b50","records"].includes(hash))state.view=hash;
setupControls();render();
</script>
</body>
</html>"""


def create_html(output: Path) -> None:
    snapshots = load_snapshots()
    try:
        import plotly
    except ImportError as error:
        raise RuntimeError(
            "Plotly is required for offline charts. Install requirements.txt."
        ) from error
    plotly_js_path = Path(plotly.__file__).parent / "package_data" / "plotly.min.js"
    if not plotly_js_path.is_file():
        raise FileNotFoundError(f"Plotly JavaScript bundle not found: {plotly_js_path}")
    data_json = json.dumps(snapshots, ensure_ascii=False, separators=(",", ":"))
    data_json = (
        data_json.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    document = HTML_TEMPLATE.replace("__DATA__", data_json).replace(
        "__PLOTLY__", plotly_js_path.read_text(encoding="utf-8")
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(document, encoding="utf-8")
    print(f"Offline dashboard exported: {output.resolve()}")
    print(
        "This HTML contains your local play records. Keep it private and "
        "open it directly in a modern browser."
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export an interactive, self-contained offline dashboard."
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=ROOT / "maimai-dashboard.html",
        help="output HTML path (default: maimai-dashboard.html in project root)",
    )
    args = parser.parse_args()
    try:
        create_html(args.output.expanduser())
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Dashboard export failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
