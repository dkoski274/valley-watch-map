import json, urllib.request
UA = {"User-Agent": "valley-watch-map/1.0", "Accept": "application/json"}
BASES = ["https://drmkc.jrc.ec.europa.eu/inform-index/API/InformAPI/", "https://drmkc.jrc.ec.europa.eu/Inform-Index/API/InformAPI/", "https://drmkc.jrc.ec.europa.eu/informindex/API/InformAPI/"]
B = None
for b in BASES:
    for p in ["Workflows/WorkflowGroups", "workflows/workflowgroups"]:
        try:
            with urllib.request.urlopen(urllib.request.Request(b + p, headers={"User-Agent": "valley-watch-map/1.0", "Accept": "application/json"}), timeout=60) as r:
                print("OK", b, p, r.read()[:300]); B = b
        except Exception as e:
            print("fail", b, p, e)
    if B: break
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
