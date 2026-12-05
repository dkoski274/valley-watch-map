"""Build a rolling 48-hour file of geolocated conflict events from GDELT 2.0 (15-minute export files).

Runs in GitHub Actions. Keeps violent events (CAMEO 180-186 except 182/184, 190-196, 200-204), city-level
locations only, and drops weakly reported events. Output: out/gdelt.json, published to the gdelt-data branch.
"""
import csv, io, json, sys, time, zipfile, urllib.request, datetime as dt

UA = "valley-watch-map/1.0 (github.com/dkoski274/valley-watch-map)"
STATE_URL = "https://raw.githubusercontent.com/dkoski274/valley-watch-map/gdelt-data/gdelt.json"
BASE = "http://data.gdeltproject.org/gdeltv2/"
KEEP_HOURS = 48
FILTER_VERSION = 2
LABELS = {
    "180": "Unconventional violence", "181": "Abduction, hijacking or hostage taking",
    "183": "Bombing", "1831": "Suicide bombing", "1832": "Vehicle bombing", "1833": "Roadside bombing",
    "1834": "Bombing of a location", "185": "Attempted assassination", "186": "Assassination",
    "190": "Military force", "191": "Blockade", "192": "Occupation of territory", "193": "Small-arms fighting",
    "194": "Artillery or tank fighting", "195": "Air strike", "1951": "Precision-guided air strike",
    "1952": "Drone strike", "196": "Ceasefire violation",
    "200": "Mass violence", "201": "Mass expulsion", "202": "Mass killing", "203": "Ethnic cleansing",
    "204": "Weapons of mass destruction", "2041": "Chemical, biological or radiological attack", "2042": "Nuclear detonation",
}


# Codes that news coders also use loosely (police shootings, political rhetoric): only kept with an armed actor
GENERIC = {"180", "190", "191", "192", "193"}
ARMED = {"MIL", "REB", "INS", "SEP", "UAF"}


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def category(code):
    if code.startswith("18"): return "terror"     # bombings, assassinations, hostage taking
    if code.startswith("19"): return "combat"     # armed conflict between forces
    return "mass"                                 # mass violence


def wanted(code):
    if code.startswith("182") or code.startswith("184"): return False   # physical assault / human shields: mostly crime noise
    return code[:2] in ("18", "19", "20")


def parse(raw):
    out = []
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        name = z.namelist()[0]
        text = z.read(name).decode("utf-8", "replace")
    for row in csv.reader(io.StringIO(text), delimiter="\t"):
        if len(row) < 61: continue
        code, root = row[26], row[28]
        if row[25] != "1" or not wanted(code): continue
        types = {t for t in (row[12], row[13], row[14], row[22], row[23], row[24]) if t}
        if code[:3] in GENERIC and not (types & ARMED): continue   # vague fighting codes need an armed group involved
        if row[51] not in ("3", "4"): continue            # city-level locations only (skip country/state centroids)
        try:
            lat, lng = float(row[56]), float(row[57])
            sources, mentions = int(row[32] or 0), int(row[31] or 0)
        except ValueError:
            continue
        if sources < 2 and mentions < 6: continue          # drop weakly reported events
        out.append({
            "id": row[0], "code": code, "label": LABELS.get(code) or LABELS.get(code[:3]) or "Violent event",
            "cat": category(code), "a1": row[6].title(), "a2": row[16].title(),
            "place": row[52], "cc": row[53], "lat": round(lat, 4), "lng": round(lng, 4),
            "sources": sources, "mentions": mentions, "added": row[59], "url": row[60],
        })
    return out


def stamps_since(last, now):
    t = now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)
    out = []
    while t > last and len(out) < KEEP_HOURS * 4:
        out.append(t.strftime("%Y%m%d%H%M%S")); t -= dt.timedelta(minutes=15)
    return sorted(out)


def main():
    now = dt.datetime.utcnow()
    try:
        state = json.loads(get(STATE_URL + "?t=%d" % time.time()))
        if state.get("filter") != FILTER_VERSION: raise ValueError("filter changed, rebuild")
    except Exception:
        state = {"last": None, "events": []}
    last = dt.datetime.strptime(state["last"], "%Y%m%d%H%M%S") if state.get("last") else now - dt.timedelta(hours=24)
    events = {e["id"]: e for e in state.get("events", [])}
    got = 0
    latest = state.get("last")
    for st in stamps_since(last, now - dt.timedelta(minutes=5)):
        try:
            evs = parse(get(f"{BASE}{st}.export.CSV.zip"))
        except Exception as e:
            print("skip", st, e, file=sys.stderr); continue
        for e in evs: events[e["id"]] = e
        got += 1; latest = st
    cutoff = (now - dt.timedelta(hours=KEEP_HOURS)).strftime("%Y%m%d%H%M%S")
    kept = [e for e in events.values() if e["added"] >= cutoff]
    # the same incident is often reported as several events; keep the best-sourced one per article
    by_url = {}
    for e in kept:
        k = e["url"] or e["id"]
        if k not in by_url or e["sources"] > by_url[k]["sources"]: by_url[k] = e
    kept = sorted(by_url.values(), key=lambda e: e["added"])
    import os; os.makedirs("out", exist_ok=True)
    json.dump({"updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "last": latest, "filter": FILTER_VERSION, "source": "The GDELT Project (gdeltproject.org)",
               "events": kept}, open("out/gdelt.json", "w"), separators=(",", ":"))
    print(f"{got} new 15-minute files, {len(kept)} events in the last {KEEP_HOURS} h")


if __name__ == "__main__":
    main()
