from datetime import timedelta
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from .permissions import BillingAccessPermission
from .tenancy import organization_for
from .organization_access import roles_for
from .organization_models import ApprovalDelegation, OrganizationPolicy
from . import expense_workflow_service as expense


class FinanceChoicesView(APIView):
    permission_classes=[BillingAccessPermission]
    def get(self,request):
        from .models import Department
        from .organization_models import Branch,CostCentre,OrganizationMembership
        org=organization_for(request)
        member=OrganizationMembership.objects.filter(organization=org,user=request.user).first()
        departments=Department.objects.filter(organization=org)
        branches=Branch.objects.filter(organization=org)
        if member and member.department_id: departments=departments.filter(pk=member.department_id)
        if member and member.branch_id: branches=branches.filter(pk=member.branch_id)
        return Response({'departments':list(departments.values('id','name')),'branches':list(branches.values('id','name')),
                         'cost_centres':list(CostCentre.objects.filter(organization=org).values('id','name'))})


class MyDelegationsView(APIView):
    permission_classes=[BillingAccessPermission]
    def get(self,request):
        org=organization_for(request); now=timezone.now(); result=[]
        for d in ApprovalDelegation.objects.filter(organization=org,delegate__user=request.user,delegate__active=True,principal__active=True,
            delegate__organization=org,principal__organization=org,active=True,starts_at__lte=now,ends_at__gt=now).select_related('principal__user','delegate'):
            if d.role not in roles_for(request.user,org) or d.role not in roles_for(d.principal.user,org): continue
            if any((getattr(m,f+'_id') and getattr(m,f+'_id')!=getattr(d,f+'_id')) for m in (d.principal,d.delegate) for f in ('department','branch')): continue
            result.append({'id':d.pk,'role':d.role,'principal_name':d.principal.user.get_full_name() or d.principal.user.username,'department':d.department_id,'branch':d.branch_id})
        return Response(result)


class ApprovalCentreView(APIView):
    permission_classes=[BillingAccessPermission]
    def get(self,request):
        from .leave_service import visible_leaves,stage_authority,LeaveConflict
        from .attendance_service import can_manage
        from .attendance_models import AttendanceReview
        from rest_framework.exceptions import PermissionDenied,ValidationError
        org=organization_for(request); actor=request.user; rows=[]
        policy=OrganizationPolicy.objects.filter(organization=org).first()
        cutoff=timezone.now()-timedelta(hours=policy.overdue_approval_hours if policy else 48)
        for c in expense.visible_claims(actor,org).exclude(status='draft'):
            current=False
            try:
                if c.status=='submitted': expense.authority(c,actor); current=True
                elif c.status=='approved': expense.authority(c,actor,payment=True); current=True
            except (PermissionDenied,ValidationError): pass
            completed=c.revisions.filter(approvals__actor=actor).exists()
            bucket='returned' if c.status=='returned' else 'rejected' if c.status=='rejected' else 'completed' if c.status in ('reimbursed','cancelled') else 'current' if current else 'completed' if completed else 'upcoming'
            rows.append(dict(kind='expense',id=c.pk,title=c.purpose,reference=c.reference,employee_name=c.employee.get_full_name() or c.employee.username,status=c.status,bucket=bucket,overdue=current and c.submitted_at and c.submitted_at<cutoff,created_at=c.submitted_at,url=f'/api/expenses/{c.pk}/'))
        for item in visible_leaves(actor,org):
            current=False
            try:
                if item.status=='PENDING': stage_authority(item,actor); current=True
            except (PermissionDenied,ValidationError,LeaveConflict): pass
            bucket='rejected' if item.status=='REJECTED' else 'completed' if item.status in ('APPROVED','CANCELLED') else 'current' if current else 'completed' if item.approvals.filter(actor=actor).exists() else 'upcoming'
            rows.append(dict(kind='leave',id=item.pk,title='Leave request',employee_name=item.employee_profile.user.get_full_name() or item.employee_profile.user.username,status=item.status,bucket=bucket,overdue=current and item.created_at<cutoff,created_at=item.created_at,url=f'/api/leaves/{item.pk}/'))
        for item in AttendanceReview.objects.filter(organization=org).select_related('employee'):
            manager=can_manage(actor,org,item.employee)
            if actor.pk not in (item.employee_id,item.requested_by_id) and not manager: continue
            current=item.status=='pending' and manager and actor.pk not in (item.employee_id,item.requested_by_id)
            bucket='current' if current else 'upcoming' if item.status=='pending' else 'rejected' if item.status=='rejected' else 'completed'
            rows.append(dict(kind='attendance',id=str(item.pk),title='Attendance review',employee_name=item.employee.get_full_name() or item.employee.username,status=item.status,bucket=bucket,overdue=current and item.created_at<cutoff,created_at=item.created_at,url=f'/api/attendance/reviews/{item.pk}/'))
        bucket=request.query_params.get('bucket')
        if bucket: rows=[r for r in rows if (r['overdue'] if bucket=='overdue' else r['bucket']==bucket)]
        kind=request.query_params.get('kind','')
        if kind:
            if kind not in ('expense','leave','attendance'):
                raise ValidationError({'kind':'Choose expense, leave or attendance.'})
            rows=[row for row in rows if row['kind']==kind]
        search=request.query_params.get('search','').strip().casefold()
        if len(search)>200:raise ValidationError({'search':'Use up to 200 characters.'})
        if search:
            rows=[row for row in rows if search in ' '.join(str(row.get(key) or '') for key in ('id','title','reference','employee_name','status')).casefold()]
        return Response({'count':len(rows),'results':rows})
