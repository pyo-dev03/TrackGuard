"""TrackGuard 데이터 모델 (FinalTerm 신규)

Device      Edge 장치. 사용자 계정 대신 장치 보안키로 인증하며 키는 해시만 저장한다.
            config(JSON) 에 경비 모드 · ROI · 대상 클래스 · 스케줄을 두고 앱 ↔ 서버 ↔ Edge 가 공유한다.
Event       '객체 1개 = 이벤트 1개'. Edge 가 만든 uid 로 멱등 생성(재전송해도 1건).
EventImage  이벤트의 대표 사진 + 연속 프레임. 검출 박스는 정규화 좌표(0~1)로 저장해 앱/웹이 오버레이로 그린다.
PushToken   앱의 FCM 등록 토큰 (사용자별 여러 기기).
"""
import hashlib
import hmac
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone

from blog.imaging import make_thumbnail, thumbnail_name

from .config import default_config

KEY_PREFIX = 'tgk_'


def hash_key(raw):
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


class Device(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='devices')
    name = models.CharField(max_length=64)
    key_prefix = models.CharField(max_length=12, unique=True, editable=False)
    key_hash = models.CharField(max_length=64, editable=False)
    revoked = models.BooleanField(default=False)
    config = models.JSONField(default=default_config)
    config_updated_at = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(blank=True, null=True)
    snapshot = models.ImageField(upload_to='snapshots/', blank=True)
    snapshot_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    ONLINE_SECONDS = 30  # 설정 폴링(5초) 여러 번을 놓쳐도 온라인으로 보는 여유

    class Meta:
        ordering = ['name', 'id']
        unique_together = [('owner', 'name')]

    def __str__(self):
        return self.name

    # ---- 보안키 ------------------------------------------------------------
    def issue_key(self):
        """새 키를 발급하고 원문을 돌려준다. 원문은 이때 한 번만 보여주고 서버에는 해시만 남긴다."""
        prefix = secrets.token_hex(4)
        raw = f'{KEY_PREFIX}{prefix}.{secrets.token_urlsafe(24)}'
        self.key_prefix = prefix
        self.key_hash = hash_key(raw)
        self.revoked = False
        return raw

    @classmethod
    def authenticate(cls, raw):
        if not raw or not raw.startswith(KEY_PREFIX) or '.' not in raw:
            return None
        prefix = raw[len(KEY_PREFIX):].split('.', 1)[0]
        device = cls.objects.select_related('owner').filter(key_prefix=prefix).first()
        if device is None or device.revoked:
            return None
        if not hmac.compare_digest(device.key_hash, hash_key(raw)):
            return None
        return device

    @property
    def masked_key(self):
        return f'{KEY_PREFIX}{self.key_prefix}.••••••••'

    # ---- 상태 ----------------------------------------------------------------
    @property
    def is_online(self):
        return bool(self.last_seen and (timezone.now() - self.last_seen).total_seconds() <= self.ONLINE_SECONDS)

    def touch(self):
        now = timezone.now()
        if not self.last_seen or (now - self.last_seen).total_seconds() >= 2:  # 폴링마다 DB 쓰기 최소화
            Device.objects.filter(pk=self.pk).update(last_seen=now)
            self.last_seen = now


class Event(models.Model):
    ACTIVE, ENDED = 'active', 'ended'
    STATUS_CHOICES = [(ACTIVE, '진행 중'), (ENDED, '종료')]

    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name='events')
    uid = models.CharField(max_length=32, unique=True)
    track_id = models.PositiveIntegerField()
    label = models.CharField(max_length=50, db_index=True)
    zone = models.CharField(max_length=50, blank=True, default='')
    confidence = models.FloatField(default=0.0)
    started_at = models.DateTimeField(db_index=True)
    last_seen = models.DateTimeField()
    ended_at = models.DateTimeField(blank=True, null=True)
    dwell_sec = models.FloatField(default=0.0)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=ACTIVE, db_index=True)
    end_reason = models.CharField(max_length=20, blank=True, default='')
    acknowledged = models.BooleanField(default=False, db_index=True)
    acknowledged_at = models.DateTimeField(blank=True, null=True)
    acknowledged_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                        blank=True, related_name='+')
    push_status = models.CharField(max_length=120, blank=True, default='')
    # 기존 Image Blog 와 연결 : 이벤트마다 블로그 게시물 1개 (대표 사진)
    post = models.OneToOneField('blog.Post', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='event')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-id']

    def __str__(self):
        return f'#{self.track_id} {self.label} @{self.zone or "-"} ({timezone.localtime(self.started_at):%m-%d %H:%M:%S})'

    @property
    def cover(self):
        imgs = getattr(self, '_prefetched_objects_cache', {}).get('images')
        if imgs is not None:
            covers = [i for i in imgs if i.is_cover]
            return covers[-1] if covers else (imgs[0] if imgs else None)
        return self.images.filter(is_cover=True).order_by('-id').first() or self.images.order_by('frame_index').first()

    def dwell_display(self):
        s = int(round(self.dwell_sec))
        if s >= 3600:
            return f'{s // 3600}시간 {s % 3600 // 60}분'
        if s >= 60:
            return f'{s // 60}분 {s % 60}초'
        return f'{s}초'

    def set_ack(self, value, user=None):
        self.acknowledged = bool(value)
        self.acknowledged_at = timezone.now() if value else None
        self.acknowledged_by = user if value else None
        self.save(update_fields=['acknowledged', 'acknowledged_at', 'acknowledged_by', 'updated_at'])
        if self.post_id:  # 블로그 게시물의 확인 상태도 함께
            from blog.models import Post
            Post.objects.filter(pk=self.post_id).update(acknowledged=self.acknowledged,
                                                        acknowledged_at=self.acknowledged_at)


class EventImage(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='images')
    frame_index = models.PositiveSmallIntegerField()
    is_cover = models.BooleanField(default=False)
    image = models.ImageField(upload_to='events/%Y/%m/%d/')
    thumbnail = models.ImageField(upload_to='events_thumb/%Y/%m/%d/', blank=True, editable=False)
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    captured_at = models.DateTimeField(default=timezone.now)
    # [{"track_id": 17, "label": "person", "confidence": 0.91, "box": [x1, y1, x2, y2] (0~1 정규화)}]
    detections = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ['frame_index']
        unique_together = [('event', 'frame_index')]

    def save(self, *args, **kwargs):
        if self.image and not self.thumbnail:
            try:
                self.thumbnail.save(thumbnail_name(self.image.name), make_thumbnail(self.image), save=False)
            except (OSError, ValueError):
                self.thumbnail = None
        if self.image and not self.width:
            try:
                self.width, self.height = self.image.width, self.image.height
            except (OSError, ValueError):
                pass
        super().save(*args, **kwargs)


class PushToken(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='push_tokens')
    token = models.CharField(max_length=255, unique=True)
    platform = models.CharField(max_length=20, default='android')
    created_at = models.DateTimeField(auto_now_add=True)
    last_used = models.DateTimeField(blank=True, null=True)

    def __str__(self):
        return f'{self.user} {self.token[:12]}…'
