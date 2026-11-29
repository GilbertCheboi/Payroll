# Workforce foundation API and worker contract

All routes require authenticated ordinary access and existing billing access. A password-reset-only JWT cannot use these routes. `X-Organization-ID` explicitly selects a tenant: an invalid ID, missing relationship or inactive explicit membership returns403. Without a header, primary/m2m tenant is used, then an active explicit membership or owned tenant. The account `/api/accounts/me/` response includes sorted `org_roles` and selectable `organizations`. Non-payroll approvers need an account and active membership, never an EmployeeProfile.

## Authority and organization administration

`payroll.organization_access.roles_for(user, org) -> set[str]` resolves explicit membership first, even if inactive. Only when absent does the actual legacy primary/m2m/owned relationship permit fallback to `User.role`. `has_role(user, org, *roles) -> bool` and `require_roles(request, *roles) -> Organization` share that authority. The latter raises403. Roles: ADMIN,HR,EMPLOYEE,ACCOUNTANT,FINANCE_MANAGER,GENERAL_MANAGER,DIRECTOR,DEPARTMENT_MANAGER.

`record_audit(org, actor, action, resource_type, resource_id, before=None, after=None, reason='')` creates an OperationsAudit. Only operational allowlisted fields are saved; never pass salary, passwords, provider payloads, tokens or receipt data. Services that mutate business state should call this inside their transaction.

New collection GETs use `count,next,previous,results`. Administration mutations require a nonblank `reason` and create an audit row in the same transaction. Tenant foreign keys must refer to the selected tenant. Duplicate membership/branch/cost-centre identifiers return400.

| Route | Methods and access | Payload |
| --- | --- | --- |
| `/api/organization-memberships/` | ADMIN list/create; others own list | `user,roles,active,department,branch,reporting_manager,reason` |
| `/api/organization-memberships/{id}/` | ADMIN PATCH; own or ADMIN GET | Same mutable fields; ADMIN controls authority |
| `/api/branches/`, `/api/cost-centres/` | ADMIN GET/POST, detail GET/PATCH | `name,code,reason` |
| `/api/organization/policies/` | ADMIN GET/PATCH singleton | Typed policy fields and mutation reason |
| `/api/workflow-definitions/` | ADMIN GET/POST, detail GET/PATCH | `kind,stages,amount_min,amount_max,category,department,branch,exception_reason,active,reason` |
| `/api/approval-delegations/` | ADMIN GET/POST, detail GET/PATCH | `principal,delegate,role,starts_at,ends_at,department,branch,active,reason` |
| `/api/invitations/` | ADMIN GET/POST, detail GET | `email,roles,expires_at,reason` |
| `/api/invitations/accept/` | Authenticated POST | `token`; account email must match |

Workflow `kind` is `leave` or `expense`; omitted stages use DEPARTMENT_MANAGER→HR or ACCOUNTANT→FINANCE_MANAGER→GENERAL_MANAGER→DIRECTOR respectively. Omission of default stages requires `exception_reason`. PATCH increments server version. `WorkflowDefinition.snapshot()` returns `{definition_id,version,kind,stages,exception_reason}` for immutable copying onto future submitted domain requests; downstream services must perform workflow selection/snapshot, independent-stage and self-approval checks. Amount bounds are optional nonnegative decimal values. Delegations need distinct active memberships, an increasing bounded interval, the approval role on both memberships, and cannot exceed either membership's department/branch scope. Domain services remain responsible for checking delegation expiry/current scope during each decision.

Invitation creation returns `acceptance_token` exactly once; database stores only SHA256. Expiry must fall within30days. Acceptance requires authenticated account email match, locks the invitation, rejects existing explicit membership and marks it accepted atomically. It never creates payroll data. Supply a private invitation link through an authorized channel; this API does not deliver invitations itself.

Policy defaults: `time_zone=Africa/Nairobi`, `geofence_enabled=false`, `outside_reason_required=false`, `qr_max_age_seconds=86400`(60..604800), `allow_legacy_qr=true`, `max_location_accuracy_metres=50`(1..500), `planned_leave_notice_days=7`(0..365), optional `workday_start=08:00`, `late_grace_minutes=15`(0..240), `reminder_enabled=true`, `checkout_reminder_hours=12`(1..48), `overdue_approval_hours=48`(1..720).

## Persistent notifications

`payroll.notification_service.notify(org, recipient, event_key, category, title, body, target_type, target_id, action_required=False) -> Notification` atomically creates at most one notification per organization/recipient/event and one push job. Recipient must be an active tenant member. Call inside the business transaction; provider I/O never occurs here. Categories: attendance,leave,expense,payroll,system. Titles/body must already be safe for the authenticated recipient; external push sends only stable notification ID/category, never salary/private content. Clients fetch underlying target with current object authorization.

| Route | Behavior |
| --- | --- |
| GET `/api/notifications/` | Current tenant and own recipient only; optional `category` and `read=true/false` |
| GET `/api/notifications/unread-count/` | `{count}`; same optional filters |
| POST `/api/notifications/mark-all-read/` | Marks current filtered own notifications read |
| POST `/api/notifications/{uuid}/read/` | Idempotent own read; another recipient/tenant gets404 |
| GET/POST `/api/push-devices/` | Own devices / register `{token,platform}`; platform android,ios,web |
| DELETE `/api/push-devices/{uuid}/` | Revokes own device; no token/hash in response |
| GET/POST `/api/notification-preferences/` | Own current tenant preferences; POST upserts `{category,push_enabled,reminders_enabled}` |
| PATCH `/api/notification-preferences/{id}/` | Own current tenant preference |
| GET `/api/notifications/config/` | Public client config plus honest provider readiness; never credentials |

Registering an existing token is idempotent and transfers ownership to the currently authenticated user. Jobs store notification IDs, not tokens; current ownership/revocation is checked during delivery so a token registered to a new user is excluded from the former user's queued notification. Clients should revoke on logout. Stable IDs permit client deduplication; provider crash recovery does not guarantee exactly-once external delivery.

## Durable operations worker

`enqueue_job(kind, event_key, payload) -> OperationsJob` deduplicates `(kind,event_key)`. `register_job_handler(kind, handler)` registers a callable taking JSON payload. `push` is built in; later attendance/location/reminder services must register `geocode` and `reminder` handlers explicitly. Unregistered kinds retry and eventually fail; they are never falsely marked complete.

Run `python manage.py process_operations_jobs --once` for one bounded claim, or `--loop` as the Compose `operations_worker`. PostgreSQL short transactions claim with `select_for_update(skip_locked)`,120second lease and unique lease token. Handler runs outside the claim transaction. An expired worker's completion cannot overwrite a newer lease. Eight attempts maximum, initial15second exponential retry capped3600seconds. Error result is sanitized `delivery_unavailable`; no raw provider exceptions persist. Permanently UNREGISTERED FCM tokens are deactivated. Persistent in-app notifications survive provider errors/unconfigured credentials.

## Firebase configuration and verification boundary

Required server `FIREBASE_PROJECT_ID`; use ADC (`GOOGLE_APPLICATION_CREDENTIALS` path to a privately mounted service-account JSON, or platform identity). Service credentials must never be put in frontend config or Git. Declared project must match ADC credential project when available. Provider HTTP timeout20seconds. Public `FIREBASE_WEB_CONFIG` JSON and `FIREBASE_WEB_VAPID_KEY` are separate client-only values. Readiness verifies local ADC discovery/project agreement, not live Firebase delivery. No Firebase resources, external push or device installs were performed by this foundation implementation.

Compose worker inherits existing `.env`; add a read-only credential-file mount to backend/worker only in the deployment environment when using file ADC. Do not embed private credential values in Compose. Keep PostgreSQL/Redis on the private default network. Existing backend migration startup must finish before worker health dependency starts it.

Migrations: payroll0016 adds foundation entities; users0005 extends legacy role compatibility; payroll0017 backfills primary/m2m/owned tenant memberships without modifying existing explicit authority or creating EmployeeProfile records. Backfill reverse intentionally preserves memberships; schema rollback is a separate operator migration decision. Apply/test on a backed-up database before deployment. Local tests use disposable PostgreSQL and mocked provider boundary; production migration/delivery remains separately verified.


### Approved Payroll Firebase server setup (2026-11-28)

Project `agrieldo-payroll` now has the explicitly approved service account
`payroll-notifications@agrieldo-payroll.iam.gserviceaccount.com`, with the
project-level `roles/firebasecloudmessaging.admin` role. Its private key is
stored outside the repository at
`/home/gilly/.config/agrieldo-payroll/firebase-messaging.json` (directory0700,
file0600). Never copy its contents into an environment variable, client bundle,
image, log or Git. This role contains FCM sending/topic and delivery-data
permissions; it is not a general project administrator role.

`docker-compose.firebase.yml` is an opt-in overlay. It mounts the key read-only
in backend and operations_worker only, sets ADC and the verified public web
app identifiers, and leaves other services untouched. Validate with
`docker compose -f docker-compose.yml -f docker-compose.firebase.yml config --quiet`.
Use the same Compose project name and existing volume identifiers when releasing;
the authoritative source is a linked worktree, whereas the current running stack
was started from the older checkout. Do not start a second empty database.

The official Firebase Admin SDK successfully made a validation-only FCM request
using this service account on2026-11-28. This proves authentication and sending
authority; no message was delivered. The user-authorized Web Push certificate was generated through the signed-in
Firebase console on2026-11-28. Its public VAPID key is supplied by the overlay
as the default `FIREBASE_WEB_VAPID_KEY`; its private key remains in Firebase.
Real browser/Android token delivery
and production worker deployment remain separate release checks. The overlay has
not yet been applied to the running production stack.
