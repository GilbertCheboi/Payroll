function errorMessage(value, field = '') {
  if (typeof value === 'string') return field ? `${field}: ${value}` : value;
  if (Array.isArray(value)) return value.map(item => errorMessage(item, field)).filter(Boolean).join(' ');
  return value && typeof value === 'object'
    ? Object.entries(value).map(([key, item]) => errorMessage(item, key === 'non_field_errors' ? field : key)).filter(Boolean).join(' ')
    : undefined;
}

export function createApi(base, transport = fetch) {
  let access;
  let refresh;
  let pendingRefresh;
  let generation = 0;

  async function send(path, { token, organization, body, pdf, mime, document, form, method } = {}) {
    if (!base) throw new Error('Set the payroll API URL in src/config.js.');
    const headers = { Accept: document ? 'application/pdf, image/jpeg, image/png, application/json' : pdf ? 'application/pdf, application/json' : 'application/json' };
    if (token) headers.Authorization = 'Bearer ' + token;
    if (organization) headers['X-Organization-ID'] = String(organization);
    if (body) headers['Content-Type'] = 'application/json';
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 30000);
    let response;
    try {
      response = await transport(base.replace(/\/+$/, '') + '/' + path, {
        method: method || (body || form ? 'POST' : 'GET'), headers,
        body: form || (body ? JSON.stringify(body) : undefined), signal: controller.signal,
      });
    } catch (failure) {
      if (failure.name === 'AbortError') throw new Error('The request timed out. Refresh the list before retrying a save.');
      throw failure;
    } finally {
      clearTimeout(timer);
    }
    if (response.ok && (pdf || mime || document)) {
      const contentType = response.headers.get('Content-Type')?.split(';')[0];
      if (document ? !['application/pdf', 'image/jpeg', 'image/png'].includes(contentType) : contentType !== (mime || 'application/pdf')) {
        throw new Error('The payroll server did not return the requested document.');
      }
      return response;
    }
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const error = new Error(errorMessage(data?.detail ?? data) || (response.status === 404
        ? 'This feature is unavailable on the server. The payroll server needs an update.'
        : `Payroll request failed (HTTP ${response.status}). Please try again.`));
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  }

  function refreshAccess() {
    if (!pendingRefresh) {
      const currentGeneration = generation;
      pendingRefresh = send('token/refresh/', { body: { refresh } })
        .then((tokens) => {
          if (generation !== currentGeneration) throw new Error('Session changed.');
          access = tokens.access;
          refresh = tokens.refresh || refresh;
        })
        .finally(() => {
          if (generation === currentGeneration) pendingRefresh = undefined;
        });
    }
    return pendingRefresh;
  }

  return {
    publicRequest: send,
    get refreshToken() { return refresh; },
    captureRequest(organization) {
      let capturedAccess = access;
      const capturedRefresh = refresh;
      return async (path, options = {}) => {
        try { return await send(path, { ...options, organization, token: capturedAccess }); }
        catch (error) {
          if (error.status !== 401 || !capturedRefresh) throw error;
          const tokens = await send('token/refresh/', { body: { refresh: capturedRefresh } });
          capturedAccess = tokens.access;
          return send(path, { ...options, organization, token: capturedAccess });
        }
      };
    },
    restore(token) {
      generation += 1;
      access = undefined;
      refresh = token;
      pendingRefresh = undefined;
    },
    async signIn(username, password) {
      const tokens = await send('token/', { body: { username, password } });
      generation += 1;
      pendingRefresh = undefined;
      access = tokens.access;
      refresh = tokens.refresh;
    },
    async request(path, options) {
      const currentGeneration = generation;
      const previousAccess = access;
      try {
        const result = await send(path, { ...options, token: previousAccess });
        if (generation !== currentGeneration) throw new Error('Session changed.');
        return result;
      } catch (error) {
        if (error.status !== 401 || !refresh || generation !== currentGeneration) throw error;
        if (access === previousAccess) await refreshAccess();
        if (generation !== currentGeneration) throw new Error('Session changed.');
        const result = await send(path, { ...options, token: access });
        if (generation !== currentGeneration) throw new Error('Session changed.');
        return result;
      }
    },
  };
}
