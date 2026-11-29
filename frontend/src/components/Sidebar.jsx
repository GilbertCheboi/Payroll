import BrandLogo from "./BrandLogo";
import React from "react";
import { navigationForRoles } from "../workforce.mjs";

export default function Sidebar({
  onNavigate,
  active,
  onLogout,
  orgName,
  userRole,
  orgRoles,
  organizations,
  onOrganizationChange,
  organizationId,
  mobile = false,
  onClose,
  billingLocked = false,
}) {
  const items = billingLocked ? [{ key: "billing", label: "Billing" }] : navigationForRoles(orgRoles || []);

  return (
    <aside
      className={mobile
        ? "fixed left-0 top-0 z-50 flex h-dvh w-72 max-w-[85vw] flex-col overflow-hidden border-r bg-slate-900 p-4 pb-[calc(1rem+env(safe-area-inset-bottom))] md:hidden"
        : "sticky top-0 hidden h-screen w-64 shrink-0 flex-col overflow-hidden border-r bg-slate-900 p-4 md:flex"}
      style={{
        borderColor: "var(--accent-border)",
        boxShadow: "inset -4px 0 0 var(--accent-bg)",
      }}
    >
      <div className="mb-6 shrink-0">
        {mobile && (
          <button
            type="button"
            onClick={onClose}
            className="mb-4 rounded p-2 text-slate-300 hover:bg-slate-800 hover:text-white"
            aria-label="Close navigation menu"
          >
            X
          </button>
        )}
        <BrandLogo size={48} />
        <div className="mt-4">
          <p className="text-xs text-slate-500 uppercase tracking-[0.24em] mb-1">
            Organization
          </p>
          {organizations?.length > 1 ? (
            <select
              value={organizationId || ""}
              onChange={(event) => onOrganizationChange?.(event.target.value)}
              className="mt-1 w-full rounded border border-slate-700 bg-slate-800 px-2 py-2 text-sm font-semibold text-white outline-none"
              style={{ borderColor: "var(--accent)" }}
              aria-label="Select organization"
            >
              {organizations.map((organization) => (
                <option key={organization.id} value={organization.id}>
                  {organization.name}
                </option>
              ))}
            </select>
          ) : (
            <h2 className="text-lg font-bold text-white leading-tight">
              {orgName || "Agrieldo Payroll"}
            </h2>
          )}
        </div>
      </div>
      <nav className="min-h-0 flex-1 space-y-2 overflow-y-auto overscroll-contain">
        {/* 3. Safe Map: Added "?." and "|| []" to guarantee it never crashes even if items is null */}
        {(items || []).map((item) => (
          <button
            type="button"
            key={item.key}
            onClick={() => {
              onNavigate(item.key);
              onClose?.();
            }}
            className={`w-full text-left py-2 px-3 rounded ${active === item.key ? "text-white font-semibold" : "text-slate-300 hover:bg-slate-800"}`}
            style={active === item.key ? { backgroundColor: "var(--accent)" } : undefined}
          >
            {item.label}
          </button>
        ))}
      </nav>
      <div className="mt-auto shrink-0 border-t border-slate-800 pt-4">
        <button
          type="button"
          onClick={() => {
            onLogout();
            onClose?.();
          }}
          className="w-full text-left text-slate-300 hover:text-white hover:bg-slate-800 rounded px-3 py-2 transition"
        >
          Logout
        </button>
      </div>
    </aside>
  );
}
