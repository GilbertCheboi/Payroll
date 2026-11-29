import React from 'react';
import { Pressable, StyleSheet, Text } from 'react-native';
import { colors, radii, spacing } from '../theme';

const buttonStyles = StyleSheet.create({
  base: {
    alignItems: 'center',
    justifyContent: 'center',
    minHeight: 48,
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.md,
    borderWidth: 1,
    borderRadius: radii.md,
  },
  primary: {
    backgroundColor: colors.orange,
    borderColor: colors.orange,
  },
  primaryPressed: {
    backgroundColor: colors.orangeDark,
    borderColor: colors.orangeDark,
  },
  secondary: {
    backgroundColor: colors.white,
    borderColor: colors.border,
  },
  secondaryPressed: {
    backgroundColor: colors.offWhite,
    borderColor: colors.muted,
  },
  danger: {
    backgroundColor: colors.danger,
    borderColor: colors.danger,
  },
  dangerPressed: {
    backgroundColor: colors.dangerPressed,
    borderColor: colors.dangerPressed,
  },
  disabled: {
    backgroundColor: colors.offWhite,
    borderColor: colors.border,
  },
  label: {
    color: colors.ink,
    fontSize: 16,
    fontWeight: '700',
    textAlign: 'center',
  },
  dangerLabel: {
    color: colors.white,
  },
  disabledLabel: {
    color: colors.muted,
  },
});

export function PayrollButton({
  title,
  onPress,
  disabled = false,
  variant = 'primary',
  accessibilityLabel,
  style,
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? title}
      accessibilityState={{ disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        buttonStyles.base,
        buttonStyles[variant],
        style,
        pressed && buttonStyles[`${variant}Pressed`],
        disabled && buttonStyles.disabled,
      ]}
    >
      <Text
        style={[
          buttonStyles.label,
          variant === 'danger' && buttonStyles.dangerLabel,
          disabled && buttonStyles.disabledLabel,
        ]}
      >
        {title}
      </Text>
    </Pressable>
  );
}

export default PayrollButton;
