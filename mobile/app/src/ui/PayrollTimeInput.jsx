import React, { useState } from 'react';
import { Modal, Platform, Text, View } from 'react-native';
import DateTimePicker, { DateTimePickerAndroid } from '@react-native-community/datetimepicker';
import PayrollButton from './PayrollButton';
export default function PayrollTimeInput({ label, value, onChangeText, editable = true }) {
  const [visible, setVisible] = useState(false), [draft, setDraft] = useState(new Date());
  function selected(date) { onChangeText(`${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`); }
  function open() {
    if (!editable) return;
    const initial = new Date();
    if (/^\d{2}:\d{2}$/.test(value || '')) { const [hour, minute] = value.split(':').map(Number); initial.setHours(hour, minute, 0, 0); }
    if (Platform.OS === 'android') DateTimePickerAndroid.open({ mode: 'time', value: initial, is24Hour: true, onValueChange: (_, date) => { if (date) selected(date); } });
    else { setDraft(initial); setVisible(true); }
  }
  return <View><PayrollButton variant="secondary" title={value || 'Select time'} accessibilityLabel={`${label}: ${value || 'Select time'}`} disabled={!editable} onPress={open} />
    {visible && <Modal visible transparent onRequestClose={() => setVisible(false)}><View style={{ flex: 1, justifyContent: 'center', padding: 24, backgroundColor: '#0006' }}><View style={{ backgroundColor: '#fff', padding: 16 }}><Text>{label}</Text><DateTimePicker mode="time" value={draft} onValueChange={(_, date) => { if (date) setDraft(date); }} /><PayrollButton title="Choose time" onPress={() => { selected(draft); setVisible(false); }} /><PayrollButton variant="secondary" title="Cancel" onPress={() => setVisible(false)} /></View></View></Modal>}
  </View>;
}
