import { NativeEventEmitter, NativeModules, Platform } from 'react-native';
export const attendanceNative = Platform.OS === 'android' ? NativeModules.AttendanceDevice : null;
export const pushNative = Platform.OS === 'android' ? NativeModules.PayrollPush : null;
export function subscribePush(event, listener) {
  if (!pushNative) return { remove() {} };
  return new NativeEventEmitter(pushNative).addListener(event, listener);
}
