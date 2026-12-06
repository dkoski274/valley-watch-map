import json, urllib.request, sys
UA = {"User-Agent": "valley-watch-map/1.0"}
def get(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=120) as r:
        return r.read()
latest = json.loads(get("https://data.alltheplaces.xyz/runs/latest.json"))
print("run", latest.get("run_id"), latest.get("start_time"), {k: v for k, v in latest.items() if 'url' in k})
base = latest["output_url"].rsplit("/", 1)[0] if latest.get("output_url") else None
stats = json.loads(get(latest["stats_url"])) if latest.get("stats_url") else None
spiders = [s for s in (stats or {}).get("results", []) if "costco" in s.get("spider", "").lower()] if stats else []
print("spiders", [(s.get("spider"), s.get("count")) for s in spiders])
out = []
for s in spiders:
    name = s["spider"]
    url = f"https://alltheplaces-data.openaddresses.io/runs/{latest['run_id']}/output/{name}.geojson"
    try:
        gj = json.loads(get(url))
    except Exception as e:
        print("fail", name, e); continue
    for f in gj.get("features", []):
        f["properties"]["_spider"] = name
    out += gj.get("features", [])
    print(name, len(gj.get("features", [])))
json.dump({"type": "FeatureCollection", "features": out, "run": latest.get("run_id")}, open("costco_raw.geojson", "w"))
print("total", len(out))
