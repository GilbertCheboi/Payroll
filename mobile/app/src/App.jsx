import React, { useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator, AppState, Keyboard, KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, View,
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
  const api = useRef(createApi(payrollApiUrl)).current;
  const credential = useRef(null);
  const submitting = useRef(false);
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

  async function storeCredential(next) {
    if (next) {
      const saved = await Keychain.setGenericPassword('payroll', JSON.stringify(next), { service });
      if (!saved) throw new Error('The phone could not save the PIN securely.');
    } else {
      await Keychain.resetGenericPassword({ service });
    }
    credential.current = next;
  }

  async function saveSession() {
    if (credential.current && credential.current.token !== api.refreshToken) {
      await storeCredential({ ...credential.current, token: api.refreshToken });
    }
  }

  function clearScreen(nextMode) {
    api.restore();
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
      await storeCredential(null);
      clearScreen('password');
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
      await storeCredential({ pin, token: api.refreshToken, failures: 0 });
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
    const result = await api.request(path, { organization, ...options });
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

  async function applyProfile(account) {
    if (['ADMIN', 'HR'].includes(account.role)) await refreshDefaultOrganization();
    setProfile(account);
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
      const response = await request(path, type === 'application/pdf' ? { pdf: true } : { mime: type });
      await shareDocument(response, filename, type);
    });
  }

  const manager = ['ADMIN', 'HR'].includes(profile?.role);
  const admin = profile?.role === 'ADMIN';
  const availablePages = {
    ...primaryPages,
    profile: 'Profile',
    ...(manager && { employees: 'Employees', departments: 'Departments', payroll: 'Payroll runs', reports: 'Reports' }),
    ...(admin && { hr: 'HR accounts', sites: 'Work sites and access', billing: 'Billing' }),
  };

  function navigate(nextPage) {
    if (busy || !availablePages[nextPage]) return;
    Keyboard.dismiss();
    setDrawerOpen(false);
    setPage(nextPage);
    setError('');
  }

  function selectOrganization(nextOrganization) {
    setOrganization(nextOrganization);
    setRecords(null);
    setSummary(null);
    setError('');
    setDrawerOpen(false);
    if (nextOrganization == null) return submit(refreshDefaultOrganization);
  }

  const feedback = <>
    {busy && <ActivityIndicator accessibilityLabel="Loading" color={colors.green} />}
    {!!error && <Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
  </>;
  const signedIn = mode === 'dashboard' && profile;
  const pinMode = mode === 'setup' || mode === 'unlock';
  const organizationKey = organization ?? 'default';
  const organizationName = organization == null
    ? defaultOrganization?.name ?? profile?.organization_name
    : profile?.organizations?.find(company => company.id === organization)?.name;

  return (
    <KeyboardAvoidingView style={styles.safeArea} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
      {signedIn ? (
        <PayrollNavigation activePage={page} {...{ availablePages, drawerOpen, busy }}
          organizationName={manager ? organizationName || 'Default organization' : undefined}
          onNavigate={navigate} onOpenDrawer={() => { Keyboard.dismiss(); setDrawerOpen(true); }}
          onCloseDrawer={() => setDrawerOpen(false)} onSignOut={() => { setDrawerOpen(false); return signOut(); }}
          onLockApp={() => { clearScreen('unlock'); setError(''); }}
          organizationPicker={manager && profile.organizations?.length > 0 && (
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
            {page === 'attendance' && <Attendance key={organizationKey} {...{ request, submit, busy, styles }} />}
            {page === 'leave' && <Leave key={organizationKey} {...{ request, submit, busy, styles, profile }} />}
            {page === 'expenses' && <Expenses key={organizationKey} {...{ request, submit, busy, styles, profile, openDocument }} />}
            {page === 'sites' && admin && <WorkSites key={organizationKey} {...{ request, submit, busy, styles, openDocument }} />}
            {page === 'profile' && <Profile key={organizationKey} {...{ request, submit, busy, styles, profile }}
              defaultOrganizationName={defaultOrganization?.name ?? profile.organization_name}
              onProfileSaved={applyProfile} onOrganizationSaved={rememberOrganization} />}
            {availablePages[page] && ['employees', 'departments', 'payroll', 'hr'].includes(page) && (
              <Records key={organizationKey} resource={page} {...{ request, submit, busy, styles }} />
            )}
            {page === 'billing' && admin && <Billing key={organizationKey} {...{ request, submit, busy, styles }} />}
            {page === 'reports' && manager && <Reports key={organizationKey} {...{ request, submit, busy, styles, openDocument }} />}
          </ScrollView>
        </PayrollNavigation>
      ) : (
        <ScrollView contentContainerStyle={[styles.screen, localStyles.accessScreen]} keyboardShouldPersistTaps="handled">
          <View style={localStyles.brandPanel}>
            <Text style={localStyles.brand}>Agrieldo Payroll</Text>
          </View>
          {pinMode ? (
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
    paddingHorizontal: spacing.xl, paddingVertical: spacing.xxl, backgroundColor: colors.navyDeep,
    borderRadius: radii.lg, borderLeftColor: colors.orange, borderLeftWidth: spacing.xs,
  },
  brand: { color: colors.white, fontSize: 25, fontWeight: '700' },
});
