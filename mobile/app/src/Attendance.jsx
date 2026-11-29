import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Modal, Platform, Text, View } from 'react-native';
import { Camera, CameraType } from 'react-native-camera-kit';
import { SafeAreaView } from 'react-native-safe-area-context';
import PayrollButton from './ui/PayrollButton';
import PayrollTextInput from './ui/PayrollTextInput';
import PayrollDateInput from './ui/PayrollDateInput';
import PayrollSelect from './ui/PayrollSelect';
import OverviewStats from './ui/OverviewStats';
import AttendanceDetail, { AttendanceCard } from './AttendanceDetail';
import AttendanceReviews from './AttendanceReviews';
import PhoneRegistration from './PhoneRegistration';
import DeviceApprovals from './DeviceApprovals';
import { createAttendanceClient } from './deviceAttendance.mjs';
import { attendanceNative } from './workforceNative';
import { currentLocation, requestCamera, requestId } from './nativeTools';
import { hasRole, operationCancelled } from './workforce.mjs';

export default function Attendance({ request, submit, busy, styles, profile, getSession, sessionKey, notificationRecord }) {
  const context = useRef(); context.current = { request, getSession };
  const client = useMemo(() => createAttendanceClient({ request: (...args) => context.current.request(...args), native: attendanceNative, platform: Platform.OS, getSession: () => context.current.getSession?.() ?? sessionKey }), [sessionKey]);
  const phoneClient = useMemo(() => createAttendanceClient({ request: (...args) => context.current.request(...args), native: attendanceNative, platform: Platform.OS, getSession: () => context.current.getSession?.() ?? sessionKey }), [sessionKey]);
  const mounted = useRef(true), scanGeneration = useRef(0), scanned = useRef(false);
  const [action, setAction] = useState(null), [working, setWorking] = useState(false), [retry, setRetry] = useState(false), [status, setStatus] = useState(null);
  const [history, setHistory] = useState(null), [dashboard, setDashboard] = useState(null), [page, setPage] = useState(1), [rosterPage, setRosterPage] = useState(1);
  const [choices, setChoices] = useState({}), [filters, setFilters] = useState({ date: '', employee: '', department: '', branch: '', location: '', status: '' });
  const [remarks, setRemarks] = useState(''), [outsideReason, setOutsideReason] = useState(''), [exceptionId, setExceptionId] = useState('');
  const [detail, setDetail] = useState(null), [correction, setCorrection] = useState(null), [showReviews, setShowReviews] = useState(false), [notice, setNotice] = useState(''), [loadError, setLoadError] = useState('');
  const manager = hasRole(profile, 'ADMIN', 'HR', 'DEPARTMENT_MANAGER');
  function query(values) { return new URLSearchParams(Object.entries(values).filter(([, value]) => value !== '' && value != null)).toString(); }
  async function refresh(nextPage = 1, nextRoster = 1) {
    const params = query({ ...filters, status: ['open', 'checked_out'].includes(filters.status) ? filters.status : '', page: nextPage });
    const [own, shifts, summary] = await Promise.all([
      request('attendance/'), request(`attendance/history/?${params}`), manager ? request(`attendance/dashboard/?${query({ ...filters, page: nextRoster })}`) : Promise.resolve(null),
    ]);
    if (!mounted.current) return;
    setStatus(own); setHistory(shifts); setDashboard(summary); setPage(nextPage); setRosterPage(nextRoster);
  }
  useEffect(() => {
    mounted.current = true;
    Promise.all([refresh(), request('attendance/filter-choices/').then(value => { if (mounted.current) setChoices(value); })]).catch(error => { if (mounted.current) setLoadError(error.message); });
    return () => { mounted.current = false; scanGeneration.current++; client.cancel(); phoneClient.cancel(); };
  }, [client]);
  useEffect(() => { if (notificationRecord?.check_in_at) setDetail(notificationRecord); else if (notificationRecord?.kind) setShowReviews(true); }, [notificationRecord]);
  function cancel() {
    scanGeneration.current++; const result = client.cancel(); setAction(null); setWorking(false); setRetry(false);
    setNotice(result.mayHaveRecorded ? 'The action was already sent. Refresh attendance to check whether it was recorded.' : 'Attendance operation cancelled.');
  }
  function start(nextAction) {
    const epoch = ++scanGeneration.current;
    submit(async () => { await requestCamera(); if (mounted.current && scanGeneration.current === epoch) { scanned.current = false; setAction(nextAction); setNotice(''); } });
  }
  function onScan(event) {
    if (scanned.current || !action) return; scanned.current = true;
    const code = event.nativeEvent.codeStringValue, selectedAction = action, epoch = scanGeneration.current;
    setAction(null); setWorking(true);
    submit(async () => {
      const check = () => { if (!mounted.current || epoch !== scanGeneration.current) throw operationCancelled(); };
      try {
        const location = await currentLocation(); check();
        await client.scan({ code, action: selectedAction, location, request_id: requestId(), remarks, outside_reason: outsideReason, exception_id: exceptionId }); check();
        setRetry(false); setNotice(`Check-${selectedAction} recorded.`); await refresh();
      } catch (error) {
        if (error.code === 'E_OPERATION_CANCELLED') { if (mounted.current) setNotice(error.message); return; }
        if (mounted.current) { setRetry(client.pending()?.kind === 'attendance'); if (error.data?.correction_url || /location|GPS|accuracy/i.test(error.message)) setShowReviews(true); }
        throw error;
      } finally { if (mounted.current) setWorking(false); }
    });
  }
  async function openShift(id) { setDetail(await request(`attendance/shifts/${id}/`)); }
  const statusChoices = ['present', 'open', 'checked_out', 'on_leave', 'late', 'outside', 'not_recorded', 'confirmed_absent'].map(id => ({ id, name: id.replaceAll('_', ' ') }));
  return <>
    <Text accessibilityRole="header" style={styles.heading}>Attendance</Text>
    {!!loadError && <Text style={styles.error}>{loadError}</Text>}
    {profile.payroll_profile ? <View style={styles.group}>
      <Text style={styles.sectionTitle}>My check-in and check-out</Text>
      <Text style={styles.detail}>Location is captured only when you record an action. Remote attendance is allowed unless the organization explicitly enables geofencing.</Text>
      {status?.last_event && <Text style={styles.body}>{status.last_event.action === 'in' ? 'Checked in' : 'Checked out'} · {status.last_event.site} · {new Date(status.last_event.recorded_at).toLocaleString()}</Text>}
      <PayrollTextInput accessibilityLabel="Attendance remarks" placeholder="Remarks (optional)" maxLength={2000} multiline value={remarks} onChangeText={setRemarks} editable={!busy && !retry} />
      <PayrollTextInput accessibilityLabel="Outside workplace reason" placeholder="Outside workplace reason, if required by policy" maxLength={2000} multiline value={outsideReason} onChangeText={setOutsideReason} editable={!busy && !retry} />
      <PayrollTextInput accessibilityLabel="Approved outside exception ID" placeholder="Approved outside exception ID, if geofencing requires it" value={exceptionId} onChangeText={setExceptionId} editable={!busy && !retry} />
      <View style={styles.choices}><PayrollButton style={styles.choice} title="Check in" disabled={busy || retry || status?.checked_in === true} onPress={() => start('in')} /><PayrollButton style={styles.choice} variant="secondary" title="Check out" disabled={busy || retry || status?.checked_in === false} onPress={() => start('out')} /></View>
      {working && <PayrollButton variant="danger" title="Cancel attendance operation" onPress={cancel} />}
      {retry && <><Text style={styles.detail}>A response was lost. Retry the original proof to check the committed result without creating a duplicate.</Text><PayrollButton title="Retry last attendance proof" disabled={busy} onPress={() => submit(async () => { try { await client.retry(); setNotice('Attendance result confirmed.'); await refresh(); } finally { setRetry(client.pending()?.kind === 'attendance'); } })} /><PayrollButton variant="secondary" title="Discard retry and refresh" disabled={busy} onPress={() => submit(async () => { await refresh(); client.cancel(); setRetry(false); })} /></>}
      {!!notice && <Text style={styles.notice}>{notice}</Text>}
      <PayrollButton variant="secondary" title="Refresh attendance" disabled={busy} onPress={() => submit(() => refresh())} />
      <PayrollButton variant="secondary" title="Request a correction or outside exception" disabled={busy} onPress={() => setShowReviews(value => !value)} />
    </View> : <Text style={styles.empty}>This membership has no payroll employee profile. You can open records and review requests within your organization permissions.</Text>}
    {detail && <><AttendanceDetail shift={detail} styles={styles} onClose={() => setDetail(null)} /><PayrollButton variant="secondary" title="Request a correction for this shift" disabled={busy} onPress={() => { setCorrection(detail); setShowReviews(true); }} /></>}
    <View style={styles.group}>
      <Text style={styles.sectionTitle}>Attendance filters</Text><PayrollDateInput label="Attendance date" value={filters.date} onChangeText={date => setFilters(current => ({ ...current, date }))} editable={!busy} />
      {manager && ['employee', 'department', 'branch'].map(field => <PayrollSelect key={field} label={field[0].toUpperCase() + field.slice(1)} styles={styles} choices={choices[field === 'employee' ? 'employees' : field === 'department' ? 'departments' : 'branches'] || []} value={filters[field]} onChange={value => setFilters(current => ({ ...current, [field]: value }))} disabled={busy} />)}
      <PayrollSelect label="Workplace location" styles={styles} choices={[{ id: 'inside', name: 'Inside workplace' }, { id: 'outside', name: 'Outside workplace' }]} value={filters.location} onChange={location => setFilters(current => ({ ...current, location }))} disabled={busy} />
      <PayrollSelect label="Attendance status" styles={styles} choices={statusChoices} value={filters.status} onChange={value => setFilters(current => ({ ...current, status: value }))} disabled={busy} />
      <PayrollButton title="Apply attendance filters" disabled={busy} onPress={() => submit(() => refresh())} />
    </View>
    {dashboard && <>
      <OverviewStats items={[['Total employees', 'total_employees'], ['Present', 'present'], ['On leave', 'on_leave'], ['Late', 'late'], ['Outside', 'outside'], ['Checked out', 'checked_out'], ['Open shifts', 'open'], ['Not recorded', 'not_recorded'], ['Confirmed absent', 'confirmed_absent'], ['Hours', 'total_hours']].map(([label, key]) => ({ label, value: dashboard[key] }))} />
      <View style={styles.group}><Text style={styles.sectionTitle}>Team attendance · {dashboard.date}</Text><Text style={styles.detail}>Not recorded is separate from independently confirmed absence.</Text>
        {dashboard.roster?.results?.map(row => <View key={row.employee_id} style={styles.record}><Text style={styles.label}>{row.employee_name}</Text><Text style={styles.detail}>{[row.employee_reference, row.department_name].filter(Boolean).join(' · ')}</Text><Text style={styles.status}>{row.status.replaceAll('_', ' ')} · {row.location_status}</Text><Text style={styles.detail}>{row.total_hours} hours{row.late ? ' · late arrival' : ''}</Text>{row.shift_ids.map(id => <PayrollButton key={id} variant="secondary" title="View recorded shift" disabled={busy} onPress={() => submit(() => openShift(id))} />)}</View>)}
        {!dashboard.roster?.results?.length && <Text style={styles.empty}>No employees match these filters.</Text>}
        <View style={styles.choices}><PayrollButton variant="secondary" title="Previous team page" disabled={busy || !dashboard.roster?.previous} onPress={() => submit(() => refresh(page, rosterPage - 1))} /><PayrollButton variant="secondary" title="Next team page" disabled={busy || !dashboard.roster?.next} onPress={() => submit(() => refresh(page, rosterPage + 1))} /></View>
      </View>
    </>}
    <Text style={styles.sectionTitle}>{manager ? 'Visible attendance history' : 'My attendance history'}</Text>
    {history?.results?.map(shift => <AttendanceCard key={shift.id} shift={shift} styles={styles} onOpen={() => submit(() => openShift(shift.id))} />)}
    {!history?.results?.length && <Text style={styles.empty}>No recorded shifts match these filters.</Text>}
    <View style={styles.choices}><PayrollButton variant="secondary" title="Previous history page" disabled={busy || !history?.previous} onPress={() => submit(() => refresh(page - 1, rosterPage))} /><PayrollButton variant="secondary" title="Next history page" disabled={busy || !history?.next} onPress={() => submit(() => refresh(page + 1, rosterPage))} /></View>
    {showReviews && <AttendanceReviews {...{ request, submit, busy, styles, profile, choices }} initialShift={correction} />}
    {profile.payroll_profile && <PhoneRegistration client={phoneClient} {...{ submit, busy, styles }} supported={Platform.OS === 'android' && !!attendanceNative} />}
    <DeviceApprovals {...{ request, submit, busy, styles, profile }} />
    <Modal visible={!!action} onRequestClose={cancel}><SafeAreaView style={styles.cameraSurface}><Text style={styles.label}>Scan the current work-site QR code</Text>{action && <Camera style={styles.cameraPreview} cameraType={CameraType.Back} scanBarcode onReadCode={onScan} />}<PayrollButton variant="secondary" title="Cancel scan" onPress={cancel} /></SafeAreaView></Modal>
  </>;
}
