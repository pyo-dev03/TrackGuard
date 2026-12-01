"""장치 등록 + 보안키 발급 (키는 이때 한 번만 출력되고 서버에는 해시만 저장됨)

    python manage.py create_device <username> <장치이름>
    python manage.py create_device <username> <장치이름> --rotate     # 기존 장치 키 재발급
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from monitor.models import Device


class Command(BaseCommand):
    help = 'TrackGuard Edge 장치를 등록하고 장치 보안키를 발급합니다.'

    def add_arguments(self, parser):
        parser.add_argument('username')
        parser.add_argument('name')
        parser.add_argument('--rotate', action='store_true', help='이미 있는 장치의 키를 재발급')

    def handle(self, username, name, rotate=False, **opts):
        try:
            user = get_user_model().objects.get(username=username)
        except get_user_model().DoesNotExist:
            raise CommandError(f'사용자 {username} 이(가) 없습니다.')
        device = Device.objects.filter(owner=user, name=name).first()
        if device and not rotate:
            raise CommandError('같은 이름의 장치가 있습니다. 키를 다시 받으려면 --rotate')
        device = device or Device(owner=user, name=name)
        raw = device.issue_key()
        device.save()
        self.stdout.write(f'device id={device.id} name={device.name}')
        self.stdout.write('아래 키를 Edge PC 의 환경변수로 설정하세요 (다시 볼 수 없음):')
        self.stdout.write(f'  export TRACKGUARD_DEVICE_KEY={raw}')
