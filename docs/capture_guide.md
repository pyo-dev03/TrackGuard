# 보고서 캡처 · 측정 · 데모 가이드

보고서에서 **빨간 기울임 글씨** 칸을 채우는 순서입니다. 전부 하면 1시간 30분 ~ 2시간 정도 걸립니다.
쪽 번호는 `FinalTerm 보고서.pptx` 기준입니다.

## 공통 규칙 (작성 규칙 쪽)

- 실행 중인 화면을 **직접** 캡처합니다 (Mac: `Cmd+Shift+4` 영역, `Cmd+Shift+5` 화면 녹화).
- 캡처마다 **주소창, 터미널 경로, 본인 계정, 시각 중 2개 이상**이 보여야 합니다. 메뉴 막대의 시계가 보이게 찍으면 편합니다.
- 테스트 데이터에 **5757**을 넣습니다. 장치 이름 `현관캠-5757`, 조회용 계정 `grader5757`, 카메라 앞에 '5757'이라고 쓴 종이를 붙여 둡니다.
- 인터넷 영상이나 샘플 이미지(bus.jpg, 공통평가 02의 intruder_demo.mp4)는 증빙으로 인정되지 않습니다. 반드시 직접 찍은 영상을 씁니다.

## 0단계. 준비 (15분)

```bash
cd ~/dev/cource_prac/mobile_web_service_project/TrackGuard

# 서버 (Python 3.12 이상, Django 6.1)
cd Service_System
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser                  # 관리자 계정
python manage.py create_device <관리자아이디> 현관캠-5757   # 출력된 export 줄을 복사해 둠
python manage.py runserver 0.0.0.0:8000

# Edge (새 터미널, 공통평가 02 때 쓰던 YOLOv5 가상환경을 그대로 써도 됨)
cd ~/dev/cource_prac/mobile_web_service_project/TrackGuard/Edge_System/yolov5
pip install -r requirements.txt
export TRACKGUARD_HOST=http://127.0.0.1:8000
export TRACKGUARD_DEVICE_KEY=tgk_....             # create_device 출력값
python detect.py --source 0 --view-img             # 웹캠, 창에 track ID · ROI 가 그려짐
```

Android: Android Studio로 `Client_System` 열기 → 에뮬레이터 실행 → 메뉴 > 로그인·설정 → 서버 `http://10.0.2.2:8000`, 관리자 계정으로 로그인.
**첫 빌드에서 오류가 나면 그대로 캡처해 두세요.** 24쪽 '문제 해결 기록'의 가장 좋은 재료입니다.

## 1단계. 영상 촬영 (20분, 친구 1명 필요)

휴대폰을 현관(또는 방문) 쪽에 고정하고 가로로 찍습니다. 파일은 `Edge_System/yolov5/data/videos/`에 넣습니다.
**이 폴더는 .gitignore가 mp4를 무시하므로 저장소에는 올라가지 않습니다.** 보고서와 데모용으로만 씁니다.

| 파일 이름 | 찍는 방법 | 사람 | 쓰는 곳 |
|---|---|---|---|
| `S1_stay.mp4` | 90초 동안 카메라 앞에 머물고, 15초마다 2~3초씩 뒤돌거나 손으로 몸을 가림 | 1 | 7쪽 필요성, 15쪽 F1, 27쪽 결론 |
| `S2_second.mp4` | 본인이 들어와 머무는 중 5~10초 뒤 친구가 다른 쪽에서 들어와 20초 머물다 나감 | 2 | 15쪽, 27쪽 |
| `S3_cross.mp4` | 두 사람이 화면 양쪽에서 걸어와 가운데서 엇갈려 지나감 (2~3회) | 2 | 16쪽 ID 유지 |
| `S7_passerby.mp4` | 화면 위쪽(복도)만 지나간 뒤, 10초 후 아래쪽 현관 앞에 들어와 머묾 | 1 | 18쪽 F2 |

정답 파일은 영상을 보며 들어온 시각과 나간 시각을 초 단위로 적습니다. 예: `eval/gt/S1_stay.json`, 형식은 `eval/gt/TEMPLATE.json`.

## 2단계. 측정 · 비교 (15분)

```bash
cd Edge_System/yolov5
# 같은 영상을 두 방식으로 비교 → eval/out/*.report.md, *.timeline.png
python eval/compare_methods.py --source data/videos/S1_stay.mp4 --gt eval/gt/S1_stay.json
python eval/compare_methods.py --source data/videos/S2_second.mp4 --gt eval/gt/S2_second.json
python eval/compare_methods.py --source data/videos/S7_passerby.mp4 --gt eval/gt/S7_passerby.json --roi eval/roi_example.json
```
- 7쪽 필요성: S1 결과의 '공통평가 02 쿨다운' 게시 수. 터미널 결과 화면을 캡처합니다.
- 27쪽 결론: 세 영상의 비교표 숫자와 `*.timeline.png`를 사용합니다.
- 공통평가 02 서버로 직접 보여 주려면: 공통평가 02 폴더에서 `python detect.py --source data/videos/S1_stay.mp4 --server http://127.0.0.1:8000 --username ... --password ...`를 실행하고 게시물 목록을 캡처합니다.

## 3단계. 쪽별 캡처 목록

| 쪽 | 캡처할 화면 | 보여야 할 것 |
|---|---|---|
| 9 (1-1, 1-2, 1-3, 1-4) | `detect.py --source 0 --view-img` 창 + 터미널 | 창의 `#3 person 0.87`, 터미널 `POST events/ → id=` 로그, 경로·시각 |
| 10 (2-1) | 웹 `/devices/` 장치 등록 직후 키 표시 화면 (키 일부는 가림) | 주소창, 로그인 계정 |
| 10 (2-2) | 웹 `/events/` 목록과 `/` Image Blog 게시물 | 주소창, 이벤트 1개 = 게시물 1개 |
| 10 (2-3, 2-4) | 브라우저 `/api_root/events/`, `/api_root/events/<id>/images/` (DRF 화면) | 주소창, JSON |
| 11 (3-1, 3-2, 3-3) | 앱 홈 · 타임라인 · 상세 | 에뮬레이터 상태바 시각, 장치 이름 5757 |
| 15 F1 | 적용 전 = 공통평가 02 게시물 목록, 적용 후 = `/events/` | 같은 S1 영상 |
| 16 | `pytest tests/test_trackguard.py -v` 터미널, `python eval/run_scenarios.py` 표 | 경로·시각 |
| 18 F2 | 앱 ROI 편집 화면 + Edge 터미널 '원격 설정 적용' 로그 | 앱 저장 시각과 로그 시각 차이 (5초 이내) |
| 20 F3 | 휴대폰(에뮬레이터) 알림 + 상세 화면의 `푸시 sent 1/1` | Firebase 설정 후 (아래 참고) |
| 21 단계 연결 | 한 번 실행한 같은 이벤트를 Edge 터미널 / 클라우드 `/events/<id>/` / 앱 상세에서 | 같은 track #, 같은 시각 |
| 22 사용자 시나리오 | 앱 화면 5개 (홈, 타임라인, 상세, ROI 편집, 알림) | |
| 23 커밋 이력 | 터미널 `git log --date=short --format="%h %ad %s"` | 경로·날짜 |
| 26 데모 | 아래 데모 영상 | |

## 4단계. 클라우드 배포 (21쪽, 30분)

`Service_System/README.md`의 'PythonAnywhere 배포 (FinalTerm)' 절차를 따릅니다. 기존 vyjsjs 웹앱의 Source code 경로만 TrackGuard로 바꿉니다.
조회용 계정(`grader5757`)을 만들고 `url.txt`에 적습니다. Edge는 `TRACKGUARD_HOST=https://vyjsjs.pythonanywhere.com`으로 실행합니다.

## 5단계. 푸시 (선택, P3, 20분)

1. https://console.firebase.google.com 에서 프로젝트를 만들고, Android 앱을 추가합니다(패키지 `com.example.photoviewer`).
2. 앱 설정의 값 4개를 `Client_System/local.properties`에 적습니다: `tg.fcm.appId`, `tg.fcm.apiKey`, `tg.fcm.projectId`, `tg.fcm.senderId`.
3. 프로젝트 설정 > 서비스 계정 > 새 비공개 키를 받아 **저장소 밖**에 둡니다. 서버를 `FCM_SERVICE_ACCOUNT_FILE=<경로>`로 실행합니다.
4. 안 되면 20쪽에 `push_status`(skipped/failed)를 캡처하고 '한계'에 적습니다. 우선순위상 괜찮습니다.

## 6단계. 데모 영상 (26쪽, 1~3분)

`Cmd+Shift+5`로 화면을 녹화합니다. 왼쪽에 Edge 창, 가운데에 브라우저 `/events/`, 오른쪽에 에뮬레이터를 띄웁니다.
1. 앱에서 경비 모드 ON, ROI 저장 → Edge 로그 '원격 설정 적용'
2. 카메라 앞으로 들어옴 → Edge `ENTER track #n` → 웹 목록에 '진행 중' → 앱 알림(또는 홈 알림 바)
3. 앱 상세에서 연속 프레임 넘겨보기 → 확인(Ack)
4. 나감 → `EXIT` → 웹과 앱에 '종료', 체류 시간 표시

mp4는 PowerPoint의 **삽입 > 비디오 > 파일에서 비디오**로 넣습니다. 링크는 인정되지 않습니다.
