"""장치 보안키 인증 : 'Authorization: Device tgk_xxxxxxxx.<secret>'

Edge 는 사용자 ID/PW 를 들고 다니지 않는다. 키가 유출되면 웹 /devices/ 에서 재발급(이전 키 즉시 무효)하거나
폐기하면 되고, 사용자 비밀번호는 안전하다. 인증되면 request.user = 장치 소유자, request.auth = Device.
"""
from rest_framework import authentication, exceptions, permissions

from .models import Device


class DeviceKeyAuthentication(authentication.BaseAuthentication):
    keyword = 'Device'

    def authenticate(self, request):
        auth = authentication.get_authorization_header(request).split()
        if not auth or auth[0].lower() != self.keyword.lower().encode():
            return None
        if len(auth) != 2:
            raise exceptions.AuthenticationFailed('Device 키 형식이 올바르지 않습니다.')
        try:
            raw = auth[1].decode()
        except UnicodeError:
            raise exceptions.AuthenticationFailed('Device 키 형식이 올바르지 않습니다.')
        device = Device.authenticate(raw)
        if device is None:
            raise exceptions.AuthenticationFailed('유효하지 않거나 폐기된 장치 키입니다.')
        device.touch()
        return device.owner, device

    def authenticate_header(self, request):
        return self.keyword


def device_of(request):
    return request.auth if isinstance(request.auth, Device) else None


class IsDevice(permissions.BasePermission):
    message = '장치 보안키로만 호출할 수 있습니다.'

    def has_permission(self, request, view):
        return device_of(request) is not None


class IsUser(permissions.BasePermission):
    """사용자 토큰/세션 인증 (장치 키로는 사용자 기능을 쓸 수 없음)"""
    message = '사용자 로그인이 필요합니다.'

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and device_of(request) is None)
