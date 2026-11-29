
# Agrieldo Payroll – System Enhancement and Workflow Updates

## 1. General Instructions

Review the existing Agrieldo Payroll codebase, including the backend, web application, mobile application, database models, APIs, authentication, organization management and existing permission structures.

Implement the following enhancements while maintaining existing functionality and backward compatibility.

Maintain the Agrieldo brand identity throughout the application:

- Primary colour: Orange (#FFA500)
- Secondary colour: Dark Grey (#333333)
- Modern, clean and professional user interfaces.
- Consistent design across mobile and web applications.
- Responsive dashboards and pages.
- Organization-level data isolation.

Do not unnecessarily rebuild existing functional modules. Extend and improve the current implementation.

## 2. Attendance Management – QR Code and Geolocation

Update the attendance management module to support QR code-based attendance with geographical location tracking.

### 2.1 Employee Check-In and Check-Out

Employees should be able to:

- Scan an authorized organization QR code using the mobile application.
- Check in from any geographical location.
- Check out using the same attendance mechanism.
- View their attendance history.
- View their check-in and check-out locations.
- Submit a reason for working outside their designated workplace, where required by organization policy.

Do not restrict employees to the organization's geographical location by default, since employees may be working remotely, attending meetings or conducting field activities.

However, organizations should have an optional geofencing policy that administrators can enable.

### 2.2 Location Capture

When an employee checks in or checks out, capture:

- Latitude.
- Longitude.
- GPS accuracy.
- Date and time.
- Employee information.
- Department.
- Nearest identifiable landmark.
- Street or area name, where available.
- Check-in or check-out status.
- Whether the employee is within or outside their designated workplace.

Implement reverse geocoding and nearby landmark discovery using an appropriate mapping service.

For example:

**Employee:** Employee 001
**Department:** Finance
**Check-in:** 8:02 AM
**Location:** Near Boma Inn Hotel, Eldoret
**Status:** Checked In
**Work Location:** Outside Office

Clearly distinguish approximate landmarks from verified addresses.

Only capture employee locations during explicit attendance actions. Do not continuously track employees in the background.

### 2.3 Interactive Attendance Map

Make attendance cards clickable.

When an authorized manager or administrator taps an attendance card, open a detailed attendance view containing:

- Employee profile.
- Check-in and check-out times.
- Nearest landmark.
- Interactive map.
- Check-in location marker.
- Check-out location marker.
- GPS accuracy information.
- Total hours worked.
- Attendance status.
- Employee remarks.

Provide an option to open the location in Google Maps or another supported mapping application.

### 2.4 Attendance Dashboard

Enhance the attendance dashboard to display:

- Total employees.
- Employees present.
- Employees absent.
- Employees on leave.
- Employees who arrived late.
- Employees working outside the office.
- Employees who have checked out.
- Employees who have not checked out.
- Total working hours.

Provide filters by department, employee, date, branch, location and attendance status.

### 2.5 Attendance Security

Implement:

- Organization-specific signed QR codes.
- Configurable QR code expiry and rotation.
- Prevention of duplicate check-ins.
- Server-side timestamp validation.
- Location accuracy validation.
- Employee authentication before recording attendance.
- Audit logs for attendance adjustments.
- Flagging of suspicious attendance records for administrative review.

Do not automatically classify employees as absent or dishonest solely because their GPS location is unavailable or inaccurate. Provide an exception and correction workflow.

## 3. Leave Management Enhancements

Update the leave management module to introduce advance notice requirements and employee relief arrangements.

### 3.1 Seven-Day Advance Notice

Employees must submit planned leave requests at least seven calendar days before the intended leave start date.

Implement this validation on both the frontend and backend.

Display a clear validation message when the requirement is not met.

Example:

“Leave requests must be submitted at least seven days before the intended start date.”

The seven-day rule should be configurable at the organization level.

Emergency leave, sick leave and other legally protected or urgent leave categories should support appropriate exceptions.

### 3.2 Appointment of a Relieving Employee

When requesting planned leave, the employee must nominate another employee to handle their responsibilities during their absence.

The relieving employee must:

- Belong to the same organization.
- Belong to the same department.
- Have an active employment status.
- Not be on approved leave during the proposed period.
- Not be the employee submitting the request.

Include a searchable dropdown containing eligible employees.

Also include a handover notes field where the requesting employee can describe:

- Pending tasks.
- Outstanding responsibilities.
- Important assignments.
- Relevant handover instructions.

### 3.3 Relieving Employee Confirmation

The nominated relieving employee should receive a notification requesting confirmation of the proposed handover.

They should be able to accept or decline the appointment directly from the application.

If declined, the requesting employee should be notified and allowed to nominate another eligible employee.

For planned leave, the handover should normally be confirmed before final approval. Authorized HR officers should be able to handle documented exceptions.

### 3.4 Leave Approval Workflow

Support the following default workflow:

1. Employee submits leave request.
2. Relieving employee confirms appointment.
3. Department manager reviews and approves.
4. HR reviews the request and leave entitlement.
5. Employee receives final approval or rejection notification.
6. Approved leave is reflected in the leave calendar and attendance dashboard.

Allow organizations to configure their own leave approval hierarchy.

### 3.5 Leave Dashboard

Display:

- Pending leave requests.
- Approved leave requests.
- Rejected leave requests.
- Employees currently on leave.
- Upcoming leave.
- Remaining leave balances.
- Relieving employee assignments.
- Departmental leave calendar.
- Overlapping leave requests.
- Requests awaiting handover confirmation.

## 4. Expense Management – Multi-Level Approval Workflow

Redesign the expense management module to support a structured financial approval and reimbursement process.

The entire approval process must be accessible from both the web and mobile applications.

### 4.1 Required Organization Roles

Introduce or extend the existing role-based permission system to support:

- Employee / Expense Initiator.
- Accountant.
- Finance Manager.
- General Manager.
- Director.
- HR Manager.
- Department Manager.
- Organization Administrator.

The organization administrator must be able to create users and assign these roles from the administration dashboard.

An employee may hold multiple authorized roles where permitted by organizational policy, but the system must enforce appropriate separation of duties.

A Director or Finance Manager should be able to use the application as an approver even when they are not included in the organization's payroll.

### 4.2 Expense Initiation

An employee should be able to submit an expense containing:

- Expense title.
- Expense category.
- Description and justification.
- Amount.
- Currency.
- Department.
- Branch.
- Cost centre.
- Expense date.
- Payment or reimbursement details.
- Receipt or invoice attachments.
- Supporting documents.
- Additional remarks.

Support expense drafts before submission.

Generate a unique expense reference number upon submission.

### 4.3 Mandatory Approval Hierarchy

Implement the following default sequential approval workflow:

**Expense Initiator → Accountant → Finance Manager → General Manager → Director → Accountant (Reimbursement)**

Every required approval must be completed before an expense can be reimbursed.

No approval stage should be skipped without an explicitly configured and authorized exception.

### Stage 1: Expense Initiation

The employee creates and submits the expense.

All assigned approvers receive a notification informing them that a new expense has been initiated.

However, only the accountant can take action at this stage.

### Stage 2: Accountant Verification

The accountant reviews:

- Receipts and supporting documents.
- Expense amount.
- Expense classification.
- Supporting justification.
- Accounting accuracy.

The accountant can:

- Verify and forward.
- Reject.
- Return for correction.
- Request additional documentation.

Once verified, the expense moves to the Finance Manager.

### Stage 3: Finance Manager Approval

The Finance Manager reviews:

- Budget availability.
- Financial justification.
- Departmental expenditure.
- Financial policy compliance.

The Finance Manager can approve, reject or return the expense for correction.

Once approved, the expense moves to the General Manager.

### Stage 4: General Manager Approval

The General Manager reviews:

- Operational necessity.
- Organizational relevance.
- Business justification.

Once approved, the expense moves to the Director.

### Stage 5: Director Approval

The Director provides final authorization.

Once approved, the expense returns to the accountant for reimbursement.

Director approval must not automatically mark the expense as paid.

### Stage 6: Accountant Reimbursement

The accountant receives a notification that the expense has been fully approved and is awaiting reimbursement.

The accountant records:

- Amount reimbursed.
- Payment method.
- Transaction reference.
- Payment date.
- Payment proof or attachment.
- Reimbursement remarks.

After successful payment confirmation, the expense is marked as reimbursed.

The expense initiator receives a reimbursement notification.

### 4.4 Expense Statuses

Support clearly defined workflow states:

- Draft.
- Submitted.
- Awaiting Accountant Verification.
- Awaiting Finance Manager Approval.
- Awaiting General Manager Approval.
- Awaiting Director Approval.
- Approved – Awaiting Reimbursement.
- Reimbursement in Progress.
- Reimbursed.
- Returned for Correction.
- Rejected.
- Cancelled.

Enforce all state transitions on the backend.

Material changes to amounts, payment details or supporting information after approval must invalidate the affected approvals and restart the appropriate approval stages.

### 4.5 Expense Approval Timeline

Every expense must have a visual approval timeline showing:

- Approval stages.
- Assigned approvers.
- Current approval stage.
- Completed approvals.
- Pending approvals.
- Approval dates and times.
- Rejections.
- Approval comments.
- Reimbursement information.

Allow the expense initiator and authorized approvers to track the progress of the expense in real time.

### 4.6 Configurable Approval Workflows

Although the six-stage workflow above is the default, allow organization administrators to configure workflows based on:

- Expense category.
- Expense amount.
- Department.
- Branch.
- Organization structure.
- Required approval roles.

Support authorized temporary delegation when an approver is unavailable.

Do not permit silent approval bypasses, unauthorized self-approval or approval actions from users outside the organization.

### 4.7 Expense Dashboard

Create role-specific expense dashboards displaying:

- Total expenses.
- Expenses pending my approval.
- Expenses awaiting accountant verification.
- Expenses awaiting Finance Manager approval.
- Expenses awaiting General Manager approval.
- Expenses awaiting Director approval.
- Approved expenses awaiting reimbursement.
- Reimbursed expenses.
- Rejected expenses.
- Monthly expenditure.
- Expenditure by department.
- Expenditure by category.
- Outstanding reimbursement amounts.
- Average approval turnaround time.

## 5. Unified Notification System

Implement a centralized notification system across Agrieldo Payroll.

Use Firebase Cloud Messaging (FCM) for push notifications and maintain persistent in-app notifications in the database.

Notifications should be accessible on mobile and web, where supported.

### 5.1 Attendance Notifications

Support configurable notifications for:

- Successful check-in.
- Successful check-out.
- Missed check-out.
- Late attendance.
- Attendance exceptions.
- Attendance correction requests and decisions.

### 5.2 Leave Notifications

Send notifications when:

- A leave request is submitted.
- An employee is nominated as a relieving employee.
- The relieving employee accepts or declines.
- A leave request requires manager approval.
- A leave request requires HR approval.
- A leave request is approved.
- A leave request is rejected.
- A leave request is returned for correction.
- An approved leave period is approaching.
- An employee is expected to resume work.

### 5.3 Payroll Notifications

When payroll is successfully processed, finalized and released by an authorized user:

- Generate employee payslips.
- Make payslips available in the employee portal.
- Notify each affected employee that their payslip is ready.
- Allow employees to tap the notification and open their payslip.
- Allow employees to view and download their payslip securely.

Do not send employee payslip notifications for draft or failed payroll runs.

Example notification:

**Your Payslip Is Ready**

Your November 2026 payslip is now available. Open Agrieldo Payroll to view or download it.

Do not expose salary amounts or other confidential payroll information in lock-screen notifications.

### 5.4 Expense Notifications

Send notifications when:

- A new expense is initiated.
- An expense requires accountant verification.
- An expense requires Finance Manager approval.
- An expense requires General Manager approval.
- An expense requires Director approval.
- An expense is approved at any stage.
- An expense is rejected.
- An expense is returned for correction.
- An expense is fully approved.
- An expense is awaiting reimbursement.
- An expense is reimbursed.
- An approval has remained pending beyond a configured period.

All assigned approvers should receive an informational notification when an expense is initially submitted.

Subsequent actionable notifications should be sent to the approver responsible for the current stage.

### 5.5 Notification Centre

Create a centralized notification centre containing:

- Notification bell in the web application.
- Notification icon in the mobile application.
- Unread notification counter.
- Read and unread notifications.
- Mark as read.
- Mark all as read.
- Notification history.
- Category filters.
- Notification preferences.
- Action-required indicators.
- Deep links to the relevant expense, leave request, attendance record or payslip.

When users tap a notification, navigate directly to the relevant record after authentication and permission verification.

### 5.6 Firebase Integration

You have my authorization to access my Firebase account for the purpose of configuring Agrieldo Payroll notifications, subject to the available account access and authentication tools.

Perform the following:

1. Inspect the existing Firebase configuration.
2. Identify the correct Agrieldo Payroll Firebase project.
3. Configure Firebase Cloud Messaging.
4. Configure the required Android, iOS and web integrations, where applicable.
5. Implement secure backend integration using the Firebase Admin SDK and FCM HTTP v1.
6. Register and manage employee device tokens.
7. Support multiple devices per employee.
8. Handle expired and invalid device tokens.
9. Handle notification permissions.
10. Implement foreground and background notification handling.
11. Implement notification deep linking.
12. Test notification delivery across supported platforms.

If interactive authentication is required, request that I complete the login through the official authentication flow.

Do not request passwords, expose service account credentials, commit private keys to GitHub or modify unrelated Firebase projects.

Keep all sensitive credentials in secure environment variables or an appropriate secrets manager.

Implement background notification processing using the existing task queue or introduce a suitable reliable task queue if one does not exist.

Include retry mechanisms, delivery logs and duplicate notification prevention.

## 6. Approval Centre

Introduce a dedicated Approval Centre for managers, accountants, directors and other authorized approvers.

The Approval Centre should consolidate:

- Expense approvals.
- Leave approvals.
- Attendance correction requests.
- Other existing approval workflows.

Include:

- Pending My Approval.
- Upcoming Approvals.
- Completed Approvals.
- Returned Requests.
- Rejected Requests.
- Overdue Approvals.
- Search and filters.

Approvers should be able to review supporting information and approve or reject requests directly within the application.

Always enforce backend permissions regardless of what is displayed in the frontend.

## 7. Organization Administration

Enhance the organization administration module to support:

- User creation and invitations.
- Role assignment.
- Department assignment.
- Branch assignment.
- Reporting hierarchy.
- Approval authority configuration.
- Approval delegation.
- Approval workflow configuration.
- Attendance policy configuration.
- Leave policy configuration.
- Notification preferences.
- User activation and deactivation.

Separate user accounts, employee profiles and organizational role assignments so that authorized non-payroll users, including directors and external accountants, can participate in workflows without automatically becoming salaried employees.

Each organization must manage its own users, policies, approval workflows and records independently.

## 8. Security, Audit and Data Protection

Maintain a comprehensive audit trail for sensitive operations, including:

- Attendance submissions and corrections.
- Leave submissions and approvals.
- Expense submissions and approvals.
- Expense modifications.
- Reimbursement confirmations.
- Payroll processing and release.
- Role and permission changes.
- Approval delegation.

Audit logs should record the responsible user, action, previous state, new state, date and time.

Implement:

- Organization-level data isolation.
- Role-based access control.
- Object-level permissions.
- Secure document storage.
- Confidential payroll access.
- Transactional approval processing.
- Prevention of duplicate reimbursements.
- Appropriate data retention policies.
- Employee location privacy controls.

Design the processing of employee personal and geographical information with consideration for Kenya's Data Protection Act and applicable employment requirements.

## 9. Implementation Requirements

Before implementation:

- Review the existing architecture.
- Identify reusable models, APIs, components and services.
- Identify affected database tables.
- Prepare an implementation plan.
- Identify necessary database migrations and dependencies.

Proceed with implementation across the backend, web application and mobile application.

Ensure:

- Existing functionality is preserved.
- Existing records remain accessible.
- Database migrations are non-destructive.
- Approval workflows are enforced server-side.
- Concurrent approval attempts cannot corrupt workflow states.
- All interfaces follow Agrieldo branding.
- Loading, empty and error states are handled correctly.
- Notification delivery failures do not corrupt business transactions.
- Appropriate automated tests are included.

Test the complete attendance, leave, expense, reimbursement and payroll notification workflows.

At the end of implementation, provide a summary of:

- Features implemented.
- Files created or modified.
- Database migrations.
- New and updated API endpoints.
- Firebase configuration.
- Environment variables required.
- Test results.
- Outstanding issues.
- Deployment instructions.

The objective is to transform Agrieldo Payroll from a traditional payroll management system into a comprehensive workforce management, financial approval and organizational operations platform.
