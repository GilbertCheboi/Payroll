import React, { useState } from 'react';
import { Keyboard, Modal, Platform, Text, View } from 'react-native';
import DateTimePicker, { DateTimePickerAndroid } from '@react-native-community/datetimepicker';
import PayrollButton from './PayrollButton';

// Date-only API values must use local calendar components, never UTC conversion.
function parseDate(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || '');
  if (!match) return null;
  const [, year, month, day] = match.map(Number);
  const date = new Date(year, month - 1, day, 12);
  return date.getFullYear() === year && date.getMonth() === month - 1 && date.getDate() === day ? date : null;
}
function dateValue(date) {
  return `${String(date.getFullYear()).padStart(4, '0')}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

export default function PayrollDateInput({ label, accessibilityLabel = label, value, onChangeText,
  editable = true, minimumDate, maximumDate }) {
  const [visible, setVisible] = useState(false);
  const [draft, setDraft] = useState(new Date());
  const [pickerError, setPickerError] = useState('');
  const minimum = parseDate(minimumDate);
  const maximum = parseDate(maximumDate);

  function open() {
    if (!editable) return;
    Keyboard.dismiss();
    setPickerError('');
    let initial = parseDate(value) || parseDate(dateValue(new Date()));
    if (minimum && initial < minimum) initial = minimum;
    if (maximum && initial > maximum) initial = maximum;
    if (Platform.OS === 'android') {
      DateTimePickerAndroid.open({
        value: initial, mode: 'date', display: 'calendar',
        minimumDate: minimum || undefined, maximumDate: maximum || undefined,
        onValueChange: (event, selected) => { if (selected) onChangeText(dateValue(selected)); },
        onError: () => setPickerError('Unable to open the calendar. Please try again.'),
      });
    } else {
      setDraft(initial);
      setVisible(true);
    }
  }

  return <View>
    <PayrollButton variant="secondary" title={value || 'Select date'}
      accessibilityLabel={`${accessibilityLabel}: ${value || 'Select date'}`}
      disabled={!editable} onPress={open} />
    {!!value && <PayrollButton variant="secondary" title="Clear date" accessibilityLabel={`Clear ${accessibilityLabel}`}
      disabled={!editable} onPress={() => onChangeText('')} />}
    {!!pickerError && <Text accessibilityRole="alert">{pickerError}</Text>}
    {Platform.OS !== 'android' && visible && <Modal visible transparent animationType="fade" onRequestClose={() => setVisible(false)}>
      <View style={{ flex: 1, justifyContent: 'center', padding: 24, backgroundColor: 'rgba(0,0,0,0.4)' }}>
        <View style={{ backgroundColor: 'white', padding: 16, borderRadius: 16 }}>
          <Text>{label}</Text>
          <DateTimePicker value={draft} mode="date" display="spinner" minimumDate={minimum || undefined}
            maximumDate={maximum || undefined} onValueChange={(event, selected) => { if (selected) setDraft(selected); }} />
          <PayrollButton title="Choose date" onPress={() => { onChangeText(dateValue(draft)); setVisible(false); }} />
          <PayrollButton variant="secondary" title="Cancel" onPress={() => setVisible(false)} />
        </View>
      </View>
    </Modal>}
  </View>;
}
