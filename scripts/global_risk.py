"""Build data/global_risk.json: country risk scores for conflict & security, crime, natural hazards,
and health & stability, with the indicators behind them.

Sources (all public, no key):
- INFORM Risk Index (European Commission JRC), latest published edition: hazard, conflict, health
  access, governance and epidemic scores (0-10)
- U.S. State Department travel advisory levels (from data/countries.json, built daily)
- World Bank: intentional homicides per 100,000 people (UNODC)
- WHO Disease Outbreak News, last 120 days
Runs daily in GitHub Actions; the file only changes when something changed.
"""
import datetime as dt, json, math, re, sys, time, urllib.parse, urllib.request

UA = "valley-watch-map/1.0 (github.com/dkoski274/valley-watch-map)"
OUT = "data/global_risk.json"
INFORM = "https://drmkc.jrc.ec.europa.eu/inform-index/API/InformAPI/"
IND = ["INFORM", "HA", "HA.NAT", "HA.HUM", "VU", "CC", "HA.NAT.EQ", "HA.NAT.FL", "HA.NAT.TC", "HA.NAT.TS", "HA.NAT.DR",
       "HA.NAT.CFL", "HA.NAT.EPI", "CC.INF.AHC", "CC.INS.GOV", "CON_GPI", "HVC.PROB"]


def get(url, tries=5, timeout=120):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except Exception as e:
            if i == tries - 1:
                raise
            print("retry", url[:120], e, file=sys.stderr)
            time.sleep(5 * (i + 1))


def inform():
    groups = get(INFORM + "Workflows/WorkflowGroups")
    cands = []
    for g in [x for x in groups if re.match(r"INFORM20\d\d", x)][-4:]:
        try:
            for w in get(INFORM + f"Workflows/GetByWorkflowGroup/{g}"):
                if w.get("FlagGnaPublished") and re.search(r"INFORM Risk", w.get("Name", "")) and not re.search(r" - 20\d\d$", w.get("Name", "")):
                    cands.append(w)
        except Exception as e:
            print("group", g, e, file=sys.stderr)
    wf = max(cands, key=lambda w: (w.get("GNAYear") or 0, w.get("FlagGnaPublished") or ""))
    print("INFORM workflow", wf["WorkflowId"], wf["Name"], file=sys.stderr)
    scores = {}
    for ind in IND:
        try:
            rows = get(INFORM + "Countries/Scores/?" + urllib.parse.urlencode({"WorkflowId": wf["WorkflowId"], "IndicatorId": ind}))
        except Exception as e:
            print("indicator", ind, e, file=sys.stderr)
            continue
        for r in rows:
            v = r.get("IndicatorScore")
            if r.get("Iso3") and v is not None and v > -90:
                scores.setdefault(r["Iso3"].upper(), {})[ind] = round(float(v), 3)
    return wf["Name"], scores


def world_bank(indicator):
    out = {}
    data = get(f"https://api.worldbank.org/v2/country/all/indicator/{indicator}?format=json&mrnev=1&per_page=400")
    for row in data[1] or []:
        if row.get("countryiso3code") and row.get("value") is not None:
            out[row["countryiso3code"]] = {"value": round(row["value"], 2), "year": row.get("date")}
    return out


def who_outbreaks(names):
    since = (dt.date.today() - dt.timedelta(days=120)).isoformat()
    q = urllib.parse.urlencode({"$orderby": "PublicationDateAndTime desc", "$top": "100", "$filter": f"PublicationDateAndTime ge {since}T00:00:00Z",
                                "$select": "Title,OverrideTitle,PublicationDateAndTime,ItemDefaultUrl,UrlName"})
    out = {}
    for d in get("https://www.who.int/api/news/diseaseoutbreaknews?" + q).get("value", []):
        title = (d.get("OverrideTitle") or d.get("Title") or "").strip()
        place = title.split(" - ")[-1] if " - " in title else ""
        isos = set()
        for part in re.split(r",| and |;", place):
            p = re.sub(r"\(.*?\)|the |Republic of ", "", part.strip(), flags=re.I).strip().lower()
            if p in names:
                isos.add(names[p])
        url = "https://www.who.int/emergencies/disease-outbreak-news/item/" + (d.get("UrlName") or "")
        for iso in isos:
            out.setdefault(iso, []).append({"title": title, "date": (d.get("PublicationDateAndTime") or "")[:10], "url": url})
    return out


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 1) if xs else None


def main():
    base = json.load(open("data/countries.json"))["countries"]
    wc = get("https://cdn.jsdelivr.net/npm/world-countries@5.1.0/countries.json")
    names = {}
    for c in wc:
        for n in [c["name"]["common"], c["name"]["official"], *c.get("altSpellings", [])]:
            names[n.lower()] = c["cca3"].upper()
    names.update({"democratic republic of the congo": "COD", "united republic of tanzania": "TZA", "türkiye": "TUR", "turkiye": "TUR",
                  "viet nam": "VNM", "lao people's democratic republic": "LAO", "syrian arab republic": "SYR", "iran (islamic republic of)": "IRN",
                  "bolivia (plurinational state of)": "BOL", "venezuela (bolivarian republic of)": "VEN", "republic of korea": "KOR", "russian federation": "RUS",
                  "united states of america": "USA", "occupied palestinian territory": "PSE", "côte d'ivoire": "CIV", "cote d'ivoire": "CIV"})

    try:
        edition, inf = inform()
        if len(inf) < 100:
            raise RuntimeError(f"only {len(inf)} countries from INFORM")
    except Exception as e:
        # INFORM is updated twice a year and its server is often slow: keep the last good scores
        print("INFORM unavailable, reusing the previous scores:", e, file=sys.stderr)
        prev = json.load(open(OUT))
        edition = prev.get("edition", "INFORM")
        inf = {iso: c.get("inform") or {} for iso, c in prev.get("countries", {}).items() if c.get("inform")}
    hom = world_bank("VC.IHR.PSRC.P5")
    try:
        who = who_outbreaks(names)
    except Exception as e:
        print("WHO failed", e, file=sys.stderr)
        who = {}

    out = {}
    for iso3, c in base.items():
        s, h, adv = inf.get(iso3, {}), hom.get(iso3), (c.get("advisory") or {}).get("level")
        if not s and not h and not adv:
            continue
        ten = lambda k: None if s.get(k) is None else s[k] * 10
        conflict = mean([ten("HA.HUM"), None if adv is None else (adv - 1) / 3 * 100])
        crime = None if h is None else round(min(100, 100 * math.log10(h["value"] + 1) / math.log10(51)), 1)
        natural = None if s.get("HA.NAT") is None else round(ten("HA.NAT"), 1)
        health = mean([ten("HA.NAT.EPI"), ten("CC.INF.AHC"), ten("CC.INS.GOV")])
        out[iso3] = {"ccn3": c.get("ccn3"), "name": c.get("name"), "advisory": adv,
                     "scores": {"conflict": conflict, "crime": crime, "natural": natural, "health": health,
                                # overall only when at least three of the four are known, so one figure can't stand in for all
                                "overall": mean([conflict, crime, natural, health]) if sum(x is not None for x in [conflict, crime, natural, health]) >= 3 else None},
                     "inform": s, "homicide": h, "outbreaks": who.get(iso3, [])}
    data = {"sources": [f"INFORM Risk Index, European Commission JRC ({edition})", "U.S. Department of State travel advisories",
                        "World Bank / UNODC intentional homicides", "WHO Disease Outbreak News (last 120 days)"],
            "edition": edition, "countries": out}
    new = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    try:
        if json.dumps(json.load(open(OUT)), ensure_ascii=False, separators=(",", ":"), sort_keys=True) == new:
            print("no change"); return
    except Exception:
        pass
    open(OUT, "w").write(new)
    print(f"wrote {len(out)} countries; INFORM {len(inf)}; homicide {len(hom)}; outbreaks in {len(who)} countries")


if __name__ == "__main__":
    main()
