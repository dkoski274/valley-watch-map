import json, urllib.request
UA = {"User-Agent": "valley-watch-map/1.0", "Accept": "application/json"}
B = "https://drmkc.jrc.ec.europa.eu/informindex/API/InformAPI/"
def get(p):
    with urllib.request.urlopen(urllib.request.Request(B + p, headers=UA), timeout=60) as r:
        return json.loads(r.read())
groups = get("Workflows/WorkflowGroups")
print("groups:", groups)
for g in [x for x in groups if "2026" in str(x) or "2025" in str(x)][:4]:
    try:
        wf = get(f"Workflows/GetByWorkflowGroup/{g}")
        print("group", g, json.dumps(wf)[:1500])
    except Exception as e:
        print("group err", g, e)
ind = get("Indicators/Index/")
print("indicators:", len(ind))
for i in ind:
    s = json.dumps(i)
    if any(k in s for k in ['"INFORM"', 'HA.NAT', 'HA.HUM', '"HA"', '"VU"', '"CC"', 'EPI', 'Epidem', 'HEALTH', 'Health', 'CC.INF.PHY', 'VU.SEV', 'Conflict', 'HA.HUM.CON']):
        print(s[:300])
