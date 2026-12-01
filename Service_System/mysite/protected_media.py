"""
업로드 사진(/media/...)을 권한 확인 후에만 내려준다 (개인정보 보호)

침입 사진에는 방 내부 · 사람 얼굴이 찍히므로, 웹 서버가 media 폴더를 그대로 공개하지 않고
Django 가 '누구의 사진인지' 확인한 뒤 응답한다.
  - 로그인 : 웹은 세션, 앱은 'Authorization: Token <key>'
  - 범위   : 관리자 · 조회용 staff 계정은 전체, 그 외에는 본인 장치 · 본인 게시물의 사진만
  - 없거나 남의 사진이면 똑같이 404 (파일이 있는지도 알려 주지 않음)
PythonAnywhere Web 탭에는 /media/ 정적 매핑을 만들지 않는다 (만들면 이 검사를 건너뜀).
"""
import posixpath

from django.conf import settings
from django.db.models import Q
from django.http import Http404
from django.views.static import serve
from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.request import Request


def _user_of(request):
    if request.user.is_authenticated:
        return request.user
    try:
        result = TokenAuthentication().authenticate(Request(request))
    except AuthenticationFailed:
        return None
    return result[0] if result else None


def _owned(user, name):
    """name : MEDIA_ROOT 기준 상대 경로 (예: events/2026/12/01/ev19_d6fffb_0.jpg)"""
    from blog.models import Post
    from monitor.models import Device, EventImage

    top = name.split('/', 1)[0]
    if top in ('events', 'events_thumb'):
        return EventImage.objects.filter(Q(image=name) | Q(thumbnail=name),
                                         event__device__owner=user).exists()
    if top in ('blog_image', 'blog_thumb'):
        return Post.objects.filter(Q(image=name) | Q(thumbnail=name), author=user).exists()
    if top == 'snapshots':
        return Device.objects.filter(snapshot=name, owner=user).exists()
    return False


def protected_media(request, path):
    name = posixpath.normpath(path).lstrip('/')
    if name.startswith('..'):
        raise Http404
    user = _user_of(request)
    if user is None or not user.is_active:
        raise Http404
    if not (user.is_staff or _owned(user, name)):
        raise Http404
    response = serve(request, name, document_root=settings.MEDIA_ROOT)
    response['Cache-Control'] = 'private, max-age=3600'
    return response
