import React, { useState } from 'react';
import { Modal, ScrollView, Text, View } from 'react-native';
import PayrollButton from './PayrollButton';
import PayrollTextInput from './PayrollTextInput';
export default function PayrollSelect({ label, choices = [], value, onChange, disabled, emptyLabel = 'All / none', styles }) {
  const [open, setOpen] = useState(false), [search, setSearch] = useState('');
  const selected = choices.find(row => String(row.id) === String(value));
  return <View style={{ gap: 4 }}><Text style={styles.label}>{label}</Text><PayrollButton variant="secondary" title={selected?.name || emptyLabel} disabled={disabled} onPress={() => { setSearch(''); setOpen(true); }} />
    <Modal visible={open} transparent onRequestClose={() => setOpen(false)}><View style={{ flex: 1, justifyContent: 'center', padding: 20, backgroundColor: '#0007' }}><View style={[styles.group, { maxHeight: '85%' }]}>
      <Text style={styles.sectionTitle}>{label}</Text><PayrollTextInput accessibilityLabel={`Search ${label}`} placeholder="Search" value={search} onChangeText={setSearch} />
      <ScrollView keyboardShouldPersistTaps="handled"><PayrollButton variant="secondary" title={emptyLabel} onPress={() => { onChange(''); setOpen(false); }} />{choices.filter(row => row.name?.toLowerCase().includes(search.toLowerCase())).map(row => <PayrollButton key={row.id} variant="secondary" title={row.name} onPress={() => { onChange(String(row.id)); setOpen(false); }} />)}</ScrollView>
      <PayrollButton variant="secondary" title="Cancel selection" onPress={() => setOpen(false)} />
    </View></View></Modal>
  </View>;
}
