# Workforce mobile integration

The canonical React Native source is `mobile/app` and retains the public API origin `https://payroll.agrieldo.com/api/`. The application uses the actual contracts in `approved-device-attendance-api.md`, `workforce-attendance-api.md`, `workforce-leave-api.md` and `workforce-finance-api.md`.

## Session, phone and notifications

`App.jsx`, `api.mjs`, `deviceAttendance.mjs` and `pushLifecycle.mjs` bind asynchronous work to the authenticated account and selected organization. Organization changes invalidate stale requests and fetch current membership roles. Secure credential writes are serialized. Account-only approvers can access their authorized work without an employee payroll profile.

Android phone enrollment uses the native scoped P-256 key descriptors and exact server challenge message. Signing never recreates a missing key; rotation is explicit. Unknown-result attendance retries preserve the original proof and request identifier. Cancellation and account changes prevent late signatures or dispatch. A sent operation warns that its outcome must be refreshed.

Push activation requests current native readiness/permission/token on authenticated foreground activation. Logout uses a captured old-session request to revoke the previous registration, clears native scope and deletes the local token. Background suspension keeps the native scope available for generic system notifications. Links contain only notification ID/category; the current authenticated notification and allowlisted target are fetched before navigation. Notification lists, unread counts and category preferences use tenant APIs, preserving explicit false values.

## Attendance and leave

Attendance includes approved-phone enrollment/replacement, signed QR challenge scanning, current foreground location, outside reasons, paired history/detail evidence, scoped filters/dashboard, correction/absence/exception requests and authorized reviews. Maps use actual evidence and the configured private `payroll.agrieldo.com/map-tiles/` service. Failed tiles show an explicit fallback with actual coordinate links; live tile service verification belongs to release validation.

Leave includes native date selection, policy-aware notice, same-department eligible handover nominees, acceptance/decline/renomination, sequential reviews and delegated decisions, exceptional HR decisions, reasoned cancellation, upcoming/calendar views and actual balances/explicit allocations. Server available actions remain authoritative.

## Finance and administration

Expense claims retain camera/file receipts and add scoped metadata, immutable revision receipts, private supporting/payment evidence, stage/delegated reviews, payment-start state, exact-amount reimbursement evidence and reasoned requester cancellation. Staged payment requires proof/reference; selected optional legacy proof is retained and checked against the current claim's payment documents. Reimbursement records evidence and does not transfer money.

The expense dashboard keeps reporting currencies separate, offers the authorized currency choices and retains selection on refresh (falling back to the organization default if an obsolete selection is rejected). It renders authorized counts, pending-by-stage, awaiting/reimbursed/rejected totals, outstanding amount, recorded monthly/department/category expenditure and nullable approval turnaround. Loading, empty and error states do not synthesize product figures. Approval Centre resolves current authorized source objects. Payroll processing remains distinct from explicit reasoned release.

Organization administration includes audited memberships, account-only invitations/accounts, branches/cost centres, typed policies, ordered review workflows with exception reasons and bounded delegations. Existing employee onboarding/editing and native date forms remain in place.

## Verification and release boundary

Behavioral verification uses `node --test --test-isolation=none src/*.test.mjs` from `mobile/app`. Tests cover session/organization races, exact challenge proof and retries, push lifecycle/logout, target authorization, native form preservation, private-document MIME checks, staged decisions, cancellation, optional legacy proof and real dashboard states. A production Metro Android bundle is generated without contacting a device or creating business records.

These source checks do not establish Samsung runtime behavior, FCM delivery, public map availability or production deployment. The coordinating agent owns native release signing/build, connected-device verification, provider delivery and publication. This integration did not change Kotlin, install an application, deploy production or send provider notifications.
