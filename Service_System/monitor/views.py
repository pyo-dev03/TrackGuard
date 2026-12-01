"""TrackGuard 웹 화면 (Image Blog 확장) - 이벤트 관제 · 장치 관리

/events/            이벤트 목록 (진행 중 · 미확인 필터, 대표 사진, 체류 시간)
/events/<id>/       이벤트 상세 (대표 사진 + 연속 프레임, 검출 박스 오버레이, 확인 처리)
/devices/           장치 목록 · 등록(보안키 발급)
/devices/<id>/      장치 설정 (경비 모드, 대상 클래스, 스케줄, ROI) · 키 재발급 · 스냅샷 요청
"""
import json

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .config import COCO_CLASSES, ConfigError, validate_config
from .models import Device, Event


def _events_for(user):
    qs = Event.objects.select_related('device').prefetch_related('images')
    return qs if user.is_staff else qs.filter(device__owner=user)


def _devices_for(user):
    qs = Device.objects.annotate(event_count=Count('events', distinct=True),
                                 active_events=Count('events', filter=Q(events__status=Event.ACTIVE), distinct=True))
    return qs if user.is_staff else qs.filter(owner=user)


@login_required
def event_list(request):
    base = _events_for(request.user)
    qs = base
    status = request.GET.get('status', '')
    if status in (Event.ACTIVE, Event.ENDED):
        qs = qs.filter(status=status)
    if request.GET.get('unacked') == '1':
        qs = qs.filter(acknowledged=False)
    label = request.GET.get('label', '').strip()
    if label:
        qs = qs.filter(label=label)
    device = request.GET.get('device', '')
    if device.isdigit():
        qs = qs.filter(device_id=int(device))
    page = Paginator(qs.order_by('-id'), 20).get_page(request.GET.get('page'))
    today = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    summary = base.aggregate(active=Count('id', filter=Q(status=Event.ACTIVE)),
                             unacked=Count('id', filter=Q(acknowledged=False)),
                             today=Count('id', filter=Q(started_at__gte=today)), total=Count('id'))
    labels = base.values('label').annotate(n=Count('id')).order_by('-n')[:8]
    return render(request, 'monitor/event_list.html', {
        'page': page, 'summary': summary, 'labels': labels, 'devices': _devices_for(request.user),
        'status': status, 'unacked': request.GET.get('unacked') == '1', 'label': label, 'device': device,
    })


@login_required
def event_detail(request, pk):
    event = get_object_or_404(_events_for(request.user), pk=pk)
    images = list(event.images.all())
    return render(request, 'monitor/event_detail.html', {
        'event': event, 'images': images, 'cover': event.cover,
        'images_json': json.dumps([{'url': i.image.url, 'cover': i.is_cover, 'index': i.frame_index,
                                    'captured': timezone.localtime(i.captured_at).strftime('%H:%M:%S.%f')[:-3],
                                    'dets': i.detections} for i in images], ensure_ascii=False),
    })


@login_required
@require_POST
def event_ack(request, pk):
    event = get_object_or_404(_events_for(request.user), pk=pk)
    event.set_ack(request.POST.get('value', '1') == '1', request.user)
    return redirect('event_detail', pk=pk)


@login_required
def device_list(request):
    new_key = None
    error = ''
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()[:64]
        if not name:
            error = '장치 이름을 입력하세요.'
        elif Device.objects.filter(owner=request.user, name=name).exists():
            error = '같은 이름의 장치가 이미 있습니다.'
        else:
            device = Device(owner=request.user, name=name)
            new_key = (device, device.issue_key())
            device.save()
    return render(request, 'monitor/device_list.html', {
        'devices': _devices_for(request.user), 'new_key': new_key, 'error': error,
    })


def _own_device(request, pk):
    device = get_object_or_404(_devices_for(request.user), pk=pk)
    if device.owner_id != request.user.id and not request.user.is_staff:
        raise Http404
    return device


@login_required
def device_detail(request, pk):
    device = _own_device(request, pk)
    errors, new_key = {}, None
    if request.method == 'POST':
        action = request.POST.get('action', 'save')
        if action == 'rotate':
            new_key = device.issue_key()
            device.save(update_fields=['key_prefix', 'key_hash', 'revoked'])
        elif action == 'snapshot':
            device.config = {**device.config, 'snapshot_requested_at': timezone.now().isoformat()}
            device.save(update_fields=['config'])
            return redirect('device_detail', pk=pk)
        else:
            p = request.POST
            try:
                zones = json.loads(p.get('zones') or '[]')
            except ValueError:
                zones = None
            data = {
                'armed': p.get('armed') == 'on',
                'classes': [c.strip() for c in p.get('classes', '').split(',') if c.strip()],
                'min_conf': p.get('min_conf', '0.4'),
                'zones': zones,
                'schedule': {'enabled': p.get('schedule_enabled') == 'on',
                             'days': [int(d) for d in p.getlist('days') if d.isdigit()],
                             'start': p.get('start', '00:00'), 'end': p.get('end', '23:59')},
            }
            try:
                device.config = validate_config(data, device.config)
                device.config_updated_at = timezone.now()
                device.save(update_fields=['config', 'config_updated_at'])
                return redirect('device_detail', pk=pk)
            except ConfigError as exc:
                errors = exc.errors
    cfg = device.config
    return render(request, 'monitor/device_detail.html', {
        'device': device, 'cfg': cfg, 'errors': errors, 'new_key': new_key,
        'zones_json': json.dumps(cfg.get('zones', []), ensure_ascii=False),
        'classes_text': ', '.join(cfg.get('classes', [])),
        'coco': COCO_CLASSES,
        'days': [(i, d, i in cfg.get('schedule', {}).get('days', [])) for i, d in enumerate('월화수목금토일')],
        'recent': device.events.order_by('-id')[:8],
    })
