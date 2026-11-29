import React from "react";
export default function BrandLogo({ size = 40, className = "" }) {
  return <img src="/agrieldo-payroll.jpeg?v=20261125" alt="Agrieldo Payroll" width={size} height={size}
    className={className} style={{ width: size, height: size, objectFit: "contain", flexShrink: 0, borderRadius: 6 }} />;
}
