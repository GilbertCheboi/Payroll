# Workforce web integration

The web client loads the selected organization's `org_roles` from `accounts/me/`; an explicitly empty role list has no legacy role fallback. Switching organizations reloads scoped data. Organization administration and notification settings use the foundation API in `workforce-api.md`.

Attendance uses `workforce-attendance-api.md` for history, detail, dashboard, review requests and decisions, approved-phone policy and phone decisions. Work-site names for requests come from `work-sites/choices/`. Notification links for attendance fetch the underlying shift or review under current permissions before navigation. Other domain links remain pending their reviewed contracts.

The attendance map only loads after the user opens a record's map. Configure `VITE_ATTENDANCE_TILE_URL` to a private or contracted HTTPS tile template containing `{z}`, `{x}`, and `{y}`, and `VITE_ATTENDANCE_TILE_ATTRIBUTION` to its required attribution. Without both, the UI shows an unconfigured message. Event links to an external map use the recorded coordinates and require a user click. Do not point the template at a public service that is unsuitable for personal location data.

Browser push requires HTTPS, browser notification permission, an available Firebase provider, and the public `web_config` and `web_vapid_key` returned by `notifications/config/`. The Firebase messaging service worker is built as `/firebase-messaging-sw.js` within the app base; the web server must serve it as JavaScript at that location. Push content uses a generic preview. Token registration is opt-in and the client attempts local and server revocation at logout. Provider readiness and mocked tests do not prove a delivered push.

As of this implementation, frontend unit/helper tests and a Vite build have passed, but attendance browser flows against the disposable backend, production provider delivery, leave/expense and approval centre integration, and final visual review remain outstanding. The build emits a large-chunk warning. `npm audit` reported 10 findings (3 moderate, 7 high) also present in the preexisting lockfile; no broad audit fix was applied.
