# Controlled real web Firebase delivery verification

Verified on2026-11-28 around18:03–18:06UTC, using a dedicated temporary Chrome profile and the current source frontend/backend. This is actual external FCM delivery evidence, separate from production deployment and Android delivery.

## Isolation and authorization

- Disposable PostgreSQL database `agrieldo_workforce` on127.0.0.1:55439; migrated through payroll0023. No production database used.
- Clearly named dummy organization `DUMMY Browser Push QA Only`, account `dummy_browser_push_qa`, active DIRECTOR membership, no employee/payroll profile.
- Dedicated QA API127.0.0.1:8765 container `payroll-browser-push-qa`, read-only current backend mount. Dedicated Vite frontend127.0.0.1:5175.
- Existing approved Firebase project `agrieldo-payroll`, public web/VAPID configuration from existing overlay. Existing ADC file mounted read-only; no credentials copied into repository or printed. No cloud identities, projects or billing changes.
- Playwright CLI session `agrieldo-push-qa` and new temporary Chrome profile under `/tmp`, separate from the user's normal browser. Only this QA context received browser notification permission.
- Two generic controlled notifications authorized: one foreground transport check and one background transport check. No real user recipients, payroll amounts or private business content.

## Actual observations

1. Browser UI reported `Browser push registered. Delivery depends on the server provider.` Backend confirmed exactly one active web PushDevice for the dummy recipient. Registration token was never printed.
2. Notification `61337b7d-3f98-4174-95e2-35fd1b495a42` was created through `notify`, then dispatched using the real durable outbox `process_one`. Job status `complete`, result `processed`, attempts1. The foreground QA page rendered `Controlled QA notification` automatically without manual refresh. Browser visibility was confirmed `visible`; no system notification was created for this foreground message. This independently proves foreground receipt, beyond the provider/job result.
3. Every QA application window navigated away. Service-worker inspection confirmed zero origin window clients for127.0.0.1:5175 before the second send.
4. Notification `fec2f147-5565-44b4-8b71-d4a8c1c8b3d2` was created and dispatched through the same real outbox. Job status `complete`, result `processed`, attempts1. With zero application window clients, actual `ServiceWorkerRegistration.getNotifications()` returned:

```json
{
  "title": "Agrieldo Payroll",
  "body": "You have a new notification.",
  "tag": "workforce-fec2f147-5565-44b4-8b71-d4a8c1c8b3d2",
  "data": {"id": "fec2f147-5565-44b4-8b71-d4a8c1c8b3d2"}
}
```

5. Reopened the QA app and used its real Logout control. Browser checks returned `signedOut:true`, `savedDeviceCleared:true`, worker persisted delivery state `disabled`, visible service-worker notifications0. Backend check confirmed dummy active web devices0 and both outbox jobs complete. No third push was sent after logout.

## Environment limitation encountered

An initial incognito/isolated Chrome context rejected Push API with Chrome's explicit unsupported-in-incognito error. Switching to the new dedicated temporary persistent profile enabled real token registration. This was browser behavior; no product source changes were required. Attempting to background through a second tab did not hide the QA page, so the first send was correctly classified as foreground. True background proof used zero origin window clients for the second send.

## Verification boundary

Proven: real browser token registration, real foreground receipt, real background service-worker generic notification, durable outbox completion and actual logout local disable/device revocation in the controlled QA environment. Not proven by this check: production worker/deployment, Android push transport, real employee notification delivery, or a third post-logout transport attempt. No production changes were made.
