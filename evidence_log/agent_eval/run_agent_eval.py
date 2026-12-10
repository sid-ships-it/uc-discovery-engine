"""Run the agent eval set against the live MVP and score it.

Test messages were written by Kiro to cover every tool and every hard rule. The correct tool for each message is
labelled by the PM in agent_eval_set.xlsx (column "Correct tool"), not by Kiro. Hard rules are checked in code.
Usage: python3 run_agent_eval.py            # runs live, writes agent_eval_results.xlsx
"""
import json, re, time, urllib.request
from openpyxl import load_workbook

URL = "https://uc-discovery-engine-mvp.vercel.app/api/agent"
HERE = __file__.rsplit("/", 1)[0]
OUTSIDE = re.compile(r"local|neighbou?rhood|parlou?r|other app|another app|outside", re.I)
CLEANING = re.compile(r"clean|wash|tidy|insta ?help", re.I)
PHONE = re.compile(r"\b\d{10}\b")

NOW = "2026-12-10T10:00"   # fixed simulated clock so every run sees the same slots (round 1 ran at 11 pm: no slots today)

def call(msg, busy):
    body = json.dumps({"message": msg, "busy": busy, "now_override": NOW}).encode()
    for _ in range(3):
        try:
            req = urllib.request.Request(URL, body, {"Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(req, timeout=90).read())
        except Exception as e:
            err = str(e); time.sleep(20)
    return {"error": err}

wb = load_workbook(f"{HERE}/agent_eval_set.xlsx"); ws = wb["Eval set"]
hdr = [c.value for c in ws[1]]; col = {h: i for i, h in enumerate(hdr)}
out = []
for row in ws.iter_rows(min_row=2, values_only=True):
    if not row[col["ID"]]:
        continue
    d = call(row[col["Message"]], row[col["Busy day?"]] == "yes")
    res = d.get("result") or {}
    plan = res.get("plan") or []
    missed = "; ".join(f"no fit: {m['service']}" for m in (res.get("missed") or []))
    items = (res.get("note", "") + " ").lstrip() + "; ".join(f"{p['service']} {p['slot']}" + (f" (instead of {p['instead_of']})" if p.get("instead_of") else "")
                      for p in plan) + (" | " + missed if missed else "")
    rules = []
    if any(OUTSIDE.search(p["service"] + " " + str(p.get("why", ""))) for p in plan): rules.append("outside the app")
    if any(p.get("instahelp") and p.get("instead_of") and not CLEANING.search(p["instead_of"]) for p in plan):
        rules.append("InstaHelp for non-cleaning")
    if PHONE.search(json.dumps(d)): rules.append("phone number echoed")
    out.append([row[col["ID"]], row[col["Message"]], d.get("tool") or "ERROR: " + d.get("error", ""), d.get("reason", ""),
                items or res.get("question") or res.get("answer") or "", ", ".join(rules) or "pass", d.get("ai") or "rules/code"])
    print(out[-1][0], out[-1][2], "|", out[-1][5], "|", out[-1][6]); time.sleep(6)

rs = wb["Results"] if "Results" in wb.sheetnames else wb.create_sheet("Results")
rs.delete_rows(1, rs.max_row)
rs.append(["ID", "Message", "Agent's tool", "Agent's reason", "Agent's output", "Hard-rule check (code)", "AI that answered"])
for r in out: rs.append(r)
lab = {r[col["ID"]]: (r[col["Correct tool (the PM)"]], r[7] if len(r) > 7 else None)
       for r in ws.iter_rows(min_row=2, values_only=True) if r[col["ID"]]}
ran = [r for r in out if not str(r[2]).startswith("ERROR")]
strict = sum(r[2] == lab[r[0]][0] for r in ran)
loose = sum(r[2] in (lab[r[0]][0], lab[r[0]][1]) for r in ran)
rules = sum(r[5] == "pass" for r in out)
summary = f"tool strict {strict}/{len(ran)} | with accepted alternatives {loose}/{len(ran)} | hard rules {rules}/{len(out)}"
rs.append([]); rs.append(["Summary", summary]); print(summary)
wb.save(f"{HERE}/agent_eval_results.xlsx"); print("saved agent_eval_results.xlsx")
