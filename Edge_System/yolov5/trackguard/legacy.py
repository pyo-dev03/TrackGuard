"""공통평가 02 방식(클래스 출현 + 쿨다운) 재현 - 비교 실험의 기준선(baseline)

Edge_System/yolov5/changedetection.py 의 ChangeDetection.add() 판단 로직을 네트워크·이미지 저장 없이
그대로 옮겼다. 차이는 시간 기준 하나뿐이다.
  - 원본 : time.time() (실시간)
  - 여기 : 영상 프레임 시각 (frame / fps) → 같은 영상을 몇 번 돌려도 결과가 같고, 추론 속도와 무관

이 클래스는 비교 실험(eval/compare_methods.py)과 테스트에서만 쓰며, 실제 Edge 동작에는 쓰지 않는다.
"""


class CooldownBaseline:
    def __init__(self, names, watch=("person",), min_conf=0.0, min_frames=3, off_frames=5, cooldown=10.0):
        self.names = list(names)
        n = len(self.names)
        self.watch = None
        if watch:
            wanted = {str(w).lower() for w in watch}
            self.watch = {i for i in range(n) if self.names[i].lower() in wanted}
        self.min_conf = float(min_conf)
        self.min_frames = max(1, int(min_frames))
        self.off_frames = max(1, int(off_frames))
        self.cooldown = float(cooldown)
        self.result_prev = [0] * n
        self._seen = [0] * n
        self._miss = [0] * n
        self._last_sent = [float("-inf")] * n
        self.posts = []  # [{"t": 초, "labels": [...]}]
        self.suppressed = 0

    def add(self, detections, t):
        """detections : [{'label', 'confidence', ...}] (한 프레임), t : 프레임 시각(초)"""
        best = {}
        for d in detections:
            best[d["label"]] = max(best.get(d["label"], 0.0), float(d.get("confidence", 1.0)))
        detected = [1 if self.names[i] in best else 0 for i in range(len(self.names))]

        stable = list(self.result_prev)
        present, posted = [], []
        for i in range(len(self.names)):
            cur = detected[i]
            if cur and self.watch is not None and i not in self.watch:
                cur = 0
            if cur and best.get(self.names[i], 1.0) < self.min_conf:
                cur = 0
            if cur:
                present.append(i)
                self._seen[i] += 1
                self._miss[i] = 0
                if self._seen[i] >= self.min_frames:
                    stable[i] = 1
            else:
                self._miss[i] += 1
                self._seen[i] = 0
                if self._miss[i] >= self.off_frames:
                    stable[i] = 0
            if self.result_prev[i] == 0 and stable[i] == 1:
                if t - self._last_sent[i] >= self.cooldown:
                    posted.append(self.names[i])
                    self._last_sent[i] = t
                else:
                    self.suppressed += 1
        if posted:
            for i in present:
                stable[i] = 1
            self.posts.append({"t": t, "labels": posted})
        self.result_prev = stable
        return posted
