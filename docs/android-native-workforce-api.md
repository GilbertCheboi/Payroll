# Android workforce native bridge

Task 5 native subset, React Native 0.81, Android API 24+. Registered by `WorkforcePackage` in the existing `MainApplication`. JavaScript integration, backend token registration/revocation and authenticated notification navigation remain the client's responsibility. No private key enters JavaScript; no biometric prompts or JavaScript signing fallback exist.

## AttendanceDevice

All exports are asynchronous methods on `NativeModules.AttendanceDevice`. IDs are canonical positive decimal strings (at most 19 digits and within signed 64-bit range). Account means the authenticated numeric user/employee ID. The compatibility scope string is `${organization_id}:${employee_id}`.

| Method | Result and behavior |
| --- | --- |
| `getKey(scope)` | First-registration convenience: create a scope key only when there is no saved key reference; otherwise reuse it. A saved reference whose key disappeared rejects. |
| `createKey(accountId, organizationId)` | Same first-registration behavior, with separate IDs. |
| `getPublicKey(accountId, organizationId)` | Read the latest registration key, without generating a key. |
| `listPublicKeys(accountId, organizationId)` | Array of retained public key descriptors for this scope; match active and pending backend device rows by fingerprint after restart. No generation. |
| `rotateKey(accountId, organizationId)` | Explicit replacement registration: create a fresh key and make it the latest registration candidate. Retain prior keys for attendance while replacement approval is pending. |
| `sign(scope, exactServerMessage)` | Compatibility method: sign using the latest registration key. No creation or replacement. |
| `signChallenge(accountId, organizationId, expectedFingerprint, exactServerMessage)` | Preferred method for registration and attendance. Find the matching scope key by full lowercase fingerprint; reject if missing. Preserves use of the approved key after a pending replacement. |

Key methods return `{public_key, fingerprint, hardware_backed}`. `public_key` is standard base64 of SPKI DER, without line wrapping; fingerprint is lowercase SHA-256 of those DER bytes. `hardware_backed` is locally observed Android `KeyInfo.isInsideSecureHardware`, or null when unavailable; it is not attestation. Signature methods return standard base64 of ASN.1 DER ECDSA SHA-256 signatures.

Aliases use a SHA-256 scope prefix plus a random suffix. Calls run on one serialized executor away from the UI thread. Keys are P-256 (`secp256r1`) in `AndroidKeyStore`, authorized only for SHA-256 signing. No private key export or identifier-based global key is provided. At most eight retained keys per scope are allowed, including rejected/revoked candidates; no automatic key deletion is attempted. Reaching that limit needs an explicitly designed recovery flow; do not clear working app data as routine troubleshooting.

The bridge rejects empty/oversized/malformed scope IDs and messages, invalid UTF-16, messages over 8192 UTF-8 bytes, unsupported protocol/purpose, or account/organization mismatch in the challenge envelope. It accepts only `payroll-device-v1`, with `registration` or `attendance` purpose. Validation does not replace the server's challenge verification. The exact original UTF-8 bytes, including whitespace, are signed; the parsed object is never serialized for signing.

Errors are `E_DEVICE_INPUT`, `E_DEVICE_KEY_MISSING`, `E_DEVICE_KEY_LIMIT`, `E_DEVICE_KEYSTORE`, or `E_DEVICE_UNAVAILABLE`; error messages contain no key/signature material. Missing/unusable keys require explicit replacement registration, not an automatic fallback.

Client sequence: fetch authoritative policy; derive scope from its organization/employee IDs; obtain/read the key; request the server challenge; call `signChallenge` with the key's fingerprint and returned message unchanged; submit the returned signature. Attendance uses the current phone's active backend device row matched by fingerprint, never the first listed approved device. Use `listPublicKeys` to match the backend rows to this phone. A pending replacement leaves the previous key selectable by its approved fingerprint. Keep a registration candidate's fingerprint for retries. Do not call rotation during retries.

JavaScript must invalidate pending operations/retry state on cancellation, unmount, logout and account/organization changes; check that generation after every await and before any write. Native signing does not send requests or undo a write already dispatched. Preserve the original challenge and signature for a lost-response retry. Native signing checks the passed scope against the message, while JavaScript binds that scope to the current session.

## PayrollPush

Use `new NativeEventEmitter(NativeModules.PayrollPush)` and subscribe to both events before requesting a token. Exported methods return promises:

| Method | Result and behavior |
| --- | --- |
| `getReadiness()` | `{configured, play_services_available, permission_granted, scope_active, status}`. Status is `unconfigured`, `play_services_unavailable`, `permission_required` or `ready`. Configuration/permission does not prove delivery. |
| `requestPermission()` | Android 13+ notification permission request through the existing ReactActivity; resolves boolean. Older Android returns current notification setting. Call from a visible user action. |
| `setActiveScope(accountId, organizationId)` | Retain only a hashed active scope marker and clear prior notifications if scope changed. Call after authentication and organization selection. |
| `clearActiveScope()` | Clear the marker, clear displayed notifications, disable SDK token auto-init. No backend call. |
| `getToken()` | Enable Firebase Messaging auto-init and return the current installation token. Requires active scope, public Firebase configuration and Google Play services. Rejects if the scope generation changes during the request, including logout/login or organization switches that restore the same scope. |
| `deleteToken()` | Clear active scope/notifications, disable auto-init and delete the Firebase token. Missing configuration safely resolves. Backend token revocation is separate. |

Events:

- `PayrollPushToken`: `{token}` from Firebase `onNewToken`, only while scope is active. Firebase retains the latest token even if JS was absent. Always also call `getToken()` at authenticated app start/resume and after account/organization selection, then register it at the backend's `push-devices/` endpoint. Tokens are push installation credentials, separate from approved attendance keys.
- `PayrollPushMessage`: `{notification_id, category}` while the ReactActivity is resumed and JS listeners are available. Unknown payload fields are discarded. Fetch notification counts/details through the authenticated API; use stable IDs for deduplication.

The service accepts the backend's **data-only** FCM v1 payload with a canonical UUID `notification_id` and category `attendance`, `leave`, `expense`, `payroll` or `system`. Malformed payloads or inactive scope are ignored. Background delivery displays a generic private system notification with no employee name, salary or notification body. The explicit immutable pending intent opens the existing `MainActivity` with `agrieldopayroll://notifications/<notification_uuid>?category=<category>`. Handle both `Linking.getInitialURL()` and `Linking.addEventListener('url', ...)`; validate the route and perform an authorized fetch before showing details. No record target/amount/body is trusted from a push or link. Notification payloads generated directly in Firebase Console bypass the data-only service behavior in the background and are outside this transport contract; the application server sends only safe data.

Native scope transitions increment a process-local generation; token requests and message delivery capture that generation. Final token completion, event emission and notification posting are synchronized with scope changes and notification cleanup. A delivery already posting finishes before cleanup; a delivery still preparing is discarded if its generation changed. JavaScript must still guard its queued events, awaits and backend writes with its own session generation.

On logout or account replacement: invalidate JS work; clear native active scope promptly; revoke the captured backend push-device token while the old session can still authenticate; call native `deleteToken()` as appropriate; clear JS token/retry/navigation state. Backend revoke failures need a retry strategy, independent of local notification cleanup. On organization switch, clear the old scope before activating the new one. Await token deletion before registering a new account token. Changing push account ownership is a backend operation; native code does not make authenticated API requests.

Errors use `E_PUSH_INPUT`, `E_PUSH_STATE`, `E_PUSH_SCOPE`, `E_PUSH_SCOPE_CHANGED`, `E_PUSH_UNCONFIGURED`, `E_PUSH_PLAY_SERVICES`, `E_PUSH_TOKEN`, `E_PUSH_ACTIVITY`, `E_PUSH_PERMISSION`, or `E_PUSH_PERMISSION_PENDING`. No provider exception or token is logged. Permission denial and configuration absence preserve normal app use.

## Firebase build setup

Public SDK configuration: `mobile/app/android/app/google-services.json`, downloaded from the existing `agrieldo-payroll` Firebase Android app for package `com.agrieldo.payroll`. Android app ID `1:751749585842:android:aac7193f8d5ec686a222ab`. This file contains public client identifiers, not server credentials. No provider credentials or Firebase resources are created here.

The Google Services plugin is applied only if the public configuration file exists, so an unconfigured checkout still builds and reports `unconfigured`. Messaging uses the official main `firebase-messaging` library under Firebase BoM 34.19.0, and Google Services plugin 4.5.0. Auto-init starts disabled and is enabled by explicit authenticated `getToken()`; Analytics collection is disabled. No React Native Firebase dependency, Analytics product, background location or foreground service is added.

Official references consulted 2026-11-27: [Android Keystore](https://developer.android.com/privacy-and-security/keystore), [P-256 KeyGenParameterSpec](https://developer.android.com/reference/android/security/keystore/KeyGenParameterSpec), [Firebase Android setup](https://firebase.google.com/docs/android/setup), [FCM Android client and permission](https://firebase.google.com/docs/cloud-messaging/android/get-started), [FCM data/background handling](https://firebase.google.com/docs/cloud-messaging/android/receive-messages).

## Verification boundary

JVM contract tests exercise independent scope aliases, bounded/invalid input, exact message bytes, real software P-256 DER signature verification/tampering and safe push routing. Push lifecycle tests also cover stale token completion after logout/login or organization switches, notification preparation overlapping logout, and cleanup waiting for a notification already posting. They do not exercise the Android Keystore provider, notification permission UI, actual FCM reception or live navigation. Native compilation is build evidence only. No APK installation, device control, provider send or production change is performed by this subset.
