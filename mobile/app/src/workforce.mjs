export const categories = ['attendance', 'leave', 'expense', 'payroll', 'system'];
export const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export function rolesFor(profile) { return Array.isArray(profile?.org_roles) ? profile.org_roles : profile?.role ? [profile.role] : []; }
export function hasRole(profile, ...roles) { return rolesFor(profile).some(role => roles.includes(role)); }
export function operationCancelled(mayHaveRecorded = false) {
  return Object.assign(new Error(mayHaveRecorded ? 'The action was already sent. Refresh attendance to check whether it was recorded.' : 'This operation was cancelled.'), { code: 'E_OPERATION_CANCELLED', mayHaveRecorded });
}
export function parseNotificationLink(url) {
  if (typeof url !== 'string' || url.length > 240) return null;
  const match = /^agrieldopayroll:\/\/notifications\/([0-9a-f-]{36})\?category=([a-z]+)$/i.exec(url);
  return match && uuidPattern.test(match[1]) && categories.includes(match[2]) ? { notification_id: match[1].toLowerCase(), category: match[2] } : null;
}
export function notificationTarget(item) {
  const type = item?.target_type;
  const id = String(item?.target_id ?? '');
  if (!/^[1-9]\d{0,18}$/.test(id) && !uuidPattern.test(id)) return null;
  const targets = {
    attendance: ['attendance', 'attendance/shifts/'], attendance_review: ['attendance', 'attendance/reviews/'],
    leave: ['leave', 'leaves/'], expense: ['expenses', 'expenses/'], expense_claim: ['expenses', 'expenses/'],
    payroll: ['home', 'payroll-records/'], payroll_record: ['home', 'payroll-records/'],
  };
  const target = targets[type];
  return target ? { page: target[0], path: `${target[1]}${id}/` } : null;
}
export function evidencePoints(shift) {
  return [['in', shift?.check_in_event], ['out', shift?.check_out_event]].flatMap(([action, event]) =>
    event && typeof event.latitude === 'number' && typeof event.longitude === 'number' && Number.isFinite(event.latitude) && Number.isFinite(event.longitude) && Math.abs(event.latitude) <= 90 && Math.abs(event.longitude) <= 180 ? [{ ...event, action }] : []);
}
export function mapPoint(point, zoom) {
  const size = 256 * 2 ** zoom;
  const latitude = Math.max(-85.05112878, Math.min(85.05112878, point.latitude));
  const sin = Math.sin(latitude * Math.PI / 180);
  return { x: (point.longitude + 180) / 360 * size, y: (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * size };
}
export function unmapPoint(point, zoom) {
  const size = 256 * 2 ** zoom;
  return { longitude: ((point.x / size * 360) % 360 + 360) % 360 - 180, latitude: Math.atan(Math.sinh(Math.PI * (1 - 2 * point.y / size))) * 180 / Math.PI };
}
export function fitEvidence(points, width = 320, height = 240) {
  if (!points.length) return null;
  const latitude = points.reduce((sum, point) => sum + point.latitude, 0) / points.length;
  const longitude = points.reduce((sum, point) => sum + point.longitude, 0) / points.length;
  for (let zoom = 17; zoom >= 2; zoom--) {
    const center = mapPoint({ latitude, longitude }, zoom);
    if (points.every(point => { const px = mapPoint(point, zoom); return Math.abs(px.x - center.x) <= width / 2 - 30 && Math.abs(px.y - center.y) <= height / 2 - 30; })) return { latitude, longitude, zoom };
  }
  return { latitude, longitude, zoom: 2 };
}
