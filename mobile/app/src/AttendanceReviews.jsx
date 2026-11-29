import React, { useEffect, useState } from 'react';
import { Text, View } from 'react-native';
import PayrollButton from './ui/PayrollButton';
import PayrollTextInput from './ui/PayrollTextInput';
import PayrollDateInput from './ui/PayrollDateInput';
import PayrollTimeInput from './ui/PayrollTimeInput';
import { requestId } from './nativeTools';
import { fetchAllPages } from './pagination.mjs';
import { hasRole } from './workforce.mjs';

export default function AttendanceReviews({ request, submit, busy, styles, profile, initialShift, choices }) {
  const manager = hasRole(profile, 'ADMIN', 'HR', 'DEPARTMENT_MANAGER');
  const [rows, setRows] = useState(null), [page, setPage] = useState(1), [siteChoices, setSiteChoices] = useState([]), [loadError, setLoadError] = useState('');
  const [kind, setKind] = useState('correction'), [action, setAction] = useState('in'), [site, setSite] = useState(''), [shift, setShift] = useState('');
  const [employee, setEmployee] = useState(''), [date, setDate] = useState(''), [time, setTime] = useState(''), [reason, setReason] = useState('');
  const [notes, setNotes] = useState({}), [pending, setPending] = useState(null), [notice, setNotice] = useState('');
  useEffect(() => { if (initialShift) { setShift(String(initialShift.id)); setEmployee(String(initialShift.employee_id)); setKind('correction'); } }, [initialShift]);
  async function load(next = page) { const result = await request(`attendance/reviews/?page=${next}`); setRows(result); setPage(next); }
  useEffect(() => { Promise.all([load(1), fetchAllPages(request, 'work-sites/choices/').then(setSiteChoices)]).catch(error => setLoadError(error.message)); }, []);
  async function send(body) {
    setPending(body);
    try { await request('attendance/reviews/', { body }); setPending(null); setReason(''); setNotice('Request submitted for independent review. No absence or attendance action was recorded automatically.'); await load(1); }
    catch (error) { if (error.status && error.status < 500) setPending(null); throw error; }
  }
  function create() { return submit(async () => {
    if (!reason.trim()) throw new Error('Explain the correction or exception request.');
    const body = { kind, action, reason: reason.trim(), request_id: requestId() };
    if (employee) body.employee = Number(employee);
    if (kind === 'absence') { if (!date || !employee) throw new Error('Select the employee and absence date.'); body.date = date; }
    else {
      if (kind === 'correction' && shift) body.shift = Number(shift);
      if (site) body.site = Number(site);
      if (!body.shift && !body.site) throw new Error('Select a work site or an existing shift.');
      if (kind === 'correction') {
        if (!date || !time) throw new Error('Choose the proposed date and time.');
        const proposed = new Date(`${date}T${time}:00`);
        if (!Number.isFinite(proposed.getTime())) throw new Error('Choose a valid date and time.');
        body.proposed_at = proposed.toISOString();
      }
    }
    await send(body);
  }); }
  return <View style={styles.group}>
    <Text style={styles.sectionTitle}>Attendance corrections and exceptions</Text>
    <Text style={styles.detail}>GPS failure does not establish absence. Requests preserve original evidence and need an independent scoped reviewer.</Text>
    {!!loadError && <Text style={styles.error}>{loadError}</Text>}
    <View style={styles.choices}>{['correction', 'outside_exception', ...(manager ? ['absence'] : [])].map(value => <PayrollButton key={value} variant="secondary" title={value === 'correction' ? 'Time / missed scan correction' : value === 'outside_exception' ? 'Outside workplace exception' : 'Confirmed absence request'} disabled={busy || !!pending} onPress={() => setKind(value)} />)}</View>
    <Text style={styles.label}>Request type · {kind.replace('_', ' ')}</Text>
    {manager && <View><Text style={styles.label}>Employee · {choices?.employees?.find(row => String(row.id) === employee)?.name || 'Myself'}</Text><PayrollButton variant="secondary" title="Myself" disabled={busy || !!pending} onPress={() => setEmployee('')} />{choices?.employees?.map(row => <PayrollButton key={row.id} variant="secondary" title={row.name} disabled={busy || !!pending} onPress={() => setEmployee(String(row.id))} />)}</View>}
    {kind !== 'absence' && <>
      <View style={styles.choices}>{['in', 'out'].map(value => <PayrollButton key={value} variant="secondary" title={`${action === value ? 'Selected · ' : ''}Check ${value}`} disabled={busy || !!pending} onPress={() => setAction(value)} />)}</View>
      {kind === 'correction' && <PayrollTextInput accessibilityLabel="Existing shift ID" placeholder="Existing shift ID (optional for missing check-in)" keyboardType="number-pad" value={shift} onChangeText={setShift} editable={!busy && !pending} />}
      <Text style={styles.label}>Work site · {siteChoices.find(row => String(row.id) === site)?.name || 'Choose for a missing scan or outside exception'}</Text>
      {siteChoices.map(row => <PayrollButton key={row.id} variant="secondary" title={row.name} disabled={busy || !!pending} onPress={() => setSite(String(row.id))} />)}
    </>}
    {kind !== 'outside_exception' && <>
      <Text style={styles.label}>{kind === 'absence' ? 'Absence date' : 'Proposed attendance date'}</Text><PayrollDateInput label="Attendance review date" value={date} onChangeText={setDate} editable={!busy && !pending} />
      {kind === 'correction' && <><Text style={styles.label}>Proposed time · phone local timezone ({Intl.DateTimeFormat().resolvedOptions().timeZone})</Text><PayrollTimeInput label="Proposed attendance time" value={time} onChangeText={setTime} editable={!busy && !pending} /></>}
    </>}
    <PayrollTextInput accessibilityLabel="Attendance review request reason" placeholder="Reason and relevant circumstances" multiline maxLength={2000} value={reason} onChangeText={setReason} editable={!busy && !pending} />
    <PayrollButton title="Submit attendance review request" disabled={busy || !!pending || !reason.trim()} onPress={create} />
    {pending && <><Text style={styles.detail}>The response was not received. Retry the same request before editing.</Text><PayrollButton title="Retry review request" disabled={busy} onPress={() => submit(() => send(pending))} /><PayrollButton variant="secondary" title="Discard retry and refresh requests" disabled={busy} onPress={() => submit(async () => { await load(1); setPending(null); })} /></>}
    {!!notice && <Text style={styles.notice}>{notice}</Text>}
    {rows?.results?.map(row => <View key={row.id} style={styles.record}>
      <Text style={styles.label}>{row.kind.replace('_', ' ')} · {row.status}</Text><Text style={styles.detail}>Employee {row.employee_id} · {row.date || row.proposed_at || row.action}</Text><Text style={styles.body}>{row.reason}</Text>
      {!!row.review_reason && <Text style={styles.detail}>Decision · {row.review_reason}</Text>}
      {!!row.expires_at && <Text style={styles.detail}>Valid until · {new Date(row.expires_at).toLocaleString()}</Text>}
      {row.kind === 'outside_exception' && row.status === 'approved' && !row.consumed_at && <Text selectable style={styles.detail}>Outside exception ID · {row.id}</Text>}
      {manager && row.status === 'pending' && String(row.employee_id) !== String(profile.id) && <>
        <PayrollTextInput accessibilityLabel={`Decision reason ${row.id}`} placeholder="Independent review reason" value={notes[row.id] || ''} onChangeText={value => setNotes(current => ({ ...current, [row.id]: value }))} editable={!busy} maxLength={2000} />
        <View style={styles.choices}>{['approve', 'reject'].map(decision => <PayrollButton key={decision} variant={decision === 'reject' ? 'danger' : 'primary'} title={`${decision === 'approve' ? 'Approve' : 'Reject'} attendance request`} disabled={busy || !notes[row.id]?.trim()} onPress={() => submit(async () => { await request(`attendance/reviews/${row.id}/decide/`, { body: { decision, reason: notes[row.id].trim() } }); await load(); })} />)}</View>
      </>}
    </View>)}
    {!rows?.results?.length && <Text style={styles.empty}>No visible attendance review requests.</Text>}
    <View style={styles.choices}><PayrollButton variant="secondary" title="Previous review page" disabled={busy || !rows?.previous} onPress={() => submit(() => load(page - 1))} /><PayrollButton variant="secondary" title="Next review page" disabled={busy || !rows?.next} onPress={() => submit(() => load(page + 1))} /></View>
    <PayrollButton variant="secondary" title="Refresh attendance requests" disabled={busy} onPress={() => submit(() => load())} />
  </View>;
}
