# Workforce Platform Implementation Plan

> **For agentic workers:** Use subagent-driven-development with task-scoped independent review and final review. Execute continuously; no repeated permission prompts for this authorized local implementation.

**Goal:** Implement the user-supplied workforce and financial workflow requirements across backend, mobile and web.
**Architecture:** Add tenant roles/policies/audit and durable notification jobs, extend existing domain entities with snapshotted workflows, then integrate clients.
**Tech Stack:** Django5/DRF/PostgreSQL, React19/Vite, ReactNative0.81/Kotlin, FirebaseAdmin HTTPv1 and configured geocoding adapter.
**Spec:** docs/superpowers/specs/2026-11-25-workforce-platform-design.md
**User source:** docs/agrieldo-system-enhancement-requirements.md

## Global constraints

Correct worktree /home/gilly/Documents/Payroll. Preserve earlier dirty changes; no commits/reset/deploy/phone install. All edits require exec escalation outside writable roots. Do not spawn agents from implementers. Additive migrations after0014_device_attendance, no invented data/balances/locations. Geofence off default supersedes prior design. Current auth/billing/tenant guards retained. Provider errors never corrupt business state. Orange#FFA500/darkgrey#333333 and supplied card reference. New non-payroll approvers must not acquire payroll profiles. External setup verified independently from mocked/local tests.

## Task 1: Organization and notification foundations

Files: payroll/organization_models.py, organization_access.py, organization_views.py, notification_models.py, notification_service.py, notification_views.py, management/commands/process_operations_jobs.py, test_organization_operations.py, test_notifications.py; narrow models/coreurls/users serializers/views/tenancy/settings/requirements/compose additions; additive migrations. Implement both source sections5/7/8 foundation, no unrelated domain edits.

Interfaces produced: roles_for(user,org)->set[str]; has_role(user,org,*roles)->bool; require_roles(request,*roles)->Organization; record_audit(org,actor,action,resource_type,resource_id,before,after,reason); notify(org,recipient,event_key,category,title,body,target_type,target_id,action_required=False); enqueue_job(kind,event_key,payload). Document exact names/serialization in docs/workforce-api.md for next tasks.

Endpoints: organization-memberships/ ADMIN list/create/update and own-safe read; branches/, cost-centres/; organization/policies/; workflow-definitions/; approval-delegations/; invitations/ create and auth acceptance; notifications/ GET category/read filters; notifications/unread-count/, mark-all-read/, <id>/read/; push-devices/ own register/delete; notification-preferences/; notifications/config/. Current tenant context always.

- [ ] Red real API tests role escalation/tenant isolation, inactive membership, non-payroll Director, same user different roles per org, profile self-update denied authority mutation; backfill current memberships without EmployeeProfile creation.
- [ ] Implement strict models, serializers/routes and migration; org_roles in account response alongside legacy role. Reject invalid explicit tenant header. Admin-only roles/policy/workflow/delegation updates, cross-tenant foreign keys rejected, invitations hashed/expiring/single-use.
- [ ] Typed policies default geofenceFalse/notice7; workflow scoped rules versioned, omitted default expense roles require explicit admin exception reason. Bound delegations by membership/roles/time/dept/branch.
- [ ] Notification real tests duplicate event one row/job; only recipient read/mark, preferences scoping, reowned token prevents former-recipient send, provider failure preserves rows, permanent invalid token deactivated. Mock external transport only.
- [ ] DB lease queue worker short claims skip_locked PG, recovery8 attempts/backoff<=1h, send outside locks; sanitized results and stable notification IDs. Firebase Admin ADC/project validation; no actual sends unconfigured. Compose worker/environment documentation.
- [ ] Full affected tests + PG concurrent claims and migration check. API docs to next tasks, independent review/fix.

## Task 2: Attendance backend and map data

Files: attendance_models.py, attendance_service.py, attendance_views.py, geocoding.py, tests; extend existing attendance/device service/worksite PDF/migrations.

- [ ] Red remote default accepted with stored event coords/insideFalse; geofence on denies outside unless explicitly approved exception; stale/inaccurate/missing GPS offers correction, never automatic absence.
- [ ] AttendanceEvent metadata/snapshots attach to shift, old records locationNull; signed expiringQRv2/rotation + explicit legacy compatibility; final device commit revalidates QR/time/location, no bypass.
- [ ] Independent audited exception/correction transitions with reason and preserved prior evidence; role/dept/tenant enforcement and concurrency no duplicate shifts.
- [ ] Authorized own/manager detail/history/dashboard/filter APIs include both location events, actual times/hours/accuracy/remarks; confirmed absence separate from not_recorded.
- [ ] Cached/throttled configured reverse/places jobs approximate labels/status/provider, failure does not roll back attendance. Notify action/correction dedup.
- [ ] Existing device tests + attendance suites/PG races and exact API docs.

## Task 3: Leave handover and sequential review backend

Files: leave_models.py, leave_service.py, leave_views.py, tests; additive LeaveRequest fields/serializer/current routes/migrations.

- [ ] TDD notice7 configurable timezone calendar days, protected/urgent exception justification, active same-dept relief availability; preserve legacy records.
- [ ] Eligible-relievers/search, handover accept/decline/renominate/HR-waiver, notes/timeline and workflow snapshot; planned final approval only accepted handover or documented independent waiver.
- [ ] Department manager then HR independent stages/delegates; role/tenant/no self approvals; revalidate relief and overlaps at commit.
- [ ] Explicit entitlement allocation/used/remaining or unconfigured; calendar/upcoming/current/overlaps/relief dashboards; notifications+audit each transition.
- [ ] Full tests and PG competing final approvals/relief conflicts, API docs.

## Task 4: Expense, reimbursement, approval centre and payroll release backend

Files: expense_workflow_models.py/service.py/views.py/tests; existing expenses/models/serializers/views integration, additive migrations.

- [ ] TDD new submission default ACCOUNTANT->FINANCE_MANAGER->GENERAL_MANAGER->DIRECTOR then separateACCOUNTANTpayment; unique reference/revision/workflow snapshot, retain existing records under explicit legacy workflow.
- [ ] Expense metadata/dept/branch/costcentre/payment/supporting documents; private authorized upload/download. Material returned edit resets approvals on resubmission, prior revisions retained.
- [ ] Current-stage scoped roles/delegation only; no self/repeated independent-stage actor/cross-tenant bypass. Return/reject reasons, initial informational and current actionable notifications.
- [ ] Director final approval awaiting reimbursement; payment-in-progress/final exact amount/method/reference/date/proof/remarks. PG concurrent reimbursement exactly one record, no actual payment transfer.
- [ ] Role dashboards/timeline and unified approval centre current/upcoming/completed/returned/rejected/overdue across domains, source permission checks.
- [ ] Transactional idempotent payroll process and explicit release; only successful release yields dedup payslip-ready notifications, never salary in push. Existing calculations unchanged.
- [ ] Tests/PG races and exact API docs.

## Task 5: Android phone registration and workforce integration

Files: Kotlin AttendanceDevice module/package, narrow MainApplication and FCM setup; JS deviceAttendance/registration/approvals; extend Attendance/Leave/Expenses/Management/App/navigation; new AttendanceCard/Detail, ApprovalCentre, NotificationCentre, OrganizationAdmin and helpers/tests.

- [ ] Implement original approved-device Task2 brief/API, scoped roles and remote default. Native P256 Keystore SPKI/DER signatures, no private export/JS fallback/biometrics. Cancellation/account-org switch and signed retries tested.
- [ ] Reference attendance card with actual data/iconlibrary, interactive both-marker map/accuracy/external action, dashboard/filters/remarks/corrections. Native date selector everynewdate.
- [ ] Full leave nominee/confirmation/stages/calendar/balances; expense drafts/documents/stages/timeline/payment; notification/approval centres and non-payroll approvers; admin roles/policies/workflows/delegations/invitations.
- [ ] FCM permission/token/foreground/background/deeplink lifecycle, logout revoke, no crash unconfigured and no backgroundlocation. Multiple push devices separate approved attendancephone.
- [ ] Existing+new behavioral tests, native ARM64 release build/package/signature. No phone installation.

## Task 6: Web workforce integration and visual QA

Files: current pages/navigation/components/API extended, Attendance/NotificationCentre/ApprovalCentre/OrganizationAdmin/AttendanceCard/MapDetail and helpers/tests, Firebase web/serviceworker.

- [ ] Same authoritative attendance/leave/expense/admin/deviceapproval flows with all loading/empty/error states and non-payroll approver access.
- [ ] Notification bell/history/preferences/filters/read counts/deeplinks with permission-checked record fetch; configured FCM lifecycle and safe previews.
- [ ] Match supplied image hierarchy/brand with real content; clickable card shows detailed map/events and action. No fake samplelocations/mapart.
- [ ] Real browser workflow tests against disposable backend, mobilewidth/desktop visual comparison and console checks; behavioral tests/build.

## Task 7: External setup, final integration and delivery

- [ ] Firebase official authentication/project discovery, correct project only; request official login when needed, never passwords/keys inchat. No project creation/billing without review. Verify real test push only when supported/authorized test recipient context available.
- [ ] Mapping config/readiness and non-sensitive coordinate smoke. No background tracking.
- [ ] Full backend/PG concurrency/migration checks; web/mobile tests/build; final APK. Local end-to-end actual signatures and disposable employees for attendance/leave/expense/reimbursementrecord/payrollnotification. Separate real-provider/device/deployment evidence.
- [ ] Independent final review/fixes/re-review. Inventory files/migrations/APIs/env/Firebase/config/testresults/APK/outstandingissues/deployment worker instructions. Preserve worktree.
