# Workforce attendance API

All paths use `/api/`; authentication, ordinary JWT access, active selected-organization membership and existing billing access apply. `X-Organization-ID` follows `workforce-api.md`. These additions preserve the `payroll-device-v1` opaque signing message, SPKI P-256 keys and independent phone approval described in `approved-device-attendance-api.md`.

## Explicit attendance actions

`POST attendance/` is the legacy action endpoint only while approved-phone enforcement is off. `POST attendance/device-challenges/` and `POST attendance/device-submit/` remain the approved-phone path. Both enforce the same current organization attendance policy. Geofencing defaults **off**: accurate remote GPS is accepted and marked outside. Approved-phone enforcement and geofencing are independent policies.

The scan body is `{code, action, latitude, longitude, accuracy, measured_at, request_id, remarks?, outside_reason?, exception_id?}`. The challenge endpoint additionally requires `device_id`. `action` is `in` or `out`; IDs are UUIDs except site, shift and numeric User IDs. Remarks/outside reason are at most2000 characters. Code is an opaque string, up to1000 characters; do not parse or reconstruct it. Sign the exact returned message. Normalized optional remarks/outside reason and any exception UUID are included in the stored payload hash and cannot be replaced at submission.

Coordinates must be finite and within latitude±90/longitude±180, accuracy positive and no greater than `min(policy.max_location_accuracy_metres, site.radius_metres)`. Measurement must be within60seconds before or10seconds after server time. Missing, stale or imprecise GPS returns400 with `detail` and `correction_url: /api/attendance/reviews/`. It creates no shift or absence decision. Client should offer a correction request. No background location collection occurs.

`outside_reason` is required for outside actions only when organization policy requires it. When geofencing is enabled, outside actions additionally require a current independently approved, unconsumed `outside_exception` matching employee, site and action. Exception validity is24hours after approval and it is consumed atomically by one action. Final signed commit revalidates code expiry/rotation, active site, current policy, GPS freshness/accuracy and exception. Phone proof, account/tenant binding and active device are also rechecked. The original verified consumed challenge remains retryable while its device is active and proof has not been invalidated; it returns the original stored response without a new action/notification.

Successful201 action result adds `shift_id` to the existing `{action,site,recorded_at,time_zone}`. Duplicate retries retain the same result. Competing check-ins return409 with one open shift. Server-recorded times determine normal attendance; reviewed corrections are explicitly identified by the attached reviews.

## Signed organization QR

ADMIN `GET work-sites/{site}/code/` returns `{code,version:"v2",expires_at,legacy_allowed}`. `GET work-sites/{site}/qr/` prints the signed v2 code as a PDF. The signed organization/site/expiry/rotating nonce are server-authoritative; organization policy `qr_max_age_seconds` defaults86400. `POST work-sites/{site}/rotate-qr/` invalidates prior v2 and legacy codes. Existing `payroll-site:<uuid>` printed codes remain non-expiring compatibility codes only when `allow_legacy_qr=true`; administrators can disable this explicitly. New codes always expire, including where legacy compatibility remains enabled. Site management uses scoped ADMIN membership instead of global User.role.

## Evidence, detail and history

`GET attendance/history/` returns paginated `{count,next,previous,results}`. `GET attendance/shifts/{id}/` returns a single item plus `reviews`. Employees can access their own shifts; ADMIN/HR and DEPARTMENT_MANAGER can access current authorized employee scope. A department manager needs a department assignment. An explicit manager membership's department and branch limits apply even to HR/ADMIN. Other tenants or unauthorized detail requests return404. Non-payroll approvers do not need EmployeeProfile records.

Each shift item includes `id,employee_id,employee_name,check_in_at,check_out_at,check_in_site,check_out_site,status,total_hours,check_in_event,check_out_event`. Status is `open` or `checked_out`; duration includes elapsed open time at read time. Both event values are objects or null. Old shifts and reviewed missing-GPS corrections have null event evidence: no coordinates are invented.

Event objects contain `id,action,latitude,longitude,accuracy,measured_at,recorded_at,employee_name,department_name,branch_name,inside_workplace,remarks,outside_reason,qr_version,geocode_status,location_label,landmark,area,provider,attribution,approximate,external_map_url`. Original action GPS, measurement/server time and employee/department/branch snapshots remain unchanged after corrections; effective shift times may change only through reviewed corrections. `external_map_url` opens the event's actual coordinates. Render both event markers and accuracy circles where available; labels are approximate and never verified addresses.

History filters: numeric `employee` (User ID), `department`, `branch`; `date=YYYY-MM-DD`; `status=open|checked_out`; `location=inside|outside`. IDs outside the current visibility scope return no rows.

## Dashboard

`GET attendance/dashboard/?date=YYYY-MM-DD&employee=<user>&department=<id>&branch=<id>&location=inside|outside&status=...` returns `date,total_employees,present,open,checked_out,on_leave,late,outside,total_hours,not_recorded,confirmed_absent,roster`. Roster is paginated. Counts cover the whole filtered scope, not merely its first page. Supported status filters are `present,open,checked_out,on_leave,late,outside,not_recorded,confirmed_absent`.

Roster entries contain numeric `employee_id`, `employee_reference`, `employee_name`, `department_id`, `department_name`, `status`, `late`, `inside`, `outside`, `location_status`, `on_leave`, `total_hours`, `shift_ids`. Day boundaries use organization policy timezone; hours are clipped to the selected day and actual shift bounds. `present` means recorded intersecting attendance. `inside` and `outside` each require affirmative event evidence; `location_status` is `inside`, `outside`, `mixed` (both kinds of evidence) or `unknown` (no affirmative evidence). Both location filters include mixed evidence; unknown never matches either filter. Late uses only the first intersecting shift against the configured workday start plus grace. A shift carried over from the prior day is not a late arrival on the selected day. Subsequent returns after breaks do not change lateness or create another late notification. Approved leave comes from authoritative existing leave requests. `not_recorded` is separate from independently reviewed `confirmed_absent`. Missing GPS/no scan never confirms absence.

## Exceptions and corrections

`GET/POST attendance/reviews/`, `GET attendance/reviews/{uuid}/`, `POST attendance/reviews/{uuid}/decide/` use own/scoped-manager visibility. List accepts `status=pending|approved|rejected` and is paginated.

Creation body: `{kind,employee?,shift?,site?,action?,proposed_at?,date?,reason,request_id}`. Numeric `employee` defaults to self and may target another employee only for a scoped manager. Nonblank reason at most2000characters and request UUID are required. A repeated request UUID by the same requester returns its existing request.

- `outside_exception`: requires `site`; `action` defaults `in`. Approval permits one valid outside action at that site/action for24hours.
- `correction`: requires `proposed_at` no later than server now+10seconds. For an existing shift, specify `shift` and action. For missing GPS/no record, omit shift, specify `site` and action `in`; an approved correction creates an effective shift with null location evidence. Follow with a separate reviewed `out` correction when needed.
- `absence`: manager-only creation requires employee and a current/past `date`. Approval requires a second independent scoped manager and no intersecting recorded attendance or existing confirmed absence.

Decision body: `{decision:"approve"|"reject",reason}`. Only independent current scoped managers can decide; neither the employee nor requester can approve their own request. Decisions serialize organization/user/review locks. Stale original times, overlapping shifts and repeated decisions return409. Impossible time ordering returns400. The original action evidence and existing scan request identifiers are never overwritten. New corrected actions receive independent server-generated UUIDs; a review request UUID cannot replay an old scan or collide with another checkout. A generated action identifier collision returns409 without deciding the review. Review objects include `before,after,status,reviewed_by_id,review_reason,created_at,reviewed_at,expires_at,consumed_at` plus supplied request fields. Operational audit records and deduplicated action-required/decision notifications are written in the same transaction.

## Private location enrichment and worker

Worker `process_operations_jobs` automatically registers `geocode` and attendance `reminder` handlers. Each explicit location event enqueues a deduplicated geocode job; no historical bulk job is created. Provider errors leave business attendance intact, mark enrichment unavailable and retry under the foundation bounded job policy. Missed-checkout reminders respect current organization and recipient reminder preferences, and do not notify closed shifts. Successful in/out, late attendance, review requests and decisions use stable deduplicated notification keys.

Required geocoding configuration: `ATTENDANCE_GEOCODING_PROVIDER=private_osm`, `ATTENDANCE_GEOCODING_URL` to an explicitly configured privately operated Nominatim service, `ATTENDANCE_GEOCODING_USER_AGENT` identifying this application. Empty/invalid configuration makes no provider requests and records `unconfigured`. The public OSMF Nominatim endpoint is rejected: its [privacy policy forbids personal/confidential data](https://operations.osmfoundation.org/policies/nominatim/). Deployment operator must operate or contract a suitable private service; this implementation does not provision one.

The adapter requests private Nominatim [`reverse` layers `address` and `poi`](https://nominatim.org/release-docs/latest/api/Reverse/), retaining the nearest indexed named POI only within500metres. A provider may have no suitable POI or address; blank values remain blank. Both nearest-object addresses and landmarks remain approximate. Provider is `private_osm`, attribution `© OpenStreetMap contributors (ODbL)` and `approximate=true`. Show attribution beside OSM-derived labels. There is no Google Places content stored or overlay restriction in this adapter; external-map links contain only the application's own captured coordinates.

Configured requests have15second individual timeouts, shared-cache throttle at least1job/second, and86400second coordinate/provider cache. Throttle contention defers the job without a provider request, consuming no provider-failure attempt and preserving the existing enrichment status. Existing Redis deployment cache shares throttling across workers; locmem test cache is single-process only. Only coordinate pairs are sent to the privately configured service, never names or employee identifiers. `geocode_status` is `pending,enriched,unconfigured,unavailable`; errors do not invent labels or expose raw provider exceptions. No live geocoder, external push, production migration or device installation is implied by local tests.

## Employee site choices

`GET work-sites/choices/` returns active selected-organization sites as paginated `{id,name}` choices for exception and missing-record correction forms. Ordinary membership/billing guards apply. It exposes no QR code/token, coordinates or configuration and grants no site administration. Existing work-sites management/code/QR routes remain ADMIN-only.

`GET attendance/filter-choices/` returns `{employees:[{id,name}],departments:[{id,name}],branches:[{id,name}]}`. Employee IDs are User IDs. Each choice is derived only from currently visible active payroll profiles using the same self/manager/department/branch authorization as the dashboard, so employees cannot enumerate coworkers through this helper. No payroll amounts, addresses or contact data are returned.
