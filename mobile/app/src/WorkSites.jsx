import React, { useState } from 'react';
import { Alert, Text, View } from 'react-native';
import PayrollButton from './ui/PayrollButton';
import PayrollTextInput from './ui/PayrollTextInput';

const emptySite = { name: '', latitude: '', longitude: '', radius_metres: '100', time_zone: 'Africa/Nairobi' };

export default function WorkSites({ request, submit, busy, styles, openDocument }) {
  const [sites, setSites] = useState(null);
  const [selected, setSelected] = useState(null);
  const [details, setDetails] = useState(emptySite);
  const [account, setAccount] = useState({ username: '', password: '', first_name: '', last_name: '' });
  const [created, setCreated] = useState('');
  const endpoint = selected ? `work-sites/${selected.id}/` : 'work-sites/';

  async function load() {
    const data = await request('work-sites/');
    setSites(Array.isArray(data) ? data : data.results);
  }

  function select(site) {
    setSelected(site);
    setDetails(site ? Object.fromEntries(Object.keys(emptySite).map(key => [key, String(site[key])])) : emptySite);
  }

  return (
    <>
      <Text accessibilityRole="header" style={styles.heading}>Work sites and access</Text>
      <View style={styles.group}>
        <Text style={styles.sectionTitle}>Work sites</Text>
        <PayrollButton variant="secondary" title="Load sites" disabled={busy} onPress={() => submit(load)} />
        {sites?.length === 0 && <Text style={styles.empty}>No work sites yet.</Text>}
        {sites?.map(site => <PayrollButton variant="secondary" key={site.id} title={site.name} onPress={() => select(site)} disabled={busy} />)}
        {selected && <PayrollButton variant="secondary" title="New site" onPress={() => select(null)} disabled={busy} />}
      </View>
      <View style={styles.group}>
        <Text style={styles.sectionTitle}>{selected ? selected.name : 'Create a work site'}</Text>
        {selected && <Text style={styles.status}>{selected.active ? 'Active' : 'Inactive'}</Text>}
        {Object.entries({
          name: 'Site name', latitude: 'Latitude', longitude: 'Longitude',
          radius_metres: 'Allowed radius (metres)', time_zone: 'IANA time zone',
        }).map(([key, label]) => (
          <View key={key} style={styles.field}>
            <Text style={styles.label}>{label}</Text>
            <PayrollTextInput value={details[key]} placeholder={label} accessibilityLabel={label}
              style={styles.input} editable={!busy}
              onChangeText={value => setDetails({ ...details, [key]: value })} />
          </View>
        ))}
        <PayrollButton title={selected ? 'Save site' : 'Create site'} disabled={busy || Object.values(details).some(value => !value.trim())}
          onPress={() => submit(async () => {
            select(await request(endpoint, { method: selected ? 'PATCH' : 'POST', body: details }));
            await load();
          })} />
        {selected && <>
          <PayrollButton variant="secondary" title="Download printable QR" disabled={busy} onPress={() =>
            openDocument(endpoint + 'qr/', `work-site-${selected.id}-qr`)} />
          <PayrollButton variant={selected.active ? 'danger' : 'secondary'} title={selected.active ? 'Deactivate site' : 'Reactivate site'} disabled={busy}
            onPress={() => submit(async () => {
              select(await request(endpoint, { method: 'PATCH', body: { active: !selected.active } }));
              await load();
            })} />
          <PayrollButton variant="danger" title="Replace QR code" disabled={busy} onPress={() => Alert.alert(
            'Replace printed QR code?', 'The current code will stop working. Download and print the replacement.',
            [{ text: 'Cancel', style: 'cancel' }, { text: 'Replace', onPress: () => submit(() =>
              request(endpoint + 'rotate-qr/', { body: {} })) }],
          )} />
        </>}
      </View>
      <View style={styles.group}>
        <Text style={styles.sectionTitle}>Create accountant account</Text>
        {Object.entries({
          username: 'Username', first_name: 'First name', last_name: 'Last name', password: 'Initial password',
        }).map(([key, label]) => (
          <View key={key} style={styles.field}>
            <Text style={styles.label}>{label}</Text>
            <PayrollTextInput value={account[key]} placeholder={label} accessibilityLabel={label}
              style={styles.input} editable={!busy} secureTextEntry={key === 'password'}
              autoCapitalize={key === 'username' || key === 'password' ? 'none' : 'words'}
              onChangeText={value => setAccount({ ...account, [key]: value })} />
          </View>
        ))}
        <PayrollButton title="Create accountant" disabled={busy || !account.username.trim() || !account.password}
          onPress={() => submit(async () => {
            const createdAccount = await request('accounts/', { body: { ...account, role: 'ACCOUNTANT' } });
            setCreated(createdAccount.username);
            setAccount({ username: '', password: '', first_name: '', last_name: '' });
          })} />
        {!!created && <Text style={styles.notice} accessibilityLiveRegion="polite">Accountant account created for {created}.</Text>}
      </View>
    </>
  );
}
