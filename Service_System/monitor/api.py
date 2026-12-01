"""TrackGuard REST API (FinalTerm)

  이벤트
    GET    /api_root/events/                  이벤트 목록 - 커서 페이지 {next, previous, results}
           ?device=<id> ?label=person ?zone=현관 ?status=active|ended ?unacked=1
           ?since=ISO ?until=ISO ?date=YYYY-MM-DD ?page_size=20 (최대 100)
    GET    /api_root/events/summary/          진행 중 · 미확인 · 오늘 이벤트 수 (앱 홈)
    GET    /api_root/events/{id}/             이벤트 상세
    POST   /api_root/events/                  [장치] ENTER - uid 가 이미 있으면 기존 이벤트를 200 으로 반환(멱등)
    PATCH  /api_root/events/{id}/             [장치] STAY(체류 갱신) · EXIT(status=ended)
    POST   /api_root/events/{id}/ack/         [사용자] 확인 처리 {"acknowledged": true|false}
    GET    /api_root/events/{id}/images/      이벤트 이미지 목록 (대표 사진 + 연속 프레임, 원본/썸네일 URL, 박스)
    POST   /api_root/events/{id}/images/      [장치] 이미지 업로드 multipart(image, frame_index, is_cover, captured_at, detections)
  장치
    GET    /api_root/devices/                 [사용자] 내 장치 목록 (온라인 상태, 마지막 접속, 이벤트 수)
    POST   /api_root/devices/                 [사용자] 장치 등록 {"name"} → 응답에 api_key (한 번만 표시)
    POST   /api_root/devices/{id}/rotate_key/ [사용자] 키 재발급 (이전 키 즉시 무효)
    DELETE /api_root/devices/{id}/            [사용자] 장치 삭제
    GET    /api_root/devices/{id|me}/config/  경비 모드 · ROI · 대상 클래스 · 스케줄 (ETag, If-None-Match → 304)
    PUT/PATCH /api_root/devices/{id}/config/  [사용자] 설정 변경 → Edge 가 폴링으로 반영
    GET    /api_root/devices/{id}/snapshot/   최신 프레임 URL (앱 ROI 편집 배경)
    POST   /api_root/devices/{id|me}/snapshot/ [장치] 최신 프레임 업로드
    POST   /api_root/devices/{id}/snapshot/request/  [사용자] 스냅샷 새로 고침 요청
  푸시
    POST   /api_root/push-tokens/             [사용자] FCM 토큰 등록 {"token", "platform"}
    DELETE /api_root/push-tokens/{token}/     [사용자] 토큰 해제 (로그아웃)
"""
import hashlib
import json
from datetime import datetime, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.http import quote_etag
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.pagination import CursorPagination
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from .authentication import IsDevice, IsUser, device_of
from .config import ConfigError, validate_config
from .models import Device, Event, EventImage, PushToken
from .push import send_event_push
from .serializers import (DeviceSerializer, EventCreateSerializer, EventImageSerializer, EventSerializer,
                          EventUpdateSerializer, PushTokenSerializer)
from .services import attach_blog_post


class EventPagination(CursorPagination):
    """커서 페이지 : 새 이벤트가 계속 추가돼도 무한 스크롤 중 항목이 밀리거나 중복되지 않음 (offset 방식의 문제)"""
    ordering = '-id'
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100


def _parse_dt(value, name):
    dt = parse_datetime(value.replace(' ', '+'))
    if dt is None:
        raise ValidationError({name: 'ISO 8601 형식이어야 합니다. 예) 2026-12-01T09:00:00+09:00'})
    return timezone.make_aware(dt) if timezone.is_naive(dt) else dt


def filter_events(qs, params):
    if params.get('device'):
        qs = qs.filter(device_id=params['device'])
    for key in ('label', 'zone', 'status'):
        if params.get(key):
            qs = qs.filter(**{key: params[key]})
    if params.get('unacked') in ('1', 'true'):
        qs = qs.filter(acknowledged=False)
    if params.get('since'):
        qs = qs.filter(started_at__gte=_parse_dt(params['since'], 'since'))
    if params.get('until'):
        qs = qs.filter(started_at__lt=_parse_dt(params['until'], 'until'))
    if params.get('date'):
        try:
            day = datetime.strptime(params['date'], '%Y-%m-%d').date()
        except ValueError:
            raise ValidationError({'date': 'YYYY-MM-DD 형식이어야 합니다.'})
        start = timezone.make_aware(datetime.combine(day, datetime.min.time()))
        qs = qs.filter(started_at__gte=start, started_at__lt=start + timedelta(days=1))
    return qs


def visible_events(request):
    qs = Event.objects.select_related('device').prefetch_related('images')
    dev = device_of(request)
    if dev is not None:
        return qs.filter(device=dev)
    if request.user.is_staff:
        return qs
    return qs.filter(device__owner=request.user)


class EventViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = EventSerializer
    pagination_class = EventPagination
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        qs = visible_events(self.request)
        if self.action == 'list':
            qs = filter_events(qs, self.request.query_params)
        return qs

    # ---- Edge : ENTER -------------------------------------------------------
    def create(self, request, *args, **kwargs):
        device = device_of(request)
        if device is None:
            raise PermissionDenied(IsDevice.message)
        existing = Event.objects.filter(uid=request.data.get('uid', '')).first()
        if existing is not None:  # 재전송(타임아웃 후 재시도 등) → 같은 이벤트 반환, 중복 생성 · 중복 푸시 없음
            if existing.device_id != device.id:
                raise PermissionDenied('다른 장치의 이벤트입니다.')
            return Response(EventSerializer(existing, context=self.get_serializer_context()).data)
        ser = EventCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        try:
            with transaction.atomic():
                event = Event.objects.create(device=device, last_seen=data.get('last_seen') or data['started_at'],
                                             **{k: v for k, v in data.items() if k != 'last_seen'})
        except IntegrityError:  # 동시 재전송 경쟁
            event = Event.objects.get(uid=data['uid'])
            return Response(EventSerializer(event, context=self.get_serializer_context()).data)
        send_event_push(event)
        return Response(EventSerializer(event, context=self.get_serializer_context()).data,
                        status=status.HTTP_201_CREATED)

    # ---- Edge : STAY / EXIT -------------------------------------------------
    def partial_update(self, request, *args, **kwargs):
        device = device_of(request)
        if device is None:
            raise PermissionDenied(IsDevice.message)
        event = self.get_object()
        ser = EventUpdateSerializer(event, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response(EventSerializer(event, context=self.get_serializer_context()).data)

    # ---- 사용자 : 확인 처리 ---------------------------------------------------
    @action(detail=True, methods=['post'], permission_classes=[IsUser])
    def ack(self, request, pk=None):
        event = self.get_object()
        value = request.data.get('acknowledged', True)
        value = value if isinstance(value, bool) else str(value).lower() not in ('0', 'false', 'no')
        event.set_ack(value, request.user)
        return Response(EventSerializer(event, context=self.get_serializer_context()).data)

    @action(detail=False, methods=['get'])
    def summary(self, request):
        qs = visible_events(request)
        today = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
        agg = qs.aggregate(
            active=Count('id', filter=Q(status=Event.ACTIVE)),
            unacked=Count('id', filter=Q(acknowledged=False)),
            today=Count('id', filter=Q(started_at__gte=today)),
            total=Count('id'),
        )
        latest = qs.order_by('-id').values_list('id', flat=True).first()
        return Response({**agg, 'latest_id': latest})

    # ---- 이미지 목록 · 획득 / 업로드 -------------------------------------------
    @action(detail=True, methods=['get', 'post'])
    def images(self, request, pk=None):
        event = self.get_object()
        ctx = self.get_serializer_context()
        if request.method == 'GET':
            return Response(EventImageSerializer(event.images.all(), many=True, context=ctx).data)
        device = device_of(request)
        if device is None or event.device_id != device.id:
            raise PermissionDenied(IsDevice.message)
        ser = EventImageSerializer(data=request.data, context=ctx)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        with transaction.atomic():
            # (event, frame_index) 단위 upsert : 같은 프레임 재전송은 덮어쓰기
            img = EventImage.objects.filter(event=event, frame_index=data['frame_index']).first()
            if img is None:
                img = EventImage(event=event, frame_index=data['frame_index'])
            else:
                img.thumbnail = None
                img.width = img.height = 0
            for k, v in data.items():
                setattr(img, k, v)
            img.save()
            if img.is_cover:  # 대표 사진은 하나 : 신뢰도가 더 높은 프레임으로 교체되면 이전 대표 해제
                event.images.exclude(pk=img.pk).filter(is_cover=True).update(is_cover=False)
        if img.is_cover:
            attach_blog_post(event, img)
        return Response(EventImageSerializer(img, context=ctx).data, status=status.HTTP_201_CREATED)


def config_etag(device):
    raw = json.dumps(device.config, sort_keys=True, ensure_ascii=False) + device.key_prefix
    return quote_etag(hashlib.sha1(raw.encode('utf-8')).hexdigest()[:16])


class DeviceViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.DestroyModelMixin,
                    viewsets.GenericViewSet):
    serializer_class = DeviceSerializer
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        qs = Device.objects.annotate(
            event_count=Count('events', distinct=True),
            active_events=Count('events', filter=Q(events__status=Event.ACTIVE), distinct=True),
        )
        dev = device_of(self.request)
        if dev is not None:
            return qs.filter(pk=dev.pk)
        return qs if self.request.user.is_staff else qs.filter(owner=self.request.user)

    def get_object(self):
        if self.kwargs.get('pk') == 'me':
            dev = device_of(self.request)
            if dev is None:
                raise NotFound('me 는 장치 키로만 사용할 수 있습니다.')
            return dev
        return super().get_object()

    def _user_only(self):
        if device_of(self.request) is not None:
            raise PermissionDenied(IsUser.message)

    def create(self, request):
        self._user_only()
        name = str(request.data.get('name', '')).strip()[:64]
        if not name:
            raise ValidationError({'name': '장치 이름이 필요합니다.'})
        if Device.objects.filter(owner=request.user, name=name).exists():
            raise ValidationError({'name': '같은 이름의 장치가 이미 있습니다.'})
        device = Device(owner=request.user, name=name)
        raw = device.issue_key()
        device.save()
        data = DeviceSerializer(device, context=self.get_serializer_context()).data
        data['api_key'] = raw
        return Response(data, status=status.HTTP_201_CREATED)

    def destroy(self, request, *args, **kwargs):
        self._user_only()
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['post'])
    def rotate_key(self, request, pk=None):
        self._user_only()
        device = self.get_object()
        raw = device.issue_key()
        device.save(update_fields=['key_prefix', 'key_hash', 'revoked'])
        return Response({'id': device.id, 'api_key': raw, 'masked_key': device.masked_key})

    @action(detail=True, methods=['get', 'put', 'patch'])
    def config(self, request, pk=None):
        device = self.get_object()
        if request.method != 'GET':
            self._user_only()
            data = request.data.get('config', request.data) if isinstance(request.data, dict) else request.data
            try:
                base = None if request.method == 'PUT' else device.config
                device.config = validate_config(dict(data), base)
            except ConfigError as exc:
                raise ValidationError(exc.errors)
            except (TypeError, ValueError):
                raise ValidationError({'config': 'JSON 객체여야 합니다.'})
            if request.method == 'PUT' and 'snapshot_requested_at' not in data:  # 앱의 저장이 요청 시각을 지우지 않게
                device.config['snapshot_requested_at'] = Device.objects.get(pk=device.pk).config.get(
                    'snapshot_requested_at')
            device.config_updated_at = timezone.now()
            device.save(update_fields=['config', 'config_updated_at'])
        etag = config_etag(device)
        if request.method == 'GET' and etag in [t.strip() for t in request.headers.get('If-None-Match', '').split(',')]:
            res = Response(status=status.HTTP_304_NOT_MODIFIED)
        else:
            res = Response({'device': device.id, 'name': device.name, 'config': device.config,
                            'updated_at': device.config_updated_at})
        res['ETag'] = etag
        res['Cache-Control'] = 'no-cache'
        return res

    @action(detail=True, methods=['get', 'post'])
    def snapshot(self, request, pk=None):
        device = self.get_object()
        if request.method == 'POST':
            if device_of(request) is None or device_of(request).pk != device.pk:
                raise PermissionDenied(IsDevice.message)
            image = request.FILES.get('image')
            if image is None:
                raise ValidationError({'image': '이미지 파일이 필요합니다.'})
            old = device.snapshot.name if device.snapshot else None
            device.snapshot.save(f'device{device.pk}.jpg', image, save=False)
            device.snapshot_at = timezone.now()
            device.save(update_fields=['snapshot', 'snapshot_at'])
            if old and old != device.snapshot.name:
                device.snapshot.storage.delete(old)
        url = request.build_absolute_uri(device.snapshot.url) if device.snapshot else None
        return Response({'device': device.id, 'snapshot': url, 'snapshot_at': device.snapshot_at})

    @action(detail=True, methods=['post'], url_path='snapshot/request')
    def request_snapshot(self, request, pk=None):
        self._user_only()
        device = self.get_object()
        device.config = {**device.config, 'snapshot_requested_at': timezone.now().isoformat()}
        device.save(update_fields=['config'])
        return Response({'device': device.id, 'snapshot_requested_at': device.config['snapshot_requested_at']},
                        status=status.HTTP_202_ACCEPTED)


class PushTokenViewSet(mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    serializer_class = PushTokenSerializer
    permission_classes = [IsUser]
    lookup_field = 'token'
    lookup_value_regex = '[^/]+'

    def get_queryset(self):
        return PushToken.objects.filter(user=self.request.user)

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        token, created = PushToken.objects.update_or_create(
            token=ser.validated_data['token'],
            defaults={'user': request.user, 'platform': ser.validated_data.get('platform', 'android')})
        return Response(PushTokenSerializer(token).data, status=status.HTTP_201_CREATED if created else 200)

