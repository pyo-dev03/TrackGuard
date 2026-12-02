# TrackGuard: 동일 객체 추적 기반 이벤트형 침입 관제 시스템

모바일/웹서비스 프로젝트 **FinalTerm** · 2022105757 표정수

공통평가 02([PhotoBlog-IntruderDetection](https://github.com/pyo-dev03/PhotoBlog-IntruderDetection))를 실제로 운용하며 확인한 한계에서 출발했습니다.
공통평가 02는 **클래스 출현(person 0→1)과 쿨다운**으로 게시했습니다. TrackGuard는 **객체마다 track ID를 붙이고 '객체 1개 = 이벤트 1개'**로 기록합니다.

```
Root
 ├─ Edge_System/yolov5/      YOLOv5 + TrackGuard (추적기 · ROI · 이벤트 · 서버 연동)
 │    ├─ trackguard/         FinalTerm 신규 코드
 │    ├─ eval/               기존 방식 vs TrackGuard 같은 영상 비교 도구
 │    └─ tests/test_trackguard.py   가림 · 교차 시나리오 테스트
 ├─ Service_System/          Django (blog: 기존 Image Blog, monitor: FinalTerm 이벤트 · 장치 · 푸시)
 ├─ Client_System/           Android Native App (Java)
 ├─ docs/oral_prep.md        구두 확인 준비 (설명 순서 · 핵심 코드 · 예상 질문)
 ├─ FinalTerm 보고서.pptx     (제출 시 추가)
 └─ url.txt                  서비스 URL, 저장소 주소, 조회용 계정
```

## 교수님 피드백 반영

| 피드백 | 반영 |
|---|---|
| 가림·교차 상황에서 ID가 유지되는지 확인하는 테스트 시나리오 | 아래 [가림·교차 테스트 시나리오](#가림교차-테스트-시나리오): S1~S8 시나리오(교차, 되돌아감, 가림, 긴 가림 한계, 재진입, 오검출, ROI). 합성 데이터로 시드 5개 반복, **ID 전환 횟수**를 자동 측정(`tests/test_trackguard.py`). 직접 촬영한 영상(`my_run.mov`)으로도 비교 |
| 기존 쿨다운 방식 대비 중복 게시·누락이 얼마나 줄었는지 같은 영상으로 비교 | `eval/compare_methods.py`: YOLOv5 검출을 한 번만 하고 캐시한 뒤, **같은 검출 결과**를 공통평가 02 로직(`trackguard/legacy.py`, 원본 `changedetection.py`의 판단부를 영상 시각 기준으로 재현)과 TrackGuard에 넣어 중복·누락·오탐을 표와 타임라인 그림으로 출력 |
| 원격 제어와 푸시까지 범위가 넓으니 우선순위 | 아래 [우선순위](#우선순위): **P1 추적·이벤트(F1) → P2 ROI·원격 설정(F2) → P3 푸시(F3)**. 아래 단계가 실패해도 위 단계는 동작(푸시가 없으면 앱 폴링으로 대체) |

### 가림·교차 테스트 시나리오

같은 검출 입력을 두 방식(공통평가 02 쿨다운, TrackGuard)에 넣고, 사람마다 정답 ID로 ID 전환 횟수를 셉니다. 시드 5개 평균 (`python eval/run_scenarios.py`, `python -m pytest tests/test_trackguard.py`).

| 시나리오 | 정답 방문 | 기존 게시 | 기존 중복 | 기존 누락 | 기존 오탐 | TG 이벤트 | TG 중복 | TG 누락 | TG 오탐 | ID 전환 |
|---|---|---|---|---|---|---|---|---|---|---|
| S1 장시간 체류 중 잠깐씩 가려짐 | 1 | 5 | 4 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |
| S2 첫 사람이 머무는 중 두 번째 사람 입장 | 2 | 1 | 0 | 1 | 0 | 2 | 0 | 0 | 0 | 0 |
| S3 두 사람 교차 (뒤쪽 사람 1.6초 가림) | 2 | 1 | 0 | 1 | 0 | 2 | 0 | 0 | 0 | 0 |
| S3c 마주친 뒤 되돌아감 (예측과 반대 방향) | 2 | 1 | 0 | 1 | 0 | 2 | 0 | 0 | 0 | 0 |
| S4 기둥 뒤로 1.6초 가려짐 | 1 | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |
| S4b 기둥 뒤로 4초 가려짐 (한계) | 1 | 1 | 0 | 0 | 0 | 2 | 1 | 0 | 0 | 1 |
| S5 퇴장 후 20초 뒤 재진입 | 2 | 2 | 0 | 0 | 0 | 2 | 0 | 0 | 0 | 0 |
| S6 한 프레임 오검출 20회 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| S7 ROI 밖 통행인 후 ROI 안 침입 | 1 | 2 | 0 | 0 | 1 | 1 | 0 | 0 | 0 | 0 |
| S8 ROI 경계에서 서성임 | 1 | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |
| **합계** | **13** | **15** | **4** | **3** | **1** | **14** | **1** | **0** | **0** | **1** |

- 합성: **중복 게시 4 → 1 (75% 감소), 누락 3 → 0, 오탐 1 → 0**. 남은 중복 1건은 일부러 넣은 한계 사례 S4b입니다(`--max-age-sec 5`로 해결, 대신 같은 자리에 들어온 다른 사람이 이전 ID를 이어받을 위험이 커짐).
- 직접 촬영한 영상 `my_run.mov` (116초, 혼자: 구역 밖 대기, 51초 체류 중 렌즈 가림 2회, 재방문, 실제 방문 4번): ch08 기본 시스템 **게시 143건 (같은 방문 중복 118, 물건 · 방문 밖 21)** → 공통평가 02 **5건 (중복 2, 누락 1)** → TrackGuard **이벤트 4건 (4건 모두 정상)**. 세 방식에 같은 YOLOv5 검출 결과를 넣어 비교 (`compare_methods.py`).
  이 영상에서 렌즈 가림 뒤 ID가 나뉘는 문제를 찾아 고쳤습니다(커밋 `3d2749e`, 낮은 신뢰도 검출은 속도·외형을 갱신하지 않음, 외형 기준 0.7 → 0.85).
- 두 사람이 필요한 S2·S3은 실제 영상 없이 합성 테스트로만 확인했습니다.

```bash
cd Edge_System/yolov5
python eval/compare_methods.py --source data/videos/my_run.mov --gt eval/gt/my_run.json --roi eval/roi_myrun.json
```

### 우선순위

| 순위 | 자유 기능 | 해결하는 문제 | 의존 관계 | 없으면 |
|---|---|---|---|---|
| **P1 필수** | F1 동일 객체 추적 기반 이벤트 | ① 중복 게시, ② 감지 누락 | 모든 기능의 바탕 | FinalTerm의 핵심이 없음 |
| **P2 중요** | F2 ROI 구역 판정 + 원격 설정 | ③ 오탐, ④ 원격 제어 불가 | F1 이벤트 위에서 동작 | 화면 전체 감시, 설정은 명령행 인자 |
| **P3 선택** | F3 푸시 알림 (FCM) | ⑤ 대응 지연 | F1 이벤트 생성 시점에 발송 | 앱 홈 10초 폴링 + 새 이벤트 알림 바로 대체 |

푸시는 외부 의존(Firebase, PythonAnywhere 무료 계정의 외부 접속 허용 목록)이 커서 마지막에 두었습니다. 실패하면 서버가 `push_status`에 `skipped`/`failed`를 기록하고 나머지는 그대로 동작합니다.

## 요구조건 대응표

| 요구조건 | 구현 | 구현 위치 (저장소 기준) |
|---|---|---|
| 1-1 YOLOv5 pretrained | yolov5s.pt (MS COCO) | `Edge_System/yolov5/detect.py` `run()` (DetectMultiBackend) |
| 1-2 COCO 80 클래스 | 80종 검출 후 대상 클래스는 앱/웹에서 선택 | `detect.py` → `trackguard/config.py` `DeviceConfig.watches()` |
| 1-3 한 종류 객체를 동일 객체로 Change Detection (대체) | 다중 객체 추적기: 새 track ID = 변화 | `trackguard/tracker.py` `MultiObjectTracker.update()` |
| 1-4 게시용 REST API 사용 | 이벤트 POST/PATCH, 이미지 POST (장치 보안키) | `trackguard/client.py` `ServerClient`, `Outbox._send()` |
| 2-1 보안키 로그인 | 사용자 Token 로그인 유지 + 장치 보안키(해시 저장, 재발급·폐기) | `Service_System/monitor/authentication.py` `DeviceKeyAuthentication`, `monitor/models.py` `Device.issue_key()` |
| 2-2 Image Blog 및 관리 | 기존 블로그 유지 + 이벤트 1개 = 게시물 1개 연결, 이벤트·장치 관리 웹 | `monitor/services.py` `attach_blog_post()`, `monitor/views.py` |
| 2-3 게시용 REST API 제공 | `/api_root/Post/` 유지 + `/api_root/events/` | `monitor/api.py` `EventViewSet.create()` · `partial_update()` |
| 2-4 이미지 목록·획득 API (신규) | 이벤트 목록(필터·커서 페이지), 이벤트 이미지 목록·획득 | `monitor/api.py` `EventViewSet.list()`, `images()` |
| 3-1 Image list view | 이벤트 타임라인 (썸네일, 상태 배지, 무한 스크롤) | `Client_System/.../EventsActivity.java` |
| 3-2 목록·획득 API 사용 (신규) | 타임라인 · 상세 · 홈 요약 | `EventsActivity.loadFirst()/loadMore()`, `EventDetailActivity.load()` |
| 3-3 사용자 시나리오·UI (신규) | 경비 설정 → 침입 알림 → 확인 | `HomeActivity`, `EventDetailActivity`, `RoiEditorActivity`, `DeviceSettingsActivity` |

## 자유 기능 (최대 3개)

| 번호 | 기능 | 해결하는 문제 | 관련 시스템 | 새로 작성한 파일 |
|---|---|---|---|---|
| F1 | 동일 객체 추적 기반 이벤트 (ENTER→STAY→EXIT, 체류 시간, 대표 사진 + 연속 프레임) | 머무는 동안 쿨다운마다 중복 게시, 쿨다운 중 다른 사람 누락 | Edge / Service / Client | `trackguard/tracker.py`, `events.py`, `monitor/models.py`(Event, EventImage), `EventsActivity`, `EventDetailActivity`, `FrameView` |
| F2 | ROI 구역 침입 판정 + 원격 설정 (경비 모드·스케줄·대상 클래스·ROI) | 화면 전체 감시로 인한 오탐, 설정 변경 시 Edge 재실행 | Edge / Service / Client | `trackguard/config.py`, `sync.py`, `monitor/config.py`, `api.py`(config, snapshot), `RoiEditorActivity`, `RoiView`, `DeviceSettingsActivity` |
| F3 | 푸시 알림 (FCM, 알림 탭 → 이벤트 상세) | 앱을 열어야만 감지 확인 | Service / Client | `monitor/push.py`, `Push.java`, `TgMessagingService.java` |

## 실행

### 1) Service System

```bash
cd Service_System
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py create_device <username> front-cam     # 장치 보안키 발급 (한 번만 표시)
python manage.py runserver
```
웹: `/events/` 이벤트, `/devices/` 장치 등록·설정·ROI 그리기, `/` Image Blog, `/api_root/` REST API

### 2) Edge System

```bash
cd Edge_System/yolov5
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
export TRACKGUARD_HOST=http://127.0.0.1:8000           # 또는 https://<id>.pythonanywhere.com
export TRACKGUARD_DEVICE_KEY=<create_device 가 출력한 키>
python detect.py --source 0 --view-img                  # 웹캠 → 이벤트 전송 (설정은 서버에서 5초마다 동기화)
python detect.py --source my_video.mp4 --offline        # 서버 없이 runs/trackguard 에 기록
python detect.py --source 0 --legacy --server ... --username ... --password ...   # 공통평가 02 방식 (비교용)
```
주요 옵션: `--max-age-sec 2`(가림 허용), `--min-hits 3`, `--exit-sec 2`, `--roi eval/roi_example.json`, `--no-appearance`

### 3) Client System

Android Studio로 `Client_System` 열기 → 실행 → 메뉴 > 로그인·설정에서 서버 주소와 계정 입력.
푸시를 쓰려면 `Client_System/local.properties`(커밋 안 됨)에 Firebase 값을 넣습니다. 없으면 푸시만 꺼집니다.
```
tg.fcm.appId=...   tg.fcm.apiKey=...   tg.fcm.projectId=...   tg.fcm.senderId=...
```

### 필요한 환경변수 (값은 저장소에 넣지 않음)

| 이름 | 위치 | 설명 |
|---|---|---|
| `TRACKGUARD_HOST` | Edge | 서버 주소 |
| `TRACKGUARD_DEVICE_KEY` | Edge | 장치 보안키 |
| `DJANGO_SECRET_KEY` | Service | 운영 비밀키 (`DJANGO_DEBUG=0` 이면 필수, 없으면 서버가 시작 안 함) |
| `DJANGO_DEBUG` | Service | 운영은 `0` |
| `DJANGO_ALLOWED_HOSTS` | Service | 추가 호스트 (쉼표 구분, 선택) |
| `FCM_SERVICE_ACCOUNT_FILE` 또는 `FCM_SERVICE_ACCOUNT_JSON` | Service | FCM 서비스 계정 (선택, 없으면 푸시 건너뜀) |

## 테스트

```bash
cd Edge_System/yolov5 && python -m pytest tests/test_trackguard.py     # 22개: 추적·교차·가림·ROI·이벤트·스케줄
python eval/run_scenarios.py                                            # S1~S8 비교표 (YOLOv5 불필요)
cd Service_System && python manage.py test                              # 186개 (FinalTerm monitor 40개 · 사진 접근 제어 포함, Edge 실서버 연동 2개)
```

## REST API (FinalTerm 추가분)

| Method | URL | 호출자 | 설명 |
|---|---|---|---|
| GET | `/api_root/events/?status=&unacked=1&label=&device=&date=&since=&page_size=` | 앱 | 이벤트 목록 (커서 페이지 `{next, results}`) |
| GET | `/api_root/events/summary/` | 앱 | 진행 중 · 미확인 · 오늘 · 최신 id |
| GET | `/api_root/events/{id}/` · `/images/` | 앱 | 상세 · 이미지 목록(원본/썸네일 URL, 정규화 박스) |
| POST | `/api_root/events/` | Edge | ENTER (uid 멱등: 재전송해도 1건, 푸시 1회) |
| PATCH | `/api_root/events/{id}/` | Edge | STAY · EXIT |
| POST | `/api_root/events/{id}/images/` | Edge | 대표 사진 · 연속 프레임 |
| POST | `/api_root/events/{id}/ack/` | 앱 | 확인 처리 |
| GET/POST | `/api_root/devices/` | 앱 | 장치 목록 · 등록(키 1회 표시) |
| GET/PUT/PATCH | `/api_root/devices/{id or me}/config/` | 앱 · Edge | 원격 설정 (ETag → 304) |
| GET/POST | `/api_root/devices/{id or me}/snapshot/` · `snapshot/request/` | 앱 · Edge | ROI 편집 배경 |
| POST/DELETE | `/api_root/push-tokens/` | 앱 | FCM 토큰 |

인증 헤더: 앱은 `Authorization: Token <key>`, Edge는 `Authorization: Device <key>`

## 외부 코드와 라이선스

- `Edge_System/yolov5/`: [ultralytics/yolov5](https://github.com/ultralytics/yolov5) (AGPL-3.0). 첫 커밋에서 원본 그대로 가져왔습니다.
  수정한 파일은 `detect.py`(`# added` 표시)뿐이고, 추가한 것은 `changedetection.py`(공통평가 02), `trackguard/`, `eval/`, `tests/test_trackguard.py`입니다.
- `Service_System/blog`, `Client_System`의 기존 부분: 공통평가 01·02 본인 코드
