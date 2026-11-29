export function rolesForProfile(profile) {
  return Array.isArray(profile?.org_roles) ? profile.org_roles : profile?.role ? [profile.role] : [];
}
export function navigationForRoles(roles) {
  const has = (...allowed) => allowed.some(role => roles.includes(role));
  const items = [{key:'expenses',label:'Expenses'}, {key:'approvals',label:'Approval centre'}, {key:'attendance',label:'Attendance'}, {key:'leaves',label:'Leave requests'}, {key:'notifications', label:'Notifications'}, {key:'profile',label:'My Profile'}, {key:'accept-invitation',label:'Accept invitation'}];
  if (has('EMPLOYEE')) items.unshift({key:'dashboard',label:'Dashboard'}, {key:'leaves',label:'Leave requests'}, {key:'payslip',label:'My Payslip'}, {key:'P9',label:'P9 certificate'});
  if (has('ADMIN','HR')) items.unshift({key:'dashboard',label:'Dashboard'}, {key:'employees',label:'Employees'}, {key:'departments',label:'Departments'}, {key:'leaves',label:'Leave requests'}, {key:'hr',label:'HR Management'});
  if (has('ADMIN','HR')) items.push({key:'payroll',label:'Payroll'}, {key:'reports',label:'Reports'});
  if (has('ADMIN')) items.push({key:'billing',label:'Billing'}, {key:'organization-admin',label:'Organization administration'});
  return [...new Map(items.map(item => [item.key,item])).values()];
}
export async function fetchAll(api, path, params) {
  let next = path; let first = true; const records = []; const seen = new Set();
  while (next) {
    if (seen.has(next)) throw new Error('Pagination loop detected');
    seen.add(next);
    const response = await api.get(next, first ? {params} : undefined);
    const page = response.data;
    if (Array.isArray(page)) return [...records, ...page];
    if (!Array.isArray(page?.results)) throw new Error('Unexpected list response');
    records.push(...page.results); first = false;
    if (!page.next) break;
    const base = new URL(api.defaults?.baseURL || '/api/', globalThis.location?.origin || 'http://localhost');
    const url = new URL(page.next, base);
    if (url.origin !== base.origin || !url.pathname.startsWith(base.pathname)) throw new Error('Invalid pagination link');
    next = url.pathname.slice(base.pathname.length) + url.search;
  }
  return records;
}
