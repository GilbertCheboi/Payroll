# Self-hosted face verification for Payroll attendance

Status: proposed design for review; implementation and production enforcement have not started.

## Objective and authorised direction

After a payroll worksite QR scan, open the front camera and verify the person against the logged-in employee's HR-approved face enrolment. Keep biometric processing on our infrastructure. Preserve organisation isolation, billing and role permissions, current QR validation, location accuracy/freshness checks, and attendance idempotency.

This is one-to-one verification of a claimed employee identity, not a search across the employee directory. Face verification must not infer demographic traits, emotions, productivity or misconduct.

The user selected self-hosting. The following operational rules and technical details are proposed for approval.

## Existing state

- Active implementation worktree: `/home/gilly/.codex/worktrees/9b35/Payroll`, branch `codex/payroll-mobile-refresh`.
- Live server: `ssh agrieldo-work`, Payroll stack `/home/work/Documents/Accounting/images`.
- Android currently scans QR, gets precise GPS and submits directly to `/api/attendance/`.
- Camera Kit already supports front-camera still capture. Continuous video capture is not established in the existing camera integration.
- No face enrolment, biometric template storage or face-verification endpoints currently exist.
- Server inspection: 12 logical CPUs, approximately 7 GB total RAM, 2 GB available RAM, 17 GB free disk; no GPU confirmed. These are a snapshot, not capacity guarantees.
- A working calendar-selector APK and employee-form feedback fix exist locally but are not yet installed. Preserve the user's earlier instruction to keep the current phone session until they are ready for an update.

## Employee flow

1. Employee chooses check-in or check-out and scans the worksite QR.
2. Server validates the active organisation, worksite and account, then creates an expiring verification session bound to employee, organisation, site and attendance action.
3. App opens the front camera with clear framing instructions. Capture a bounded sequence of fresh images for face quality, identity comparison and anti-spoofing evaluation. Provide a visible Cancel action; do not accept gallery uploads in the normal mobile flow.
4. If a randomized movement challenge is used, the server assigns it and checks the image sequence. Such a challenge supplements anti-spoofing; it is not sufficient proof of liveness by itself.
5. Server compares only against this employee's active approved template and returns a short-lived verification proof after all required checks pass.
6. App obtains fresh GPS after face verification, then sends attendance plus the proof. This avoids expiring the existing 60-second GPS allowance while face processing runs.
7. Server atomically verifies/consumes the proof with the attendance write. A proof cannot be reused for another employee, organisation, site, action or attendance event.
8. Show attendance confirmation only after the server creates or confirms the idempotent attendance event.

Cancel, poor image quality, multiple faces, mismatch, suspected spoofing, expiry, or verification-service failure must create no attendance event. Let the employee retry or request supervisor assistance. A failed verification must not automatically become an absence or misconduct finding.

## Supervised enrolment

- ADMIN or HR initiates enrolment for an employee within the active organisation after checking their identity in person.
- Employee captures reference images with the front camera; no unattended self-replacement of an approved reference.
- Enrolment records include organisation, employee, template/model version, approving actor, approval timestamp and revocation state.
- Enrolment and replacement require an independent approving actor; an employee cannot approve their own reference, including HR/admin accounts.
- Replacement revokes previous enrolment and outstanding proofs. Record the reason and actor in the audit trail.
- If independent approval is unavailable, an organisation administrator must arrange a second authorised enrolment approver before face enforcement is enabled for that account.
- Do not expose reference images or templates through ordinary employee serializers or public media URLs.

## Architecture

Use a separate private CPU inference service, called only by the Django backend. It receives only the bounded image sequence and the relevant employee template, not database credentials or the employee directory. Keep the service off the public proxy network and authenticate backend-to-service requests.

Django owns authentication, permissions, session state, encrypted templates, rate limits, proof consumption, audit metadata and attendance writes. The inference service owns face detection/alignment, quality checks, one-to-one comparison and anti-spoofing evaluation. It cannot mark attendance.

Bound request body/image dimensions, concurrent inference and processing time. Reject malformed images, missing faces and multiple faces with clear errors. Use a maximum of one inference worker initially and measure actual RAM/latency before choosing final deployment limits. Do not allow verification load to exhaust the payroll API.

## Candidate models and evidence gate

- Candidate detector/matcher: OpenCV YuNet and SFace, with pinned model versions and verified checksums. OpenCV's SFace model directory publishes an Apache 2.0 licence. Preserve model and code licences and review the selected weights' provenance before rollout.
- Candidate presentation-attack detector: MiniFASNet from Silent-Face-Anti-Spoofing. Its repository uses Apache 2.0; its documentation explicitly notes camera/scene-dependent robustness. Verify selected weight licensing and preprocessing against the original implementation.
- These are evaluation candidates, not a claim of certified liveness or proven resistance to deepfakes, injected camera streams or every replay attack.
- Camera-only movement checks cannot substitute for evaluated presentation-attack detection.
- Do not invent a universal face-match or liveness threshold. Establish thresholds on a consented pilot, measuring genuine acceptance/rejection, impostor acceptance and spoof acceptance on the intended phone models and lighting conditions.
- If evidence is inadequate, retain supervisor review and do not enable unattended biometric approval. Face processing remains an evaluation feature until the deployment owner accepts the recorded results and residual risks.

## Data protection and lifecycle

- Use HTTPS for mobile traffic and a private authenticated service connection for inference.
- Encrypt stored templates with an application-specific environment-injected key. Treat templates as sensitive biometric data, not anonymous hashes.
- Process capture frames transiently and remove temporary captures on success, rejection and timeout. Add bounded cleanup for abandoned/crashed processing. Do not retain raw attendance photos by default.
- Do not log images, face templates, verification secrets or access tokens. Audit actor, organisation, enrolment version, event/proof identifiers, model version, outcome and timestamps.
- Record the approved processing basis and employee notice before real enrolment. Provide an accessible supervisor-assisted alternative.
- Support enrolment revocation and deletion, including documented handling of encrypted backups; do not promise deletion from existing backups without verifying their retention policy.
- Restrict model downloads to deployment/build time; no third-party biometric processing or runtime photo uploads.

## Enforcement and exceptions

- Add an organisation-level feature flag, disabled for existing organisations on migration.
- When enabled, enforce proofs in the backend attendance endpoint so a modified/older app cannot bypass the front-camera step by sending a direct POST.
- Existing clients receive a clear update-required response when the organisation requires verification.
- Keep existing attendance operational while models and enrolment are evaluated. Enable enforcement only after the supported app is distributed, employees have approved enrolments or an exception route, and the pilot gate passes.
- Supervisor exceptions must be explicit, independently approved and audited with employee, site, action, time and reason. No silent biometric bypass and no automatic attendance on inference failure.
- Rollback disables biometric enforcement through the feature flag without deleting attendance history or widening geofences. Revoke outstanding sessions/proofs when rolling back.

## Proposed API responsibilities

- Enrolment create/review/revoke operations: organisation-scoped ADMIN/HR with independent approval.
- Attendance verification-session create: authenticated employee, valid QR/site/action, throttled.
- Session capture verification: employee/session scoped, bounded multipart images, expiring session, no reusable success supplied by the client.
- Attendance POST: current payload plus verification proof when required; proof binding and consumption checked inside the attendance transaction.
- Exception request/review: explicit audited workflow; no self-approval.

Final route names and schema will be specified in the implementation plan after this design is approved. Routes must reuse the application's existing organisation-selection and permission mechanisms.

## Validation and rollout proof

1. Backend tests for tenancy, enrolment permissions/replacement, proof expiry/replay, action/site/user binding, idempotent retries and atomic attendance/proof writes.
2. Tests proving that inference errors, invalid captures and failed comparisons never create attendance records.
3. Mobile tests for QR-to-front-camera transition, Cancel, retry, permission denial, GPS acquisition after verification, and clear feedback.
4. Real inference tests with consented fixtures and separately reported pilot results; mocked successes do not prove recognition or liveness.
5. Android native build plus connected-phone checks when the user is ready to replace the existing installation.
6. Server capacity measurements and reversible deployment with existing data backed up. Report local, device, pilot and production results separately.

## Sources consulted

- https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface
- https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/blob/master/README_EN.md
- https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/blob/master/LICENSE
- https://pages.nist.gov/800-63-4/sp800-63a/ial-general/
- https://www.odpc.go.ke/wp-content/uploads/2025/11/ODPC-%E2%80%93-Guidance-Note-on-Biometric-Data.pdf
