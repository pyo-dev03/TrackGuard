"""화면 표시용 오버레이 : ROI 다각형, track ID, 진행 중 이벤트(빨간 박스), 경비 상태

cv2.putText 는 한글을 그리지 못하므로 구역 이름 대신 Z1, Z2 ... 로 표시한다.
"""

import cv2
import numpy as np

GREEN, RED, YELLOW, GRAY = (80, 200, 80), (40, 40, 230), (0, 210, 255), (160, 160, 160)


def draw_overlay(img, tracks, config, active_events):
    h, w = img.shape[:2]
    armed = config.is_armed()
    for i, z in enumerate(config.zones):
        pts = np.array([[int(x * w), int(y * h)] for x, y in z.points], np.int32)
        layer = img.copy()
        cv2.fillPoly(layer, [pts], YELLOW)
        cv2.addWeighted(layer, 0.15, img, 0.85, 0, img)
        cv2.polylines(img, [pts], True, YELLOW, 2)
        cv2.putText(img, f"Z{i + 1}", tuple(pts[0] + [6, 22]), cv2.FONT_HERSHEY_SIMPLEX, 0.6, YELLOW, 2)
    event_tracks = {e.track_id: e for e in active_events}
    for t in tracks:
        x1, y1, x2, y2 = [int(v) for v in t.box]
        ev = event_tracks.get(t.track_id)
        color = RED if ev else (GREEN if t.is_visible else GRAY)
        cv2.rectangle(img, (x1, y1), (x2, y2), color, 2 if t.is_visible else 1)
        label = f"#{t.track_id} {t.label} {t.confidence:.2f}"
        if ev:
            label += f" {ev.dwell:.0f}s"
        if not t.is_visible:
            label += " (predicted)"
        cv2.putText(img, label, (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
        cv2.circle(img, (int((x1 + x2) / 2), y2), 4, color, -1)  # 발 위치 (ROI 판정점)
    zones = f"{len(config.zones)} ROI" if config.zones else "full frame"
    status = f"TrackGuard  {'ARMED' if armed else 'DISARMED'}  events:{len(active_events)}  {zones}"
    cv2.rectangle(img, (0, 0), (w, 28), (0, 0, 0), -1)
    cv2.putText(img, status, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, RED if armed else GRAY, 2)
    return img
