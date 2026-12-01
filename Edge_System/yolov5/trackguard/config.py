"""장치 설정 (경비 모드 · ROI · 감시 대상 클래스 · 스케줄) - FinalTerm F2

설정의 원본은 서버의 Device.config(JSON) 이다. 앱에서 바꾸면 서버에 저장되고,
Edge 는 ConfigSync 가 주기적으로 조회(ETag)해 재시작 없이 반영한다.

예)
{
  "armed": true,
  "classes": ["person"],
  "min_conf": 0.4,
  "zones": [{"name": "현관", "points": [[0.1, 0.55], [0.9, 0.55], [0.95, 1.0], [0.05, 1.0]]}],
  "schedule": {"enabled": true, "days": [0, 1, 2, 3, 4], "start": "09:00", "end": "18:00"},
  "snapshot_requested_at": "2026-12-01T12:00:00+09:00"
}
"""

import copy
from dataclasses import dataclass, field
from datetime import datetime

from .geometry import foot_point, point_in_polygon

WHOLE_FRAME = "전체"

DEFAULT_CONFIG = {
    "armed": True,
    "classes": ["person"],
    "min_conf": 0.4,
    "zones": [],
    "schedule": {"enabled": False, "days": [0, 1, 2, 3, 4, 5, 6], "start": "00:00", "end": "23:59"},
    "snapshot_requested_at": None,
}


def _hm(text, default):
    try:
        h, m = str(text).split(":")
        h, m = int(h), int(m)
        if 0 <= h <= 24 and 0 <= m < 60:
            return h * 60 + m
    except (ValueError, AttributeError):
        pass
    return default


def in_schedule(schedule, now=None):
    """스케줄 시간대 안인가. 끝 시각이 시작보다 이르면 자정을 넘는 구간(예: 22:00~06:00)으로 본다."""
    if not schedule or not schedule.get("enabled"):
        return True
    now = now or datetime.now()
    days = schedule.get("days")
    start = _hm(schedule.get("start", "00:00"), 0)
    end = _hm(schedule.get("end", "23:59"), 24 * 60)
    minute = now.hour * 60 + now.minute
    weekday = now.weekday()  # 월=0 ... 일=6
    if start <= end:
        return (days is None or weekday in days) and start <= minute < end
    # 자정을 넘는 구간 : 22:00~24:00 은 오늘 요일, 00:00~06:00 은 전날 요일 기준
    if minute >= start:
        return days is None or weekday in days
    if minute < end:
        return days is None or (weekday - 1) % 7 in days
    return False


@dataclass
class Zone:
    name: str
    points: list  # 정규화 좌표 [[x, y], ...]

    def contains(self, x, y):
        return point_in_polygon(x, y, self.points)


@dataclass
class DeviceConfig:
    armed: bool = True
    classes: list = field(default_factory=lambda: ["person"])
    min_conf: float = 0.4
    zones: list = field(default_factory=list)  # [Zone]
    schedule: dict = field(default_factory=lambda: copy.deepcopy(DEFAULT_CONFIG["schedule"]))
    snapshot_requested_at: str = None
    version: str = "local"  # 서버 ETag (로그 표시용)

    @classmethod
    def from_dict(cls, data, version="local"):
        data = data or {}
        zones = []
        for i, z in enumerate(data.get("zones") or []):
            pts = [[float(p[0]), float(p[1])] for p in (z.get("points") or []) if len(p) == 2]
            if len(pts) >= 3:
                zones.append(Zone(name=str(z.get("name") or f"구역{i + 1}"), points=pts))
        classes = data.get("classes")
        return cls(
            armed=bool(data.get("armed", True)),
            classes=[str(c) for c in classes] if classes else [],
            min_conf=float(data.get("min_conf", DEFAULT_CONFIG["min_conf"]) or 0.0),
            zones=zones,
            schedule=dict(data.get("schedule") or DEFAULT_CONFIG["schedule"]),
            snapshot_requested_at=data.get("snapshot_requested_at"),
            version=version,
        )

    def to_dict(self):
        return {
            "armed": self.armed,
            "classes": list(self.classes),
            "min_conf": self.min_conf,
            "zones": [{"name": z.name, "points": z.points} for z in self.zones],
            "schedule": dict(self.schedule),
            "snapshot_requested_at": self.snapshot_requested_at,
        }

    # ---------------------------------------------------------------- 판정
    def is_armed(self, now=None):
        """경비 모드 ON 이고 스케줄 시간대 안일 때만 이벤트를 만든다"""
        return self.armed and in_schedule(self.schedule, now)

    def watches(self, label):
        """감시 대상 클래스인가 (빈 목록이면 80개 클래스 전체)"""
        return not self.classes or label in self.classes

    def zone_of(self, box, width, height):
        """박스 하단 중심점(발 위치)이 들어 있는 구역 이름. 구역이 없으면 화면 전체를 감시한다."""
        if not self.zones:
            return WHOLE_FRAME
        fx, fy = foot_point(box)
        x, y = fx / width, fy / height
        for z in self.zones:
            if z.contains(x, y):
                return z.name
        return None

    def summary(self):
        zones = ", ".join(z.name for z in self.zones) or WHOLE_FRAME
        sch = self.schedule
        sched = f"{sch.get('start')}~{sch.get('end')}" if sch.get("enabled") else "항상"
        return (
            f"armed={'ON' if self.armed else 'OFF'} schedule={sched} classes={self.classes or 'all'} "
            f"min_conf={self.min_conf} zones=[{zones}] version={self.version}"
        )
