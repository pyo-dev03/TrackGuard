# TrackGuard: 동일 객체 추적 기반 이벤트형 침입 관제 시스템

모바일/웹서비스 프로젝트 **FinalTerm** · 2022105757 표정수

- 서비스 URL : https://vyjsjs.pythonanywhere.com/ (조회용 계정은 `url.txt`)
- 보고서 : `FinalTerm 보고서.pptx`

ch08 기본 시스템은 프레임마다 객체 수가 0→1 이 되면 게시하고, 공통평가 02는 여기에 연속 프레임 확인과 쿨다운을 더했습니다.
둘 다 "어떤 클래스가 보이는가"만 보기 때문에 한 사람이 머무는 동안 게시가 반복되거나, 쿨다운 중에 들어온 다른 사람을 놓칩니다.
TrackGuard는 검출된 객체마다 **track ID** 를 붙여 **객체 1개 = 이벤트 1개 (ENTER → STAY → EXIT)** 로 기록하고, 지정한 구역(ROI) 안에 들어온 경우만 이벤트로 만듭니다.

## 폴더 구조

```
Root
 ├─ Edge_System/yolov5/          YOLOv5 + TrackGuard
 │    ├─ detect.py               검출 → 추적 → 이벤트 전송 (수정한 원본 파일, # added 표시)
 │    ├─ changedetection.py      공통평가 02 방식 (--legacy 비교용)
 │    ├─ trackguard/             FinalTerm 신규 코드 (추적기 · ROI · 이벤트 · 서버 연동 · 원격 설정)
 │    ├─ eval/                   같은 영상으로 ch08 · 공통평가 02 · TrackGuard 비교, S1~S8 시나리오
 │    └─ tests/test_trackguard.py
 ├─ Service_System/              Django
 │    ├─ blog/                   Image Blog (공통평가 01·02), REST 라우터 /api_root/
 │    ├─ monitor/                FinalTerm : 이벤트 · 장치 · 원격 설정 · 스냅샷 · FCM 푸시 · 웹 화면
 │    └─ mysite/                 설정, 로그인 사용자만 볼 수 있는 사진 경로 (protected_media.py)
 ├─ Client_System/               Android Native App (Java)
 ├─ FinalTerm 보고서.pptx
 └─ url.txt                      서비스 URL, 소스코드 git 주소, 조회용 계정
```

## 구현 기능

### 요구조건

| 요구조건 | 구현 | 위치 |
|---|---|---|
| 1-1 YOLOv5 pretrained | yolov5s.pt (MS COCO) | `Edge_System/yolov5/detect.py` |
| 1-2 COCO 80 클래스 | 80종 검출, 이벤트 대상 클래스는 앱 · 웹에서 선택 | `trackguard/config.py` `DeviceConfig` |
| 1-3 동일 객체 Change Detection | 다중 객체 추적기, 새 track ID = 변화 | `trackguard/tracker.py` `MultiObjectTracker.update()` |
| 1-4 게시용 REST API 사용 | 이벤트 POST · PATCH, 사진 POST (장치 보안키, 실패 시 Outbox 재전송) | `trackguard/client.py` |
| 2-1 보안키 로그인 | 사용자 Token 로그인 + 장치 보안키 (SHA-256 해시 저장, 재발급 · 폐기) | `monitor/authentication.py`, `monitor/models.py` |
| 2-2 Image Blog 및 관리 | 기존 블로그 유지, 이벤트 1개 = 게시물 1개, 이벤트 · 장치 관리 웹 | `monitor/services.py`, `monitor/views.py` |
| 2-3 게시용 REST API 제공 | `/api_root/Post/` 유지 + `/api_root/events/` | `monitor/api.py` `EventViewSet` |
| 2-4 이미지 목록 · 획득 API | 이벤트 목록 (필터 · 커서 페이지), 이벤트별 사진 목록 · 획득 | `monitor/api.py` `list()`, `images()` |
| 3-1 Image list view | 이벤트 타임라인 (썸네일, 상태 배지, 무한 스크롤) | `Client_System/.../EventsActivity.java` |
| 3-2 목록 · 획득 API 사용 | 타임라인 · 상세 · 홈 요약 | `EventsActivity`, `EventDetailActivity`, `HomeActivity` |
| 3-3 사용자 시나리오 · UI | 경비 설정 → 침입 알림 → 상세 확인 → 확인 처리 | `HomeActivity`, `DeviceSettingsActivity`, `RoiEditorActivity`, `EventDetailActivity` |

### 자유 기능

| 번호 | 기능 | 해결하는 문제 | 주요 파일 |
|---|---|---|---|
| F1 | 동일 객체 추적 기반 이벤트 (ENTER → STAY → EXIT, 체류 시간, 대표 사진 + 연속 프레임) | 머무는 동안 반복 게시, 쿨다운 중 다른 사람 누락 | `trackguard/tracker.py`, `events.py`, `monitor/models.py`, `EventsActivity`, `EventDetailActivity`, `FrameView` |
| F2 | ROI 구역 판정 (발 위치) + 원격 설정 (경비 모드 · 스케줄 · 대상 클래스 · ROI) | 화면 전체 감시로 인한 오탐, 설정을 바꾸려면 Edge 재실행 | `trackguard/config.py`, `sync.py`, `monitor/config.py`, `RoiEditorActivity`, `RoiView`, `DeviceSettingsActivity` |
| F3 | FCM 푸시 알림 (알림 탭 → 이벤트 상세) | 앱을 열어야만 침입 확인 | `monitor/push.py`, `Push.java`, `TgMessagingService.java` |

추적기 : IoU + 중심 거리 + 색 히스토그램 비용을 헝가리안 알고리즘으로 매칭 (2단계), 3프레임 연속이면 확정, 2초까지 가려져도 같은 ID 유지.
원격 설정 : Edge 가 5초마다 설정을 가져오고, 바뀌지 않았으면 서버가 ETag 로 304 응답.
푸시 : Firebase 를 쓸 수 없으면 서버는 `push_status` 에 `skipped` / `failed` 를 남기고, 앱은 홈 화면 10초 폴링으로 새 이벤트를 알려 줍니다.

## 측정 결과

### 직접 찍은 영상 (`my_run.mov`, 116초, 실제 방문 4번)

세 방식에 같은 YOLOv5 검출 결과를 넣고 정답 방문과 맞춰 셌습니다 (`eval/compare_methods.py`).

| 방식 | 게시(이벤트) | 정상 | 중복 | 누락 | 오탐 |
|---|---|---|---|---|---|
| ch08 기본 시스템 | 143 | 4 | 118 | 0 | 21 |
| 공통평가 02 쿨다운 | 5 | 3 | 2 | 1 | 0 |
| TrackGuard | 4 | 4 | 0 | 0 | 0 |

### 가림 · 교차 시나리오 (합성, 시드 5개 평균, `eval/run_scenarios.py`)

| 시나리오 | 정답 방문 | 기존 게시 | 기존 중복 | 기존 누락 | 기존 오탐 | TG 이벤트 | TG 중복 | TG 누락 | TG 오탐 | ID 전환 |
|---|---|---|---|---|---|---|---|---|---|---|
| S1 장시간 체류 중 잠깐씩 가려짐 | 1 | 5 | 4 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |
| S2 첫 사람이 머무는 중 두 번째 사람 입장 | 2 | 1 | 0 | 1 | 0 | 2 | 0 | 0 | 0 | 0 |
| S3 두 사람 교차 (뒤쪽 사람 1.6초 가림) | 2 | 1 | 0 | 1 | 0 | 2 | 0 | 0 | 0 | 0 |
| S3c 마주친 뒤 되돌아감 | 2 | 1 | 0 | 1 | 0 | 2 | 0 | 0 | 0 | 0 |
| S4 기둥 뒤로 1.6초 가려짐 | 1 | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |
| S4b 기둥 뒤로 4초 가려짐 (한계) | 1 | 1 | 0 | 0 | 0 | 2 | 1 | 0 | 0 | 1 |
| S5 퇴장 후 20초 뒤 재진입 | 2 | 2 | 0 | 0 | 0 | 2 | 0 | 0 | 0 | 0 |
| S6 한 프레임 오검출 20회 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| S7 ROI 밖 통행인 후 ROI 안 침입 | 1 | 2 | 0 | 0 | 1 | 1 | 0 | 0 | 0 | 0 |
| S8 ROI 경계에서 서성임 | 1 | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |
| **합계** | **13** | **15** | **4** | **3** | **1** | **14** | **1** | **0** | **0** | **1** |

중복 4 → 1, 누락 3 → 0, 오탐 1 → 0. 남은 1건(S4b)은 가림 허용 시간 2초를 넘는 한계 사례입니다.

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

웹 : `/` Image Blog, `/events/` 이벤트, `/devices/` 장치 등록 · 설정 · ROI 그리기, `/api_root/` REST API

### 2) Edge System

```bash
cd Edge_System/yolov5
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
export TRACKGUARD_HOST=http://127.0.0.1:8000            # 배포 서버면 https://vyjsjs.pythonanywhere.com
export TRACKGUARD_DEVICE_KEY=<create_device 가 출력한 키>
python detect.py --source 0 --view-img                   # 웹캠 → 이벤트 전송
python detect.py --source <영상 파일> --offline            # 서버 없이 runs/trackguard 에 기록
```

주요 옵션 : `--max-age-sec 2` (가림 허용), `--min-hits 3`, `--exit-sec 2`, `--tg-conf 0.4`, `--roi <json>`, `--no-appearance`, `--no-remote-config`, `--legacy` (공통평가 02 방식)

### 3) Client System

Android Studio 로 `Client_System` 을 열어 실행 → 메뉴 > 로그인 · 설정에서 서버 주소와 계정 입력.
푸시를 쓰려면 `Client_System/local.properties` (커밋하지 않음)에 Firebase 값을 넣습니다. 없으면 푸시만 꺼지고 나머지는 동작합니다.

```
tg.fcm.appId=...
tg.fcm.apiKey=...
tg.fcm.projectId=...
tg.fcm.senderId=...
```

### 필요한 환경변수 (값은 저장소에 넣지 않음)

| 이름 | 위치 | 설명 |
|---|---|---|
| `TRACKGUARD_HOST` | Edge | 서버 주소 |
| `TRACKGUARD_DEVICE_KEY` | Edge | 장치 보안키 |
| `DJANGO_SECRET_KEY` | Service | 운영 비밀키 (`DJANGO_DEBUG=0` 이면 필수) |
| `DJANGO_DEBUG` | Service | 운영은 `0` |
| `DJANGO_ALLOWED_HOSTS` | Service | 추가 호스트 (쉼표 구분, 선택) |
| `FCM_SERVICE_ACCOUNT_FILE` 또는 `FCM_SERVICE_ACCOUNT_JSON` | Service | FCM 서비스 계정 (선택, 없으면 푸시 건너뜀) |

## 테스트

```bash
cd Edge_System/yolov5
python -m pytest tests/test_trackguard.py       # 23개 : 추적 · 교차 · 가림 · ROI · 이벤트 · 스케줄
python eval/run_scenarios.py                    # S1~S8 비교표 (YOLOv5 불필요)
python eval/compare_methods.py --source <영상> --gt <정답 json> --roi <ROI json>   # 세 방식 비교

cd Service_System
python manage.py test                           # 187개 (monitor 40개 포함)
```

## REST API (FinalTerm 추가분)

| Method | URL | 호출자 | 설명 |
|---|---|---|---|
| POST | `/api-token-auth/` | 앱 | 로그인 → Token (IP 당 분당 10회 제한) |
| GET | `/api_root/events/?status=&unacked=1&label=&device=&date=&since=&page_size=` | 앱 | 이벤트 목록 (커서 페이지) |
| GET | `/api_root/events/summary/` | 앱 | 진행 중 · 미확인 · 오늘 · 최신 id |
| GET | `/api_root/events/{id}/` · `/api_root/events/{id}/images/` | 앱 | 상세 · 사진 목록 (원본 / 썸네일, 박스 좌표) |
| POST | `/api_root/events/` | Edge | ENTER (uid 로 중복 방지 : 재전송해도 1건, 푸시 1회) |
| PATCH | `/api_root/events/{id}/` | Edge | STAY · EXIT |
| POST | `/api_root/events/{id}/images/` | Edge | 대표 사진 · 연속 프레임 |
| POST | `/api_root/events/{id}/ack/` | 앱 | 확인 처리 |
| GET · POST · DELETE | `/api_root/devices/` | 앱 | 장치 목록 · 등록 (키 1회 표시) · 삭제 |
| POST | `/api_root/devices/{id}/rotate_key/` | 앱 | 장치 보안키 재발급 |
| GET · PUT · PATCH | `/api_root/devices/{id 또는 me}/config/` | 앱 · Edge | 원격 설정 (ETag → 304) |
| GET · POST | `/api_root/devices/{id 또는 me}/snapshot/` | 앱 · Edge | ROI 편집용 배경 사진 |
| POST | `/api_root/devices/{id}/snapshot/request/` | 앱 | 새 배경 사진 요청 |
| POST · DELETE | `/api_root/push-tokens/` | 앱 | FCM 토큰 등록 · 해제 |

인증 헤더 : 앱은 `Authorization: Token <key>`, Edge 는 `Authorization: Device <key>`.
업로드 사진(`/media/...`)은 로그인한 소유자만 볼 수 있습니다.

## 외부 코드와 라이선스

- `Edge_System/yolov5/` : [ultralytics/yolov5](https://github.com/ultralytics/yolov5) (AGPL-3.0). 수정한 원본 파일은 `detect.py` 뿐이고, `changedetection.py`, `trackguard/`, `eval/`, `tests/test_trackguard.py` 를 추가했습니다.
- `Service_System/blog`, `Client_System` 의 기존 부분 : 공통평가 01 · 02 본인 코드
