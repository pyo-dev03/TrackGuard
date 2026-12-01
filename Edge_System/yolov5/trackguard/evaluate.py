"""기존 쿨다운 방식 vs TrackGuard 비교 (같은 입력, 같은 정답)

입력  : 프레임별 검출 목록 [(t, [det...])]  - YOLOv5 캐시(eval/compare_methods.py) 또는 합성 시나리오
정답  : 방문(visit) 목록 [{"gid", "start", "end"}] - 사람이 감시 구역에 들어와 나갈 때까지
지표
  - 게시 수      : 기존 방식은 게시물 수, TrackGuard 는 이벤트 수
  - 정상 게시    : 방문 1건과 짝지어진 게시 (방문당 최대 1개)
  - 중복 게시    : 이미 짝지어진 방문 구간 안에서 또 나온 게시
  - 누락         : 게시가 하나도 짝지어지지 않은 방문
  - 오탐         : 어느 방문 구간에도 속하지 않는 게시
  - ID 전환      : (합성 시나리오만) 같은 사람의 track ID 가 바뀐 횟수
"""

from collections import defaultdict

import numpy as np

from .config import DeviceConfig
from .events import EventManager, MemorySink
from .legacy import CooldownBaseline
from .tracker import Detection, MultiObjectTracker


def run_baseline(frames, watch=("person",), min_frames=3, off_frames=5, cooldown=10.0, min_conf=0.0):
    base = CooldownBaseline(["person"] + sorted({d["label"] for _, ds in frames for d in ds} - {"person"}),
                            watch=watch, min_conf=min_conf, min_frames=min_frames, off_frames=off_frames,
                            cooldown=cooldown)
    for t, dets in frames:
        base.add(dets, t)
    return [p["t"] for p in base.posts], base


def make_tracker(fps, max_age_sec=2.0, min_hits=3, **kw):
    return MultiObjectTracker(max_age=max(1, round(max_age_sec * fps)), min_hits=min_hits, **kw)


def run_trackguard(frames, fps, config=None, frame_size=(1280, 720), max_age_sec=2.0, min_hits=3,
                   use_features=True, tracker_kw=None, event_kw=None):
    tracker = make_tracker(fps, max_age_sec, min_hits, **(tracker_kw or {}))
    sink = MemorySink()
    em = EventManager(sink, config or DeviceConfig(classes=["person"], min_conf=0.0), **(event_kw or {}))
    gid_tracks = defaultdict(list)
    last_t = 0.0
    for t, dets in frames:
        objs = [
            Detection(tuple(d["box"]), float(d["confidence"]), d["label"],
                      np.asarray(d["feature"]) if use_features and d.get("feature") is not None else None)
            for d in dets
        ]
        visible = tracker.update(objs)
        by_box = {tuple(round(v, 3) for v in trk.box): trk.track_id for trk in visible}
        for d in dets:
            if d.get("gid"):
                tid = by_box.get(tuple(round(v, 3) for v in d["box"]))
                if tid is not None:
                    gid_tracks[d["gid"]].append(tid)
        em.process(tracker.confirmed, tracker.removed, None, t, frame_size=frame_size)
        last_t = t
    em.close(last_t)
    switches = {g: sum(1 for a, b in zip(ids, ids[1:]) if a != b) for g, ids in gid_tracks.items()}
    return em.events, switches


def match(times, visits, tol=1.0):
    """게시 시각 목록과 정답 방문을 짝짓는다. 한 게시가 여러 방문에 걸치면 아직 짝이 없는 방문 중 가장 최근에 시작한 방문"""
    matched = [False] * len(visits)
    ok = dup = false = 0
    for t in sorted(times):
        cands = [i for i, v in enumerate(visits) if v["start"] - tol <= t <= v["end"] + tol]
        if not cands:
            false += 1
            continue
        free = [i for i in cands if not matched[i]]
        if free:
            i = max(free, key=lambda k: visits[k]["start"])
            matched[i] = True
            ok += 1
        else:
            dup += 1
    return {
        "posts": len(times),
        "matched": ok,
        "duplicates": dup,
        "misses": matched.count(False),
        "false": false,
        "visits": len(visits),
    }


def compare(frames, visits, fps, config=None, frame_size=(1280, 720), baseline_kw=None, tg_kw=None):
    base_times, _ = run_baseline(frames, **(baseline_kw or {}))
    events, switches = run_trackguard(frames, fps, config=config, frame_size=frame_size, **(tg_kw or {}))
    return {
        "baseline": match(base_times, visits),
        "trackguard": match([e.started_at for e in events], visits),
        "baseline_times": base_times,
        "events": events,
        "id_switches": switches,
    }


def reduction(before, after):
    """감소율(%) - before 가 0 이면 None"""
    return None if before == 0 else round((before - after) * 100.0 / before, 1)
