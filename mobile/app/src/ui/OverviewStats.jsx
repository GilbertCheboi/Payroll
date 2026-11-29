import React from 'react';
import { Text, View } from 'react-native';
import { colors, radii, spacing } from '../theme';
export default function OverviewStats({ items }) {
  return <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm }}>
    {items.map(({ label, value, color = colors.navy }) => <View key={label}
      style={{ flex: 1, minWidth: 80, padding: spacing.md, borderRadius: radii.md,
        backgroundColor: colors.white, borderWidth: 1, borderColor: colors.border, gap: spacing.xs }}>
      <Text style={{ color, fontSize: 27, fontWeight: '700' }}>{value}</Text>
      <Text style={{ color: colors.muted, fontSize: 13, lineHeight: 18 }}>{label}</Text>
    </View>)}
  </View>;
}
