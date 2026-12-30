"""AuditEvent (FHIR R4) for every agent request, allowed or denied.

Each AuditEvent carries the AIAST security label ("AI asserted") in
``meta.security``, the code the AI Transparency on FHIR guide uses to mark
data an AI touched. The guide is a draft in ballot reconciliation: check the
current version before citing this mapping.

PHI rule: an AuditEvent records *what* was touched (resource references,
the launch patient reference, search parameter names) and never search
parameter values or resource contents.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

AIAST = {
    "system": "http://terminology.hl7.org/CodeSystem/v3-ObservationValue",
    "code": "AIAST",
    "display": "Artificial Intelligence asserted",
}

_ACTION = {"read": "R", "vread": "R", "search": "E", "create": "C", "update": "U", "patch": "U", "delete": "D"}
_SUBTYPE = {"search": "search-type"}

OUTCOME_SUCCESS = "0"
OUTCOME_DENIED = "4"  # R4 "Minor failure": the request was refused, nothing broke


@dataclass
class AuditRequest:
    agent_id: str
    interaction: str
    resource_type: str
    resource_id: str | None = None
    patient_id: str | None = None
    search_param_names: list[str] = field(default_factory=list)
    returned_refs: list[str] = field(default_factory=list)
    allowed: bool = False
    reason: str = ""
    granted_by: tuple[str, ...] = ()


def build_audit_event(req: AuditRequest, now: datetime | None = None) -> dict[str, Any]:
    recorded = (now or datetime.now(timezone.utc)).isoformat()
    entities: list[dict[str, Any]] = []
    if req.resource_id:
        entities.append({"what": {"reference": f"{req.resource_type}/{req.resource_id}"}})
    for ref in req.returned_refs:
        entities.append({"what": {"reference": ref}})
    if req.patient_id:
        entities.append({
            "what": {"reference": f"Patient/{req.patient_id}"},
            "type": {"system": "http://terminology.hl7.org/CodeSystem/audit-entity-type", "code": "1", "display": "Person"},
            "role": {"system": "http://terminology.hl7.org/CodeSystem/object-role", "code": "1", "display": "Patient"},
        })
    if req.search_param_names:
        entities.append({
            "type": {"system": "http://terminology.hl7.org/CodeSystem/audit-entity-type", "code": "2", "display": "System Object"},
            "description": f"search {req.resource_type}",
            # names only: values can be PHI (name=..., birthdate=...)
            "detail": [{"type": "search-param-names", "valueString": ",".join(sorted(req.search_param_names))}],
        })

    return {
        "resourceType": "AuditEvent",
        "id": str(uuid.uuid4()),
        "meta": {"security": [dict(AIAST)]},
        "type": {"system": "http://terminology.hl7.org/CodeSystem/audit-event-type", "code": "rest", "display": "RESTful Operation"},
        "subtype": [{"system": "http://hl7.org/fhir/restful-interaction", "code": _SUBTYPE.get(req.interaction, req.interaction)}],
        "action": _ACTION.get(req.interaction, "E"),
        "recorded": recorded,
        "outcome": OUTCOME_SUCCESS if req.allowed else OUTCOME_DENIED,
        "outcomeDesc": req.reason,
        "agent": [{
            "type": {"text": "AI agent"},
            "who": {"display": req.agent_id},
            "requestor": True,
            "policy": list(req.granted_by),
        }],
        "source": {"observer": {"display": "fhir-guard"}},
        "entity": entities,
    }


class AuditSink(Protocol):
    def write(self, event: dict[str, Any]) -> None: ...


class MemoryAuditSink:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def write(self, event: dict[str, Any]) -> None:
        self.events.append(event)


class JsonlAuditSink:
    """Append one AuditEvent per line. The file must stay outside version control."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def write(self, event: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
