import PayrollDateInput from './ui/PayrollDateInput';
import React, { useEffect, useRef, useState } from 'react';
import { Alert, Modal, Text, View } from 'react-native';
import PayrollButton from './ui/PayrollButton';
import PayrollTextInput from './ui/PayrollTextInput';
import PayrollSelect from './ui/PayrollSelect';
import { reimbursementPayload, expenseReview } from './financeWorkflow.mjs';
import { Camera, CameraType } from 'react-native-camera-kit';
import { errorCodes, isErrorWithCode, pick, types } from '@react-native-documents/picker';
import { SafeAreaView } from 'react-native-safe-area-context';
import { requestCamera } from './nativeTools';
import { fetchAllPages } from './pagination.mjs';

const maxReceiptBytes = 5 * 1024 * 1024;
const categories = { transport: 'Transport', lunch: 'Lunch', other: 'Other' };
const methods = { mpesa: 'M-Pesa', bank: 'Bank transfer', cash: 'Cash' };
const reviewVariants = { approved: 'primary', returned: 'secondary', rejected: 'danger' };
const statuses = {
  draft: 'Draft', submitted: 'Submitted', returned: 'Returned for correction',
  rejected: 'Rejected', cancelled: 'Cancelled', approved: 'Approved · Awaiting reimbursement', reimbursed: 'Reimbursed',
};

function nairobiDate() {
  const parts = new Intl.DateTimeFormat('en', {
    timeZone: 'Africa/Nairobi', year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(new Date());
  const value = type => parts.find(part => part.type === type)?.value || '';
  return `${value('year')}-${value('month')}-${value('day')}`;
}

function validDutyDate(value) {
  const normalized = value.trim();
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(normalized);
  if (!match) return false;
  const [, year, month, day] = match;
  const parsed = new Date(Date.UTC(Number(year), Number(month) - 1, Number(day)));
  const isCalendarDate = parsed.getUTCFullYear() === Number(year) &&
    parsed.getUTCMonth() === Number(month) - 1 && parsed.getUTCDate() === Number(day);
  return isCalendarDate && normalized <= nairobiDate();
}

function validAmount(value) {
  return /^\d+(?:\.\d{1,2})?$/.test(value.trim()) && Number(value) >= 0.01 && Number(value) <= 9999999999.99;
}

export default function Expenses({ request, submit, busy, styles, profile, openDocument, notificationRecord }) {
  const [claims, setClaims] = useState(null);
  const [dashboard, setDashboard] = useState(null), [dashboardError, setDashboardError] = useState(''), [dashboardLoading, setDashboardLoading] = useState(true);
  const [cancelReason, setCancelReason] = useState('');
  const [reportingCurrency, setReportingCurrency] = useState('');
  const [selected, setSelected] = useState(null);
  const [purpose, setPurpose] = useState('');
  const [dutyDate, setDutyDate] = useState('');
  const [category, setCategory] = useState('transport');
  const [amount, setAmount] = useState('');
  const [description, setDescription] = useState('');
  const [attachment, setAttachment] = useState(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [note, setNote] = useState('');
  const [method, setMethod] = useState('mpesa');
  const [paidOn, setPaidOn] = useState('');
  const [reference, setReference] = useState('');
  const [choices, setChoices] = useState({}), [department, setDepartment] = useState(''), [branch, setBranch] = useState(''), [costCentre, setCostCentre] = useState(''), [paymentDetails, setPaymentDetails] = useState('');
  const [documents, setDocuments] = useState([]), [revisions, setRevisions] = useState([]), [proof, setProof] = useState(''), [paidAmount, setPaidAmount] = useState(''), [paymentRemarks, setPaymentRemarks] = useState('');
  const [delegations, setDelegations] = useState([]), [delegation, setDelegation] = useState(''), [loadError, setLoadError] = useState('');
  const actions = selected?.available_actions || [];
  const camera = useRef(null);
  const path = selected ? `expenses/${selected.id}/` : null;
  const own = String(selected?.employee) === String(profile.id);
  const editable = own && actions.includes('edit');
  const reviewer = selected && !own && actions.some(value => ['approve', 'return', 'reject'].includes(value));
  const payer = selected && !own && actions.includes('reimburse');

  async function loadDashboard(currency = reportingCurrency) {
    setDashboardLoading(true); setDashboardError('');
    try {
      let result;
      try { result = await request('expenses/dashboard/' + (currency ? `?currency=${encodeURIComponent(currency)}` : '')); }
      catch (error) { if (!currency || error.status !== 400) throw error; result = await request('expenses/dashboard/'); }
      setDashboard(result); setReportingCurrency(result.currency || '');
    }
    catch (error) { setDashboard(null); setDashboardError(error.message); }
    finally { setDashboardLoading(false); }
  }
  async function refresh() {
    await Promise.all([fetchAllPages(request, 'expenses/').then(setClaims), loadDashboard()]);
  }

  async function loadEvidence(id) {
    const [docs, history] = await Promise.all([request(`expenses/${id}/documents/`), request(`expenses/${id}/revisions/`)]);
    setDocuments(Array.isArray(docs) ? docs : docs.results || []); setRevisions(Array.isArray(history) ? history : history.results || []);
  }
  useEffect(() => {
    Promise.all([refresh(), request('expenses/choices/').then(setChoices), request('approval-delegations/mine/').then(setDelegations)]).catch(error => setLoadError(error.message));
  }, []);
  useEffect(() => { if (notificationRecord?.purpose) { open(notificationRecord); loadEvidence(notificationRecord.id).catch(error => setLoadError(error.message)); } }, [notificationRecord]);
  async function openCurrent(id) { const claim = await request(`expenses/${id}/`); open(claim); await loadEvidence(id); }
  function open(claim) {
    setSelected(claim); setDocuments([]); setRevisions([]);
    setPurpose(claim?.purpose || '');
    setDutyDate(claim?.duty_date || '');
    setNote(''); setCancelReason('');
    setAttachment(null);
    setAmount('');
    setDescription('');
    setPaidOn('');
    setReference(''); setProof(''); setDelegation(''); setPaymentRemarks('');
    setPaidAmount(String(claim?.approved_amount ?? claim?.total ?? ''));
    setDepartment(claim?.department ? String(claim.department) : profile.payroll_profile?.department ? String(profile.payroll_profile.department) : '');
    setBranch(claim?.branch ? String(claim.branch) : ''); setCostCentre(claim?.cost_centre ? String(claim.cost_centre) : ''); setPaymentDetails(claim?.payment_details || '');
    if (!claim) { setDocuments([]); setRevisions([]); }
  }

  function updateClaim(endpoint, options) {
    return submit(async () => {
      const updated = await request(endpoint, typeof options === 'function' ? options() : options);
      setSelected(updated);
      setDepartment(updated?.department ? String(updated.department) : ''); setBranch(updated?.branch ? String(updated.branch) : ''); setCostCentre(updated?.cost_centre ? String(updated.cost_centre) : ''); setPaymentDetails(updated?.payment_details || '');
      if (updated?.id) await loadEvidence(updated.id);
      await refresh();
    });
  }

  function saveDraft() {
    return updateClaim(path || 'expenses/', {
      method: path ? 'PATCH' : 'POST', body: { purpose, duty_date: dutyDate, payment_details: paymentDetails, ...(department ? { department: Number(department) } : selected ? { department: null } : {}), ...(branch ? { branch: Number(branch) } : selected ? { branch: null } : {}), ...(costCentre ? { cost_centre: Number(costCentre) } : selected ? { cost_centre: null } : {}) },
    });
  }

  function attachFile() {
    return submit(async () => {
      try {
        const [file] = await pick({ type: [types.pdf, types.images] });
        if (file.size > maxReceiptBytes) throw new Error('Select a receipt up to 5 MB.');
        setAttachment({ uri: file.uri, type: file.type || 'application/octet-stream', name: file.name || 'receipt' });
      } catch (error) {
        if (!isErrorWithCode(error) || error.code !== errorCodes.OPERATION_CANCELED) throw error;
      }
    });
  }

  function attachEvidence(kind) {
    return submit(async () => {
      try {
        const [file] = await pick({ type: [types.pdf, types.images] });
        if (!file || (file.size != null && file.size > maxReceiptBytes)) throw new Error('Choose a PDF, JPEG or PNG up to 5 MB.');
        const form = new FormData(); form.append('kind', kind); form.append('file', { uri: file.uri, type: file.type || 'application/octet-stream', name: file.name || 'evidence' });
        const saved = await request(path + 'documents/', { form });
        if (kind === 'payment') setProof(String(saved.id));
        await loadEvidence(selected.id);
      } catch (error) { if (!isErrorWithCode(error) || error.code !== errorCodes.OPERATION_CANCELED) throw error; }
    });
  }

  function capturePhoto() {
    return submit(async () => {
      if (!camera.current) return;
      const photo = await camera.current.capture();
      setAttachment({ uri: photo.uri, type: 'image/jpeg', name: 'receipt.jpg' });
      setCameraOpen(false);
      if (photo.size > maxReceiptBytes) {
        setAttachment(null);
        throw new Error('This photo exceeds 5 MB. Attach a smaller copy of the receipt.');
      }
    });
  }

  function addLine() {
    return submit(async () => {
      const form = new FormData();
      for (const [key, value] of Object.entries({ category, amount, description, receipt: attachment })) {
        form.append(key, value);
      }
      await request(path + 'lines/', { form });
      setAttachment(null);
      setAmount('');
      setDescription('');
      setSelected(await request(path));
      await refresh();
    });
  }

  function removeLine(id) {
    return submit(async () => {
      await request(path + `lines/${id}/`, { method: 'DELETE' });
      setSelected(await request(path));
      await refresh();
    });
  }

  const input = (label, value, change, options = {}) => (
    <View style={styles.field}>
      <Text style={styles.label}>{label}</Text>
      <PayrollTextInput accessibilityLabel={label} placeholder={label} value={value} onChangeText={change}
        style={styles.input} editable={!busy} {...options} />
    </View>
  );
  const choose = (choices, current, change) => (
    <View style={styles.choices}>
      {Object.entries(choices).map(([value, label]) => (
        <PayrollButton key={value} variant="secondary" style={styles.choice}
          title={current === value ? `✓ ${label}` : label}
          disabled={busy || current === value} onPress={() => change(value)} />
      ))}
    </View>
  );
  const draftForm = (!selected || editable) && <View style={styles.group}>
    <Text style={styles.sectionTitle}>{selected ? 'Edit claim details' : 'New claim'}</Text>
    {input('Duty purpose', purpose, setPurpose, { maxLength: 250 })}
    <View style={styles.field}>
      <Text style={styles.label}>Duty date</Text>
      <PayrollDateInput label="Duty date" value={dutyDate} onChangeText={setDutyDate}
        maximumDate={nairobiDate()} editable={!busy} />
    </View>
    <PayrollSelect label="Claim department" choices={choices.departments || []} value={department} onChange={setDepartment} styles={styles} disabled={busy} />
    <PayrollSelect label="Claim branch" choices={choices.branches || []} value={branch} onChange={setBranch} styles={styles} disabled={busy} />
    <PayrollSelect label="Cost centre" choices={choices.cost_centres || []} value={costCentre} onChange={setCostCentre} styles={styles} disabled={busy} />
    {input('Payment details', paymentDetails, setPaymentDetails, { multiline: true })}
    <Text style={styles.detail}>Choose the duty date. It must be today or earlier.</Text>
    {!!dutyDate && !validDutyDate(dutyDate) && <Text accessibilityRole="alert" style={styles.error}>
      Enter a real date in YYYY-MM-DD format that is not in the future.
    </Text>}
    <PayrollButton title={selected ? 'Save claim details' : 'Create draft claim'}
      disabled={busy || !purpose.trim() || !validDutyDate(dutyDate)} onPress={saveDraft} />
  </View>;

  return (
    <>
      <Text accessibilityRole="header" style={styles.heading}>Expenses and reimbursement</Text>
      {!!loadError && <Text style={styles.error}>{loadError}</Text>}
      <View style={styles.group}>
        <Text style={styles.sectionTitle}>Expense overview</Text>
        <Text style={styles.detail}>Your current authorized organization and employee scope</Text>
        {dashboardLoading && <Text style={styles.detail}>Loading expense overview…</Text>}
        {!!dashboardError && <Text accessibilityRole="alert" style={styles.error}>{dashboardError}</Text>}
        <PayrollButton title="Refresh expense overview" variant="secondary" disabled={busy || dashboardLoading} onPress={() => loadDashboard()} />
        {(dashboard?.available_currencies || []).length > 1 && <PayrollSelect label="Reporting currency" choices={dashboard.available_currencies.map(currency => ({ id: currency, name: currency }))} value={reportingCurrency} onChange={currency => { setReportingCurrency(currency); loadDashboard(currency); }} styles={styles} disabled={busy || dashboardLoading} />}
        {!dashboardLoading && dashboard && <>
          <Text style={styles.label}>Reporting currency · {dashboard.currency}</Text>
          <Text style={styles.body}>Total claims · {dashboard.total_expenses}</Text>
          {dashboard.total_expenses === 0 && <Text style={styles.empty}>No expenses in your current scope.</Text>}
          <Text style={styles.body}>Pending my approval · {dashboard.pending_my_approval}</Text>
          <Text style={styles.body}>Awaiting reimbursement · {dashboard.awaiting_reimbursement}</Text>
          <Text style={styles.body}>Reimbursed claims · {dashboard.reimbursed_expenses}</Text>
          <Text style={styles.body}>Rejected claims · {dashboard.rejected_expenses}</Text>
          <Text style={styles.label}>Outstanding reimbursement · {dashboard.currency} {dashboard.outstanding_reimbursement_amount}</Text>
          <Text style={styles.sectionTitle}>Pending by current stage</Text>
          {Object.entries(dashboard.pending_by_stage || {}).map(([role, count]) => <Text key={role} style={styles.body}>{role.replaceAll('_', ' ')} · {count}</Text>)}
          <Text style={styles.sectionTitle}>Recorded monthly expenditure</Text>
          {!dashboard.monthly_expenditure?.length && <Text style={styles.empty}>No recorded reimbursements yet.</Text>}
          {(dashboard.monthly_expenditure || []).map(row => <Text key={row.month} style={styles.body}>{row.month} · {dashboard.currency} {row.amount}</Text>)}
          <Text style={styles.sectionTitle}>Expenditure by department</Text>
          {!dashboard.expenditure_by_department?.length && <Text style={styles.empty}>No department expenditure recorded.</Text>}
          {(dashboard.expenditure_by_department || []).map(row => <Text key={row.department ?? 'unassigned'} style={styles.body}>{row.department_name || 'Department not recorded'} · {dashboard.currency} {row.amount}</Text>)}
          <Text style={styles.sectionTitle}>Expenditure by category</Text>
          {!dashboard.expenditure_by_category?.length && <Text style={styles.empty}>No category expenditure recorded.</Text>}
          {(dashboard.expenditure_by_category || []).map(row => <Text key={row.category} style={styles.body}>{categories[row.category] || row.category} · {dashboard.currency} {row.amount}</Text>)}
          <Text style={styles.sectionTitle}>Average approval turnaround</Text>
          <Text style={styles.body}>{dashboard.average_approval_turnaround_seconds == null ? 'No recorded approval sample yet.' : `${(dashboard.average_approval_turnaround_seconds / 3600).toFixed(1)} hours · ${dashboard.approval_turnaround_sample_count} recorded approvals`}</Text>
        </>}
      </View>
      <View style={styles.group}>
        <Text style={styles.sectionTitle}>Claims</Text>
        <PayrollButton variant="secondary" title="Load claims" disabled={busy} onPress={() => submit(refresh)} />
        {claims?.length === 0 && <Text style={styles.empty}>No claims yet.</Text>}
        {claims?.map(claim => (
          <PayrollButton variant="secondary" key={claim.id} title={`${claim.purpose} · ${statuses[claim.status]}`}
            disabled={busy || claim.id === selected?.id} onPress={() => submit(() => openCurrent(claim.id))} />
        ))}
        {selected && <PayrollButton variant="secondary" title="New claim" disabled={busy} onPress={() => open(null)} />}
      </View>
      {draftForm}
      {selected && <View style={styles.group}>
        <Text style={styles.sectionTitle}>{selected.purpose}</Text>
        <Text style={styles.status}>{statuses[selected.status]}{selected.current_stage_role ? ` · ${selected.current_stage_role}` : ''}</Text>
        <Text style={styles.detail}>{selected.reference || 'Draft reference pending'} · Revision {selected.revision || 0} · {selected.workflow_kind === 'legacy' ? 'Legacy workflow' : 'Sequential independent review'}</Text>
        {!!selected.workflow_snapshot?.stages?.length && <Text style={styles.detail}>{selected.workflow_snapshot.stages.join(' → ')}</Text>}
        <Text style={styles.detail}>{selected.employee_name} · {selected.duty_date}</Text>
        <Text style={styles.label}>Total {selected.currency} {selected.total}</Text>
        {(selected.reviews || []).map(review => (
          <Text style={styles.body} key={review.recorded_at}>{statuses[review.decision]}{review.note ? ` · ${review.note}` : ''}</Text>
        ))}
        {(selected.lines || []).map(line => (
          <View key={line.id} style={styles.record}>
            <Text style={styles.body}>{categories[line.category]} · {selected.currency} {line.amount}</Text>
            {!!line.description && <Text style={styles.body}>{line.description}</Text>}
            <PayrollButton variant="secondary" title="Open receipt" disabled={busy} onPress={() => openDocument(
              path + `lines/${line.id}/receipt/`, `receipt-${selected.id}-${line.id}`, line.receipt_type,
            )} />
            {editable && <PayrollButton variant="danger" title="Remove line" disabled={busy} onPress={() => removeLine(line.id)} />}
          </View>
        ))}
        {own && selected.status === 'draft' && <PayrollButton title="Delete my draft claim" variant="danger" disabled={busy} onPress={() => Alert.alert('Delete this draft claim?', 'Only this unsubmitted draft will be removed.', [{ text: 'Cancel', style: 'cancel' }, { text: 'Delete draft', style: 'destructive', onPress: () => submit(async () => { await request(path, { method: 'DELETE' }); open(null); await refresh(); }) }])} />}
        {actions.includes('cancel') && <>
          {input('Cancellation reason', cancelReason, setCancelReason, { maxLength: 500, multiline: true })}
          <PayrollButton title="Cancel claim" variant="danger" disabled={busy || !cancelReason.trim()} onPress={() => updateClaim(path + 'cancel/', () => {
            if (!cancelReason.trim()) throw new Error('Enter a cancellation reason.');
            return { body: { reason: cancelReason.trim() } };
          })} />
        </>}
        {editable && <>
          <Text style={styles.sectionTitle}>Add expense line</Text>
          <Text style={styles.label}>Category</Text>
          {choose(categories, category, setCategory)}
          {input('Amount', amount, setAmount, { keyboardType: 'decimal-pad' })}
          <Text style={styles.detail}>Enter at least 0.01. Receipt files must be PDF, JPEG, or PNG and no larger than 5 MB.</Text>
          {!!amount && !validAmount(amount) && <Text accessibilityRole="alert" style={styles.error}>
            Enter a valid positive amount with up to two decimal places.
          </Text>}
          {input('Description', description, setDescription, { maxLength: 200 })}
          <PayrollButton variant="secondary" title="Attach receipt file" disabled={busy} onPress={attachFile} />
          <PayrollButton variant="secondary" title="Photograph receipt" disabled={busy} onPress={() => submit(async () => {
            await requestCamera();
            setCameraOpen(true);
          })} />
          {attachment && <Text style={styles.body}>{attachment.name}</Text>}
          <PayrollButton title="Add line" disabled={busy || !validAmount(amount) || !attachment} onPress={addLine} />
          <PayrollButton variant="secondary" title="Attach private supporting document" disabled={busy} onPress={() => attachEvidence('supporting')} />
          <PayrollButton title="Submit for approval" disabled={busy || !selected.lines.length || !actions.includes('submit')}
            onPress={() => updateClaim(path + 'submit/', { body: {} })} />
        </>}
        {reviewer && selected.status === 'submitted' && <>
          {input('Review note', note, setNote, { maxLength: 500 })}
          <PayrollSelect label="Review delegation" choices={delegations.filter(row => row.role === selected.current_stage_role).map(row => ({ id: row.id, name: `${row.principal_name} · ${row.role}` }))} value={delegation} onChange={setDelegation} styles={styles} disabled={busy} emptyLabel="Act under my direct role" />
          {Object.entries({ approved: 'Approve', returned: 'Return for correction', rejected: 'Reject' })
            .map(([decision, label]) => (
              <PayrollButton key={decision} title={label} variant={reviewVariants[decision]}
                disabled={busy || !actions.includes({ approved: 'approve', returned: 'return', rejected: 'reject' }[decision]) || (decision !== 'approved' && !note.trim())}
                onPress={() => updateClaim(path + 'review/', () => ({ body: expenseReview(selected, decision, note, delegation) }))} />
            ))}
        </>}
        {payer && selected.status === 'approved' && <>
          <Text style={styles.sectionTitle}>Record full reimbursement</Text>
          <Text style={styles.detail}>This records payment evidence. It does not transfer money.</Text>
          <Text style={styles.label}>Payment progress · {selected.payment_in_progress ? 'In progress' : 'Not started'}</Text>
          <PayrollButton variant="secondary" title="Mark payment in progress" disabled={busy || !actions.includes('payment_start') || selected.payment_in_progress} onPress={() => updateClaim(path + 'payment-start/', { body: { reason: paymentRemarks } })} />
          {input('Exact approved payment amount', paidAmount, setPaidAmount, { keyboardType: 'decimal-pad' })}
          <Text style={styles.label}>Payment method</Text>{choose(methods, method, setMethod)}
          <Text style={styles.label}>Payment date</Text><PayrollDateInput label="Payment date" value={paidOn} onChangeText={setPaidOn} minimumDate={selected.duty_date} maximumDate={nairobiDate()} editable={!busy} />
          {input('Payment reference', reference, setReference, { maxLength: 100 })}
          {input('Payment remarks', paymentRemarks, setPaymentRemarks, { multiline: true })}
          <PayrollButton variant="secondary" title="Upload private payment proof" disabled={busy || !actions.includes('payment_proof')} onPress={() => attachEvidence('payment')} />
          <PayrollSelect label="Payment proof" choices={documents.filter(row => row.kind === 'payment').map(row => ({ id: row.id, name: row.name }))} value={proof} onChange={setProof} styles={styles} disabled={busy} emptyLabel="Choose this claim’s payment evidence" />
          <PayrollButton title="Confirm recorded reimbursement" disabled={busy || !paidOn || (selected.workflow_kind === 'staged' && (!proof || !reference.trim()))} onPress={() => updateClaim(path + 'reimburse/', () => ({ body: reimbursementPayload(selected, { amount: paidAmount, method, paid_on: paidOn, reference, proof, remarks: paymentRemarks }, documents) }))} />
        </>}
        <Text style={styles.sectionTitle}>Private supporting and payment documents</Text>
        {documents.map(document => <View key={document.id} style={styles.record}><Text style={styles.body}>{document.name} · {document.kind}</Text><PayrollButton variant="secondary" title="Open private document" disabled={busy} onPress={() => openDocument(path + `documents/${document.id}/`, `expense-document-${selected.id}-${document.id}`, 'auto')} /></View>)}
        <Text style={styles.sectionTitle}>Submission revisions and stage timeline</Text>
        {revisions.map(revision => <View key={revision.number} style={styles.record}>
          <Text style={styles.label}>Revision {revision.number} · {new Date(revision.created_at).toLocaleString()}</Text>
          <Text style={styles.detail}>{revision.snapshot?.workflow?.stages?.join(' → ') || selected.workflow_snapshot?.stages?.join(' → ')}</Text>
          {revision.approvals?.map((approval, index) => <View key={index}><Text style={styles.body}>{approval.role} · {approval.decision} · {approval.reason}</Text><Text style={styles.detail}>Actor {approval.actor_id} · Principal {approval.principal_id} · {new Date(approval.recorded_at).toLocaleString()}</Text></View>)}
          {revision.receipts?.map(receipt => <PayrollButton key={receipt.id} variant="secondary" title={`Open revision receipt · ${receipt.name}`} disabled={busy} onPress={() => openDocument(path + `revisions/${revision.number}/receipts/${receipt.id}/`, `expense-revision-${selected.id}-${revision.number}-${receipt.id}`, 'auto')} />)}
        </View>)}
        {selected.reimbursement && <Text style={styles.body}>
          Paid {selected.currency} {selected.reimbursement.amount} by {methods[selected.reimbursement.method]}
          {' on '}{selected.reimbursement.paid_on}
          {selected.reimbursement.reference ? ` · ${selected.reimbursement.reference}` : ''}
        </Text>}
      </View>}
      <Modal visible={cameraOpen} onRequestClose={() => setCameraOpen(false)}>
        <SafeAreaView style={styles.cameraSurface}>
          {cameraOpen && <Camera ref={camera} style={styles.cameraPreview} cameraType={CameraType.Back} />}
          <PayrollButton title="Take receipt photo" disabled={busy} onPress={capturePhoto} />
          <PayrollButton variant="secondary" title="Cancel photo" disabled={busy} onPress={() => setCameraOpen(false)} />
        </SafeAreaView>
      </Modal>
    </>
  );
}
