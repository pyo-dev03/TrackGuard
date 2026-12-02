"""TrackGuard Edge 단위 테스트 (YOLOv5 · torch 없이 실행)

    cd Edge_System/yolov5 && python -m pytest tests/test_trackguard.py -q

교수님 피드백 반영 : '가림 · 교차 상황에서 ID 가 유지되는지' 를 합성 시나리오(trackguard/scenarios.py)로
여러 난수 시드에서 반복 확인하고, 같은 입력으로 기존 쿨다운 방식과 중복 · 누락을 비교한다.
"""

import os
import sys
from datetime import datetime

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from trackguard import evaluate, scenarios  # noqa: E402
from trackguard.config import DeviceConfig, Zone, in_schedule  # noqa: E402
from trackguard.events import EventManager, MemorySink  # noqa: E402
from trackguard.geometry import foot_point, iou, point_in_polygon  # noqa: E402
from trackguard.tracker import Detection, MultiObjectTracker, appearance_distance  # noqa: E402

SEEDS = range(5)


def cfg_for(sc):
    return DeviceConfig(classes=["person"], min_conf=0.0,
                        zones=[Zone(f"Z{i + 1}", z) for i, z in enumerate(sc.zones or [])])


def run(sid, seed=0, features=True, **kw):
    sc = scenarios.get(sid)
    return sc, evaluate.compare(sc.frames(seed=seed, features=features), sc.visits, scenarios.FPS,
                                config=cfg_for(sc), tg_kw={"use_features": features, **kw})


# ---------------------------------------------------------------- 기하
def test_iou_and_polygon():
    assert iou((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0
    assert iou((0, 0, 10, 10), (20, 20, 30, 30)) == 0.0
    assert iou((0, 0, 10, 10), (5, 0, 15, 10)) == pytest.approx(1 / 3)
    square = [[0, 0], [1, 0], [1, 1], [0, 1]]
    assert point_in_polygon(0.5, 0.5, square)
    assert not point_in_polygon(1.5, 0.5, square)
    concave = [[0, 0], [1, 0], [1, 1], [0.5, 0.4], [0, 1]]  # 오목 다각형 (위쪽이 파임)
    assert not point_in_polygon(0.5, 0.8, concave)
    assert point_in_polygon(0.5, 0.2, concave)
    assert foot_point((10, 20, 30, 100)) == (20.0, 100.0)


def test_zone_uses_foot_point():
    cfg = DeviceConfig(zones=[Zone("현관", scenarios.BOTTOM_HALF)])
    # 박스 중심은 위쪽(ROI 밖)이지만 발은 ROI 안 → 침입
    assert cfg.zone_of((600, 100, 680, 400), 1280, 720) == "현관"
    assert cfg.zone_of((600, 50, 680, 300), 1280, 720) is None
    assert DeviceConfig().zone_of((0, 0, 1, 1), 1280, 720) == "전체"


# ---------------------------------------------------------------- 추적기
@pytest.mark.parametrize("features", [True, False])
@pytest.mark.parametrize("sid", ["S3", "S3c"])
def test_crossing_keeps_ids(sid, features):
    """교차 : 여러 시드에서 ID 전환 0회, 이벤트 2개 (외형 특징이 없어도 등속 예측 + 2단계 매칭으로 유지)"""
    for seed in SEEDS:
        _, r = run(sid, seed, features)
        assert sum(r["id_switches"].values()) == 0, (sid, seed, r["id_switches"])
        assert r["trackguard"]["matched"] == 2 and r["trackguard"]["duplicates"] == 0


@pytest.mark.parametrize("features", [True, False])
def test_occlusion_within_max_age_keeps_id(features):
    for seed in SEEDS:
        _, r = run("S4", seed, features)
        assert r["id_switches"] == {"A": 0}
        assert r["trackguard"]["posts"] == 1


def test_long_occlusion_is_known_limit_and_tunable():
    """max_age(2초)보다 긴 4초 가림은 새 ID 로 분리된다 → max_age_sec 를 늘리면 유지"""
    _, r = run("S4b")
    assert r["trackguard"]["posts"] == 2
    _, r = run("S4b", max_age_sec=5.0)
    assert r["trackguard"]["posts"] == 1 and r["id_switches"] == {"A": 0}


def test_flicker_never_confirms():
    sc = scenarios.get("S6")
    trk = MultiObjectTracker(max_age=30, min_hits=3)
    for _, dets in sc.frames(seed=3):
        trk.update([Detection(d["box"], d["confidence"], d["label"], None) for d in dets])
        assert not trk.confirmed


def test_class_aware_matching():
    trk = MultiObjectTracker(min_hits=1)
    trk.update([Detection((0, 0, 100, 200), 0.9, "person")])
    out = trk.update([Detection((2, 0, 102, 200), 0.9, "dog")])
    assert {t.label for t in trk.tracks} == {"person", "dog"}
    assert out[0].track_id == 2


def test_low_confidence_box_does_not_steer_prediction():
    """렌즈를 손으로 덮을 때의 낮은 신뢰도 반쪽 박스(my_run 43.9초)가 속도 · 외형을 바꾸지 않아야
    가린 동안 예측이 화면 밖으로 나가지 않고, 가림이 끝난 뒤 같은 ID 로 이어진다"""
    feat = np.array([0.5, 0.5, 0, 0])
    trk = MultiObjectTracker(max_age=30, min_hits=1)
    for _ in range(5):
        trk.update([Detection((100, 20, 500, 700), 0.9, "person", feat)])
    trk.update([Detection((100, 450, 500, 700), 0.3, "person", np.array([0.3, 0.3, 0.2, 0.2]))])  # 손 아래 반쪽
    t = trk.tracks[0]
    assert t.velocity == pytest.approx((0, 0), abs=1e-6)
    assert appearance_distance(t.feature, feat) == pytest.approx(0, abs=1e-6)
    for _ in range(20):  # 가림
        trk.update([])
    out = trk.update([Detection((105, 20, 505, 700), 0.8, "person", feat)])
    assert [o.track_id for o in out] == [1]


def test_appearance_distance():
    a = np.array([0.5, 0.5, 0, 0])
    assert appearance_distance(a, a) == pytest.approx(0, abs=1e-6)
    assert appearance_distance(a, np.array([0, 0, 0.5, 0.5])) == pytest.approx(1.0)
    assert appearance_distance(a, None) is None


# ---------------------------------------------------------------- 이벤트 + 비교
def test_long_stay_one_event_vs_baseline_duplicates():
    """S1 : 기존 방식은 가려졌다 보일 때마다(쿨다운 이후) 재게시 → 중복 4건, TrackGuard 는 1건"""
    _, r = run("S1")
    assert r["baseline"]["duplicates"] >= 3
    assert r["trackguard"] == {**r["trackguard"], "posts": 1, "duplicates": 0, "misses": 0}
    ev = r["events"][0]
    assert ev.dwell > 65  # 체류 시간이 한 이벤트로 이어짐


def test_second_person_during_cooldown():
    """S2 : 기존 방식은 두 번째 사람을 누락, TrackGuard 는 새 track ID = 새 이벤트"""
    _, r = run("S2")
    assert r["baseline"]["misses"] == 1
    assert r["trackguard"]["misses"] == 0 and r["trackguard"]["posts"] == 2


def test_reentry_is_new_event():
    _, r = run("S5")
    assert r["trackguard"]["matched"] == 2 and r["trackguard"]["duplicates"] == 0


def test_roi_ignores_passerby_and_boundary_jitter():
    _, r = run("S7")
    assert r["baseline"]["false"] == 1  # 화면 전체 감시 → 통행인도 게시
    assert r["trackguard"] == {**r["trackguard"], "posts": 1, "false": 0}
    _, r = run("S8")
    assert r["trackguard"]["posts"] == 1  # 경계 배회 : exit_sec 히스테리시스


def _box_track(trk, x):
    trk.update([Detection((x, 300, x + 100, 600), 0.8, "person")])
    return trk.confirmed


def test_event_lifecycle_burst_stay_cover_and_exit():
    sink = MemorySink()
    em = EventManager(sink, DeviceConfig(classes=["person"], min_conf=0.0), enter_frames=1, stay_interval=2.0,
                      burst_count=2, burst_interval=0.5)
    trk = MultiObjectTracker(max_age=3, min_hits=1)
    frame = np.zeros((720, 1280, 3), np.uint8)
    conf = [0.6] * 20 + [0.95] + [0.6] * 9  # 21번째 프레임이 가장 선명
    for k, c in enumerate(conf):
        trk.update([Detection((500 + k, 300, 600 + k, 600), c, "person")])
        em.process(trk.confirmed, trk.removed, frame, k * 0.2)
    for k in range(5):  # 사라짐 → max_age 후 EXIT
        trk.update([])
        em.process(trk.confirmed, trk.removed, frame, 6 + k * 0.2)
    kinds = [c[0] for c in sink.calls]
    assert kinds[0] == "enter" and kinds[-1] == "exit"
    assert sink.count("enter") == 1 and sink.count("exit") == 1
    assert sink.count("update") == 2  # 2초마다 체류 갱신 (5.8초 체류)
    imgs = [c[2] for c in sink.calls if c[0] == "image"]
    assert [i["index"] for i in imgs] == [0, 1, 2, 3]  # 대표 1 + 연속 2 + 교체된 대표 1
    assert imgs[0]["is_cover"] and imgs[-1]["is_cover"] and not imgs[1]["is_cover"]
    exit_rec = [c[2] for c in sink.calls if c[0] == "exit"][0]
    assert exit_rec["end_reason"] == "lost" and exit_rec["dwell_sec"] == pytest.approx(5.8)


def test_disarm_closes_events_and_blocks_new():
    sink = MemorySink()
    cfg = DeviceConfig(classes=["person"], min_conf=0.0)
    em = EventManager(sink, cfg, enter_frames=1)
    trk = MultiObjectTracker(min_hits=1)
    for k in range(3):
        trk.update([Detection((500, 300, 600, 600), 0.9, "person")])
        em.process(trk.confirmed, trk.removed, None, k, frame_size=(1280, 720))
    em.set_config(DeviceConfig(armed=False))
    for k in range(3, 6):
        trk.update([Detection((500, 300, 600, 600), 0.9, "person")])
        em.process(trk.confirmed, trk.removed, None, k, frame_size=(1280, 720))
    assert sink.count("enter") == 1 and sink.count("exit") == 1
    assert [c for c in sink.calls if c[0] == "exit"][0][2]["end_reason"] == "disarmed"


def test_target_class_and_min_conf_from_config():
    sink = MemorySink()
    em = EventManager(sink, DeviceConfig(classes=["car"], min_conf=0.5), enter_frames=1)
    trk = MultiObjectTracker(min_hits=1)
    for k in range(5):
        trk.update([Detection((0, 0, 100, 200), 0.9, "person"), Detection((300, 0, 500, 200), 0.45, "car")])
        em.process(trk.confirmed, trk.removed, None, k, frame_size=(1280, 720))
    assert sink.count("enter") == 0


def test_schedule_including_overnight():
    sch = {"enabled": True, "days": [0, 1, 2, 3, 4], "start": "09:00", "end": "18:00"}
    assert in_schedule(sch, datetime(2026, 12, 1, 10, 0))  # 화 10시
    assert not in_schedule(sch, datetime(2026, 12, 1, 19, 0))
    assert not in_schedule(sch, datetime(2026, 12, 6, 10, 0))  # 토
    night = {"enabled": True, "days": [4], "start": "22:00", "end": "06:00"}  # 금요일 밤
    assert in_schedule(night, datetime(2026, 12, 4, 23, 0))  # 금 23시
    assert in_schedule(night, datetime(2026, 12, 5, 5, 0))  # 토 05시 (금요일 밤의 연장)
    assert not in_schedule(night, datetime(2026, 12, 5, 23, 0))
    assert in_schedule({"enabled": False}, datetime(2026, 12, 5, 3, 0))


def test_config_from_dict_validates_zones():
    cfg = DeviceConfig.from_dict({"zones": [{"name": "a", "points": [[0, 0], [1, 0]]},
                                            {"points": [[0, 0], [1, 0], [1, 1]]}], "classes": []})
    assert len(cfg.zones) == 1 and cfg.zones[0].name == "구역2"
    assert cfg.watches("anything")  # 빈 목록 = 80개 클래스 전체


def test_match_counts():
    visits = [{"start": 0, "end": 10}, {"start": 5, "end": 20}]
    m = evaluate.match([1, 2, 6, 30], visits)
    assert m == {"posts": 4, "matched": 2, "duplicates": 1, "misses": 0, "false": 1, "visits": 2}
