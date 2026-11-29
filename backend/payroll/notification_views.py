import json
from django.conf import settings
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView
from .permissions import BillingAccessPermission
from .tenancy import organization_for
from .notification_models import Notification, PushDevice, NotificationPreference
from .notification_service import register_device, firebase_readiness


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        exclude = ['event_key', 'recipient', 'organization']
        read_only_fields = ['id', 'category', 'title', 'body', 'target_type', 'target_id', 'action_required', 'created_at', 'read_at']


class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [BillingAccessPermission]
    serializer_class = NotificationSerializer
    def get_queryset(self):
        qs = Notification.objects.filter(organization=organization_for(self.request), recipient=self.request.user)
        if self.request.query_params.get('category'):
            qs = qs.filter(category=self.request.query_params['category'])
        read = self.request.query_params.get('read')
        if read in ('true', 'false'):
            qs = qs.filter(read_at__isnull=read == 'false')
        return qs
    @action(detail=False, url_path='unread-count')
    def unread_count(self, request):
        return Response({'count': self.get_queryset().filter(read_at__isnull=True).count()})
    @action(detail=False, methods=['post'], url_path='mark-all-read')
    def mark_all_read(self, request):
        self.get_queryset().filter(read_at__isnull=True).update(read_at=timezone.now())
        return Response({'detail': 'Notifications marked read.'})
    @action(detail=True, methods=['post'])
    def read(self, request, pk=None):
        item = self.get_object()
        if item.read_at is None:
            item.read_at = timezone.now()
            item.save(update_fields=['read_at'])
        return Response(self.get_serializer(item).data)


class PushDeviceSerializer(serializers.ModelSerializer):
    token = serializers.CharField(write_only=True, max_length=4096, trim_whitespace=True)
    class Meta:
        model = PushDevice
        fields = ['id', 'platform', 'active', 'token']
        read_only_fields = ['id', 'active']
    def create(self, data):
        return register_device(self.context['request'].user, data['token'], data['platform'])


class PushDeviceViewSet(viewsets.GenericViewSet):
    permission_classes = [BillingAccessPermission]
    serializer_class = PushDeviceSerializer
    def get_queryset(self):
        organization_for(self.request)
        return PushDevice.objects.filter(user=self.request.user)
    def list(self, request):
        return Response({'count': self.get_queryset().count(), 'next': None, 'previous': None, 'results': self.get_serializer(self.get_queryset(), many=True).data})
    def create(self, request):
        organization_for(request)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=201)
    def destroy(self, request, pk=None):
        item = self.get_object()
        item.active = False
        item.save(update_fields=['active', 'updated_at'])
        return Response(status=204)


class PreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        fields = ['id', 'category', 'push_enabled', 'reminders_enabled']
        read_only_fields = ['id']
    def validate(self, attrs):
        if self.instance and 'category' in attrs and NotificationPreference.objects.filter(organization=self.instance.organization, user=self.instance.user, category=attrs['category']).exclude(pk=self.instance.pk).exists():
            raise ValidationError({'category': 'Preferences already exist for this category.'})
        return attrs


class PreferenceViewSet(viewsets.GenericViewSet):
    permission_classes = [BillingAccessPermission]
    serializer_class = PreferenceSerializer
    def get_queryset(self):
        return NotificationPreference.objects.filter(user=self.request.user, organization=organization_for(self.request)).order_by('category')
    def list(self, request):
        data = self.get_serializer(self.get_queryset(), many=True).data
        return Response({'count': len(data), 'next': None, 'previous': None, 'results': data})
    def create(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        obj, _ = NotificationPreference.objects.update_or_create(organization=organization_for(request), user=request.user, category=serializer.validated_data['category'], defaults=serializer.validated_data)
        return Response(self.get_serializer(obj).data)
    def partial_update(self, request, pk=None):
        serializer = self.get_serializer(self.get_object(), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class NotificationConfigView(APIView):
    permission_classes = [BillingAccessPermission]
    def get(self, request):
        organization_for(request)
        ready, status = firebase_readiness()
        return Response({'push_configured': ready, 'status': status, 'web_config': getattr(settings, 'FIREBASE_WEB_CONFIG', {}), 'web_vapid_key': getattr(settings, 'FIREBASE_WEB_VAPID_KEY', '')})
