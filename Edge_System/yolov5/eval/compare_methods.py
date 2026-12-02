"""같은 영상으로 공통평가 02(쿨다운) 방식과 TrackGuard(추적) 방식을 비교한다.  - 교수님 피드백

    cd Edge_System/yolov5
    # 1) 영상을 YOLOv5 로 한 번만 검출해 캐시 (두 방식이 완전히 같은 검출 결과를 입력으로 씀)
    python eval/compare_methods.py --source data/videos/my_test.mp4 --gt eval/gt/my_test.json
    # 2) 파라미터만 바꿔 다시 비교할 때는 캐시 재사용 (수 초)
    python eval/compare_methods.py --dets eval/out/my_test.dets.json --gt eval/gt/my_test.json --roi eval/roi.json

정답 파일(gt.json) : 영상을 보며 사람이 감시 구역에 들어와 나간 시각(초)을 적는다.
    {"visits": [{"gid": "A", "start": 3.0, "end": 41.5, "note": "현관 앞 체류"},
                {"gid": "B", "start": 12.0, "end": 20.0, "note": "쿨다운 중 입장"}]}
정답 파일이 없으면 두 방식의 게시 시각만 출력한다 (정답 작성에 참고).

출력 : eval/out/<영상이름>.report.md, .csv, .timeline.png (보고서 '결론' 쪽 증빙용)
"""

import argparse
import csv
import json
import pathlib
import sys
import time

import cv2
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from trackguard import evaluate  # noqa: E402
from trackguard.config import DeviceConfig  # noqa: E402
from trackguard.edge import load_roi_file  # noqa: E402
from trackguard.tracker import color_feature  # noqa: E402


# ------------------------------------------------------------------ 1. YOLOv5 검출 캐시
def detect_video(source, weights, conf_thres, iou_thres, imgsz, vid_stride, device):
    import torch

    from models.common import DetectMultiBackend
    from utils.dataloaders import LoadImages
    from utils.general import check_img_size, non_max_suppression, scale_boxes
    from utils.torch_utils import select_device

    dev = select_device(device)
    model = DetectMultiBackend(weights, device=dev)
    stride, names, pt = model.stride, model.names, model.pt
    imgsz = check_img_size(imgsz, s=stride)
    dataset = LoadImages(source, img_size=imgsz, stride=stride, auto=pt, vid_stride=vid_stride)
    fps = float(dataset.cap.get(cv2.CAP_PROP_FPS) or 30) / vid_stride
    model.warmup(imgsz=(1, 3, *imgsz))
    frames, size = [], None
    t0 = time.time()
    for _path, im, im0s, _cap, _s in dataset:
        im = torch.from_numpy(im).to(model.device).float() / 255
        if im.ndim == 3:
            im = im[None]
        pred = non_max_suppression(model(im), conf_thres, iou_thres, None, False, max_det=300)[0]
        size = (im0s.shape[1], im0s.shape[0])
        dets = []
        if len(pred):
            pred[:, :4] = scale_boxes(im.shape[2:], pred[:, :4], im0s.shape).round()
            for *xyxy, conf, cls in pred.tolist():
                feat = color_feature(im0s, xyxy)
                dets.append({
                    "label": names[int(cls)], "confidence": round(conf, 4), "box": [round(v, 1) for v in xyxy],
                    "feature": None if feat is None else [round(float(v), 5) for v in feat],
                })
        frames.append([round((dataset.frame - 1) / fps, 4), dets])
        if len(frames) % 100 == 0:
            print(f"  {len(frames)} frames ({len(frames) / (time.time() - t0):.1f} fps)", flush=True)
    return {"source": str(source), "fps": fps, "size": size, "weights": str(weights), "conf_thres": conf_thres,
            "frames": frames}


# ------------------------------------------------------------------ 2. 타임라인 그림
def draw_timeline(path, duration, visits, base_times, events, base_m, tg_m):
    W, left, row = 1400, 170, 70
    rows = [("Ground truth", (200, 120, 40)), ("02 cooldown", (0, 140, 255)), ("TrackGuard", (60, 170, 60))]
    img = np.full((60 + row * len(rows) + 40, W, 3), 255, np.uint8)
    sx = (W - left - 30) / max(1.0, duration)
    X = lambda t: int(left + t * sx)  # noqa: E731
    for s in range(0, int(duration) + 1, max(1, int(duration // 15) or 1)):
        cv2.line(img, (X(s), 40), (X(s), img.shape[0] - 30), (225, 225, 225), 1)
        cv2.putText(img, f"{s}s", (X(s) - 8, img.shape[0] - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (90, 90, 90), 1)
    for i, (name, color) in enumerate(rows):
        y = 60 + i * row
        cv2.putText(img, name, (10, y + 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
        if i == 0:
            for k, v in enumerate(visits):
                yy = y + 5 + (k % 3) * 14
                cv2.rectangle(img, (X(v["start"]), yy), (X(v["end"]), yy + 10), color, -1)
                cv2.putText(img, str(v.get("gid", k + 1)), (X(v["start"]) + 2, yy + 9), cv2.FONT_HERSHEY_SIMPLEX, 0.35,
                            (255, 255, 255), 1)
        elif i == 1:
            for t in base_times:
                cv2.line(img, (X(t), y), (X(t), y + 40), color, 3)
        else:
            for k, e in enumerate(events):
                yy = y + 5 + (k % 3) * 14
                end = e.ended_at if e.ended_at is not None else e.last_seen
                cv2.rectangle(img, (X(e.started_at), yy), (max(X(e.started_at) + 3, X(end)), yy + 10), color, -1)
                cv2.putText(img, f"#{e.track_id}", (X(e.started_at) + 2, yy + 9), cv2.FONT_HERSHEY_SIMPLEX, 0.35,
                            (255, 255, 255), 1)
    title = (f"posts  02: {base_m['posts']} (dup {base_m['duplicates']}, miss {base_m['misses']}, false {base_m['false']})"
             f"   TrackGuard: {tg_m['posts']} (dup {tg_m['duplicates']}, miss {tg_m['misses']}, false {tg_m['false']})")
    cv2.putText(img, title, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (30, 30, 30), 2)
    cv2.imwrite(str(path), img)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", help="비교할 영상 (본인이 촬영한 영상)")
    ap.add_argument("--dets", help="이미 만든 검출 캐시 json (--source 대신)")
    ap.add_argument("--gt", help="정답 방문 목록 json")
    ap.add_argument("--roi", help="TrackGuard ROI json (기존 방식은 ROI 기능이 없어 항상 화면 전체)")
    ap.add_argument("--weights", default=str(ROOT / "yolov5s.pt"))
    ap.add_argument("--conf-thres", type=float, default=0.25)
    ap.add_argument("--iou-thres", type=float, default=0.45)
    ap.add_argument("--imgsz", type=int, nargs="+", default=[640])
    ap.add_argument("--vid-stride", type=int, default=1)
    ap.add_argument("--device", default="")
    ap.add_argument("--classes", nargs="+", default=["person"])
    # 기존 방식 파라미터 (공통평가 02 detect.py 기본값)
    ap.add_argument("--cooldown", type=float, default=10.0)
    ap.add_argument("--min-frames", type=int, default=3)
    ap.add_argument("--off-frames", type=int, default=5)
    # TrackGuard 파라미터 (detect.py 기본값과 같음)
    ap.add_argument("--tg-conf", type=float, default=0.4)
    ap.add_argument("--max-age-sec", type=float, default=2.0)
    ap.add_argument("--min-hits", type=int, default=3)
    ap.add_argument("--exit-sec", type=float, default=2.0)
    ap.add_argument("--no-appearance", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "eval" / "out"))
    a = ap.parse_args()
    a.imgsz *= 2 if len(a.imgsz) == 1 else 1

    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.dets:
        cache = json.loads(pathlib.Path(a.dets).read_text(encoding="utf-8"))
        stem = pathlib.Path(a.dets).name.replace(".dets.json", "")
    elif a.source:
        stem = pathlib.Path(a.source).stem
        print(f"YOLOv5 검출 중: {a.source}")
        cache = detect_video(a.source, a.weights, a.conf_thres, a.iou_thres, a.imgsz, a.vid_stride, a.device)
        p = out / f"{stem}.dets.json"
        p.write_text(json.dumps(cache), encoding="utf-8")
        print(f"검출 캐시 저장: {p}")
    else:
        ap.error("--source 또는 --dets 가 필요합니다")

    fps, size, frames = cache["fps"], tuple(cache["size"]), cache["frames"]
    duration = frames[-1][0] if frames else 0
    visits = json.loads(pathlib.Path(a.gt).read_text(encoding="utf-8"))["visits"] if a.gt else []
    zones = load_roi_file(a.roi) if a.roi else []
    cfg = DeviceConfig.from_dict({"classes": a.classes, "min_conf": a.tg_conf, "zones": zones})

    # ch08 기본 시스템 : 80개 클래스 모두, 프레임마다 0→1 이면 바로 게시 (연속 프레임 확인 · 쿨다운 없음)
    ch08_times, _ = evaluate.run_baseline(frames, watch=None, min_frames=1, off_frames=1, cooldown=0.0)
    base_times, base = evaluate.run_baseline(frames, watch=a.classes, min_frames=a.min_frames,
                                             off_frames=a.off_frames, cooldown=a.cooldown)
    events, _ = evaluate.run_trackguard(frames, fps, config=cfg, frame_size=size, max_age_sec=a.max_age_sec,
                                        min_hits=a.min_hits, use_features=not a.no_appearance,
                                        event_kw={"exit_sec": a.exit_sec})
    cm = evaluate.match(ch08_times, visits)
    bm = evaluate.match(base_times, visits)
    tm = evaluate.match([e.started_at for e in events], visits)

    lines = [
        f"# 같은 영상 비교 : {cache['source']}",
        "",
        f"- 길이 {duration:.1f}초, {len(frames)} 프레임, {fps:.1f} fps, {size[0]}x{size[1]}, 가중치 {pathlib.Path(cache['weights']).name}",
        f"- ch08 기본 시스템 : 모든 클래스(conf {cache['conf_thres']}), 프레임마다 0→1 이면 게시, 화면 전체",
        f"- 기존(공통평가 02) : cooldown={a.cooldown}s, min_frames={a.min_frames}, off_frames={a.off_frames}, 화면 전체",
        f"- TrackGuard : max_age={a.max_age_sec}s, min_hits={a.min_hits}, exit={a.exit_sec}s, "
        f"appearance={not a.no_appearance}, ROI={', '.join(z['name'] for z in zones) or '화면 전체'}",
        f"- 정답 방문 : {len(visits)}건" + ("" if visits else " (정답 파일 없음 → 게시 수만 비교)"),
        "",
        "| 방식 | 게시(이벤트) 수 | 정상 | 중복 | 누락 | 오탐 |",
        "|---|---|---|---|---|---|",
        f"| ch08 기본 시스템 | {cm['posts']} | {cm['matched']} | {cm['duplicates']} | {cm['misses']} | {cm['false']} |",
        f"| 공통평가 02 쿨다운 | {bm['posts']} | {bm['matched']} | {bm['duplicates']} | {bm['misses']} | {bm['false']} |",
        f"| TrackGuard 추적 | {tm['posts']} | {tm['matched']} | {tm['duplicates']} | {tm['misses']} | {tm['false']} |",
        "",
    ]
    if visits:
        dr, mr = evaluate.reduction(bm["duplicates"], tm["duplicates"]), evaluate.reduction(bm["misses"], tm["misses"])
        lines.append(f"중복 게시 {bm['duplicates']} → {tm['duplicates']}" + (f" ({dr}% 감소)" if dr is not None else "")
                     + f", 누락 {bm['misses']} → {tm['misses']}" + (f" ({mr}% 감소)" if mr is not None else "")
                     + f", 쿨다운으로 억제된 재출현 {base.suppressed}회")
    lines += ["", "## 기존 방식 게시 시각(초)", ", ".join(f"{t:.1f}" for t in base_times) or "-", "",
              "## TrackGuard 이벤트", "| track | 클래스 | 구역 | 시작(초) | 종료(초) | 체류(초) | 종료 사유 |",
              "|---|---|---|---|---|---|---|"]
    for e in events:
        lines.append(f"| #{e.track_id} | {e.label} | {e.zone} | {e.started_at:.1f} | {e.ended_at:.1f} | {e.dwell:.1f} | {e.end_reason} |")
    report = "\n".join(lines) + "\n"
    (out / f"{stem}.report.md").write_text(report, encoding="utf-8")
    with open(out / f"{stem}.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["method", "posts", "matched", "duplicates", "misses", "false", "visits"])
        w.writerow(["ch08_basic", *[cm[k] for k in ("posts", "matched", "duplicates", "misses", "false", "visits")]])
        w.writerow(["cooldown_02", *[bm[k] for k in ("posts", "matched", "duplicates", "misses", "false", "visits")]])
        w.writerow(["trackguard", *[tm[k] for k in ("posts", "matched", "duplicates", "misses", "false", "visits")]])
    draw_timeline(out / f"{stem}.timeline.png", duration, visits, base_times, events, bm, tm)
    print(report)
    print(f"저장: {out / (stem + '.report.md')}, .csv, .timeline.png")


if __name__ == "__main__":
    main()
