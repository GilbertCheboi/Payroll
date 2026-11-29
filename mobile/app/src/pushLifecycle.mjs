import { categories, uuidPattern } from './workforce.mjs';

export function createPushLifecycle({ native, subscribe = () => ({ remove() {} }), onState = () => {}, onMessage = () => {}, onRegistration = () => {} }) {
  let generation = 0;
  let current = null;
  let registration = null;
  let queue = Promise.resolve();
  const active = (session, epoch) => current === session && generation === epoch;
  function enqueue(action) { const result = queue.then(action); queue = result.catch(() => {}); return result; }
  async function revoke(item) {
    if (!item) return true;
    for (let attempt = 0; attempt < 2; attempt++) {
      try { await item.cleanupRequest(`push-devices/${encodeURIComponent(item.id)}/`, { method: 'DELETE' }); return true; }
      catch (error) { if (error.status === 404) return true; }
    }
    return false;
  }
  async function register(token, session, epoch) {
    if (!active(session, epoch) || typeof token !== 'string' || !token.trim() || token.length > 4096) return;
    if (registration?.token === token && registration.accountId === session.accountId && registration.organizationId === session.organizationId) { registration.cleanupRequest = session.cleanupRequest || session.request; return; }
    const saved = await session.request('push-devices/', { body: { token, platform: 'android' } });
    const item = { id: saved.id, token, accountId: session.accountId, organizationId: session.organizationId, cleanupRequest: session.cleanupRequest || session.request };
    if (!active(session, epoch)) { await revoke(item); return; }
    if (registration && registration.id !== item.id) await revoke(registration);
    registration = item;
    onRegistration({ id: item.id, accountId: item.accountId, organizationId: item.organizationId });
    onState({ status: 'ready', configured: true, permission_granted: true });
  }
  const subscriptions = [
    subscribe('PayrollPushToken', ({ token } = {}) => {
      const session = current, epoch = generation;
      if (session) enqueue(() => register(token, session, epoch)).catch(error => { if (active(session, epoch)) onState({ status: 'error', message: error.message }); });
    }),
    subscribe('PayrollPushMessage', data => {
      if (current && uuidPattern.test(data?.notification_id || '') && categories.includes(data?.category)) onMessage({ notification_id: data.notification_id, category: data.category });
    }),
  ];
  async function activate(session) {
    const epoch = ++generation;
    current = session;
    return enqueue(async () => {
      if (!native?.setActiveScope || !active(session, epoch)) { if (active(session, epoch)) onState({ status: 'unsupported' }); return; }
      try {
        await native.clearActiveScope(); if (!active(session, epoch)) return;
        if (registration && registration.accountId !== session.accountId) { await revoke(registration); registration = null; }
        await native.setActiveScope(session.accountId, session.organizationId); if (!active(session, epoch)) return;
        const readiness = await native.getReadiness(); if (!active(session, epoch)) return;
        onState(readiness);
        if (!readiness.configured || !readiness.permission_granted || readiness.play_services_available === false) return;
        const token = await native.getToken(); if (!active(session, epoch)) return;
        await register(token, session, epoch);
      } catch (error) { if (active(session, epoch)) onState({ status: 'error', message: error.message }); }
    });
  }
  return {
    activate,
    idle: () => queue,
    suspend() { generation++; current = null; },
    async enable() {
      const session = current, epoch = generation;
      if (!native?.requestPermission || !session) return;
      const allowed = await native.requestPermission();
      if (active(session, epoch)) { if (allowed) return activate(session); onState({ status: 'permission_required', permission_granted: false }); }
    },
    logout(extraRegistration) {
      generation++; current = null;
      // Invalidate native deliveries promptly, before awaiting an in-flight registration.
      const cleared = Promise.resolve().then(() => native?.clearActiveScope?.()).catch(() => {});
      return enqueue(async () => {
        await cleared;
        let remoteRevoked = await revoke(registration);
        if (extraRegistration && extraRegistration.id !== registration?.id) remoteRevoked = (await revoke(extraRegistration)) && remoteRevoked;
        registration = null; onRegistration(null);
        let tokenDeleted = true;
        try { await native?.deleteToken?.(); } catch (_) { tokenDeleted = false; }
        onState({ status: 'signed_out' });
        return { remoteRevoked, tokenDeleted };
      });
    },
    dispose() { generation++; current = null; subscriptions.forEach(subscription => subscription?.remove?.()); },
  };
}
