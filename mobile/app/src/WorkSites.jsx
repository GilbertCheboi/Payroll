import React, { useState } from 'react';
import { Alert, Text, View } from 'react-native';
import PayrollButton from './ui/PayrollButton';
import PayrollTextInput from './ui/PayrollTextInput';
import { fetchAllPages } from './pagination.mjs';

const emptySite = { name: '', latitude: '', longitude: '', radius_metres: '100', time_zone: 'Africa/Nairobi' };

export default function WorkSites({ request, submit, busy, styles, openDocument }) {
  const [sites, setSites] = useState(null);
  const [selected, setSelected] = useState(null);
  const [qrInfo, setQrInfo] = useState(null);
  const [details, setDetails] = useState(emptySite);
  const endpoint = selected ? `work-sites/${selected.id}/` : 'work-sites/';

  async function load() {
    setSites(await fetchAllPages(request, 'work-sites/'));
  }

  const latitude = Number(details.latitude);
  const longitude = Number(details.longitude);
  const radius = Number(details.radius_metres);
  const validSite = !!details.name.trim() && !!details.latitude.trim() && !!details.longitude.trim() &&
    !!details.radius_metres.trim() && !!details.time_zone.trim() &&
    Number.isFinite(latitude) && latitude >= -90 && latitude <= 90 &&
    Number.isFinite(longitude) && longitude >= -180 && longitude <= 180 &&
    Number.isInteger(radius) && radius >= 10 && radius <= 5000;

  function select(site) {
    setSelected(site);
    setQrInfo(null);
    setDetails(site ? Object.fromEntries(Object.keys(emptySite).map(key => [key, String(site[key])])) : emptySite);
  }

  return (
    <>
      <Text accessibilityRole="header" style={styles.heading}>Work sites</Text>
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
              keyboardType={key === 'radius_metres' ? 'number-pad' : ['latitude', 'longitude'].includes(key) ? 'decimal-pad' : 'default'}
              onChangeText={value => setDetails({ ...details, [key]: value })} />
          </View>
        ))}
        <Text style={styles.detail}>Coordinates must be valid latitude/longitude. Radius must be 10–5,000 metres; use an IANA time zone such as Africa/Nairobi.</Text>
        <PayrollButton title={selected ? 'Save site' : 'Create site'} disabled={busy || !validSite}
          onPress={() => submit(async () => {
            select(await request(endpoint, { method: selected ? 'PATCH' : 'POST', body: details }));
            await load();
          })} />
        {selected && <>
          <Text style={styles.detail}>New QR codes are signed and expire under the organization policy. Replacing a code invalidates older signed and legacy versions.</Text>
          <PayrollButton variant="secondary" title="View newly generated QR validity" disabled={busy} onPress={() => submit(async () => setQrInfo(await request(endpoint + 'code/')))} />
          {qrInfo && <Text style={styles.detail}>Version {qrInfo.version} · newly generated code expires {new Date(qrInfo.expires_at).toLocaleString()} · older legacy printed codes {qrInfo.legacy_allowed ? 'remain allowed until rotation or policy change' : 'are disabled'}</Text>}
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
    </>
  );
}
