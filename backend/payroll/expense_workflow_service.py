from uuid import uuid4
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from .organization_access import roles_for, record_audit
from .organization_models import WorkflowDefinition, ApprovalDelegation
from .leave_service import in_scope, tenant_users
from .notification_service import notify
from .expense_workflow_models import ExpenseRevision, ExpenseRevisionReceipt, ExpenseApproval

DEFAULT_STAGES = ['ACCOUNTANT', 'FINANCE_MANAGER', 'GENERAL_MANAGER', 'DIRECTOR']


def claim_scope(item):
    department, branch = item.department_id, item.branch_id
    if item.workflow_kind == 'legacy':
        from .organization_models import OrganizationMembership
        from .models import EmployeeProfile
        member = OrganizationMembership.objects.filter(organization=item.organization,user=item.employee).first()
        if member and not member.active:
            return None, None, False
        if not roles_for(item.employee,item.organization):
            return None, None, False
        profile = EmployeeProfile.objects.filter(user=item.employee,department__organization=item.organization).first()
        department = department or (profile.department_id if profile else member.department_id if member else None)
        branch = branch or (member.branch_id if member else None)
        if member and member.department_id and department != member.department_id:
            return None, None, False
    return department, branch, True


def scoped(item, actor, role):
    department, branch, active = claim_scope(item)
    return active and in_scope(actor, item.organization, department, branch, role)


def visible_claims(actor, org):
    from .models import ExpenseClaim
    claims = ExpenseClaim.objects.filter(organization=org)
    if not roles_for(actor, org):
        return claims.none()
    ids = [c.pk for c in claims.exclude(status='draft') if any(scoped(c, actor, r) for r in set(DEFAULT_STAGES + c.workflow_snapshot.get('stages', [])))]
    return claims.filter(Q(employee=actor) | Q(pk__in=ids))


def authority(item, actor, delegation_id=None, payment=False):
    stages = item.workflow_snapshot.get('stages', DEFAULT_STAGES)
    if not payment and item.current_stage >= len(stages):
        raise ValidationError('No approval stage remains.')
    role = 'ACCOUNTANT' if payment else stages[item.current_stage]
    department, branch, active = claim_scope(item)
    if not active: raise PermissionDenied('The claimant is no longer active in this scope.')
    principal, delegation = actor, None
    if delegation_id:
        now = timezone.now()
        delegation = ApprovalDelegation.objects.filter(pk=delegation_id, organization=item.organization, delegate__user=actor,
            principal__organization=item.organization, delegate__organization=item.organization, principal__active=True,
            delegate__active=True, role=role, active=True, starts_at__lte=now, ends_at__gt=now).select_related('principal__user').first()
        if not delegation or (delegation.department_id and delegation.department_id != department) or (delegation.branch_id and delegation.branch_id != branch):
            raise PermissionDenied('Delegation is expired or outside this claim scope.')
        principal = delegation.principal.user
    if item.employee_id in (actor.pk, principal.pk) or not scoped(item, actor, role) or not scoped(item, principal, role):
        raise PermissionDenied('An independent current scoped reviewer is required.')
    if not payment and item.workflow_kind == 'staged':
        prior = ExpenseApproval.objects.filter(revision__claim=item, revision__number=item.revision).values_list('actor_id','principal_id')
        if any({actor.pk,principal.pk}.intersection(pair) for pair in prior):
            raise PermissionDenied('Each stage requires independent actors and principals.')
    return role, principal, delegation


def event(item, actor, action, reason='', initial=False):
    audit = record_audit(item.organization, actor, 'expense.'+action, 'expense', item.pk,
        after={'status':item.status,'current_stage':item.current_stage,'version':item.revision}, reason=reason)
    recipients = {item.employee_id:(item.employee,False)}
    for user in tenant_users(item.organization):
        actionable = False
        if item.status == 'submitted':
            try:
                authority(item,user)
                actionable = True
            except (PermissionDenied,ValidationError):
                pass
        if actionable or ((initial or action == 'cancelled') and user.pk != item.employee_id and any(scoped(item,user,r) for r in item.workflow_snapshot.get('stages', DEFAULT_STAGES))):
            recipients[user.pk]=(user,actionable)
        if item.status == 'approved' and user.pk != item.employee_id and scoped(item,user,'ACCOUNTANT'):
            recipients[user.pk]=(user,True)
    for recipient, actionable in recipients.values():
        if roles_for(recipient,item.organization):
            notify(item.organization,recipient,f'expense:{item.pk}:event:{audit.pk}','expense','Expense claim updated',
                'An expense claim requires your attention.' if actionable else 'An expense claim you are involved in was updated.', 'expense',item.pk,action_required=actionable)


def submit(item,actor):
    total=item.lines.aggregate(total=Sum('amount'))['total']
    if not total:
        raise ValidationError('Add at least one expense with a receipt.')
    rules=WorkflowDefinition.objects.filter(organization=item.organization,kind='expense',active=True).filter(
        Q(department__isnull=True)|Q(department=item.department)).filter(Q(branch__isnull=True)|Q(branch=item.branch)).filter(
        Q(amount_min__isnull=True)|Q(amount_min__lte=total)).filter(Q(amount_max__isnull=True)|Q(amount_max__gte=total))
    categories=set(item.lines.values_list('category',flat=True))
    rules=[r for r in rules if not r.category or categories == {r.category}]
    rule=max(rules,key=lambda r:(sum(bool(v) for v in (r.category,r.department_id,r.branch_id)) + int(r.amount_min is not None) + int(r.amount_max is not None),r.version,r.pk)) if rules else None
    snapshot=rule.snapshot() if rule else dict(definition_id=None,version=1,kind='expense',stages=DEFAULT_STAGES[:],exception_reason='')
    from .organization_access import ROLES
    stages=snapshot['stages']
    if not stages or len(stages)!=len(set(stages)) or any(r not in ROLES for r in stages) or (any(r not in stages for r in DEFAULT_STAGES) and not snapshot.get('exception_reason','').strip()):
        raise ValidationError('The configured workflow requires valid independent stages and an exception reason for omitted defaults.')
    item.workflow_kind='staged'; item.workflow_snapshot=snapshot; item.revision+=1; item.current_stage=0
    item.reference=item.reference or f'EXP-{uuid4().hex[:20].upper()}'
    item.status='submitted'; item.submitted_at=timezone.now(); item.approved_amount=None; item.payment_in_progress=False
    snapshot.update(department_id=item.department_id,branch_id=item.branch_id,
        category=rule.category if rule else '',amount_min=str(rule.amount_min) if rule and rule.amount_min is not None else None,
        amount_max=str(rule.amount_max) if rule and rule.amount_max is not None else None)
    item.save()
    revision=ExpenseRevision.objects.create(claim=item,number=item.revision,snapshot={'purpose':item.purpose,'duty_date':item.duty_date.isoformat(),
        'currency':item.currency,'total':str(total),'workflow':snapshot,'department':item.department_id,'branch':item.branch_id,
        'cost_centre':item.cost_centre_id,'payment_details':item.payment_details,'documents':list(item.documents.filter(kind='supporting').values_list('pk',flat=True)),
        'lines':[{'id':l.pk,'category':l.category,'amount':str(l.amount),'description':l.description} for l in item.lines.all()]})
    for line in item.lines.all():
        ExpenseRevisionReceipt.objects.create(revision=revision,line_id_original=line.pk,name=line.receipt_name,content_type=line.receipt_type,content=line.receipt)
    event(item,actor,'submitted',initial=True)


def review(item,actor,decision,reason,delegation_id=None):
    if item.status!='submitted':
        raise ValidationError('Only submitted claims can be reviewed.')
    if decision in ('returned','rejected') and not reason.strip():
        raise ValidationError({'note':'Explain the return or rejection.'})
    if item.workflow_kind=='legacy':
        authority(item,actor,delegation_id,payment=True)
        item.status=decision
    else:
        role,principal,delegation=authority(item,actor,delegation_id)
        revision=item.revisions.get(number=item.revision)
        ExpenseApproval.objects.create(revision=revision,stage_index=item.current_stage,role=role,actor=actor,principal=principal,delegation=delegation,decision=decision,reason=reason)
        if decision=='approved':
            item.current_stage+=1
            if item.current_stage==len(item.workflow_snapshot['stages']): item.status='approved'
        else: item.status=decision
    from .models import ExpenseReview
    ExpenseReview.objects.create(claim=item,reviewer=actor,decision=decision,note=reason)
    if item.status=='approved': item.approved_amount=item.lines.aggregate(total=Sum('amount'))['total']
    item.save()
    event(item,actor,decision,reason)


def dashboard(actor,org,currency=None):
    """Real recorded payments are expenditure; approval debt is reported separately."""
    from collections import Counter, defaultdict
    from decimal import Decimal
    visible=visible_claims(actor,org)
    currencies=sorted(set(visible.values_list('currency',flat=True))|{org.currency})
    currency=org.currency if currency is None else currency
    if currency not in currencies: raise ValidationError({'currency':'Select an available currency.'})
    claims=list(visible.filter(currency=currency).select_related('reimbursement','department').prefetch_related('lines','revisions__approvals','reviews'))
    counts=Counter(c.status for c in claims)
    stage_counts=Counter({role:0 for role in DEFAULT_STAGES})
    pending=0; outstanding=Decimal('0');monthly=defaultdict(lambda:Decimal('0'))
    departments=defaultdict(lambda:Decimal('0'));categories=defaultdict(lambda:Decimal('0'));turnarounds=[]
    for claim in claims:
        if claim.status=='submitted':
            stages=claim.workflow_snapshot.get('stages',DEFAULT_STAGES)
            role='ACCOUNTANT' if claim.workflow_kind=='legacy' else stages[claim.current_stage] if claim.current_stage<len(stages) else None
            if role:stage_counts[role]+=1
            try:
                authority(claim,actor,payment=claim.workflow_kind=='legacy');pending+=1
            except (PermissionDenied,ValidationError):pass
        if claim.status=='approved':outstanding+=claim.approved_amount or Decimal('0')
        if claim.status=='reimbursed' and hasattr(claim,'reimbursement'):
            payment=claim.reimbursement
            monthly[payment.paid_on.strftime('%Y-%m')]+=payment.amount
            department,_,_=claim_scope(claim)
            departments[department]+=payment.amount
            for line in claim.lines.all():categories[line.category]+=line.amount
        if claim.status in ('approved','reimbursed') and claim.submitted_at:
            if claim.workflow_kind=='staged':
                approvals=[a for revision in claim.revisions.all() if revision.number==claim.revision for a in revision.approvals.all() if a.decision=='approved']
                approved_at=max((a.recorded_at for a in approvals),default=None)
            else:
                approved_at=max((r.recorded_at for r in claim.reviews.all() if r.decision=='approved'),default=None)
            if approved_at and approved_at>=claim.submitted_at:turnarounds.append((approved_at-claim.submitted_at).total_seconds())
    from .models import Department
    names=dict(Department.objects.filter(organization=org,pk__in=[key for key in departments if key is not None]).values_list('pk','name'))
    return {'currency':currency,'available_currencies':currencies,'total_expenses':len(claims),'counts':dict(counts),'pending_my_approval':pending,
        'pending_by_stage':dict(stage_counts),'awaiting_reimbursement':counts['approved'],'reimbursed_expenses':counts['reimbursed'],
        'rejected_expenses':counts['rejected'],'outstanding_reimbursement_amount':f'{outstanding:.2f}',
        'monthly_expenditure':[{'month':month,'amount':f'{amount:.2f}'} for month,amount in sorted(monthly.items())],
        'expenditure_by_department':[{'department':key,'department_name':names.get(key),'amount':f'{value:.2f}'} for key,value in sorted(departments.items(),key=lambda pair:(pair[0] is None,pair[0] or 0))],
        'expenditure_by_category':[{'category':key,'amount':f'{value:.2f}'} for key,value in sorted(categories.items())],
        'average_approval_turnaround_seconds':round(sum(turnarounds)/len(turnarounds),2) if turnarounds else None,
        'approval_turnaround_sample_count':len(turnarounds)}
