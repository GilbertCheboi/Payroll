import React, { useEffect, useState } from 'react';
import { Alert, Text, View } from 'react-native';
import PayrollButton from './ui/PayrollButton';
import PayrollTextInput from './ui/PayrollTextInput';

export default function PhoneRegistration({ client, submit, busy, styles, supported }) {
  const [phone, setPhone] = useState(null);
  const [candidate, setCandidate] = useState(null);
  const [label, setLabel] = useState('');
  const [notice, setNotice] = useState('');
  const [retry, setRetry] = useState(false);
  async function load() { const result = await client.loadPhone(); setPhone(result); return result; }
  useEffect(() => { load().catch(error => setNotice(error.message)); }, [client]);
  function work(action) { return submit(async () => { try { await action(); } finally { setRetry(client.pending()?.kind === 'registration'); } }); }
  function replace() {
    Alert.alert('Create replacement phone key?', 'Your approved key stays available while the replacement is pending. An independent ADMIN or HR must approve the new fingerprint.', [
      { text: 'Cancel', style: 'cancel' }, { text: 'Create replacement', onPress: () => work(async () => { const key = await client.prepareKey(true); setCandidate(key); await load(); setNotice('Replacement key created. Submit it for independent approval.'); }) },
    ]);
  }
  return <View style={styles.group}>
    <Text style={styles.sectionTitle}>My attendance phone</Text>
    <Text style={styles.detail}>{!phone ? 'Loading attendance phone policy…' : phone.policy?.required ? 'Approved phone required for attendance.' : 'Approved-phone enforcement is off. Registration remains available.'}</Text>
    {!supported && <Text style={styles.empty}>Phone signing is available in the updated Android app. Account features remain available here.</Text>}
    {phone?.policy?.legacy && <Text style={styles.empty}>The server needs an update before phone registration is available.</Text>}
    {phone?.active && <Text style={styles.notice}>This phone has an approved key.</Text>}
    {phone?.keys?.length === 0 && supported && <Text style={styles.empty}>No attendance key is stored for this account and organization.</Text>}
    {phone?.keys?.map(key => {
      const row = phone.devices.find(device => device.fingerprint === key.fingerprint);
      return <View key={key.fingerprint} style={styles.record}>
        <Text style={styles.label}>{row?.label || 'Local registration key'} · {row?.status || 'Not submitted'}</Text>
        <Text selectable style={styles.detail}>{key.fingerprint}</Text>
        <Text style={styles.detail}>{key.hardware_backed == null ? 'Hardware protection unavailable' : key.hardware_backed ? 'Local hardware protection reported' : 'Hardware protection not reported'} · not remote attestation</Text>
        {!!row?.review_reason && <Text style={styles.body}>{row.review_reason}</Text>}
        {!['active', 'pending', 'revoked'].includes(row?.status) && <PayrollButton variant="secondary" title={candidate?.fingerprint === key.fingerprint ? 'Selected registration key' : 'Use this registration key'} disabled={busy} onPress={() => setCandidate(key)} />}
      </View>;
    })}
    {supported && !phone?.policy?.legacy && <>
      <PayrollButton variant="secondary" title="Create or recover initial phone key" disabled={busy || retry} onPress={() => work(async () => { setCandidate(await client.prepareKey()); await load(); })} />
      <PayrollButton variant="secondary" title="Create replacement key" disabled={busy || retry} onPress={replace} />
      {candidate && <>
        <Text selectable style={styles.detail}>Selected fingerprint · {candidate.fingerprint}</Text>
        <PayrollTextInput accessibilityLabel="Attendance phone label" placeholder="Recognizable phone label" maxLength={100} value={label} onChangeText={setLabel} editable={!busy && !retry} />
        <PayrollButton title="Submit phone for approval" disabled={busy || retry || !label.trim()} onPress={() => work(async () => { await client.enroll({ label, key: candidate }); setCandidate(null); setNotice('Phone submitted. Show the exact fingerprint to ADMIN or HR in person.'); await load(); })} />
      </>}
      {retry && <>
        <Text style={styles.detail}>The registration response was not received. Retry the same proof before starting a replacement.</Text>
        <PayrollButton title="Retry phone registration" disabled={busy} onPress={() => work(async () => { await client.retry(); setCandidate(null); await load(); })} />
        <PayrollButton variant="secondary" title="Discard registration retry" disabled={busy} onPress={() => { client.cancel(); setRetry(false); }} />
      </>}
    </>}
    {!!notice && <Text style={styles.notice}>{notice}</Text>}
    <PayrollButton variant="secondary" title="Refresh phone status" disabled={busy || retry} onPress={() => submit(load)} />
    <Text style={styles.detail}>No biometric data, IMEI or advertising ID is collected. Reinstalling or losing a key can require replacement approval. Do not clear working app data.</Text>
  </View>;
}
