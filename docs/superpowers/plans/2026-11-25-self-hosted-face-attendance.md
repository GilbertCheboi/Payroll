# Self-hosted Face Attendance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development to implement this plan task-by-task, with a scoped independent review after each task and final review. Steps use checkbox syntax for tracking.

**Goal:** Add supervised face enrolment and QR-to-front-camera attendance verification, retaining existing GPS checks and requiring server-verified, single-use face proofs when enabled.

**Architecture:** Django owns encrypted templates, permissions, expiring sessions/proofs and transactional attendance. A private CPU inference service performs YuNet/SFace matching, image quality checks and MiniFASNet presentation-attack evaluation. Android captures bounded image sequences after a QR scan and obtains GPS only after verification.

**Tech Stack:** Django/DRF, PostgreSQL-compatible additive migrations, cryptography Fernet authenticated encryption, Python OpenCV CPU inference, a private HTTP worker, React Native/Camera Kit, Docker Compose.

**Spec:** `docs/superpowers/specs/2026-11-25-self-hosted-face-attendance-design.md`

## Global constraints

- Work in `/home/gilly/.codex/worktrees/9b35/Payroll`, never the older main checkout. Preserve all pre-existing uncommitted changes and data.
- Enforcement defaults off for existing organisations. Neither deploy nor enable production enforcement during implementation. A recorded pilot and explicit rollout approval are required.
- Keep model/data processing self-hosted. No biometric frames/templates in public media, application logs or ordinary employee serializers.
- Existing billing/organisation/role checks, QR validity, precise/fresh GPS and idempotent attendance retries remain binding.
- Independent approver means an actor other than the enrolled employee or exception subject. No self-enrolment approval, including ADMIN/HR subjects.
- Failures and cancellations never create attendance. Provide audited supervisor exceptions; do not infer absence or misconduct from failure.
- Distinguish mock protocol tests, actual inference, connected-phone proof and production results. Do not represent head movement alone as proven liveness.
- Do not install over the user's open phone session until the user authorises installation.
- Do not commit mixed existing changes. Snapshot the task's baseline for review and leave changes reviewable in this authorised worktree.

## Task 1: Django enrolment, policy, proof and exception lifecycle

**Files:** create `backend/payroll/face_models.py`, `face_verification.py`, `face_views.py`, `test_face_attendance.py`, migration `0014_face_attendance.py`; modify `models.py`, `attendance.py`, `core/urls.py`, `core/settings.py`, `requirements.txt`.

**Interfaces:**
- `GET /api/attendance/face-policy/` -> `{required, enrolment_status, evaluation_enabled}`.
- `POST /api/attendance/face-sessions/` with `{code, action}` -> `{id, expires_at, challenge:{steps:[...]}}`; authorised employee session bound to organisation/site/action and active enrolment.
- `POST /api/face-sessions/<uuid>/verify/`, multipart repeated `frames` image files -> `{proof, expires_at}` for attendance; `proof` is random, stored only as a digest, bound to one verified session and one attendance event.
- `GET/POST /api/face-enrolments/`, POST `{employee_id, notice_acknowledged:true}`. Only org ADMIN/HR. Subject must belong to org and have payroll profile.
- `POST /api/face-enrolments/<id>/capture-session/` -> same session shape; capture actor must be authorised and different from subject.
- Verify enrolment session via the same multipart endpoint -> `{enrolment_id, status:'pending'}`. Enrolment templates are encrypted before persistence.
- `POST /api/face-enrolments/<id>/approve/` and `/revoke/` with `{reason}`. Reject self-approval and invalidate prior enrolments/proofs on replacement.
- `GET/POST /api/attendance/exceptions/` with `{code, action, reason, request_id}` and `POST .../<id>/review/` with `{decision:'approve'|'reject', reason}`. The subject cannot approve their own exception; approval creates an audited current-time attendance event exactly once.
- `AttendanceScanSerializer.face_proof` optional while policy off; required, validated/consumed atomically while policy on. Existing successful attendance request_id retries remain idempotent.
- `GET/PATCH /api/attendance/face-policy/`: ADMIN-only policy changes; enabling requires environment pilot approval plus worker/key configuration and active enrolment/exception availability. Record policy changes.
- Private worker contract `POST /enrol` `{frames:[base64...],challenge:{steps:[...]}}` -> `{template:[floats],model_version,quality_ok,liveness_ok,challenge_ok}`; `POST /verify` adds `{template,model_version}` -> `{match,quality_ok,liveness_ok,challenge_ok,model_version}`. Authenticate with environment-injected Bearer key, timeout <=20s, <=6 frames, <=12 MB total, no client control over worker URL.
- Settings: `FACE_SERVICE_URL`, `FACE_SERVICE_TOKEN`, `FACE_TEMPLATE_KEY` (Fernet), `FACE_EVALUATION_ENABLED` false, `FACE_PILOT_APPROVED` false. Feature is unavailable when required configuration is missing; never manufacture successful inference.

- [ ] Write failing lifecycle tests for tenant scope, permissions/self-approval, encrypted templates, verified worker result requirements, service failure, session expiry/replay, binding, replacement/revocation and supervisor exceptions.
- [ ] Run tests with an isolated test database. Example: `SECRET_KEY=face-test DEBUG=true DATABASE_URL=sqlite:////tmp/payroll-face-dev.sqlite3 REDIS_URL= uv run --with-requirements backend/requirements.txt python backend/manage.py test payroll.test_face_attendance`.
- [ ] Implement additive models/migration and the routes/contracts above. Lock enrolment/proof records and the employee row consistently; consume proofs in the same transaction as attendance. Do not migrate a valuable existing database.
- [ ] Re-run face and existing attendance tests and `makemigrations --check --dry-run`; verify policy-off legacy attendance and billing tests.
- [ ] Independent task review; fix/re-review findings before proceeding.

## Task 2: Private self-hosted inference worker and deployable opt-in Compose

**Files:** create `face-service/app.py`, `engine.py`, `models.py`, `requirements.txt`, `Dockerfile`, `tests/test_service.py`, `tests/test_engine.py`, `download_models.py`, `README.md`; create `docker-compose.face.yml`; update backend environment example documentation only (never commit credentials).

**Interfaces:** implement the Task 1 `/enrol` and `/verify` JSON/Bearer contracts. Validate frame count, decoded size/dimensions, one face, sharpness/illumination, model-version consistency and finite normalized embeddings. Return explicit failure for model absence, poor frames, failed challenge or failed PAD; do not return placeholders marked successful.

- [ ] Add failing worker tests for missing/wrong auth, malformed/oversized images, multiple faces, missing models, worker saturation and non-finite/wrong-sized templates. Use adapters/fixtures for deterministic tests and label mocked tests accurately.
- [ ] Implement YuNet detection/alignment and SFace embeddings/cosine comparison. Use the official model implementation/preprocessing; pin hashes/URLs/licences in a manifest. Avoid blanket downloads of repositories or GPU runtimes.
- [ ] Implement MiniFASNet preprocessing/inference using the upstream architecture and checkpoint shape. Retain its licence. Reject absent/unconfigured PAD or match thresholds: no permissive production defaults.
- [ ] Validate a server-issued three-step challenge (`centre`, `left` or `right`, `centre`) against a multi-frame sequence using observed geometry, not client-supplied booleans. Document the limited attack coverage of RGB challenge/PAD.
- [ ] Set one process and one bounded inference slot with timeouts. Make authenticated health/readiness distinguish process health from models/calibration readiness.
- [ ] Provide opt-in Compose service with a private internal network shared only with Django, no published port and no membership in `shared_proxy_network`. CPU/memory/request limits protect payroll.
- [ ] Run worker tests; download pinned evaluation models if available; run an actual no-face/rejection smoke test. Report that no consented employee pilot or security certification was performed.
- [ ] Independent task review and fixes.

## Task 3: Android front-camera capture, enrolment and exceptions

**Files:** create `mobile/app/src/FaceCapture.jsx`, `faceAttendance.mjs`, `FaceEnrollment.jsx`, `AttendanceExceptions.jsx`, and focused tests; modify `Attendance.jsx` and `Management.jsx` with scoped integration.

- [ ] Add failing tests: required policy leads QR -> server session -> front camera; Cancel never posts; failed verification never posts; successful proof precedes fresh GPS and a single attendance submit; policy-off legacy flow stays working; old-server compatibility cannot bypass server-side policy.
- [ ] Implement front-camera-only bounded capture for each assigned challenge step. Use Camera Kit capture APIs. Send multipart images and session ID, never a client-side `face_verified` boolean. Explain capture/processing progress, cancellation and retry. Avoid persisting frames beyond the current operation and clean temporary captures through a supported file API if necessary.
- [ ] Enrolment UI appears on selected employees for ADMIN/HR, with notice acknowledgement, live capture, pending status and explicit independent approval/revocation. Do not expose templates or approval of one's own identity.
- [ ] Add employee exception request and manager review views with reasons and self-approval blocked server-side. Display rejection/retry without marking absence.
- [ ] Wire attendance proof to submission and preserve request_id retry. Refresh GPS after proof. Prevent double scans/submissions and stale camera/session callbacks after Cancel/navigation.
- [ ] Run `npm test --prefix mobile/app`; build ARM64 release APK, verify native package/prod API, and leave it uninstalled until authorised.
- [ ] Independent task review and fixes.

## Task 4: Integration, rollout documentation and final review

**Files:** create `docs/verification/self-hosted-face-attendance.md`; update plan ledger and setup README.

- [ ] Run full applicable backend suite in disposable DB and mobile suite; check migrations and Compose merged configuration with dummy secrets, without starting production services or printing real secrets.
- [ ] Verify backend/private worker protocol using actual worker process and explicit not-ready responses when models/thresholds are unavailable. Never equate mocked matches to biometric proof.
- [ ] Record model manifests/licences, calibration/PAD acceptance gates, encrypted backup/deletion policy, notice/enrolment process, supervisor alternative, opt-in enablement steps and rollback.
- [ ] Final independent review of this task's actual changes, fix material issues, and re-review.
- [ ] Report tested local/build outcomes and remaining consented pilot/device/production gates accurately. Do not deploy enforcement or collect real employee faces in this implementation turn.

## Execution ledger

- Design approved by the user on 2026-11-25.
- Ruling: use the existing isolated refresh worktree and preserve its uncommitted mobile/web/backend changes; a fresh checkout would omit required current fixes.
- Ruling: execute tasks continuously using subagent-driven development; the user has approved implementation and no additional general permission is required for local reversible code/tests.
- Ruling: production rollout and biometric enforcement remain separate explicit gates under the approved spec.

### Pre-flight interface review

| Tasks | Producer and consumer | Check |
|---|---|---|
| 1 / 2 | Django private worker client -> `/health`, `/enrol`, `/verify` | Authenticated health must report `ready`; templates are exactly 128 finite floats; quality, challenge and PAD must all pass. |
| 1 / 3 | Session JSON, multipart frames, policy and one-use proof | Three ordered challenge steps, at most six images; session actor/target is distinct for HR capture; mobile requests fresh GPS after proof. |
| 2 / 3 | Camera frames -> challenge/quality/PAD pipeline | Camera Kit supports still capture, so use bounded images rather than claiming unsupported video capture; raw images stay temporary. |
| 1 / 4 | Migration and lifecycle -> integration tests/rollout | Disposable database and policy-off compatibility; production migrations/flags are excluded from implementation. |
| 2 / 4 | Pinned CPU models -> worker readiness/evaluation | Missing models or calibration means not-ready, never a manufactured pass; mocked protocol tests are reported separately. |
| 3 / 4 | Native integration/APK -> device proof | Build APK; defer replacing the phone app until authorised. |
| 1 | Lifecycle steps and tests | Additive schema, strict worker outcomes, proofs and exceptions all have corresponding test requirements. |
| 2 | Inference implementation and tests | Runtime saturation/missing model tests precede real inference smoke; no employee pilot claim. |
| 3 | Mobile captures and screens | Cancellation must release capture files and never send attendance; enrolment/exception roles also enforced server-side. |
| 4 | Final review and rollout | Actual performance/pilot results cannot be replaced by mocked scores or a green unit suite. |
