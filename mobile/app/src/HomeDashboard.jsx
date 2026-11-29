import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { colors, radii, spacing, styles } from './theme';
import PayrollButton from './ui/PayrollButton';
import PayrollTextInput from './ui/PayrollTextInput';
import { hasRole } from './workforce.mjs';

const metricLabels = {
  baseContractPay: 'Base contract pay',
  nextPayday: 'Next payday',
  leaveBalance: 'Leave balance',
  totalEmployees: 'Employees',
  peopleOnLeave: 'People on leave',
  payrollRuns: 'Payroll runs',
  monthlyGrossProcessing: 'Gross payroll',
  netPayReady: 'Net pay ready',
  paidOut: 'Paid out',
  totalDeductions: 'Total deductions',
  pendingCycles: 'Pending cycles',
};

export default function HomeDashboard({
  profile, summary, records, organizationName, busy, year, availablePages,
  onYearChange, onNavigate, onLoadOverview, onLoadPayroll, onPayslip, onP9,
}) {
  return (
    <>
      <View style={s.hero}>
        <Text style={s.homeLabel}>Home</Text>
        <Text accessibilityRole="header" style={s.greeting}>Welcome, {profile.first_name || profile.username}</Text>
        {!!organizationName && <Text style={s.organization}>{organizationName}</Text>}
      </View>

      {(profile.payroll_profile || hasRole(profile, 'ADMIN', 'HR')) && <View style={styles.card}>
        <Text accessibilityRole="header" style={s.title}>Payroll overview</Text>
        {summary && <View style={s.metrics}>
          {Object.entries(summary).map(([key, value]) => (
            <View key={key} style={s.metric}>
              <Text style={s.metricLabel}>{metricLabels[key] ?? key}</Text>
              <Text style={s.metricValue}>{typeof value === 'number' ? value.toLocaleString() : value}</Text>
            </View>
          ))}
        </View>}
        <PayrollButton title={summary ? 'Refresh overview' : 'Load overview'} onPress={onLoadOverview}
          disabled={busy} variant={summary ? 'secondary' : 'primary'} />
      </View>}

      <View style={styles.card}>
        <Text accessibilityRole="header" style={s.title}>Quick links</Text>
        <PayrollButton title="Open attendance" disabled={busy} onPress={() => onNavigate('attendance')} />
        <View style={s.shortcutGrid}>
          {['notifications', 'approvals', 'leave', 'expenses', 'profile', 'employees', 'payroll', 'billing', 'organizationAdmin'].filter(page => availablePages[page]).map(page => (
            <PayrollButton key={page} title={availablePages[page]} variant="secondary" disabled={busy}
              onPress={() => onNavigate(page)} style={s.shortcut} />
          ))}
        </View>
      </View>

      {profile.payroll_profile && <View style={styles.card}>
        <Text accessibilityRole="header" style={s.title}>P9 tax certificate</Text>
        <Text style={styles.label}>Tax year</Text>
        <PayrollTextInput accessibilityLabel="Tax year" value={year} editable={!busy}
          onChangeText={onYearChange} keyboardType="number-pad" maxLength={4} />
        <PayrollButton title="Download P9 (PDF)" variant="secondary" disabled={busy || !/^[0-9]{4}$/.test(year)}
          onPress={onP9} />
      </View>}

      {profile.payroll_profile && <View style={styles.card}>
        <Text accessibilityRole="header" style={s.title}>Pay history</Text>
        <PayrollButton title={records ? 'Refresh pay history' : 'Load pay history'} variant="secondary"
          onPress={onLoadPayroll} disabled={busy} />
        {records?.length === 0 && <Text style={s.secondaryText}>No processed payslips are available.</Text>}
        {records?.map(record => (
          <View key={record.id} style={styles.record}>
            <Text style={styles.label}>{record.payroll_run_name}</Text>
            <Text style={s.secondaryText}>{record.payroll_start_date}</Text>
            <Text style={s.pay}>Net pay  {record.net_pay}</Text>
            <PayrollButton title="Download payslip (PDF)" variant="secondary" disabled={busy}
              accessibilityLabel={`Download payslip for ${record.payroll_run_name}`} onPress={() => onPayslip(record.id)} />
          </View>
        ))}
      </View>}
    </>
  );
}

const s = StyleSheet.create({
  hero: { backgroundColor: colors.navy, borderRadius: radii.lg, padding: spacing.xl, gap: spacing.sm },
  homeLabel: { color: colors.orange, fontSize: 14, fontWeight: '700' },
  greeting: { color: colors.white, fontSize: 29, fontWeight: '700' },
  organization: { color: colors.offWhite, fontSize: 16 },
  title: { fontSize: 20, fontWeight: '700', color: colors.ink },
  metrics: { gap: spacing.sm },
  metric: {
    flexDirection: 'row', flexWrap: 'wrap', alignItems: 'baseline', justifyContent: 'space-between',
    gap: spacing.xs, paddingVertical: spacing.sm, borderBottomWidth: 1, borderColor: colors.border,
  },
  metricLabel: { color: colors.muted, fontSize: 15 },
  metricValue: { color: colors.navyDeep, fontSize: 18, fontWeight: '700', fontVariant: ['tabular-nums'] },
  shortcutGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  shortcut: { flexBasis: '46%', flexGrow: 1 },
  secondaryText: { color: colors.muted, fontSize: 15 },
  pay: { color: colors.ink, fontSize: 16, fontWeight: '600', marginVertical: spacing.xs },
});
