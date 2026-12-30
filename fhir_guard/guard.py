"""The guard: every FHIR request an AI agent makes goes through here.

For each request it (1) checks SMART scopes, (2) keeps patient-scoped
requests inside the launch patient's compartment, (3) labels anything the
agent writes with AIAST, and (4) writes an AuditEvent, allowed or denied.

What v0 does NOT do yet (planned for v0.1): mask PHI in what the agent
reads, and hold risky writes for human approval.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .audit import AIAST, AuditRequest, AuditSink, MemoryAuditSink, build_audit_event
from .backends import FhirBackend, patient_ref_of
from .scopes import decide, parse_scopes


@dataclass(frozen=True)
class TokenContext:
    """What the authorization server granted: the token's scope string and launch patient."""

    scope: str
    patient: str | None = None
    agent_id: str = "agent"


class GuardDenied(Exception):
    def __init__(self, reason: str, audit_event: dict[str, Any]) -> None:
        super().__init__(reason)
        self.reason = reason
        self.audit_event = audit_event


@dataclass
class GuardResult:
    data: Any
    audit_event: dict[str, Any]
    dropped: int = 0  # search results removed because they were outside the compartment


@dataclass
class Guard:
    backend: FhirBackend
    token: TokenContext
    audit: AuditSink = field(default_factory=MemoryAuditSink)

    def __post_init__(self) -> None:
        self._scopes = parse_scopes(self.token.scope)

    # -- public API ----------------------------------------------------------

    def read(self, resource_type: str, resource_id: str) -> GuardResult:
        req = self._request("read", resource_type, resource_id=resource_id)
        decision = self._check_scope(req)
        resource = self.backend.read(resource_type, resource_id)
        if resource is None:
            return self._deny(req, f"{resource_type}/{resource_id} not found")
        if decision.patient_compartment and not self._in_compartment(resource):
            # Same answer as "not found" would leak less, but the audit trail keeps the real reason.
            return self._deny(req, "resource is outside the launch patient's compartment")
        return self._allow(req, resource, decision.granted_by)

    def search(self, resource_type: str, params: dict[str, str] | None = None) -> GuardResult:
        params = dict(params or {})
        req = self._request("search", resource_type, search_param_names=list(params))
        decision = self._check_scope(req)
        if decision.patient_compartment:
            params = self._pin_to_patient(req, resource_type, params)
        results = self.backend.search(resource_type, params)
        kept = results
        if decision.patient_compartment:
            kept = [r for r in results if self._in_compartment(r)]
        req.returned_refs = [f"{r['resourceType']}/{r['id']}" for r in kept]
        result = self._allow(req, kept, decision.granted_by)
        result.dropped = len(results) - len(kept)
        return result

    def create(self, resource: dict[str, Any]) -> GuardResult:
        resource_type = resource.get("resourceType", "")
        req = self._request("create", resource_type)
        decision = self._check_scope(req)
        if decision.patient_compartment and not self._in_compartment(resource):
            return self._deny(req, "write must reference the launch patient")
        labelled = label_aiast(resource)
        created = self.backend.create(labelled)
        req.resource_id = created.get("id")
        return self._allow(req, created, decision.granted_by)

    # -- internals -----------------------------------------------------------

    def _request(self, interaction: str, resource_type: str, **kw: Any) -> AuditRequest:
        return AuditRequest(
            agent_id=self.token.agent_id,
            interaction=interaction,
            resource_type=resource_type,
            patient_id=self.token.patient,
            **kw,
        )

    def _check_scope(self, req: AuditRequest):
        decision = decide(self._scopes, req.resource_type, req.interaction)
        if not decision.allowed:
            self._deny(req, decision.reason)
        if decision.patient_compartment and not self.token.patient:
            self._deny(req, "patient/ scope but the token has no launch patient")
        return decision

    def _pin_to_patient(self, req: AuditRequest, resource_type: str, params: dict[str, str]) -> dict[str, str]:
        me = self.token.patient
        if resource_type == "Patient":
            asked = params.get("_id")
            if asked and asked != me:
                self._deny(req, "search targets another patient")
            params["_id"] = me
            return params
        for key in ("patient", "subject"):
            asked = params.get(key)
            if asked and asked.removeprefix("Patient/") != me:
                self._deny(req, "search targets another patient")
        if "patient" not in params and "subject" not in params:
            params["patient"] = me  # narrow a broad search instead of returning everyone
        return params

    def _in_compartment(self, resource: dict[str, Any]) -> bool:
        return patient_ref_of(resource) == f"Patient/{self.token.patient}"

    def _allow(self, req: AuditRequest, data: Any, granted_by: tuple[str, ...]) -> GuardResult:
        req.allowed, req.reason, req.granted_by = True, "allowed", granted_by
        event = build_audit_event(req)
        self.audit.write(event)
        return GuardResult(data=data, audit_event=event)

    def _deny(self, req: AuditRequest, reason: str):
        req.allowed, req.reason = False, reason
        event = build_audit_event(req)
        self.audit.write(event)
        raise GuardDenied(reason, event)


def label_aiast(resource: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of the resource with the AIAST label in meta.security (no duplicates)."""
    out = copy.deepcopy(resource)
    security = out.setdefault("meta", {}).setdefault("security", [])
    if not any(c.get("system") == AIAST["system"] and c.get("code") == AIAST["code"] for c in security):
        security.append(dict(AIAST))
    return out
