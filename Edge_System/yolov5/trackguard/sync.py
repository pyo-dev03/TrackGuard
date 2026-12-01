"""원격 설정 동기화 (앱 → 서버 → Edge) - FinalTerm F2

공통평가 02 에서는 감지 대상 · 민감도를 바꾸려면 Edge PC 에서 명령행 인자를 바꿔 다시 실행해야 했다.
ConfigSync 는 poll_sec 초마다 GET /api_root/devices/me/config/ 를 If-None-Match(ETag) 로 조회한다.
  - 바뀐 것이 없으면 서버는 304 (본문 없음) → 트래픽 최소
  - 바뀌었으면 새 설정을 on_change 콜백으로 넘겨 재시작 없이 적용
  - 마지막 설정은 파일로 저장 → 서버에 닿지 않는 상태로 켜져도 직전 설정으로 동작
조회 요청 자체가 서버에 '장치 온라인(last_seen)' 신호가 된다.

스냅샷 : 앱의 ROI 편집 화면 배경으로 쓸 최신 프레임.
  snapshot_interval 초마다, 또는 앱이 '새로 고침'을 눌러 config.snapshot_requested_at 이 바뀌면 업로드한다.
"""

import json
import pathlib
import threading
import time

import requests

from .client import ApiError
from .config import DeviceConfig


class ConfigSync:
    def __init__(self, client, on_change, cache_path, poll_sec=5.0, snapshot_interval=300.0, log=print):
        self.client = client
        self.on_change = on_change
        self.cache_path = pathlib.Path(cache_path)
        self.poll_sec = float(poll_sec)
        self.snapshot_interval = float(snapshot_interval)
        self.log = log
        self.etag = None
        self.config = None
        self._stop = threading.Event()
        self._snapshot_lock = threading.Lock()
        self._snapshot = None  # (jpeg_bytes, ts)
        self.need_snapshot = True  # 시작 직후 1장
        self._last_snapshot = 0.0
        self._last_request_seen = None
        self._thread = threading.Thread(target=self._loop, name="trackguard-config", daemon=True)

    def load_cached(self):
        try:
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            self.config = DeviceConfig.from_dict(data, version="cache")
            self._last_request_seen = self.config.snapshot_requested_at
            return self.config
        except (OSError, ValueError):
            return None

    def start(self):
        self._thread.start()

    def offer_snapshot(self, jpeg_bytes, ts):
        """TrackGuard.process 가 need_snapshot 일 때 현재 프레임을 넘겨 준다"""
        with self._snapshot_lock:
            self._snapshot = (jpeg_bytes, ts)
            self.need_snapshot = False

    def poll_once(self):
        status, data, etag = self.client.get_config(self.etag)
        if status == 304:
            return False
        self.etag = etag
        cfg = DeviceConfig.from_dict(data.get("config", data), version=(etag or "").strip('"')[:8])
        changed = self.config is None or cfg.to_dict() != self.config.to_dict()
        requested = cfg.snapshot_requested_at
        if requested and requested != self._last_request_seen:  # 앱에서 스냅샷 새로 고침 요청
            self._last_request_seen = requested
            self.need_snapshot = True
        self.config = cfg
        if changed:
            self.cache_path.write_text(json.dumps(cfg.to_dict(), ensure_ascii=False), encoding="utf-8")
            self.on_change(cfg)
        return changed

    def _loop(self):
        failing = False
        while not self._stop.is_set():
            try:
                self.poll_once()
                if failing:
                    self.log("설정 동기화 복구")
                failing = False
                self._upload_snapshot()
            except ApiError as e:
                self.log(f"설정 조회 거부: {e}")
                self._stop.wait(30)
            except (requests.RequestException, ValueError) as e:
                if not failing:
                    self.log(f"설정 조회 실패 ({type(e).__name__}) → 마지막 설정으로 계속 동작")
                failing = True
            if time.time() - self._last_snapshot >= self.snapshot_interval:
                self.need_snapshot = True
            self._stop.wait(self.poll_sec)

    def _upload_snapshot(self):
        with self._snapshot_lock:
            snap, self._snapshot = self._snapshot, None
        if snap is None:
            return
        try:
            self.client.upload_snapshot(*snap)
            self._last_snapshot = time.time()
            self.log("스냅샷 업로드 (ROI 편집 배경)")
        except (requests.RequestException, ApiError) as e:
            self.log(f"스냅샷 업로드 실패: {e}")

    def stop(self):
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=3)
