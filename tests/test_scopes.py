import pytest

from fhir_guard.scopes import decide, parse_scope, parse_scopes


@pytest.mark.parametrize("raw,letters", [
    ("patient/Observation.read", "rs"),
    ("patient/Observation.write", "cud"),
    ("user/*.*", "cruds"),
    ("patient/Observation.rs", "rs"),
    ("system/Patient.cruds", "cruds"),
])
def test_valid_scopes(raw, letters):
    assert parse_scope(raw).letters == frozenset(letters)


@pytest.mark.parametrize("raw", [
    "openid", "fhirUser", "launch/patient", "offline_access",
    "patient/Observation.sr",          # v2 letters out of order
    "patient/Observation.rr",          # repeated letter
    "patient/Observation.x",           # unknown permission
    "patient/Observation.rs?category=laboratory",  # query filter: conservative in v0
    "clinic/Observation.read",         # unknown context
])
def test_scopes_that_grant_nothing(raw):
    assert parse_scope(raw) is None


def test_patient_only_grant_is_compartment_limited():
    d = decide(parse_scopes("patient/Observation.rs"), "Observation", "read")
    assert d.allowed and d.patient_compartment


def test_user_grant_lifts_compartment_limit():
    d = decide(parse_scopes("patient/Observation.rs user/Observation.r"), "Observation", "read")
    assert d.allowed and not d.patient_compartment
    assert d.granted_by == ("user/Observation.r",)


def test_wildcard_type():
    assert decide(parse_scopes("patient/*.rs"), "Condition", "search").allowed


def test_read_scope_does_not_grant_create():
    assert not decide(parse_scopes("patient/Observation.rs"), "Observation", "create").allowed
