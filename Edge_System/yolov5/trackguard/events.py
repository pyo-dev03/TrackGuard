"""이벤트 생명주기 ENTER → STAY → EXIT  - FinalTerm F1

'객체 1개 = 이벤트 1개'
  ENTER : 확정된 트랙이 감시 대상 클래스이고, 발 위치가 ROI 안에 enter_frames 프레임 연속 있으면 이벤트 생성
          → 서버에 이벤트 생성 + 첫 프레임(임시 대표 사진) 전송 → 서버가 푸시 발송
  STAY  : 같은 track ID 가 머무는 동안에는 새 이벤트를 만들지 않고, stay_interval 초마다 체류 시간만 갱신
          입장 직후 burst_interval 초 간격으로 연속 프레임 burst_count 장을 추가 전송
  EXIT  : 트랙이 사라지거나(추적기 max_age 초과) ROI 밖에 exit_sec 초 이상 머물면 종료
          → 종료 시각 · 체류 시간 기록, 신뢰도가 더 높은 프레임이 있었으면 대표 사진 교체

이벤트 전송은 sink 객체가 담당한다 (ServerSink: 서버 전송, MemorySink: 테스트/비교 실험).
"""

import uuid
from dataclasses import dataclass, field

from .config import DeviceConfig
from .geometry import normalize_box

ACTIVE, ENDED = "active", "ended"


@dataclass
class TrackEvent:
    uid: str
    track_id: int
    label: str
    zone: str
    started_at: float
    last_seen: float
    confidence: float
    status: str = ACTIVE
    ended_at: float = None
    end_reason: str = ""
    frames_sent: int = 0
    next_burst_at: float = 0.0
    last_stay_at: float = 0.0
    cover_conf: float = 0.0
    best_frame: object = None  # 대표 사진 후보 (numpy 이미지)
    best_conf: float = 0.0
    best_dets: list = field(default_factory=list)
    best_ts: float = 0.0

    @property
    def dwell(self):
        end = self.ended_at if self.ended_at is not None else self.last_seen
        return max(0.0, end - self.started_at)

    def to_dict(self):
        return {
            "uid": self.uid,
            "track_id": self.track_id,
            "label": self.label,
            "zone": self.zone,
            "started_at": self.started_at,
            "last_seen": self.last_seen,
            "ended_at": self.ended_at,
            "dwell_sec": round(self.dwell, 1),
            "status": self.status,
            "confidence": round(self.confidence, 4),
            "end_reason": self.end_reason,
        }


class _TrackState:
    __slots__ = ("in_streak", "out_since", "event")

    def __init__(self):
        self.in_streak = 0
        self.out_since = None
        self.event = None


class EventManager:
    def __init__(
        self,
        sink,
        config=None,
        enter_frames=2,
        exit_sec=2.0,
        stay_interval=10.0,
        burst_count=4,
        burst_interval=0.5,
        cover_margin=0.05,
    ):
        self.sink = sink
        self.config = config or DeviceConfig()
        self.enter_frames = max(1, int(enter_frames))
        self.exit_sec = float(exit_sec)
        self.stay_interval = float(stay_interval)
        self.burst_count = int(burst_count)
        self.burst_interval = float(burst_interval)
        self.cover_margin = float(cover_margin)
        self.states = {}  # track_id → _TrackState
        self.events = []  # 생성된 모든 이벤트 (통계용)
        self._armed = None

    @property
    def active_events(self):
        return [s.event for s in self.states.values() if s.event is not None]

    def set_config(self, config):
        self.config = config

    # ------------------------------------------------------------------
    def process(self, tracks, removed, frame, ts, now=None, frame_size=None):
        """한 프레임 처리.

        tracks  : 추적기의 확정 트랙 전체 (가려져서 예측 중인 트랙 포함)
        removed : 이번 프레임에 삭제된 트랙
        frame   : 원본 프레임 (BGR numpy, None 가능 - 테스트/비교 실험)
        ts      : 프레임 시각 (epoch 초)
        now     : 스케줄 판단용 datetime (기본: 현재 시각)
        frame_size : frame 이 없을 때 ROI 판정에 쓸 (width, height)
        """
        armed = self.config.is_armed(now)
        if armed != self._armed:
            self.sink.log(f"경비 모드 {'ON' if armed else 'OFF'}  ({self.config.summary()})")
            self._armed = armed
        if not armed:  # 경비 해제 → 진행 중 이벤트 종료, 새 이벤트 생성 안 함
            for tid in list(self.states):
                self._finish(tid, ts, "disarmed")
            self.states.clear()
            return []

        if frame is not None:
            fh, fw = frame.shape[:2]
        else:
            fw, fh = frame_size or (1, 1)
        frame_dets = None
        new_events = []

        for t in removed:  # 추적기가 지운 트랙 (가림 허용 시간 초과)
            self._finish(t.track_id, ts, "lost")
            self.states.pop(t.track_id, None)

        for t in tracks:
            st = self.states.setdefault(t.track_id, _TrackState())
            if not t.is_visible:  # 가려진 동안은 판단 보류 (같은 이벤트 유지)
                continue
            if not self.config.watches(t.label) or t.confidence < self.config.min_conf:
                st.in_streak = 0
                continue
            zone = self.config.zone_of(t.box, fw, fh)
            ev = st.event
            if zone is not None:
                st.in_streak += 1
                st.out_since = None
                if ev is None and st.in_streak >= self.enter_frames:
                    if frame_dets is None:
                        frame_dets = self._dets(tracks, fw, fh)
                    ev = self._enter(t, zone, frame, frame_dets, ts)
                    st.event = ev
                    new_events.append(ev)
                elif ev is not None:
                    if frame_dets is None:
                        frame_dets = self._dets(tracks, fw, fh)
                    self._stay(ev, t, frame, frame_dets, ts)
            else:
                st.in_streak = 0
                if ev is not None:
                    if st.out_since is None:
                        st.out_since = ts
                    elif ts - st.out_since >= self.exit_sec:  # 구역을 벗어남 → 이벤트 종료
                        ev.last_seen = st.out_since
                        self._finish(t.track_id, ts, "left_zone")

        alive = {t.track_id for t in tracks}
        for tid in list(self.states):
            if tid not in alive and self.states[tid].event is None:
                del self.states[tid]
        return new_events

    def close(self, ts):
        """프로그램 종료 시 진행 중 이벤트를 모두 종료"""
        for tid in list(self.states):
            self._finish(tid, ts, "shutdown")
        self.states.clear()

    # ------------------------------------------------------------------
    def _dets(self, tracks, w, h):
        """사진과 함께 보낼 박스 (감시 대상 클래스만, 0~1 정규화) - 앱 · 웹이 오버레이로 그린다"""
        return [
            {
                "track_id": t.track_id,
                "label": t.label,
                "confidence": round(float(t.confidence), 4),
                "box": normalize_box(t.box, w, h),
            }
            for t in tracks
            if t.is_visible and self.config.watches(t.label)
        ]

    def _enter(self, t, zone, frame, dets, ts):
        ev = TrackEvent(
            uid=uuid.uuid4().hex,
            track_id=t.track_id,
            label=t.label,
            zone=zone,
            started_at=ts,
            last_seen=ts,
            confidence=float(t.confidence),
            last_stay_at=ts,
            next_burst_at=ts + self.burst_interval,
            cover_conf=float(t.confidence),
            best_conf=float(t.confidence),
        )
        self.events.append(ev)
        self.sink.enter(ev)
        if frame is not None:
            self.sink.image(ev, frame, 0, True, dets, ts)
        ev.frames_sent = 1
        return ev

    def _stay(self, ev, t, frame, dets, ts):
        ev.last_seen = ts
        ev.confidence = max(ev.confidence, float(t.confidence))
        if frame is not None:
            if ev.frames_sent <= self.burst_count and ts >= ev.next_burst_at:  # 연속 프레임
                self.sink.image(ev, frame, ev.frames_sent, False, dets, ts)
                ev.frames_sent += 1
                ev.next_burst_at = ts + self.burst_interval
            elif t.confidence > ev.best_conf:  # 대표 사진 후보 (EXIT 때 교체)
                ev.best_conf = float(t.confidence)
                ev.best_frame = frame.copy()
                ev.best_dets = dets
                ev.best_ts = ts
        if ts - ev.last_stay_at >= self.stay_interval:
            ev.last_stay_at = ts
            self.sink.update(ev)

    def _finish(self, tid, ts, reason):
        st = self.states.get(tid)
        if st is None or st.event is None:
            return
        ev = st.event
        st.event = None
        ev.status = ENDED
        ev.ended_at = ev.last_seen
        ev.end_reason = reason
        if ev.best_frame is not None and ev.best_conf >= ev.cover_conf + self.cover_margin:
            self.sink.image(ev, ev.best_frame, ev.frames_sent, True, ev.best_dets, ev.best_ts)
            ev.frames_sent += 1
            ev.cover_conf = ev.best_conf
        ev.best_frame = None
        self.sink.exit(ev)


class MemorySink:
    """이벤트를 메모리에 기록 (단위 테스트 · 비교 실험 · 오프라인 실행)"""

    def __init__(self, verbose=False):
        self.calls = []
        self.verbose = verbose

    def enter(self, ev):
        self.calls.append(("enter", ev.uid, ev.to_dict()))
        self.log(f"ENTER  #{ev.track_id} {ev.label} @{ev.zone}")

    def update(self, ev):
        self.calls.append(("update", ev.uid, ev.to_dict()))

    def exit(self, ev):
        self.calls.append(("exit", ev.uid, ev.to_dict()))
        self.log(f"EXIT   #{ev.track_id} {ev.label} dwell={ev.dwell:.1f}s ({ev.end_reason})")

    def image(self, ev, frame, index, is_cover, dets, ts):
        self.calls.append(("image", ev.uid, {"index": index, "is_cover": is_cover, "ts": ts}))

    def log(self, msg):
        if self.verbose:
            print(f"[TrackGuard] {msg}", flush=True)

    def count(self, kind):
        return sum(1 for c in self.calls if c[0] == kind)
