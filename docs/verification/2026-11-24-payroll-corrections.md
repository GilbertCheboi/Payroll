# Payroll corrections verification — 24 November 2026

The web source is in `/home/gilly/Documents/Payroll/frontend`. The current phone design and corrected backend source are in `/home/gilly/.codex/worktrees/9b35/Payroll` on `codex/payroll-mobile-refresh`. Existing uncommitted changes in that worktree were preserved. No Git commit or push was requested or performed.

## Changes

- New department/employee creation clears the form; editing remains explicit. Department lists and employee choices load every page.
- Employee creation supports Employee, HR, and Accountant roles with payroll profiles. Admin assigns roles. Existing HR/Accountant accounts can receive payroll details without duplicating accounts.
- The separate HR/accountant creation entries were removed from the mobile navigation/worksite screen. The web HR route leads to Employees.
- Staff can read their own attendance; Admin and HR can read a tenant-scoped, searchable daily roster. Staff cannot read other employees' payroll profiles.
- Leave cards show names, IDs, departments, dates, status, and current approved leave; privileged employees can request personal leave and cannot approve their own requests.
- API failures preserve field names, explain unavailable server features, and time out rather than leaving an indefinite request.

## Evidence

- 62 backend tests passed in an isolated SQLite test database inside the local backend container. API, PIN, error-message, and pagination tests passed.
- Web production build and Android arm64 release build passed; APK archive and signature verified.
- Independent review findings (payroll read access, missing-profile employee ID, invalid attendance dates) were fixed and re-reviewed.
- Hosted deployment: `/home/work/Documents/Accounting/images` on `agrieldo-work`. Backend and billing scheduler updated; frontend build published. Services healthy. Additive migrations `payroll.0012`, `payroll.0013`, and `users.0004` applied.
- Production verification successfully created departments, Employee/HR/Accountant staff, worksite, and expense draft, and checked role-aware attendance and leave. All verification records were rolled back in a database transaction; record counts were unchanged.
- Public worksite and expense routes now return authentication-required HTTP 401 instead of HTML HTTP 404. Public index references `index-DEuki_ve.js`.
- Updated standalone APK installed successfully on Samsung SM-A037F, serial `R9YRB05PYYD`, with app data preserved. Phone inspection confirmed loaded employee/role choices, all four departments with selection, all four employee attendance cards, and named currently-on-leave cards.

## Artifacts and rollback

- APK: `dist/Agrieldo-Payroll-corrected.apk` (arm64). SHA-256: `c9e31efbb7ad456418c770ce748aa8a4e328613d2478c03c1feef8ebbf31d7fa`.
- Previous APKs retained.
- Server backup directory: `/home/work/backups/payroll-corrections-20261124T051029Z` contains the pre-deployment database dump, source/environment archive, and web build.
- Previous running backend captured as image `payroll-before-corrections:20261124`.
- iOS native build was not run. No persistent production test employees, departments, sites, leave requests, or expense claims were left behind.
