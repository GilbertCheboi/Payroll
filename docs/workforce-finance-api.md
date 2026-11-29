# Workforce finance API

All routes use authenticated active tenant context and the existing billing guard. Explicit inactive memberships deny access. Global User.role never overrides explicit organization roles. Existing ORM claims and migrated rows have `workflow_kind=legacy`; newly created API drafts and every API submission use `staged`.

## Claims and stages

Existing `/api/expenses/` GET/POST and `/{id}/` GET/PATCH/DELETE remain. POST/PATCH accepts `purpose,duty_date,department,branch,cost_centre,payment_details`. Duty date cannot be future; linked metadata must belong to tenant; assigned department/branch cannot be overridden. Draft and returned claims belong to their creator for editing; only own drafts can be deleted. Reviewers see non-drafts only within current department/branch membership scope.

Responses retain lines/reviews/reimbursement/total and add `reference,workflow_kind,workflow_snapshot,current_stage,current_stage_role,revision,department,branch,cost_centre,payment_details,payment_in_progress,available_actions`. `available_actions` contains currently permitted direct-role actions: `edit,submit,approve,return,reject,payment_start,reimburse,payment_proof`. Delegation may be supplied explicitly at review; display any available delegation separately. `current_stage_role` is null except while submitted.

`GET /api/expenses/choices/` returns `{departments:[{id,name}],branches:[{id,name}],cost_centres:[{id,name}]}` scoped to the caller's assigned department/branch and selected tenant.

- POST `/{id}/lines/` multipart `category,amount,description,receipt`: PDF/JPEG/PNG up to5MB. DELETE `/{id}/lines/{line_id}/`; GET `/{id}/lines/{line_id}/receipt/` remains private.
- POST `/{id}/submit/`: at least one positive receipted line required. Selects amount/category/department/branch matching configured workflow, copies its version/stages and creates an immutable revision including receipt bytes. Default ACCOUNTANT → FINANCE_MANAGER → GENERAL_MANAGER → DIRECTOR. An alternate workflow omitting defaults requires its administrator exception reason. A returned claim resubmits at stage0 in a new revision; prior decisions/receipts persist.
- POST `/{id}/review/` JSON `{decision:"approved"|"returned"|"rejected",note?,delegation?}`. Return/reject requires nonblank note. Only current role/scope may decide; requester, repeated stage actor/principal, expired/cross-scope delegation are denied. Four independent approvals leave status `approved` awaiting reimbursement; approval never records payment.
- POST `/{id}/payment-start/` `{reason?}`: scoped independent ACCOUNTANT, approved claim only; idempotently records progress.
- POST `/{id}/documents/` multipart `{kind:"supporting"|"payment",file}` returns `{id,kind,name}`. Supporting documents are creator-only in draft/returned; payment proofs require independent scoped accountant and approved status. GET lists `{id,kind,name,created_at}`; GET `/{id}/documents/{document_id}/` downloads privately. Files validated by content as PDF/JPEG/PNG up to5MB, binary stored privately, never public media URLs; existing documents cannot be modified/deleted through API.
- POST `/{id}/reimburse/` JSON `{amount:"125.50",method:"mpesa"|"bank"|"cash",paid_on:"YYYY-MM-DD",reference:"...",proof:documentId,remarks?}`. Staged claims require exact approved amount, nonblank reference and this claim's payment proof. Date falls between duty date and current local billing date. Accountant may be initial approver, but cannot reimburse own claim. Row lock and OneToOne reimbursement permit one confirmation. This records payment evidence only, transfers no money. Status becomes `reimbursed`.
- GET `/{id}/revisions/` list `{number,snapshot,created_at,receipts:[{id,name,line_id_original}],approvals:[{stage_index,role,actor_id,principal_id,decision,reason,recorded_at}]}`. GET `/{id}/revisions/{number}/receipts/{receipt_id}/` private original receipt. Snapshots contain original metadata/line totals/supporting document IDs/workflow and never raw bytes.
- GET `/api/expenses/dashboard/`: `{counts:{status:count},awaiting_reimbursement:number}` over authorized claims.

Existing migrated submitted legacy claims retain a single independent scoped accountant review path. A new submission, including resubmission of an old draft/returned row, always adopts staged processing.

## Delegations and approval centre

GET `/api/approval-delegations/mine/` returns an array `{id,role,principal_name,department,branch}` for caller-owned active delegations within time bounds, valid tenant memberships/current roles and current membership scope. Admin CRUD restrictions are unchanged.

GET `/api/approval-centre/?bucket=current|upcoming|completed|returned|rejected|overdue` returns `{count,results:[{kind,id,title,status,bucket,overdue,created_at,url}]}`. Kind is expense/leave/attendance. IDs may be integer or UUID string. URLs are permission-checked source API routes. Overdue means current actionable work older than organization overdue policy. Source visibility is applied first, including own records and scoped operational reviewers. Completed includes the caller's finished stage; upcoming is visible waiting work. Claim reimbursement is current actionable accountant work after final approval. This centre never grants source object access.

## Payroll

POST `/api/payroll-runs/{id}/process/` remains ADMIN/HR only and is transactional with a locked run: draft processing creates each employee record once using unchanged calculations. Retrying a processed run returns it without recalculating or sending notifications.

POST `/api/payroll-runs/{id}/release/` `{reason:"Authorized release"}` is ADMIN/HR only. Draft release fails; successful processed/paid release records read-only `released_at,released_by`, audit and one durable payslip-ready notification per currently active tenant employee. Retries do not duplicate notifications. PayrollRun responses include both release fields. Old processed runs remain unreleased, with no inferred notification. Notification push payloads contain stable notification IDs/category only; no salary. Notifications/outbox commit atomically with release; provider delivery occurs later outside business locks.

Migration0021 depends on0020, adds nullable/defaulted fields and new evidence tables without rewriting legacy claims, receipts, reimbursements or payroll amounts. Production deployment/provider delivery is a separate release verification.


POST `/api/expenses/{id}/cancel/` `{reason:"..."}` is requester-only with nonblank reason, for draft/submitted/returned claims including legacy claims. It records terminal `cancelled` status, audit and owner notification while retaining all prior revisions, decisions and receipts. Approved/reimbursed claims cannot be cancelled. Cancelled claims appear in completed approval-centre history. Available actions includes `cancel` for permitted requester states. All cancellation/approval/reimbursement transitions serialize on the claim lock.

Legacy claim visibility derives missing department/branch from the existing claimant employee profile and current active tenant membership, without rewriting historic records. Explicit inactive memberships and mismatched scopes are denied. Any supplied reimbursement proof, including for legacy claims, must belong to this claim and have payment kind. Processed/released payroll runs cannot be edited or deleted; status/release metadata remain server owned on every API creation/update.

Payroll record mutations also lock the parent run, sharing processing/release serialization. `POST /api/payroll-records/` accepts only selected-tenant draft runs and tenant employees. Record employee/run identity cannot be rebound after creation. Processed/released records cannot be deleted or have calculation fields changed. Existing authorized ADMIN/HR `PATCH /api/payroll-records/{id}/` may update only `paid,payment_date`; this preserves historical earnings/deductions without recalculating from the current employee profile.

### Required expense dashboard metrics

`GET /api/expenses/dashboard/` uses exactly the caller's visible claims and returns:

- `currency,total_expenses,counts` (counts by stored status), `pending_my_approval` (current submitted stage that this caller can independently decide), `pending_by_stage` (role→count, includes all four default roles with0 and any configured current roles).
- `awaiting_reimbursement,reimbursed_expenses,rejected_expenses` counts, `outstanding_reimbursement_amount` decimal string for approved unpaid claims.
- `monthly_expenditure:[{month:"YYYY-MM",amount:"0.00"}]` groups confirmed reimbursements by recorded payment date, with no invented empty months.
- `expenditure_by_department:[{department:id|null,department_name:string|null,amount:"0.00"}]` groups actual payments; absent historical department remains null. Legacy scope derives from existing employee profile/membership.
- `expenditure_by_category:[{category,amount:"0.00"}]` sums recorded line amounts on reimbursed claims.
- `average_approval_turnaround_seconds:number|null,approval_turnaround_sample_count:number` measures submission to final recorded approval for approved/reimbursed current revisions. Missing historical timestamps/decisions yield no sample, not fabricated duration. Returned time remains part of that revision's elapsed submission interval.

Workflow selection supports active tenant expense rules combining inclusive `amount_min/amount_max`, category, department and branch; empty criteria are wildcards. Category-specific rules apply when all claim lines have that category, otherwise a category-wildcard rule applies. Highest criterion specificity wins, then version/id; selected definition/version/stages are copied into the immutable revision. Organization structure is represented by assigned department/branch scope and configured role hierarchy; temporary delegation additionally enforces current membership, role, scope and time bounds. Later definition edits do not change existing claim stages.

Dashboard currency safety: `GET expenses/dashboard/?currency=<available value>` filters every metric to that immutable claim currency. Omitted currency uses the current organization currency; `available_currencies` contains only visible historical claim currencies plus the organization default. Unknown values return400. Clients display the returned currency and allow historical currency selection; unlike currencies are never added together.

Approval Centre additionally accepts `kind=expense|leave|attendance` and case-insensitive `search` (maximum200 characters). Both filters apply after underlying tenant/object visibility and bucket classification. Search matches visible request ID/title/reference/employee display name/status; it cannot discover hidden records. Rows include `employee_name` and expense rows additionally include `reference`. The web centre provides request-type and search controls alongside status buckets; mobile clients may pass the same parameters.

Organization administration web membership page provides account-only creation through existing `POST /api/accounts/` with named `username,first_name,last_name,email,phone_number,password,role:EMPLOYEE`. It does not submit payroll/profile fields or approval roles. After creation, the new account is selected in the explicit membership form; an administrator separately chooses organization roles and saves with an audit reason. Server field/password/phone errors preserve form values for correction.
