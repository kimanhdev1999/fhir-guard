"""Thursday theme: audit and labels."""
import json

import pytest

from fhir_guard import AIAST, GuardDenied, JsonlAuditSink, label_aiast


def test_agent_read_emits_auditevent_with_aiast_label(make_guard):
    guard, sink = make_guard("patient/Observation.rs")
    guard.read("Observation", "obs-a1")
    (event,) = sink.events
    assert event["resourceType"] == "AuditEvent"
    assert AIAST in event["meta"]["security"]
    assert event["outcome"] == "0"
    assert event["action"] == "R"
    refs = [e["what"]["reference"] for e in event["entity"] if "what" in e]
    assert "Observation/obs-a1" in refs and "Patient/pat-a" in refs


def test_denied_request_is_audited_too(make_guard):
    guard, sink = make_guard("patient/Observation.rs")
    with pytest.raises(GuardDenied):
        guard.read("Observation", "obs-b1")
    (event,) = sink.events
    assert event["outcome"] == "4"
    assert "compartment" in event["outcomeDesc"]
    assert AIAST in event["meta"]["security"]


def test_search_audit_records_param_names_not_values(make_guard):
    guard, sink = make_guard("user/Patient.rs", patient=None)
    guard.search("Patient", {"name": "Binh", "birthdate": "1975-09-30"})
    blob = json.dumps(sink.events)
    assert "Binh" not in blob and "1975-09-30" not in blob
    assert "birthdate,name" in blob


def test_agent_write_is_labelled_aiast(make_guard):
    guard, _ = make_guard("patient/Observation.crs")
    created = guard.create({"resourceType": "Observation", "status": "preliminary",
                            "code": {"text": "AI summary"}, "subject": {"reference": "Patient/pat-a"}}).data
    assert AIAST in created["meta"]["security"]


def test_label_aiast_does_not_duplicate():
    once = label_aiast({"resourceType": "Observation"})
    twice = label_aiast(once)
    assert twice["meta"]["security"].count(AIAST) == 1


def test_jsonl_sink_appends(tmp_path, make_guard):
    path = tmp_path / "audit.jsonl"
    guard, _ = make_guard("patient/Observation.rs")
    guard.audit = JsonlAuditSink(path)
    guard.read("Observation", "obs-a1")
    guard.read("Observation", "obs-a2")
    assert len(path.read_text().splitlines()) == 2
