from django.contrib import admin

from .models import Device, Event, EventImage, PushToken


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'owner', 'masked_key', 'revoked', 'last_seen', 'snapshot_at')
    readonly_fields = ('key_prefix', 'key_hash', 'last_seen', 'snapshot_at', 'created_at')


class EventImageInline(admin.TabularInline):
    model = EventImage
    extra = 0
    readonly_fields = ('thumbnail', 'width', 'height')


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ('id', 'device', 'track_id', 'label', 'zone', 'status', 'started_at', 'dwell_sec',
                    'acknowledged', 'push_status')
    list_filter = ('status', 'acknowledged', 'label', 'device')
    search_fields = ('uid', 'label', 'zone')
    inlines = [EventImageInline]


@admin.register(PushToken)
class PushTokenAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'platform', 'created_at', 'last_used')
