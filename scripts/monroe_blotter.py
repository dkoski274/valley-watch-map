"""Fetch Monroe (WA) Police weekly blotter PDFs, parse entries, geocode, save data/monroe.json.

Runs in GitHub Actions. Keeps history across runs (the city only keeps ~30 days online).
"""
import io, json, re, sys, time, datetime as dt, urllib.parse, urllib.request
import pdfplumber

LIST_URL = "https://monroewa.gov/296/Blotter-News"
BASE = "https://monroewa.gov/"
OUT = "data/monroe.json"
UA = "valley-watch-map/1.0 (github.com/dkoski274/valley-watch-map)"
KEEP_DAYS = 400

# Calls that are not crimes or that point at vulnerable people are left off the map.
SKIP = re.compile(r"\b(CPS|APS|child protect|adult protect|welfare|mental|crisis|suicid|death|deceased|overdose|sex|rape|molest|indecent|lewd|runaway|missing|found property|lost property|animal|civil|assist|info|information|agency|transport|false alarm|alarm|escort)\b|^property$", re.I)
PERSON = re.compile(r"assault|harass|threat|domestic|\bDV\b|intimidat|kidnap|stalk|menac|violation of (a )?(no.contact|protection|court) order|NCO|VNCO|reckless endanger", re.I)
SOCIETY = re.compile(r"\bDUI\b|warrant|drug|narcot|controlled substance|trespass|weapon|firearm|disorderly|liquor|minor in possession|\bMIP\b|obstruct|resist|eluding|DWLS|suspended|license|prostitut", re.I)
PROPERTY = re.compile(r"burglar|theft|shoplift|steal|stolen|prowl|mischief|vandal|graffiti|fraud|forger|identity|robber|arson|embezzl|possession of stolen|PSP|\bTMV|taking motor|counterfeit|scam", re.I)
ROW = re.compile(r"^(\d{1,2}/\d{1,2}/\d{4})\s+(\d{1,2}:\d{2})\s+(.*?)\s+(\d{4}-\d{6,9})\s+(.*)$")


def get(url, data=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def blotter_links():
    html = get(LIST_URL).decode("utf-8", "replace")
    links = {}
    for m in re.finditer(r'href="([^"]*Archive\.aspx\?ADID=(\d+))"[^>]*>(.*?)</a>', html, re.I | re.S):
        label = re.sub(r"<[^>]+>", " ", m.group(3))
        if "blotter" in label.lower():
            links[m.group(2)] = urllib.parse.urljoin(BASE, m.group(1).replace("&amp;", "&"))
    return links


def parse_pdf(raw):
    """Split each line into columns using the x positions of the Location and Comments headers."""
    rows, cols = [], None
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        for page in pdf.pages:
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False, x_tolerance=1.5)
            hdr = {w["text"].lower(): w["x0"] for w in words if w["text"].lower() in ("location", "comments", "comment")}
            if "location" in hdr:
                cols = (hdr["location"] - 2, hdr.get("comments", hdr.get("comment", 10**6)) - 2)
            if not cols:
                continue
            lines = []
            for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
                if lines and abs(lines[-1][0] - w["top"]) <= 3:
                    lines[-1][1].append(w)
                else:
                    lines.append([w["top"], [w]])
            for _, ws in lines:
                whole = " ".join(w["text"] for w in ws).strip()
                if re.fullmatch(r"(January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}", whole):
                    continue  # date heading between groups of rows
                left = " ".join(w["text"] for w in ws if w["x0"] < cols[0])
                loc = " ".join(w["text"] for w in ws if cols[0] <= w["x0"] < cols[1])
                com = " ".join(w["text"] for w in ws if w["x0"] >= cols[1])
                m = re.match(r"^(\d{1,2}/\d{1,2}/\d{4})\s+(\d{1,2}:\d{2})\s*(.*)$", left)
                if m:
                    rest = m.group(3)
                    n = re.search(r"(\d{4}-\d{6,9})", rest)
                    typ = (rest[:n.start()] if n else rest).strip()
                    rows.append(dict(date=m.group(1), time=m.group(2), type=typ, num=n.group(1) if n else "", loc=loc, note=com))
                elif rows and (loc or com) and not re.search(r"^(call|incident)\b", left.strip(), re.I):
                    # wrapped text belongs to the row above
                    if left.strip() and not re.match(r"^[A-Z][a-z]+ \d{1,2}, \d{4}$", left.strip()):
                        rows[-1]["type"] = (rows[-1]["type"] + " " + left).strip()
                    if loc: rows[-1]["loc"] = (rows[-1]["loc"] + " " + loc).strip()
                    if com: rows[-1]["note"] = (rows[-1]["note"] + " " + com).strip()
    return rows


def norm_loc(loc):
    loc = re.sub(r"\s+", " ", loc or "").strip()
    loc = re.sub(r"\b(BLK|BLOCK)\b\.?\s*(OF\s+)?", "", loc, flags=re.I).strip()
    return loc


def census(addr):
    q = urllib.parse.urlencode({"address": f"{addr}, Monroe, WA 98272", "benchmark": "Public_AR_Current", "format": "json"})
    j = json.loads(get("https://geocoding.geo.census.gov/geocoder/locations/onelineaddress?" + q))
    m = j.get("result", {}).get("addressMatches") or []
    if m:
        c = m[0]["coordinates"]
        return [round(c["y"], 5), round(c["x"], 5)]
    return None


def nominatim(q):
    time.sleep(1.1)  # usage policy: max 1 request per second
    url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode({"q": q, "format": "json", "limit": 1, "countrycodes": "us", "viewbox": "-122.10,47.92,-121.85,47.80", "bounded": 1})
    j = json.loads(get(url))
    return [round(float(j[0]["lat"]), 5), round(float(j[0]["lon"]), 5)] if j else None


def geocode(loc, cache):
    if loc in cache:
        return cache[loc]
    p = None
    try:
        if "/" in loc or "&" in loc:
            a, b = [s.strip() for s in re.split(r"[/&]", loc, 1)]
            p = nominatim(f"{a} & {b}, Monroe, WA") or nominatim(f"{a}, Monroe, WA")
        else:
            p = census(loc) or nominatim(f"{loc}, Monroe, WA")
    except Exception as e:
        print("geocode error", loc, e, file=sys.stderr)
        return None  # don't cache failures caused by errors
    if p and not (47.80 <= p[0] <= 47.92 and -122.10 <= p[1] <= -121.85):
        p = None  # outside the Monroe area: bad match
    cache[loc] = p
    return p


def category(t):
    if PERSON.search(t): return "Person"
    if PROPERTY.search(t): return "Property"
    if SOCIETY.search(t): return "Society"
    return "Other"


def main():
    try:
        data = json.load(open(OUT))
    except Exception:
        data = {"done": [], "geo": {}, "rows": []}
    done, cache, rows = set(data.get("done", [])), data.get("geo", {}), data.get("rows", [])
    seen = {(r["num"], r["type"], r["when"]) for r in rows}
    links = blotter_links()
    print(f"{len(links)} blotter links, {len(done)} already processed")
    for adid, url in sorted(links.items()):
        if adid in done:
            continue
        raw = get(url)
        if not raw.startswith(b"%PDF"):
            print("not a PDF", adid); continue
        parsed = parse_pdf(raw)
        added = skipped = unplaced = 0
        for r in parsed:
            t = r["type"] or ""
            if not t or SKIP.search(t):
                skipped += 1; continue
            mo, d, y = r["date"].split("/")
            when = f"{y}-{int(mo):02d}-{int(d):02d}T{r['time'].zfill(5)}:00"
            key = (r["num"], t, when)
            if key in seen:
                continue
            loc = norm_loc(r["loc"])
            p = geocode(loc, cache) if loc else None
            if not p:
                unplaced += 1; continue
            rows.append({"when": when, "type": t, "cat": category(t), "num": r["num"], "loc": r["loc"], "note": r["note"][:300], "lat": p[0], "lng": p[1]})
            seen.add(key); added += 1
        print(f"ADID {adid}: {len(parsed)} entries, {added} added, {skipped} skipped (non-crime/sensitive), {unplaced} not placed")
        if parsed:
            done.add(adid)
    cutoff = (dt.date.today() - dt.timedelta(days=KEEP_DAYS)).isoformat()
    rows = sorted((r for r in rows if r["when"][:10] >= cutoff), key=lambda r: r["when"])
    json.dump({"updated": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"), "done": sorted(done), "geo": cache, "rows": rows}, open(OUT, "w"), indent=0)
    print(f"{len(rows)} rows saved")


if __name__ == "__main__":
    main()
