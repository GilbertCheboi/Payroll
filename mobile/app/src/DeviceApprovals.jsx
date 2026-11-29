import React, { useEffect, useState } from 'react';
import { Alert, Switch, Text, View } from 'react-native';
import PayrollButton from './ui/PayrollButton';
import PayrollTextInput from './ui/PayrollTextInput';
import { hasRole } from './workforce.mjs';

export default function DeviceApprovals({ request, submit, busy, styles, profile }) {
  const [rows, setRows] = useState(null), [page, setPage] = useState(1), [selected, setSelected] = useState(null);
  const [loadError, setLoadError] = useState('');
  const [reason, setReason] = useState(''), [verified, setVerified] = useState(false), [policy, setPolicy] = useState(null), [policyReason, setPolicyReason] = useState('');
  const manager = hasRole(profile, 'ADMIN', 'HR');
  async function load(nextPage = page) {
    const result = await request(`attendance/devices/?page=${nextPage}`); setRows(result); setPage(nextPage);
    setPolicy(await request('attendance/device-policy/'));
  }
  useEffect(() => { if (manager) load(1).catch(error => setLoadError(error.message)); }, []);
  if (!manager) return null;
  function decide(decision) {
    return submit(async () => {
      if (!reason.trim()) throw new Error('Provide a review reason.');
      if (decision === 'approve' && !verified) throw new Error('Confirm the employee and exact fingerprint were checked in person.');
      await request(`attendance/devices/${selected.id}/review/`, { body: { decision, reason: reason.trim(), verified_in_person: verified } });
      setSelected(null); setReason(''); setVerified(false); await load();
    });
  }
  return <View style={styles.group}>
    <Text style={styles.sectionTitle}>Attendance phone approvals</Text>
    {!!loadError && <Text style={styles.error}>{loadError}</Text>}
    <Text style={styles.detail}>Compare the full fingerprint with the employee in person. Approval replaces their previously active phone.</Text>
    {!rows?.results?.length && <Text style={styles.empty}>No phone registrations were found.</Text>}
    {rows?.results?.map(row => <View key={row.id} style={styles.record}>
      <Text style={styles.label}>{row.employee_name} · {row.label}</Text>
      <Text style={styles.status}>{row.status}</Text><Text selectable style={styles.detail}>{row.fingerprint}</Text>
      {!!row.review_reason && <Text style={styles.detail}>{row.review_reason}</Text>}
      {String(row.employee_id) !== String(profile.id) && ['pending', 'active'].includes(row.status) && <PayrollButton variant="secondary" title="Review this phone" disabled={busy} onPress={() => { setSelected(row); setReason(''); setVerified(false); }} />}
      {String(row.employee_id) === String(profile.id) && <Text style={styles.detail}>Another ADMIN or HR must review your phone.</Text>}
    </View>)}
    <View style={styles.choices}>
      <PayrollButton variant="secondary" title="Previous phone page" disabled={busy || !rows?.previous} onPress={() => submit(() => load(page - 1))} />
      <PayrollButton variant="secondary" title="Next phone page" disabled={busy || !rows?.next} onPress={() => submit(() => load(page + 1))} />
    </View>
    {selected && <View style={styles.record}>
      <Text style={styles.label}>Review {selected.employee_name} · {selected.label}</Text><Text selectable style={styles.detail}>{selected.fingerprint}</Text>
      <PayrollTextInput accessibilityLabel="Phone review reason" placeholder="Review reason" maxLength={500} value={reason} onChangeText={setReason} editable={!busy} />
      {selected.status === 'pending' && <>
        <Text style={styles.label}>I checked the employee and exact fingerprint in person</Text><Switch accessibilityLabel="Verified employee and phone in person" value={verified} onValueChange={setVerified} disabled={busy} />
        <PayrollButton title="Approve replacement or initial phone" disabled={busy || !verified || !reason.trim()} onPress={() => Alert.alert('Approve this fingerprint?', 'This revokes the employee’s previous active phone in this organization.', [{ text: 'Cancel', style: 'cancel' }, { text: 'Approve', onPress: () => decide('approve') }])} />
        <PayrollButton variant="danger" title="Reject phone" disabled={busy || !reason.trim()} onPress={() => decide('reject')} />
      </>}
      {selected.status === 'active' && <PayrollButton variant="danger" title="Revoke phone" disabled={busy || !reason.trim()} onPress={() => decide('revoke')} />}
      <PayrollButton variant="secondary" title="Cancel phone review" disabled={busy} onPress={() => setSelected(null)} />
    </View>}
    {policy && <Text style={styles.detail}>Approved employees · {policy.approved_employees} / {policy.active_employees} · Missing · {policy.missing_employees} · Independent approvers {policy.independent_approver_available ? 'available' : 'not ready'}</Text>}
    {hasRole(profile, 'ADMIN') && policy && <>
      <Text style={styles.label}>Approved-phone enforcement · {policy.required ? 'On' : 'Off'}</Text>
      <PayrollTextInput accessibilityLabel="Phone enforcement policy reason" placeholder="Policy change reason" maxLength={500} value={policyReason} onChangeText={setPolicyReason} editable={!busy} />
      <PayrollButton variant="secondary" title={policy.required ? 'Turn phone enforcement off' : 'Enable phone enforcement'} disabled={busy || !policyReason.trim()} onPress={() => Alert.alert('Change attendance phone policy?', 'The server checks employee phone readiness and independent approvers before enabling.', [{ text: 'Cancel', style: 'cancel' }, { text: 'Change policy', onPress: () => submit(async () => { const result = await request('attendance/device-policy/', { method: 'PATCH', body: { required: !policy.required, reason: policyReason.trim() } }); setPolicy(result); setPolicyReason(''); }) }])} />
    </>}
    <PayrollButton variant="secondary" title="Refresh phone approvals" disabled={busy} onPress={() => submit(() => load())} />
  </View>;
}
