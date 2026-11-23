import React, { useState } from 'react';
import { Text, View } from 'react-native';
import PayrollButton from './ui/PayrollButton';
import PayrollTextInput from './ui/PayrollTextInput';

const initial = { leave_type: 'ANNUAL', start_date: '', end_date: '', reason: '' };
const labels = { ANNUAL: 'Annual', SICK: 'Sick', PERSONAL: 'Personal', MATERNITY: 'Maternity',
  PATERNITY: 'Paternity', UNPAID: 'Unpaid', OTHER: 'Other' };

export default function Leave({ request, submit, busy, styles, profile }) {
  const [form, setForm] = useState(initial);
  const [entries, setEntries] = useState(null);
  const [notes, setNotes] = useState({});
  const reviewer = ['ADMIN', 'HR'].includes(profile.role);

  async function load() {
    const result = await request('leaves/');
    setEntries(Array.isArray(result) ? result : result.results);
  }

  return (
    <>
      <Text accessibilityRole="header" style={styles.heading}>{reviewer ? 'Leave requests' : 'My leave'}</Text>
      <View style={styles.group}>
        <Text style={styles.sectionTitle}>Request history</Text>
        <PayrollButton variant="secondary" title="Load leave requests" disabled={busy} onPress={() => submit(load)} />
        {entries?.length === 0 && <Text style={styles.empty}>No leave requests.</Text>}
        {entries?.map(entry => (
          <View key={entry.id} style={styles.record}>
            <Text style={styles.label}>{labels[entry.leave_type]}</Text>
            <Text style={styles.status}>{entry.status}</Text>
            {reviewer && <Text style={styles.body}>{entry.employee_name}</Text>}
            <Text style={styles.detail}>{entry.start_date} to {entry.end_date}</Text>
            <Text style={styles.body}>{entry.reason}</Text>
            {!!entry.review_note && <Text style={styles.body}>Review note  {entry.review_note}</Text>}
            {reviewer && entry.status === 'PENDING' && <>
              <Text style={styles.label}>Review note</Text>
              <PayrollTextInput accessibilityLabel="Review note" placeholder="Review note" style={styles.input}
                editable={!busy} value={notes[entry.id] || ''} onChangeText={text => setNotes({ ...notes, [entry.id]: text })} />
              {['approve', 'reject'].map(action => (
                <PayrollButton variant={action === 'approve' ? 'primary' : 'danger'} key={action} title={action === 'approve' ? 'Approve leave' : 'Reject leave'} disabled={busy}
                  onPress={() => submit(async () => {
                    await request(`leaves/${entry.id}/${action}/`, { body: { review_note: notes[entry.id] || '' } });
                    await load();
                  })} />
              ))}
            </>}
          </View>
        ))}
      </View>
      {profile.role === 'EMPLOYEE' && <View style={styles.group}>
        <Text style={styles.sectionTitle}>Request leave</Text>
        <Text style={styles.label}>Leave type</Text>
        <View style={styles.choices}>
          {Object.entries(labels).map(([value, name]) => (
            <PayrollButton variant="secondary" style={styles.choice} key={value} title={form.leave_type === value ? `✓ ${name}` : name} disabled={busy || form.leave_type === value}
              onPress={() => setForm({ ...form, leave_type: value })} />
          ))}
        </View>
        {Object.entries({ start_date: 'Start date (YYYY-MM-DD)', end_date: 'End date (YYYY-MM-DD)', reason: 'Reason' })
          .map(([key, label]) => (
            <View key={key} style={styles.field}>
              <Text style={styles.label}>{label}</Text>
              <PayrollTextInput accessibilityLabel={label} placeholder={label} style={styles.input}
                value={form[key]} editable={!busy} onChangeText={value => setForm({ ...form, [key]: value })} />
            </View>
          ))}
        <PayrollButton title="Request leave" disabled={busy || !form.start_date || !form.end_date || !form.reason.trim()}
          onPress={() => submit(async () => {
            await request('leaves/', { body: form });
            setForm(initial);
            await load();
          })} />
      </View>}
    </>
  );
}
