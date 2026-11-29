# Approved device attendance API

All paths are relative to `/api/`. Authentication, active membership in the selected organization and billing access are required. `employee_id` is the numeric user ID; UUIDs are strings and dates are ISO 8601. Device rows never expose public keys.

## Signing

Generate a P-256 key pair in secure device storage. Encode the public key as canonical SPKI DER, then standard base64. Sign the exact UTF-8 bytes of the server-provided `message` using SHA256withECDSA and encode the ASN.1 DER signature as standard base64. Do not reconstruct the message. The fingerprint is lowercase SHA-256 hex of the SPKI DER. Challenges expire in 60 seconds. The limit is 20 challenges per employee and organization per minute across both purposes.

## Policy

`GET attendance/device-policy/` returns `{required, organization_id, employee_id, active_employees, approved_employees, missing_employees, independent_approver_available}`. The default is `required: false`.

`PATCH attendance/device-policy/` accepts `{required: boolean, reason: string}` and returns the same object. Only ADMIN can change it; reason must be nonblank and no longer than 500 characters. Enabling requires an approved device for each eligible active payroll employee and an independent ADMIN/HR approver for each; failure returns 409. Changes are audited. When required, legacy attendance POSTs are denied, including retries of previously used request IDs.

## Registration and review

1. `POST attendance/device-registration-challenges/` with `{public_key, label}` returns 201 `{id, message, expires_at}`. Label must be nonblank and at most 100 characters.
2. Sign the message and `POST attendance/devices/` with `{challenge_id, signature}`. Success returns 201 and a pending device row. A verified retry of the same challenge returns the same row; a revoked result cannot be reused. Maximum three pending registrations per employee and organization. An active, pending duplicate, or revoked key can cause 409; use a new key for replacement.
3. `GET attendance/devices/` returns `{count, next, previous, results}`. Employees see their own rows; ADMIN/HR see organization rows and can filter by `?employee_id=<user id>`. Rows are `{id, employee_id, employee_name, label, fingerprint, status, created_at, reviewed_at, review_reason}`. Status is `pending`, `active`, `rejected`, or `revoked`; `reviewed_at` may be null.
4. `POST attendance/devices/<uuid>/review/` accepts `{decision: "approve"|"reject"|"revoke", reason, verified_in_person}` and returns the row. ADMIN/HR only. Reason is nonblank and at most 500 characters. Approval requires `verified_in_person: true`, a different approver, and an active eligible employee. Only pending registrations can be approved or rejected; only active devices can be revoked. Approval replaces the employee's former active device and invalidates its challenges. A key active for another employee cannot be approved; revoked keys cannot be reactivated.

## Signed attendance

`POST attendance/device-challenges/` accepts `{code, action, latitude, longitude, accuracy, measured_at, request_id, device_id}`. `code` is the existing `payroll-site:<site token>` QR value; `action` is `in` or `out`; `request_id` and `device_id` are UUIDs. It returns 201 `{id, message, expires_at}`. The device must be the employee's active approved device even if policy is off. Active-site and location checks run at issuance and submission: accuracy must be positive and at most the smaller of 50 metres and the site's radius; measurement time must be at most 60 seconds old or 10 seconds in the future.

Sign the returned message and `POST attendance/device-submit/` with `{challenge_id, signature}`. Success returns 201 `{action, site, recorded_at, time_zone}`. A verified retry of the same consumed challenge returns the original response, even after expiry, only while the device remains active. A different challenge using an already recorded request ID returns 409. Signatures and organization, employee, device, purpose and stored payload bindings are verified; revoked devices cannot submit or retry.

## Errors and compatibility

Invalid or expired input and invalid signatures generally return 400 with `detail` or field-keyed errors. Permission, membership, device and billing failures return 403; state conflicts return 409; challenge rate limits return 429. Render returned error details rather than branching on their text. Only a 404 for the policy endpoint on an older server permits a client to fall back to the legacy flow; other errors must not be interpreted as policy disabled. Enforcement on upgraded servers is server-side.
