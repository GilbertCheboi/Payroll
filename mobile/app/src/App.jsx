import BrandLogo from './ui/BrandLogo';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator, AppState, Linking, Keyboard, KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View,
} from 'react-native';
import * as Keychain from 'react-native-keychain';
import { SafeAreaProvider, SafeAreaView } from 'react-native-safe-area-context';
import { createApi } from './api.mjs';
import { payrollApiUrl } from './config';
import { checkPin, isPin } from './pin.mjs';
import HomeDashboard from './HomeDashboard';
import PayrollNavigation, { primaryPages } from './ui/PayrollNavigation';
import PayrollButton from './ui/PayrollButton';
import PayrollTextInput from './ui/PayrollTextInput';
import { colors, radii, spacing, styles } from './theme';
import Attendance from './Attendance';
import AccountAccess from './AccountAccess';
import Expenses from './Expenses';
import Leave from './Leave';
import WorkSites from './WorkSites';
import { shareDocument } from './nativeTools';
import { Billing, Profile, Records, Reports } from './Management';
import NotificationCentre from './NotificationCentre';
import ApprovalCentre from './ApprovalCentre';
import OrganizationAdmin, { AcceptInvitation } from './OrganizationAdmin';
import { approvalTarget } from './financeWorkflow.mjs';
import { createPushLifecycle } from './pushLifecycle.mjs';
import { pushNative, subscribePush } from './workforceNative';
import { hasRole, rolesFor, notificationTarget, parseNotificationLink, uuidPattern } from './workforce.mjs';

const service = 'com.agrieldo.payroll.session';

export default function App() {
  return (
    <SafeAreaProvider>
      <SafeAreaView style={styles.safeArea}>
        <PayrollApp />
      </SafeAreaView>
    </SafeAreaProvider>
  );
}

function PayrollApp() {
  const api = useMemo(() => createApi(payrollApiUrl), [payrollApiUrl]);
  const credential = useRef(null);
  const submitting = useRef(false);
  const sessionEpoch = useRef(0);
  const renderEpoch = sessionEpoch.current;
  const credentialWrites = useRef(Promise.resolve());
  const pushRegistration = useRef(null);
  const latest = useRef({});
  const [pushState, setPushState] = useState({ status: 'checking' });
  const [unread, setUnread] = useState(0);
  const [pendingLink, setPendingLink] = useState(null);
  const [notification, setNotification] = useState(null);
  const [notificationRecord, setNotificationRecord] = useState(null);
  const push = useMemo(() => createPushLifecycle({ native: pushNative, subscribe: subscribePush,
    onState: setPushState, onMessage: () => latest.current.refreshUnread?.(),
    onRegistration: value => { pushRegistration.current = value; },
  }), []);
  const [mode, setMode] = useState('password');
  const [pin, setPin] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [page, setPage] = useState('home');
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [organization, setOrganization] = useState(null);
  const [profile, setProfile] = useState(null);
  const [defaultOrganization, setDefaultOrganization] = useState(null);
  const [year, setYear] = useState(String(new Date().getFullYear()));
  const [summary, setSummary] = useState(null);
  const [records, setRecords] = useState(null);
  const [foreground, setForeground] = useState(!AppState.currentState || AppState.currentState === 'active');
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');

  async function storeCredential(next, expectedEpoch) {
    const writing = credentialWrites.current.then(async () => {
      if (expectedEpoch != null && expectedEpoch !== sessionEpoch.current) return;
      if (next) {
        const saved = await Keychain.setGenericPassword('payroll', JSON.stringify(next), { service });
        if (!saved) throw new Error('The phone could not save the PIN securely.');
      } else await Keychain.resetGenericPassword({ service });
      credential.current = next;
    });
    credentialWrites.current = writing.catch(() => {});
    return writing;
  }

  async function saveSession() {
    if (credential.current && api.refreshToken && (credential.current.token !== api.refreshToken || JSON.stringify(credential.current.pushRegistration) !== JSON.stringify(pushRegistration.current))) {
      await storeCredential({ ...credential.current, token: api.refreshToken, pushRegistration: pushRegistration.current }, renderEpoch);
    }
  }

  function clearScreen(nextMode) {
    sessionEpoch.current++;
    push.suspend();
    api.restore();
    setNotification(null); setNotificationRecord(null); setUnread(0);
    setProfile(null);
    setDefaultOrganization(null);
    setPage('home');
    setDrawerOpen(false);
    setOrganization(null);
    setRecords(null);
    setSummary(null);
    setPin('');
    setConfirmation('');
    setMode(nextMode);
  }

  async function submit(action) {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (failure) {
      setError(failure.message);
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  function signOut() {
    return submit(async () => {
      sessionEpoch.current++;
      const previous = pushRegistration.current || credential.current?.pushRegistration;
      // A locked app still has its securely stored refresh token for this bounded cleanup.
      const cleanupApi = createApi(payrollApiUrl);
      cleanupApi.restore(credential.current?.token || api.refreshToken);
      const extra = previous ? { ...previous, cleanupRequest: cleanupApi.captureRequest(previous.organizationId) } : null;
      const cleanup = await push.logout(extra);
      setPendingLink(null);
      await storeCredential(null);
      clearScreen('password');
      if (!cleanup.remoteRevoked || !cleanup.tokenDeleted) setError('Signed out locally. Push cleanup could not fully reach the server/provider; reconnect and sign in to retry notification setup.');
    });
  }

  useEffect(() => {
    async function readCredential() {
      try {
        const saved = await Keychain.getGenericPassword({ service });
        if (saved) {
          let stored;
          try {
            stored = JSON.parse(saved.password);
          } catch {
            // Earlier builds stored only the refresh token.
          }
          if (isPin(stored?.pin) && typeof stored.token === 'string' &&
              Number.isInteger(stored.failures) && stored.failures >= 0 && stored.failures < 5) {
            credential.current = stored;
            pushRegistration.current = stored.pushRegistration || null;
            setMode('unlock');
          } else {
            await storeCredential(null);
          }
        }
      } catch (failure) {
        setError(failure.message);
      } finally {
        setBusy(false);
      }
    }
    readCredential();
  }, []);

  useEffect(() => {
    const listener = AppState.addEventListener('change', state => {
      setForeground(state === 'active');
      if (state === 'background' && mode === 'dashboard' && !submitting.current) {
        clearScreen('unlock');
        setError('');
      }
    });
    return () => listener.remove();
  }, [mode]);

  function signIn() {
    return submit(async () => {
      await api.signIn(username.trim(), password);
      setPassword('');
      const account = await api.request('accounts/me/');
      await applyProfile(account);
      setMode('setup');
    });
  }

  function setUpPin() {
    return submit(async () => {
      if (!isPin(pin) || pin !== confirmation) throw new Error('Enter the same four digits in both fields.');
      await storeCredential({ pin, token: api.refreshToken, failures: 0, pushRegistration: pushRegistration.current });
      setPin('');
      setConfirmation('');
      setMode('dashboard');
    });
  }

  function unlock() {
    return submit(async () => {
      const result = checkPin(credential.current, pin);
      await storeCredential(result.credential);
      setPin('');
      if (!result.credential) {
        clearScreen('password');
        throw new Error('Too many incorrect PIN attempts. Sign in with your password.');
      }
      if (!result.unlocked) throw new Error('Incorrect PIN.');

      api.restore(result.credential.token);
      try {
        const account = await api.request('accounts/me/');
        await saveSession();
        await applyProfile(account);
        setMode('dashboard');
      } catch (failure) {
        if (failure.status === 401) {
          await storeCredential(null);
          clearScreen('password');
          throw new Error('Your session has expired. Sign in with your password.');
        }
        api.restore();
        throw failure;
      }
    });
  }

  async function request(path, options) {
    if (renderEpoch !== sessionEpoch.current) throw new Error('Session changed.');
    const result = await api.request(path, { organization, ...options });
    if (renderEpoch !== sessionEpoch.current) throw new Error('Session changed.');
    await saveSession();
    return result;
  }

  async function refreshDefaultOrganization() {
    try {
      // Omitting the tenant header lets the API resolve the primary or first membership.
      const company = await api.request('accounts/organization/');
      setDefaultOrganization(company);
    } catch (failure) {
      if (failure.status === 401) throw failure;
      if (failure.status === 404) setDefaultOrganization(null);
      else setError(failure.message);
    }
    await saveSession();
  }

  async function applyProfile(account, selectedOrganization = organization) {
    const priority = ['ADMIN', 'HR', 'ACCOUNTANT', 'FINANCE_MANAGER', 'GENERAL_MANAGER', 'DIRECTOR', 'DEPARTMENT_MANAGER', 'EMPLOYEE'];
    const scopedRoles = rolesFor(account);
    let organizationId = selectedOrganization;
    try {
      const policy = await api.request('attendance/device-policy/', { organization: selectedOrganization });
      organizationId = policy.organization_id;
    } catch (failure) {
      if (![403, 404].includes(failure.status)) throw failure;
    }
    const resolved = { ...account, role: priority.find(role => scopedRoles.includes(role)) || 'NONE', active_organization_id: organizationId };
    if (hasRole(resolved, 'ADMIN')) {
      try { setDefaultOrganization(await api.request('accounts/organization/', { organization: selectedOrganization })); }
      catch (failure) { if (failure.status !== 403) throw failure; }
    } else setDefaultOrganization(account.organizations?.find(item => String(item.id) === String(organizationId)) || null);
    setProfile(resolved);
  }

  function rememberOrganization(updated) {
    setDefaultOrganization(current =>
      organization == null || current?.id === updated.id ? updated : current);
    setProfile(current => ({
      ...current,
      organizations: current.organizations?.map(item => item.id === updated.id ? updated : item),
    }));
  }

  function loadPayroll() {
    return submit(async () => {
      const data = await request('payroll-records/me/');
      setRecords(Array.isArray(data) ? data : data.results);
    });
  }

  function openDocument(path, filename, type = 'application/pdf') {
    return submit(async () => {
      const response = await request(path, type === 'auto' ? { document: true } : type === 'application/pdf' ? { pdf: true } : { mime: type });
      const actualType = type === 'auto' ? response.headers.get('Content-Type').split(';')[0] : type;
      await shareDocument(response, filename, actualType);
    });
  }

  const manager = hasRole(profile, 'ADMIN', 'HR');
  const admin = hasRole(profile, 'ADMIN');
  const availablePages = {
    ...primaryPages,
    profile: 'Profile',
    acceptInvitation: 'Accept invitation',
    notifications: `Notifications${unread ? ` (${unread})` : ''}`,
    ...(hasRole(profile, 'ADMIN', 'HR', 'DEPARTMENT_MANAGER', 'ACCOUNTANT', 'FINANCE_MANAGER', 'GENERAL_MANAGER', 'DIRECTOR') && { approvals: 'Approval centre' }),
    ...(admin && { organizationAdmin: 'Organization administration' }),
    ...(manager && { employees: 'Employees', departments: 'Departments', payroll: 'Payroll runs', reports: 'Reports' }),
    ...(admin && { sites: 'Work sites', billing: 'Billing' }),
  };

  useEffect(() => {
    if (mode === 'dashboard' && profile && !availablePages[page]) setPage('home');
  }, [mode, page, profile?.org_roles?.join(',')]);

  function navigate(nextPage) {
    if (busy || !availablePages[nextPage]) return;
    Keyboard.dismiss();
    setDrawerOpen(false);
    setPage(nextPage);
    setError('');
  }

  function selectOrganization(nextOrganization) {
    return submit(async () => {
      const previousOrganization = organization, previousProfile = profile;
      sessionEpoch.current++;
      push.suspend();
      setMode('switching');
      try {
        await pushNative?.clearActiveScope?.();
        setProfile(null); setNotification(null); setNotificationRecord(null); setPendingLink(null); setUnread(0);
        setOrganization(nextOrganization); setRecords(null); setSummary(null); setDrawerOpen(false); setPage('home');
        const account = await api.request('accounts/me/', { organization: nextOrganization });
        await applyProfile(account, nextOrganization);
        setMode('dashboard');
      } catch (failure) {
        setOrganization(previousOrganization); setProfile(previousProfile); setMode('dashboard');
        throw failure;
      }
    });
  }

  async function reloadAuthority() {
    try { await applyProfile(await request('accounts/me/')); }
    catch (failure) { if ([401, 403].includes(failure.status)) clearScreen('unlock'); throw failure; }
  }

  async function openApproval(item) {
    const target = approvalTarget(item);
    if (!target) throw new Error('The server returned an unsupported approval record route. Refresh the queue.');
    const record = await request(target.path);
    setNotificationRecord(record); setPage(target.page); setDrawerOpen(false);
  }

  async function refreshUnread() {
    const epoch = sessionEpoch.current;
    try { const result = await request('notifications/unread-count/'); if (epoch === sessionEpoch.current) setUnread(result.count); }
    catch (_) { /* Opening Notifications presents server availability errors. */ }
  }
  async function openNotification(id) {
    if (!uuidPattern.test(id || '')) throw new Error('Invalid notification link.');
    const epoch = sessionEpoch.current;
    const item = await request(`notifications/${id}/`);
    const target = notificationTarget(item);
    const record = target ? await request(target.path) : null;
    if (epoch !== sessionEpoch.current) throw new Error('Session changed.');
    await request(`notifications/${id}/read/`, { method: 'POST' });
    setNotification(item); setNotificationRecord(record);
    setPage(target?.page || 'notifications'); setDrawerOpen(false);
    await refreshUnread();
  }
  latest.current = { refreshUnread, openNotification };
  useEffect(() => {
    const receive = url => { const link = parseNotificationLink(url); if (link) setPendingLink(link); };
    Linking.getInitialURL().then(receive).catch(() => {});
    const listener = Linking.addEventListener('url', event => receive(event.url));
    return () => listener.remove();
  }, []);
  useEffect(() => {
    if (mode !== 'dashboard' || !profile || !foreground) { push.suspend(); return; }
    const epoch = sessionEpoch.current;
    refreshUnread();
    if (!profile.active_organization_id) { setPushState({ status: 'unconfigured', message: 'Select an organization or update the server before enabling phone notifications.' }); return; }
    push.activate({ accountId: String(profile.id), organizationId: String(profile.active_organization_id), request, cleanupRequest: api.captureRequest(profile.active_organization_id) }).then(() => { if (epoch === sessionEpoch.current) saveSession().catch(failure => setError(failure.message)); });
    return () => push.suspend();
  }, [mode, profile?.id, profile?.active_organization_id, renderEpoch, foreground]);
  useEffect(() => {
    if (!pendingLink || mode !== 'dashboard' || !profile || busy) return;
    const link = pendingLink; setPendingLink(null);
    submit(() => latest.current.openNotification(link.notification_id));
  }, [pendingLink, mode, profile?.id, busy]);
  useEffect(() => () => push.dispose(), [push]);

  const feedback = <>
    {busy && <ActivityIndicator accessibilityLabel="Loading" color={colors.green} />}
    {!!error && <Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
  </>;
  const signedIn = mode === 'dashboard' && profile;
  const pinMode = mode === 'setup' || mode === 'unlock';
  const organizationKey = `${profile?.active_organization_id ?? organization ?? 'default'}:${sessionEpoch.current}`;
  const organizationName = organization == null
    ? defaultOrganization?.name ?? profile?.organization_name
    : profile?.organizations?.find(company => company.id === organization)?.name;

  return (
    <KeyboardAvoidingView style={styles.safeArea} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      {signedIn ? (
        <PayrollNavigation activePage={page} {...{ availablePages, drawerOpen, busy }}
          notificationCount={unread}
          organizationName={organizationName || 'Default organization'}
          onNavigate={navigate} onOpenDrawer={() => { Keyboard.dismiss(); setDrawerOpen(true); }}
          onCloseDrawer={() => setDrawerOpen(false)} onSignOut={() => { setDrawerOpen(false); return signOut(); }}
          onLockApp={() => { clearScreen('unlock'); setError(''); }}
          organizationPicker={profile.organizations?.length > 0 && (
            <View style={localStyles.organizationPicker}>
              <Text style={styles.label}>Organization</Text>
              <PayrollButton title="Default organization" variant="secondary" disabled={busy || organization === null}
                onPress={() => selectOrganization(null)} />
              {profile.organizations.map(company => (
                <PayrollButton key={company.id} title={company.name} variant="secondary"
                  disabled={busy || organization === company.id} onPress={() => selectOrganization(company.id)} />
              ))}
            </View>
          )}>
          {(busy || !!error) && <View style={localStyles.feedback}>{feedback}</View>}
          <ScrollView style={localStyles.page} key={page} contentContainerStyle={styles.screen} keyboardShouldPersistTaps="handled">
            {page === 'home' && <HomeDashboard {...{ profile, summary, records, organizationName, busy, year, availablePages }}
              onYearChange={setYear} onNavigate={navigate}
              onLoadOverview={() => submit(async () => setSummary((await request('dashboard/summary/')).metrics))}
              onLoadPayroll={loadPayroll}
              onPayslip={id => openDocument(`payroll-records/${id}/payslip/`, `payslip-${id}`)}
              onP9={() => openDocument(`payroll-records/p9/pdf/?year=${year}`, `p9-${year}-${profile.id}-${organizationKey}`)} />}
            {page === 'attendance' && <Attendance key={organizationKey} {...{ request, submit, busy, styles, profile, notificationRecord }} sessionKey={organizationKey} getSession={() => sessionEpoch.current} />}
            {page === 'leave' && <Leave key={organizationKey} {...{ request, submit, busy, styles, profile, notificationRecord }} />}
            {page === 'expenses' && <Expenses key={organizationKey} {...{ request, submit, busy, styles, profile, openDocument, notificationRecord }} />}
            {page === 'organizationAdmin' && admin && <OrganizationAdmin key={organizationKey} {...{ request, submit, busy, styles, profile }} onAuthorityChanged={reloadAuthority} />}
            {page === 'acceptInvitation' && <AcceptInvitation {...{ request, submit, busy, styles }} onAccepted={reloadAuthority} />}
            {page === 'approvals' && <ApprovalCentre key={organizationKey} {...{ request, submit, busy, styles }} onOpen={openApproval} />}
            {page === 'notifications' && <NotificationCentre key={organizationKey} {...{ request, submit, busy, styles, pushState }} selected={notification} onEnablePush={() => push.enable()} onOpen={openNotification} onChanged={refreshUnread} />}
            {page === 'sites' && admin && <WorkSites key={organizationKey} {...{ request, submit, busy, styles, openDocument }} />}
            {page === 'profile' && <Profile key={organizationKey} {...{ request, submit, busy, styles, profile }}
              defaultOrganizationName={defaultOrganization?.name ?? profile.organization_name}
              onProfileSaved={applyProfile} onOrganizationSaved={rememberOrganization} />}
            {availablePages[page] && ['employees', 'departments', 'payroll', 'hr'].includes(page) && (
              <Records key={`${organizationKey}:${page}`} resource={page} {...{ request, submit, busy, styles, profile }}
                onNavigate={navigate} />
            )}
            {page === 'billing' && admin && <Billing key={organizationKey} {...{ request, submit, busy, styles }} />}
            {page === 'reports' && manager && <Reports key={organizationKey} {...{ request, submit, busy, styles, openDocument }} />}
          </ScrollView>
        </PayrollNavigation>
      ) : (
        <ScrollView contentContainerStyle={[styles.screen, localStyles.accessScreen]} keyboardShouldPersistTaps="handled">
          <View style={localStyles.brandPanel}>
            <BrandLogo size={56} />
            <Text style={localStyles.brand}>Agrieldo Payroll</Text>
          </View>
          {mode === 'switching' ? <View style={styles.group}><ActivityIndicator accessibilityLabel="Switching organization" color={colors.green} /><Text style={styles.body}>Switching organization…</Text></View> : pinMode ? (
            <View style={styles.group}>
              <Text style={styles.heading}>{mode === 'setup' ? 'Set your PIN' : 'Unlock payroll'}</Text>
              <Text style={styles.label}>Four-digit PIN</Text>
              <PayrollTextInput accessibilityLabel="Four-digit PIN" secureTextEntry keyboardType="number-pad"
                maxLength={4} editable={!busy} onChangeText={setPin} value={pin} />
              {mode === 'setup' && <>
                <Text style={styles.label}>Confirm PIN</Text>
                <PayrollTextInput accessibilityLabel="Confirm PIN" secureTextEntry keyboardType="number-pad"
                  maxLength={4} editable={!busy} onChangeText={setConfirmation} value={confirmation} />
              </>}
              <PayrollButton title={mode === 'setup' ? 'Save PIN' : 'Unlock'}
                disabled={busy || !isPin(pin) || (mode === 'setup' && !isPin(confirmation))}
                onPress={mode === 'setup' ? setUpPin : unlock} />
              <PayrollButton title="Use account password" variant="secondary" disabled={busy} onPress={signOut} />
            </View>
          ) : mode === 'register' || mode === 'recovery' ? (
            <AccountAccess key={mode} {...{ mode, api, submit, busy, styles }}
              onBack={() => { setMode('password'); setError(''); }}
              onRegistered={account => { setUsername(account); setPassword(''); setMode('password'); }} />
          ) : (
            <View style={styles.group}>
              <Text style={styles.heading}>Sign in</Text>
              <Text style={styles.label}>Username or phone number</Text>
              <PayrollTextInput accessibilityLabel="Username or phone number" autoCapitalize="none"
                autoComplete="username" onChangeText={setUsername} value={username} />
              <Text style={styles.label}>Password</Text>
              <PayrollTextInput accessibilityLabel="Password" secureTextEntry autoComplete="current-password"
                onChangeText={setPassword} value={password} />
              <PayrollButton title="Sign in" onPress={signIn} disabled={busy || !username.trim() || !password} />
              <PayrollButton title="Forgot password" variant="secondary" disabled={busy}
                onPress={() => { setError(''); setMode('recovery'); }} />
              <PayrollButton title="Set up an organization" variant="secondary" disabled={busy}
                onPress={() => { setError(''); setMode('register'); }} />
            </View>
          )}
          {feedback}
        </ScrollView>
      )}
      {!foreground && <View style={styles.privacyCover}>
        <Text style={styles.brand}>Agrieldo Payroll</Text>
      </View>}
    </KeyboardAvoidingView>
  );
}

const localStyles = StyleSheet.create({
  page: { flex: 1 },
  feedback: { paddingHorizontal: spacing.xl, paddingVertical: spacing.sm, backgroundColor: colors.offWhite },
  organizationPicker: { gap: spacing.sm, paddingVertical: spacing.md },
  accessScreen: { justifyContent: 'center' },
  brandPanel: {
    flexDirection: 'row', alignItems: 'center', gap: spacing.md,
    paddingHorizontal: spacing.xl, paddingVertical: spacing.xxl, backgroundColor: colors.navyDeep,
    borderRadius: radii.lg, borderLeftColor: colors.orange, borderLeftWidth: spacing.xs,
  },
  brand: { color: colors.white, fontSize: 25, fontWeight: '700', flexShrink: 1 },
});
