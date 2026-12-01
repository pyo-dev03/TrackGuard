from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.throttling import ScopedRateThrottle

from .protected_media import protected_media


class ThrottledObtainAuthToken(ObtainAuthToken):
    """ID/PW → 토큰. 비밀번호 무차별 대입을 막기 위해 IP 당 분당 10회로 제한"""
    throttle_scope = 'login'
    throttle_classes = [ScopedRateThrottle]


urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('blog.urls')),
    # ID/PW -> 토큰 발급 (Android 로그인 화면에서 사용)
    path('api-token-auth/', ThrottledObtainAuthToken.as_view(), name='api_token_auth'),
]

urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
# 업로드 사진은 로그인 · 소유자 확인 후에만 (mysite/protected_media.py). 운영에서도 Django 가 응답
urlpatterns += [re_path(r'^media/(?P<path>.+)$', protected_media, name='protected_media')]
