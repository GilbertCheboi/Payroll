import React from 'react';
import { Image } from 'react-native';
export default function BrandLogo({ size = 40 }) {
  return <Image source={require('../assets/agrieldo-payroll-logo.jpeg')} accessible
    accessibilityLabel="Agrieldo Payroll" resizeMode="contain"
    style={{ width: size, height: size, flexShrink: 0, borderRadius: 6 }} />;
}
