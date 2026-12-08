"""New York City (NYPD) complaints -> data/nyc.json.

NYPD publishes "NYPD Complaint Data Current (Year To Date)" on NYC Open Data (dataset 5uac-w243), refreshed
quarterly, so the newest records are usually 1-3 months old. Filtered API queries on this large dataset often
time out, so this job downloads the dataset's CSV export, keeps the newest KEEP_DAYS days (counted back from the
newest report date in the file, not from today) and writes a compact file the map loads.

Locations are NYPD's own, placed at the middle of the block or the intersection. Records NYPD publishes without a
location (it withholds them for sensitive offenses such as rape and murder) are left out. The suspect's age group,
race and sex are kept as NYPD recorded them on the complaint (often unknown); victim details are not copied.

Runs in GitHub Actions.
"""
import csv, io, json, os, re, sys, datetime as dt, urllib.request

CSV_URL = "https://data.cityofnewyork.us/api/views/5uac-w243/rows.csv?accessType=DOWNLOAD"
OUT = "data/nyc.json"
UA = "Mozilla/5.0 (valley-watch-map; github.com/dkoski274/valley-watch-map)"
KEEP_DAYS = 95

PERSON = re.compile(r"MURDER|HOMICIDE|RAPE|SEX CRIMES|ROBBERY|ASSAULT|KIDNAPPING|HARRASSMENT|HARASSMENT|AGAINST THE PERSON|"
                    r"STRANGULATION|MENACING|RECKLESS ENDANGERMENT|JOSTLING|UNLAWFUL IMPRISONMENT|CHILD ABANDON|"
                    r"ENDAN WELFARE INCOMP", re.I)
PROPERTY = re.compile(r"BURGLAR|LARCENY|THEFT|STOLEN|MISCHIEF|ARSON|FRAUD|FORGERY|TRESPASS|"
                      r"UNAUTHORIZED USE|PETIT LARCENY|BURGLAR'S TOOLS|OTHER OFFENSES RELATED TO THEF", re.I)


def kind(ofns):
    o = ofns or ""
    if PERSON.search(o):
        return "Person"
    if PROPERTY.search(o):
        return "Property"
    return "Society" if o else "Other"


def day(s):
    s = (s or "").strip()
    for f in ("%m/%d/%Y", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(s[:26] if "T" in s else s[:10], f).date()
        except ValueError:
            pass
    return None


def title(s):
    s = (s or "").strip()
    if not s or s == "(null)":
        return ""
    return " ".join(w if w in ("NYC", "MTA", "NYCHA") else w.capitalize() for w in s.split())


def suspect(row, g):
    """Suspect description as NYPD recorded it: age group, race, sex; blank parts when unknown."""
    bad = {"", "(NULL)", "UNKNOWN", "NULL", "U"}
    age = g(row, "susp_age_group").strip().upper()
    age = age if re.fullmatch(r"<18|18-24|25-44|45-64|65\+", age) else ""
    race = g(row, "susp_race").strip().upper()
    race = "" if race in bad else title(race).replace("Amer ", "American ").replace("/alaskan", "/Alaskan")
    sex = {"M": "Male", "F": "Female", "L": "Female", "D": "Other", "E": "Other", "I": "Other"}.get(g(row, "susp_sex").strip().upper(), "")
    return "|".join([age, race, sex])


def main():
    req = urllib.request.Request(CSV_URL, headers={"User-Agent": UA})
    raw = []
    with urllib.request.urlopen(req, timeout=900) as r:
        text = io.TextIOWrapper(r, encoding="utf-8-sig", errors="replace", newline="")
        rd = csv.DictReader(text)
        cols = {c.lower(): c for c in rd.fieldnames or []}
        need = ["cmplnt_num", "rpt_dt", "cmplnt_fr_dt", "cmplnt_fr_tm", "ofns_desc", "pd_desc", "law_cat_cd",
                "boro_nm", "addr_pct_cd", "prem_typ_desc", "latitude", "longitude", "susp_age_group", "susp_race", "susp_sex"]
        miss = [c for c in need if c not in cols]
        if miss:
            sys.exit(f"CSV is missing columns {miss}: {rd.fieldnames}")
        g = lambda row, c: row.get(cols[c], "")
        for row in rd:
            try:
                lat, lng = float(g(row, "latitude")), float(g(row, "longitude"))
            except ValueError:
                continue
            if not (40.4 < lat < 41.0 and -74.3 < lng < -73.6):
                continue
            rep = day(g(row, "rpt_dt"))
            if not rep:
                continue
            raw.append((rep, lat, lng, row, g))
    if not raw:
        sys.exit("no located complaints in the download")
    newest = max(r[0] for r in raw)
    cutoff = newest - dt.timedelta(days=KEEP_DAYS - 1)
    types, areas, susps, rows, seen = {}, {}, {}, [], set()
    idx = lambda d, k: d.setdefault(k, len(d))
    for rep, lat, lng, row, g in raw:
        if rep < cutoff:
            continue
        num = g(row, "cmplnt_num")
        if num in seen:
            continue
        seen.add(num)
        ofns = g(row, "ofns_desc")
        occ = day(g(row, "cmplnt_fr_dt"))
        tm = re.sub(r"\D", "", g(row, "cmplnt_fr_tm"))[:4]
        occ_s = occ.strftime("%Y%m%d") + (tm.zfill(4) if tm and occ else "") if occ and occ >= dt.date(2000, 1, 1) else ""
        t = "|".join([kind(ofns), title(ofns) or "Other", title(g(row, "pd_desc")), title(g(row, "law_cat_cd"))])
        pct = g(row, "addr_pct_cd").strip()
        area = f"{title(g(row, 'boro_nm'))} · Pct {pct}" if pct else title(g(row, "boro_nm"))
        rows.append([round(lat, 5), round(lng, 5), idx(types, t), rep.strftime("%Y%m%d"), occ_s,
                     idx(areas, area), title(g(row, "prem_typ_desc")), idx(susps, suspect(row, g))])
    rows.sort(key=lambda r: r[3])
    prem = {}
    for r in rows:
        r[6] = idx(prem, r[6])
    out = {"newest": newest.isoformat(), "oldest": cutoff.isoformat(), "generated": dt.datetime.utcnow().isoformat() + "Z",
           "source": "NYPD Complaint Data Current (Year To Date), NYC Open Data 5uac-w243",
           "types": list(types), "areas": list(areas), "suspects": list(susps), "premises": list(prem), "rows": rows}
    os.makedirs("data", exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"{len(rows)} complaints {cutoff}..{newest}, {os.path.getsize(OUT)/1e6:.1f} MB")


if __name__ == "__main__":
    main()
