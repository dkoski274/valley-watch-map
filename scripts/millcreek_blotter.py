"""Mill Creek (WA) Police weekly blotter PDFs -> data/millcreek.json.

Each blotter lists cases as: case number, date and time, location (100-block or intersection), and a short
narrative. The city keeps about the last month of blotters linked on its page; older PDFs usually stay online,
so the first run also tries the usual file names for the past year. Entries are placed with the Census geocoder
(OpenStreetMap Nominatim as a fallback), classified from the narrative, and kept for about 400 days.

Calls that are not crimes, or that point at vulnerable people, are left off, as with Monroe.

Runs in GitHub Actions.
"""
import io, json, re, sys, time, datetime as dt, urllib.parse, urllib.request, urllib.error
import pdfplumber

PAGE = "https://millcreekwa.gov/city_government/police_department/police_blotter"
BASE = "https://millcreekwa.gov"
OUT = "data/millcreek.json"
UA = "valley-watch-map/1.0 (github.com/dkoski274/valley-watch-map)"
KEEP_DAYS = 400
BOX = (47.82, 47.90, -122.27, -122.13)  # lat min/max, lng min/max around Mill Creek

SKIP = re.compile(r"\b(runaway|welfare|mental|behavioral|crisis|suicid|death|deceased|overdose|sex\w*|rape|molest|indecent|lewd|child protective|CPS|adult protective|APS|missing|lost (and|or|&) found|found property|lost property|property (lost|found)|animal|ammo for destruction|ammunition for destruction|assist(ed)? (fire|medic|the fire))\b", re.I)
RULES = [  # (pattern, label, category) - first match wins
    (r"robber", "Robbery", "Person"),
    (r"\bassault|\bDV\b|domestic", "Assault / domestic", "Person"),
    (r"harass|threat|stalk|intimidat|menac", "Harassment / threats", "Person"),
    (r"(no.contact|protection|court|restraining|anti.harassment) order|order violation", "Order violation", "Person"),
    (r"kidnap|unlawful imprisonment", "Kidnapping", "Person"),
    (r"burglar|breaking into|broke into", "Burglary", "Property"),
    (r"stolen vehicle|vehicle theft|car theft|motor vehicle theft|vehicle was recovered|recovered stolen", "Vehicle theft / recovery", "Property"),
    (r"vehicle prowl|car prowl|prowl", "Vehicle prowl", "Property"),
    (r"shoplift", "Shoplifting", "Property"),
    (r"\btheft|stole|steal|larceny|package", "Theft", "Property"),
    (r"fraud|scam|forger|identity theft|counterfeit|embezzl", "Fraud", "Property"),
    (r"malicious mischief|vandal|graffiti|damage", "Vandalism", "Property"),
    (r"\bDUI\b|under the influence|impaired", "DUI", "Society"),
    (r"warrant", "Warrant arrest", "Society"),
    (r"drug|narcotic|controlled substance|VUCSA|fentanyl|meth", "Drugs", "Society"),
    (r"weapon|firearm|gun|shots", "Weapons", "Society"),
    (r"trespass", "Trespass", "Society"),
    (r"DWLS|suspended license|driving while (license )?suspended|elud|reckless driv|hit and run|unlawful transit", "Traffic crime", "Society"),
    (r"disorderly|disturbance|fight|obstruct|resist", "Disorder", "Society"),
]
RULES = [(re.compile(p, re.I), l, c) for p, l, c in RULES]
CASE = re.compile(r"^\d{4}-\d{6,9}$")
SUFFIX = re.compile(r"^(HWY|ST|AVE|RD|DR|BLVD|WAY|PL|CT|LN|LOOP|PKWY|SE|NE|SW|NW|N|S|E|W)$")


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
        return r.read()


def exists(url):
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status == 200 and "pdf" in (r.headers.get("Content-Type") or "").lower()
    except Exception:
        return False


def page_links():
    html = get(PAGE).decode("utf-8", "replace")
    return [urllib.parse.urljoin(BASE, h) for h in re.findall(r'href="([^"]*blotter[^"]*\.pdf)"', html, re.I)]


def guess_links(weeks=56):
    """Blotters run Friday to Thursday and are filed under the month they were posted."""
    today = dt.date.today()
    end = today - dt.timedelta(days=(today.weekday() - 3) % 7)  # most recent Thursday
    for k in range(weeks):
        e = end - dt.timedelta(weeks=k)
        s = e - dt.timedelta(days=6)
        for fmt in ("%m-%d-%y", "%m-%d-%Y"):
            name = f"{s.strftime(fmt)}-{e.strftime(fmt)}-blotter"
            for folder in {e.strftime("%Y-%m"), (e + dt.timedelta(days=10)).strftime("%Y-%m")}:
                for suf in ("", "_0", "_1"):
                    yield e.isoformat(), f"{BASE}/sites/default/files/{folder}/{name}{suf}.pdf"


def parse_pdf(raw):
    out = []
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        for page in pdf.pages:
            words = page.extract_words(x_tolerance=1.5)
            anchors = [w for w in words if CASE.match(w["text"]) and w["x0"] < 120]
            if not anchors:
                continue
            desc_x = min((w["x0"] for w in words if w["x0"] > 380 and any(abs(w["top"] - a["top"]) < 3 for a in anchors)), default=410) - 3
            lines = []
            for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
                if lines and abs(lines[-1][0] - w["top"]) <= 3:
                    lines[-1][1].append(w)
                else:
                    lines.append([w["top"], [w]])
            # entries are separated by a larger vertical gap than the lines inside one narrative
            blocks, prev = [], None
            for top, ws in lines:
                if prev is None or top - prev > 20:
                    blocks.append([])
                blocks[-1].append((top, ws))
                prev = top
            for b in blocks:
                head = next(((t, ws) for t, ws in b if any(CASE.match(w["text"]) and w["x0"] < 120 for w in ws)), None)
                if not head:
                    continue
                ws = head[1]
                left = [w for w in ws if w["x0"] < desc_x]
                toks = [w["text"] for w in sorted(left, key=lambda w: w["x0"])]
                if len(toks) < 3 or not re.match(r"\d{1,2}/\d{1,2}/\d{4}", toks[1]):
                    continue
                # a long location spills its last word (HWY, AVE...) into the narrative column on the same line
                spill = []
                for w in sorted((w for w in ws if w["x0"] >= desc_x), key=lambda w: w["x0"]):
                    if not SUFFIX.match(w["text"]):
                        break
                    spill.append(w)
                toks += [w["text"] for w in spill]
                note = " ".join(w["text"] for _, l in b for w in sorted(l, key=lambda w: w["x0"]) if w["x0"] >= desc_x and w not in spill)
                out.append(dict(num=toks[0], date=toks[1], time=toks[2], loc=" ".join(toks[3:]), note=re.sub(r"\s+", " ", note).strip()))
    return out


def norm_loc(loc):
    loc = re.sub(r"\s+", " ", loc or "").strip()
    return re.sub(r"\b(BLK|BLOCK)\b\.?\s*(OF\s+)?", "", loc, flags=re.I).strip()


def census(addr):
    q = urllib.parse.urlencode({"address": f"{addr}, Mill Creek, WA 98012", "benchmark": "Public_AR_Current", "format": "json"})
    m = json.loads(get("https://geocoding.geo.census.gov/geocoder/locations/onelineaddress?" + q)).get("result", {}).get("addressMatches") or []
    return [round(m[0]["coordinates"]["y"], 5), round(m[0]["coordinates"]["x"], 5)] if m else None


def nominatim(q):
    time.sleep(1.1)  # usage policy: max 1 request per second
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode({"q": q, "format": "json", "limit": 1, "countrycodes": "us", "viewbox": f"{BOX[2]},{BOX[1]},{BOX[3]},{BOX[0]}", "bounded": 1})
    j = json.loads(get(url))
    return [round(float(j[0]["lat"]), 5), round(float(j[0]["lon"]), 5)] if j else None


def geocode(loc, cache):
    if loc in cache:
        return cache[loc]
    try:
        if "/" in loc or "&" in loc:
            a, b = [s.strip() for s in re.split(r"[/&]", loc, 1)]
            p = nominatim(f"{a} & {b}, Mill Creek, WA") or nominatim(f"{a}, Mill Creek, WA")
        else:
            p = census(loc) or nominatim(f"{loc}, Mill Creek, WA")
    except Exception as e:
        print("geocode error", loc, e, file=sys.stderr)
        return None  # don't cache failures caused by errors
    if p and not (BOX[0] <= p[0] <= BOX[1] and BOX[2] <= p[1] <= BOX[3]):
        p = None
    cache[loc] = p
    return p


def main():
    try:
        data = json.load(open(OUT))
    except Exception:
        data = {"done": [], "tried": [], "geo": {}, "rows": []}
    done, tried, cache, rows = set(data.get("done", [])), set(data.get("tried", [])), data.get("geo", {}), data.get("rows", [])
    seen = {(r["num"], r["when"]) for r in rows}
    urls = []
    try:
        urls += page_links()
    except Exception as e:
        print("blotter page failed:", e, file=sys.stderr)
    old = dt.date.today() - dt.timedelta(days=21)
    found_weeks = set()
    for week, url in guess_links():
        if week in tried or week in found_weeks or url in done:
            continue
        if exists(url):
            urls.append(url); found_weeks.add(week)
    for week, _ in guess_links():
        if dt.date.fromisoformat(week) < old:
            tried.add(week)  # older weeks: searched once, never again
    for url in dict.fromkeys(urls):
        if url in done:
            continue
        try:
            raw = get(url)
        except Exception as e:
            print("download failed", url, e, file=sys.stderr); continue
        if not raw.startswith(b"%PDF"):
            continue
        parsed = parse_pdf(raw)
        added = skipped = unplaced = 0
        for r in parsed:
            note = r["note"]
            rule = next(((l, c) for rx, l, c in RULES if rx.search(note)), None)
            if SKIP.search(note) or not rule:
                skipped += 1; continue
            mo, d, y = r["date"].split("/")
            when = f"{y}-{int(mo):02d}-{int(d):02d}T{r['time'][:5]}:00"
            if (r["num"], when) in seen:
                continue
            p = geocode(norm_loc(r["loc"]), cache) if r["loc"] else None
            if not p:
                unplaced += 1; continue
            rows.append({"when": when, "type": rule[0], "cat": rule[1], "num": r["num"], "loc": r["loc"], "note": note[:400], "lat": p[0], "lng": p[1]})
            seen.add((r["num"], when)); added += 1
        print(f"{url.rsplit('/', 1)[-1]}: {len(parsed)} entries, {added} added, {skipped} skipped (non-crime/sensitive), {unplaced} not placed")
        if parsed:
            done.add(url)
    cutoff = (dt.date.today() - dt.timedelta(days=KEEP_DAYS)).isoformat()
    rows = sorted((r for r in rows if r["when"][:10] >= cutoff), key=lambda r: r["when"])
    json.dump({"updated": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"), "done": sorted(done), "tried": sorted(tried), "geo": cache, "rows": rows}, open(OUT, "w"), indent=0)
    print(f"{len(rows)} rows saved")


if __name__ == "__main__":
    main()
