# Agrieldo Payroll Mobile Refresh Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refresh the Agrieldo Payroll mobile app with the official website palette, Home and primary tabs, a role-aware drawer, and the correct launcher name, then deliver a standalone APK on the connected phone.

**Architecture:** Add a small React Native theme module and shared visual controls, then update the existing application shell and workflow screens to use them. Keep API requests, forms, roles, and native workflows intact. Build the Android release variant to embed JavaScript and install it on the USB-connected phone.

**Tech Stack:** React Native 0.81.5, JavaScript/JSX, React Native StyleSheet, Android Gradle 8.14.3, Android SDK 36.

**Spec:** `docs/superpowers/specs/2026-11-23-payroll-mobile-refresh-design.md`

## Global Constraints

- Use the approved brand tokens exactly: ink `#132A39`, navy `#0D2434`, deep navy `#092033`, muted `#687682`, orange `#FAAD48`, orange dark `#EC9730`, off-white `#F9FAF9`, border `#E3E9E8`, green `#1C856B`.
- Preserve existing API paths, request payloads, role checks, payroll calculations, QR/location behavior, receipt/document flows, and security behavior.
- Bottom tabs are Home, Attendance, Leave, and Expenses; Profile and role-specific management pages belong in a drawer, with Sign out anchored at its bottom.
- Set both Android launcher and iOS display names to `Agrieldo Payroll`; keep the React Native component name and application ID unchanged.
- Build an Android release-variant APK that contains `assets/index.android.bundle`; keep the current hosted payroll API URL.
- Do not add or run a test suite unless the user requests it; verify the requested release build, package, install, and launch directly.

---

### Task 1: Add theme tokens and shared controls; set the app display name

**Files:**
- Create: `mobile/app/src/theme.js`
- Create: `mobile/app/src/ui/PayrollButton.jsx`
- Create: `mobile/app/src/ui/PayrollTextInput.jsx`
- Modify: `mobile/app/android/app/src/main/res/values/strings.xml`
- Modify: `mobile/app/ios/AgrieldoPayroll/Info.plist`

**Interfaces:**
- `theme.js` exports `colors`, `spacing`, `radii`, and a common `styles` object for screens/cards/labels/fields/records/errors.
- `PayrollButton` accepts `title`, `onPress`, `disabled`, `variant` (`primary`, `secondary`, or `danger`), `accessibilityLabel`, and `style`.
- `PayrollTextInput` forwards native `TextInput` props and applies the shared input treatment while allowing per-field styles.

- [ ] Define the approved nine color values and shared spacing/radius values in `theme.js`; export one common style object for page background, heading, card, label, record, input, error, and privacy-cover styles.
- [ ] Implement `PayrollButton` with `Pressable`, readable disabled/pressed states, and the three named variants; set accessibility role and label.
- [ ] Implement `PayrollTextInput` as a thin native `TextInput` wrapper that preserves all caller props and accessibility labels.
- [ ] Change Android `app_name` and iOS `CFBundleDisplayName` from placeholder text to `Agrieldo Payroll`; retain `CFBundleName`, package ID, and RN component name.

### Task 2: Build the Home dashboard, bottom tabs, and role-aware drawer

**Files:**
- Modify: `mobile/app/src/App.jsx`
- Create: `mobile/app/src/ui/PayrollNavigation.jsx`
- Create: `mobile/app/src/HomeDashboard.jsx`

**Interfaces:**
- `PayrollNavigation` accepts `activePage`, `availablePages`, `drawerOpen`, `organizationName`, `onNavigate`, `onOpenDrawer`, `onCloseDrawer`, `onSignOut`, `onLockApp`, and `busy`; it renders the four fixed bottom tabs, header menu affordance, selected organization context, and role-aware slide-out drawer with pinned Sign out.
- `HomeDashboard` accepts the existing `profile`, `summary`, `records`, `organization`, `busy`, and action callbacks; it does not make requests directly.

- [ ] Extract the Home summary, attendance shortcut, pay-history/P9 shortcuts, and role-appropriate quick links into `HomeDashboard`; keep requests and state ownership in `App.jsx`.
- [ ] Replace the wrapped page-button navigation with the persistent Home, Attendance, Leave, and Expenses bottom tabs.
- [ ] Add a slide-out drawer that lists Profile and the current role-permitted secondary pages; place Sign out at the bottom and keep Lock app separate.
- [ ] Keep Home as the default signed-in page and preserve ADMIN/HR organization selection and reset of summary/records on organization changes.
- [ ] Apply the shared tokens to sign-in, registration/recovery, PIN setup/unlock, privacy cover, app header, drawer, Home cards, and bottom tabs.

### Task 3: Apply the shared visual system to all existing workflow screens

**Files:**
- Modify: `mobile/app/src/AccountAccess.jsx`
- Modify: `mobile/app/src/Attendance.jsx`
- Modify: `mobile/app/src/Expenses.jsx`
- Modify: `mobile/app/src/Leave.jsx`
- Modify: `mobile/app/src/Management.jsx`
- Modify: `mobile/app/src/WorkSites.jsx`
- Modify: `mobile/app/src/App.jsx`
- Modify: `mobile/app/src/ui/PayrollNavigation.jsx`
- Modify: `mobile/app/src/theme.js` (shared input outline and common status/field/empty/record styles)

**Interfaces:**
- Workflow components continue receiving the existing `request`, `submit`, `busy`, `profile`, `openDocument`, and `styles` props.
- Replace native text inputs with `PayrollTextInput`, preserving the existing native props and `styles.input` caller style.
- Shared buttons retain the current `title`, `onPress`, and `disabled` call pattern; add only optional style variants.

- [ ] Replace native buttons with `PayrollButton` across workflow screens; mark submit/save/process actions primary, navigation/selection actions secondary, and reject/sign-out actions danger.
- [ ] Change the shared input outline to `colors.muted` for visibility on white surfaces while retaining `colors.border` for card/divider borders.
- [ ] Keep the current organization name visible in the global header for ADMIN/HR on every tab and drawer state; derive it from the current organization selection and update it immediately when switching.
- [ ] Apply common headings, form labels, text inputs, cards, record rows, status badges, loading indicators, empty states, and error feedback across Attendance, Leave, Expenses, Profile, employees, departments, payroll runs, HR accounts, Reports, Work sites, Billing, account access, and PIN flows.
- [ ] Preserve each screen's fields, payloads, endpoint paths, confirmations, role checks, and action callbacks while adjusting only layout and presentation.
- [ ] Ensure long forms and management records remain reachable by scrolling above the fixed bottom tabs, and that focused text fields are not covered by drawer/tab overlays.

### Task 4: Build and launch the standalone Android APK

**Files:**
- Output: `mobile/app/android/app/build/outputs/apk/release/app-release.apk`

**Interfaces:**
- The release APK keeps application ID `com.agrieldo.payroll` and the current API base URL.

- [ ] From `mobile/app/android`, run `./gradlew assembleRelease --no-daemon`.
- [ ] Confirm the APK contains `assets/index.android.bundle`, verify its signature, and read package metadata to confirm package ID and `Agrieldo Payroll` app label.
- [ ] Install/update the APK on the authorized USB-connected Android phone, launch it, and verify the process and foreground activity remain active without Metro.
- [ ] Inspect the installed screen for the approved colors, Home navigation, drawer access, and visible Sign out placement; record the APK path and device verification result.

## Plan self-review

- Spec coverage: Tasks 1–4 cover the brand system, Home and navigation, all listed screens, display names, standalone APK, and phone installation while preserving API behavior.
- Placeholder scan: no TBD/TODO or unnamed future steps remain.
- Interface consistency: `PayrollNavigation` uses app-owned navigation state; `HomeDashboard` receives data and callbacks; workflow components keep their current service props.
- Verification constraint: no test files or test-suite commands are included; the requested release build and device launch are the acceptance evidence.
