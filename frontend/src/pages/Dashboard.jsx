import React from "react";
import DashboardHome from "../components/DashboardHome";
import EmployeeDashboard from "./EmployeeDashboard";


export default function Dashboard({ userRole, onNavigate }) {
  if (userRole === "EMPLOYEE") {
    return <EmployeeDashboard />;
  }

  return (
    <div className="space-y-6 p-8">
      <DashboardHome userRole={userRole} />
      <button type="button" onClick={() => onNavigate("leaves")} className="rounded bg-orange-500 px-4 py-2 text-slate-950 font-semibold">Open leave requests</button>
    </div>
  );
}
