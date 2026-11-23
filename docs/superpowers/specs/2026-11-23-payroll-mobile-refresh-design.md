# Agrieldo Payroll Mobile Refresh

## Goal

Give the existing React Native payroll app a modern, consistent mobile interface that follows the Agrieldo website palette, adds a clear Home tab, and makes primary and role-specific screens easy to reach. Preserve current payroll, attendance, leave, expense, account, and management behavior.

## Brand system

Use the palette observed on [www.agrieldo.com](https://www.agrieldo.com/) and supplied by the user:

| Token | Value | Use |
| --- | --- | --- |
| Ink | `#132A39` | Main text and strong contrast |
| Navy | `#0D2434` | Primary dark surfaces |
| Navy deep | `#092033` | Dark header and selected/hero surfaces |
| Muted | `#687682` | Secondary text |
| Orange | `#FAAD48` | Primary actions and highlights |
| Orange dark | `#EC9730` | Pressed/emphasized orange actions |
| Off-white | `#F9FAF9` | Main page background |
| Border | `#E3E9E8` | Dividers and field/card borders |
| Green | `#1C856B` | Positive states and secondary brand accents |

Use readable contrast, restrained shadows, rounded cards, and consistent spacing. Do not use the existing blue mobile styling or coral web CSS fallback. Keep the organization theme-color field editable in Profile, but use the Agrieldo palette consistently for the product interface.

## Navigation and Home

- Replace the scattered page buttons with a persistent bottom tab bar: **Home**, **Attendance**, **Leave**, and **Expenses**.
- Add a header menu button that opens a role-aware slide-out drawer.
- Put **Profile** and existing secondary destinations in the drawer: Employees, Departments, Payroll runs, Reports, HR accounts, Work sites and access, and Billing as permitted by the signed-in role.
- Anchor **Sign out** at the bottom of the drawer. Keep Lock app available as a separate security action.
- Make Home the default signed-in tab. It presents the user's greeting, available payroll overview metrics, attendance shortcut/status, pay-history/P9 shortcuts, and role-appropriate links using existing API data and requests.
- Keep organization selection available to ADMIN/HR and retain the current selection/reset behavior.

## Screen styling and behavior

Apply the same layout and component language across sign-in, registration/recovery, PIN setup/unlock, Home, Attendance, Leave, Expenses, Profile, employee/department/payroll/HR management, Reports, Work sites, and Billing. Use consistent typography, inputs, buttons, cards, status badges, loading feedback, empty states, and error messages. Preserve current endpoint paths, payloads, role restrictions, QR/location/receipt/document flows, and form actions; this work changes presentation and navigation only.

## App name and APK

- Set Android launcher label and iOS display name to **Agrieldo Payroll**. The React Native component name and application identifier remain unchanged.
- Build an Android release-variant APK so the JavaScript bundle is packaged and it does not depend on Metro at launch.
- Install and launch the APK on the currently connected Android phone. The app keeps its existing hosted API URL unless the user separately requests a local-backend build.

## Acceptance checks

- The Home tab is visible and selected after sign-in; bottom tabs and drawer destinations navigate to the existing screens.
- Drawer visibility follows current ADMIN/HR/ACCOUNTANT/EMPLOYEE permissions, and Sign out remains at the bottom.
- Existing screen actions still call the same APIs and retain their role-specific behavior.
- Agrieldo colors are consistent across all screens and text/actions remain legible.
- Android and iOS display-name values are **Agrieldo Payroll**.
- The release APK contains the React Native bundle, verifies successfully, installs, and opens on the connected phone without Metro.

## Implementation boundaries

No backend, database, API contract, authentication, payroll calculation, or production deployment changes are included. The local web/API stack remains separate from the mobile app's configured hosted API.
