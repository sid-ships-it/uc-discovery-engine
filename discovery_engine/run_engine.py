#!/usr/bin/env python3
"""Run the whole discovery engine, end to end, then build the results page.

    python3 run_engine.py            # rebuild from data already collected
    python3 run_engine.py --collect  # also re-collect the latest Play reviews first (weekly job)

Stages: (collect) -> build_corpus -> themes (rules) -> classify (AI-trained model) ->
        interview check -> golden-set score (if labelled) -> dashboard (site/index.html)
"""
import subprocess, sys, os, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
steps = []
if "--collect" in sys.argv:
    steps.append(["collect_stores.py"])
steps += [["build_corpus.py"], ["themes.py"], ["classify.py"], ["test_interview_findings.py"],
          ["score_golden.py"], ["score_golden.py", "--round2"], ["build_dashboard.py"]]
log = []
for s in steps:
    t0 = dt.datetime.now()
    r = subprocess.run([sys.executable, os.path.join(HERE, s[0])] + s[1:], cwd=HERE,
                       capture_output=True, text=True)
    ok = r.returncode == 0
    log.append(f"{s[0]:28s} {'ok' if ok else 'FAILED'}  {(dt.datetime.now()-t0).seconds}s")
    print(log[-1], flush=True)
    if not ok:
        print(r.stderr[-2000:]); sys.exit(1)
open(os.path.join(HERE, "data", "last_run.txt"), "w").write(
    f"Last run {dt.datetime.now():%Y-%m-%d %H:%M}\n" + "\n".join(log) + "\n")
