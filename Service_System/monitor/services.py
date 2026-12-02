"""이벤트 ↔ 기존 Image Blog 연결

이벤트의 첫 대표 사진이 올라오면 블로그 게시물(Post) 1개를 만든다 (요구조건 2-2 Image Blog 유지).
공통평가 02 에서는 감지 사진 1장 = 게시물 1개였지만, 이제는 객체 1개 = 이벤트 1개 = 게시물 1개.
대표 사진이 더 선명한 프레임으로 바뀌면 게시물 사진도 바꾼다.
"""
import os

from django.core.files.base import ContentFile
from django.utils import timezone

from blog.models import Post


def attach_blog_post(event, cover):
    cover.image.open('rb')
    content = cover.image.read()
    cover.image.close()
    name = os.path.basename(cover.image.name)
    zone = event.zone or '전체'
    dets = [{'label': d.get('label', event.label), 'confidence': d.get('confidence', event.confidence)}
            for d in cover.detections if d.get('track_id') == event.track_id] or \
           [{'label': event.label, 'confidence': round(event.confidence, 4)}]
    if event.post_id is None:
        post = Post(
            author=event.device.owner,
            title=f'[TrackGuard] {zone} {event.label} 침입 (track #{event.track_id})',
            text=(f'장치 {event.device.name} · 구역 {zone} · track #{event.track_id}\n'
                  f'시작 {timezone.localtime(event.started_at):%Y-%m-%d %H:%M:%S} · 이벤트 #{event.id}'),
            created_date=event.started_at,
            published_date=event.started_at,
            detections=dets,
            device=event.device.name,
            acknowledged=event.acknowledged,
        )
        post.image.save(name, ContentFile(content), save=False)
        post.save()
        type(event).objects.filter(pk=event.pk).update(post=post)
        event.post = post
    else:
        post = event.post
        post.image.save(name, ContentFile(content), save=False)
        post.thumbnail = None
        post.detections = dets
        post.save()
    return event.post
