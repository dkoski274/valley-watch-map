"""Build data/countries.json: US State Department travel advisory levels + basic country facts.

Sources (all public, no key): State Department Consular Affairs data API (travel advisories),
World Bank Indicators API (population, GDP per capita, life expectancy), and the open
world-countries dataset (names, capital, region, languages, currencies, area, flag).
Runs daily in GitHub Actions; the file only changes when something changed.
"""
import html, json, re, sys, urllib.request

UA = "valley-watch-map/1.0 (github.com/dkoski274/valley-watch-map)"
OUT = "data/countries.json"


def get(url, accept="application/json"):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read()


def world_countries():
    for v in ("5.1.0", "5.0.0", "4.0.0"):
        try:
            return json.loads(get(f"https://cdn.jsdelivr.net/npm/world-countries@{v}/countries.json"))
        except Exception as e:
            print("world-countries", v, e, file=sys.stderr)
    raise SystemExit("could not load world-countries")


def world_bank(indicator):
    out = {}
    url = f"https://api.worldbank.org/v2/country/all/indicator/{indicator}?format=json&mrnev=1&per_page=400"
    data = json.loads(get(url))
    for row in data[1] or []:
        iso3, val = row.get("countryiso3code"), row.get("value")
        if iso3 and val is not None:
            out[iso3] = {"value": val, "year": row.get("date")}
    return out


def plain(s, n=600):
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = html.unescape(re.sub(r"\s+", " ", s)).strip()
    s = re.sub(r"\s+([,.;:!?)])", r"\1", s).replace("( ", "(")
    return (s[:n].rsplit(" ", 1)[0] + "…") if len(s) > n else s


def main():
    wc = world_countries()
    by3 = {c["cca3"].upper(): c for c in wc}
    by_name = {}
    for c in wc:
        for n in [c["name"]["common"], c["name"]["official"], *c.get("altSpellings", [])]:
            by_name[n.lower()] = c["cca3"].upper()

    adv_raw = json.loads(get("https://cadataapi.state.gov/api/TravelAdvisories"))
    advisories, unmatched = {}, []
    for a in adv_raw:
        title = a.get("Title", "")
        m = re.search(r"Level\s+(\d)", title)
        if not m: continue
        place = title.split(" - Level")[0].strip()
        iso3 = None
        lm = re.search(r"destination\.([a-z]{3})\.html", a.get("Link", ""))
        if lm and lm.group(1).upper() in by3: iso3 = lm.group(1).upper()
        if not iso3: iso3 = by_name.get(place.lower()) or by_name.get(re.sub(r"\s*\(.*\)", "", place).lower())
        if not iso3: iso3 = {"gaza": "PSE", "the west bank": "PSE"}.get(place.lower())
        if not iso3:
            unmatched.append(place); continue
        rec = {"level": int(m.group(1)), "title": title, "place": place, "link": a.get("Link"),
               "updated": (a.get("Updated") or a.get("Published") or "")[:10], "summary": plain(a.get("Summary"))}
        old = advisories.get(iso3)
        # one country can have several advisories (e.g. Gaza and the West Bank): keep the most serious
        if not old or rec["level"] > old["level"] or (rec["level"] == old["level"] and rec["updated"] > old["updated"]): advisories[iso3] = rec
    print(f"{len(advisories)} advisories matched; unmatched: {unmatched}")

    pop, gdp, life = world_bank("SP.POP.TOTL"), world_bank("NY.GDP.PCAP.CD"), world_bank("SP.DYN.LE00.IN")

    countries = {}
    for c in wc:
        iso3 = c["cca3"].upper()
        countries[iso3] = {
            "ccn3": c.get("ccn3") or "", "name": c["name"]["common"], "official": c["name"]["official"],
            "capital": c.get("capital") or [], "region": c.get("region"), "subregion": c.get("subregion"),
            "languages": sorted((c.get("languages") or {}).values()),
            "currencies": [f'{v.get("name")} ({k})' for k, v in (c.get("currencies") or {}).items()],
            "area": c.get("area"), "flag": c.get("flag"),
            "population": pop.get(iso3), "gdp_per_capita": gdp.get(iso3), "life_expectancy": life.get(iso3),
            "advisory": advisories.get(iso3),
        }
    data = {"sources": ["U.S. Department of State travel advisories (travel.state.gov)", "World Bank Open Data", "world-countries (mledoze/countries, ODbL)"],
            "countries": countries}
    new = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    try:
        if json.dumps(json.load(open(OUT)), ensure_ascii=False, separators=(",", ":"), sort_keys=True) == new:
            print("no change"); return
    except Exception:
        pass
    open(OUT, "w").write(new)
    print(f"wrote {len(countries)} countries")


if __name__ == "__main__":
    main()
