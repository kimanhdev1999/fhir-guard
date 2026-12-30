import pytest

from fhir_guard import GuardDenied


def test_broad_search_is_narrowed_to_launch_patient(make_guard):
    guard, _ = make_guard("patient/Observation.rs")
    res = guard.search("Observation")
    assert {r["subject"]["reference"] for r in res.data} == {"Patient/pat-a"}


def test_search_for_other_patient_denied(make_guard):
    guard, _ = make_guard("patient/Condition.rs")
    with pytest.raises(GuardDenied):
        guard.search("Condition", {"subject": "Patient/pat-b"})


def test_patient_search_pinned_by_id(make_guard):
    guard, _ = make_guard("patient/Patient.rs")
    assert [p["id"] for p in guard.search("Patient").data] == ["pat-a"]
    with pytest.raises(GuardDenied):
        guard.search("Patient", {"_id": "pat-b"})


def test_write_for_other_patient_denied(make_guard):
    guard, _ = make_guard("patient/Observation.c")
    with pytest.raises(GuardDenied):
        guard.create({"resourceType": "Observation", "subject": {"reference": "Patient/pat-b"}})


def test_patient_scope_without_launch_patient_denied(make_guard):
    guard, _ = make_guard("patient/Observation.rs", patient=None)
    with pytest.raises(GuardDenied):
        guard.read("Observation", "obs-a1")


def test_missing_resource_denied(make_guard):
    guard, _ = make_guard("patient/Observation.rs")
    with pytest.raises(GuardDenied):
        guard.read("Observation", "nope")
