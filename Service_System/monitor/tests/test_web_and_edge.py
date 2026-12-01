"""웹 화면 + Edge 클라이언트(Edge_System/yolov5/trackguard) 실제 HTTP 연동 테스트"""
import json
import os
import pathlib
import shutil
import sys
import tempfile
import time
import unittest

from django.contrib.auth.models import User
from django.test import LiveServerTestCase, TestCase

from blog.tests.helpers import TempMediaMixin, make_image_bytes
from monitor.models import Device, Event

from .test_api import T0, make_device

EDGE = pathlib.Path(__file__).resolve().parents[3] / 'Edge_System' / 'yolov5'


class WebTests(TempMediaMixin, TestCase):
    def setUp(self):
        self.user = User.objects.create_user('owner', password='pw-12345678')
        self.device, _ = make_device(self.user)
        self.event = Event.objects.create(device=self.device, uid='c' * 32, track_id=3, label='person', zone='현관',
                                          started_at=T0, last_seen=T0, dwell_sec=75)

    def test_login_required(self):
        for url in ('/events/', f'/events/{self.event.id}/', '/devices/', f'/devices/{self.device.id}/'):
            self.assertEqual(self.client.get(url).status_code, 302, url)

    def test_event_pages_and_ack(self):
        self.client.login(username='owner', password='pw-12345678')
        res = self.client.get('/events/?status=active')
        self.assertContains(res, 'track #3')
        self.assertContains(res, '1분 15초')
        res = self.client.get(f'/events/{self.event.id}/')
        self.assertContains(res, '확인 (Ack)')
        self.client.post(f'/events/{self.event.id}/ack/', {'value': '1'})
        self.assertTrue(Event.objects.get().acknowledged)

    def test_other_user_cannot_see(self):
        User.objects.create_user('other', password='pw-12345678')
        self.client.login(username='other', password='pw-12345678')
        self.assertEqual(self.client.get(f'/events/{self.event.id}/').status_code, 404)
        self.assertEqual(self.client.get(f'/devices/{self.device.id}/').status_code, 404)
        self.assertNotContains(self.client.get('/events/'), 'track #3')

    def test_device_register_shows_key_once_and_config_form(self):
        self.client.login(username='owner', password='pw-12345678')
        res = self.client.post('/devices/', {'name': '주차장'})
        self.assertContains(res, 'TRACKGUARD_DEVICE_KEY=tgk_')
        self.assertNotContains(self.client.get('/devices/'), 'TRACKGUARD_DEVICE_KEY=')
        zones = json.dumps([{'name': '현관', 'points': [[0.1, 0.5], [0.9, 0.5], [0.5, 1]]}])
        res = self.client.post(f'/devices/{self.device.id}/', {
            'action': 'save', 'classes': 'person, car', 'min_conf': '0.5', 'zones': zones,
            'schedule_enabled': 'on', 'days': ['0', '4'], 'start': '22:00', 'end': '06:00'})
        self.assertEqual(res.status_code, 302)
        cfg = Device.objects.get(pk=self.device.pk).config
        self.assertFalse(cfg['armed'])
        self.assertEqual(cfg['classes'], ['person', 'car'])
        self.assertEqual(cfg['schedule']['days'], [0, 4])
        res = self.client.post(f'/devices/{self.device.id}/', {'action': 'save', 'classes': 'dragon', 'zones': '[]',
                                                               'start': '00:00', 'end': '23:59'})
        self.assertContains(res, 'MS COCO')

    def test_nav_links(self):
        self.client.login(username='owner', password='pw-12345678')
        res = self.client.get('/')
        self.assertContains(res, '/events/')
        self.assertContains(res, '/devices/')


@unittest.skipUnless((EDGE / 'trackguard').exists(), 'Edge_System 이 없음')
class EdgeIntegrationTests(TempMediaMixin, LiveServerTestCase):
    """Edge 의 ServerClient · Outbox · ConfigSync 가 실제 서버와 주고받는지 (HTTP)"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        sys.path.insert(0, str(EDGE))

    def setUp(self):
        self.user = User.objects.create_user('owner', password='pw-12345678')
        self.device, self.key = make_device(self.user)
        self.tmp = tempfile.mkdtemp(prefix='tg-outbox-')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def wait(self, cond, timeout=10):
        end = time.time() + timeout
        while time.time() < end:
            if cond():
                return True
            time.sleep(0.1)
        return False

    def test_outbox_sends_in_order_and_survives_server_down(self):
        from trackguard.client import Outbox, ServerClient

        logs = []
        # 1) 서버가 꺼진 상태(잘못된 포트)에서 이벤트 생성 → outbox 에 보관
        down = ServerClient('http://127.0.0.1:9', self.key, timeout=1, log=logs.append)
        ob = Outbox(down, self.tmp, log=logs.append)
        ob.put('create', {'uid': 'd' * 32, 'track_id': 5, 'label': 'person', 'zone': '현관', 'confidence': 0.8,
                          'started_at': T0, 'status': 'active'})
        ob.put('image', {'uid': 'd' * 32, 'frame_index': 0, 'is_cover': True, 'captured_at': T0,
                         'detections': [{'track_id': 5, 'label': 'person', 'box': [0.1, 0.1, 0.5, 0.9]}]},
               make_image_bytes(size=(320, 240)))
        ob.put('update', {'uid': 'd' * 32, 'status': 'ended', 'dwell_sec': 12.5, 'end_reason': 'lost'})
        self.assertTrue(self.wait(lambda: ob.online is False))
        ob.close(wait=0)
        self.assertEqual(ob.pending(), 3)
        self.assertEqual(Event.objects.count(), 0)
        # 2) 프로그램 재시작 + 서버 복구 → 남은 요청을 순서대로 전송
        up = ServerClient(self.live_server_url, self.key, log=logs.append)
        ob2 = Outbox(up, self.tmp, log=logs.append)
        self.assertTrue(self.wait(lambda: ob2.pending() == 0))
        ob2.close()
        ev = Event.objects.get()
        self.assertEqual((ev.status, ev.dwell_sec, ev.images.count()), ('ended', 12.5, 1))
        self.assertIsNotNone(ev.post_id)

    def test_config_sync_applies_remote_change(self):
        from trackguard.client import ServerClient
        from trackguard.sync import ConfigSync

        seen = []
        client = ServerClient(self.live_server_url, self.key)
        sync = ConfigSync(client, seen.append, os.path.join(self.tmp, 'config.json'), log=lambda m: None)
        self.assertTrue(sync.poll_once())  # 처음 받은 설정 적용
        self.assertFalse(sync.poll_once())  # 304 : 변경 없음
        self.device.config = {**self.device.config, 'armed': False,
                              'zones': [{'name': '현관', 'points': [[0, 0.5], [1, 0.5], [1, 1], [0, 1]]}]}
        self.device.save()
        self.assertTrue(sync.poll_once())
        self.assertFalse(seen[-1].armed)
        self.assertEqual(seen[-1].zones[0].name, '현관')
        self.assertTrue(json.loads(pathlib.Path(self.tmp, 'config.json').read_text(encoding='utf-8'))['zones'])
        # 앱의 스냅샷 새로 고침 요청 감지
        sync.need_snapshot = False
        self.device.config = {**self.device.config, 'snapshot_requested_at': '2026-12-01T12:00:00+09:00'}
        self.device.save()
        sync.poll_once()
        self.assertTrue(sync.need_snapshot)
        sync.offer_snapshot(make_image_bytes(size=(320, 240)), time.time())
        sync._upload_snapshot()
        self.assertTrue(Device.objects.get().snapshot)
