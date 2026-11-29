# Approved Device Attendance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development to implement this plan task-by-task, with review gates.

**Goal:** Require an independently approved Android signing key alongside existing QR and location checks for attendance in opted-in organizations.
**Architecture:** Django owns registration approval, challenges and atomic attendance recording; Android Keystore owns private keys. Web and mobile managers share the same approval API. Policy remains default off.
**Tech Stack:** Django 5 / DRF / PostgreSQL, cryptography ECDSA P-256, React 19, React Native 0.81.5, Kotlin Android Keystore.
**Spec:** docs/superpowers/specs/2026-11-25-approved-device-attendance-design.md

## Global Constraints

- Correct worktree `/home/gilly/.codex/worktrees/9b35/Payroll`, branch `codex/payroll-mobile-refresh`; preserve earlier dirty changes. No commits, resets, pushes or production writes. Compare task changes against `/tmp/payroll-device-baseline` and pre-face baseline `/tmp/payroll-face-baseline`.
- All edits outside writable roots require exec_command require_escalated. No subagents from implementers. Controller dispatches reviews. No install on connected phone. Build only. Do not enable real enforcement or approve real employees.
- Both ADMIN and HR approve/reject/revoke within their organization; no self approval. Only ADMIN changes enforcement policy. Existing auth, billing and tenancy guards apply.
- No biometric code. Replace unfinished face feature locally, preserving pre-face attendance corrections. Production payroll migration history checked read-only: ends at 0013; no 0014. Only disposable test DB has face tables.
- One active key/employee/organization and one active employee/key/organization; P-256 public key SPKI DER encoded standard base64, SHA256withECDSA ASN.1 DER signature standard base64, fingerprint SHA256 of SPKI hex. No key export or JS software fallback.
- All challenges expire in 60 seconds, nonce secrets.token_urlsafe(32), server UTC. Maximum pending registrations 3/user/org; maximum created challenges 20/user/org per minute; validate bounded inputs and count inside locks.
- Preserve QR format and location rules: accuracy <= min(50m, site radius); age <=60s and future skew <=10s. Policy-off attendance works as before. Policy-on legacy direct submission is denied before idempotency shortcut.
- Signed retry can return original response even after expiry only when the same challenge was consumed, signature valid and current device still active; all other expired challenges fail. New signatures over same message permitted; no unsigned UUID lookup result.
- Use `/tmp/payroll-face-py312/bin/python`, PYTHONDONTWRITEBYTECODE=1, DEBUG=true, test SECRET_KEY, REDIS_URL=; SQLite test DB only or disposable PostgreSQL `/tmp/face_pg_settings.py`. Isolated container `payroll-face-task1-test`, no production DB.

## Stable API contracts

All paths relative `/api/`, authenticated and organization scoped. ISO8601 dates and UUID strings.

- `GET attendance/device-policy/` returns `{required, organization_id, employee_id, active_employees, approved_employees, missing_employees, independent_approver_available}`; `employee_id` is authenticated numeric User PK, not payroll human code. `PATCH {required:boolean,reason:string}` ADMIN only, enabling checks readiness and independent manager availability; disabling also audited.
- `GET attendance/devices/` returns paginated `{count,next,previous,results}`. Employees own registrations; managers tenant registrations. Optional `employee_id` numeric User PK. Each row `{id,employee_id,employee_name,label,fingerprint,status,created_at,reviewed_at,review_reason}`. No public key in responses.
- `POST attendance/device-registration-challenges/` body `{public_key,label}` -> `{id,message,expires_at}`. Public key validated before storage, label nonblank <=100. Message is server UTF8 string; clients sign it verbatim, never rebuild JSON. Registration challenge binds org/user/public key/label and purpose, records server-stored payload.
- `POST attendance/devices/` body `{challenge_id,signature}` -> registration row pending (201). Successful identical retry must return same registration after signature verification; no duplicate pending. Invalid signatures do not consume or create state. Reject already-active key/pending duplicate with actionable error.
- `POST attendance/devices/<uuid>/review/` `{decision:'approve'|'reject'|'revoke',reason,verified_in_person:boolean}` -> row. Approval requires verified_in_person true, reason <=500 nonempty, independent approver, target active eligible member. Revoke/reject require reason; state transitions explicit and no resurrection of revoked keys. Approval atomically revokes prior active keys and outstanding challenges; keeps pending replacements until review. Cross-employee active fingerprint cannot be approved.
- `POST attendance/device-challenges/` body existing attendance payload `{code,action,latitude,longitude,accuracy,measured_at,request_id,device_id}` -> `{id,message,expires_at}`. Requires currently active approved phone even with policy off; validates location/site now and at commit.
- `POST attendance/device-submit/` body `{challenge_id,signature}` -> existing `{action,site,recorded_at,time_zone}` attendance event (201). Verifies signed stored message and bindings then atomic consumed challenge and event. A request_id already used by a different challenge/event is a conflict, not a way to attach or retrieve another event.
- Permission errors 403; invalid inputs 400; state conflicts 409; rate limits 429. Clients render returned errors, no text-coupled branching. An absent policy endpoint (404) allows legacy flow only on older servers; backend enforcement still denies bypass on upgraded servers. Other failures do not assume policy off.

## Task 1: Django registration, approval and signed attendance

**Files:** create `backend/payroll/device_models.py`, `device_security.py`, `device_views.py`, `test_device_attendance.py`, migration `0014_device_attendance.py`; modify `models.py`, `attendance.py`, `core/urls.py`, requirements. Remove ONLY face feature source/imports/routes/settings/test/migration confirmed unpublished. Write `docs/approved-device-attendance-api.md` documenting actual stable response fields for clients.

**Interfaces:** produces all API contracts above. Reuse AttendanceScanSerializer, verify_location, record_attendance, organization_for, BillingAccessPermission. Change legacy AttendanceView.post to reject if required before retry shortcut. Use cryptography maintained library already in environment; runtime requirements must include it after face cleanup.

- [ ] Write failing API tests first: registration challenge -> sign with actual cryptography-generated P-256 key -> pending; unsigned/wrong-key cannot register; ADMIN/HR approve other user only; normal employee/other tenant cannot approve. Use real signatures, not mock verifier.
```python
private = ec.generate_private_key(ec.SECP256R1())
challenge = client.post('/api/attendance/device-registration-challenges/', {'public_key': key_b64, 'label':'Test phone'}, format='json')
signature = base64.b64encode(private.sign(challenge.data['message'].encode(), ec.ECDSA(hashes.SHA256()))).decode()
response = client.post('/api/attendance/devices/', {'challenge_id':challenge.data['id'],'signature':signature}, format='json')
self.assertEqual(response.status_code, 201)
self.assertEqual(response.data['status'], 'pending')
```
- [ ] Run new tests red, record intended 404 failure. Add minimal lifecycle models/services/views and migration. Keep units separate: crypto validation/signing messages, lifecycle/policy and HTTP serialization. Lock organization then user then relevant device/challenge consistently; avoid global org lock if narrower lock order proves safe. Never external I/O inside transactions.
- [ ] Extend real-key API tests: policy-off compatibility, required legacy rejection even reused request UUID, policy readiness, key/fingerprint uniqueness, revocation/replacement, expiry, purpose/user/org/device/payload binding, signature parsing/size/key-curve rejection, invalid inputs no state writes, pending/challenge limits, inactive employee, stale QR/GPS, exact signed retries, conflicting request UUIDs, no-key leak, billing guards.
- [ ] Confirm only disposable DB applied face migration; use new fresh test DB after removing unpublished migration. Check local sqlite migration metadata read-only, production proof already controller supplied.
- [ ] Run SQLite all payroll/users tests then PostgreSQL concurrency tests: concurrent proof reuse produces one event; racing replacement/revocation cannot commit after revoked approval; competing approvals leave one active device. Django migration check must find no drift.
- [ ] Write actual API document for next tasks. Self-review and report exact commands/counts/failures, files changed, test evidence, remaining concerns. No commits. Task reviewed by controller before next implementer.

## Task 2: Android Keystore, registration and signed scan flow

**Files:** create Kotlin `AttendanceDeviceModule.kt`, `AttendanceDevicePackage.kt`; modify MainApplication.kt. Create `mobile/app/src/deviceAttendance.mjs`, `DeviceRegistration.jsx`, `DeviceApprovals.jsx`, `device-attendance.test.mjs`; modify Attendance.jsx, App.jsx, Management.jsx only narrow integration. Keep employee/date tests intact.

**Interfaces:** consume Task1 API doc and stable contracts. NativeModules.AttendanceDevice exposes `getKey(scope): Promise<{public_key,fingerprint,hardware_backed}>`, `sign(scope,message):Promise<string>`. Scope `${organization_id}:${employee_id}` from policy response; alias SHA256 of scope prefixed payroll-attendance-v1. Calls off main thread on one serialized executor. `getKey` reuses existing key, new EC secp256r1 key if absent. `sign` must not create missing keys. SPKI base64 NO_WRAP, signature DER base64 NO_WRAP. Validate scope/message size, no arbitrary alias input, only versioned payroll registration/attendance messages. No private-key export method, no biometric requirement. Keystore reference: https://developer.android.com/privacy-and-security/keystore.

- [ ] Add red orchestration tests using existing node:test harness: signed registration sequence, policy off uses legacy, required no approved phone blocks, signed body uses server message verbatim, retries preserve same challenge, expired challenges require new scan, cancellation/account/org change cannot sign/submit late; native mock only at OS boundary. Demonstrate intended fail before implementation.
- [ ] Implement native module following official API: AndroidKeyStore KeyPairGenerator, KeyGenParameterSpec PURPOSE_SIGN, ECGenParameterSpec secp256r1, DIGEST_SHA256, Signature SHA256withECDSA. Add to MainApplication package list. No new library needed. Report hardware using KeyInfo only as local informational value, never server attestation claim. Module initialization must be inert on iOS.
- [ ] Implement registration UI in attendance: show current device fingerprint even before submission, label, request action, pending/rejected/revoked reasons and refresh. Select current phone by key fingerprint, never first approved phone belonging to another phone; manager listing contains own and others, filter correctly. Never rotate/delete working key for a retry. Explain reinstall/lost key requires replacement approval.
- [ ] Integrate fresh QR/location into signed challenge+submit and policy-off legacy behavior. Policy API 404 only allows old-server legacy flow, other errors fail closed. Always refetch authoritative policy before scan submission. Cancellation guard needed across each awaited step and component cleanup; after dispatched write explain possible recorded result and refresh rather than promise cancellation. Stable signed retry state preserves idempotency; account/org switch clears it.
- [ ] Add manager approvals section to employee management (ADMIN/HR) and policy UI ADMIN only, using scope from API. One read-only row per registration, verified-in-person checkbox/toggle, reason and explicit replacement confirmation via Alert. Preserve existing validation/date selectors. If adding imports breaks renderer harness, update narrow test mocks faithfully.
- [ ] Run all mobile tests; compile native ARM64 release with existing Gradle setup. Validate APK manifest and native module inclusion. Do not install or launch app on connected phone; no biometric enrollment. Report actual supported/unsupported platform behavior.

## Task 3: Web manager approval and policy controls

**Files:** create `frontend/src/components/AttendanceDevices.jsx` with optional extracted plain logic module/test; modify `frontend/src/Employees.jsx` narrow integration (page wrapper delegates there). Use existing API axios instance and app permissions. No visual redesign or 12ui needed: reuse existing Tailwind form/table patterns.

**Interfaces:** consume Task1 API documentation. Both ADMIN and HR can list/approve/reject/revoke; render controls based on actual current profile endpoint (inspect existing patterns) and backend remains authoritative. Only ADMIN sees policy mutation controls, readiness counts visible to managers. Do not require being on an employee's edit form to see pending manager registrations; tenant-wide panel at employee page is acceptable.

- [ ] Add meaningful behavioral tests for manager review validation and errors using real components where feasible; do not add framework/config text tests. Reason and in-person verification mandatory to approve; show existing active device replacement confirmation before request.
- [ ] Implement pagination for pending/active registrations, employee/phone/time/fingerprint/status/reason and approval/rejection/revocation feedback. Avoid fetching all employee pages just to map names, API supplies employee_name. Current organization supplied by existing API interceptor; discard late results after unmount or tenant switch and refresh authoritative state.
- [ ] Show default-off enforcement policy, readiness counts, enable/disable confirmation and reason. On server error preserve input and expose field messages. Never locally enable if request fails.
- [ ] Run tests and npm run build frontend. Keep generated dist changes task scoped, preserve prior branding; no deployment. Report.

## Task 4: Integration, review and operational proof

**Files:** docs/approved-device-attendance.md operational guide; source fixes only via relevant implementer during review. This task is controller-led validation, not a new feature.

- [ ] Fresh full Django payroll/users suite plus PostgreSQL lifecycle/concurrency. Django check, migration drift and git diff --check. Confirm old face routes removed and no worker included in build/deployment configuration.
- [ ] Run mobile tests, web tests/build and final APK package/signature proof if last source change affects them. APK output android/app/build/outputs/apk/release/app-release.apk. Copy to stable documented release path within worktree if build tooling overwrites it later.
- [ ] Run local end-to-end using actual generated signing key and temporary PostgreSQL records: register, independent approval, enable only test org, legacy bypass denied, signed check in/out succeeds, key replacement revokes old signer. Never production employee records. Label software-key server integration separately from Android Keystore device proof.
- [ ] Document onboarding, readiness, lost phone/replacement, two-manager requirement, limitations (phone lending/GPS spoofing), default-off deployment order, rollback by policy off, and need for explicit phone-install approval. No automated attendance enforcement enabled.
- [ ] Independent final whole-change reviewer (most capable model) reviews task diffs against baseline, spec and integration evidence; fixes routed to implementers, scoped re-review. Keep review reports in ledger. Do not rerun identical passing checks unless code changed.
- [ ] Final response reports concrete implemented outcome, test evidence, APK link and production/device status. Preserve worktree and review artifacts; do not delete valuable uncommitted changes.
