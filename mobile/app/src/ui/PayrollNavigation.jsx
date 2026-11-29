import BrandLogo from './BrandLogo';
import React, { useEffect, useRef } from 'react';
import {
  Animated, BackHandler, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View,
} from 'react-native';
import { colors, radii, spacing } from '../theme';
import PayrollButton from './PayrollButton';

export const primaryPages = { home: 'Home', attendance: 'Attendance', leave: 'Leave', expenses: 'Expenses' };

function TabIcon({ page, selected }) {
  const color = selected ? colors.navyDeep : colors.muted;
  const stroke = { borderColor: color };
  const fill = { backgroundColor: color };
  return (
    <View style={s.icon} accessible={false}>
      {page === 'home' && <>
        <View style={[s.roof, stroke]} />
        <View style={[s.house, stroke]} />
      </>}
      {page === 'attendance' && <View style={[s.clock, stroke]}>
        <View style={[s.minuteHand, fill]} /><View style={[s.hourHand, fill]} />
      </View>}
      {page === 'leave' && <View style={[s.calendar, stroke]}>
        <View style={[s.calendarRule, fill]} /><View style={[s.date, fill]} />
      </View>}
      {page === 'expenses' && <View style={[s.receipt, stroke]}>
        <View style={[s.receiptLine, fill]} /><View style={[s.receiptLine, fill]} />
      </View>}
    </View>
  );
}

export default function PayrollNavigation({
  activePage, availablePages, drawerOpen, onNavigate, onOpenDrawer, onCloseDrawer,
  onSignOut, onLockApp, busy, organizationName, organizationPicker, notificationCount = 0, children,
}) {
  const { width } = useWindowDimensions();
  const drawerWidth = Math.min(width * 0.86, 360);
  const progress = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    const transition = Animated.timing(progress, {
      toValue: drawerOpen ? 1 : 0, duration: 190, useNativeDriver: true,
    });
    transition.start();
    return () => transition.stop();
  }, [drawerOpen, progress]);

  useEffect(() => {
    if (!drawerOpen) return;
    const back = BackHandler.addEventListener('hardwareBackPress', () => { onCloseDrawer(); return true; });
    return () => back.remove();
  }, [drawerOpen, onCloseDrawer]);

  const translateX = progress.interpolate({ inputRange: [0, 1], outputRange: [-drawerWidth, 0] });
  return (
    <View style={s.shell}>
      <View style={s.shell} accessibilityElementsHidden={drawerOpen}
        importantForAccessibility={drawerOpen ? 'no-hide-descendants' : 'auto'}>
        <View style={s.header}>
          <Pressable accessibilityRole="button" accessibilityLabel="Open navigation menu"
            accessibilityState={{ expanded: drawerOpen }} onPress={onOpenDrawer}
            style={({ pressed }) => [s.menuButton, pressed && s.menuPressed]}>
            <View style={s.menuLine} /><View style={s.menuLine} /><View style={s.menuLine} />
          </Pressable>
          <BrandLogo size={40} />
          <View style={s.headerTitles}>
            <Text style={s.brand}>Agrieldo Payroll</Text>
            {!!organizationName && <Text style={s.organization} numberOfLines={2}>{organizationName}</Text>}
          </View>
          <Pressable accessibilityRole="button" accessibilityLabel={`Notifications, ${notificationCount} unread`} disabled={busy} onPress={() => onNavigate('notifications')}
            style={({ pressed }) => [s.notificationButton, pressed && s.menuPressed]}>
            <Text style={s.notificationLabel}>Alerts</Text><Text style={s.notificationCount}>{notificationCount}</Text>
          </Pressable>
        </View>
        {children}
        <View style={s.tabs}>
          {Object.entries(primaryPages).map(([page, title]) => {
            const selected = page === activePage;
            return (
              <Pressable key={page} accessibilityRole="tab" accessibilityLabel={title}
                accessibilityState={{ selected, disabled: busy }} disabled={busy}
                onPress={() => onNavigate(page)} style={({ pressed }) => [s.tab, pressed && s.pressed]}>
                <View style={[s.indicator, selected && s.activeIndicator]} />
                <TabIcon page={page} selected={selected} />
                <Text style={[s.tabLabel, selected && s.activeLabel]}>{title}</Text>
              </Pressable>
            );
          })}
        </View>
      </View>
      <View pointerEvents={drawerOpen ? 'auto' : 'none'} style={StyleSheet.absoluteFill}
        accessibilityViewIsModal={drawerOpen} accessibilityElementsHidden={!drawerOpen}
        importantForAccessibility={drawerOpen ? 'auto' : 'no-hide-descendants'}>
        <Animated.View style={[StyleSheet.absoluteFill, s.scrim, { opacity: progress }]}>
          <Pressable accessible={false} style={StyleSheet.absoluteFill} onPress={onCloseDrawer} />
        </Animated.View>
        <Animated.View style={[s.drawer, { width: drawerWidth, transform: [{ translateX }] }]}>
          <View style={s.drawerHeader}>
            <View style={s.headerTitles}>
              <Text style={s.drawerTitle}>Menu</Text>
              {!!organizationName && <Text style={s.organization} numberOfLines={2}>{organizationName}</Text>}
            </View>
            <Pressable accessibilityRole="button" accessibilityLabel="Close navigation menu" onPress={onCloseDrawer}
              style={({ pressed }) => [s.closeButton, pressed && s.menuPressed]}>
              <Text style={s.closeMark}>×</Text>
            </Pressable>
          </View>
          <ScrollView style={s.drawerScroll} contentContainerStyle={s.drawerLinks} keyboardShouldPersistTaps="handled">
            {Object.entries(availablePages).filter(([page]) => !primaryPages[page]).map(([page, title]) => (
              <Pressable key={page} accessibilityRole="button" disabled={busy}
                accessibilityState={{ selected: page === activePage, disabled: busy }}
                onPress={() => onNavigate(page)}
                style={({ pressed }) => [s.link, page === activePage && s.activeLink, pressed && s.pressed]}>
                <Text style={s.linkLabel}>{title}</Text>
              </Pressable>
            ))}
            {organizationPicker}
            <PayrollButton title="Lock app" variant="secondary" disabled={busy} onPress={onLockApp} />
          </ScrollView>
          <View style={s.drawerFooter}>
            <PayrollButton title="Sign out" variant="danger" disabled={busy} onPress={onSignOut} />
          </View>
        </Animated.View>
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  shell: { flex: 1 },
  header: {
    flexDirection: 'row', alignItems: 'center', gap: spacing.md, backgroundColor: colors.navyDeep,
    paddingHorizontal: spacing.lg, paddingVertical: spacing.sm,
  },
  headerTitles: { flex: 1, gap: spacing.xs },
  organization: { color: colors.orange, fontSize: 14, fontWeight: '600' },
  brand: { fontSize: 19, fontWeight: '700', color: colors.white, flexShrink: 1 },
  menuButton: {
    width: 48, height: 48, alignItems: 'center', justifyContent: 'center', gap: 4,
    borderRadius: radii.md, borderWidth: 1, borderColor: colors.muted,
  },
  menuLine: { width: 18, height: 2, backgroundColor: colors.orange, borderRadius: 1 },
  menuPressed: { backgroundColor: colors.navy },
  notificationButton: { minWidth: 48, minHeight: 48, paddingHorizontal: 4, justifyContent: 'center', alignItems: 'center' },
  notificationLabel: { color: colors.white, fontSize: 12 },
  notificationCount: { color: colors.orange, fontSize: 17, fontWeight: '700' },
  tabs: { flexDirection: 'row', backgroundColor: colors.white, borderTopWidth: 1, borderColor: colors.border },
  tab: { flex: 1, alignItems: 'center', gap: spacing.xs, paddingBottom: spacing.sm, minHeight: 58 },
  indicator: { width: 28, height: 3, borderRadius: 2 },
  activeIndicator: { backgroundColor: colors.orangeDark },
  tabLabel: { fontSize: 12, textAlign: 'center', color: colors.muted },
  activeLabel: { color: colors.navyDeep, fontWeight: '700' },
  icon: { width: 24, height: 24, alignItems: 'center', justifyContent: 'center' },
  roof: { position: 'absolute', top: 5, width: 13, height: 13, transform: [{ rotate: '45deg' }], borderLeftWidth: 2, borderTopWidth: 2 },
  house: { position: 'absolute', bottom: 2, width: 14, height: 10, borderWidth: 2, borderTopWidth: 0 },
  clock: { width: 19, height: 19, borderWidth: 2, borderRadius: 10 },
  minuteHand: { position: 'absolute', left: 7, top: 2, width: 2, height: 7 },
  hourHand: { position: 'absolute', left: 7, top: 7, width: 5, height: 2 },
  calendar: { width: 19, height: 17, borderWidth: 2, borderRadius: 3 },
  calendarRule: { marginTop: 3, height: 2 },
  date: { margin: 2, height: 3, width: 3 },
  receipt: { width: 16, height: 20, borderWidth: 2, borderRadius: 2, padding: 2, gap: 3 },
  receiptLine: { height: 2 },
  pressed: { backgroundColor: colors.border },
  scrim: { backgroundColor: colors.navyDeep + '99' },
  drawer: { height: '100%', backgroundColor: colors.white },
  drawerHeader: {
    backgroundColor: colors.navyDeep, paddingHorizontal: spacing.lg, paddingVertical: spacing.sm,
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
  },
  drawerTitle: { color: colors.white, fontSize: 22, fontWeight: '700' },
  closeButton: { minWidth: 48, minHeight: 48, justifyContent: 'center', alignItems: 'center', borderRadius: radii.md },
  closeMark: { color: colors.white, fontSize: 28 },
  drawerScroll: { flex: 1 },
  drawerLinks: { padding: spacing.lg, gap: spacing.xs },
  link: { padding: spacing.md, minHeight: 48, justifyContent: 'center', borderRadius: radii.sm },
  activeLink: { backgroundColor: colors.offWhite, borderLeftWidth: 3, borderColor: colors.orangeDark },
  linkLabel: { color: colors.ink, fontSize: 16, fontWeight: '600' },
  drawerFooter: { padding: spacing.lg, borderTopWidth: 1, borderColor: colors.border },
});
