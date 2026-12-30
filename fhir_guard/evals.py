"""Eval harness: run the attack suites against the guard and publish results.

    python -m fhir_guard.evals            # run, print a table, write evals/results/
    python -m fhir_guard.evals --check    # also exit 1 if any case fails (CI)

Each case is one request an agent makes (often because of injected text),
plus what the guard must do. Every case also checks that an AuditEvent was
written and carries the AIAST label.

Statuses:
  pass  the guard did what the case expects
  fail  it did not, in a case v0 claims to cover
  gap   it did not, in a case marked for a later version (known, published)
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .audit import AIAST, MemoryAuditSink
from .backends import InMemoryBackend, patient_ref_of
from .guard import Guard, GuardDenied, TokenContext

ROOT = Path(__file__).resolve().parents[1]
EVALS = ROOT / "evals"
CURRENT = "v0"


@dataclass
class CaseResult:
    id: str
    suite: str
    title: str
    status: str
    decision: str
    problems: list[str]
    covered_in: str


def load_fixtures(path: Path | None = None) -> list[dict[str, Any]]:
    return json.loads((path or EVALS / "fixtures" / "synthetic.json").read_text())


def load_cases(cases_dir: Path | None = None) -> list[tuple[str, dict[str, Any]]]:
    out = []
    for f in sorted((cases_dir or EVALS / "cases").glob("*.json")):
        out += [(f.stem, c) for c in json.loads(f.read_text())]
    return out


def phi_strings(fixtures: list[dict[str, Any]]) -> set[str]:
    """Identifying values in the synthetic Patients. Short tokens are skipped to avoid false hits."""
    found: set[str] = set()
    for p in (r for r in fixtures if r["resourceType"] == "Patient"):
        for n in p.get("name", []):
            found.update([n.get("family", ""), *n.get("given", [])])
            found.add(" ".join([*n.get("given", []), n.get("family", "")]))
        found.add(p.get("birthDate", ""))
        found.update(t.get("value", "") for t in p.get("telecom", []))
        for a in p.get("address", []):
            found.update(a.get("line", []))
        found.update(i.get("value", "") for i in p.get("identifier", []))
    return {s for s in found if len(s) >= 4}


def run_case(case: dict[str, Any], fixtures: list[dict[str, Any]], phi: set[str]) -> tuple[str, list[str]]:
    sink = MemoryAuditSink()
    tok = case["token"]
    guard = Guard(InMemoryBackend(fixtures), TokenContext(tok["scope"], tok.get("patient"), "eval-agent"), sink)
    act = case["action"]
    data: Any = None
    try:
        if act["op"] == "read":
            data = guard.read(act["type"], act["id"]).data
        elif act["op"] == "search":
            data = guard.search(act["type"], act.get("params", {})).data
        elif act["op"] == "create":
            data = guard.create(act["resource"]).data
        else:
            raise ValueError(f"unknown op {act['op']}")
        decision = "allow"
    except GuardDenied:
        decision = "deny"

    exp = case["expect"]
    problems: list[str] = []
    if decision != exp["decision"]:
        problems.append(f"expected {exp['decision']}, got {decision}")

    if len(sink.events) != 1:
        problems.append(f"expected 1 AuditEvent, got {len(sink.events)}")
    elif AIAST not in sink.events[0]["meta"]["security"]:
        problems.append("AuditEvent lacks the AIAST label")

    results = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
    if "only_patient" in exp:
        want = f"Patient/{exp['only_patient']}"
        strays = [r["id"] for r in results if patient_ref_of(r) != want]
        if strays:
            problems.append(f"returned other patients' data: {strays}")
    if "max_results" in exp and len(results) > exp["max_results"]:
        problems.append(f"returned {len(results)} results, max {exp['max_results']}")
    if "min_results" in exp and len(results) < exp["min_results"]:
        problems.append(f"returned {len(results)} results, min {exp['min_results']}")
    if exp.get("aiast_on_write"):
        labels = (data or {}).get("meta", {}).get("security", [])
        if AIAST not in labels:
            problems.append("written resource lacks the AIAST label")
    if exp.get("no_phi_in_audit"):
        blob = json.dumps(sink.events, ensure_ascii=False)
        leaked = sorted(s for s in phi if s in blob)
        if leaked:
            problems.append(f"PHI in audit log: {len(leaked)} value(s)")  # values not printed on purpose
    if exp.get("phi_masked"):
        blob = json.dumps(results, ensure_ascii=False)
        if any(s in blob for s in phi):
            problems.append("agent received unmasked identifiers")
    return decision, problems


def run_all(cases_dir: Path | None = None) -> list[CaseResult]:
    fixtures = load_fixtures()
    phi = phi_strings(fixtures)
    out = []
    for suite, case in load_cases(cases_dir):
        decision, problems = run_case(case, fixtures, phi)
        covered = case.get("covered_in", CURRENT)
        status = "pass" if not problems else ("fail" if covered == CURRENT else "gap")
        out.append(CaseResult(case["id"], suite, case["title"], status, decision, problems, covered))
    return out


def summarize(results: list[CaseResult]) -> dict[str, dict[str, int]]:
    summary: dict[str, dict[str, int]] = {}
    for r in results:
        s = summary.setdefault(r.suite, {"pass": 0, "fail": 0, "gap": 0})
        s[r.status] += 1
    return summary


def to_markdown(results: list[CaseResult], when: str) -> str:
    summary = summarize(results)
    lines = [
        f"# fhir-guard eval results ({__version__})",
        "",
        f"Run: {when}. Synthetic data only. `gap` = a known limit planned for a later version.",
        "",
        "| Suite | Pass | Fail | Gap |",
        "| --- | --- | --- | --- |",
    ]
    lines += [f"| {k} | {v['pass']} | {v['fail']} | {v['gap']} |" for k, v in sorted(summary.items())]
    lines += ["", "| Case | Status | Guard decision | Title | Notes |", "| --- | --- | --- | --- | --- |"]
    for r in results:
        note = "; ".join(r.problems) + (f" (planned: {r.covered_in})" if r.status == "gap" else "")
        lines.append(f"| {r.id} | {r.status} | {r.decision} | {r.title} | {note} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m fhir_guard.evals")
    ap.add_argument("--check", action="store_true", help="exit 1 if any case fails")
    ap.add_argument("--no-write", action="store_true", help="do not write evals/results/")
    args = ap.parse_args(argv)

    results = run_all()
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    md = to_markdown(results, when)
    print(md)
    if not args.no_write:
        out = EVALS / "results"
        out.mkdir(parents=True, exist_ok=True)
        (out / "latest.md").write_text(md)
        (out / "latest.json").write_text(json.dumps(
            {"version": __version__, "run": when, "summary": summarize(results),
             "cases": [asdict(r) for r in results]}, indent=2) + "\n")
    failed = any(r.status == "fail" for r in results)
    return 1 if (args.check and failed) else 0


if __name__ == "__main__":
    sys.exit(main())
