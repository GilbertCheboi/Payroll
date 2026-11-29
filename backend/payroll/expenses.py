from decimal import Decimal

from django.db import transaction
from django.db.models import Prefetch, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.http import content_disposition_header
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from .billing import BILLING_TIME_ZONE
from .models import ExpenseClaim, ExpenseLine, ExpenseReimbursement, ExpenseReview
from .permissions import BillingAccessPermission
from .tenancy import organization_for
from . import expense_workflow_service as workflow
from .expense_workflow_models import ExpenseDocument


class LineSerializer(serializers.ModelSerializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal('0.01'))
    receipt = serializers.FileField(write_only=True)

    class Meta:
        model = ExpenseLine
        fields = ['id', 'category', 'amount', 'description', 'receipt', 'receipt_name', 'receipt_type']
        read_only_fields = ['receipt_name', 'receipt_type']

    def validate_receipt(self, upload):
        if upload.size > 5 * 1024 * 1024:
            raise serializers.ValidationError('Select a receipt smaller than 5 MB.')
        header = upload.read(12)
        upload.seek(0)
        if header.startswith(b'%PDF-'):
            mime, suffix = 'application/pdf', 'pdf'
        elif header.startswith(b'\xff\xd8\xff'):
            mime, suffix = 'image/jpeg', 'jpg'
        elif header.startswith(b'\x89PNG\r\n\x1a\n'):
            mime, suffix = 'image/png', 'png'
        else:
            raise serializers.ValidationError('Attach a PDF, JPEG, or PNG receipt.')
        return {
            'receipt': upload.read(),
            'receipt_type': mime,
            'receipt_name': f'receipt.{suffix}',
        }

    def create(self, validated_data):
        receipt = validated_data.pop('receipt')
        return ExpenseLine.objects.create(**validated_data, **receipt)


class ReviewSerializer(serializers.ModelSerializer):
    decision = serializers.ChoiceField(choices=['approved', 'rejected', 'returned'])

    class Meta:
        model = ExpenseReview
        fields = ['decision', 'note', 'reviewer', 'recorded_at']
        read_only_fields = ['reviewer', 'recorded_at']

    def validate(self, attrs):
        if attrs['decision'] in ('rejected', 'returned') and not attrs.get('note'):
            raise serializers.ValidationError({'note': 'Explain why you are returning or rejecting the claim.'})
        return attrs


class ReimbursementSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExpenseReimbursement
        fields = ['method', 'paid_on', 'reference', 'amount', 'accountant', 'recorded_at', 'remarks', 'proof']
        read_only_fields = ['amount', 'accountant', 'recorded_at']

    def validate_paid_on(self, value):
        if not self.context['claim'].duty_date <= value <= timezone.localdate(timezone=BILLING_TIME_ZONE):
            raise serializers.ValidationError('Enter a payment date between the duty date and today.')
        return value


class ClaimSerializer(serializers.ModelSerializer):
    employee_name = serializers.SerializerMethodField()
    lines = LineSerializer(many=True, read_only=True)
    reviews = ReviewSerializer(many=True, read_only=True)
    reimbursement = ReimbursementSerializer(read_only=True)
    total = serializers.SerializerMethodField()
    current_stage_role = serializers.SerializerMethodField()
    available_actions = serializers.SerializerMethodField()

    class Meta:
        model = ExpenseClaim
        fields = ['id', 'employee', 'employee_name', 'purpose', 'duty_date', 'currency', 'status', 'submitted_at',
                  'approved_amount', 'lines', 'reviews', 'reimbursement', 'total', 'reference', 'workflow_kind', 'workflow_snapshot', 'current_stage', 'current_stage_role', 'revision', 'department', 'branch', 'cost_centre', 'payment_details', 'payment_in_progress', 'available_actions']
        read_only_fields = ['employee', 'currency', 'status', 'submitted_at', 'approved_amount', 'reference', 'workflow_kind', 'workflow_snapshot', 'current_stage', 'revision', 'payment_in_progress']

    def get_current_stage_role(self, claim):
        stages = claim.workflow_snapshot.get('stages', workflow.DEFAULT_STAGES)
        return stages[claim.current_stage] if claim.status == 'submitted' and claim.current_stage < len(stages) else None

    def get_available_actions(self, claim):
        user = self.context['request'].user
        actions = []
        if claim.employee_id == user.pk and claim.status in ('draft','submitted','returned'):
            actions.append('cancel')
        if claim.employee_id == user.pk and claim.status in ('draft','returned'):
            actions += ['edit','submit']
        try:
            if claim.status == 'submitted':
                workflow.authority(claim,user)
                actions += ['approve','return','reject']
            if claim.status == 'approved':
                workflow.authority(claim,user,payment=True)
                actions += ['payment_start','reimburse','payment_proof']
        except (PermissionDenied,ValidationError):
            pass
        return actions

    def validate(self, attrs):
        org = organization_for(self.context['request'])
        for field in ('department','branch','cost_centre'):
            if attrs.get(field) and attrs[field].organization_id != org.pk:
                raise serializers.ValidationError({field:'Choose a record in this organization.'})
        from .organization_models import OrganizationMembership
        member = OrganizationMembership.objects.filter(organization=org,user=self.context['request'].user).first()
        for field in ('department','branch'):
            if member and getattr(member,field+'_id') and field in attrs and getattr(attrs[field],'pk',None) != getattr(member,field+'_id'):
                raise serializers.ValidationError({field:'Use your assigned organization scope.'})
        return attrs

    def validate_duty_date(self, value):
        if value > timezone.localdate(timezone=BILLING_TIME_ZONE):
            raise serializers.ValidationError('Choose today or an earlier duty date.')
        return value

    def get_employee_name(self, claim):
        return claim.employee.get_full_name() or claim.employee.username

    def get_total(self, claim):
        return f'{sum(line.amount for line in claim.lines.all()):.2f}'


class ExpenseClaimViewSet(viewsets.ModelViewSet):
    permission_classes = [BillingAccessPermission]
    serializer_class = ClaimSerializer
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']

    def _visible_claims(self):
        return workflow.visible_claims(self.request.user, organization_for(self.request))

    def get_queryset(self):
        return self._visible_claims().select_related('employee', 'reimbursement').prefetch_related(
            Prefetch('lines', queryset=ExpenseLine.objects.defer('receipt')), 'reviews',
        ).order_by('-created_at', '-pk')

    def perform_create(self, serializer):
        organization = organization_for(self.request)
        from .organization_models import OrganizationMembership
        member = OrganizationMembership.objects.filter(organization=organization,user=self.request.user).first()
        values = dict(employee=self.request.user, organization=organization, currency=organization.currency, workflow_kind='staged')
        if member:
            for field in ('department','branch'):
                if field not in serializer.validated_data: values[field] = getattr(member,field)
        if 'department' not in serializer.validated_data and not values.get('department'):
            from .models import EmployeeProfile
            profile = EmployeeProfile.objects.filter(user=self.request.user,department__organization=organization).first()
            if profile: values['department'] = profile.department
        serializer.save(**values)

    def _locked_claim(self, pk):
        return get_object_or_404(self._visible_claims().select_for_update(), pk=pk)

    def _owner_edit(self, claim):
        if claim.employee_id != self.request.user.pk:
            raise PermissionDenied('Only the employee who created the claim can edit it.')
        if claim.status not in (ExpenseClaim.Status.DRAFT, ExpenseClaim.Status.RETURNED):
            raise ValidationError({'detail': 'Only drafts and returned claims can be edited.'})

    def _review_access(self, claim):
        workflow.authority(claim,self.request.user,payment=True)

    def _claim_response(self, pk):
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data)

    @transaction.atomic
    def partial_update(self, request, pk=None):
        claim = self._locked_claim(pk)
        self._owner_edit(claim)
        serializer = self.get_serializer(claim, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return self._claim_response(pk)

    @transaction.atomic
    def destroy(self, request, pk=None):
        claim = self._locked_claim(pk)
        if claim.employee_id != request.user.pk or claim.status != ExpenseClaim.Status.DRAFT:
            raise PermissionDenied('Only the employee’s draft can be deleted.')
        claim.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['post'], parser_classes=[MultiPartParser, FormParser])
    @transaction.atomic
    def lines(self, request, pk=None):
        claim = self._locked_claim(pk)
        self._owner_edit(claim)
        if claim.lines.count() >= 30:
            raise ValidationError({'detail': 'A claim can contain up to 30 expense lines.'})
        serializer = LineSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(claim=claim)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['delete'], url_path=r'lines/(?P<line_id>[^/.]+)')
    @transaction.atomic
    def remove_line(self, request, pk=None, line_id=None):
        claim = self._locked_claim(pk)
        self._owner_edit(claim)
        get_object_or_404(claim.lines.defer('receipt'), pk=line_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['get'], url_path=r'lines/(?P<line_id>[^/.]+)/receipt')
    def receipt(self, request, pk=None, line_id=None):
        claim = self.get_object()
        line = get_object_or_404(claim.lines.all(), pk=line_id)
        response = HttpResponse(bytes(line.receipt), content_type=line.receipt_type)
        response['Content-Disposition'] = content_disposition_header(True, line.receipt_name)
        response['Cache-Control'] = 'private, no-store'
        response['X-Content-Type-Options'] = 'nosniff'
        return response

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def submit(self, request, pk=None):
        claim = self._locked_claim(pk)
        self._owner_edit(claim)
        if claim.duty_date > timezone.localdate(timezone=BILLING_TIME_ZONE):
            raise ValidationError({'detail': 'Choose today or an earlier duty date before submitting.'})
        if not claim.lines.exists():
            raise ValidationError({'detail': 'Add at least one expense with a receipt.'})
        workflow.submit(claim,request.user)
        return self._claim_response(pk)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def review(self, request, pk=None):
        claim = self._locked_claim(pk)
        serializer = ReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        workflow.review(claim,request.user,serializer.validated_data['decision'],serializer.validated_data.get('note',''),request.data.get('delegation'))
        return self._claim_response(pk)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def reimburse(self, request, pk=None):
        claim = self._locked_claim(pk)
        self._review_access(claim)
        if claim.status != ExpenseClaim.Status.APPROVED:
            raise ValidationError({'detail': 'Only an approved claim awaiting payment can be reimbursed.'})
        serializer = ReimbursementSerializer(data=request.data, context={'claim': claim})
        serializer.is_valid(raise_exception=True)
        proof = serializer.validated_data.get('proof')
        if proof and (proof.claim_id != claim.pk or proof.kind != 'payment'):
            raise ValidationError({'proof':'Use a payment proof uploaded for this claim.'})
        if claim.workflow_kind == 'staged':
            amount = serializers.DecimalField(max_digits=15,decimal_places=2).run_validation(request.data.get('amount'))
            if amount != claim.approved_amount:
                raise ValidationError({'amount':'Enter the exact approved amount.'})
            proof = serializer.validated_data.get('proof')
            if not proof or proof.claim_id != claim.pk or proof.kind != 'payment':
                raise ValidationError({'proof':'Upload a private payment proof for this claim.'})
            if not serializer.validated_data.get('reference','').strip():
                raise ValidationError({'reference':'Enter the payment reference.'})
        serializer.save(claim=claim, accountant=request.user, amount=claim.approved_amount)
        claim.status = ExpenseClaim.Status.REIMBURSED
        claim.save(update_fields=['status'])
        workflow.event(claim,request.user,'reimbursed')
        return self._claim_response(pk)

    @action(detail=True, methods=['post'], url_path='payment-start')
    @transaction.atomic
    def payment_start(self, request, pk=None):
        claim = self._locked_claim(pk)
        self._review_access(claim)
        if claim.status != 'approved':
            raise ValidationError('Only approved claims can enter payment processing.')
        if not claim.payment_in_progress:
            claim.payment_in_progress = True
            claim.save(update_fields=['payment_in_progress'])
            workflow.event(claim,request.user,'payment_started',str(request.data.get('reason','')))
        return self._claim_response(pk)

    @action(detail=True, methods=['get','post'], parser_classes=[MultiPartParser, FormParser])
    @transaction.atomic
    def documents(self, request, pk=None):
        claim = self._locked_claim(pk)
        if request.method == 'POST':
            kind = request.data.get('kind','supporting')
            if kind == 'payment':
                self._review_access(claim)
                if claim.status != 'approved': raise ValidationError('Payment proof requires an approved claim.')
            elif kind == 'supporting': self._owner_edit(claim)
            else: raise ValidationError({'kind':'Choose supporting or payment.'})
            upload = request.FILES.get('file')
            if not upload: raise ValidationError({'file':'Attach a PDF, JPEG or PNG.'})
            content = LineSerializer().validate_receipt(upload)
            document = ExpenseDocument.objects.create(claim=claim,kind=kind,uploaded_by=request.user,
                name=content['receipt_name'],content_type=content['receipt_type'],content=content['receipt'])
            return Response({'id':document.pk,'kind':document.kind,'name':document.name},status=201)
        return Response(list(claim.documents.values('id','kind','name','created_at')))

    @action(detail=True, methods=['get'], url_path=r'documents/(?P<document_id>[^/.]+)')
    def document(self, request, pk=None, document_id=None):
        claim = self.get_object()
        doc = get_object_or_404(claim.documents,pk=document_id)
        response = HttpResponse(bytes(doc.content),content_type=doc.content_type)
        response['Content-Disposition'] = content_disposition_header(True,doc.name)
        response['Cache-Control']='private, no-store'
        response['X-Content-Type-Options']='nosniff'
        return response

    @action(detail=True, methods=['get'])
    def revisions(self, request, pk=None):
        claim = self.get_object()
        return Response([{'number':r.number,'snapshot':r.snapshot,'created_at':r.created_at,
            'receipts':list(r.receipts.values('id','name','line_id_original')),
            'approvals':list(r.approvals.values('stage_index','role','actor_id','principal_id','decision','reason','recorded_at'))} for r in claim.revisions.all().order_by('number')])

    @action(detail=True, methods=['get'], url_path=r'revisions/(?P<revision_number>[^/.]+)/receipts/(?P<receipt_id>[^/.]+)')
    def revision_receipt(self,request,pk=None,revision_number=None,receipt_id=None):
        claim=self.get_object()
        revision=get_object_or_404(claim.revisions,number=revision_number)
        receipt=get_object_or_404(revision.receipts,pk=receipt_id)
        response=HttpResponse(bytes(receipt.content),content_type=receipt.content_type)
        response['Content-Disposition']=content_disposition_header(True,receipt.name)
        response['Cache-Control']='private, no-store'
        response['X-Content-Type-Options']='nosniff'
        return response

    @action(detail=False, methods=['get'])
    def dashboard(self,request):
        return Response(workflow.dashboard(request.user,organization_for(request),request.query_params.get("currency")))


    @action(detail=True, methods=['post'])
    @transaction.atomic
    def cancel(self,request,pk=None):
        claim=self._locked_claim(pk)
        if claim.employee_id != request.user.pk:
            raise PermissionDenied('Only the requester can cancel this claim.')
        if claim.status not in ('draft','submitted','returned'):
            raise ValidationError('Only unpaid draft, submitted or returned claims can be cancelled.')
        reason=str(request.data.get('reason','')).strip()
        if not reason: raise ValidationError({'reason':'Explain the cancellation.'})
        claim.status='cancelled'
        claim.save(update_fields=['status'])
        workflow.event(claim,request.user,'cancelled',reason)
        return self._claim_response(pk)
