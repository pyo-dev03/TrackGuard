"""TrackGuard 서버 API 테스트 : 장치 보안키, 이벤트 생성 · 갱신 · 멱등성, 이미지 목록 · 획득, 원격 설정, 권한"""
import json
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from blog.models import Post
from blog.tests.helpers import TempMediaMixin, make_upload
from monitor.models import Device, Event, EventImage, PushToken

T0 = '2026-12-01T21:04:12+09:00'


def make_device(user, name='front-cam'):
    d = Device(owner=user, name=name)
    key = d.issue_key()
    d.save()
    return d, key


class Base(TempMediaMixin, TestCase):
    def setUp(self):
        self.user = User.objects.create_user('owner', password='pw-12345678')
        self.other = User.objects.create_user('other', password='pw-12345678')
        self.device, self.key = make_device(self.user)
        self.edge = APIClient()
        self.edge.credentials(HTTP_AUTHORIZATION=f'Device {self.key}')
        self.app = APIClient()
        self.app.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.user).key}')
        self.stranger = APIClient()
        self.stranger.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.other).key}')

    def enter(self, uid='a' * 32, track_id=17, **kw):
        body = {'uid': uid, 'track_id': track_id, 'label': 'person', 'zone': '현관', 'confidence': 0.91,
                'started_at': T0, **kw}
        return self.edge.post('/api_root/events/', body, format='json')

    def upload(self, event_id, index=0, cover=True, dets=None, client=None):
        dets = dets if dets is not None else [{'track_id': 17, 'label': 'person', 'confidence': 0.91,
                                               'box': [0.1, 0.2, 0.3, 0.9]}]
        return (client or self.edge).post(f'/api_root/events/{event_id}/images/', {
            'image': make_upload(size=(640, 480)), 'frame_index': index, 'is_cover': cover,
            'captured_at': T0, 'detections': json.dumps(dets)}, format='multipart')


class DeviceKeyTests(Base):
    def test_only_hash_is_stored_and_key_authenticates(self):
        self.assertNotIn(self.key.split('.')[1], self.device.key_hash)
        self.assertEqual(len(self.device.key_hash), 64)
        self.assertEqual(Device.authenticate(self.key), self.device)
        self.assertIsNone(Device.authenticate(self.key + 'x'))
        self.assertIsNone(Device.authenticate('tgk_00000000.nope'))

    def test_wrong_or_revoked_key_is_401(self):
        bad = APIClient()
        bad.credentials(HTTP_AUTHORIZATION='Device tgk_deadbeef.wrong')
        self.assertEqual(bad.get('/api_root/devices/me/config/').status_code, 401)
        self.device.revoked = True
        self.device.save()
        self.assertEqual(self.edge.get('/api_root/devices/me/config/').status_code, 401)

    def test_rotate_key_invalidates_old_key(self):
        res = self.app.post(f'/api_root/devices/{self.device.id}/rotate_key/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.edge.get('/api_root/devices/me/config/').status_code, 401)
        new = APIClient()
        new.credentials(HTTP_AUTHORIZATION=f'Device {res.data["api_key"]}')
        self.assertEqual(new.get('/api_root/devices/me/config/').status_code, 200)

    def test_register_device_returns_key_once(self):
        res = self.app.post('/api_root/devices/', {'name': '주차장'}, format='json')
        self.assertEqual(res.status_code, 201)
        self.assertTrue(res.data['api_key'].startswith('tgk_'))
        listing = self.app.get('/api_root/devices/').data
        self.assertNotIn('api_key', json.dumps(listing))
        self.assertEqual(self.app.post('/api_root/devices/', {'name': '주차장'}).status_code, 400)

    def test_device_key_cannot_use_user_features(self):
        self.assertEqual(self.edge.post('/api_root/devices/', {'name': 'x'}).status_code, 403)
        self.assertEqual(self.edge.put('/api_root/devices/me/config/', {'armed': False}, format='json').status_code, 403)
        ev = self.enter().data
        self.assertEqual(self.edge.post(f'/api_root/events/{ev["id"]}/ack/').status_code, 403)

    def test_online_status_from_polling(self):
        self.assertFalse(Device.objects.get(pk=self.device.pk).is_online)
        self.edge.get('/api_root/devices/me/config/')
        self.assertTrue(Device.objects.get(pk=self.device.pk).is_online)


class EventTests(Base):
    def test_enter_creates_event_and_is_idempotent(self):
        r1 = self.enter()
        self.assertEqual(r1.status_code, 201)
        r2 = self.enter()  # 타임아웃 후 재전송
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r1.data['id'], r2.data['id'])
        self.assertEqual(Event.objects.count(), 1)

    def test_user_token_cannot_create_events(self):
        res = self.app.post('/api_root/events/', {'uid': 'b' * 32, 'track_id': 1, 'label': 'person',
                                                  'started_at': T0}, format='json')
        self.assertEqual(res.status_code, 403)

    def test_invalid_enter_rejected(self):
        self.assertEqual(self.enter(uid='x!').status_code, 400)
        self.assertEqual(self.enter(confidence=1.5).status_code, 400)

    def test_stay_and_exit(self):
        ev = self.enter().data
        res = self.edge.patch(f'/api_root/events/{ev["id"]}/', {'dwell_sec': 38.0,
                                                                 'last_seen': '2026-12-01T21:04:50+09:00'}, format='json')
        self.assertEqual(res.data['status'], 'active')
        res = self.edge.patch(f'/api_root/events/{ev["id"]}/', {'status': 'ended', 'dwell_sec': 134.0,
                                                                 'end_reason': 'lost',
                                                                 'last_seen': '2026-12-01T21:06:26+09:00'}, format='json')
        self.assertEqual(res.data['status'], 'ended')
        self.assertEqual(res.data['dwell_display'], '2분 14초')
        self.assertIsNotNone(res.data['ended_at'])  # ended_at 이 없으면 last_seen 으로
        res = self.edge.patch(f'/api_root/events/{ev["id"]}/', {'status': 'active'}, format='json')
        self.assertEqual(res.status_code, 400)

    def test_other_device_cannot_touch_event(self):
        ev = self.enter().data
        _, key2 = make_device(self.other, 'cam2')
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f'Device {key2}')
        self.assertEqual(c.patch(f'/api_root/events/{ev["id"]}/', {'dwell_sec': 1}, format='json').status_code, 404)
        self.assertEqual(self.upload(ev['id'], client=c).status_code, 404)
        self.assertEqual(c.post('/api_root/events/', {'uid': 'a' * 32, 'track_id': 1, 'label': 'person',
                                                      'started_at': T0}, format='json').status_code, 403)

    def test_list_filters_and_owner_isolation(self):
        self.enter(uid='a' * 32)
        e2 = self.enter(uid='b' * 32, track_id=18, label='car').data
        self.edge.patch(f'/api_root/events/{e2["id"]}/', {'status': 'ended'}, format='json')
        res = self.app.get('/api_root/events/')
        self.assertEqual([e['track_id'] for e in res.data['results']], [18, 17])  # 최신순
        self.assertEqual(len(self.app.get('/api_root/events/?status=active').data['results']), 1)
        self.assertEqual(len(self.app.get('/api_root/events/?label=car').data['results']), 1)
        self.assertEqual(len(self.app.get('/api_root/events/?date=2026-12-01').data['results']), 2)
        self.assertEqual(len(self.app.get('/api_root/events/?since=2026-12-02T00:00:00%2B09:00').data['results']), 0)
        self.assertEqual(self.app.get('/api_root/events/?since=yesterday').status_code, 400)
        self.assertEqual(self.stranger.get('/api_root/events/').data['results'], [])
        self.assertEqual(APIClient().get('/api_root/events/').status_code, 401)

    def test_cursor_pagination_stable_while_new_events_arrive(self):
        for i in range(5):
            self.enter(uid=f'{i:032d}', track_id=i)
        page1 = self.app.get('/api_root/events/?page_size=2').data
        self.enter(uid='f' * 32, track_id=99)  # 스크롤 중 새 이벤트 도착
        page2 = self.app.get(page1['next']).data
        ids1 = [e['track_id'] for e in page1['results']]
        ids2 = [e['track_id'] for e in page2['results']]
        self.assertEqual(ids1, [4, 3])
        self.assertEqual(ids2, [2, 1])  # 밀리거나 중복되지 않음

    def test_summary(self):
        self.enter()
        res = self.app.get('/api_root/events/summary/').data
        self.assertEqual((res['active'], res['unacked'], res['total']), (1, 1, 1))

    def test_ack_by_owner_syncs_blog_post(self):
        ev = self.enter().data
        self.upload(ev['id'])
        res = self.app.post(f'/api_root/events/{ev["id"]}/ack/')
        self.assertTrue(res.data['acknowledged'])
        self.assertTrue(Post.objects.get().acknowledged)
        self.assertEqual(self.stranger.post(f'/api_root/events/{ev["id"]}/ack/').status_code, 404)
        res = self.app.post(f'/api_root/events/{ev["id"]}/ack/', {'acknowledged': False}, format='json')
        self.assertFalse(res.data['acknowledged'])


class EventImageTests(Base):
    def test_images_upload_list_and_cover_replacement(self):
        ev = self.enter().data
        self.assertEqual(self.upload(ev['id'], 0, True).status_code, 201)
        for k in (1, 2):
            self.upload(ev['id'], k, False)
        self.upload(ev['id'], 3, True)  # 더 선명한 대표 사진으로 교체
        res = self.app.get(f'/api_root/events/{ev["id"]}/images/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual([i['frame_index'] for i in res.data], [0, 1, 2, 3])
        self.assertEqual([i['is_cover'] for i in res.data], [False, False, False, True])
        self.assertTrue(res.data[0]['thumbnail'].startswith('http'))
        self.assertEqual(res.data[0]['width'], 640)
        self.assertEqual(res.data[0]['detections'][0]['box'], [0.1, 0.2, 0.3, 0.9])
        detail = self.app.get(f'/api_root/events/{ev["id"]}/').data
        self.assertEqual(detail['cover']['frame_index'], 3)
        self.assertEqual(detail['image_count'], 4)

    def test_same_frame_reupload_overwrites(self):
        ev = self.enter().data
        self.upload(ev['id'], 1, False)
        self.upload(ev['id'], 1, False)
        self.assertEqual(EventImage.objects.count(), 1)

    def test_blog_post_created_once_per_event(self):
        """요구조건 2-2 : 이벤트 1개 = 블로그 게시물 1개 (공통평가 02 는 사진 1장 = 게시물 1개)"""
        ev = self.enter().data
        self.upload(ev['id'], 0, True)
        self.upload(ev['id'], 1, False)
        self.upload(ev['id'], 5, True)
        self.assertEqual(Post.objects.count(), 1)
        post = Post.objects.get()
        self.assertIn('track #17', post.title)
        self.assertEqual(post.source, 'edge')
        self.assertEqual(post.author, self.user)
        self.assertEqual(Event.objects.get().post, post)

    def test_bad_detections_rejected(self):
        ev = self.enter().data
        self.assertEqual(self.upload(ev['id'], dets=[{'label': 'p', 'box': [10, 20, 30, 40]}]).status_code, 400)
        self.assertEqual(self.app.post(f'/api_root/events/{ev["id"]}/images/', {}).status_code, 403)

    def test_other_user_cannot_get_images(self):
        ev = self.enter().data
        self.upload(ev['id'])
        self.assertEqual(self.stranger.get(f'/api_root/events/{ev["id"]}/images/').status_code, 404)


class ConfigTests(Base):
    URL = '/api_root/devices/me/config/'

    def test_etag_304_until_changed(self):
        r1 = self.edge.get(self.URL)
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(r1.data['config']['armed'])
        etag = r1['ETag']
        self.assertEqual(self.edge.get(self.URL, HTTP_IF_NONE_MATCH=etag).status_code, 304)
        res = self.app.patch(f'/api_root/devices/{self.device.id}/config/', {'armed': False}, format='json')
        self.assertEqual(res.status_code, 200)
        r3 = self.edge.get(self.URL, HTTP_IF_NONE_MATCH=etag)
        self.assertEqual(r3.status_code, 200)
        self.assertFalse(r3.data['config']['armed'])
        self.assertNotEqual(r3['ETag'], etag)

    def test_validation(self):
        url = f'/api_root/devices/{self.device.id}/config/'
        bad = [{'classes': ['dragon']}, {'min_conf': 3}, {'armed': 'yes'},
               {'zones': [{'name': 'a', 'points': [[0, 0], [1, 1]]}]},
               {'zones': [{'name': 'a', 'points': [[0, 0], [2, 0], [1, 1]]}]},
               {'schedule': {'enabled': True, 'days': [7], 'start': '09:00', 'end': '18:00'}},
               {'schedule': {'enabled': True, 'days': [0], 'start': '9시', 'end': '18:00'}}]
        for body in bad:
            self.assertEqual(self.app.patch(url, body, format='json').status_code, 400, body)
        ok = {'classes': ['person', 'car'], 'zones': [{'name': '현관', 'points': [[0.1, 0.5], [0.9, 0.5], [0.9, 1], [0.1, 1]]}],
              'schedule': {'enabled': True, 'days': [0, 1, 2, 3, 4], 'start': '09:00', 'end': '18:00'}}
        res = self.app.patch(url, ok, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['config']['zones'][0]['name'], '현관')
        self.assertEqual(self.stranger.patch(url, ok, format='json').status_code, 404)

    def test_put_keeps_snapshot_request(self):
        self.app.post(f'/api_root/devices/{self.device.id}/snapshot/request/')
        req = Device.objects.get().config['snapshot_requested_at']
        self.assertIsNotNone(req)
        self.app.put(f'/api_root/devices/{self.device.id}/config/', {'armed': True, 'classes': ['person'],
                                                                     'min_conf': 0.5, 'zones': []}, format='json')
        self.assertEqual(Device.objects.get().config['snapshot_requested_at'], req)
        self.assertEqual(Device.objects.get().config['min_conf'], 0.5)

    def test_snapshot_upload_and_get(self):
        res = self.edge.post('/api_root/devices/me/snapshot/', {'image': make_upload()}, format='multipart')
        self.assertEqual(res.status_code, 200)
        res = self.app.get(f'/api_root/devices/{self.device.id}/snapshot/')
        self.assertTrue(res.data['snapshot'].endswith('.jpg'))
        self.assertEqual(self.app.post(f'/api_root/devices/{self.device.id}/snapshot/',
                                       {'image': make_upload()}, format='multipart').status_code, 403)

    def test_me_requires_device_key(self):
        self.assertEqual(self.app.get(self.URL).status_code, 404)


class PushTests(Base):
    def test_register_token_idempotent_and_delete(self):
        self.assertEqual(self.app.post('/api_root/push-tokens/', {'token': 'tok-1'}).status_code, 201)
        self.assertEqual(self.app.post('/api_root/push-tokens/', {'token': 'tok-1'}).status_code, 200)
        self.assertEqual(PushToken.objects.count(), 1)
        self.assertEqual(self.edge.post('/api_root/push-tokens/', {'token': 'tok-2'}).status_code, 403)
        self.assertEqual(self.app.delete('/api_root/push-tokens/tok-1/').status_code, 204)

    def test_push_skipped_without_tokens_or_credentials(self):
        self.assertIn('토큰 없음', self.enter(uid='a' * 32).data['push_status'])
        PushToken.objects.create(user=self.user, token='tok-1')
        with mock.patch.dict('os.environ', {'FCM_SERVICE_ACCOUNT_JSON': '', 'FCM_SERVICE_ACCOUNT_FILE': ''}):
            self.assertIn('skipped', self.enter(uid='b' * 32).data['push_status'])

    def test_push_sent_once_per_event(self):
        PushToken.objects.create(user=self.user, token='tok-1')
        PushToken.objects.create(user=self.user, token='dead')
        PushToken.objects.create(user=self.other, token='not-mine')
        cred = mock.Mock(valid=True, token='access')

        def fake_post(url, json=None, headers=None, timeout=None):
            tok = json['message']['token']
            self.assertEqual(json['message']['data']['type'], 'event')
            self.assertEqual(json['message']['android']['priority'], 'high')
            if tok == 'dead':
                return mock.Mock(status_code=404, text='{"error": {"status": "NOT_FOUND", "details": "UNREGISTERED"}}')
            return mock.Mock(status_code=200, text='{}')

        with mock.patch('monitor.push._credentials', return_value=(cred, 'proj')), \
                mock.patch('monitor.push.requests.post', side_effect=fake_post) as post:
            res = self.enter()
            self.enter()  # 재전송 → 푸시 다시 안 보냄
        self.assertEqual(post.call_count, 2)
        self.assertEqual(res.data['push_status'], 'sent 1/2, failed 1')
        self.assertFalse(PushToken.objects.filter(token='dead').exists())  # 무효 토큰 정리


class ProtectedMediaTests(Base):
    """개인정보 보호 : /media/ 사진은 로그인한 소유자(또는 staff)만, 나머지는 모두 404"""

    def setUp(self):
        super().setUp()
        ev = self.enter().data
        self.upload(ev['id'])
        img = self.app.get(f'/api_root/events/{ev["id"]}/images/').data[0]
        self.path = img['image'].split('://', 1)[1].split('/', 1)[1]   # media/events/...
        self.thumb = img['thumbnail'].split('://', 1)[1].split('/', 1)[1]
        self.post_path = '/' + Event.objects.get(pk=ev['id']).post.image.url.lstrip('/')

    def get(self, client, path):
        res = client.get('/' + path.lstrip('/'))
        if hasattr(res, 'streaming_content'):
            b''.join(res.streaming_content)
        return res.status_code

    def test_owner_token_can_read_photo_and_thumbnail(self):
        self.assertEqual(self.get(self.app, self.path), 200)
        self.assertEqual(self.get(self.app, self.thumb), 200)
        self.assertEqual(self.get(self.app, self.post_path), 200)

    def test_owner_session_can_read_photo(self):
        web = APIClient()
        web.force_login(self.user)
        self.assertEqual(self.get(web, self.path), 200)

    def test_anonymous_and_other_user_get_404(self):
        self.assertEqual(self.get(APIClient(), self.path), 404)
        self.assertEqual(self.get(APIClient(), self.post_path), 404)
        self.assertEqual(self.get(self.stranger, self.path), 404)
        bad = APIClient()
        bad.credentials(HTTP_AUTHORIZATION='Token not-a-real-token')
        self.assertEqual(self.get(bad, self.path), 404)

    def test_staff_viewer_can_read(self):
        viewer = User.objects.create_user('viewer', password='pw-12345678', is_staff=True)
        c = APIClient()
        c.force_login(viewer)
        self.assertEqual(self.get(c, self.path), 200)

    def test_path_traversal_and_unknown_files_are_404(self):
        self.assertEqual(self.get(self.app, 'media/../manage.py'), 404)
        self.assertEqual(self.get(self.app, 'media/events/../../db.sqlite3'), 404)
        self.assertEqual(self.get(self.app, 'media/events/2001/01/01/nope.jpg'), 404)
