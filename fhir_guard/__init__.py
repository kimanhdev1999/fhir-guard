"""fhir-guard: a guard layer for AI agents that read and write FHIR data."""
from .audit import AIAST, JsonlAuditSink, MemoryAuditSink, build_audit_event
from .backends import InMemoryBackend
from .guard import Guard, GuardDenied, GuardResult, TokenContext, label_aiast
from .scopes import decide, parse_scope, parse_scopes

__version__ = "0.0.1"

__all__ = [
    "AIAST",
    "Guard",
    "GuardDenied",
    "GuardResult",
    "InMemoryBackend",
    "JsonlAuditSink",
    "MemoryAuditSink",
    "TokenContext",
    "build_audit_event",
    "decide",
    "label_aiast",
    "parse_scope",
    "parse_scopes",
]
