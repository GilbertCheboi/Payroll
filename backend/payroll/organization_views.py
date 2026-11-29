import hashlib
import secrets
from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from django.db import transaction, IntegrityError
from django.utils import timezone
from django.contrib.auth import get_user_model
from rest_framework import serializers, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from .organization_models import OrganizationMembership, Branch, CostCentre, OrganizationPolicy, WorkflowDefinition, ApprovalDelegation, OrganizationInvitation
from .organization_access import ROLES, require_roles, has_role, record_audit
from .tenancy import organization_for
from .permissions import BillingAccessPermission


def validate_roles(value):
    if not isinstance(value, list) or not value or any(not isinstance(x, str) or x not in ROLES for x in value) or len(set(value)) != len(value):
        raise ValidationError('Provide unique supported organization roles.')
    return value


class ScopedSerializer(serializers.ModelSerializer):
    reason = serializers.CharField(write_only=True, required=False, allow_blank=False)
    def validate(self, attrs):
        org = organization_for(self.context['request'])
        for field in ('department', 'branch', 'reporting_manager', 'principal', 'delegate'):
            item = attrs.get(field, getattr(self.instance, field, None))
            if item and item.organization_id != org.pk:
                raise ValidationError({field: 'Must belong to the current organization.'})
        model = self.Meta.model
        unique_field = 'user' if model is OrganizationMembership else 'code' if model in (Branch, CostCentre) else None
        if unique_field:
            value = attrs.get(unique_field, getattr(self.instance, unique_field, None))
            qs = model.objects.filter(organization=org, **{unique_field: value})
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise ValidationError({unique_field: 'Already exists in this organization.'})
        return attrs


class MembershipSerializer(ScopedSerializer):
    roles = serializers.JSONField()
    validate_roles = staticmethod(validate_roles)
    class Meta:
        model = OrganizationMembership
        fields = ['id', 'user', 'roles', 'active', 'department', 'branch', 'reporting_manager', 'reason']
    def validate(self, attrs):
        attrs = super().validate(attrs)
        manager = attrs.get('reporting_manager')
        if manager and (not manager.active or (self.instance and manager.pk == self.instance.pk)):
            raise ValidationError({'reporting_manager': 'An active independent manager is required.'})
        return attrs


class BranchSerializer(ScopedSerializer):
    class Meta:
        model = Branch
        fields = ['id', 'name', 'code', 'reason']


class CostCentreSerializer(ScopedSerializer):
    class Meta:
        model = CostCentre
        fields = ['id', 'name', 'code', 'reason']


class PolicySerializer(ScopedSerializer):
    class Meta:
        model = OrganizationPolicy
        exclude = ['organization']
        read_only_fields = ['id']
    def validate(self, attrs):
        attrs = super().validate(attrs)
        bounds = {'qr_max_age_seconds': (60, 604800), 'max_location_accuracy_metres': (1, 500), 'planned_leave_notice_days': (0, 365), 'late_grace_minutes': (0, 240), 'checkout_reminder_hours': (1, 48), 'overdue_approval_hours': (1, 720)}
        for key, (low, high) in bounds.items():
            if key in attrs and not low <= attrs[key] <= high:
                raise ValidationError({key: f'Must be between {low} and {high}.'})
        if 'time_zone' in attrs:
            try:
                ZoneInfo(attrs['time_zone'])
            except (ZoneInfoNotFoundError, ValueError):
                raise ValidationError({'time_zone': 'Use a valid IANA time zone.'})
        return attrs


class WorkflowSerializer(ScopedSerializer):
    class Meta:
        model = WorkflowDefinition
        exclude = ['organization']
        read_only_fields = ['id', 'version']
    def validate(self, attrs):
        attrs = super().validate(attrs)
        get = lambda key, default=None: attrs.get(key, getattr(self.instance, key, default))
        kind = get('kind')
        default = ['ACCOUNTANT', 'FINANCE_MANAGER', 'GENERAL_MANAGER', 'DIRECTOR'] if kind == 'expense' else ['DEPARTMENT_MANAGER', 'HR']
        stages = get('stages', default)
        validate_roles(stages)
        if any(stage not in stages for stage in default) and not get('exception_reason', '').strip():
            raise ValidationError({'exception_reason': 'Explain the exception to default approval roles.'})
        low, high = get('amount_min'), get('amount_max')
        if (low is not None and low < 0) or (high is not None and high < 0) or (low is not None and high is not None and low > high):
            raise ValidationError('Invalid amount range.')
        attrs['stages'] = stages
        return attrs


class DelegationSerializer(ScopedSerializer):
    class Meta:
        model = ApprovalDelegation
        exclude = ['organization']
        read_only_fields = ['id']
    def validate(self, attrs):
        attrs = super().validate(attrs)
        get = lambda key: attrs.get(key, getattr(self.instance, key, None))
        principal, delegate = get('principal'), get('delegate')
        if not principal or not delegate or principal.pk == delegate.pk or not principal.active or not delegate.active:
            raise ValidationError('Delegation requires two distinct active members.')
        role = get('role')
        if role not in ROLES or role == 'EMPLOYEE' or role not in principal.roles or role not in delegate.roles:
            raise ValidationError({'role': 'Both members must hold the delegated approval role.'})
        if not get('starts_at') or not get('ends_at') or get('starts_at') >= get('ends_at'):
            raise ValidationError('A bounded increasing date interval is required.')
        for field in ('department', 'branch'):
            scope = get(field)
            for member in (principal, delegate):
                member_scope = getattr(member, field + '_id')
                if member_scope and (scope is None or scope.pk != member_scope):
                    raise ValidationError({field: 'Delegation cannot exceed membership scope.'})
        return attrs


class AdminScopedViewSet(viewsets.ModelViewSet):
    permission_classes = [BillingAccessPermission]
    http_method_names = ['get', 'post', 'patch', 'head', 'options']
    def get_queryset(self):
        return self.serializer_class.Meta.model.objects.filter(organization=organization_for(self.request)).order_by('pk')
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require_roles(request, 'ADMIN')
    @transaction.atomic
    def perform_create(self, serializer):
        reason = serializer.validated_data.pop('reason', '').strip()
        if not reason:
            raise ValidationError({'reason': 'A change reason is required.'})
        try:
            with transaction.atomic():
                obj = serializer.save(organization=organization_for(self.request))
        except IntegrityError:
            raise ValidationError('This organization record already exists.')
        record_audit(obj.organization, self.request.user, 'create', obj._meta.model_name, obj.pk, {}, self.get_serializer(obj).data, reason)
    @transaction.atomic
    def perform_update(self, serializer):
        reason = serializer.validated_data.pop('reason', '').strip()
        if not reason:
            raise ValidationError({'reason': 'A change reason is required.'})
        # Lock and revalidate so concurrent workflow updates cannot reuse versions.
        obj = self.get_queryset().select_for_update().get(pk=serializer.instance.pk)
        before = self.get_serializer(obj).data
        serializer.instance = obj
        serializer.validate(serializer.validated_data)
        if isinstance(obj, WorkflowDefinition):
            obj.version += 1
        try:
            with transaction.atomic():
                obj = serializer.save()
        except IntegrityError:
            raise ValidationError('This organization record already exists.')
        record_audit(obj.organization, self.request.user, 'update', obj._meta.model_name, obj.pk, before, self.get_serializer(obj).data, reason)


class MembershipViewSet(AdminScopedViewSet):
    serializer_class = MembershipSerializer
    def initial(self, request, *args, **kwargs):
        # Members can read only their own safe membership.
        viewsets.ModelViewSet.initial(self, request, *args, **kwargs)
        if self.action not in ('list', 'retrieve'):
            require_roles(request, 'ADMIN')
    def get_queryset(self):
        qs = super().get_queryset()
        return qs if has_role(self.request.user, organization_for(self.request), 'ADMIN') else qs.filter(user=self.request.user)


class BranchViewSet(AdminScopedViewSet):
    serializer_class = BranchSerializer
class CostCentreViewSet(AdminScopedViewSet):
    serializer_class = CostCentreSerializer
class WorkflowViewSet(AdminScopedViewSet):
    serializer_class = WorkflowSerializer
class DelegationViewSet(AdminScopedViewSet):
    serializer_class = DelegationSerializer


class PolicyView(APIView):
    permission_classes = [BillingAccessPermission]
    def get(self, request):
        org = require_roles(request, 'ADMIN')
        obj, _ = OrganizationPolicy.objects.get_or_create(organization=org)
        return Response(PolicySerializer(obj).data)
    @transaction.atomic
    def patch(self, request):
        org = require_roles(request, 'ADMIN')
        obj, _ = OrganizationPolicy.objects.get_or_create(organization=org)
        obj = OrganizationPolicy.objects.select_for_update().get(pk=obj.pk)
        serializer = PolicySerializer(obj, data=request.data, partial=True, context={'request': request})
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data.pop('reason', '').strip()
        if not reason:
            raise ValidationError({'reason': 'A change reason is required.'})
        before = PolicySerializer(obj).data
        serializer.save()
        record_audit(org, request.user, 'update', 'organizationpolicy', obj.pk, before, serializer.data, reason)
        return Response(serializer.data)


class InvitationSerializer(ScopedSerializer):
    roles = serializers.JSONField()
    validate_roles = staticmethod(validate_roles)
    class Meta:
        model = OrganizationInvitation
        fields = ['id', 'email', 'roles', 'expires_at', 'accepted_at', 'reason']
        read_only_fields = ['id', 'accepted_at']
    def validate_expires_at(self, value):
        if value <= timezone.now() or value > timezone.now() + timedelta(days=30):
            raise ValidationError('Expiry must be within the next 30 days.')
        return value


class InvitationViewSet(AdminScopedViewSet):
    serializer_class = InvitationSerializer
    http_method_names = ['get', 'post', 'head', 'options']
    @transaction.atomic
    def create(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data.pop('reason', '').strip()
        if not reason:
            raise ValidationError({'reason': 'A change reason is required.'})
        token = secrets.token_urlsafe(32)
        obj = serializer.save(organization=organization_for(request), created_by=request.user, token_hash=hashlib.sha256(token.encode()).hexdigest())
        record_audit(obj.organization, request.user, 'invite', 'invitation', obj.pk, {}, {'roles': obj.roles, 'expires_at': obj.expires_at.isoformat()}, reason)
        return Response({**self.get_serializer(obj).data, 'acceptance_token': token}, status=201)


class AcceptInvitationView(APIView):
    permission_classes = [BillingAccessPermission]
    @transaction.atomic
    def post(self, request):
        token = request.data.get('token')
        if not isinstance(token, str) or not token or len(token) > 200:
            raise ValidationError('A valid invitation token is required.')
        invitation = OrganizationInvitation.objects.select_for_update().filter(token_hash=hashlib.sha256(token.encode()).hexdigest(), accepted_at__isnull=True, expires_at__gt=timezone.now()).first()
        if not invitation or not request.user.email or invitation.email.casefold() != request.user.email.casefold():
            raise ValidationError('Invitation is unavailable for this account.')
        if OrganizationMembership.objects.filter(user=request.user, organization=invitation.organization).exists():
            raise ValidationError('This account already has an organization membership.')
        membership = OrganizationMembership.objects.create(user=request.user, organization=invitation.organization, roles=invitation.roles)
        invitation.accepted_at = timezone.now()
        invitation.save(update_fields=['accepted_at'])
        record_audit(invitation.organization, request.user, 'accept', 'invitation', invitation.pk, {}, {'user': request.user.pk, 'roles': membership.roles}, 'Invitation accepted')
        return Response({'organization': invitation.organization_id, 'membership_id': membership.pk})
