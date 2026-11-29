import React from 'react';
import { Text, View } from 'react-native';
import AttendanceMap from './AttendanceMap';
import PayrollButton from './ui/PayrollButton';
import { evidencePoints } from './workforce.mjs';

export function attendanceTime(value) { return value ? new Date(value).toLocaleString(undefined, { timeZone: 'Africa/Nairobi' }) : '—'; }
export function AttendanceCard({ shift, styles, onOpen }) {
  const evidence = evidencePoints(shift);
  const outside = evidence.some(event => event.inside_workplace === false);
  return <View style={[styles.card, { borderLeftWidth: 4, borderLeftColor: outside ? '#FFA500' : '#1C856B' }]}>
    <Text style={[styles.label, { fontSize: 19, color: '#333333' }]}>{shift.employee_name}</Text>
    <Text style={styles.status}>{shift.status === 'open' ? 'Checked in · open shift' : 'Checked out'}</Text>
    <Text style={styles.body}>Check in · {attendanceTime(shift.check_in_at)}</Text>
    <Text style={styles.body}>Check out · {attendanceTime(shift.check_out_at)}</Text>
    <Text style={styles.detail}>{shift.total_hours == null ? 'Hours unavailable' : `${shift.total_hours} hours`} · {outside ? 'Outside workplace' : evidence.length ? 'Recorded workplace evidence' : 'No GPS evidence'}</Text>
    {evidence.map(event => <View key={event.action}>
      <Text style={styles.detail}>{event.action === 'in' ? 'In' : 'Out'} · {event.location_label || event.landmark || event.area || `GPS ${event.latitude.toFixed(5)}, ${event.longitude.toFixed(5)}`}{(event.location_label || event.landmark || event.area) ? ' · approximate' : ''}</Text>
      {!!event.attribution && <Text style={styles.detail}>{event.attribution}</Text>}
    </View>)}
    <PayrollButton variant="secondary" title="View attendance details" onPress={onOpen} />
  </View>;
}
export default function AttendanceDetail({ shift, styles, onClose }) {
  return <View style={styles.group}>
    <Text style={styles.sectionTitle}>Attendance details</Text>
    <Text style={styles.label}>{shift.employee_name}</Text>
    <Text style={styles.body}>In · {attendanceTime(shift.check_in_at)} · {shift.check_in_site || 'Site unavailable'}</Text>
    <Text style={styles.body}>Out · {attendanceTime(shift.check_out_at)} · {shift.check_out_site || '—'}</Text>
    <Text style={styles.detail}>{shift.total_hours ?? '—'} hours · {shift.status}</Text>
    <AttendanceMap shift={shift} styles={styles} />
    {evidencePoints(shift).map(event => <View key={event.action} style={styles.record}>
      <Text style={styles.label}>{event.action === 'in' ? 'Check-in' : 'Check-out'} evidence</Text>
      <Text style={styles.detail}>{[event.department_name, event.branch_name].filter(Boolean).join(' · ')}</Text>
      <Text style={styles.detail}>{event.inside_workplace ? 'Inside workplace' : 'Outside workplace'} · measured {attendanceTime(event.measured_at)}</Text>
      {!!event.remarks && <Text style={styles.body}>Remarks · {event.remarks}</Text>}
      {!!event.outside_reason && <Text style={styles.body}>Outside reason · {event.outside_reason}</Text>}
      {!!event.attribution && <Text style={styles.detail}>{event.attribution}</Text>}
    </View>)}
    {!!shift.reviews?.length && <Text style={styles.label}>Reviewed adjustments</Text>}
    {shift.reviews?.map(review => <View key={review.id} style={styles.record}><Text style={styles.body}>{review.kind} · {review.status}</Text><Text style={styles.detail}>{review.reason}</Text><Text style={styles.detail}>{review.review_reason}</Text></View>)}
    <PayrollButton variant="secondary" title="Close details" onPress={onClose} />
  </View>;
}
