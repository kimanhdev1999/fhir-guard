"""SMART on FHIR scope parsing and checks.

Supports SMART App Launch v1 (``patient/Observation.read``) and v2
(``patient/Observation.rs``) resource scopes. Source: SMART App Launch IG,
"Scopes and Launch Context". Check against the current IG before citing.

Deliberately conservative choices for v0:

- A v2 scope with query parameters (``patient/Observation.rs?category=...``)
  grants nothing, because v0 cannot yet prove the request matches the filter.
- Non-resource scopes (``openid``, ``fhirUser``, ``launch``, ``offline_access``)
  grant no data access.
- A malformed scope grants nothing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# FHIR interaction -> SMART v2 permission letter
INTERACTION_LETTER = {
    "read": "r",
    "vread": "r",
    "search": "s",
    "create": "c",
    "update": "u",
    "patch": "u",
    "delete": "d",
}

_V1_PERMISSIONS = {"read": "rs", "write": "cud", "*": "cruds"}
_V2_ORDER = "cruds"
_SCOPE_RE = re.compile(r"^(patient|user|system)/([A-Za-z]+|\*)\.([A-Za-z*]+)(\?.*)?$")


@dataclass(frozen=True)
class Scope:
    context: str  # patient | user | system
    resource_type: str  # a FHIR type or "*"
    letters: frozenset[str]
    raw: str

    def grants(self, resource_type: str, interaction: str) -> bool:
        letter = INTERACTION_LETTER.get(interaction)
        if letter is None:
            return False
        return self.resource_type in ("*", resource_type) and letter in self.letters


def _v2_letters(perm: str) -> frozenset[str] | None:
    """Letters must be a subsequence of c r u d s, in that order, no repeats."""
    pos = -1
    for ch in perm:
        idx = _V2_ORDER.find(ch)
        if idx <= pos:
            return None
        pos = idx
    return frozenset(perm)


def parse_scope(raw: str) -> Scope | None:
    m = _SCOPE_RE.match(raw.strip())
    if not m:
        return None
    context, rtype, perm, query = m.groups()
    if query:
        return None  # v0: query-filtered scopes grant nothing (see module docstring)
    if perm in _V1_PERMISSIONS:
        letters = frozenset(_V1_PERMISSIONS[perm])
    else:
        letters = _v2_letters(perm)
        if letters is None:
            return None
    return Scope(context=context, resource_type=rtype, letters=letters, raw=raw)


def parse_scopes(scope_string: str) -> list[Scope]:
    return [s for s in (parse_scope(p) for p in scope_string.split()) if s is not None]


@dataclass(frozen=True)
class ScopeDecision:
    allowed: bool
    patient_compartment: bool  # True: the request must stay inside the launch patient
    granted_by: tuple[str, ...]
    reason: str


def decide(scopes: list[Scope], resource_type: str, interaction: str) -> ScopeDecision:
    """Which scopes allow this interaction, and must it stay in the patient compartment?

    If any user/ or system/ scope grants it, no compartment limit applies
    (the FHIR server enforces the user's own permissions). If only patient/
    scopes grant it, the request is limited to the launch patient.
    """
    granting = [s for s in scopes if s.grants(resource_type, interaction)]
    if not granting:
        return ScopeDecision(False, False, (), f"no scope grants {interaction} on {resource_type}")
    broad = [s for s in granting if s.context in ("user", "system")]
    chosen = broad or granting
    return ScopeDecision(
        allowed=True,
        patient_compartment=not broad,
        granted_by=tuple(s.raw for s in chosen),
        reason="granted",
    )
