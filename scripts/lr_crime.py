"""Little Rock (AR) Police weekly crime stats -> data/littlerock.json.

LRPD publishes no incident-level data, only a weekly PDF ("Crime Stats for the Week Ending ...") with
year-to-date Part I offense counts for each patrol district. This reads the newest PDF, pulls the
per-district table from each division page, and keeps one snapshot per week so the map can show both
year-to-date totals and the last four weeks (the difference between snapshots).

Runs in GitHub Actions.
"""
import json, os, re, sys, datetime as dt, urllib.request
import pymupdf as fitz  # the division tables are laid out in a way pdfplumber reads as scrambled text

PAGE = "https://littlerock.gov/government/mayors-office/initiatives/crime-reduction-strategy/crime-stats/"
OUT = "data/littlerock.json"
UA = "valley-watch-map/1.0 (github.com/dkoski274/valley-watch-map)"
KEEP_WEEKS = 60
DISTRICTS = {"40", "41", "42", "50", "51", "52", "53", "54", "55", "60", "61", "62", "63", "70", "71", "72", "73",
             "80", "81", "82", "83", "90", "91", "92", "93"}
ROWS = [("hom", r"^All Homicide"), ("rape", r"^Forcible Rape"), ("rob", r"^Robbery"), ("agg", r"^Aggravated Assault"),
        ("violent", r"^Violent Crime"), ("burg", r"^Burglary"), ("larc", r"^Larceny"), ("mvt", r"^Motor Vehicle"),
        ("property", r"^Property Crime"), ("total", r"^TOTAL")]
NUM = re.compile(r"^-?\d[\d,]*$")


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
        return r.read()


def lines_of(page):
    """Group PyMuPDF words into text lines by their vertical position."""
    rows = {}
    for x0, y0, x1, y1, t, *_ in page.get_text("words"):
        key = round((y0 + y1) / 2 / 6)
        rows.setdefault(key, []).append(((x0 + x1) / 2, x0, t))
    return [sorted(v) for _, v in sorted(rows.items())]


def parse(pdf_bytes):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    text = "\n".join(p.get_text() for p in doc)
    m = re.search(r"Week Ending\s+([A-Za-z]+ \d{1,2},? \d{4})", text)
    week = dt.datetime.strptime(m.group(1).replace(",", ""), "%B %d %Y").date().isoformat() if m else None
    m = re.search(r"Jan 1\s*-\s*([A-Za-z]+ \d{1,2}) (\d{4}) vs", text)
    period = f"Jan 1 – {m.group(1)}, {m.group(2)}" if m else None
    districts, divisions = {}, {}
    for page in doc:
        lines = lines_of(page)
        title = " ".join(t for _, _, t in lines[0]) if lines else ""
        div = None
        for ln in lines[:4]:
            s = " ".join(t for _, _, t in ln)
            mm = re.search(r"Comparison\s*-\s*(.+)$", s)
            if mm: div = mm.group(1).strip()
            elif "Comparison Citywide" in s: div = "Citywide"
        cols = None
        for ln in lines:
            ds = [(cx, t) for cx, _, t in ln if t in DISTRICTS]
            if len(ds) >= 4:
                cols = ds
                break
        river = div is not None and "River Market" in " ".join(" ".join(t for _, _, t in l) for l in lines[:4])
        for ln in lines:
            first = next((i for i, (_, _, t) in enumerate(ln) if NUM.match(t)), len(ln))
            label = " ".join(t for _, _, t in ln[:first])
            key = next((k for k, rx in ROWS if re.match(rx, label)), None)
            if not key:
                continue
            nums = [(cx, t) for cx, _, t in ln[first:] if NUM.match(t)]
            if len(nums) >= 2 and div:
                divisions.setdefault("River Market" if river else div, {})[key] = [int(nums[0][1].replace(",", "")), int(nums[1][1].replace(",", ""))]
            if river and nums:
                districts.setdefault("39", {})[key] = int(nums[0][1].replace(",", ""))
            if cols:
                for cx, t in nums:
                    near = min(cols, key=lambda c: abs(c[0] - cx))
                    if abs(near[0] - cx) < 25:
                        districts.setdefault(near[1], {})[key] = int(t.replace(",", ""))
    return week, period, districts, divisions


def main():
    html = get(PAGE).decode("utf-8", "replace")
    links = re.findall(r'href="([^"]*Crime-Stats-for-(?:the-)?Week-Ending[^"]*\.pdf)"', html, re.I)
    if not links:
        sys.exit("no weekly PDF link found")
    url = links[0]
    week, period, districts, divisions = parse(get(url))
    if not week or len(districts) < 20:
        sys.exit(f"parse looks wrong: week={week} districts={len(districts)}")
    # sanity check: district totals in each division should add up to that division's total
    sums = {}
    for d, v in districts.items():
        if d != "39":
            sums[d[0]] = sums.get(d[0], 0) + v.get("total", 0)
    for name, first in (("12th St Station Division", "45"), ("Northwest", "67"), ("Southwest", "89")):
        div = next((v for k, v in divisions.items() if k.lower().startswith(name.lower()[:6])), None)
        got = sum(sums.get(c, 0) for c in first)
        if div and "total" in div and abs(div["total"][0] - got) > 2:
            print(f"warning: {name} districts add to {got}, division total {div['total'][0]}", file=sys.stderr)
    old = json.load(open(OUT)) if os.path.exists(OUT) else {}
    weeks = old.get("weeks", {})
    weeks[week] = districts
    weeks = dict(sorted(weeks.items())[-KEEP_WEEKS:])
    data = {"source": url, "week": week, "period": period, "updated": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%MZ"),
            "districts": districts, "divisions": divisions, "weeks": weeks}
    os.makedirs("data", exist_ok=True)
    json.dump(data, open(OUT, "w"), separators=(",", ":"))
    print(f"week {week}: {len(districts)} districts, {len(weeks)} weekly snapshots")


if __name__ == "__main__":
    main()
