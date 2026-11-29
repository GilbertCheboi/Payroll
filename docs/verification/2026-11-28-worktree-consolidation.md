# Payroll checkout consolidation — 28 November 2026

The user explicitly requested one working tree at `/home/gilly/Documents/Payroll`.
It now contains the current implementation on `codex/payroll-mobile-refresh`,
HEAD `9b3650266f64a1aff511e82ee7714d9cf2c73098`.

The previous linked worktree at `/home/gilly/.codex/worktrees/9b35/Payroll`
was removed after all 58,513 transferred files passed SHA256 or symlink checks.
`git worktree list --porcelain` now reports only the canonical checkout.
The original main branch reference remains available; no commit or push was made.

The older canonical checkout was saved in the user-only recovery archive
`/home/gilly/Documents/Payroll-recovery-20261128-before-consolidation.tar.gz`.
Its 41,512 regular files and hard links/symlinks were checked against the originals,
with no missing or mismatched files. Initial tar directory-change warning prompted
full verification before overwriting anything. The archive is outside Git.

Unique older pagination/employee-form changes were merged into App, Departments
and Employees. Missing source helpers, the original requirements document and
verification notes were retained. Overlapping branding/navigation uses the newer
implementation; old variants remain recoverable from the archive. Both root and
backend environment files had identical contents across the checkouts.

After transfer: Vite production build succeeded into
`/tmp/agrieldo-consolidated-web`; workforce helper check passed; mobile JavaScript
suite passed all 29 tests. The existing large bundle warning remains. These checks
verify the consolidation, not completion or production deployment of the workforce
platform. Temporary QA processes using the removed path were stopped.
