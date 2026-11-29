# Workforce1.1.0 production deployment —29November2026

Actual production is SSH alias `agrieldo-work`, checkout `/home/work/Documents/Accounting/images`, Compose project `images`. Application release base is `93b9ad183c68a5862fee6f426812ace1e0235ac3` on `release/workforce-1.1.0`. A deployment follow-up corrects nginx cache handling for the emitted `firebase-messaging-sw.js` filename.

## Preservation and cutover

Production had uncommitted staff/attendance fixes and branding. They were archived and stashed, then independently compared: the release preserves their regression intents; no unique business fix required merging. Existing environment files were copied back after checkout and kept0600. Firebase credentials remain outside Git at `/home/work/.config/agrieldo-payroll/firebase-messaging.json`,0600; project/identity validated and real server OAuth authentication succeeded.

Private rollback material is `/home/work/.config/agrieldo-payroll/releases/20261129-93b9ad1/`: database.dump, database-precutover.dump, media.tar, frontend.tar, original configuration, source patch/archive, migration rehearsal and build/cutover logs. Rollback images `images-backend:rollback-20261129`, `images-nginx:rollback-20261129`, `images-billing_scheduler:rollback-20261129` were preserved. Never remove or replace production data volumes as part of a release.

The actual production dump was restored into a network-isolated temporary PostgreSQL instance. Migrations0014–0023 preserved every original sampled user/payroll/leave/expense column value, including binary receipt bytes. The disposable rehearsal database was removed after success. An initial comparison incorrectly serialized memoryview addresses; the corrected byte-accurate check passed before live migration.

Built backend, frontend, nginx, operations_worker, billing_scheduler and map_service on the production host. Migrated live database and published frontend/APK; collected static assets. Existing `images_postgres_data`, `images_media_volume`, `images_static_volume`, `images_frontend_build` and external `shared_proxy_network` remain in use. Database and Redis containers were not replaced.

## Production command

Use `/home/work/.local/bin/payroll-compose` for this host. It selects the correct directory/project and all three repository Compose files plus `/home/work/.config/agrieldo-payroll/compose-runtime.yml`.

The host rejects execution with `no-new-privileges` enabled. After automatic review rejected changing it without explicit approval, the user explicitly approved an exception ONLY for map_service. Runtime override:

```yaml
services:
  map_service:
    security_opt: !reset []
```

Map container retains USER65534:65534, read-only filesystem/data, all capabilities dropped, internal-only network, bounded connections/work/cache and CPU/memory/PID limits. No other service security settings changed.

## Verified public behavior

- `https://payroll.agrieldo.com/`:200, new web bundle. Compiled web API base is same-origin `/api/`.
- Android APK bundle contains `https://payroll.agrieldo.com/api/`; no local server substitution was made.
- Actual authenticated GETs through public HTTPS returned200 for accounts/me, notifications/config, attendance/history, leaves, expenses/dashboard and approval-centre. Ephemeral token was never printed; no business records were written.
- Backend/map health healthy; backend, operations worker, billing scheduler and map service running with zero restarts after cutover. Payroll migrations through0023 and users0005 applied.
- Firebase API config reports configured with correct project/VAPID; server credentials refreshed successfully. Actual browser FCM transport was separately verified in disposable QA; no production notification delivery is claimed by configuration checks alone.
- Private map dataset:1,015,777 actual Kenya OSM features, snapshot2026-11-26. SHA256 `eab75b9fc5a9dfdc912f9d993cc36ddb68b9506fb94282c061d5e8b22f418e02`. Real public Eldoret lookup returned Dharma Road/Eldoret and nearby Winstar Hotel. Public tile returned valid PNG200; private reverse lookup path has no public proxy and returns404.
- Public APK download returned200 with Android package MIME,28,958,283bytes and SHA256 `a5007112a882b4c2b0ebeb75abbb3611bd6811dc61c239f7dfc643c045fbd968`. Release manifest200 and nonexistent APK404.

## Mobile installation boundary

Public APK is production-signed version1.1.0/code2, ARM64/API24+. The earlier connected Samsung received the separately signed update-compatible verification copy, preserving its old debug-signed app data. The production APK cannot replace an old debug-signed installation directly; preserve data during signing-identity migration. No phone was connected during this SSH deployment, so post-deployment phone behavior is not claimed. Restarting the existing verification app makes it use the now-updated public API.
