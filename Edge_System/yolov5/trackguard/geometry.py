"""박스·다각형 기하 계산 (TrackGuard 공통)

좌표계
  - 박스 : 픽셀 좌표 (x1, y1, x2, y2)
  - ROI  : 프레임 크기에 독립적인 정규화 좌표 [[x, y], ...]  (0.0 ~ 1.0)
           앱에서 그린 다각형을 해상도가 다른 카메라에도 그대로 쓰기 위함
"""

import math


def iou(a, b):
    """두 박스의 IoU (Intersection over Union)"""
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def center(box):
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def diagonal(box):
    return math.hypot(box[2] - box[0], box[3] - box[1])


def foot_point(box):
    """박스 하단 중심점 = 사람이 바닥에 닿는 위치.

    박스 중심을 쓰면 키가 큰 사람은 ROI 를 밟지 않아도 '안'으로 판정되므로
    바닥 기준 구역(현관 앞, 주차 칸)에는 하단 중심점이 맞다.
    """
    return ((box[0] + box[2]) / 2.0, float(box[3]))


def point_in_polygon(x, y, polygon):
    """Ray casting : 점에서 오른쪽으로 반직선을 그어 다각형 변과 만나는 횟수가 홀수면 내부"""
    n = len(polygon)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if (yi > y) != (yj > y):
            x_cross = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < x_cross:
                inside = not inside
        j = i
    return inside


def normalize_box(box, width, height):
    return [round(box[0] / width, 4), round(box[1] / height, 4), round(box[2] / width, 4), round(box[3] / height, 4)]
