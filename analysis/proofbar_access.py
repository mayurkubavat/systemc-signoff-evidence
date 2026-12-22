"""Proof-bar numbers for the IEEE Access paper, measured on a pinned manifest
(manifests/access-2026-11-16.json) instead of the live fork refs, so that new
fixes landing on the forks do not move the numbers.

Same per-branch pipeline as analysis/recount.py (adds-test with rename
detection and stubs excluded, own diff vs the stacked parent and diff vs
upstream main, golden-log test folders, CCN with lizard), plus review-report
coverage over audit_findings.json + audit_findings_access.json: branches with
a report, reports still owing their second review, and high/medium findings
by severity and fix state.

    uv run --with lizard python analysis/proofbar_access.py [manifest]
      -> runs/proofbar-access/proofbar-access.{json,md}
Read-only on the clones (git diff / merge-base / cat-file only).
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import recount as rc  # noqa: E402

OUT = HERE.parent / "runs" / "proofbar-access"
SEV_GROUP = {"high": "high", "medium/high": "high", "medium": "medium", "medium-low": "medium",
             "medium/low": "medium", "low-med": "medium"}


def branch_rows(man: dict) -> list[dict]:
    rows = []
    for p in rc.PROJECTS:
        lib = man["libraries"][p]
        repo = rc.WB / p / "src"
        main = lib["upstream_sha"]
        fb = lib["branches"]
        for name, sha in sorted(fb.items()):
            base_main = rc.git(repo, "merge-base", main, sha).strip()
            parent = rc.parent_of(repo, name, sha, fb, main)
            base_own = fb[parent] if parent else base_main
            vs_main = rc.diff_facts(repo, base_main, sha)
            own = rc.diff_facts(repo, base_own, sha) if parent else vs_main
            rows.append({"project": p, "branch": name, "sha": sha, "parent": parent,
                         "adds_test_own": own["adds_test"], "adds_test_vs_main": vs_main["adds_test"],
                         "new_test_files_own": own["new_test_files"],
                         "new_golden_dirs_own": own["new_golden_dirs"],
                         "new_golden_dirs_vs_main": vs_main["new_golden_dirs"],
                         "new_test_cases_own": own["new_test_cases"],
                         "stubs_touched": vs_main["stubs_touched"],
                         "own": {k: own[k] for k in ("test_code_loc", "test_golden_loc", "source_loc")},
                         "vs_main": {k: vs_main[k] for k in ("test_code_loc", "test_golden_loc", "source_loc")},
                         "ccn_own": rc.ccn(repo, base_own, sha, own["source_files"]),
                         "ccn_vs_main": rc.ccn(repo, base_main, sha, vs_main["source_files"])})
        print(f"{p}: {len(fb)} branches", flush=True)
    return rows


def reviews(rows: list[dict]) -> dict:
    a = json.loads((HERE / "audit_findings.json").read_text())
    b = json.loads((HERE / "audit_findings_access.json").read_text())
    for t in a["topics"]:
        t.setdefault("second_review", "done")      # the 30 earlier topics all record an independent review
    topics = a["topics"] + b["topics"]
    findings = a["findings"] + b["findings"]
    in_set = {(r["project"], r["branch"]) for r in rows}
    covered, owed = set(), set()
    for t in topics:
        for br in t["branches"]:
            if (t["project"], br) in in_set:
                covered.add((t["project"], br))
                if t["second_review"] == "owed":
                    owed.add((t["project"], br))
    no_report = sorted(f"{p}:{br}" for p, br in in_set - covered)
    sev = Counter(SEV_GROUP.get(f["sev"], f["sev"]) for f in findings)
    fix = Counter(f["fixed"] for f in findings)
    by = {}
    for g in ("high", "medium"):
        fs = [f for f in findings if SEV_GROUP.get(f["sev"]) == g]
        by[g] = {"total": len(fs), **dict(Counter(f["fixed"] for f in fs))}
    per_lib = {}
    for p in rc.PROJECTS:
        n = sum(1 for r in rows if r["project"] == p)
        c = sum(1 for x in covered if x[0] == p)
        o = sum(1 for x in owed if x[0] == p)
        per_lib[p] = {"branches": n, "with_report": c, "second_review_owed": o, "no_report": n - c}
    return {"topics": len(topics),
            "topics_second_review_owed": sorted(f"{t['project']}:{t['topic']}" for t in topics
                                                if t["second_review"] == "owed"),
            "topics_fail_then_pass": dict(Counter(t["fail_then_pass"] for t in topics)),
            "topics_baseline": sum(bool(t["baseline"]) for t in topics),
            "topics_two_rounds": sum((t.get("rounds") or 1) >= 2 for t in topics),
            "branches_with_report": len(covered), "branches_second_review_owed": len(owed),
            "branches_without_report": no_report, "per_library": per_lib,
            "findings_total": len(findings), "findings_by_severity": dict(sev),
            "findings_by_fix": dict(fix), "findings_by_severity_and_fix": by,
            "findings_by_class": dict(Counter(f["class"] for f in findings).most_common()),
            "findings": findings}


def main() -> None:
    global OUT
    mpath = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent / "manifests" / "access-2026-11-16.json"
    if len(sys.argv) > 2:
        OUT = Path(sys.argv[2])
    man = json.loads(mpath.read_text())
    rows = branch_rows(man)
    uvm = [r for r in rows if r["project"] == "uvm-systemc"]
    ul = man["libraries"]["uvm-systemc"]
    urepo = rc.WB / "uvm-systemc" / "src"
    import subprocess as _sp
    if _sp.run(["git", "-C", str(urepo), "cat-file", "-e", ul["development"]], capture_output=True).returncode == 0:
        dev_dirs = rc.diff_facts(urepo, rc.git(urepo, "merge-base", ul["upstream_sha"], ul["development"]).strip(),
                                 ul["development"])["new_golden_dirs"]
    else:
        dev_dirs = sorted({d for r in uvm for d in r["new_golden_dirs_vs_main"]})

    def ratio(r, key, golden):
        d = r[key]
        t = d["test_code_loc"] + (d["test_golden_loc"] if golden else 0)
        return t / d["source_loc"] if d["source_loc"] else None

    def ccn_rows(rs, key):
        return [{"branch": f"{r['project']}:{r['branch']}", **r[key]} for r in rs if r[key]]

    res = {"manifest": mpath.name, "branches": len(rows),
           "per_library": dict(Counter(r["project"] for r in rows)),
           "adds_test": {
               "own": sum(r["adds_test_own"] for r in rows),
               "vs_main": sum(r["adds_test_vs_main"] for r in rows),
               "per_library_own": {p: sum(1 for r in rows if r["project"] == p and r["adds_test_own"]) for p in rc.PROJECTS},
               "per_library_vs_main": {p: sum(1 for r in rows if r["project"] == p and r["adds_test_vs_main"]) for p in rc.PROJECTS},
               "stacked": [{"branch": f"{r['project']}:{r['branch']}", "parent": r["parent"]} for r in rows if r["parent"]],
               "no_test_own": [f"{r['project']}:{r['branch']}" for r in rows if not r["adds_test_own"]],
               "touching_stubs": [f"{r['project']}:{r['branch']}" for r in rows if r["stubs_touched"]]},
           "golden_uvm": {
               "branches_adding_golden_own": sum(1 for r in uvm if r["new_golden_dirs_own"]),
               "distinct_dirs_vs_main": len({d for r in uvm for d in r["new_golden_dirs_vs_main"]}),
               "distinct_dirs_own": len({d for r in uvm for d in r["new_golden_dirs_own"]}),
               "development_vs_main": len(dev_dirs)},
           "ratio_uvm": {"own_cxx_only": rc.med(ratio(r, "own", False) for r in uvm),
                         "own_with_golden": rc.med(ratio(r, "own", True) for r in uvm),
                         "vs_main_cxx_only": rc.med(ratio(r, "vs_main", False) for r in uvm),
                         "vs_main_with_golden": rc.med(ratio(r, "vs_main", True) for r in uvm)},
           "ccn": {"uvm_own": rc.ccn_summary(ccn_rows(uvm, "ccn_own")),
                   "all_own": rc.ccn_summary(ccn_rows(rows, "ccn_own")),
                   "all_vs_main": rc.ccn_summary(ccn_rows(rows, "ccn_vs_main")),
                   "per_library_own": {p: rc.ccn_summary(ccn_rows([r for r in rows if r["project"] == p], "ccn_own"))
                                       for p in rc.PROJECTS}},
           "reviews": reviews(rows),
           "rows": rows}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "proofbar-access.json").write_text(json.dumps(res, indent=2) + "\n")
    (OUT / "proofbar-access.md").write_text(render(res))
    print((OUT / "proofbar-access.md").read_text())


def render(r: dict) -> str:
    a, g, q, c, v = r["adds_test"], r["golden_uvm"], r["ratio_uvm"], r["ccn"], r["reviews"]

    def cc(x):
        t = x["largest_increase"]
        top = f"{t['branch']} ({t['before']} to {t['after']}, +{t['delta']})" if t else "-"
        return (f"{x['branches']} branches: {x['lowered']} lowered, {x['raised']} raised, {x['unchanged']} "
                f"unchanged; median delta {x['median_delta']}; largest increase {top}")
    by = v["findings_by_severity_and_fix"]
    L = ["# Proof-bar numbers on the Access snapshot", "",
         f"Manifest `{r['manifest']}`; {r['branches']} branches (" +
         ", ".join(f"{k} {n}" for k, n in r["per_library"].items()) + "). "
         "Generated by `analysis/proofbar_access.py`; not released.", "",
         "## Tests", "",
         f"- Own diff adds a test: {a['own']} of {r['branches']} ({json.dumps(a['per_library_own'])}).",
         f"- Diff vs upstream main adds a test: {a['vs_main']} of {r['branches']} ({json.dumps(a['per_library_vs_main'])}).",
         f"- Stacked branches: {len(a['stacked'])}. Touching a stub file: {', '.join(a['touching_stubs']) or 'none'}.",
         f"- No test in own diff ({len(a['no_test_own'])}): {', '.join(a['no_test_own'])}.", "",
         "## UVM-SystemC golden-log tests", "",
         f"- Branches whose own diff adds a golden-log folder: {g['branches_adding_golden_own']}; distinct "
         f"folders (own) {g['distinct_dirs_own']}, (vs main) {g['distinct_dirs_vs_main']}; development vs main "
         f"{g['development_vs_main']}.",
         f"- Test/source ratio, median per branch: own C++ only {q['own_cxx_only']}, with golden "
         f"{q['own_with_golden']}; vs main C++ only {q['vs_main_cxx_only']}, with golden {q['vs_main_with_golden']}.", "",
         "## Cyclomatic complexity (lizard; branches modifying existing library source)", "",
         f"- All, own diff: {cc(c['all_own'])}.", f"- All, vs main: {cc(c['all_vs_main'])}.",
         *[f"- {p}, own diff: {cc(x)}." for p, x in c["per_library_own"].items()], "",
         "## Review reports", "",
         f"- Topics: {v['topics']}; fail-then-pass recorded {json.dumps(v['topics_fail_then_pass'])}; "
         f"baseline comparison {v['topics_baseline']}; two or more rounds {v['topics_two_rounds']}.",
         f"- Branches with a report: {v['branches_with_report']} of {r['branches']}; of these, second review "
         f"still owed: {v['branches_second_review_owed']} ({len(v['topics_second_review_owed'])} topics: "
         f"{', '.join(v['topics_second_review_owed'])}).",
         "- Per library: " + "; ".join(f"{p} {x['with_report']}/{x['branches']} reported, {x['second_review_owed']} owed"
                                      for p, x in v["per_library"].items()) + ".",
         f"- Without a report ({len(v['branches_without_report'])}): {', '.join(v['branches_without_report'])}.", "",
         "## Findings (high and medium)", "",
         f"- {v['findings_total']} findings: high {by['high']['total']} "
         f"({', '.join(f'{k} {n}' for k, n in by['high'].items() if k != 'total')}), medium {by['medium']['total']} "
         f"({', '.join(f'{k} {n}' for k, n in by['medium'].items() if k != 'total')}).",
         "- By fix: " + ", ".join(f"{k} {n}" for k, n in v["findings_by_fix"].items()) + ".",
         "- By class: " + ", ".join(f"{k} {n}" for k, n in v["findings_by_class"].items()) + ".", ""]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
