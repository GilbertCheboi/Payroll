# Workforce leave API contract

All paths below are under `/api/`. Authentication, billing access, and `X-Organization-ID` selection follow `workforce-api.md`. Inactive explicit memberships override legacy roles. Actors outside a record's visibility receive 404; visible records with a forbidden action receive 403. Invalid policy/data returns 400. A completed staged request, completed handover, or repeated exception decision returns 409. Legacy completed review retains the old 400 response.

## Submission and state

`POST leaves/` submits for the authenticated employee profile in the selected organization. Non-payroll approvers can review without an EmployeeProfile, but submission requires a profile. This existing route now always creates `workflow_kind: "staged"`; client-supplied status, organization, employee_profile, workflow, stage, approval and waiver fields cannot override server state. No direct-review bypass exists through the old approve/reject routes.

```json
{
  "leave_type": "ANNUAL",
  "start_date": "2027-03-10",
  "end_date": "2027-03-12",
  "reason": "Family commitment",
  "relief_employee": 24,
  "handover_notes": "Pending tasks, responsibilities and instructions",
  "notice_category": "planned"
}
```

`leave_type`: ANNUAL, SICK, PERSONAL, MATERNITY, PATERNITY, UNPAID or OTHER. Dates use ISO calendar dates, inclusive; `days_requested` counts calendar days. Reason is required, maximum 2000 characters; notes maximum 4000. Request dates and reason are immutable after submission. Overlapping PENDING or APPROVED requests for the same employee are rejected transactionally.

Planned notice is at least the organization's `planned_leave_notice_days` (default 7), measured from today's date in policy `time_zone` (default Africa/Nairobi). Zero is a valid configured notice. Planned requests require an eligible nominee. `notice_category` can be planned, sick, urgent or protected. When omitted, SICK defaults to sick, MATERNITY/PATERNITY to protected, and other types to planned. Sick category requires SICK leave type. Every non-planned submission requires `notice_exception_reason` (maximum 2000) and independent scoped HR approval, including when enough notice was given. This permits justified urgent/protected or retrospective requests while preventing a requester from granting their own exception. These are workflow categories, not inferred legal entitlements.

The response preserves existing employee name/ID, department, dates, reason, status, review fields, days_requested, currently_on_leave and timestamps. Additional fields:

- `employee_profile`: employee profile ID; this differs from the account/user ID.
- `workflow_kind`: staged or legacy. Pre-migration records remain legacy without fabricated history or changed decisions.
- `workflow_snapshot`: definition_id (null for default), version, kind, stages, exception_reason, department_id, branch_id, category, notice_days, time_zone and submitted_local_date.
- `current_stage`: zero-based index; increments after each approval. `current_stage_role` is null after completion.
- `notice_category`, `notice_exception_reason`, `notice_exception_status` (not_required, pending, approved, rejected), `notice_reviewed_by`, `notice_reviewed_at`, `notice_review_reason`.
- `handover`: current assignment or null. Contains id, nominee (EmployeeProfile ID), nominee_name, notes, status (pending/accepted/declined), active, response_reason, responded_at, created_at.
- `handover_history`: all nominations, including inactive superseded ones; previous acceptance/decline evidence remains intact.
- `handover_waived_by`, `handover_waived_at`, `handover_waiver_reason`.
- `approvals`: stage_index, role, actor (user ID), principal (user ID), delegation (ID or null), decision, reason, created_at.
- `timeline`: immutable ordered events with actor, action, data (including before/after state), reason and server created_at.
- `available_actions`: hints for current direct authority: approve, reject, cancel, accept_handover, decline_handover, renominate, waive_handover, decide_notice_exception. Validation still runs on submission; a final approve hint does not promise that handover or entitlement review is complete. Explicit delegation still needs its ID in the decision payload.

Overall `status` stays PENDING through intermediate stages, becomes APPROVED only at final approval, and becomes REJECTED on a stage rejection or HR notice-exception rejection. A requester cancellation changes a staged PENDING request to terminal CANCELLED. Existing attendance/dashboard integrations continue using APPROVED.

## Nomination and handover

| Method and route | Payload and behavior |
| --- | --- |
| GET `leaves/eligible-relievers/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&search=text` | Paginated candidates for the caller's department. Each result has id (profile), user, employee_id, employee_name, department, department_name. Searches name, username and employee ID. Both dates are required. |
| POST `leaves/{id}/handover/` | `{decision: "accept" | "decline", reason?: "..."}`. Only the current nominee can respond, once. Acceptance revalidates availability. |
| POST `leaves/{id}/renominate/` | `{relief_employee: profileId, handover_notes?: "..."}`. Requester only, after decline (or when no nominee exists). Replaces the active nomination, preserves history, clears any old waiver. |
| POST `leaves/{id}/waive-handover/` | `{reason: "Documented alternate coverage"}`. Scoped independent HR only; requester and nominee cannot waive their own handover. |
| POST `leaves/{id}/notice-exception/` | `{decision: "approve" | "reject", reason: "Documented review"}`. Independent scoped HR only. A rejection ends the request. |

Nominees must have an active account/organization relationship and EmployeeProfile in the same current department and organization; explicit inactive membership disqualifies them. Membership department, when assigned, must agree with the profile. Self-nomination, approved leave overlaps and overlapping accepted relief assignments for already approved requests are excluded. Search, submission, acceptance and final approval use the same availability rule. Overlapping pending relief nominations can coexist; at most one conflicting assignment can become finally approved.

Final planned approval requires an accepted active handover or a documented independent HR waiver. Waived assignments do not reserve the nominee's availability. For an exception category, a nomination is optional; if provided and not waived, its current availability is still checked at final approval. A changed requester department/branch or inactive requester prevents final approval under the old snapshot. An active requester can cancel the pending request and submit a replacement; the replacement is validated against the current department, branch, notice policy and workflow.

## Requester cancellation

`POST leaves/{id}/cancel/` takes `{reason: "Why this request is being cancelled"}` (nonblank, maximum 2000 characters). Only the authenticated active requester can cancel their own staged PENDING request. HR, managers, administrators, nominees and delegates cannot cancel on the requester's behalf. Invisible records return 404, visible requests belonging to another employee return 403, terminal staged requests return 409, and legacy requests return 400.

Cancellation sets status to CANCELLED and preserves the original workflow snapshot, current stage, handover history, stage decisions and previous timeline events. It adds a reasoned `cancelled` timeline event and an OperationsAudit with before/after status; requester and current nominee receive persisted informational notification evidence. Cancellation grants no approval and does not populate reviewer fields. The organization/record locks serialize it against final approval, so both terminal outcomes cannot commit. Cancelled requests have no available actions, consume no entitlement, reserve no relief assignment, and do not block overlapping replacement submissions. They remain readable and filterable as history.

## Approval hierarchy and delegation

Default stages are `DEPARTMENT_MANAGER` then `HR`. Active leave WorkflowDefinitions match leave_type category, department and branch; empty scopes are wildcards. Amount-based definitions do not apply to leave. The most scoped rule wins; ties prefer department, then branch, then highest version and ID. The selected definition is copied at submission. Later definition changes do not rewrite existing requests. Alternate hierarchies require the configured administrator exception reason; stage roles must be valid and distinct.

| Method and route | Payload |
| --- | --- |
| POST `leaves/{id}/approve/` | `{reason?: "Reviewed coverage or allocation", delegation?: id}`; `review_note` remains a compatible alias for reason. |
| POST `leaves/{id}/reject/` | `{reason: "Why rejected", delegation?: id}`; rejection needs a nonblank reason. |
| POST `leaves/{id}/decide/` | Same payload plus `decision: "approve" | "reject"`. |

Only the current stage's organization role can decide. ADMIN is not an implicit override for new staged requests. Department managers require an assigned department; all reviewer membership department/branch restrictions apply. A supplied delegation must be current, active, tenant-bound, cover this role/request scope, and have distinct authorized active membership parties. Both principal and acting delegate must currently hold the stage role and satisfy its department/branch scope. Requester, any prior stage actor and any prior stage principal cannot act or be represented at another independent stage. Direct actions represent the acting reviewer as their own principal.

All mutations lock the organization before the leave record, sharing the attendance lock order. Final approval rechecks requester approved-leave overlaps, requester relief commitments, nominee availability, accepted handover/waiver and required HR exception. PostgreSQL concurrent-final tests verify a single decision; competing leave/relief approval cannot both commit.

Legacy pending requests retain independent scoped ADMIN/HR review on existing approve/reject routes, with current overlap validation and new audit/notification evidence. Legacy approved/rejected records are immutable. Legacy records have no manufactured handover or staged approvals, and handover/notice endpoints reject them.

## Reading, calendar, dashboard and balances

`GET leaves/` and `GET leaves/{id}/` expose only own requests, active nominated assignments, and current scoped operational reviewers/configured workflow-role holders. List and calendar use `count,next,previous,results`. Filters on list/calendar/dashboard: `status` (PENDING/APPROVED/REJECTED/CANCELLED), `employee_profile`, `department`, `branch`, paired `start_date`/`end_date`, and `view`:

- current: approved requests containing today in organization timezone.
- upcoming: approved requests starting after today.
- awaiting_handover: pending requests with an unwaived pending active nomination.
- relief: current nominee is the authenticated user (including assignment history on completed requests).

`GET leaves/calendar/?start_date=...&end_date=...` returns scoped APPROVED requests overlapping the inclusive date window, ordered by start date. Both dates are required.

`GET leaves/dashboard/` returns pending, approved, rejected, cancelled (request counts); currently_on_leave (distinct employees); upcoming (approved request count); awaiting_handover; relief_assignments (pending-or-approved/unwaived/non-declined current assignments to the caller); as_of (organization date); and overlaps. Overlaps contain pairs of visible PENDING/APPROVED requests in the same department, with leave_ids, department and intersecting start_date/end_date. No invisible record IDs are disclosed. Use list `view` filters to open the corresponding records. Dashboard totals honor supplied filters; counts other than currently_on_leave are request/assignment counts, not unique employees.

`GET leaves/balances/?year=2027&employee_profile=123` returns `{count, results}` with one row per leave type. Without employee_profile it resolves the caller's own profile. Another employee's balances require scoped ADMIN/HR/DEPARTMENT_MANAGER authority. Visibility is applied before lookup: an existing profile outside the caller's department/branch/tenant scope and a nonexistent profile both return the same 404 response. Each row contains employee_profile, leave_type, label, year, configuration, allocated, used and remaining. No allocation means `configuration: "unconfigured"`, `allocated: null`, `remaining: null`; used still reflects approved records. Configured zero is a real zero allocation. Usage is inclusive approved calendar days within the requested year, split at year boundaries; duplicate legacy records on the same date/type do not double-count. Remaining can be negative and is not silently clamped. There are no invented statutory defaults and no automatic balance-based approval rule: HR reviews the recorded allocation and actual request.

`GET leaves/employee-choices/` supplies safe employee choices for balance/allocation selectors, including employees with no prior leave request. It returns `count,next,previous,results`; each row contains exactly `id` (EmployeeProfile ID), `user` (account ID), `employee_id`, `employee_name`, `department` and `department_name`. Ordinary employees see only their own profile. Scoped ADMIN/HR/DEPARTMENT_MANAGER users see their own profile and profiles within their current department/branch authority. Filters: `search` (name, username or employee ID), `department`, `branch`; filters cannot widen access. It contains no salary, bank or payroll totals. This is a profile selector, not an availability promise: use eligible-relievers for a proposed handover period.

## Explicit allocations

`GET leave-entitlements/` and detail allow the employee's own allocations or scoped management reads. POST/PATCH require scoped ADMIN/HR. No DELETE or identity-changing update is exposed.

- POST `leave-entitlements/`: `{employee_profile, leave_type, year, days, reason}`. Whole calendar days 0..366, year 1..9999; an existing employee/category/year allocation must be updated instead of duplicated.
- PATCH `leave-entitlements/{id}/`: `{days, reason}`. Nonblank reason required on every change; employee_profile, leave_type and year are immutable.
- Responses contain id, employee_profile, leave_type, year, days, reason, updated_by and updated_at.

Allocations and every leave transition record an OperationsAudit in the same transaction with before/after operational state. Persisted notifications go to the requester, current nominee and eligible current-stage reviewers; IDs are event-deduplicated. Decline and final decisions notify the requester, nominations notify the nominee, and stage advancement notifies the next reviewers. Provider delivery is queued through the existing notification service and does not run inside leave transactions. This contract does not claim live push delivery.

Migration `payroll.0019_leave_workflow` is additive after 0018. Existing rows get only workflow metadata defaults and the explicit legacy marker; their original fields, timestamps, decisions and reviewers are preserved. No historical allocations, approvals, handovers or locations are invented. The source includes a MigrationExecutor preservation test and PostgreSQL concurrent transition tests.

`GET leaves/policy/` is a read-only route for every authenticated active member of the current organization. It returns exactly `{planned_leave_notice_days, time_zone, today}`; today is the current ISO date in the organization's timezone. Defaults are 7 and Africa/Nairobi when no custom policy exists. Clients can use it for notice validation without accessing the administrator-only policy-management endpoint. It exposes no other organization policy fields.

Migration `payroll.0020_leave_cancellation` adds the CANCELLED status choice after 0019. It changes no stored leave fields or historical workflow evidence; 0021 financial workflow migrations depend on this additive choice migration.
