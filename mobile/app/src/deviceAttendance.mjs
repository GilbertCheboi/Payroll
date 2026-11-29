import { fetchAllPages } from './pagination.mjs';
import { operationCancelled } from './workforce.mjs';

export function localApprovedDevice(devices, keys, employeeId) {
  const fingerprints = new Set(keys.map(key => key.fingerprint));
  return devices.find(device => String(device.employee_id) === String(employeeId) && device.status === 'active' && fingerprints.has(device.fingerprint)) || null;
}
export function createAttendanceClient({ request, native, platform, getSession }) {
  let generation = 0;
  let pending = null;
  let dispatched = false;
  function begin() {
    const epoch = ++generation;
    const session = getSession();
    dispatched = false;
    return () => { if (epoch !== generation || session !== getSession()) throw operationCancelled(dispatched); };
  }
  async function readPolicy() {
    try { return await request('attendance/device-policy/'); }
    catch (error) { if (error.status === 404) return { required: false, legacy: true }; throw error; }
  }
  function requireNative() {
    if (platform !== 'android' || !native?.signChallenge || !native?.listPublicKeys) throw new Error('Approved-phone attendance requires the updated Android app. Other account features remain available.');
  }
  function ids(policy) {
    if (!Number.isSafeInteger(Number(policy.employee_id)) || !Number.isSafeInteger(Number(policy.organization_id)) || Number(policy.employee_id) <= 0 || Number(policy.organization_id) <= 0) throw new Error('The server returned an invalid attendance scope. Refresh and try again.');
    return [String(policy.employee_id), String(policy.organization_id)];
  }
  async function devices(policy) { return fetchAllPages(request, `attendance/devices/?employee_id=${encodeURIComponent(policy.employee_id)}`); }
  async function send(proof, check) {
    check(); dispatched = true;
    try {
      const result = await request(proof.path, { body: proof.body });
      check(); pending = null; return result;
    } catch (error) {
      if (error.code === 'E_OPERATION_CANCELLED') throw error;
      check();
      if (error.status && error.status < 500) pending = null;
      throw error;
    }
  }
  return {
    readPolicy,
    pending: () => pending,
    cancel() { generation++; pending = null; return { mayHaveRecorded: dispatched }; },
    async loadPhone() {
      const check = begin(); const policy = await readPolicy(); check();
      if (policy.legacy) return { policy, keys: [], devices: [], active: null };
      const own = await devices(policy); check();
      let keys = [];
      if (platform === 'android' && native?.listPublicKeys) { keys = await native.listPublicKeys(...ids(policy)); check(); }
      return { policy, keys, devices: own, active: localApprovedDevice(own, keys, policy.employee_id) };
    },
    async prepareKey(replace = false) {
      const check = begin(); requireNative(); const policy = await readPolicy(); check();
      if (policy.legacy) throw new Error('Phone registration needs an updated payroll server.');
      const key = await (replace ? native.rotateKey(...ids(policy)) : native.createKey(...ids(policy))); check(); return key;
    },
    async enroll({ label, key }) {
      const check = begin(); requireNative();
      if (!label?.trim() || label.trim().length > 100) throw new Error('Enter a phone label of 1 to 100 characters.');
      const policy = await readPolicy(); check();
      if (policy.legacy) throw new Error('Phone registration needs an updated payroll server.');
      const keys = await native.listPublicKeys(...ids(policy)); check();
      if (!key?.public_key || !keys.some(candidate => candidate.fingerprint === key.fingerprint && candidate.public_key === key.public_key)) throw new Error('Select a registration key stored on this phone.');
      const challenge = await request('attendance/device-registration-challenges/', { body: { public_key: key.public_key, label: label.trim() } }); check();
      const signature = await native.signChallenge(...ids(policy), key.fingerprint, challenge.message); check();
      pending = { path: 'attendance/devices/', body: { challenge_id: challenge.id, signature }, session: getSession(), kind: 'registration' };
      return send(pending, check);
    },
    async scan({ code, action, location, request_id, remarks = '', outside_reason = '', exception_id }) {
      const check = begin();
      if (typeof code !== 'string' || !code.trim() || code.length > 1000) throw new Error('Scan the current organization work-site QR code.');
      if (!['in', 'out'].includes(action) || location?.mocked) throw new Error('Use a live location reading for this attendance action.');
      const { latitude, longitude, accuracy } = location?.coords || {};
      if (![latitude, longitude, accuracy].every(Number.isFinite) || Math.abs(latitude) > 90 || Math.abs(longitude) > 180 || accuracy <= 0 || !Number.isFinite(location?.timestamp)) throw new Error('A fresh, accurate GPS reading is required. You can request a reviewed attendance correction.');
      const policy = await readPolicy(); check();
      const body = { code, action, latitude, longitude, accuracy, measured_at: new Date(location.timestamp).toISOString(), request_id };
      if (remarks.trim()) body.remarks = remarks.trim();
      if (outside_reason.trim()) body.outside_reason = outside_reason.trim();
      if (exception_id?.trim()) body.exception_id = exception_id.trim();
      if (!policy.required) {
        pending = { path: 'attendance/', body, session: getSession(), kind: 'attendance' };
        return send(pending, check);
      }
      requireNative(); const keys = await native.listPublicKeys(...ids(policy)); check();
      const own = await devices(policy); check(); const device = localApprovedDevice(own, keys, policy.employee_id);
      if (!device) throw new Error('Register this phone and have an independent ADMIN or HR approve its fingerprint before recording attendance.');
      const challenge = await request('attendance/device-challenges/', { body: { ...body, device_id: device.id } }); check();
      const signature = await native.signChallenge(...ids(policy), device.fingerprint, challenge.message); check();
      pending = { path: 'attendance/device-submit/', body: { challenge_id: challenge.id, signature }, session: getSession(), kind: 'attendance' };
      return send(pending, check);
    },
    async retry() {
      const proof = pending;
      if (!proof || proof.session !== getSession()) { pending = null; throw new Error('No retry is available for this account and organization.'); }
      const check = begin(); return send(proof, check);
    },
  };
}
