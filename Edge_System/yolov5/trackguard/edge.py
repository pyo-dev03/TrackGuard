"""TrackGuard Edge 진입점 - detect.py 에서 프레임마다 process() 를 호출한다.

    tg = TrackGuard(host=..., device_key=..., fps=30)
    for frame, detections in ...:
        view = tg.process(frame, detections, ts)   # detections: [{'label','confidence','box'}]
    tg.close()

host · device_key 가 없으면 오프라인 모드: 이벤트를 콘솔과 runs/trackguard/events.jsonl 에 기록하고
사진은 runs/trackguard/images/ 에 저장한다 (서버 없이 로직 확인 · 데모용).
"""

import json
import pathlib
import time
from datetime import datetime

from .client import Outbox, ServerClient, iso
from .config import DeviceConfig
from .events import EventManager
from .sync import ConfigSync
from .tracker import Detection, MultiObjectTracker, color_feature


def encode_jpeg(frame, max_width=960, quality=85):
    import cv2

    h, w = frame.shape[:2]
    if w > max_width:
        frame = cv2.resize(frame, (max_width, int(h * max_width / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise ValueError("jpeg encode failed")
    return buf.tobytes()


class ServerSink:
    """이벤트를 Outbox 를 거쳐 서버로 보낸다"""

    def __init__(self, outbox, log, max_width=960, quality=85):
        self.outbox = outbox
        self._log = log
        self.max_width, self.quality = max_width, quality

    def log(self, msg):
        self._log(msg)

    def enter(self, ev):
        self._log(f"ENTER  track #{ev.track_id} {ev.label} @{ev.zone} conf={ev.confidence:.2f}")
        self.outbox.put("create", {
            "uid": ev.uid, "track_id": ev.track_id, "label": ev.label, "zone": ev.zone,
            "confidence": round(ev.confidence, 4), "started_at": iso(ev.started_at),
            "last_seen": iso(ev.last_seen), "status": "active",
        })

    def update(self, ev):
        self._log(f"STAY   track #{ev.track_id} dwell={ev.dwell:.0f}s")
        self.outbox.put("update", {"uid": ev.uid, "last_seen": iso(ev.last_seen), "dwell_sec": round(ev.dwell, 1),
                                   "confidence": round(ev.confidence, 4)})

    def exit(self, ev):
        self._log(f"EXIT   track #{ev.track_id} dwell={ev.dwell:.1f}s ({ev.end_reason})")
        self.outbox.put("update", {
            "uid": ev.uid, "status": "ended", "last_seen": iso(ev.last_seen), "ended_at": iso(ev.ended_at),
            "dwell_sec": round(ev.dwell, 1), "end_reason": ev.end_reason, "confidence": round(ev.confidence, 4),
        })

    def image(self, ev, frame, index, is_cover, dets, ts):
        jpeg = encode_jpeg(frame, self.max_width, self.quality)
        self.outbox.put("image", {
            "uid": ev.uid, "frame_index": index, "is_cover": is_cover, "captured_at": iso(ts),
            "detections": dets,
        }, jpeg)


class LocalSink:
    """오프라인 모드 : 파일로 기록"""

    def __init__(self, folder, log):
        self.dir = pathlib.Path(folder)
        (self.dir / "images").mkdir(parents=True, exist_ok=True)
        self.jsonl = self.dir / "events.jsonl"
        self._log = log

    def log(self, msg):
        self._log(msg)

    def _write(self, kind, ev, extra=None):
        rec = {"kind": kind, **ev.to_dict(), **(extra or {})}
        with open(self.jsonl, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def enter(self, ev):
        self._log(f"ENTER  track #{ev.track_id} {ev.label} @{ev.zone} conf={ev.confidence:.2f}")
        self._write("enter", ev)

    def update(self, ev):
        self._write("update", ev)

    def exit(self, ev):
        self._log(f"EXIT   track #{ev.track_id} dwell={ev.dwell:.1f}s ({ev.end_reason})")
        self._write("exit", ev)

    def image(self, ev, frame, index, is_cover, dets, ts):
        path = self.dir / "images" / f"{ev.uid[:8]}_{index}{'_cover' if is_cover else ''}.jpg"
        path.write_bytes(encode_jpeg(frame))


class TrackGuard:
    def __init__(
        self,
        host=None,
        device_key=None,
        config=None,
        remote_config=True,
        outbox="outbox",
        local_dir="runs/trackguard",
        fps=30.0,
        max_age_sec=2.0,
        min_hits=3,
        appearance=True,
        enter_frames=2,
        exit_sec=2.0,
        stay_interval=10.0,
        burst_count=4,
        burst_interval=0.5,
        poll_sec=5.0,
        snapshot_interval=300.0,
        verbose=True,
    ):
        self.verbose = verbose
        self.appearance = appearance
        fps = float(fps or 30.0)
        self.tracker = MultiObjectTracker(max_age=max(1, round(max_age_sec * fps)), min_hits=min_hits)
        self.online = bool(host and device_key)
        self.outbox = self.sync = None
        cfg = config or DeviceConfig()
        if self.online:
            self.client = ServerClient(host, device_key, log=self.log)
            self.outbox = Outbox(self.client, outbox, log=self.log)
            sink = ServerSink(self.outbox, self.log)
            if remote_config:
                self.sync = ConfigSync(self.client, self._apply_config, pathlib.Path(outbox) / "config.json",
                                       poll_sec=poll_sec, snapshot_interval=snapshot_interval, log=self.log)
                cached = self.sync.load_cached()
                if cached is not None:
                    cfg = cached
                    self.log("직전 원격 설정으로 시작 (서버 설정 수신 시 갱신)")
        else:
            sink = LocalSink(local_dir, self.log)
            self.log(f"오프라인 모드 : 이벤트를 {local_dir}/events.jsonl 에 기록")
        self.events = EventManager(sink, cfg, enter_frames=enter_frames, exit_sec=exit_sec,
                                   stay_interval=stay_interval, burst_count=burst_count, burst_interval=burst_interval)
        self.log(f"mode={'server ' + host if self.online else 'offline'}  max_age={self.tracker.max_age}f "
                 f"min_hits={min_hits}  {cfg.summary()}")
        if self.sync:
            self.sync.start()
        self.last_ts = time.time()
        self.frames = 0

    def log(self, msg):
        if self.verbose:
            print(f"[TrackGuard {datetime.now():%H:%M:%S}] {msg}", flush=True)

    def _apply_config(self, cfg):
        self.events.set_config(cfg)
        self.log(f"원격 설정 적용 : {cfg.summary()}")

    @property
    def config(self):
        return self.events.config

    def process(self, frame, detections, ts=None, now=None):
        """frame : 박스를 그리지 않은 원본 BGR 프레임, detections : [{'label','confidence','box'}]
        반환 : ROI · track ID 를 그린 화면 표시용 프레임"""
        ts = time.time() if ts is None else ts
        self.last_ts = ts
        self.frames += 1
        objs = []
        for d in detections:
            feat = color_feature(frame, d["box"]) if self.appearance else None
            objs.append(Detection(tuple(float(v) for v in d["box"]), float(d["confidence"]), d["label"], feat))
        self.tracker.update(objs)
        self.events.process(self.tracker.confirmed, self.tracker.removed, frame, ts, now=now)
        if self.sync is not None and self.sync.need_snapshot:
            self.sync.offer_snapshot(encode_jpeg(frame, 1280, 85), ts)
        from .draw import draw_overlay

        return draw_overlay(frame.copy(), self.tracker.confirmed, self.config, self.events.active_events)

    def close(self):
        self.events.close(self.last_ts)
        if self.sync:
            self.sync.stop()
        if self.outbox:
            self.outbox.close()
        n = len(self.events.events)
        self.log(f"summary frames={self.frames} events={n} tracks_created={self.tracker._next_id - 1}")


def load_roi_file(path):
    """--roi zones.json : [{"name": "현관", "points": [[x,y],...]}] 또는 {"zones": [...]}"""
    data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    return data.get("zones", []) if isinstance(data, dict) else data

