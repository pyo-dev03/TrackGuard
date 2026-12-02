"""다중 객체 추적기 (직접 구현) - FinalTerm F1 의 핵심

공통평가 02 의 ChangeDetection 은 '클래스'의 출현 여부(person 0 → 1)만 보았기 때문에
  (1) 같은 사람이 잠깐 가려졌다 다시 보이면 쿨다운이 끝날 때마다 다시 게시하고
  (2) 쿨다운 중에 들어온 '다른' 사람은 같은 클래스라서 새 출현으로 보지 못했다.
여기서는 YOLOv5 검출 박스를 프레임 사이에서 이어 붙여 객체마다 track ID 를 준다.

매칭 비용 (작을수록 같은 객체)
    cost = w_iou * (1 - IoU)  +  w_dist * 정규화 중심거리  +  w_app * 외형 거리
  - IoU        : 박스가 많이 겹치면 같은 객체 (일반적인 경우)
  - 중심 거리  : 빠르게 움직여 IoU 가 0 이 된 경우 보완. 박스 대각선 길이로 정규화
  - 외형 거리  : 박스 상반신 HSV 색 히스토그램의 Bhattacharyya 거리 (교차 상황 보완)
  비용 행렬은 헝가리안 알고리즘(scipy.optimize.linear_sum_assignment)으로 전역 최적 매칭한다.
  (탐욕적 매칭은 두 사람이 교차할 때 먼저 본 쪽이 상대 박스를 가져가 ID 가 바뀌기 쉽다)

가림 · 교차 대응
  - 등속 예측 : 트랙마다 중심 이동 속도를 지수이동평균으로 유지하고, 검출이 없는 프레임에는
    예측 위치로 이동시킨다(coasting). 교차 중 가려진 사람은 원래 진행 방향으로 예측된다.
  - max_age   : 이 프레임 수까지는 검출이 없어도 트랙을 지우지 않는다 → 가림 후 같은 ID 로 복귀
  - 게이트    : 미검출 기간이 길수록 허용 거리를 넓힌다 (예측 오차 누적 반영)
  - min_hits  : 연속 min_hits 프레임 검출되어야 확정(CONFIRMED) → 1~2 프레임 오검출로 이벤트가 생기지 않음
"""

from dataclasses import dataclass, field

import numpy as np

from .geometry import center, diagonal, iou

try:  # YOLOv5 requirements.txt 에 scipy 가 포함되어 있음
    from scipy.optimize import linear_sum_assignment
except ImportError:  # pragma: no cover - scipy 가 없으면 탐욕적 매칭으로 대체
    linear_sum_assignment = None

TENTATIVE, CONFIRMED, DELETED = "tentative", "confirmed", "deleted"
INF_COST = 1e6


@dataclass
class Detection:
    box: tuple  # (x1, y1, x2, y2) 픽셀
    confidence: float
    label: str
    feature: np.ndarray = None  # 외형 특징 (선택)


@dataclass
class Track:
    track_id: int
    label: str
    box: list
    confidence: float
    feature: np.ndarray = None
    velocity: tuple = (0.0, 0.0)  # 프레임당 중심 이동량 (px)
    hits: int = 1  # 누적 매칭 횟수
    streak: int = 1  # 연속 매칭 횟수
    time_since_update: int = 0  # 마지막 매칭 이후 지난 프레임 수
    age: int = 1
    state: str = TENTATIVE
    best_confidence: float = 0.0
    history: list = field(default_factory=list)  # 최근 중심점 (디버깅/시각화용)
    _last_center: tuple = None

    @property
    def is_confirmed(self):
        return self.state == CONFIRMED

    @property
    def is_visible(self):
        """이번 프레임에 실제 검출과 매칭되었는가 (예측 위치가 아님)"""
        return self.time_since_update == 0

    def predict(self, damping):
        """등속 모델로 다음 프레임 위치 예측 (검출 전 호출)"""
        vx, vy = self.velocity
        self.box = [self.box[0] + vx, self.box[1] + vy, self.box[2] + vx, self.box[3] + vy]
        self.age += 1
        self.time_since_update += 1
        if self.time_since_update > 1:  # 가려진 동안은 속도를 조금씩 줄여 예측이 멀리 튀지 않게
            self.velocity = (vx * damping, vy * damping)

    def update(self, det, momentum, feature_momentum, trusted=True):
        """trusted=False (신뢰도 낮은 검출) : 위치만 따라가고 속도 · 외형은 갱신하지 않는다.
        렌즈를 손으로 덮을 때 손 아래로 보이는 몸 일부가 낮은 신뢰도의 반쪽 박스로 잡히면,
        그 박스로 속도를 갱신하는 순간 '아래로 움직인다'고 예측해 가린 동안 박스가 화면 밖으로 나가고
        외형에도 손 색이 섞여 가림이 끝난 뒤 같은 사람과 매칭되지 않았다 (my_run 43.9초, 결정 2)"""
        prev_c = self._last_center  # 마지막으로 '실제 검출'된 중심 (예측 위치가 아님)
        new_c = center(det.box)
        if prev_c is not None and trusted:
            gap = max(1, self.time_since_update)  # 가림 후 복귀 시 여러 프레임에 걸친 이동량을 나눔
            vx = (new_c[0] - prev_c[0]) / gap
            vy = (new_c[1] - prev_c[1]) / gap
            self.velocity = (
                momentum * self.velocity[0] + (1 - momentum) * vx,
                momentum * self.velocity[1] + (1 - momentum) * vy,
            )
        self.box = list(det.box)
        self.confidence = float(det.confidence)
        self.best_confidence = max(self.best_confidence, self.confidence)
        if det.feature is not None and trusted:
            if self.feature is None:
                self.feature = det.feature.copy()
            else:
                f = feature_momentum * self.feature + (1 - feature_momentum) * det.feature
                s = f.sum()
                self.feature = f / s if s > 0 else f
        self.hits += 1
        self.streak = self.streak + 1 if self.time_since_update <= 1 else 1
        self.time_since_update = 0
        self._last_center = new_c
        self.history.append(new_c)
        if len(self.history) > 30:
            del self.history[:-30]


def appearance_distance(f1, f2):
    """정규화 히스토그램 사이 Bhattacharyya 거리 (0: 같음, 1: 완전히 다름)"""
    if f1 is None or f2 is None:
        return None
    bc = float(np.sum(np.sqrt(np.clip(f1, 0, None) * np.clip(f2, 0, None))))
    return float(np.sqrt(max(0.0, 1.0 - min(1.0, bc))))


def color_feature(frame, box, bins=(16, 4)):
    """박스 상반신 영역의 H-S 색 히스토그램 (정규화). 옷 색으로 두 사람을 구분하는 단순한 외형 특징"""
    import cv2

    h, w = frame.shape[:2]
    x1, y1, x2, y2 = [int(round(v)) for v in box]
    bh = y2 - y1
    # 머리·다리는 배경이 많이 섞이므로 박스 세로 15%~60% (상의) 영역만 사용
    y1c, y2c = y1 + int(bh * 0.15), y1 + int(bh * 0.60)
    bw = x2 - x1
    x1c, x2c = x1 + int(bw * 0.2), x2 - int(bw * 0.2)
    x1c, y1c = max(0, x1c), max(0, y1c)
    x2c, y2c = min(w, x2c), min(h, y2c)
    if x2c - x1c < 4 or y2c - y1c < 4:
        return None
    hsv = cv2.cvtColor(frame[y1c:y2c, x1c:x2c], cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, list(bins), [0, 180, 0, 256]).flatten().astype(np.float64)
    s = hist.sum()
    return hist / s if s > 0 else None


class MultiObjectTracker:
    def __init__(
        self,
        max_age=30,
        min_hits=3,
        iou_weight=0.5,
        dist_weight=0.3,
        app_weight=0.2,
        dist_gate=1.0,
        gate_growth=0.15,
        max_cost=0.75,
        app_gate=0.85,
        trust_conf=0.4,
        momentum=0.6,
        feature_momentum=0.8,
        damping=0.95,
        class_aware=True,
    ):
        """
        max_age     : 검출 없이 트랙을 유지할 최대 프레임 수 (가림 허용 시간)
        min_hits    : 확정까지 필요한 연속 매칭 프레임 수
        dist_gate   : 허용 중심 거리 (트랙 박스 대각선의 배수). 미검출 프레임마다 gate_growth 만큼 넓어짐
        max_cost    : 이보다 비용이 크면 매칭하지 않고 새 트랙으로 본다
        app_gate    : 외형 거리가 이보다 크면 다른 객체로 본다 (특징이 있을 때만).
                      0.85 : 실제 영상(my_run)에서 같은 사람의 외형 거리가 최대 0.84 (렌즈를 뗄 때 웹캠 노출이 바뀌어
                      검은 옷의 색이 흔들림). 0.7 에서는 같은 사람을 새 ID 로 나눴다 (결정 1)
        trust_conf  : 이보다 신뢰도가 낮은 검출은 트랙 위치만 갱신 (속도 · 외형은 유지, Track.update 참고)
        class_aware : 다른 클래스끼리는 매칭하지 않음 (person 트랙이 car 박스를 가져가지 않게)
        """
        self.max_age = int(max_age)
        self.min_hits = int(min_hits)
        self.w_iou, self.w_dist, self.w_app = iou_weight, dist_weight, app_weight
        self.dist_gate = dist_gate
        self.gate_growth = gate_growth
        self.max_cost = max_cost
        self.app_gate = app_gate
        self.trust_conf = trust_conf
        self.momentum = momentum
        self.feature_momentum = feature_momentum
        self.damping = damping
        self.class_aware = class_aware
        self.tracks = []
        self.removed = []  # 이번 update 에서 삭제된 트랙 (이벤트 EXIT 판단용)
        self._next_id = 1
        self.frame_count = 0

    def reset(self):
        self.tracks, self.removed = [], []
        self._next_id = 1
        self.frame_count = 0

    # ------------------------------------------------------------------
    def _cost(self, trk, det):
        if self.class_aware and trk.label != det.label:
            return INF_COST
        o = iou(trk.box, det.box)
        tc, dc = center(trk.box), center(det.box)
        diag = max(1.0, diagonal(trk.box))
        dist = np.hypot(tc[0] - dc[0], tc[1] - dc[1]) / diag
        gate = self.dist_gate * (1.0 + self.gate_growth * max(0, trk.time_since_update - 1))
        if o <= 0.0 and dist > gate:
            return INF_COST
        cost = self.w_iou * (1.0 - o) + self.w_dist * min(1.0, dist / gate)
        app = appearance_distance(trk.feature, det.feature)
        if app is not None:
            if app > self.app_gate and o < 0.5:
                return INF_COST
            cost += self.w_app * app
        else:  # 외형 정보가 없으면 그 가중치만큼 위치 정보로 판단
            cost += self.w_app * (1.0 - o)
        return cost

    def _assign(self, cost):
        if cost.size == 0:
            return []
        if linear_sum_assignment is not None:
            rows, cols = linear_sum_assignment(cost)
            pairs = list(zip(rows.tolist(), cols.tolist()))
        else:  # pragma: no cover
            pairs, used_r, used_c = [], set(), set()
            for idx in np.argsort(cost, axis=None):
                r, c = divmod(int(idx), cost.shape[1])
                if r not in used_r and c not in used_c:
                    pairs.append((r, c))
                    used_r.add(r)
                    used_c.add(c)
        return [(r, c) for r, c in pairs if cost[r, c] <= self.max_cost]

    def update(self, detections):
        """한 프레임의 검출 목록으로 트랙을 갱신하고, 화면에 보이는 확정 트랙 목록을 돌려준다."""
        self.frame_count += 1
        self.removed = []
        for t in self.tracks:
            t.predict(self.damping)

        # 1단계: 최근까지 보이던 트랙 우선 매칭 → 2단계: 가려져 있던 트랙과 남은 검출 매칭
        #   (오래 가려진 트랙이 방금까지 보이던 트랙의 박스를 빼앗지 않도록 단계를 나눈다)
        unmatched_dets = list(range(len(detections)))
        recent = [i for i, t in enumerate(self.tracks) if t.time_since_update <= 1]
        lost = [i for i, t in enumerate(self.tracks) if t.time_since_update > 1]
        for group in (recent, lost):
            if not group or not unmatched_dets:
                continue
            cost = np.array([[self._cost(self.tracks[ti], detections[di]) for di in unmatched_dets] for ti in group])
            matched_dets = set()
            for r, c in self._assign(cost):
                di = unmatched_dets[c]
                det = detections[di]
                self.tracks[group[r]].update(det, self.momentum, self.feature_momentum,
                                             trusted=det.confidence >= self.trust_conf)
                matched_dets.add(di)
            unmatched_dets = [d for d in unmatched_dets if d not in matched_dets]

        for di in unmatched_dets:  # 매칭되지 않은 검출 → 새 트랙
            d = detections[di]
            t = Track(
                track_id=self._next_id,
                label=d.label,
                box=list(d.box),
                confidence=float(d.confidence),
                feature=None if d.feature is None else d.feature.copy(),
                best_confidence=float(d.confidence),
            )
            t._last_center = center(d.box)
            t.history.append(t._last_center)
            self._next_id += 1
            self.tracks.append(t)

        alive = []
        for t in self.tracks:
            if t.state == TENTATIVE:
                if t.time_since_update > 0:  # 확정 전에 놓치면 오검출로 보고 바로 삭제
                    t.state = DELETED
                elif t.streak >= self.min_hits:
                    t.state = CONFIRMED
            elif t.time_since_update > self.max_age:
                t.state = DELETED
            if t.state == DELETED:
                if t.hits >= self.min_hits:
                    self.removed.append(t)
            else:
                alive.append(t)
        self.tracks = alive
        return [t for t in self.tracks if t.is_confirmed and t.is_visible]

    @property
    def confirmed(self):
        """확정 트랙 전체 (가려져서 예측 중인 트랙 포함)"""
        return [t for t in self.tracks if t.is_confirmed]
