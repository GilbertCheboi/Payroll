"""Tenant-scoped leave API shared by the existing web and phone routes."""

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .models import EmployeeProfile, LeaveRequest, Organization
from .leave_models import (
    LeaveApproval,
    LeaveEntitlement,
    LeaveHandover,
    LeaveTransition,
)
from .permissions import BillingAccessPermission
from .serializers import LeaveRequestSerializer
from .tenancy import organization_for
from .organization_access import has_role, record_audit
from . import leave_service as service


class HandoverSerializer(serializers.ModelSerializer):
    nominee_name = serializers.SerializerMethodField()

    def get_nominee_name(self, obj):
        return obj.nominee.user.get_full_name().strip() or obj.nominee.user.username

    class Meta:
        model = LeaveHandover
        fields = [
            "id",
            "nominee",
            "nominee_name",
            "notes",
            "status",
            "active",
            "response_reason",
            "responded_at",
            "created_at",
        ]


class ApprovalSerializer(serializers.ModelSerializer):
    class Meta:
        model = LeaveApproval
        fields = [
            "id",
            "stage_index",
            "role",
            "actor",
            "principal",
            "delegation",
            "decision",
            "reason",
            "created_at",
        ]


class TransitionSerializer(serializers.ModelSerializer):
    class Meta:
        model = LeaveTransition
        fields = ["id", "actor", "action", "data", "reason", "created_at"]


class WorkforceLeaveSerializer(LeaveRequestSerializer):
    handover = serializers.SerializerMethodField()
    handover_history = HandoverSerializer(source="handovers", many=True, read_only=True)
    approvals = ApprovalSerializer(many=True, read_only=True)
    timeline = TransitionSerializer(many=True, read_only=True)
    current_stage_role = serializers.SerializerMethodField()
    available_actions = serializers.SerializerMethodField()

    def get_handover(self, obj):
        active = next((h for h in obj.handovers.all() if h.active), None)
        return HandoverSerializer(active).data if active else None

    def get_current_stage_role(self, obj):
        stages = obj.workflow_snapshot.get("stages", [])
        return (
            stages[obj.current_stage]
            if obj.status == "PENDING" and obj.current_stage < len(stages)
            else None
        )

    def get_available_actions(self, obj):
        actor = self.context["request"].user
        if obj.status != "PENDING":
            return []
        actions = []
        if obj.workflow_kind == "legacy":
            if (
                actor.pk != obj.employee_profile.user_id
                and has_role(actor, obj.organization, "ADMIN", "HR")
                and service.can_manage_profile(
                    actor, obj.organization, obj.employee_profile
                )
            ):
                return ["approve", "reject"]
            return []
        if actor.pk == obj.employee_profile.user_id:
            actions.append("cancel")
        try:
            service.stage_authority(obj, actor)
        except (PermissionDenied, service.LeaveConflict):
            pass
        else:
            actions.extend(["approve", "reject"])
        handover = next((h for h in obj.handovers.all() if h.active), None)
        if (
            handover
            and handover.nominee.user_id == actor.pk
            and handover.status == "pending"
            and not obj.handover_waived_by_id
        ):
            actions.extend(["accept_handover", "decline_handover"])
        if actor.pk == obj.employee_profile.user_id and (
            not handover or handover.status == "declined"
        ):
            actions.append("renominate")
        try:
            service.require_independent_hr(obj, actor)
        except PermissionDenied:
            pass
        else:
            if not obj.handover_waived_by_id and (
                not handover or handover.nominee.user_id != actor.pk
            ):
                actions.append("waive_handover")
            if obj.notice_exception_status == "pending":
                actions.append("decide_notice_exception")
        return actions

    class Meta(LeaveRequestSerializer.Meta):
        fields = LeaveRequestSerializer.Meta.fields + [
            "employee_profile",
            "workflow_kind",
            "workflow_snapshot",
            "current_stage",
            "current_stage_role",
            "notice_category",
            "notice_exception_reason",
            "notice_exception_status",
            "notice_reviewed_by",
            "notice_reviewed_at",
            "notice_review_reason",
            "handover_waived_by",
            "handover_waived_at",
            "handover_waiver_reason",
            "handover",
            "handover_history",
            "approvals",
            "timeline",
            "available_actions",
        ]
        read_only_fields = fields


class LeaveSubmissionSerializer(serializers.Serializer):
    leave_type = serializers.ChoiceField(choices=LeaveRequest.LeaveType.choices)
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    reason = serializers.CharField(max_length=2000)
    relief_employee = serializers.IntegerField(
        min_value=1, required=False, allow_null=True
    )
    handover_notes = serializers.CharField(
        max_length=4000, required=False, allow_blank=True
    )
    notice_category = serializers.ChoiceField(
        choices=["planned", "sick", "urgent", "protected"], required=False
    )
    notice_exception_reason = serializers.CharField(
        max_length=2000, required=False, allow_blank=True
    )


class DecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["approve", "reject"])
    reason = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default=""
    )
    review_note = serializers.CharField(
        max_length=2000, required=False, allow_blank=True
    )
    delegation = serializers.IntegerField(min_value=1, required=False, allow_null=True)

    def validate(self, attrs):
        if not attrs["reason"] and attrs.get("review_note"):
            attrs["reason"] = attrs["review_note"]
        return attrs


class HandoverDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["accept", "decline"])
    reason = serializers.CharField(
        max_length=2000, required=False, allow_blank=True, default=""
    )


class RenominationSerializer(serializers.Serializer):
    relief_employee = serializers.IntegerField(min_value=1)
    handover_notes = serializers.CharField(
        max_length=4000, required=False, allow_blank=True
    )


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=2000)


class NoticeDecisionSerializer(ReasonSerializer):
    decision = serializers.ChoiceField(choices=["approve", "reject"])


class DateRangeSerializer(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()

    def validate(self, attrs):
        if attrs["end_date"] < attrs["start_date"]:
            raise ValidationError(
                {"end_date": "End date must be on or after start date."}
            )
        return attrs


def parse(serializer_class, data):
    serializer = serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def integer_query(request, name, default=None, low=1, high=2147483647):
    value = request.query_params.get(name, default)
    if value is None:
        return None
    serializer = serializers.IntegerField(min_value=low, max_value=high)
    try:
        return serializer.run_validation(value)
    except ValidationError as error:
        raise ValidationError({name: error.detail})


class LeaveRequestViewSet(viewsets.GenericViewSet):
    lookup_value_regex = r"\d+"
    serializer_class = WorkforceLeaveSerializer
    permission_classes = [BillingAccessPermission]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        org = organization_for(self.request)
        queryset = service.visible_leaves(self.request.user, org)
        params = self.request.query_params
        if params.get("status"):
            if params["status"] not in LeaveRequest.Status.values:
                raise ValidationError(
                    {"status": "Choose PENDING, APPROVED, REJECTED or CANCELLED."}
                )
            queryset = queryset.filter(status=params["status"])
        for param, field in [
            ("employee_profile", "employee_profile_id"),
            ("department", "employee_profile__department_id"),
        ]:
            value = integer_query(self.request, param)
            if value:
                queryset = queryset.filter(**{field: value})
        branch = integer_query(self.request, "branch")
        if branch:
            users = service.OrganizationMembership.objects.filter(
                organization=org, active=True, branch_id=branch
            ).values("user_id")
            queryset = queryset.filter(employee_profile__user_id__in=users)
        if params.get("start_date") or params.get("end_date"):
            dates = parse(DateRangeSerializer, params)
            queryset = queryset.filter(
                start_date__lte=dates["end_date"], end_date__gte=dates["start_date"]
            )
        view = params.get("view")
        today = service.today_for(org)
        if view == "current":
            queryset = queryset.filter(
                status="APPROVED", start_date__lte=today, end_date__gte=today
            )
        elif view == "upcoming":
            queryset = queryset.filter(status="APPROVED", start_date__gt=today)
        elif view == "awaiting_handover":
            queryset = queryset.filter(
                status="PENDING",
                handover_waived_by__isnull=True,
                handovers__active=True,
                handovers__status="pending",
            )
        elif view == "relief":
            queryset = queryset.filter(
                handovers__active=True, handovers__nominee__user=self.request.user
            )
        elif view:
            raise ValidationError(
                {"view": "Choose current, upcoming, awaiting_handover or relief."}
            )
        return queryset.select_related(
            "organization",
            "employee_profile__user",
            "employee_profile__department",
            "reviewed_by",
        ).prefetch_related("handovers__nominee__user", "approvals", "timeline")

    def collection(self, queryset):
        page = self.paginate_queryset(queryset)
        if page is not None:
            return self.get_paginated_response(
                self.get_serializer(page, many=True).data
            )
        return Response(
            dict(
                count=queryset.count(),
                next=None,
                previous=None,
                results=self.get_serializer(queryset, many=True).data,
            )
        )

    def list(self, request):
        return self.collection(self.get_queryset())

    def retrieve(self, request, pk=None):
        return Response(self.get_serializer(self.get_object()).data)

    def create(self, request):
        data = parse(LeaveSubmissionSerializer, request.data)
        item = service.submit(organization_for(request), request.user, data)
        return Response(self.get_serializer(item).data, status=status.HTTP_201_CREATED)

    def mutate(self, request, function, data, allow_legacy=False):
        org = organization_for(request)
        with transaction.atomic():
            Organization.objects.select_for_update().get(pk=org.pk)
            # DISTINCT visibility query is a subquery; PostgreSQL cannot lock DISTINCT rows.
            visible_ids = service.visible_leaves(request.user, org).values("pk")
            item = get_object_or_404(
                LeaveRequest.objects.select_for_update(of=("self",)).select_related(
                    "organization",
                    "employee_profile__user",
                    "employee_profile__department",
                ),
                pk=self.kwargs["pk"],
                pk__in=visible_ids,
            )
            if item.workflow_kind == "legacy" and not allow_legacy:
                raise ValidationError(
                    {
                        "workflow_kind": "Legacy leave has no handover or notice workflow."
                    }
                )
            item = function(item, request.user, data)
            result = self.get_serializer(item).data
        return Response(result)

    def review(self, request, decision=None):
        payload = request.data
        if decision:
            if not isinstance(payload, dict):
                raise ValidationError({"detail": "Expected a JSON object."})
            payload = {**payload, "decision": decision}
        data = parse(DecisionSerializer, payload)
        return self.mutate(
            request,
            lambda item, actor, body: service.decide(
                item, actor, body["decision"], body["reason"], body.get("delegation")
            ),
            data,
            allow_legacy=True,
        )

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self.review(request, "approve")

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self.review(request, "reject")

    @action(detail=True, methods=["post"])
    def decide(self, request, pk=None):
        return self.review(request)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self.mutate(
            request,
            lambda item, actor, body: service.cancel(item, actor, body["reason"]),
            parse(ReasonSerializer, request.data),
        )

    @action(detail=True, methods=["post"])
    def handover(self, request, pk=None):
        return self.mutate(
            request,
            service.respond_handover,
            parse(HandoverDecisionSerializer, request.data),
        )

    @action(detail=True, methods=["post"])
    def renominate(self, request, pk=None):
        return self.mutate(
            request, service.renominate, parse(RenominationSerializer, request.data)
        )

    @action(detail=True, methods=["post"], url_path="waive-handover")
    def waive_handover(self, request, pk=None):
        return self.mutate(
            request,
            lambda item, actor, body: service.waive_handover(
                item, actor, body["reason"]
            ),
            parse(ReasonSerializer, request.data),
        )

    @action(detail=True, methods=["post"], url_path="notice-exception")
    def notice_exception(self, request, pk=None):
        return self.mutate(
            request,
            service.decide_notice_exception,
            parse(NoticeDecisionSerializer, request.data),
        )

    @action(detail=False, methods=["get"])
    def policy(self, request):
        org = organization_for(request)
        policy = service.policy_for(org)
        return Response(
            {
                "planned_leave_notice_days": policy.planned_leave_notice_days,
                "time_zone": policy.time_zone,
                "today": service.today_for(org).isoformat(),
            }
        )

    @action(detail=False, methods=["get"], url_path="employee-choices")
    def employee_choices(self, request):
        org = organization_for(request)
        access = Q(user=request.user)
        for role in ("ADMIN", "HR", "DEPARTMENT_MANAGER"):
            if has_role(request.user, org, role):
                access |= service.scope_filter(request.user, org, role)
        profiles = (
            EmployeeProfile.objects.filter(
                department__organization=org,
            )
            .filter(access)
            .select_related("user", "department")
            .order_by(
                "user__first_name",
                "user__last_name",
                "pk",
            )
        )
        department = integer_query(request, "department")
        if department:
            profiles = profiles.filter(department_id=department)
        branch = integer_query(request, "branch")
        if branch:
            users = service.OrganizationMembership.objects.filter(
                organization=org,
                active=True,
                branch_id=branch,
            ).values("user_id")
            profiles = profiles.filter(user_id__in=users)
        search = request.query_params.get("search", "").strip()
        if search:
            profiles = profiles.filter(
                Q(user__first_name__icontains=search)
                | Q(user__last_name__icontains=search)
                | Q(user__username__icontains=search)
                | Q(employee_id__icontains=search)
            )
        page = self.paginate_queryset(profiles)
        rows = [
            dict(
                id=profile.pk,
                user=profile.user_id,
                employee_id=profile.employee_id,
                employee_name=profile.user.get_full_name().strip()
                or profile.user.username,
                department=profile.department_id,
                department_name=profile.department.name,
            )
            for profile in (page if page is not None else profiles)
        ]
        if page is not None:
            return self.get_paginated_response(rows)
        return Response(dict(count=len(rows), next=None, previous=None, results=rows))

    @action(detail=False, methods=["get"], url_path="eligible-relievers")
    def eligible_relievers(self, request):
        org = organization_for(request)
        dates = parse(DateRangeSerializer, request.query_params)
        profile = get_object_or_404(
            EmployeeProfile, user=request.user, department__organization=org
        )
        candidates = (
            EmployeeProfile.objects.filter(department=profile.department)
            .exclude(pk=profile.pk)
            .select_related("user", "department")
            .order_by("user__first_name", "user__last_name", "pk")
        )
        search = request.query_params.get("search", "").strip()
        if search:
            candidates = candidates.filter(
                Q(user__first_name__icontains=search)
                | Q(user__last_name__icontains=search)
                | Q(user__username__icontains=search)
                | Q(employee_id__icontains=search)
            )
        results = [
            dict(
                id=p.pk,
                user=p.user_id,
                employee_id=p.employee_id,
                employee_name=p.user.get_full_name().strip() or p.user.username,
                department=p.department_id,
                department_name=p.department.name,
            )
            for p in candidates
            if service.relief_available(
                org, profile, p, dates["start_date"], dates["end_date"]
            )
        ]
        page = self.paginate_queryset(results)
        return (
            self.get_paginated_response(page)
            if page is not None
            else Response(
                dict(count=len(results), next=None, previous=None, results=results)
            )
        )

    @action(detail=False, methods=["get"])
    def calendar(self, request):
        parse(DateRangeSerializer, request.query_params)
        return self.collection(
            self.get_queryset().filter(status="APPROVED").order_by("start_date", "pk")
        )

    @action(detail=False, methods=["get"])
    def dashboard(self, request):
        org = organization_for(request)
        today = service.today_for(org)
        items = list(self.get_queryset())
        active = [r for r in items if r.status in ("PENDING", "APPROVED")]
        overlapping = []
        for index, first in enumerate(active):
            for second in active[index + 1 :]:
                if (
                    first.employee_profile.department_id
                    == second.employee_profile.department_id
                    and first.start_date <= second.end_date
                    and first.end_date >= second.start_date
                ):
                    overlapping.append(
                        dict(
                            leave_ids=[first.pk, second.pk],
                            start_date=max(
                                first.start_date, second.start_date
                            ).isoformat(),
                            end_date=min(first.end_date, second.end_date).isoformat(),
                            department=first.employee_profile.department_id,
                        )
                    )
        return Response(
            dict(
                pending=sum(r.status == "PENDING" for r in items),
                approved=sum(r.status == "APPROVED" for r in items),
                rejected=sum(r.status == "REJECTED" for r in items),
                cancelled=sum(r.status == "CANCELLED" for r in items),
                currently_on_leave=len(
                    {
                        r.employee_profile_id
                        for r in items
                        if r.status == "APPROVED"
                        and r.start_date <= today <= r.end_date
                    }
                ),
                upcoming=sum(
                    r.status == "APPROVED" and r.start_date > today for r in items
                ),
                awaiting_handover=sum(
                    r.status == "PENDING"
                    and not r.handover_waived_by_id
                    and any(
                        h.active and h.status == "pending" for h in r.handovers.all()
                    )
                    for r in items
                ),
                relief_assignments=sum(
                    r.status in ("PENDING", "APPROVED")
                    and not r.handover_waived_by_id
                    and any(
                        h.active
                        and h.status != "declined"
                        and h.nominee.user_id == request.user.pk
                        for h in r.handovers.all()
                    )
                    for r in items
                ),
                overlaps=overlapping,
                as_of=today.isoformat(),
            )
        )

    @action(detail=False, methods=["get"])
    def balances(self, request):
        org = organization_for(request)
        year = integer_query(
            request, "year", service.today_for(org).year, low=1, high=9999
        )
        profile_id = integer_query(request, "employee_profile")
        access = Q(user=request.user)
        for role in ("ADMIN", "HR", "DEPARTMENT_MANAGER"):
            if has_role(request.user, org, role):
                access |= service.scope_filter(request.user, org, role)
        profiles = (
            EmployeeProfile.objects.filter(department__organization=org)
            .filter(access)
            .select_related("user", "department")
        )
        if profile_id:
            profiles = profiles.filter(pk=profile_id)
        else:
            profiles = profiles.filter(user=request.user)
        profile = get_object_or_404(profiles)
        results = service.balances(org, profile, year)
        return Response(dict(count=len(results), results=results))


class EntitlementSerializer(serializers.ModelSerializer):
    leave_type = serializers.ChoiceField(choices=LeaveRequest.LeaveType.choices)
    year = serializers.IntegerField(min_value=1, max_value=9999)
    days = serializers.IntegerField(min_value=0, max_value=366)
    reason = serializers.CharField(max_length=2000)

    class Meta:
        model = LeaveEntitlement
        fields = [
            "id",
            "employee_profile",
            "leave_type",
            "year",
            "days",
            "reason",
            "updated_by",
            "updated_at",
        ]
        read_only_fields = ["id", "updated_by", "updated_at"]
        validators = []

    def validate_employee_profile(self, profile):
        request = self.context["request"]
        org = organization_for(request)
        if (
            profile.department.organization_id != org.pk
            or not service.can_manage_profile(request.user, org, profile)
        ):
            raise ValidationError(
                "Employee is outside your organization or role scope."
            )
        return profile


class LeaveEntitlementViewSet(viewsets.ModelViewSet):
    lookup_value_regex = r"\d+"
    serializer_class = EntitlementSerializer
    permission_classes = [BillingAccessPermission]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        org = organization_for(self.request)
        queryset = LeaveEntitlement.objects.filter(organization=org)
        access = Q(employee_profile__user=self.request.user)
        for role in ("ADMIN", "HR", "DEPARTMENT_MANAGER"):
            if has_role(self.request.user, org, role):
                access |= service.scope_filter(
                    self.request.user, org, role, "employee_profile__"
                )
        return queryset.filter(access)

    def check_write(self):
        org = organization_for(self.request)
        if not has_role(self.request.user, org, "ADMIN", "HR"):
            raise PermissionDenied(
                "Only scoped HR or administrators can allocate leave."
            )
        return org

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        org = self.check_write()
        Organization.objects.select_for_update().get(pk=org.pk)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if LeaveEntitlement.objects.filter(
            organization=org,
            employee_profile=data["employee_profile"],
            leave_type=data["leave_type"],
            year=data["year"],
        ).exists():
            raise ValidationError(
                {
                    "detail": "This allocation exists; update it with a documented reason."
                }
            )
        item = serializer.save(organization=org, updated_by=request.user)
        self.audit(item, {}, data["reason"])
        return Response(self.get_serializer(item).data, status=201)

    @transaction.atomic
    def partial_update(self, request, *args, **kwargs):
        org = self.check_write()
        Organization.objects.select_for_update().get(pk=org.pk)
        item = self.get_object()
        if not service.can_manage_profile(request.user, org, item.employee_profile):
            raise PermissionDenied("Employee is outside your scope.")
        if any(
            key in request.data for key in ("employee_profile", "leave_type", "year")
        ):
            raise ValidationError({"detail": "Allocation identity cannot be changed."})
        reason = parse(ReasonSerializer, request.data)["reason"]
        before = {"leave_type": item.leave_type, "year": item.year, "days": item.days}
        serializer = self.get_serializer(item, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        item = serializer.save(updated_by=request.user, reason=reason)
        self.audit(item, before, reason)
        return Response(self.get_serializer(item).data)

    def audit(self, item, before, reason):
        record_audit(
            item.organization,
            self.request.user,
            "leave.allocation_updated",
            "leave_entitlement",
            item.pk,
            before=before,
            after={
                "user": item.employee_profile.user_id,
                "leave_type": item.leave_type,
                "year": item.year,
                "days": item.days,
            },
            reason=reason,
        )
        if service.roles_for(item.employee_profile.user, item.organization):
            service.notify(
                item.organization,
                item.employee_profile.user,
                f"leave-entitlement:{item.pk}:{item.updated_at.isoformat()}",
                "leave",
                "Leave allocation updated",
                "Your recorded leave allocation was updated.",
                "leave_entitlement",
                item.pk,
            )
