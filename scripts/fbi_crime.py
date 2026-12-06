"""FBI Uniform Crime Reporting monthly counts for every law enforcement agency in the US.

Source: FBI Crime Data Explorer API (api.usa.gov/crime/fbi/cde), key in the FBI_API_KEY secret.
The key allows about 1,000 requests an hour and the country has ~18,000 agencies, so this runs
every hour and refreshes the agencies it checked longest ago (~430 a run, two requests each).
The whole country is covered in about two days and then stays refreshed every couple of days.

Agency locations: the API's coordinates are often a county centre, so city and county agencies
are placed with the Census Bureau's Gazetteer files instead.

Output (directory OUT, published to the fbi-data branch):
  index.json  months, national rates, per-state rates, bounding boxes and coverage
  big.json    agencies serving 50,000+ people, for the zoomed-out view
  XX.json     the agencies of one state
  lists.json  cached agency lists (refreshed weekly)
"""
import datetime as dt, io, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request, zipfile

KEY = os.environ.get("FBI_API_KEY", "").strip()
OUT = os.environ.get("OUT", "out")
BUDGET = int(os.environ.get("FBI_BUDGET", "880"))   # requests per run
API = "https://api.usa.gov/crime/fbi/cde/"
UA = "valley-watch-map/1.0 (github.com/dkoski274/valley-watch-map)"
STATES = ["AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS",
          "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC",
          "ND", "OH", "OK", "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY"]
OFFENSES = {"v": "V", "p": "P"}   # violent crime, property crime
calls = 0


class RateLimited(Exception):
    pass


def get(url, tries=5):
    global calls
    for i in range(tries):
        try:
            calls += 1
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise RateLimited()
            if e.code >= 500 and i < tries - 1:
                time.sleep(3 * (i + 1))
            else:
                raise
        except (urllib.error.URLError, TimeoutError):
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))
    raise RuntimeError("gave up on " + url)


def api(path, **params):
    params["API_KEY"] = KEY
    for i in range(3):
        raw = get(API + path + "?" + urllib.parse.urlencode(params))
        try:
            return json.loads(raw)
        except ValueError:          # the API sometimes answers "upstream connect error" with a 200
            time.sleep(3 * (i + 1))
    raise RuntimeError("bad JSON from " + path)


def norm(s):
    s = s.lower().replace("&", "and")
    s = re.sub(r"\bst\.?\s", "saint ", s)
    s = re.sub(r"\bft\.?\s", "fort ", s)
    s = re.sub(r"\bmt\.?\s", "mount ", s)
    s = re.sub(r"[^a-z0-9 ]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def gazetteer(kind):
    """{(state, normalised name): (lat, lng)} for places or counties."""
    year = dt.date.today().year
    for y in range(year, year - 6, -1):
        url = f"https://www2.census.gov/geo/docs/maps-data/data/gazetteer/{y}_Gazetteer/{y}_Gaz_{kind}_national.zip"
        try:
            z = zipfile.ZipFile(io.BytesIO(get(url, tries=2)))
        except Exception as e:
            print("gazetteer", y, kind, e, file=sys.stderr)
            continue
        raw = z.read(z.namelist()[0])
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("latin-1").lstrip("﻿ï»¿")
        lines = text.splitlines()
        sep = "\t" if "\t" in lines[0] else "|"
        head = [re.sub(r"[^A-Z0-9_]", "", h.upper()) for h in lines[0].split(sep)]
        ix = {h: i for i, h in enumerate(head)}
        if not {"USPS", "NAME", "INTPTLAT", "INTPTLONG"} <= set(ix):
            print("gazetteer header not recognised:", head, file=sys.stderr)
            continue
        out = {}
        for line in lines[1:]:
            c = [x.strip() for x in line.split(sep)]
            if len(c) < len(head):
                continue
            try:
                ll = (float(c[ix["INTPTLAT"]]), float(c[ix["INTPTLONG"]]))
            except ValueError:
                continue
            name = norm(c[ix["NAME"]])
            names = {name}
            for _ in range(2):   # "Boise City city" -> "boise city" -> "boise"
                name = re.sub(r" (city|town|village|cdp|county|borough|township|municipality|parish|city and borough|census area)$", "", name)
                names.add(name)
            for n in names:
                out.setdefault((c[ix["USPS"]], n), ll)
        print(f"gazetteer {kind} {y}: {len(out)} names", file=sys.stderr)
        return out
    return {}


AGENCY_SUFFIX = re.compile(r"\s+(police department|police dept|police|department of public safety|public safety|"
                           r"marshals? office|marshal|sheriffs? office|sheriffs? department|sheriff|county police)$")


def locate(a, places, counties):
    st, kind = a["state_abbr"], a.get("agency_type_name") or ""
    base = norm(AGENCY_SUFFIX.sub("", a["agency_name"].lower().replace("'", "")))
    if kind == "City":
        for n in (base, re.sub(r"^(city|town|village|borough) of ", "", base), base + " city", re.sub(r" (city|town|village|township|borough)$", "", base)):
            if (st, n) in places:
                return places[(st, n)], "city"
    if kind == "County":
        for n in (re.sub(r" (county|parish|borough)$", "", base), norm((a.get("counties") or "").split(",")[0])):
            if (st, n) in counties:
                return counties[(st, n)], "county"
    if a.get("latitude") is not None and a.get("longitude") is not None:
        return (a["latitude"], a["longitude"]), "fbi"
    return None, None


def months_between(start, end):
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(f"{m:02d}-{y}")
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def mkey(m):
    return (int(m[3:]), int(m[:2]))


def series(d, key, months):
    vals = (d or {}).get(key) or {}
    return [None if vals.get(m) is None else round(float(vals.get(m)), 2) for m in months]


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def save(path, obj):
    with open(path, "w") as f:
        json.dump(obj, f, separators=(",", ":"))


def main():
    if not KEY:
        raise SystemExit("FBI_API_KEY is not set")
    os.makedirs(OUT, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%MZ")
    today = now.date()
    months = months_between(dt.date(today.year - 2, 1, 1), today)
    frm, to = months[0], months[-1]

    index = load(f"{OUT}/index.json", {"states": {}, "us": {}})
    data = {st: load(f"{OUT}/{st}.json", {"agencies": [], "empty": {}}) for st in STATES}

    # first run: import the Idaho and Washington file from before the nationwide version
    if not index.get("months") and os.path.exists("data/fbi.json"):
        old = load("data/fbi.json", {})
        for r in old.get("agencies", []):
            r["from"], r["checked"] = old["months"][0], old.get("updated", stamp)
            data[r["state"]]["agencies"].append(r)
        for st, s in (old.get("states") or {}).items():
            index["states"].setdefault(st, {}).update({**s, "from": old["months"][0]})
        if old.get("us"):
            index["us"] = {**old["us"], "from": old["months"][0]}
        print("imported", len(old.get("agencies", [])), "agencies from data/fbi.json", file=sys.stderr)

    # agency lists, refreshed weekly
    lists = load(f"{OUT}/lists.json", {})
    try:
        if not lists.get("fetched") or (now - dt.datetime.fromisoformat(lists["fetched"].replace("Z", "+00:00"))).days >= 7:
            fresh = {}
            for st in STATES:
                by_county = api(f"agency/byStateAbbr/{st}")
                fresh[st] = [{k: a.get(k) for k in ("ori", "agency_name", "agency_type_name", "counties", "state_abbr", "state_name", "latitude", "longitude")}
                             for group in by_county.values() for a in group]
            lists = {"fetched": stamp, "states": fresh}
            save(f"{OUT}/lists.json", lists)
            print("refreshed agency lists:", sum(len(v) for v in fresh.values()), file=sys.stderr)
    except RateLimited:
        print("rate limited while refreshing lists", file=sys.stderr)
    if not lists.get("states"):
        raise SystemExit("no agency lists yet")

    # queue: never-checked first, then oldest
    checked = {}
    for st in STATES:
        for r in data[st]["agencies"]:
            checked[r["ori"]] = r.get("checked", "")
        for ori, when in data[st].get("empty", {}).items():
            checked[ori] = when
    queue = [a for st in STATES for a in lists["states"].get(st, []) if (a.get("agency_type_name") or "") != "State Police"]
    # agencies for cities in scripts/fbi_priority.json go first while they have never been checked
    try:
        pj = json.load(open(os.path.join(os.path.dirname(__file__), "fbi_priority.json")))
        prio = {(st, norm(c)) for st, c in pj["cities"]}; prio_oris = set(pj.get("oris", []))
    except Exception:
        prio, prio_oris = set(), set()
    def is_prio(a):
        if a["ori"] in prio_oris:
            return True
        base = norm(AGENCY_SUFFIX.sub("", a["agency_name"].lower().replace("'", "")))
        return (a.get("agency_type_name") or "") == "City" and (a["state_abbr"], base) in prio
    queue.sort(key=lambda a: (checked.get(a["ori"], "") != "" or not is_prio(a), checked.get(a["ori"], "")))

    places = counties = None
    done = 0
    try:
        for a in queue:
            if calls + 2 > BUDGET:
                break
            if places is None:
                places, counties = gazetteer("place"), gazetteer("counties")
            st, st_name = a["state_abbr"], a.get("state_name") or a["state_abbr"]
            if st not in data:
                continue
            ll, how = locate(a, places, counties)
            rec = {"ori": a["ori"], "name": a["agency_name"], "type": a.get("agency_type_name"),
                   "county": (a.get("counties") or "").title(), "state": st,
                   "lat": round(ll[0], 5) if ll else None, "lng": round(ll[1], 5) if ll else None,
                   "loc": how, "pop": None, "from": frm, "checked": stamp}
            ok = False
            for short, code in OFFENSES.items():
                try:
                    j = api(f"summarized/agency/{a['ori']}/{code}", **{"from": frm, "to": to})
                except RateLimited:
                    raise
                except Exception as e:
                    print("skip", a["ori"], code, e, file=sys.stderr)
                    continue
                off = j.get("offenses") or {}
                actuals, rates = off.get("actuals") or {}, off.get("rates") or {}
                ok_key = next((k for k in actuals if k.endswith(" Offenses") and k not in (f"{st_name} Offenses", "United States Offenses")), None)
                clr_key = ok_key and ok_key[: -len(" Offenses")] + " Clearances"
                rec[short] = series(actuals, ok_key, months) if ok_key else [None] * len(months)
                rec[short + "c"] = series(actuals, clr_key, months) if clr_key else [None] * len(months)
                ok = ok or any(v is not None for v in rec[short])
                srec = index["states"].setdefault(st, {})
                srec["name"] = st_name
                for nm, target in ((st_name, srec), ("United States", index["us"])):
                    if rates.get(f"{nm} Offenses") and target.get("_run_" + short) != stamp:
                        target[short] = series(rates, f"{nm} Offenses", months)
                        target[short + "c"] = series(rates, f"{nm} Clearances", months)
                        target["from"] = frm
                        target["_run_" + short] = stamp
                pops = ((j.get("populations") or {}).get("population") or {})
                ag_pop = next((v for k, v in pops.items() if k not in (st_name, "United States")), None)
                if ag_pop and rec["pop"] is None:
                    vals = [v for m, v in sorted(ag_pop.items(), key=lambda kv: mkey(kv[0])) if v]
                    rec["pop"] = int(vals[-1]) if vals else None
            agencies = [r for r in data[st]["agencies"] if r["ori"] != a["ori"]]
            data[st].setdefault("empty", {}).pop(a["ori"], None)
            if ok and rec["pop"] and rec["lat"] is not None:
                agencies.append(rec)
            else:
                data[st]["empty"][a["ori"]] = stamp
            data[st]["agencies"] = agencies
            done += 1
    except RateLimited:
        print("rate limited, saving what this run got", file=sys.stderr)

    # write state files and the index
    all_recs = [r for st in STATES for r in data[st]["agencies"]]
    first = min((r["from"] for r in all_recs), key=mkey, default=frm)
    gmonths = months_between(dt.date(mkey(first)[0], mkey(first)[1], 1), today)
    gpos = {m: i for i, m in enumerate(gmonths)}
    # latest month that at least half of the agencies have reported
    counts = [0] * len(gmonths)
    for r in all_recs:
        off = gpos[r["from"]]
        for i, v in enumerate(r.get("v") or []):
            if v is not None and off + i < len(counts):
                counts[off + i] += 1
    end = next((gmonths[i] for i in range(len(gmonths) - 1, -1, -1) if counts[i] >= len(all_recs) * 0.5), gmonths[-1])
    listed = {st: len([a for a in lists["states"].get(st, []) if (a.get("agency_type_name") or "") != "State Police"]) for st in STATES}
    for st in STATES:
        recs = sorted(data[st]["agencies"], key=lambda r: r["name"])
        data[st]["agencies"] = recs
        save(f"{OUT}/{st}.json", data[st])
        s = index["states"].setdefault(st, {})
        for k in [k for k in s if k.startswith("_run_")]:
            if s[k] != stamp:
                s.pop(k)
        pts = [(r["lat"], r["lng"]) for r in recs]
        if pts:
            s["bbox"] = [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]
        s["agencies"] = len(recs)
        s["checked"] = len(recs) + len(data[st].get("empty", {}))
        s["listed"] = listed[st]
    for k in [k for k in index["us"] if k.startswith("_run_")]:
        index["us"].pop(k)
    index.update({"source": "FBI Uniform Crime Reporting Program, Crime Data Explorer", "months": gmonths, "end": end, "updated": stamp,
                  "coverage": {"checked": sum(s.get("checked", 0) for s in index["states"].values()),
                               "listed": sum(listed.values()), "agencies": len(all_recs)}})
    save(f"{OUT}/index.json", index)
    save(f"{OUT}/big.json", {"agencies": [r for r in all_recs if (r.get("pop") or 0) >= 50000]})
    print(f"checked {done} agencies with {calls} requests; {len(all_recs)} agencies with data; "
          f"coverage {index['coverage']}; 12 months to {end}", file=sys.stderr)


if __name__ == "__main__":
    main()
