"""Portland (OR) Police Bureau reported offenses -> data/portland.json.

PPB publishes one CSV per year through its Tableau "PPB Open Data Downloads" workbook, refreshed about
monthly (roughly 30 days after each month ends). Browsers can't read it directly (no CORS), so this job
downloads the current and previous year, keeps the last ~400 days of offenses that have a location, and
writes a compact file the map loads.

Locations are PPB's own: addresses at the 100-block midpoint or the intersection centroid. Sensitive cases
(case numbers with an "X") come without a location and are left out, as are rows with no coordinates.

Runs in GitHub Actions.
"""
import csv, io, json, os, sys, datetime as dt, urllib.request

URL = "https://public.tableau.com/views/PPBOpenDataDownloads/New_Offense_Data_{year}.csv?:showVizHome=no"
OUT = "data/portland.json"
UA = "Mozilla/5.0 (valley-watch-map; github.com/dkoski274/valley-watch-map)"
KEEP_DAYS = 400


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=300) as r:
        return r.read().decode("utf-8-sig", "replace")


def day(s):
    try:
        return dt.datetime.strptime(s.strip(), "%m/%d/%Y").date()
    except Exception:
        return None


def main():
    today = dt.date.today()
    cutoff = today - dt.timedelta(days=KEEP_DAYS)
    rows, seen, newest = [], set(), None
    types, addrs, hoods = {}, {}, {}
    idx = lambda d, k: d.setdefault(k, len(d))
    got_any = False
    for year in (today.year - 1, today.year):
        try:
            text = get(URL.format(year=year))
        except Exception as e:
            print(f"{year}: download failed: {e}", file=sys.stderr)
            continue
        if not text.startswith("Address,") and "CaseNumber" not in text[:300]:
            print(f"{year}: not a CSV", file=sys.stderr)
            continue
        got_any = True
        for r in csv.DictReader(io.StringIO(text)):
            rep = day(r.get("ReportDate", ""))
            if not rep or rep < cutoff:
                continue
            try:
                lat, lng = float(r["OpenDataLat"]), float(r["OpenDataLon"])
            except (TypeError, ValueError, KeyError):
                continue
            if not (44.9 < lat < 46.0 and -123.3 < lng < -121.9):
                continue
            key = (r["CaseNumber"], r["OffenseType"])
            if key in seen:
                continue
            seen.add(key)
            occ = day(r.get("OccurDate", "")) or rep
            t = (r.get("OccurTime") or "").strip().zfill(4) if (r.get("OccurTime") or "").strip().isdigit() else ""
            ty = idx(types, f'{(r.get("CrimeAgainst") or "Other").strip()}|{(r.get("OffenseCategory") or "").strip()}|{(r.get("OffenseType") or "").strip()}')
            rows.append([round(lat, 5), round(lng, 5), ty, rep.strftime("%Y%m%d"), occ.strftime("%Y%m%d") + (t or ""),
                         idx(addrs, (r.get("Address") or "").strip()), idx(hoods, (r.get("Neighborhood") or "").strip())])
            newest = max(newest or rep, rep)
    if not got_any or len(rows) < 1000:
        sys.exit(f"too little data ({len(rows)} rows); keeping the previous file")
    rows.sort(key=lambda r: r[3])
    inv = lambda d: [k for k, _ in sorted(d.items(), key=lambda kv: kv[1])]
    data = {"updated": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%MZ"), "newest": newest.isoformat(),
            "cols": ["lat", "lng", "type", "reported", "occurred", "addr", "hood"],
            "types": inv(types), "addrs": inv(addrs), "hoods": inv(hoods), "rows": rows}
    os.makedirs("data", exist_ok=True)
    json.dump(data, open(OUT, "w"), separators=(",", ":"))
    print(f"{len(rows)} offenses, newest report {newest}, {os.path.getsize(OUT) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
