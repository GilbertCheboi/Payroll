import React from 'react';
import { TextInput } from 'react-native';
import { colors, styles } from '../theme';

export function PayrollTextInput({ style, ...props }) {
  return (
    <TextInput
      placeholderTextColor={colors.muted}
      {...props}
      style={[styles.input, style]}
    />
  );
}

export default PayrollTextInput;
