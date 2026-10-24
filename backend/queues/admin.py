from django.contrib import admin

from .models import Queue, QueueDay, Token


@admin.register(Queue)
class QueueAdmin(admin.ModelAdmin):
    list_display = ("__str__", "clinic", "is_active")


@admin.register(QueueDay)
class QueueDayAdmin(admin.ModelAdmin):
    list_display = ("queue", "date", "join_code")
    list_filter = ("queue",)


@admin.register(Token)
class TokenAdmin(admin.ModelAdmin):
    list_display = ("number", "queue", "session_start", "status", "match", "source", "patient")
    list_filter = ("status", "match", "source", "queue")
    readonly_fields = ("status_key", "device_key", "intake", "created_at", "updated_at")
