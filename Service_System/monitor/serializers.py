import json

from rest_framework import serializers

from .models import Device, Event, EventImage, PushToken

MAX_DETECTIONS = 50


class NormalizedDetectionsField(serializers.JSONField):
    """[{track_id, label, confidence, box: [x1,y1,x2,y2] (0~1)}] - multipart 에서는 JSON 문자열로 받음"""

    def to_internal_value(self, data):
        if isinstance(data, (bytes, bytearray)):
            data = data.decode('utf-8')
        if isinstance(data, str):
            try:
                data = json.loads(data.strip() or '[]')
            except ValueError:
                raise serializers.ValidationError('JSON 배열 문자열이어야 합니다.')
        if not isinstance(data, list) or len(data) > MAX_DETECTIONS:
            raise serializers.ValidationError(f'최대 {MAX_DETECTIONS}개의 배열이어야 합니다.')
        out = []
        for i, d in enumerate(data):
            box = d.get('box') if isinstance(d, dict) else None
            if (not isinstance(box, list) or len(box) != 4
                    or not all(isinstance(v, (int, float)) and -0.05 <= v <= 1.05 for v in box)):
                raise serializers.ValidationError(f'{i}번째 box 는 0~1 정규화 [x1,y1,x2,y2] 여야 합니다.')
            item = {'label': str(d.get('label', ''))[:50], 'box': [round(float(v), 4) for v in box]}
            if d.get('track_id') is not None:
                item['track_id'] = int(d['track_id'])
            if d.get('confidence') is not None:
                item['confidence'] = round(float(d['confidence']), 4)
            out.append(item)
        return out


class EventImageSerializer(serializers.ModelSerializer):
    detections = NormalizedDetectionsField(required=False)

    class Meta:
        model = EventImage
        fields = ('id', 'frame_index', 'is_cover', 'image', 'thumbnail', 'width', 'height', 'captured_at',
                  'detections')
        read_only_fields = ('id', 'thumbnail', 'width', 'height')

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not data.get('thumbnail'):
            data['thumbnail'] = data.get('image')
        return data


class EventSerializer(serializers.ModelSerializer):
    device_name = serializers.CharField(source='device.name', read_only=True)
    dwell_display = serializers.CharField(read_only=True)
    cover = serializers.SerializerMethodField()
    image_count = serializers.SerializerMethodField()

    class Meta:
        model = Event
        fields = ('id', 'uid', 'device', 'device_name', 'track_id', 'label', 'zone', 'confidence',
                  'started_at', 'last_seen', 'ended_at', 'dwell_sec', 'dwell_display', 'status', 'end_reason',
                  'acknowledged', 'acknowledged_at', 'push_status', 'post', 'cover', 'image_count')
        read_only_fields = fields

    def get_cover(self, obj):
        img = obj.cover
        if img is None:
            return None
        return EventImageSerializer(img, context=self.context).data

    def get_image_count(self, obj):
        imgs = getattr(obj, '_prefetched_objects_cache', {}).get('images')
        return len(imgs) if imgs is not None else obj.images.count()


class EventCreateSerializer(serializers.ModelSerializer):
    """Edge(ENTER) 전용"""

    class Meta:
        model = Event
        fields = ('uid', 'track_id', 'label', 'zone', 'confidence', 'started_at', 'last_seen', 'status')
        extra_kwargs = {'last_seen': {'required': False}, 'status': {'required': False},
                        'uid': {'validators': []}}  # 중복 uid 는 view 에서 멱등 처리

    def validate_uid(self, v):
        if not v.isalnum() or len(v) < 8:
            raise serializers.ValidationError('영숫자 8~32자여야 합니다.')
        return v

    def validate_confidence(self, v):
        if not 0.0 <= v <= 1.0:
            raise serializers.ValidationError('0~1 사이여야 합니다.')
        return v


class EventUpdateSerializer(serializers.ModelSerializer):
    """Edge(STAY/EXIT) 전용 - 한 번 종료된 이벤트는 다시 진행 중으로 돌리지 않는다"""

    class Meta:
        model = Event
        fields = ('last_seen', 'ended_at', 'dwell_sec', 'status', 'end_reason', 'confidence')

    def validate_dwell_sec(self, v):
        if v < 0:
            raise serializers.ValidationError('0 이상이어야 합니다.')
        return v

    def validate(self, attrs):
        if self.instance and self.instance.status == Event.ENDED and attrs.get('status') == Event.ACTIVE:
            raise serializers.ValidationError({'status': '종료된 이벤트는 다시 진행 중으로 바꿀 수 없습니다.'})
        if attrs.get('status') == Event.ENDED and not attrs.get('ended_at') and not self.instance.ended_at:
            attrs['ended_at'] = attrs.get('last_seen') or self.instance.last_seen
        return attrs


class DeviceSerializer(serializers.ModelSerializer):
    is_online = serializers.BooleanField(read_only=True)
    masked_key = serializers.CharField(read_only=True)
    snapshot = serializers.ImageField(read_only=True)
    event_count = serializers.IntegerField(read_only=True, required=False)
    active_events = serializers.IntegerField(read_only=True, required=False)

    class Meta:
        model = Device
        fields = ('id', 'name', 'masked_key', 'revoked', 'is_online', 'last_seen', 'snapshot', 'snapshot_at',
                  'config', 'config_updated_at', 'created_at', 'event_count', 'active_events')
        read_only_fields = ('id', 'masked_key', 'revoked', 'is_online', 'last_seen', 'snapshot', 'snapshot_at',
                            'config', 'config_updated_at', 'created_at')


class PushTokenSerializer(serializers.ModelSerializer):
    class Meta:
        model = PushToken
        fields = ('id', 'token', 'platform', 'created_at')
        read_only_fields = ('id', 'created_at')
        extra_kwargs = {'token': {'validators': []}}
