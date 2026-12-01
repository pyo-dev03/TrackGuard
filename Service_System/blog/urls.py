from django.urls import include, path
from rest_framework import routers

from monitor import api as monitor_api

from . import views

# 강의자료 p.5 : REST API URL 설정
router = routers.DefaultRouter()
router.register('Post', views.BlogImages)
# FinalTerm : TrackGuard 이벤트 · 장치 · 푸시 토큰 API
router.register('events', monitor_api.EventViewSet, basename='event')
router.register('devices', monitor_api.DeviceViewSet, basename='device')
router.register('push-tokens', monitor_api.PushTokenViewSet, basename='push-token')

urlpatterns = [
    path('', views.post_list, name='post_list'),
    path('post/<int:pk>/', views.post_detail, name='post_detail'),
    path('post/new/', views.post_new, name='post_new'),
    path('post/<int:pk>/edit/', views.post_edit, name='post_edit'),
    path('post/<int:pk>/ack/', views.post_ack, name='post_ack'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('js_test/', views.js_test, name='js_test'),
    path('api_root/', include(router.urls)),
    path('', include('monitor.urls')),
]
