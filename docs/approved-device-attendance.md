# Approved phones for attendance

This feature adds manager-approved Android phone keys to existing work-site QR and location checks. Enforcement is off by default. It does not identify the person holding a phone.

## Deployment order

1. Back up the existing database and deploy the compatible backend and additive device migration.
2. Distribute the updated Android app. Keep enforcement off while staff register phones.
3. Have ADMIN or HR check each employee in person and approve their phone fingerprint.
4. Review readiness counts. Each active attendance employee needs an approved phone; managers who record attendance need another authorized approver.
5. An ADMIN can enable enforcement with an audit reason after testing check-in and check-out for the organization.

The implementation session does not enable production enforcement, approve real employees, or install over the connected phone. Local tests and APK builds do not prove a production deployment or successful operation on the phone.

## Employee setup

Open Attendance and the phone-registration section. Use a recognizable phone label. Submit registration and show the displayed key fingerprint to ADMIN or HR in person. Signing in on another phone is permitted for normal account work but does not transfer the approved attendance key.

An Android Keystore private key stays in the app's phone storage security boundary. The server stores its public key. Local hardware protection depends on the phone; this release does not remotely attest hardware protection. No face, fingerprint, IMEI or advertising identifier is collected.

## Manager approval

ADMIN and HR can review phone registrations in employee management on Android and web. Check the employee and the exact displayed fingerprint in person, confirm the verification and provide a reason. A phone label alone is not proof of identity. A manager cannot approve their own phone. Use another ADMIN or HR account for independent approval, with the actual second person performing the check.

Approving a replacement revokes the previous active phone in that organization. A pending or rejected replacement leaves the current approved phone usable. Revoke a lost or compromised phone immediately and record the reason. A revoked key cannot be approved again; replacement requires a fresh phone key and another supervised registration. Do not clear a working app's storage as a troubleshooting shortcut.

## Attendance

When enforcement is enabled, the app scans the current site QR, obtains a fresh location, requests a server challenge and signs it using the approved phone key. The server validates the signature, approval, site, location freshness and geofence before recording attendance. It rejects direct submissions from older apps once enforcement is on.

Retries after a lost network response use the original signed request and return the committed result without duplicating attendance. An expired uncommitted challenge requires a fresh scan/location. A phone revoked after its last attendance event cannot make new submissions or retrieve a signed retry through that revoked credential.

## Lost phone and failures

Report a lost phone to ADMIN or HR, revoke it and register the replacement under supervision. Use the organization's established supervisor/manual attendance process while resolving the issue. Missing approval or a technical failure is not evidence of absence or misconduct. This change does not add an automatic manual-attendance bypass.

Uninstalling the app or losing access to its Keystore key may require registration again. Network errors, poor location accuracy and being outside the configured work-site radius should be resolved explicitly; the app does not silently bypass the checks.

## Limits

This reduces casual credential sharing. It does not eliminate lending an approved phone, coordinated relay attacks, compromised/rooted phones or sophisticated GPS spoofing. The client mocked-location flag is not independent server proof of location. Supervisors still need occasional in-person checks and a clear correction process.

The existing printable QR remains in use and administrators can rotate it manually. Automatic rotating QR displays are outside this release. Android is the supported signing platform; unsupported clients receive an update/platform message when enforcement is required.

## Rollback

An ADMIN can turn enforcement off with a reason, restoring the legacy QR/location attendance path while retaining registration and audit records. Existing login, payroll and billing safeguards remain in force. Do not delete migrations or registration records as an operational rollback.

## Validation evidence

See the task reports and progress ledger for this implementation. Final command results and the release artifact are recorded after the implementation and reviews finish. Server integration uses actual ECDSA signatures with test keys and temporary data; this must be distinguished from a real Android Keystore device test.
