"""Build data/fbi.json: FBI Uniform Crime Reporting monthly offense counts for every law
enforcement agency in Idaho and Washington, with state and national rates for comparison.

Source: FBI Crime Data Explorer API (api.usa.gov/crime/fbi/cde), key in the FBI_API_KEY
secret. Agency locations: the API's own coordinates are often a county centre, so city and
county agencies are placed with the Census Bureau's Gazetteer files instead.
Runs daily in GitHub Actions; the file only changes when the FBI's numbers change.
"""
import datetime as dt, io, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request, zipfile

KEY = os.environ.get("FBI_API_KEY", "").strip()
API = "https://api.usa.gov/crime/fbi/cde/"
UA = "valley-watch-map/1.0 (github.com/dkoski274/valley-watch-map)"
STATES = {"ID": "Idaho", "WA": "Washington"}
OFFENSES = {"v": "V", "p": "P"}   # violent crime, property crime
OUT = "data/fbi.json"
calls = 0


def get(url, tries=6):
    global calls
    for i in range(tries):
        try:
            calls += 1
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 429:
                print("rate limited, waiting 10 minutes", file=sys.stderr)
                time.sleep(600)
            elif e.code >= 500 and i < tries - 1:
                time.sleep(3 * (i + 1))
            else:
                raise
        except (urllib.error.URLError, TimeoutError) as e:
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))
    raise RuntimeError("gave up on " + url)


def api(path, **params):
    params["API_KEY"] = KEY
    for i in range(4):
        raw = get(API + path + "?" + urllib.parse.urlencode(params))
        try:
            return json.loads(raw)
        except ValueError:          # the API sometimes answers "upstream connect error" with a 200
            time.sleep(3 * (i + 1))
    raise RuntimeError("bad JSON from " + path)


def norm(s):
    s = s.lower().replace("&", "and")
    s = re.sub(r"\bst\.?\s", "saint ", s)
    s = re.sub(r"[^a-z0-9 ]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def gazetteer(kind):
    """{(state, normalised name): (lat, lng)} for places or counties."""
    year = dt.date.today().year
    for y in range(year, year - 5, -1):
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
            text = raw.decode("latin-1").lstrip("\ufeff\u00ef\u00bb\u00bf")
        lines = text.splitlines()
        head = [re.sub(r"[^A-Z0-9_]", "", h.upper()) for h in lines[0].split("\t")]
        ix = {h: i for i, h in enumerate(head)}
        if not {"USPS", "NAME", "INTPTLAT", "INTPTLONG"} <= set(ix):
            print("gazetteer header not recognised:", head, file=sys.stderr)
            continue
        out = {}
        for line in lines[1:]:
            c = [x.strip() for x in line.split("\t")]
            if len(c) < len(head) or c[ix["USPS"]] not in STATES:
                continue
            ll = (float(c[ix["INTPTLAT"]]), float(c[ix["INTPTLONG"]]))
            name = norm(c[ix["NAME"]])
            names = {name}
            for _ in range(2):   # "Boise City city" -> "boise city" -> "boise"
                name = re.sub(r" (city|town|village|cdp|county)$", "", name)
                names.add(name)
            for n in names:
                out.setdefault((c[ix["USPS"]], n), ll)
        print(f"gazetteer {kind} {y}: {len(out)} names", file=sys.stderr)
        return out
    return {}


AGENCY_SUFFIX = re.compile(r"\s+(police department|police dept|police|department of public safety|public safety|marshals? office|marshal|sheriffs? office|sheriffs? department|sheriff)$")


def locate(a, places, counties):
    st, kind = a["state_abbr"], a.get("agency_type_name") or ""
    base = norm(AGENCY_SUFFIX.sub("", a["agency_name"].lower().replace("'", "")))
    if kind == "City":
        for n in (base, re.sub(r"^city of ", "", base), base + " city"):
            if (st, n) in places:
                return places[(st, n)], "city"
    if kind == "County":
        for n in (re.sub(r" county$", "", base), norm((a.get("counties") or "").split(",")[0])):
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


def series(d, key, months):
    vals = (d or {}).get(key) or {}
    out = [vals.get(m) for m in months]
    return [None if v is None else round(float(v), 2) for v in out]


def main():
    if not KEY:
        raise SystemExit("FBI_API_KEY is not set")
    today = dt.date.today()
    start = dt.date(today.year - 2, 1, 1)
    months = months_between(start, today)
    frm, to = months[0], months[-1]
    places, counties = gazetteer("place"), gazetteer("counties")
    result = {"source": "FBI Uniform Crime Reporting Program, Crime Data Explorer", "months": months,
              "states": {}, "us": {}, "agencies": []}
    for st, st_name in STATES.items():
        by_county = api(f"agency/byStateAbbr/{st}")
        agencies = [a for group in by_county.values() for a in group]
        print(st, len(agencies), "agencies", file=sys.stderr)
        for a in agencies:
            if (a.get("agency_type_name") or "") == "State Police":
                continue   # statewide, no population of its own
            ll, how = locate(a, places, counties)
            if not ll:
                continue
            rec = {"ori": a["ori"], "name": a["agency_name"], "type": a.get("agency_type_name"),
                   "county": (a.get("counties") or "").title(), "state": st,
                   "lat": round(ll[0], 5), "lng": round(ll[1], 5), "loc": how, "pop": None}
            ok = False
            for short, code in OFFENSES.items():
                try:
                    j = api(f"summarized/agency/{a['ori']}/{code}", **{"from": frm, "to": to})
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
                for nm, target in ((st_name, result["states"].setdefault(st, {"name": st_name})), ("United States", result["us"])):
                    if short not in target and rates.get(f"{nm} Offenses"):
                        target[short] = series(rates, f"{nm} Offenses", months)
                        target[short + "c"] = series(rates, f"{nm} Clearances", months)
                pops = ((j.get("populations") or {}).get("population") or {})
                ag_pop = next((v for k, v in pops.items() if k not in (st_name, "United States")), None)
                if ag_pop and rec["pop"] is None:
                    vals = [v for m, v in sorted(ag_pop.items(), key=lambda kv: (kv[0][3:], kv[0][:2])) if v]
                    rec["pop"] = int(vals[-1]) if vals else None
                time.sleep(0.2)
            if ok and rec["pop"]:
                result["agencies"].append(rec)
    if len(result["agencies"]) < 50:
        raise SystemExit(f"only {len(result['agencies'])} agencies, not overwriting")
    result["agencies"].sort(key=lambda r: (r["state"], r["name"]))
    old = None
    try:
        old = json.load(open(OUT))
    except Exception:
        pass
    if old and {k: v for k, v in old.items() if k != "updated"} == result:
        print("no change", file=sys.stderr)
        return
    result["updated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    os.makedirs("data", exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(result, f, separators=(",", ":"))
    locs = {}
    for r in result["agencies"]:
        locs[r["loc"]] = locs.get(r["loc"], 0) + 1
    print(f"wrote {len(result['agencies'])} agencies, {calls} requests, placed by {locs}", file=sys.stderr)


if __name__ == "__main__":
    main()
