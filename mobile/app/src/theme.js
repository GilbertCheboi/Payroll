import { StyleSheet } from 'react-native';

export const colors = {
  ink: '#132A39',
  navy: '#0D2434',
  navyDeep: '#092033',
  muted: '#687682',
  orange: '#FAAD48',
  orangeDark: '#EC9730',
  offWhite: '#F9FAF9',
  border: '#E3E9E8',
  green: '#1C856B',
  white: '#FFFFFF',
  danger: '#A32525',
  dangerPressed: '#802020',
};

export const spacing = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
  xxl: 32,
};

export const radii = {
  sm: 8,
  md: 12,
  lg: 16,
};

const card = {
  padding: spacing.lg,
  gap: spacing.md,
  backgroundColor: colors.white,
  borderWidth: 1,
  borderColor: colors.border,
  borderRadius: radii.lg,
  shadowColor: colors.ink,
  shadowOffset: { width: 0, height: 2 },
  shadowOpacity: 0.06,
  shadowRadius: radii.sm,
  elevation: 1,
};

export const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: colors.offWhite,
  },
  screen: {
    flexGrow: 1,
    paddingHorizontal: spacing.xl,
    paddingTop: spacing.xl,
    paddingBottom: spacing.xxl,
    gap: spacing.lg,
    backgroundColor: colors.offWhite,
  },
  brand: {
    fontSize: 16,
    fontWeight: '700',
    color: colors.navy,
  },
  heading: {
    fontSize: 30,
    fontWeight: '700',
    color: colors.ink,
  },
  card,
  group: card,
  label: {
    fontSize: 16,
    fontWeight: '600',
    color: colors.ink,
  },
  input: {
    minHeight: 48,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm,
    backgroundColor: colors.white,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radii.sm,
    fontSize: 16,
    color: colors.ink,
  },
  record: {
    gap: spacing.xs,
    borderTopWidth: 1,
    borderColor: colors.border,
    paddingTop: spacing.md,
  },
  error: {
    color: colors.danger,
  },
  privacyCover: {
    ...StyleSheet.absoluteFillObject,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.offWhite,
  },
});
