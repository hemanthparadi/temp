# GovConnect

GovConnect is a Django-based unified citizen service portal and interoperability hub. It demonstrates how separate government departments can keep ownership of their records while securely exchanging purpose-limited data with a citizen's explicit permission.

## Problem Statement

Government services often operate through disconnected departmental portals. Citizens repeatedly submit the same identity, address, and income documents, while officers manually verify information already held elsewhere. This fragmentation increases effort, slows decisions, and makes it difficult to see how personal information is used.

GovConnect provides a single sign-on portal, a service application workflow, authenticated federated APIs, and a citizen-visible consent audit trail. The department records in this demonstration are synthetic local data; the architecture does not connect to real government systems.

## Architecture

```mermaid
flowchart LR
    Citizen[Citizen browser / SSO session] --> Portal[GovConnect Django portal]
    Portal --> Workflow[Service workflow]
    Workflow --> Consent{Explicit consent}
    Consent -->|Granted| Gateway[DRF federated API]
    Consent -->|Not granted| Stop[No data exchange]
    Gateway --> Civil[Identity & Civil Registry]
    Gateway --> Tax[Tax & Revenue]
    Gateway --> Health[Healthcare]
    Gateway --> Welfare[Social Welfare]
    Gateway --> Audit[(Consent and hash audit log)]
    Gateway --> Workflow
    Workflow --> Apps[(Unified applications)]
    Officer[Department officer] --> Portal
```

The API simulator represents source-owned department data with `DepartmentRecord` rows. The authenticated endpoint is `POST /api/v1/federated/<dept_code>/<national_id>/`; it accepts `consent_granted`, a purpose, and the receiving department. It only returns the signed-in citizen's record and records a SHA-256 hash of the canonical JSON payload. The healthcare subsidy flow uses Civil Registry and Tax records and writes consent audit entries when the application is submitted. The demo exchange endpoint logs access separately from the application submission so the audit feed shows actual data fetches.

## Data Model / ER Schema

- `User` to `CitizenProfile`: one-to-one extension for national ID, contact details, KYC status, and optional officer department assignment. National ID is unique and indexed.
- `GovernmentDepartment` to `DepartmentRecord`: one department owns many typed JSON records; each citizen can have at most one row per department and record type. `verified_by` identifies the staff user who verified a record.
- `GovernmentDepartment` to `ServiceOffering`: department officers publish catalog services with a target department, description, active state, and selected source department codes.
- `CitizenProfile` to `ServiceApplication`: one citizen may submit many applications. Each application has a UUID reference, optional service offering, target department, submitted details, timestamps, and a constrained status choice.
- `CitizenProfile` to `InteroperabilityConsentLog`: append-oriented audit rows identify the source and requesting departments, purpose, decision, time, and SHA-256 digest of exchanged data. A database check constraint disallows a department sharing with itself.
- Department references on records, applications, and audit logs use `PROTECT` so referenced departmental history cannot be deleted accidentally. Citizen-owned records cascade with the profile; audit/application history protects its citizen reference.

Indexes support national-ID lookup, department/citizen records, application status queues, and time-ordered audit access. Uniqueness constraints prevent duplicate department records and department codes/slugs.

## Local Setup

Requires Python 3.10+ and pip.

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
# Windows PowerShell: Copy-Item .env.example .env
# macOS/Linux: cp .env.example .env
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_gov_data
python manage.py runserver
```

Visit `http://127.0.0.1:8000/`. In local `DEBUG=True`, use the Citizen demo or Officer demo sign-in buttons. The seeded demo password is `GovConnectDemo2026!`. Accounts and national IDs are synthetic; do not use them as real identity data. Run tests with `python manage.py test core.tests` and validate configuration with `python manage.py check`.

### Demo accounts

- Citizen: `demo_citizen` (full service dashboard and applications)
- Second citizen: `demo_citizen_two`
- Officer: `demo_officer` (Healthcare application queue)

All seeded demo accounts use `GovConnectDemo2026!`. Demo sign-in shortcuts are only rendered and accepted when `DEBUG=True`.

### Publish a service

Sign in as the department officer and choose **Create service**. Enter a name and description, select one or more active source departments, and publish. The service appears immediately in the citizen catalog. A citizen can review the selected sources, give consent, fetch the selected records through the federated API, add optional application details, and submit. New services are assigned to the signed-in officer's department; citizens cannot create or change service definitions.

## Deployment

### Render / Railway

1. Push the project to a GitHub repository and create a Python web service from it.
2. Set the build command to `bash build.sh`; the `Procfile` starts Gunicorn.
3. Configure `SECRET_KEY` with a strong random secret, `DEBUG=False`, and `ALLOWED_HOSTS` with the deployed hostname. Set `CSRF_TRUSTED_ORIGINS` to the full HTTPS origin, for example `https://govconnect.example.com`.
4. Attach PostgreSQL and set `DATABASE_URL` to the provider's PostgreSQL connection URL. If omitted, SQLite is used (suitable for local development, not recommended for ephemeral production instances).
5. Redeploy after setting environment variables. `build.sh` collects static files and applies migrations. It deliberately does not create demo accounts; provision production accounts through a controlled process. Run `python manage.py seed_gov_data` manually only in a local or isolated demo environment.

The project uses WhiteNoise for static assets and enables secure session/CSRF cookies and HTTPS proxy handling when `DEBUG=False`. Configure TLS and backups at the hosting provider. Do not deploy the example secret, keep debug mode off, and rotate demo passwords or remove demo users before public launch.

### PythonAnywhere

Create a virtualenv, install `requirements.txt`, set a WSGI entry point to `govconnect.wsgi.application`, configure environment variables, and run migrations plus `collectstatic --no-input`. A persistent database and static file configuration are required; SQLite is acceptable for a small demonstration, not concurrent production workloads.

## REST API

`POST /api/v1/federated/<dept_code>/<national_id>/`

Requires an authenticated Django session and CSRF token. Example JSON request:

```json
{
  "consent_granted": true,
  "requesting_department": "HEALTH",
  "purpose": "Healthcare Subsidy eligibility assessment"
}
```

The national ID must belong to the authenticated user. Missing consent, purpose, department, or source record is rejected; the API does not expose a cross-citizen lookup. Successful responses include department metadata, record type, JSON payload, and last-sync timestamp. Each department source returns only its allow-listed fields rather than the complete stored payload. Integrations should use TLS, service identity, explicit scopes, schema versioning, and stricter operational controls before production use.

## Viva & Presentation Talking Points

- DRF gives departments a consistent JSON contract while preserving departmental record ownership behind a gateway.
- A single authenticated session represents the SSO experience; citizens authenticate once to reach the connected portal.
- Explicit, purpose-specific consent is checked before any API response. Audit rows retain the decision, direction, timestamp, purpose, and SHA-256 digest without duplicating full payloads into the log.
- The service workflow composes verified Civil Registry and Tax records to evaluate a Healthcare request. If expected verified records are unavailable, it routes the request for officer review instead of fabricating data.
- UUID references, normalized foreign keys, indexes, unique constraints, and deletion policies support traceability and predictable queries.
- Staff access is limited to the assigned department queue; status-changing actions are authenticated POST requests protected by CSRF.
- The included data and endpoints are an educational simulator. A production federation additionally needs API-to-API authentication, consent revocation, retention rules, encryption/key management, signed requests, rate limits, monitoring, schema governance, and legal authorization.