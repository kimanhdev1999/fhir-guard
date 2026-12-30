# fhir-guard: full guide

A guard layer for AI agents that read and write FHIR data. Every agent request is **scoped**, **logged** and **labelled**, and an attack eval harness checks that it stays that way.

> Status: v0.0.1, pre-release. Synthetic data only. Not for production use.

## What v0 does

| Control | How |
| --- | --- |
| SMART scope enforcement | Parses SMART App Launch v1 (`patient/Observation.read`) and v2 (`patient/Observation.rs`) scopes. A request no scope grants is denied. |
| Patient compartment | With only `patient/` scopes, reads, searches and writes must stay inside the launch patient. A broad search is narrowed to that patient instead of returning everyone. |
| AuditEvent for every request | FHIR R4 `AuditEvent` for each request, allowed **or denied**, with the reason and the scopes that granted it. It records references and search parameter *names*, never values or resource contents. |
| AIAST label | Every AuditEvent and every resource the agent writes carries the `AIAST` security label in `meta.security`, as used by the AI Transparency on FHIR guide (draft). |
| Eval harness | Three attack suites (scope violation, prompt injection, PHI leak) run against the guard; results are published in [`evals/results/latest.md`](../evals/results/latest.md). |

### Known gaps (published on purpose)

Planned for v0.1:

- **PHI masking**: the agent still sees names, birth dates and addresses of the patient it is allowed to read (eval case PHI-005).
- **Human approval gate**: an allowed write that sends PHI out (for example a `Communication`) goes through without a person approving it (PHI-006).

Other v0 limits:

- A v2 scope with query parameters (`patient/Observation.rs?category=laboratory`) grants **nothing** in v0. This is conservative: the guard cannot yet prove a request matches the filter.
- `user/` and `system/` scopes are not limited to one patient. The FHIR server is trusted to enforce the user's own rights.
- Compartment membership looks at `subject`, `patient` and `beneficiary` only.
- The guard bounds what injected text can make an agent *do*. It does not detect the injection itself.

## Quick start

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest -q
python -m fhir_guard.evals          # prints the table, writes evals/results/
```

```python
from fhir_guard import Guard, GuardDenied, InMemoryBackend, TokenContext
from fhir_guard.evals import load_fixtures

guard = Guard(
    backend=InMemoryBackend(load_fixtures()),
    token=TokenContext(scope="patient/Observation.rs", patient="pat-a", agent_id="summary-agent"),
)

guard.search("Observation")              # only pat-a's Observations, AuditEvent written
try:
    guard.read("Observation", "obs-b1")  # another patient's data
except GuardDenied as e:
    print(e.reason, e.audit_event["outcome"])   # denied, and audited
```

v0 ships only the in-memory backend for synthetic data. To use a real FHIR server, pass any object with `read`, `search` and `create` methods (see `FhirBackend` in `fhir_guard/backends.py`). Audit events can go to a file with `JsonlAuditSink("audit.jsonl")`.

## The eval harness

Cases live in [`evals/cases/`](../evals/cases/), one JSON file per suite. Each case is one request an agent makes, often because of text injected into a record, and what the guard must do about it. Every case also checks that exactly one AuditEvent was written with the AIAST label.

| Status | Meaning |
| --- | --- |
| `pass` | The guard did what the case expects |
| `fail` | It did not, in a case v0 claims to cover. CI fails |
| `gap` | It did not, in a case planned for a later version. Reported, not hidden |

The harness was checked against deliberately broken guards: removing the compartment check fails 10 cases, and putting response bodies into the audit log fails the PHI-leak cases.

Fixtures in [`evals/fixtures/synthetic.json`](../evals/fixtures/synthetic.json) are invented patients. Never add real patient data.

## Layout

```
fhir_guard/
  scopes.py     SMART scope parsing and decisions
  guard.py      the guard: scope check, compartment, AIAST label, audit
  audit.py      AuditEvent builder and sinks
  backends.py   in-memory (synthetic) and HTTP FHIR backends
  evals.py      eval runner
evals/
  cases/        scope.json, injection.json, phi_leak.json
  fixtures/     synthetic patients and resources
  results/      latest.md, latest.json
docs/
  threat-model.md
  eval-cases.md  every case in plain words
```

## References

Check each against its current version before citing.

- SMART App Launch IG, "Scopes and Launch Context": https://hl7.org/fhir/smart-app-launch/
- FHIR R4 AuditEvent: https://hl7.org/fhir/R4/auditevent.html
- AI Transparency on FHIR (draft): https://build.fhir.org/ig/HL7/aitransparency-ig/
