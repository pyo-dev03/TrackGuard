"""합성 시나리오 S1~S8 로 공통평가 02(쿨다운) 방식과 TrackGuard 를 비교한 표를 출력한다.

    cd Edge_System/yolov5 && python eval/run_scenarios.py [--seeds 5] [--out eval/out/scenarios.md]

YOLOv5 없이 실행되며, 시드마다 위치 잡음 · 신뢰도가 달라진다. 실제 영상 비교는 compare_methods.py.
"""

import argparse
import os
import pathlib
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from trackguard import evaluate, scenarios  # noqa: E402
from trackguard.config import DeviceConfig, Zone  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--no-appearance", action="store_true")
    ap.add_argument("--max-age-sec", type=float, default=2.0)
    ap.add_argument("--out", default="eval/out/scenarios.md")
    a = ap.parse_args()

    head = ("| 시나리오 | 정답 방문 | 기존 게시 | 기존 중복 | 기존 누락 | 기존 오탐 "
            "| TG 이벤트 | TG 중복 | TG 누락 | TG 오탐 | ID 전환 |")
    lines = [head, "|" + "---|" * 11]
    tot = {k: 0 for k in ("visits", "bp", "bd", "bm", "bf", "tp", "td", "tm", "tf", "sw")}
    for sc in scenarios.all_scenarios():
        cfg = DeviceConfig(classes=["person"], min_conf=0.0, zones=[Zone(f"Z{i}", z) for i, z in enumerate(sc.zones or [])])
        acc = {k: 0 for k in tot}
        for seed in range(a.seeds):
            r = evaluate.compare(sc.frames(seed=seed, features=not a.no_appearance), sc.visits, scenarios.FPS,
                                 config=cfg, tg_kw={"use_features": not a.no_appearance, "max_age_sec": a.max_age_sec})
            b, t = r["baseline"], r["trackguard"]
            for k, v in (("visits", b["visits"]), ("bp", b["posts"]), ("bd", b["duplicates"]), ("bm", b["misses"]),
                         ("bf", b["false"]), ("tp", t["posts"]), ("td", t["duplicates"]), ("tm", t["misses"]),
                         ("tf", t["false"]), ("sw", sum(r["id_switches"].values()))):
                acc[k] += v
        for k in tot:
            tot[k] += acc[k]
        n = a.seeds
        f = lambda k: f"{acc[k] / n:g}"  # noqa: E731
        lines.append(f"| {sc.sid} {sc.title} | {f('visits')} | {f('bp')} | {f('bd')} | {f('bm')} | {f('bf')} "
                     f"| {f('tp')} | {f('td')} | {f('tm')} | {f('tf')} | {f('sw')} |")
    n = a.seeds
    g = lambda k: f"**{tot[k] / n:g}**"  # noqa: E731
    lines.append(f"| **합계** | {g('visits')} | {g('bp')} | {g('bd')} | {g('bm')} | {g('bf')} "
                 f"| {g('tp')} | {g('td')} | {g('tm')} | {g('tf')} | {g('sw')} |")
    dup_red = evaluate.reduction(tot["bd"], tot["td"])
    miss_red = evaluate.reduction(tot["bm"], tot["tm"])
    summary = (f"\n시드 {a.seeds}개 평균. 중복 게시 {tot['bd'] / n:g} → {tot['td'] / n:g} ({dup_red}% 감소), "
               f"누락 {tot['bm'] / n:g} → {tot['tm'] / n:g} ({miss_red}% 감소), "
               f"오탐 {tot['bf'] / n:g} → {tot['tf'] / n:g}\n")
    text = "\n".join(lines) + "\n" + summary
    print(text)
    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"# 합성 시나리오 비교 (max_age={a.max_age_sec}s, appearance={not a.no_appearance})\n\n" + text,
                   encoding="utf-8")
    print(f"saved {out}")


if __name__ == "__main__":
    main()
