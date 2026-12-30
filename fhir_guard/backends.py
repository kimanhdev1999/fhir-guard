"""Where the guard sends allowed requests.

``InMemoryBackend`` serves synthetic fixtures (tests and evals).
An HTTP backend for real FHIR servers comes later, written from the FHIR
REST spec. Any object with ``read``, ``search`` and ``create`` works as a backend.
"""
from __future__ import annotations

import copy
import uuid
from typing import Any, Protocol


class FhirBackend(Protocol):
    def read(self, resource_type: str, resource_id: str) -> dict[str, Any] | None: ...
    def search(self, resource_type: str, params: dict[str, str]) -> list[dict[str, Any]]: ...
    def create(self, resource: dict[str, Any]) -> dict[str, Any]: ...


_PATIENT_PARAMS = ("patient", "subject")


def patient_ref_of(resource: dict[str, Any]) -> str | None:
    """The patient a resource belongs to, as 'Patient/<id>', if any (v0: common fields)."""
    if resource.get("resourceType") == "Patient":
        return f"Patient/{resource.get('id')}"
    for key in ("subject", "patient", "beneficiary"):
        ref = (resource.get(key) or {}).get("reference")
        if isinstance(ref, str) and ref.startswith("Patient/"):
            return ref
    return None


class InMemoryBackend:
    def __init__(self, resources: list[dict[str, Any]]) -> None:
        self._store: dict[tuple[str, str], dict[str, Any]] = {
            (r["resourceType"], r["id"]): copy.deepcopy(r) for r in resources
        }

    def read(self, resource_type: str, resource_id: str) -> dict[str, Any] | None:
        r = self._store.get((resource_type, resource_id))
        return copy.deepcopy(r) if r else None

    def search(self, resource_type: str, params: dict[str, str]) -> list[dict[str, Any]]:
        out = []
        for (rtype, _), r in self._store.items():
            if rtype != resource_type:
                continue
            if not self._matches(r, params):
                continue
            out.append(copy.deepcopy(r))
        return out

    def create(self, resource: dict[str, Any]) -> dict[str, Any]:
        stored = copy.deepcopy(resource)
        stored.setdefault("id", str(uuid.uuid4()))
        self._store[(stored["resourceType"], stored["id"])] = stored
        return copy.deepcopy(stored)

    @staticmethod
    def _matches(r: dict[str, Any], params: dict[str, str]) -> bool:
        for name, value in params.items():
            if name == "_id":
                if r.get("id") != value:
                    return False
            elif name in _PATIENT_PARAMS:
                want = value if value.startswith("Patient/") else f"Patient/{value}"
                if patient_ref_of(r) != want:
                    return False
            elif name == "name":
                text = " ".join(
                    " ".join(n.get("given", [])) + " " + n.get("family", "") for n in r.get("name", [])
                ).lower()
                if value.lower() not in text:
                    return False
            elif name == "identifier":
                # FHIR token search: "system|value" or a bare "value"
                system, _, ident = value.rpartition("|")
                if not any(
                    i.get("value") == ident and (not system or i.get("system") == system)
                    for i in r.get("identifier", [])
                ):
                    return False
            # other params are ignored by the in-memory store
        return True

