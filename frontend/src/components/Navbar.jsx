import BrandLogo from "./BrandLogo";
import React from "react";
import { Bell, Menu } from "lucide-react";

export default function Navbar({ onMenuClick, onNotifications, unread }) {
  return (
    <header
      className="h-14 bg-slate-900 border-b flex items-center px-6"
      style={{ borderColor: "var(--accent-border)" }}
    >
      <button
        type="button"
        onClick={onMenuClick}
        className="mr-3 rounded p-2 text-slate-300 hover:bg-slate-800 hover:text-white md:hidden"
        aria-label="Open navigation menu"
      >
        <Menu aria-hidden="true" size={21} />
      </button>
      <div className="flex items-center gap-3">
        <BrandLogo size={36} />
        <div className="font-extrabold" style={{ color: "var(--accent)" }}>
          Agrieldo Payroll
        </div>
      </div>
      <button type="button" onClick={onNotifications} className="ml-auto rounded px-3 py-2 text-slate-200 hover:bg-slate-800" aria-label={unread === null ? "Notifications, unread count unavailable" : `Notifications, ${unread} unread`}>
        <Bell aria-hidden="true" size={20} className="inline mr-2" /> Notifications {unread > 0 && <span className="rounded-full bg-orange-500 px-2 text-slate-950">{unread}</span>}
      </button>
    </header>
  );
}
