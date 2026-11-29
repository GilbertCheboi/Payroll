# Approved phone registration for attendance

Date: 2026-11-25
Status: Proposed design following approval of ADMIN and HR phone approval.

## Scope and existing system

Use the current worktree `/home/gilly/.codex/worktrees/9b35/Payroll`, preserving existing branding, employee validation, date picker, payroll and billing changes. Django already validates organization-scoped work-site QR codes, fresh location, accuracy and geofence distance. React Native already scans the QR and obtains location. Extend these flows with cryptographic device registration; no face or fingerprint processing.

The previous unfinished face feature is superseded. Remove only its identifiable source additions and integration changes, using the pre-face snapshots in `/tmp/payroll-face-baseline` for comparison. Preserve all earlier attendance improvements. Confirm migration 0014 was never applied to any valuable database before removing that migration; if it was applied, use a forward compatibility migration instead. Do not alter production databases during this design phase.

## Approach and alternatives

Recommended: an Android Keystore key approved by a manager, then challenge signatures for attendance. This makes a copied password or copied app storage insufficient on a second normal phone. A saved device identifier alone is simpler but easily copied. Requiring manager approval for every attendance event adds operational work and is reserved for the existing manual attendance process where available, rather than the normal flow.

Keep the current printable QR format and location rules in this change. Automatic rotating QR display is a separate enhancement requiring a site display; manual QR rotation already exists.

## Registration and approval

An authenticated employee opens My attendance phone. Android creates an ECDSA P-256 key in Android Keystore; the private key stays on the phone. Prefer hardware backing where available, but report its availability honestly and do not claim remotely verified hardware protection without attestation. No IMEI, serial number, advertising identifier or biometric data is collected.

The server issues a short-lived registration challenge. The phone submits the public key, a user-readable phone label and signature over the registration challenge bound to the authenticated user and organization. The server validates the key and proof of possession and creates a pending registration. Limit pending requests and challenge creation per user to prevent unbounded storage and request spam.

ADMIN or HR in the same organization sees the employee, phone label, request time and a short key fingerprint. During an in-person check, the manager compares that fingerprint with the employee phone and approves or rejects with a reason. Managers cannot approve their own phone; another ADMIN or HR must approve. If no second manager exists, appoint a second authorized approver through the existing organization administration process before enabling enforcement.

One active phone key per employee per organization. One key cannot be active for different employees in the same organization. Pending replacement does not revoke the working phone. Approval atomically revokes the prior active key and its outstanding challenges; rejection leaves the current phone active. ADMIN or HR can revoke a phone immediately, with a reason. Approval and revocation record actor, target, time, reason and key fingerprint. No secret key or raw signature is written to logs.

## Attendance protocol

1. Employee scans the existing site QR.
2. App obtains fresh location and rejects locations reported as mocked, as today.
3. App requests an attendance challenge with action, QR, location fields, request UUID and approved device ID.
4. Server validates tenant membership, active phone approval, site and location, then issues a random 256-bit nonce with a 60-second expiry. It stores the exact attendance payload under a challenge UUID and returns a canonical signing message containing protocol version, purpose, challenge UUID, nonce, employee ID, organization ID, device ID and a digest of that stored payload.
5. Phone signs the returned message using its Keystore private key.
6. App submits challenge UUID and signature. Server reloads the stored payload, verifies the signature, rechecks current approval, QR validity and location freshness, then consumes the challenge and records attendance in the same transaction. Never trust a replacement payload at final submission.

Use a new endpoint for signed attendance submission while retaining the existing endpoint for organizations whose device policy is off. Once policy is on, direct submissions to the old endpoint without device verification are rejected on the server. UI checks alone never enforce this rule.

Concurrent submissions produce one event. A genuine retry after a lost response can return the same committed result only after proving possession of the same signing key and matching the original challenge and payload; knowledge of a request UUID alone does not authorize a retry. Cross-user, cross-organization, altered-payload, expired, revoked-key and replayed challenges fail. Revalidate approval under consistent locks during replacement, revocation and final attendance submission.

## Mobile and web experience

Android: My attendance phone shows Not registered, Awaiting approval, Approved, Rejected or Revoked, with request/replacement actions and clear reasons. Check-in/out explains when registration or approval is required. Cancellation and navigation cannot submit a late attendance event. Network failures preserve safe retry state; expired challenges require a fresh location and challenge.

ADMIN and HR can manage pending and approved phones from employee management on both web and Android, using existing tenant and role controls. A replacement approval clearly identifies the phone being revoked. The approval screen requires a reason and confirmation that the employee and fingerprint were checked in person.

This release supports Android attendance signing. Unsupported platforms show an actionable message when enforcement is on, without silently falling back to insecure attendance. Account login, payroll access and other authorized work remain available without an approved attendance phone, subject to existing permissions and billing controls.

## Rollout and exceptions

Device enforcement is an organization policy, default off. Only ADMIN can enable or disable enforcement; both ADMIN and HR approve or revoke phones. Before enabling, show readiness counts and require all active attendance employees to have approved phones plus an independent approver for managers who use attendance. Keep check-out available under the same explicit policy; do not strand a pilot with an unnoticed enforcement change.

Deploy a compatible backend and updated app before enabling enforcement. Complete supervised registrations first. Old app versions receive an explicit update/registration error once policy is enabled. Lost phones and technical failures go to a supervisor for the organization's established manual attendance procedure; no automatic absence, misconduct conclusion or hidden location bypass. A new supervisor attendance exception subsystem is outside this change.

Do not install over the connected phone's current app until the user's earlier keep-form-open restriction is explicitly lifted. Build an APK and report its path. Do not enable production enforcement or approve real employee phones automatically.

## Security boundaries and limitations

Device signatures reduce password sharing but do not prove who is holding the approved phone. They cannot eliminate phone lending, rooted-device attacks, relay cooperation or sophisticated GPS spoofing. Android's mocked-location flag is a useful client signal, not independent server proof of physical presence. Location collection is limited to attendance actions. Store keys, device state and approval audit only; retain attendance location according to the existing organization policy. Deleting or reinstalling app storage can lose access to the original key and require reapproval.

Use TLS and existing authentication, tenancy and billing guards. Explicitly validate P-256 public keys, signature formats and bounded input sizes with maintained cryptographic libraries. Keystore operations use a narrowly scoped native Android module compatible with React Native 0.81; no private key export or JS key fallback. Do not add biometric prompts in this scope.

## Verification and completion

Backend tests must cover policy off compatibility, manager tenant/role boundaries, self approval denial, registration possession checks, replacements and revocation, old endpoint bypass, signature and payload tampering, all challenge bindings, expiry, duplicate requests and atomic concurrent replay on PostgreSQL. Mobile tests cover registration state, blocked attendance, cancellation, organization/account changes and safe retries. Web checks cover manager approval controls and errors.

Build the Android release and validate package/signature. Test the native key create/sign flow on an isolated test harness or device only when installing/running it is permitted; label mocked tests separately. Perform local integration with a real generated key and the Django endpoints, no production attendance writes. Keep deployment, device installation and local build results distinct in the final report.
