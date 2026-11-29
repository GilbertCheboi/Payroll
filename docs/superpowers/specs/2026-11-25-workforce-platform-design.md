# Workforce platform design

Authority: docs/agrieldo-system-enhancement-requirements.md, explicitly supplied for implementation. It updates the previously approved device design wherever they conflict. Card visual authority: /home/gilly/Downloads/Modern Attendance Card UI.png.

## Architecture and preservation

Extend existing Django, React and React Native applications. Reuse current payroll calculations, private receipts, dates, branding and organization guards. Correct checkout is /home/gilly/.codex/worktrees/9b35/Payroll; do not reset valuable dirty changes. Source/tests/build only, no production writes, commits or connected-phone install. Non-destructive migrations follow payroll0014_device_attendance. User explicitly requested plan then implementation; no additional design-choice gate is needed for this supplied detailed specification.

## Organization foundation

OrganizationMembership(user,organization,roles,department,branch,reporting_manager,active) separates accounts and scoped approval authority from EmployeeProfile. Multiple roles: ADMIN, HR, EMPLOYEE, ACCOUNTANT, FINANCE_MANAGER, GENERAL_MANAGER, DIRECTOR, DEPARTMENT_MANAGER. Backfill primary/m2m/owned organization relationships without creating payroll profiles. Keep User.role for compatibility, but updated endpoints use roles_for/has_role for the active organization. Inactive membership overrides legacy fallback. Reject invalid explicit tenant headers rather than silently switching tenants. ADMIN manages authorities; HR may manage employee details but cannot grant approval authority. Profile self-update cannot assign roles, membership, active status or payroll data. Non-payroll approvers must log in and act without EmployeeProfile.

Tenant-owned Branch and CostCentre, typed OrganizationPolicy and versioned WorkflowDefinition, bounded ApprovalDelegation and expiring single-use hashed invitations support administration. Cross-tenant links rejected. Configured workflows snapshot onto submitted requests; later changes never silently change existing approvals. Default expense approvals ACCOUNTANT -> FINANCE_MANAGER -> GENERAL_MANAGER -> DIRECTOR, then ACCOUNTANT reimbursement. Missing default stages need explicit admin-configured exception/reason. Default planned-leave stages DEPARTMENT_MANAGER -> HR. No self approval or repeated principal across independent approval stages; original accountant may also reimburse as specified. Delegation cannot bypass these constraints or tenant/scope/time limits.

OperationsAudit records actor, resource, before/after, reason and server time, excluding credentials, receipt bytes and confidential salary data. Lock transitions transactionally; provider I/O stays outside locks.

## Notifications and background processing

Persistent Notification is authoritative, deduplicated by organization+recipient+event key. NotificationPreference governs category push/reminders. PushDevice supports multiple devices per user independently from the single approved attendance phone. Token reownership/revocation is checked before sending so one user never receives a previous user's queued message. Private tokens never appear in logs or public responses.

Use a PostgreSQL-backed durable job/outbox worker: short atomic select_for_update(skip_locked) claims, leases/recovery, maximum8 attempts, exponential backoff capped1h, sanitized delivery results. Send outside transactions. Stable notification IDs plus client dedup reduce duplicates; do not claim external exactly-once delivery after crashes. Reliable jobs also enrich locations and send scheduled reminders.

Firebase Admin uses HTTPv1 with ADC/secret-mounted credentials and verified project ID. Client public config is separate from service credentials. No passwords/private keys in chat/Git, no unrelated projects. If official login/config is unavailable, complete local in-app workflows and document the exact external boundary; never claim live push delivery from mocked tests. Safe lock-screen previews omit salary/private details. Deep links fetch the underlying record with current authentication and object permissions before showing it.

## Attendance

Keep independently approved Android Keystore phone registration and server signature enforcement; default off during onboarding. ADMIN/HR approve others; ADMIN controls enforcement. No biometrics.

Geofencing is now OFF by default. Only explicit attendance actions capture coordinates, accuracy, measurement time/server time, employee/department/branch snapshot, inside/outside designation and remarks. Validate finiteness/ranges/freshness/accuracy; outside reason required only by policy. When geofencing is enabled, outside events require an explicit independent exception approval. Unavailable/imprecise GPS never automatically marks absence/dishonesty.

Add AttendanceEvent linked to existing AttendanceShift; never invent old coordinates. New organization/site signed expiring QR binds current rotated nonce; explicit legacy-code compatibility preserves existing printed QR. Rotation invalidates both, final signed attendance commit rechecks expiry/rotation. Default new expiry configurable (24h), legacy codes marked as non-expiring until migrated.

Reverse-geocoding/nearby-landmark jobs use a configured server-side provider, caching and throttling; outages never fail attendance. Labels are approximate with provider/status/attribution. No automatic bulk historical enrichment. Map detail exposes authorized own/manager records, both event markers, accuracy, remarks, times/duration and external-map action.

Dashboard filters employee/department/date/branch/location/status; counts present/open/checkedout/onleave/late/outside/hours/not-recorded. Confirmed absence requires a reviewed attendance decision, separate from missing GPS/no record. Corrections preserve original evidence, audit before/after and require independent scoped approval. Concurrent submissions/corrections cannot duplicate shifts.

## Leave

Planned notice defaults7 calendar days in organization timezone, configurable. Sick/urgent/protected categories allow justified exceptions; requester cannot grant own policy waiver. Relief nominee: other active same-department tenant employee, no overlapping approved leave. Store notes, accept/decline response, decision timestamps and workflow snapshot. Revalidate nominee availability at confirmation/final approval. Decline notifies requester and permits renomination. Planned final approval requires accepted handover unless independent HR grants a documented waiver. Department manager then HR default; no requester self approval.

Legacy leave records preserve prior decisions. Entitlements are explicit allocations per employee/category/year, not invented statutory balances. Show allocation/usage/remaining or unconfigured. Calendars/overlaps/current/upcoming/relief dashboards derive from server data and scoped access.

## Expenses and payroll

Extend current claims/line receipts/reviews/reimbursement with metadata, private supporting documents, reference, immutable submission revision, workflow snapshot and stage timeline. Preserve old paid/approved records with visible legacy marker. New direct-review endpoints cannot bypass staged approvals. Drafts editable; material edits require return/revision and reset affected approvals on resubmission. Only current scoped approver/delegate acts; initial informational notification to every assigned approver, then actionable notification to current stage. Return/reject requires reason.

Director approval means awaiting reimbursement, never paid. Accountant records payment progress and final exact approved amount/method/reference/date/proof/remarks. Unique reimbursement and row locks prevent duplicate confirmation. No actual money transfers. Dashboards aggregate authorized data. Approval Centre exposes current/upcoming/completed/returned/rejected/overdue expense/leave/attendance items; source object permissions remain authoritative.

Payroll processing transactional and idempotent; explicit successful authorized release creates one payslip-ready notification per employee after commit. Draft/failed/process-only runs do not notify. Preserve calculations and private payslip access; do not infer old processed status means released.

## Clients and verification

Extend actual current app routes and controls. Match supplied card hierarchy (#FFA500 orange, #333333 grey, white card, identity/status pill, paired times, approximate location/outside banner, real map preview, location action). Use actual data/icons, never sample Employee001/Boma labels or mock map artwork as real data. Add notification/approval centres, policies/roles/branches/costcentres/workflows/delegations/non-payroll access. Every new mobile date uses native date selector. No background location. Unsupported/unconfigured Firebase/maps show honest actionable status.

TDD domain permissions/transitions, real signatures, PostgreSQL concurrency, non-destructive migration checks; frontend behavior tests/browser interaction and image visual comparison; mobile tests/native release build/package/signature. Mock network only at provider boundary and report live provider/device proof separately. Final report includes inventory, migrations/APIs/env/Firebase/config, tests, APK, deployment and unresolved external setup. Keep production enforcement off and connected phone unmodified until authorized.
