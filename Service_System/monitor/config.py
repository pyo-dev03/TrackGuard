"""장치 설정(JSON) 기본값 · 검증 - Edge 의 trackguard/config.py 와 같은 구조

{
  "armed": true,                       경비 모드
  "classes": ["person"],               이벤트를 만들 클래스 (빈 목록 = MS COCO 80개 전체)
  "min_conf": 0.4,                     최소 신뢰도
  "zones": [{"name": "현관", "points": [[x, y], ...]}],   ROI 다각형 (0~1 정규화, 3~20개 꼭짓점)
  "schedule": {"enabled": false, "days": [0..6], "start": "09:00", "end": "18:00"},
  "snapshot_requested_at": null        앱의 '스냅샷 새로 고침' 요청 시각
}
"""
import re

COCO_CLASSES = [
    'person', 'bicycle', 'car', 'motorcycle', 'airplane', 'bus', 'train', 'truck', 'boat', 'traffic light',
    'fire hydrant', 'stop sign', 'parking meter', 'bench', 'bird', 'cat', 'dog', 'horse', 'sheep', 'cow',
    'elephant', 'bear', 'zebra', 'giraffe', 'backpack', 'umbrella', 'handbag', 'tie', 'suitcase', 'frisbee',
    'skis', 'snowboard', 'sports ball', 'kite', 'baseball bat', 'baseball glove', 'skateboard', 'surfboard',
    'tennis racket', 'bottle', 'wine glass', 'cup', 'fork', 'knife', 'spoon', 'bowl', 'banana', 'apple',
    'sandwich', 'orange', 'broccoli', 'carrot', 'hot dog', 'pizza', 'donut', 'cake', 'chair', 'couch',
    'potted plant', 'bed', 'dining table', 'toilet', 'tv', 'laptop', 'mouse', 'remote', 'keyboard', 'cell phone',
    'microwave', 'oven', 'toaster', 'sink', 'refrigerator', 'book', 'clock', 'vase', 'scissors', 'teddy bear',
    'hair drier', 'toothbrush',
]
MAX_ZONES = 8
MAX_POINTS = 20
_HM = re.compile(r'^([01]?\d|2[0-4]):([0-5]\d)$')


def default_config():
    return {
        'armed': True,
        'classes': ['person'],
        'min_conf': 0.4,
        'zones': [],
        'schedule': {'enabled': False, 'days': [0, 1, 2, 3, 4, 5, 6], 'start': '00:00', 'end': '23:59'},
        'snapshot_requested_at': None,
    }


class ConfigError(ValueError):
    def __init__(self, errors):
        super().__init__('; '.join(f'{k}: {v}' for k, v in errors.items()))
        self.errors = errors


def validate_config(data, base=None):
    """부분 갱신(PATCH)도 받도록 base 위에 덮어쓴 뒤 전체를 검증한 새 dict 를 돌려준다."""
    if not isinstance(data, dict):
        raise ConfigError({'config': 'JSON 객체여야 합니다.'})
    cfg = dict(base or default_config())
    cfg.update({k: v for k, v in data.items() if k in default_config()})
    errors = {}

    if not isinstance(cfg.get('armed'), bool):
        errors['armed'] = 'true/false 여야 합니다.'

    classes = cfg.get('classes')
    if not isinstance(classes, list) or not all(isinstance(c, str) for c in classes):
        errors['classes'] = '클래스 이름 목록이어야 합니다.'
    else:
        unknown = [c for c in classes if c not in COCO_CLASSES]
        if unknown:
            errors['classes'] = f'MS COCO 80개 클래스가 아닙니다: {", ".join(unknown)}'
        cfg['classes'] = list(dict.fromkeys(classes))

    try:
        cfg['min_conf'] = round(float(cfg.get('min_conf')), 3)
        if not 0.0 <= cfg['min_conf'] <= 1.0:
            raise ValueError
    except (TypeError, ValueError):
        errors['min_conf'] = '0~1 사이 숫자여야 합니다.'

    zones = cfg.get('zones')
    if not isinstance(zones, list) or len(zones) > MAX_ZONES:
        errors['zones'] = f'최대 {MAX_ZONES}개의 구역 목록이어야 합니다.'
    else:
        clean = []
        for i, z in enumerate(zones):
            pts = z.get('points') if isinstance(z, dict) else None
            name = str((z or {}).get('name') or f'구역{i + 1}').strip()[:30] if isinstance(z, dict) else ''
            ok = isinstance(pts, list) and 3 <= len(pts) <= MAX_POINTS and all(
                isinstance(p, (list, tuple)) and len(p) == 2 and all(isinstance(v, (int, float)) for v in p)
                and all(0.0 <= v <= 1.0 for v in p) for p in pts)
            if not ok or not name:
                errors['zones'] = f'{i + 1}번째 구역: 이름과 0~1 좌표 꼭짓점 3~{MAX_POINTS}개가 필요합니다.'
                break
            clean.append({'name': name, 'points': [[round(float(x), 4), round(float(y), 4)] for x, y in pts]})
        cfg['zones'] = clean

    sch = cfg.get('schedule')
    if not isinstance(sch, dict):
        errors['schedule'] = '객체여야 합니다.'
    else:
        days = sch.get('days', [0, 1, 2, 3, 4, 5, 6])
        if not isinstance(days, list) or not all(isinstance(d, int) and 0 <= d <= 6 for d in days):
            errors['schedule'] = 'days 는 0(월)~6(일) 목록이어야 합니다.'
        elif not all(_HM.match(str(sch.get(k, ''))) for k in ('start', 'end')):
            errors['schedule'] = 'start/end 는 HH:MM 이어야 합니다.'
        else:
            cfg['schedule'] = {'enabled': bool(sch.get('enabled')), 'days': sorted(set(days)),
                               'start': sch['start'], 'end': sch['end']}
    if errors:
        raise ConfigError(errors)
    return cfg
