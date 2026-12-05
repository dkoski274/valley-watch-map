import json, time, urllib.request
B = "https://drmkc.jrc.ec.europa.eu/inform-index/API/InformAPI/"
def get(p):
    for i in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(B + p, headers={"User-Agent": "valley-watch-map/1.0", "Accept": "application/json"}), timeout=120) as r:
                return json.loads(r.read())
        except Exception as e:
            print("retry", p, e); time.sleep(5 * (i + 1))
    raise SystemExit("failed " + p)
s = get("Countries/Scores/?WorkflowId=515&Iso3=MEX")
print("n", len(s), "keys", list(s[0].keys()))
for x in s:
    print("S", x.get("IndicatorId"), x.get("IndicatorScore"), x.get("ValidityYear"))
t = get("Countries/Scores/?WorkflowId=515&IndicatorId=INFORM,HA.NAT")
print("ALL", len(t), json.dumps(t[:3]))
