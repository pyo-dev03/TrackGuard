# Edge System

- `yolov5/` : ultralytics/yolov5 원본(첫 커밋) + FinalTerm TrackGuard
- 실행·옵션은 저장소 최상위 README.md, 테스트 시나리오는 저장소 최상위 README.md '가림·교차 테스트 시나리오'

```bash
cd yolov5
python -m pytest tests/test_trackguard.py        # 추적 · 교차 · 가림 · ROI 테스트
python eval/run_scenarios.py                     # 합성 시나리오 비교표
python eval/compare_methods.py --source <직접 촬영한 영상> --gt eval/gt/<정답>.json   # 같은 영상 비교
```
