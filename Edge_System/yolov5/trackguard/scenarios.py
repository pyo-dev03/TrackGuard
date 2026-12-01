"""합성 테스트 시나리오 - 교수님 피드백 "가림·교차 상황에서 ID 가 유지되는지 확인하는 테스트 시나리오"

실제 영상 시나리오(docs/test_scenarios.md 의 S1~S8)를 같은 이름으로 박스 궤적으로 재현한다.
YOLOv5 를 돌리지 않고도 추적기 · ROI · 이벤트 로직을 반복 검증할 수 있고(pytest),
기존 쿨다운 방식과 같은 입력으로 결과를 비교할 수 있다(eval/run_scenarios.py).

각 검출에는 정답 인물 ID(gid)가 들어 있어 ID 전환(ID switch) 횟수를 셀 수 있다.
"""

import math
import random
from dataclasses import dataclass, field

import numpy as np

W, H = 1280, 720
FPS = 15
BOTTOM_HALF = [[0.0, 0.5], [1.0, 0.5], [1.0, 1.0], [0.0, 1.0]]


@dataclass
class Person:
    gid: str
    keys: list  # [(t초, x정규화, 발y정규화)]  - 첫 키 ~ 마지막 키 사이에만 존재
    hidden: list = field(default_factory=list)  # [(t0, t1)] 검출되지 않는 구간 (가림)
    color_bin: int = 0  # 외형 특징 (옷 색) 히스토그램 위치
    size: tuple = (110, 300)
    wobble: tuple = None  # (진폭 y정규화, 주기 초) 경계 배회용

    def pos(self, t):
        if t < self.keys[0][0] or t > self.keys[-1][0]:
            return None
        for (t0, x0, y0), (t1, x1, y1) in zip(self.keys, self.keys[1:]):
            if t0 <= t <= t1:
                a = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
                x, y = x0 + (x1 - x0) * a, y0 + (y1 - y0) * a
                break
        else:
            x, y = self.keys[-1][1], self.keys[-1][2]
        if self.wobble:
            y += self.wobble[0] * math.sin(2 * math.pi * t / self.wobble[1])
        return x, y

    def visible(self, t):
        return self.pos(t) is not None and not any(a <= t < b for a, b in self.hidden)


@dataclass
class Scenario:
    sid: str
    title: str
    duration: float
    persons: list
    visits: list  # 정답 방문 [{"gid", "start", "end"}] (ROI 안에 들어온 구간)
    zones: list = None  # 정규화 다각형 목록 (없으면 화면 전체)
    false_hits: int = 0  # 한 프레임짜리 오검출 수
    note: str = ""

    def frames(self, seed=0, features=True, fps=FPS):
        """[(t, [det...])]  det = {label, confidence, box, feature, gid}"""
        rng = random.Random(seed)
        nprng = np.random.default_rng(seed)
        n = int(self.duration * fps)
        false_frames = set(rng.sample(range(n), self.false_hits)) if self.false_hits else set()
        out = []
        for k in range(n):
            t = k / fps
            dets = []
            for p in self.persons:
                if not p.visible(t):
                    continue
                x, y = p.pos(t)
                fx, fy = x * W + rng.gauss(0, 3), y * H + rng.gauss(0, 3)
                bw, bh = p.size[0] * rng.uniform(0.96, 1.04), p.size[1] * rng.uniform(0.96, 1.04)
                box = (fx - bw / 2, fy - bh, fx + bw / 2, fy)
                dets.append(
                    {
                        "label": "person",
                        "confidence": min(0.98, max(0.3, rng.gauss(0.82, 0.06))),
                        "box": box,
                        "feature": _feature(p.color_bin, nprng) if features else None,
                        "gid": p.gid,
                    }
                )
            if k in false_frames:
                x, y = rng.uniform(0.1, 0.9) * W, rng.uniform(0.6, 0.95) * H
                dets.append(
                    {
                        "label": "person",
                        "confidence": rng.uniform(0.45, 0.6),
                        "box": (x - 50, y - 140, x + 50, y),
                        "feature": _feature(rng.randrange(64), nprng) if features else None,
                        "gid": None,
                    }
                )
            out.append((t, dets))
        return out


def _feature(bin_idx, nprng, bins=64):
    f = nprng.uniform(0, 0.02, bins)
    f[bin_idx % bins] += 0.6
    f[(bin_idx + 1) % bins] += 0.2
    return f / f.sum()


def all_scenarios():
    s = []
    # S1 장시간 체류 + 주기적 가림(뒤돌기·부분 가림) : 공통평가02 에서 관찰한 중복 게시 상황
    dropouts = [(t, t + 0.8) for t in range(10, 70, 12)]
    s.append(
        Scenario(
            "S1",
            "장시간 체류 중 잠깐씩 가려짐",
            75,
            [Person("A", [(2, 0.05, 0.85), (5, 0.45, 0.85), (70, 0.5, 0.85), (73, 0.98, 0.85)], dropouts, 3)],
            [{"gid": "A", "start": 2, "end": 73}],
            note="12초마다 0.8초 가려짐 → 쿨다운(10초)이 끝날 때마다 재게시되는지",
        )
    )
    # S2 쿨다운 중 두 번째 사람 입장
    s.append(
        Scenario(
            "S2",
            "첫 사람이 머무는 중 두 번째 사람 입장",
            45,
            [
                Person("A", [(2, 0.02, 0.8), (4, 0.25, 0.8), (40, 0.25, 0.8)], color_bin=3),
                Person("B", [(6, 0.98, 0.9), (9, 0.7, 0.9), (25, 0.72, 0.9), (28, 0.98, 0.9)], color_bin=40),
            ],
            [{"gid": "A", "start": 2, "end": 40}, {"gid": "B", "start": 6, "end": 28}],
            note="같은 클래스(person)라 기존 방식은 B 를 새 출현으로 보지 못함",
        )
    )
    # S3 교차 : 같은 선 위에서 마주 걸어와 엇갈림, 교차 순간 뒤쪽 사람이 1.6초 가려짐
    s.append(
        Scenario(
            "S3",
            "두 사람 교차 (뒤쪽 사람 1.6초 가림)",
            15,
            [
                Person("A", [(1, 0.05, 0.85), (13, 0.95, 0.85)], color_bin=3),
                Person("B", [(1, 0.95, 0.85), (13, 0.05, 0.85)], hidden=[(6.2, 7.8)], color_bin=40),
            ],
            [{"gid": "A", "start": 1, "end": 13}, {"gid": "B", "start": 1, "end": 13}],
            note="교차 후에도 A, B 의 track ID 가 바뀌지 않아야 함",
        )
    )
    # S3c 마주친 뒤 서로 되돌아감 : 등속 예측이 틀리는 경우
    s.append(
        Scenario(
            "S3c",
            "마주친 뒤 되돌아감 (예측과 반대 방향)",
            16,
            [
                Person("A", [(1, 0.05, 0.85), (7, 0.47, 0.85), (14, 0.05, 0.85)], color_bin=3),
                Person("B", [(1, 0.95, 0.85), (7, 0.53, 0.85), (14, 0.95, 0.85)], hidden=[(6.3, 7.7)], color_bin=40),
            ],
            [{"gid": "A", "start": 1, "end": 14}, {"gid": "B", "start": 1, "end": 14}],
            note="보이던 트랙을 먼저 매칭하는 2단계 매칭으로 ID 유지",
        )
    )
    # S4 기둥 뒤 가림 1.6초
    s.append(
        Scenario(
            "S4",
            "기둥 뒤로 1.6초 가려짐",
            17,
            [Person("A", [(1, 0.05, 0.85), (15, 0.95, 0.85)], hidden=[(6.0, 7.6)], color_bin=10)],
            [{"gid": "A", "start": 1, "end": 15}],
            note="가림 허용 시간(max_age 2초) 안이면 같은 ID 로 복귀",
        )
    )
    # S4b 긴 가림 4초 (한계 확인용)
    s.append(
        Scenario(
            "S4b",
            "기둥 뒤로 4초 가려짐 (한계)",
            20,
            [Person("A", [(1, 0.05, 0.85), (18, 0.95, 0.85)], hidden=[(6.0, 10.0)], color_bin=10)],
            [{"gid": "A", "start": 1, "end": 18}],
            note="max_age 보다 긴 가림 → 새 ID 로 분리될 수 있음 (--max-age 로 조정)",
        )
    )
    # S5 퇴장 후 재진입 (다른 방문으로 기록되어야 함)
    s.append(
        Scenario(
            "S5",
            "퇴장 후 20초 뒤 재진입",
            50,
            [
                Person("A", [(1, 0.05, 0.85), (4, 0.4, 0.85), (13, 0.4, 0.85), (15, 0.98, 0.85)], color_bin=10),
                Person("A2", [(35, 0.98, 0.85), (38, 0.5, 0.85), (46, 0.5, 0.85), (48, 0.02, 0.85)], color_bin=10),
            ],
            [{"gid": "A", "start": 1, "end": 15}, {"gid": "A2", "start": 35, "end": 48}],
            note="같은 사람이라도 나갔다 들어오면 새 방문",
        )
    )
    # S6 한 프레임짜리 오검출(깜빡임)만 있음
    s.append(Scenario("S6", "한 프레임 오검출 20회", 30, [], [], false_hits=20, note="이벤트 0 이어야 함"))
    # S7 ROI 밖 통행인 + ROI 안 침입자
    s.append(
        Scenario(
            "S7",
            "ROI 밖 통행인 후 ROI 안 침입",
            35,
            [
                Person("P", [(2, 0.02, 0.35), (12, 0.98, 0.35)], color_bin=20, size=(70, 190)),
                Person("A", [(20, 0.98, 0.9), (23, 0.6, 0.9), (30, 0.6, 0.9), (33, 0.98, 0.9)], color_bin=50),
            ],
            [{"gid": "A", "start": 20, "end": 33}],
            zones=[BOTTOM_HALF],
            note="화면 위쪽 통로(ROI 밖) 통행은 침입이 아님",
        )
    )
    # S8 ROI 경계에서 서성임
    s.append(
        Scenario(
            "S8",
            "ROI 경계에서 서성임",
            30,
            [
                Person(
                    "A",
                    [(1, 0.02, 0.56), (3, 0.5, 0.56), (25, 0.5, 0.56), (27, 0.98, 0.56)],
                    color_bin=30,
                    wobble=(0.05, 4.0),
                )
            ],
            [{"gid": "A", "start": 1, "end": 27}],
            zones=[BOTTOM_HALF],
            note="발 위치가 경계를 짧게 넘나들어도 이벤트는 1개",
        )
    )
    return s


def get(sid):
    for s in all_scenarios():
        if s.sid == sid:
            return s
    raise KeyError(sid)
