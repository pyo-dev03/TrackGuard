"""TrackGuard 서버 REST 클라이언트 + Outbox(오프라인 큐)

인증 : 사용자 ID/PW 대신 장치 보안키  'Authorization: Device <key>'
       (서버 웹 /devices/ 또는 manage.py create_device 로 발급. 서버에는 해시만 저장됨)
       키는 코드·저장소에 넣지 않고 환경변수 TRACKGUARD_DEVICE_KEY 로 전달한다.

API
  POST  /api_root/events/                 이벤트 생성 (ENTER, uid 로 멱등 처리)
  PATCH /api_root/events/{id}/            체류 갱신(STAY) · 종료(EXIT)
  POST  /api_root/events/{id}/images/     대표 사진 · 연속 프레임 업로드
  GET   /api_root/devices/me/config/      원격 설정 (ETag / If-None-Match)
  POST  /api_root/devices/me/snapshot/    최신 프레임 업로드 (앱 ROI 편집 배경)

Outbox
  이벤트 관련 요청은 먼저 outbox 폴더에 순번 파일로 기록(write-ahead)한 뒤 전송 스레드가 순서대로 보낸다.
  서버 장애 · 네트워크 단절 시 지수 백오프(1→60초)로 재시도하고, 프로그램을 다시 켜도 남은 요청을 이어서 보낸다.
  순서를 지키므로 '생성 → 갱신 → 종료'가 뒤바뀌지 않는다. uid → 서버 id 대응표는 ids.json 에 저장.
"""

import json
import os
import pathlib
import threading
import time
from datetime import datetime

import requests


def iso(ts):
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="milliseconds")


class ApiError(Exception):
    """서버가 요청을 거부(4xx) - 재시도해도 소용 없음"""


class ServerClient:
    def __init__(self, host, device_key, timeout=10, log=print):
        self.host = (host or "").rstrip("/")
        self.key = device_key or ""
        self.timeout = timeout
        self.log = log
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Device {self.key}", "Accept": "application/json"})

    def _url(self, path):
        return f"{self.host}/api_root/{path.lstrip('/')}"

    def _check(self, res):
        if res.status_code in (401, 403):
            raise ApiError(f"{res.status_code} 인증 실패 - 장치 보안키(TRACKGUARD_DEVICE_KEY)를 확인하세요: {res.text[:160]}")
        if 400 <= res.status_code < 500:
            raise ApiError(f"{res.status_code} {res.text[:300]}")
        res.raise_for_status()  # 5xx → requests.HTTPError (재시도 대상)
        return res

    # ---------------------------------------------------------------- 이벤트
    def create_event(self, payload):
        res = self._check(self.session.post(self._url("events/"), json=payload, timeout=self.timeout))
        return res.json()

    def update_event(self, event_id, payload):
        res = self._check(self.session.patch(self._url(f"events/{event_id}/"), json=payload, timeout=self.timeout))
        return res.json()

    def upload_image(self, event_id, image_path, fields, filename=None):
        with open(image_path, "rb") as f:
            res = self._check(
                self.session.post(
                    self._url(f"events/{event_id}/images/"),
                    data=fields,
                    files={"image": (filename or pathlib.Path(image_path).name, f, "image/jpeg")},
                    timeout=self.timeout,
                )
            )
        return res.json()

    # ---------------------------------------------------------------- 장치
    def get_config(self, etag=None):
        """(status, config, etag) - 304 이면 config 는 None"""
        headers = {"If-None-Match": etag} if etag else {}
        res = self.session.get(self._url("devices/me/config/"), headers=headers, timeout=self.timeout)
        if res.status_code == 304:
            return 304, None, etag
        self._check(res)
        return res.status_code, res.json(), res.headers.get("ETag")

    def upload_snapshot(self, jpeg_bytes, captured_at):
        res = self.session.post(
            self._url("devices/me/snapshot/"),
            data={"captured_at": iso(captured_at)},
            files={"image": ("snapshot.jpg", jpeg_bytes, "image/jpeg")},
            timeout=self.timeout,
        )
        return self._check(res).json()


class Outbox:
    """순서가 보장되는 영속 요청 큐 (전송 스레드 1개)"""

    def __init__(self, client, folder="outbox", log=print):
        self.client = client
        self.dir = pathlib.Path(folder)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.log = log
        self.ids_path = self.dir / "ids.json"
        try:
            self.ids = json.loads(self.ids_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.ids = {}
        existing = sorted(self.dir.glob("op-*.json"))
        self._seq = int(existing[-1].stem.split("-")[1]) if existing else 0
        self._cv = threading.Condition()
        self._stop = threading.Event()
        self.stats = {"sent": 0, "retried": 0, "dropped": 0}
        self.online = None
        if existing:
            self.log(f"outbox: 이전 실행에서 보내지 못한 요청 {len(existing)}건을 이어서 전송")
        self._worker = threading.Thread(target=self._loop, name="trackguard-outbox", daemon=True)
        self._worker.start()

    # ---------------------------------------------------------------- 넣기
    def put(self, op, payload, jpeg_bytes=None):
        with self._cv:
            self._seq += 1
            stem = f"op-{self._seq:08d}"
            item = {"op": op, "payload": payload}
            if jpeg_bytes is not None:
                (self.dir / f"{stem}.jpg").write_bytes(jpeg_bytes)
                item["image"] = f"{stem}.jpg"
            tmp = self.dir / f"{stem}.tmp"
            tmp.write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.dir / f"{stem}.json")  # 원자적 기록 : 반쯤 쓴 파일을 보내지 않음
            self._cv.notify()

    def pending(self):
        return len(list(self.dir.glob("op-*.json")))

    # ---------------------------------------------------------------- 전송
    def _next(self):
        files = sorted(self.dir.glob("op-*.json"))
        return files[0] if files else None

    def _remove(self, path, item):
        path.unlink(missing_ok=True)
        if item and item.get("image"):
            (self.dir / item["image"]).unlink(missing_ok=True)

    def _send(self, item):
        op, p = item["op"], item["payload"]
        if op == "create":
            body = self.client.create_event(p)
            self.ids[p["uid"]] = body["id"]
            self.ids_path.write_text(json.dumps(self.ids), encoding="utf-8")
            return f"POST events/ → id={body['id']} push={body.get('push_status', '-')}"
        event_id = self.ids.get(p["uid"])
        if event_id is None:
            raise ApiError(f"uid {p['uid'][:8]} 의 서버 id 없음 (생성 요청이 거부됨)")
        if op == "update":
            fields = {k: v for k, v in p.items() if k != "uid"}
            self.client.update_event(event_id, fields)
            return f"PATCH events/{event_id}/ {fields.get('status', '')} dwell={fields.get('dwell_sec')}"
        if op == "image":
            fields = {k: v for k, v in p.items() if k != "uid"}
            fields["detections"] = json.dumps(fields.get("detections") or [], ensure_ascii=False)
            name = f"ev{event_id}_{p['uid'][:6]}_{p['frame_index']}.jpg"
            self.client.upload_image(event_id, self.dir / item["image"], fields, name)
            return f"POST events/{event_id}/images/ frame={p['frame_index']} cover={p['is_cover']}"
        raise ApiError(f"unknown op {op}")

    def _loop(self):
        attempt = 0
        while not self._stop.is_set():
            with self._cv:
                path = self._next()
                if path is None:
                    self._cv.wait(timeout=1.0)
                    continue
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._remove(path, None)
                continue
            try:
                msg = self._send(item)
                self._remove(path, item)
                self.stats["sent"] += 1
                if self.online is not True:
                    self.log("서버 연결됨")
                self.online = True
                attempt = 0
                self.log(msg)
            except ApiError as e:
                self.stats["dropped"] += 1
                self.log(f"요청 거부 → 폐기: {e}")
                self._remove(path, item)
            except (requests.RequestException, OSError) as e:
                self.stats["retried"] += 1
                delay = min(60, 2**attempt)
                attempt += 1
                if self.online is not False:
                    self.log(f"서버 연결 실패 ({type(e).__name__}) → outbox 보관, {delay}s 후 재시도 (대기 {self.pending()}건)")
                self.online = False
                self._stop.wait(delay)

    def close(self, wait=10.0):
        end = time.time() + wait
        while self.pending() and time.time() < end and self.online is not False:
            time.sleep(0.2)
        self._stop.set()
        with self._cv:
            self._cv.notify_all()
        self._worker.join(timeout=3)
        left = self.pending()
        self.log(f"outbox 종료: sent={self.stats['sent']} retried={self.stats['retried']} "
                 f"dropped={self.stats['dropped']} 남은 요청={left}" + (" (다음 실행 때 재전송)" if left else ""))


def env(name, default=""):
    return os.environ.get(name, default)
