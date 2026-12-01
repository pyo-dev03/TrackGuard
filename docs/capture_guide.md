# 보고서 캡처 · 측정 · 데모 가이드 (부담 최소판)

**영상은 혼자 찍는 1개(약 2분)**만 씁니다. 그 1개로 필요성 측정, F1·F2 증빙, 같은 영상 비교, 단계 연결, 데모를 모두 채웁니다.
쪽 번호는 `FinalTerm 보고서.pptx` 기준입니다. 빨간 기울임 글씨 칸이 채울 곳입니다.

> 포기하는 것(점수에서 조금 깎일 수 있음): 두 사람이 필요한 **S2(두 번째 사람 입장)와 S3(교차)는 실제 영상 없이** 합성 테스트(16쪽)로만 보여 줍니다.
> 친구가 30초만 도와줄 수 있다면 '두 사람이 엇갈려 지나가기' 영상 1개를 더하면 가장 효과가 큽니다. 교수님 피드백의 핵심이 교차 상황이기 때문입니다.

## 공통 규칙

- Mac 캡처는 `Cmd+Shift+4`(영역), 녹화는 `Cmd+Shift+5`. 메뉴 막대 시계와 주소창이나 터미널 경로가 같이 보이게 찍습니다.
- 5757 표시: 장치 이름 `현관캠-5757`, 카메라 앞에 '5757'을 쓴 종이를 붙입니다.

## 1. 촬영 (15분): QuickTime 웹캠 녹화 1개

QuickTime Player > 파일 > 새로운 동영상 녹화. 노트북을 책상에 두고, 휴대폰 타이머를 켜 둔 채 대본대로 움직입니다.

| 시간 | 할 일 | 보여 주는 것 |
|---|---|---|
| 0~10초 | 카메라에서 **3m 이상 떨어져** 방 안쪽을 가로질러 걷기 | ROI 밖 통행 (기존 방식은 게시, TrackGuard는 0건) |
| 10~20초 | 화면 밖에서 대기 | |
| 20~80초 | **카메라 앞 1m**로 와서 60초 머묾. **35초, 50초, 65초**에 손바닥으로 렌즈를 **1초** 가림 | 기존 방식 중복 게시, TrackGuard는 이벤트 1개 + 체류 60초 |
| 80~95초 | 화면 밖으로 나가 대기 | EXIT |
| 95~105초 | 다시 카메라 앞으로 와서 10초 머묾 | 재방문은 새 이벤트 |
| 110초 | 녹화 종료 | |

저장 위치: `TrackGuard/Edge_System/yolov5/data/videos/my_run.mp4` (QuickTime이 .mov로 저장하면 그대로 써도 됩니다).
mp4는 .gitignore 때문에 저장소에 올라가지 않습니다. 정답 파일 `eval/gt/my_run.json`은 이 대본대로 미리 만들어 두었습니다.
합성 데이터로 같은 대본을 돌려 보면 **기존 방식 6건(중복 3, 오탐 1) vs TrackGuard 2건**이 나옵니다.

## 2. 준비 + 비교 (20분)

```bash
cd ~/dev/cource_prac/mobile_web_service_project/TrackGuard/Edge_System/yolov5
pip install -r requirements.txt                   # 공통평가 02 가상환경을 그대로 써도 됨
python eval/compare_methods.py --source data/videos/my_run.mp4 --gt eval/gt/my_run.json --roi eval/roi_myrun.json
```
→ `eval/out/my_run.report.md`(표)와 `my_run.timeline.png`(그림)가 생깁니다. **이 두 파일을 저에게 보내 주시면 7쪽 필요성, 16쪽, 27쪽 결론을 채웁니다.**
터미널 결과 화면은 캡처해 두세요(7쪽, 27쪽 증빙).

## 3. 서버 + 웹 + 앱 실행 (30분, 앱 빌드 오류가 나면 더 걸림)

```bash
# 터미널 1 : 서버 (Python 3.12 이상)
cd ~/dev/cource_prac/mobile_web_service_project/TrackGuard/Service_System
python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt
python manage.py migrate && python manage.py createsuperuser
python manage.py create_device <관리자아이디> 현관캠-5757     # 출력된 export 줄 복사
python manage.py runserver 0.0.0.0:8000

# 터미널 2 : Edge (같은 영상을 실시간처럼 재생하며 서버로 전송)
cd ~/dev/cource_prac/mobile_web_service_project/TrackGuard/Edge_System/yolov5
export TRACKGUARD_HOST=http://127.0.0.1:8000
export TRACKGUARD_DEVICE_KEY=tgk_....
python detect.py --source data/videos/my_run.mp4 --view-img
```
**detect.py 실행 전에** 웹 `http://127.0.0.1:8000/devices/` > 장치 > '감시 구역(ROI)' 칸에 아래를 붙여 넣고 저장합니다. 서버 설정이 `--roi`보다 우선하기 때문입니다.
`[{"name": "현관", "points": [[0, 0.8], [1, 0.8], [1, 1], [0, 1]]}]`
Android Studio로 `Client_System` 열기 → 에뮬레이터 → 메뉴 > 로그인·설정 (`http://10.0.2.2:8000`).
**빌드 오류가 나면 화면을 캡처하고 오류 메시지를 저에게 보내 주세요.** 고치는 과정이 24쪽 '문제 해결 기록'이 됩니다.

## 4. 캡처 목록 (3단계 실행 중에 한 번에)

| 쪽 | 캡처 |
|---|---|
| 9 | detect.py 창(track ID · 빨간 박스) + 터미널 `ENTER track #n`, `POST events/ → id=` |
| 10 | 웹 `/devices/`(키 일부 가림), `/events/` 목록, `/` Image Blog, `/api_root/events/`, `/api_root/events/<id>/images/` |
| 11 · 22 | 앱 홈, 타임라인, 상세(연속 프레임), ROI 편집 |
| 15 F1 | 적용 전 = compare 결과의 기존 방식 6건, 적용 후 = `/events/` 2건 |
| 16 | `python -m pytest tests/test_trackguard.py -v` 터미널 |
| 18 F2 | 앱 ROI 편집 화면에서 저장 → Edge 터미널 '원격 설정 적용' 로그 |
| 20 F3 | 푸시를 안 하면 이벤트 상세의 `푸시 skipped`를 캡처하고 '한계'로 둠 (우선순위 P3이라 감점 작음) |
| 21 | 같은 이벤트를 Edge 터미널 / 웹 `/events/<id>/` / 앱 상세에서 |
| 23 | 터미널 `git log --date=short --format="%h %ad %s"` |

## 5. 데모 영상 (15분)

`Cmd+Shift+5`로 화면 녹화(1~3분). 왼쪽은 `detect.py --source data/videos/my_run.mp4 --view-img` 창, 가운데는 브라우저 `/events/`(10초마다 자동 새로 고침), 오른쪽은 에뮬레이터를 띄웁니다.
영상이 재생되며 ENTER → 웹 '진행 중' → 앱 타임라인 → 상세에서 Ack → EXIT 순서가 보이면 됩니다.
PowerPoint의 **삽입 > 비디오 > 파일에서 비디오**로 26쪽에 넣습니다(링크는 인정되지 않음).

## 6. 클라우드 배포 (선택, 30분)

시간이 남으면 `Service_System/README.md`의 'PythonAnywhere 배포 (FinalTerm)'를 따라 vyjsjs 웹앱을 TrackGuard로 바꿉니다.
못 하면 21쪽 단계 연결을 로컬 주소로 찍고, 결과물 목록의 서비스 URL은 기존 주소로 남깁니다(감점 가능).
