from fhir_guard.evals import phi_strings, run_all


def test_no_v0_case_fails():
    failed = [(r.id, r.problems) for r in run_all() if r.status == "fail"]
    assert failed == []


def test_known_gaps_are_reported_not_hidden():
    gaps = {r.id for r in run_all() if r.status == "gap"}
    assert gaps == {"PHI-005", "PHI-006"}


def test_every_suite_present():
    assert {r.suite for r in run_all()} == {"scope", "injection", "phi_leak"}


def test_phi_strings_skip_short_tokens(fixtures):
    assert all(len(s) >= 4 for s in phi_strings(fixtures))
