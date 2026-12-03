#!/usr/bin/env python3
"""Build ios/Resources/timetables.json for the NextTrain app.

Two modes:
  python3 tools/build_timetables.py --sample
      Writes the Xiaobitan branch line only (from the Metro Taipei PDFs, effective 2026-08-31).
  TDX_CLIENT_ID=... TDX_CLIENT_SECRET=... python3 tools/build_timetables.py
      Downloads every station of the given operators from TDX (https://tdx.transportdata.tw).

Output format (read by ios/Shared/Models.swift):
{
  "version": "2026-12-03", "source": "...",
  "lines": [{"id","name","nameEn","color","stations":[{"id","name","nameEn"}]}],
  "timetables": [{"station","line","direction","toward","days":[1..7],"holiday",
                  "times":[minutes after service-day midnight, may be >= 1440],
                  "dests":[optional per-train destination name, only when they differ]}]
}
Days use ISO numbering: 1 = Monday ... 7 = Sunday.
"""
import argparse, datetime, hashlib, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "ios", "Resources", "timetables.json")
TDX = "https://tdx.transportdata.tw"

# ---------- sample (Xiaobitan branch) ----------
def parse(s):
    out = []
    for row in s.split("|"):
        h, ms = row.split(":")
        out += [int(h) * 60 + int(m) for m in ms.split()]
    return out

TO_QZ_WD = "6:03 19 35 49|7:02 14 26 38 50|8:02 14 26 38 50|9:02 20 40 57|10:15 34 52|11:10 28 46|12:04 22 40 58|13:16 34 52|14:10 28 46|15:04 22 40 58|16:16 34 50|17:02 15 28 40 53|18:06 18 31 44 56|19:10 24 42|20:01 18 36 54|21:12 30 48|22:06 23 38 54|23:09 26 42 57"
TO_QZ_WE = "6:03 19 35 52|7:10 28 46|8:04 22 40 58|9:16 34 52|10:10 28 46|11:04 22 40 58|12:16 34 52|13:10 28 46|14:04 22 40 58|15:16 34 52|16:10 28 46|17:04 22 40 58|18:16 34 52|19:10 28 46|20:04 22 40 58|21:16 34 53|22:12 32 51|23:09 26 42 57"
TO_XBT_WD = "6:11 27 43 56|7:09 21 33 45 57|8:09 21 33 45 57|9:09 28 47|10:06 26 44|11:02 20 38 56|12:14 32 50|13:08 26 44|14:02 20 38 56|15:14 32 50|16:08 26 43 58|17:10 22 35 48|18:00 13 25 38 51|19:03 17 35 52|20:11 29 45|21:03 21 40 57|22:15 32 47|23:03 18 35 51|24:09"
TO_XBT_WE = "6:11 28 44|7:01 19 38 56|8:14 33 51|9:09 27 45|10:03 21 39 57|11:15 33 51|12:09 27 45|13:03 21 39 57|14:15 33 51|15:09 27 45|16:03 21 39 57|17:15 33 51|18:09 27 45|19:03 21 39 57|20:15 33 51|21:09 27 45|22:03 23 43|23:03 18 35 51|24:09"

def sample():
    def tt(station, direction, toward, days, holiday, s):
        return {"station": station, "line": "G-1", "direction": direction, "toward": toward,
                "days": days, "holiday": holiday, "times": parse(s)}
    return {
        "version": "2026-08-31",
        "source": "範例資料：台北捷運小碧潭支線時刻表（2026/8/31 生效）",
        "lines": [{"id": "G-1", "name": "小碧潭支線", "nameEn": "Xiaobitan Branch", "color": "#CFDB00",
                   "stations": [{"id": "G03", "name": "七張", "nameEn": "Qizhang"},
                                {"id": "G03A", "name": "小碧潭", "nameEn": "Xiaobitan"}]}],
        "timetables": [
            tt("G03A", 0, "七張", [1, 2, 3, 4, 5], False, TO_QZ_WD),
            tt("G03A", 0, "七張", [6, 7], True, TO_QZ_WE),
            tt("G03", 1, "小碧潭", [1, 2, 3, 4, 5], False, TO_XBT_WD),
            tt("G03", 1, "小碧潭", [6, 7], True, TO_XBT_WE),
        ],
    }

# ---------- TDX ----------
def token(cid, secret):
    body = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": cid, "client_secret": secret}).encode()
    req = urllib.request.Request(TDX + "/auth/realms/TDXConnect/protocol/openid-connect/token", data=body,
                                 headers={"content-type": "application/x-www-form-urlencoded"})
    return json.load(urllib.request.urlopen(req))["access_token"]

CACHE = os.environ.get("TDX_CACHE") or os.path.join(HERE, ".cache")

def get(tok, path):
    """Cached raw response if this run already fetched it today, else fetch."""
    f = os.path.join(CACHE, datetime.date.today().isoformat(), path.replace("/", "_") + ".json")
    if os.path.exists(f):
        with open(f, encoding="utf-8") as fh:
            return json.load(fh)
    data = fetch(tok, path)
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    return data

def fetch(tok, path):
    """GET with a pause between calls and retries on 429 (TDX limits requests per second)."""
    req = urllib.request.Request(f"{TDX}/api/basic/v2/Rail/Metro/{path}?%24format=JSON",
                                 headers={"authorization": f"Bearer {tok}", "accept-encoding": "identity"})
    for attempt in range(6):
        time.sleep(1.5)
        try:
            return json.load(urllib.request.urlopen(req))
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 5:
                raise
            wait = 5 * (attempt + 1)
            print(f"rate limited on {path}, waiting {wait}s", file=sys.stderr)
            time.sleep(wait)

def minutes(hhmm):
    h, m = map(int, hhmm.split(":")[:2])
    return (h + 24 if h < 4 else h) * 60 + m  # trains after midnight belong to the previous service day

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# Per-train labels by (operator, TrainType). TYMC: 1 = 普通車, 2 = 直達車.
TRAIN_TAGS = {("TYMC", 2): "直達"}

def clean(name):
    """TYMC names end in 站 (三重站); drop it except in 車站 (台北車站)."""
    return name[:-1] if name.endswith("站") and not name.endswith("車站") else name

def row(station, line, direction, toward, days, holiday, trains, dest_name):
    r = {"station": station, "line": line, "direction": direction, "toward": toward,
         "days": list(days), "holiday": holiday, "times": [m for m, _, _ in trains]}
    names = [dest_name[d] for _, d, _ in trains]
    if len(set(names)) > 1 or names and names[0] != toward:
        r["dests"] = names
    tags = [t for _, _, t in trains]
    if any(tags):
        r["tags"] = tags
    return r

def from_tdx(operators):
    tok = token(os.environ["TDX_CLIENT_ID"], os.environ["TDX_CLIENT_SECRET"])
    lines, tables = [], []
    for op in operators:
        meta = {l["LineID"]: l for l in get(tok, f"Line/{op}")}
        for sol in get(tok, f"StationOfLine/{op}"):
            l = meta.get(sol["LineID"], {})
            lines.append({
                "id": f'{op}:{sol["LineID"]}',
                "name": l.get("LineName", {}).get("Zh_tw", sol["LineID"]),
                "nameEn": l.get("LineName", {}).get("En", ""),
                "color": "#" + l.get("LineColor", "#888888").lstrip("#") if l.get("LineColor") else "#888888",
                "stations": [{"id": s["StationID"], "name": clean(s["StationName"]["Zh_tw"]), "nameEn": s["StationName"].get("En", "")}
                             for s in sorted(sol["Stations"], key=lambda s: s["Sequence"])],
            })
        # station position on each line, for operators that omit Direction
        order = {l["id"]: {s["id"]: i for i, s in enumerate(l["stations"])} for l in lines if l["id"].startswith(op + ":")}
        # 1. one record per (station, direction, destination, service day)
        records, dirs_at, dest_name = [], defaultdict(set), {}
        for t in get(tok, f"StationTimeTable/{op}"):
            sd = t.get("ServiceDay", {})
            line = f'{op}:{t["LineID"]}'
            dest_id = t.get("DestinationStationID") or t.get("DestinationStaionID") or ""
            dest_name[dest_id] = clean((t.get("DestinationStationName") or t.get("DestinationStaionName") or {}).get("Zh_tw", ""))
            direction = t.get("Direction")
            if direction is None:
                # Some operators (e.g. NTMC) omit Direction: 0 = toward the end of the line, 1 = toward its start.
                seq = order.get(line, {})
                a, b = seq.get(t["StationID"]), seq.get(dest_id)
                if a is None or b is None or a == b:
                    continue
                direction = 0 if b > a else 1
            dirs_at[(line, t["StationID"])].add(direction)
            trains = [(minutes(tr.get("DepartureTime") or tr["ArrivalTime"]), dest_id,
                       TRAIN_TAGS.get((op, tr.get("TrainType")), "")) for tr in t["Timetables"]]
            key = (t["StationID"], line, direction,
                   tuple(i + 1 for i, d in enumerate(DAYS) if sd.get(d)), bool(sd.get("NationalHolidays")))
            records.append((key, trains))

        # 2. terminals: stations trains only leave in one direction (or never leave)
        def is_terminal(line, sid):
            return len(dirs_at.get((line, sid), ())) <= 1
        terms = defaultdict(set)
        for (station, line, direction, _, _), trains in records:
            for _, did, _ in trains:
                if is_terminal(line, did):
                    terms[(line, direction)].add(did)
        rank = {k: {d: i for i, d in enumerate(sorted(v))} for k, v in terms.items()}

        # 3. merge each direction; where trains split to different terminals (中和新蘆 迴龍/蘆洲,
        #    七張 新店/小碧潭, 淡海 崁頂/漁人碼頭) also add one direction per terminal: 10 + 10*rank + direction.
        merged = defaultdict(list)
        for key, trains in records:
            merged[key] += trains
        for (station, line, direction, days, holiday), trains in merged.items():
            trains.sort()
            ends = sorted({did for _, did, _ in trains if did in rank.get((line, direction), {})},
                          key=lambda d: rank[(line, direction)][d])
            if len(ends) > 1:
                toward = "、".join(dest_name[d] for d in ends)
            else:
                toward = Counter(dest_name[did] for _, did, _ in trains).most_common(1)[0][0]
            tables.append(row(station, line, direction, toward, days, holiday, trains, dest_name))
            if len(ends) > 1:
                for d in ends:
                    sub = [x for x in trains if x[1] == d]
                    tables.append(row(station, line, 10 + 10 * rank[(line, direction)][d] + direction,
                                      dest_name[d], days, holiday, sub, dest_name))
    # Drop lines and stations with no timetable (e.g. driverless lines published only as headways).
    served = {(t["line"], t["station"]) for t in tables}
    for l in lines:
        l["stations"] = [s for s in l["stations"] if (l["id"], s["id"]) in served]
    dropped = [l["name"] for l in lines if not l["stations"]]
    if dropped:
        print("no timetable, skipped:", ", ".join(dropped), file=sys.stderr)
    lines = [l for l in lines if l["stations"]]
    return {"version": datetime.date.today().isoformat(), "source": "交通部 TDX 運輸資料流通服務",
            "lines": lines, "timetables": tables}

CALENDAR = "https://cdn.jsdelivr.net/gh/ruyut/TaiwanCalendar/data/{}.json"

def taiwan_calendar():
    """Weekday holidays and weekend make-up workdays from the government office calendar
    (行政院人事行政總處辦公日曆表, via ruyut/TaiwanCalendar), this year and next if published."""
    holidays, workdays = {}, []
    year = datetime.date.today().year
    for y in (year, year + 1):
        try:
            with urllib.request.urlopen(CALENDAR.format(y), timeout=30) as r:
                days = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404 and y > year:
                continue  # next year's calendar is usually published mid-year
            raise
        for d in days:
            date = datetime.date(int(d["date"][:4]), int(d["date"][4:6]), int(d["date"][6:]))
            weekend = date.isoweekday() >= 6
            if d["isHoliday"] and not weekend:
                holidays[date.isoformat()] = d.get("description") or "國定假日"
            elif not d["isHoliday"] and weekend:
                workdays.append(date.isoformat())
    if not holidays:
        raise RuntimeError("holiday calendar came back empty")
    return {"holidays": holidays, "workdays": sorted(workdays)}

def content_hash(data):
    """Hash of everything except version/hash, so an unchanged timetable keeps its version."""
    body = {k: v for k, v in data.items() if k not in ("version", "hash")}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--operators", default="TRTC", help="comma separated, e.g. TRTC,NTMC,TYMC,KRTC")
    ap.add_argument("--out", help="folder to write timetables.json and version.json (default: ios/Resources)")
    ap.add_argument("--min-lines", type=int, default=0, help="refuse to write if fewer lines than this")
    ap.add_argument("--min-timetables", type=int, default=0, help="refuse to write if fewer timetables than this")
    a = ap.parse_args()
    if not a.sample and not (os.environ.get("TDX_CLIENT_ID") and os.environ.get("TDX_CLIENT_SECRET")):
        sys.exit("Set TDX_CLIENT_ID and TDX_CLIENT_SECRET, or pass --sample.")
    data = sample() if a.sample else from_tdx(a.operators.split(","))
    data["calendar"] = taiwan_calendar()
    if len(data["lines"]) < a.min_lines or len(data["timetables"]) < a.min_timetables:
        sys.exit(f"refusing to write: only {len(data['lines'])} lines, {len(data['timetables'])} timetables")

    out = os.path.join(a.out, "timetables.json") if a.out else OUT
    data["hash"] = content_hash(data)
    if os.path.exists(out):
        with open(out, encoding="utf-8") as f:
            old = json.load(f)
        if old.get("hash") == data["hash"]:
            data["version"] = old.get("version", data["version"])  # unchanged: keep the old version
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    # small file the app checks first, so it only downloads the big one when something changed
    with open(os.path.join(os.path.dirname(out), "version.json"), "w", encoding="utf-8") as f:
        json.dump({"version": data["version"], "hash": data["hash"], "bytes": os.path.getsize(out)}, f)
    print(f"wrote {out}: {len(data['lines'])} lines, {len(data['timetables'])} timetables, "
          f"{len(data['calendar']['holidays'])} weekday holidays, hash {data['hash']}")
