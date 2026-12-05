"""Fetch the FAA's current Temporary Flight Restrictions (tfr.faa.gov) as GeoJSON.

tfr.faa.gov does not let web pages read it directly, so this runs every 15 minutes in GitHub
Actions and publishes out/tfr.json to the tfr-data branch for the map.
Shapes come from the site's GeoServer (WFS); descriptions from its TFR list.
"""
import json, os, sys, urllib.request

UA = "valley-watch-map/1.0 (github.com/dkoski274/valley-watch-map)"
OUT = os.environ.get("OUT", "out")
WFS = ("https://tfr.faa.gov/geoserver/TFR/ows?service=WFS&version=1.1.0&request=GetFeature"
       "&typeName=TFR:V_TFR_LOC&maxFeatures=2000&outputFormat=application/json&srsname=EPSG:4326")
LIST = "https://tfr.faa.gov/tfrapi/exportTfrList"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read())


def main():
    os.makedirs(OUT, exist_ok=True)
    shapes = get(WFS)
    feats = shapes.get("features") or []
    try:
        lst = get(LIST)
    except Exception as e:
        print("list failed:", e, file=sys.stderr)
        lst = []
    print("shapes:", len(feats), "list:", len(lst), file=sys.stderr)
    if feats:
        print("shape properties:", json.dumps(feats[0].get("properties"))[:800], file=sys.stderr)
    if lst:
        print("list item:", json.dumps(lst[0])[:800], file=sys.stderr)
    by_id = {}
    for item in lst if isinstance(lst, list) else []:
        nid = str(item.get("notam_id") or item.get("notamId") or "").strip()
        if nid:
            by_id[nid] = item
    for f in feats:
        p = f.get("properties") or {}
        key = str(p.get("NOTAM_KEY") or p.get("notam_key") or "")
        nid = key.split("-")[0] if key else ""
        if nid in by_id:
            p["list"] = by_id[nid]
    if not feats and not lst:
        raise SystemExit("nothing from tfr.faa.gov")
    with open(f"{OUT}/tfr.json", "w") as fh:
        json.dump({"type": "FeatureCollection", "features": feats, "list": lst}, fh, separators=(",", ":"))


if __name__ == "__main__":
    main()
