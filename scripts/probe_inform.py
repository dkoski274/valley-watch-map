import json, time, urllib.request
B = "https://drmkc.jrc.ec.europa.eu/inform-index/API/InformAPI/"
def get(p):
    for i in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(B + p, headers={"User-Agent": "valley-watch-map/1.0", "Accept": "application/json"}), timeout=90) as r:
                return json.loads(r.read())
        except Exception as e:
            print("retry", p, e); time.sleep(5 * (i + 1))
    raise SystemExit("failed " + p)
groups = get("Workflows/WorkflowGroups")
print("groups:", groups[-8:])
for g in [x for x in groups if x.startswith("INFORM20")][-3:]:
    wf = get(f"Workflows/GetByWorkflowGroup/{g}")
    print("group", g, json.dumps(wf)[:1200])
ind = get("Indicators/Index/")
print("indicators:", len(ind), json.dumps(ind[0])[:300])
for i in ind:
    s = json.dumps(i)
    iid = str(i.get("OutputIndicatorName") or i.get("IndicatorId") or "")
    if iid.count(".") <= 1 and len(iid) <= 12:
        print("IND", s[:220])
