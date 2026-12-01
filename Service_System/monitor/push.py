"""FCM 푸시 알림 발송 (FinalTerm F3, 우선순위 3)

FCM HTTP v1 API 를 서비스 계정으로 호출한다.
  - 서비스 계정 JSON 은 저장소에 넣지 않고 환경변수로 지정
      FCM_SERVICE_ACCOUNT_FILE=/home/<id>/secrets/fcm.json   (또는 FCM_SERVICE_ACCOUNT_JSON='{...}')
  - 설정이 없거나 google-auth 가 없으면 발송을 건너뛰고 Event.push_status 에 이유를 남긴다
    (앱은 이벤트 목록 자동 새로 고침으로 대체 → 핵심 기능(F1, F2)은 푸시 없이도 동작)
  - PythonAnywhere 무료 계정은 허용 목록(whitelist) 사이트만 외부 접속 가능 → fcm.googleapis.com,
    oauth2.googleapis.com 접속이 막히면 failed 로 기록된다 (docs/priorities.md 참고)

메시지는 data 전용으로 보낸다. 앱이 직접 알림을 만들어 '알림 탭 → 이벤트 상세' 로 바로 이동시키기 위함.
"""
import json
import logging
import os
import threading

import requests
from django.utils import timezone

logger = logging.getLogger(__name__)
SCOPE = 'https://www.googleapis.com/auth/firebase.messaging'
_lock = threading.Lock()
_cred = None
_project = None


def _credentials():
    global _cred, _project
    with _lock:
        if _cred is not None:
            return _cred, _project
        raw = os.environ.get('FCM_SERVICE_ACCOUNT_JSON', '')
        path = os.environ.get('FCM_SERVICE_ACCOUNT_FILE', '')
        if not raw and path and os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                raw = f.read()
        if not raw:
            return None, 'FCM 서비스 계정 미설정'
        try:
            from google.oauth2 import service_account
        except ImportError:
            return None, 'google-auth 미설치'
        info = json.loads(raw)
        _cred = service_account.Credentials.from_service_account_info(info, scopes=[SCOPE])
        _project = info['project_id']
        return _cred, _project


def _access_token(cred):
    from google.auth.transport.requests import Request
    if not cred.valid:
        cred.refresh(Request())
    return cred.token


def build_message(event):
    zone = event.zone or '전체'
    return {
        'title': f'{zone} 구역 침입 감지',
        'body': f'{event.label} (신뢰도 {event.confidence:.2f}) · {event.device.name}',
        'data': {
            'type': 'event',
            'event_id': str(event.id),
            'label': event.label,
            'zone': zone,
            'device': event.device.name,
            'started_at': event.started_at.isoformat(),
        },
    }


def send_event_push(event, tokens=None, timeout=5):
    """새 이벤트 알림을 장치 소유자의 모든 앱 토큰으로 보낸다. 결과 문자열을 돌려주고 event.push_status 에 저장."""
    from .models import PushToken

    tokens = list(tokens if tokens is not None else PushToken.objects.filter(user=event.device.owner))
    if not tokens:
        status = 'skipped: 등록된 앱 토큰 없음'
    else:
        try:
            cred, project = _credentials()
        except (ValueError, KeyError, OSError) as exc:
            cred, project = None, f'서비스 계정 오류 {type(exc).__name__}'
        if cred is None:
            status = f'skipped: {project}'
        else:
            msg = build_message(event)
            ok = fail = 0
            try:
                headers = {'Authorization': f'Bearer {_access_token(cred)}'}
                url = f'https://fcm.googleapis.com/v1/projects/{project}/messages:send'
                for t in tokens:
                    body = {'message': {'token': t.token,
                                        'data': {**msg['data'], 'title': msg['title'], 'body': msg['body']},
                                        'android': {'priority': 'high', 'ttl': '600s'}}}
                    res = requests.post(url, json=body, headers=headers, timeout=timeout)
                    if res.status_code == 200:
                        ok += 1
                        t.last_used = timezone.now()
                        t.save(update_fields=['last_used'])
                    else:
                        fail += 1
                        if res.status_code in (404, 400) and 'UNREGISTERED' in res.text:
                            t.delete()  # 앱 삭제 등으로 무효가 된 토큰 정리
                        logger.warning('FCM %s: %s', res.status_code, res.text[:200])
                status = f'sent {ok}/{len(tokens)}' + (f', failed {fail}' if fail else '')
            except Exception as exc:  # noqa: BLE001 - 푸시 실패가 이벤트 저장을 막으면 안 됨
                status = f'failed: {type(exc).__name__}'
                logger.warning('FCM send failed: %s', exc)
    event.push_status = status[:120]
    type(event).objects.filter(pk=event.pk).update(push_status=event.push_status)
    return status
