import React, { useCallback, useEffect, useState } from "react";
import API from "./api";
import Layout from "./components/Layout";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Signup from "./pages/Signup";
import Dashboard from "./pages/Dashboard";
import Employees from "./pages/Employees";
import Departments from "./pages/Departments";
import HRManagement from "./pages/HRManagement";
import Payroll from "./pages/Payroll";
import Profile from "./pages/Profile";
import Payslip from "./pages/Payslip";
import P9Certificate from "./pages/P9Certificate.jsx";
import Reports from "./pages/Reports.jsx";
import Billing from "./pages/Billing.jsx";
import WorkforceLeave from "./pages/WorkforceLeave.jsx";
import {leaveTarget} from "./leave.mjs";
import PasswordReset from "./pages/PasswordReset.jsx";
import OrganizationAdmin from "./pages/OrganizationAdmin.jsx";
import Attendance from "./pages/Attendance.jsx";
import {attendanceTarget} from "./attendance.mjs";
import Notifications from "./pages/Notifications.jsx";
import Expenses from "./pages/Expenses.jsx";
import ApprovalCentre from "./pages/ApprovalCentre.jsx";
import {financeTarget} from "./finance.mjs";
import AcceptInvitation from "./pages/AcceptInvitation.jsx";
import { registerBrowserPush, revokeLocalPush } from "./push";
import { rolesForProfile } from "./workforce.mjs";

export default function App() {
  const resetHash = window.location.hash;
  const notificationId = new URLSearchParams(resetHash.startsWith("#notification=") ? resetHash.slice(1) : "").get("notification");
  const resetParams = new URLSearchParams(
    resetHash.startsWith("#reset?")
      ? resetHash.slice("#reset?".length)
      : "",
  );
  const resetUid = resetParams.get("uid") || "";
  const resetToken = resetParams.get("token") || "";
  const hasResetLink = Boolean(resetUid && resetToken);
  const [isAuth, setIsAuth] = useState(
    () => !hasResetLink && Boolean(localStorage.getItem("access_token")),
  );
  const [view, setView] = useState(() =>
    hasResetLink
      ? "reset-password"
      : localStorage.getItem("access_token")
        ? (notificationId ? "notifications" : "dashboard")
        : "landing",
  );
  const [userRole, setUserRole] = useState(
    localStorage.getItem("user_role") || "EMPLOYEE",
  );
  const [organizations, setOrganizations] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("organizations") || "[]");
    } catch {
      return [];
    }
  });
  const [themeColor, setThemeColor] = useState(
    () => localStorage.getItem("organization_theme_color") || "#10b981",
  );
  const [passwordResetSession, setPasswordResetSession] = useState(false);
  const [attendanceSelection, setAttendanceSelection] = useState(null);
  const [leaveSelection, setLeaveSelection] = useState(null);
  const [expenseSelection,setExpenseSelection]=useState(null);
  const [payslipSelection,setPayslipSelection]=useState(null);
  const [hasProfile, setHasProfile] = useState(false);
  const [orgRoles, setOrgRoles] = useState(null);
  const [profileError, setProfileError] = useState("");
  const [unread, setUnread] = useState(0);
  const refreshUnread = useCallback(async () => {
    try { const response = await API.get("notifications/unread-count/"); setUnread(response.data.count); }
    catch { setUnread(null); }
  }, []);
  useEffect(() => {
    if (!isAuth || passwordResetSession) return;
    let cancelled = false;
    setOrgRoles(null); setProfileError("");
    API.get("accounts/me/").then(response => {
      if (!cancelled) {setBillingChecked(false); setOrgRoles(rolesForProfile(response.data)); setHasProfile(Boolean(response.data.payroll_profile)); refreshUnread();}
    }).catch(() => { if (!cancelled) setProfileError("Unable to verify organization access. Please reload and try again."); });
    return () => { cancelled = true; };
  }, [isAuth, passwordResetSession, refreshUnread]);

  useEffect(() => {
    if (!isAuth || passwordResetSession || !orgRoles || typeof Notification === "undefined" || Notification.permission !== "granted" || !localStorage.getItem("workforce_push_device_id")) return;
    let stop; let cancelled = false;
    API.get("notifications/config/").then(({data}) => registerBrowserPush(data, refreshUnread)).then(unsubscribe => { if(cancelled) unsubscribe(); else stop=unsubscribe; }).catch(() => {});
    return () => {cancelled=true; stop?.();};
  }, [isAuth, passwordResetSession, orgRoles, refreshUnread]);
  const [billingLocked, setBillingLocked] = useState(false);
  const [billingChecked, setBillingChecked] = useState(false);

  useEffect(() => {
    if (hasResetLink) {
      localStorage.removeItem("access_token");
      localStorage.removeItem("refresh_token");
    }
  }, [hasResetLink]);

  const refreshBillingLock = useCallback(async () => {
    if (passwordResetSession) {
      setBillingLocked(false);
      setBillingChecked(true);
      return;
    }
    if (!isAuth || !orgRoles?.includes("ADMIN")) {
      setBillingLocked(false);
      setBillingChecked(true);
      return;
    }

    try {
      const response = await API.get("billing/");
      const nextLocked = Boolean(response.data.billing_overdue);
      setBillingLocked(nextLocked);
      if (nextLocked && view !== "billing") {
        setView("billing");
      }
    } catch (error) {
      setBillingLocked(false);
      console.warn("Unable to check billing state.", error);
    } finally {
      setBillingChecked(true);
    }
  }, [isAuth, passwordResetSession, orgRoles, view]);

  useEffect(() => {
    document.documentElement.style.setProperty("--accent", themeColor);
    document.documentElement.style.setProperty("--accent-hover", themeColor);
    document.documentElement.style.setProperty(
      "--accent-bg",
      `color-mix(in srgb, ${themeColor} 14%, transparent)`,
    );
    document.documentElement.style.setProperty(
      "--accent-border",
      `color-mix(in srgb, ${themeColor} 55%, transparent)`,
    );
  }, [themeColor]);

  useEffect(() => {
    if (isAuth) {
      refreshBillingLock();
    }
  }, [isAuth, refreshBillingLock]);

  useEffect(() => {
    setBillingChecked(false);
  }, [userRole]);

  const handleSuccess = (role, availableOrganizations = []) => {
    setIsAuth(true);
    setView(notificationId ? "notifications" : "dashboard");
    setUserRole(role || "EMPLOYEE");
    setBillingChecked(false);
    setOrganizations(availableOrganizations);
    if (availableOrganizations[0]?.theme_color) {
      localStorage.setItem(
        "organization_theme_color",
        availableOrganizations[0].theme_color,
      );
      setThemeColor(availableOrganizations[0].theme_color);
    }
  };

  const handleLogout = async () => {
    try { await revokeLocalPush(); } catch { /* Local delivery is disabled before remote cleanup. */ }
    setOrgRoles(null);
    localStorage.removeItem("access_token");
    localStorage.removeItem("refresh_token");
    localStorage.removeItem("organization_name");
    localStorage.removeItem("organization_id");
    localStorage.removeItem("organizations");
    localStorage.removeItem("organization_theme_color");
    localStorage.removeItem("user_role");
    setIsAuth(false);
    setUserRole("EMPLOYEE");
    setPasswordResetSession(false);
    setView("login");
    setBillingChecked(false);
  };

  const handlePhoneResetVerified = async (accessToken) => {
    [
      "access_token",
      "refresh_token",
      "organization_name",
      "organization_id",
      "organizations",
      "organization_theme_color",
      "user_role",
    ].forEach((key) => localStorage.removeItem(key));
    localStorage.setItem("access_token", accessToken);
    try {
      const response = await API.get("accounts/me/");
      const profile = response.data;
      const availableOrganizations = profile.organizations || [];
      localStorage.setItem("organizations", JSON.stringify(availableOrganizations));
      if (profile.organization_name) {
        localStorage.setItem("organization_name", profile.organization_name);
      }
      if (availableOrganizations[0]?.id) {
        localStorage.setItem(
          "organization_id",
          String(availableOrganizations[0].id),
        );
        localStorage.setItem(
          "organization_name",
          availableOrganizations[0].name,
        );
        localStorage.setItem(
          "organization_theme_color",
          availableOrganizations[0].theme_color || "#10b981",
        );
        setThemeColor(availableOrganizations[0].theme_color || "#10b981");
      }
      if (profile.role) {
        localStorage.setItem("user_role", profile.role);
      }
      setOrganizations(availableOrganizations);
      setUserRole(profile.role || "EMPLOYEE");
      setPasswordResetSession(true);
      setBillingLocked(false);
      setBillingChecked(true);
      setIsAuth(true);
      setView("profile");
    } catch (error) {
      localStorage.removeItem("access_token");
      console.error("Unable to open profile after phone verification.", error);
      throw error;
    }
  };

  const clearPasswordResetLink = () => {
    window.history.replaceState({}, document.title, window.location.pathname);
    setView("login");
  };

  if (view === "forgot-password") {
    return (
      <PasswordReset
        mode="request"
        onBack={() => setView("login")}
        onPhoneVerified={handlePhoneResetVerified}
      />
    );
  }

  if (view === "reset-password") {
    return (
      <PasswordReset
        mode="confirm"
        uid={resetUid}
        token={resetToken}
        onBack={clearPasswordResetLink}
        onCompleted={clearPasswordResetLink}
      />
    );
  }

  if (passwordResetSession) {
    return (
      <Profile
        passwordResetMode
        onPasswordResetComplete={handleLogout}
      />
    );
  }

  if (!isAuth) {
    if (view === "login")
      return (
        <Login
          onSuccess={handleSuccess}
          onBack={() => setView("landing")}
          onForgotPassword={() => setView("forgot-password")}
        />
      );
    if (view === "signup")
      return (
        <Signup onSuccess={handleSuccess} onBack={() => setView("landing")} />
      );
    return (
      <Landing
        onLogin={() => setView("login")}
        onGetStarted={() => setView("signup")}
      />
    );
  }

  if (profileError) return <div role="alert" className="p-8 text-red-300">{profileError}</div>;
  if (!orgRoles) return <div className="p-8 text-slate-300">Checking organization access…</div>;
  const effectiveRole = orgRoles.includes("ADMIN") ? "ADMIN" : orgRoles.includes("HR") ? "HR" : orgRoles.includes("EMPLOYEE") ? "EMPLOYEE" : (orgRoles[0] || "");

  if (orgRoles.includes("ADMIN") && !billingChecked) {
    return <div className="min-h-screen bg-slate-950 p-8 text-slate-300">Checking billing status…</div>;
  }

  const openApprovalTarget = async (kind,id) => {
    if(kind==='expense' && /^\d+$/.test(String(id))){await API.get(`expenses/${id}/`);setExpenseSelection(String(id));setView('expenses');return}
    if(kind==='leave' && /^\d+$/.test(String(id))){await API.get(`leaves/${id}/`);setLeaveSelection(String(id));setView('leaves');return}
    const attendance=attendanceTarget('attendance_review',id);
    if(kind==='attendance'&&attendance){await API.get(`attendance/reviews/${attendance.id}/`);setAttendanceSelection(attendance);setView('attendance');return}
    throw new Error('This request is unavailable.');
  };
  const openNotificationTarget = async (notification) => {
    const expenseId=financeTarget(notification.target_type,notification.target_id);
    if(expenseId)return openApprovalTarget('expense',expenseId);
    if(notification.target_type==='payroll_record'&&/^\d+$/.test(String(notification.target_id))){await API.get(`payroll-records/${notification.target_id}/`);setPayslipSelection(String(notification.target_id));setView('payslip');return}
    if(notification.target_type==='leave_entitlement'){setView('leaves');return}

    const leaveId = leaveTarget(notification.target_type, notification.target_id);
    if (leaveId) { await API.get(`leaves/${encodeURIComponent(leaveId)}/`); setLeaveSelection(leaveId); setView("leaves"); return; }
    const target = attendanceTarget(notification.target_type, notification.target_id);
    if (!target) throw new Error("This record type is not connected yet.");
    const path = target.type === "shift" ? `attendance/shifts/${encodeURIComponent(target.id)}/` : `attendance/reviews/${encodeURIComponent(target.id)}/`;
    await API.get(path);
    setAttendanceSelection(target);
    setView("attendance");
  };

  const renderView = () => {
    const allowed = {"organization-admin": orgRoles.includes("ADMIN"), billing: orgRoles.includes("ADMIN"), payroll: orgRoles.some(r => ["ADMIN","HR"].includes(r)), reports: orgRoles.some(r => ["ADMIN","HR"].includes(r)), employees: orgRoles.some(r => ["ADMIN","HR"].includes(r)), departments: orgRoles.some(r => ["ADMIN","HR"].includes(r)), hr: orgRoles.some(r => ["ADMIN","HR"].includes(r)), payslip: hasProfile, P9: hasProfile, leaves: orgRoles.length > 0};
    if (Object.hasOwn(allowed, view) && !allowed[view]) return <div className="text-slate-300">This page is not available for your organization role.</div>;
    if (billingLocked && view !== "billing") {
      return <Billing />;
    }

    switch (view) {
      case "dashboard":
        return orgRoles.some(r => ["ADMIN","HR","EMPLOYEE"].includes(r)) ? <Dashboard userRole={effectiveRole} onNavigate={setView} /> : <Notifications notificationId={notificationId} onCountChanged={refreshUnread} onOpenTarget={openNotificationTarget} />;
      case "expenses":
        return <Expenses target={expenseSelection} onTargetHandled={()=>setExpenseSelection(null)}/>;
      case "approvals":
        return <ApprovalCentre onOpen={openApprovalTarget}/>;
      case "attendance":
        return <Attendance roles={orgRoles} target={attendanceSelection} onTargetHandled={() => setAttendanceSelection(null)} />;
      case "notifications":
        return <Notifications notificationId={notificationId} onCountChanged={refreshUnread} onOpenTarget={openNotificationTarget} />;
      case "accept-invitation":
        return <AcceptInvitation />;
      case "organization-admin":
        return <OrganizationAdmin />;
      case "profile":
        return (
          <Profile
            onOrganizationChanged={handleThemeChanged}
            passwordResetMode={passwordResetSession}
            onPasswordResetComplete={handleLogout}
          />
        );
      case "settings":
        return <Profile settingsMode onOrganizationChanged={handleThemeChanged} />;
      case "payslip":
        return <Payslip target={payslipSelection} onTargetHandled={()=>setPayslipSelection(null)}/>;
      case "payroll":
        return <Payroll />;
      case "employees":
        return <Employees />;
      case "departments":
        return <Departments />;
      case "hr":
        return <Employees />;
      case "P9":
        return <P9Certificate />;
      case "reports":
        return <Reports />;
      case "billing":
        return orgRoles.includes("ADMIN") ? <Billing /> : <Dashboard userRole={userRole} />;
      case "leaves":
        return <WorkforceLeave roles={orgRoles} hasProfile={hasProfile} target={leaveSelection} onTargetHandled={() => setLeaveSelection(null)} />;
      default:
        return <Notifications notificationId={notificationId} onCountChanged={refreshUnread} onOpenTarget={openNotificationTarget} />;
    }
  };

  const organizationName =
    localStorage.getItem("organization_name") || "PayrollMatrix";
  const organizationId =
    localStorage.getItem("organization_id") || organizations[0]?.id;

  const handleOrganizationChange = (nextOrganizationId) => {
    const selected = organizations.find(
      (organization) => String(organization.id) === String(nextOrganizationId),
    );
    if (!selected) return;
    localStorage.setItem("organization_id", String(selected.id));
    localStorage.setItem("organization_name", selected.name);
    localStorage.setItem(
      "organization_theme_color",
      selected.theme_color || "#10b981",
    );
    setThemeColor(selected.theme_color || "#10b981");
    window.location.reload();
  };

  const handleThemeChanged = (updatedOrganization) => {
    const nextOrganizations = organizations.map((organization) =>
      String(organization.id) === String(updatedOrganization.id)
        ? { ...organization, ...updatedOrganization }
        : organization,
    );
    setOrganizations(nextOrganizations);
    localStorage.setItem("organizations", JSON.stringify(nextOrganizations));
    if (
      String(updatedOrganization.id) === localStorage.getItem("organization_id")
    ) {
      localStorage.setItem("organization_name", updatedOrganization.name);
      localStorage.setItem("organization_theme_color", updatedOrganization.theme_color);
      setThemeColor(updatedOrganization.theme_color);
    }
  };

  return (
    <Layout
      onNavigate={(k) => {
        if (billingLocked && k !== "billing") {
          setView("billing");
          return;
        }
        setView(k);
      }}
      active={view}
      onLogout={handleLogout}
      orgName={organizationName}
      userRole={effectiveRole}
      orgRoles={orgRoles}
      unread={unread}
      organizations={organizations}
      organizationId={organizationId}
      onOrganizationChange={handleOrganizationChange}
      themeColor={themeColor}
      billingLocked={billingLocked}
    >
      {renderView()}
    </Layout>
  );
}
