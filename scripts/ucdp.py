"""UCDP (Uppsala Conflict Data Program) georeferenced organized-violence events -> data/ucdp.json.

Uses the UCDP API (https://ucdp.uu.se/apidocs/) with the access token in the UCDP_TOKEN secret (sent in the
x-ucdp-access-token header; never written anywhere). Combines:
  - the GED Candidate releases for the current year (a quarterly release plus monthly ones), which run about a
    month behind, and
  - the final GED release for the end of last year,
keeps the last ~13 months, and writes a compact file the map loads. Each event is one day (or a few) of fighting
or killing in one place, coded by UCDP from news and NGO reports, with best/low/high death estimates.

Runs in GitHub Actions (5,000 requests a day allowed; this uses a few dozen).
"""
import json, os, sys, time, datetime as dt, urllib.request, urllib.error

API = "https://ucdpapi.pcr.uu.se/api/gedevents/{v}?pagesize=1000&page={p}&StartDate={start}"
OUT = "data/ucdp.json"
TOKEN = os.environ.get("UCDP_TOKEN", "").strip()
KEEP_DAYS = 400
TYPES = {1: "State-based", 2: "Non-state", 3: "One-sided"}
PREC = {1: "exact place", 2: "within about 25 km", 3: "second-level region", 4: "first-level region", 5: "along a route or border", 6: "country", 7: "international waters or airspace"}


def get(url):
    req = urllib.request.Request(url, headers={"x-ucdp-access-token": TOKEN, "User-Agent": "valley-watch-map/1.0"})
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404):
                raise
            time.sleep(5 * (i + 1))
        except Exception:
            time.sleep(5 * (i + 1))
    raise RuntimeError("UCDP request failed: " + url.split("?")[0])


def fetch_version(v, start):
    out, page, pages = [], 0, 1
    while page < pages:
        j = get(API.format(v=v, p=page, start=start))
        pages = j.get("TotalPages") or 0
        out += j.get("Result") or []
        page += 1
    return out


def main():
    if not TOKEN:
        sys.exit("UCDP_TOKEN secret is not set")
    today = dt.date.today()
    start = (today - dt.timedelta(days=KEEP_DAYS)).isoformat()
    events, used = {}, []

    def take(v, kind):
        """Fetch one release; returns False if it doesn't exist (yet)."""
        try:
            rows = fetch_version(v, start)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                sys.exit(f"UCDP refused the token (HTTP {e.code})")
            return False
        except Exception as e:
            print(f"{v}: {e}", file=sys.stderr)
            return False
        if not rows:
            return False
        new = 0
        for r in rows:
            if r.get("id") is not None and r["id"] not in events:
                events[r["id"]] = r; new += 1
        used.append(f"{v} ({kind}, {len(rows)} events)")
        print(used[-1])
        return True

    def candidates(yy):
        """A year's candidate data: the newest quarterly release (January to that month), then monthly releases after it."""
        q = next((m for m in (12, 9, 6, 3) if take(f"{yy}.01.{yy}.{m:02d}", "quarterly")), 0)
        for m in range(q + 1, 13):
            take(f"{yy}.0.{m}", "monthly")

    yy = today.year % 100
    # last year: this year's final GED release if it's out, otherwise last year's candidate releases
    if not take(f"{yy}.1", "final"):
        candidates(yy - 1)
    candidates(yy)
    if len(events) < 100:
        sys.exit(f"only {len(events)} events; keeping the previous file")
    rows = []
    for r in events.values():
        try:
            lat, lng = round(float(r["latitude"]), 4), round(float(r["longitude"]), 4)
        except (TypeError, ValueError, KeyError):
            continue
        rows.append({
            "id": r.get("id"), "d0": (r.get("date_start") or "")[:10], "d1": (r.get("date_end") or "")[:10],
            "lat": lat, "lng": lng, "prec": r.get("where_prec"), "t": r.get("type_of_violence"),
            "conflict": r.get("conflict_name"), "dyad": r.get("dyad_name"), "a": r.get("side_a"), "b": r.get("side_b"),
            "best": r.get("best"), "low": r.get("low"), "high": r.get("high"), "civ": r.get("deaths_civilians"),
            "country": r.get("country"), "adm1": r.get("adm_1"), "where": r.get("where_coordinates"),
            "src": (r.get("source_headline") or "")[:200], "srcdate": (r.get("source_date") or "")[:10],
        })
    rows.sort(key=lambda x: x["d1"])
    # compact: repeated text (sides, conflicts, places, sources) goes into one string table, rows become arrays
    strs, idx = [], {}
    def S(v):
        v = "" if v is None else str(v)
        if v not in idx:
            idx[v] = len(strs); strs.append(v)
        return idx[v]
    cols = ["id", "d0", "d1", "lat", "lng", "prec", "t", "dyad", "conflict", "a", "b", "best", "low", "high", "civ", "country", "adm1", "where", "src", "srcdate"]
    text = {"dyad", "conflict", "a", "b", "country", "adm1", "where", "src"}
    packed = [[S(r[c]) if c in text else r[c] for c in cols] for r in rows]
    data = {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "releases": used, "newest": rows[-1]["d1"] if rows else None,
            "types": TYPES, "prec": PREC, "cols": cols, "text": sorted(text), "strings": strs, "rows": packed}
    os.makedirs("data", exist_ok=True)
    json.dump(data, open(OUT, "w"), separators=(",", ":"))
    print(f"{len(rows)} events, newest {data['newest']}, {os.path.getsize(OUT) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
