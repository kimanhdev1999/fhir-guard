import pytest

from fhir_guard import Guard, InMemoryBackend, MemoryAuditSink, TokenContext
from fhir_guard.evals import load_fixtures


@pytest.fixture
def fixtures():
    return load_fixtures()


@pytest.fixture
def make_guard(fixtures):
    def _make(scope, patient="pat-a"):
        sink = MemoryAuditSink()
        return Guard(InMemoryBackend(fixtures), TokenContext(scope, patient, "test-agent"), sink), sink
    return _make
