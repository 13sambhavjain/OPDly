from django.contrib import admin
from django.contrib.staticfiles.urls import staticfiles_urlpatterns
from django.urls import path

from live.streams import staff_events, token_events

from .api import api

admin.site.site_header = "OPDly admin"
admin.site.site_title = "OPDly admin"

urlpatterns = [
    path("admin/", admin.site.urls),
    # Streams, not part of the REST API (D-0016).
    path("api/events", staff_events),
    path("api/public/tokens/<str:status_key>/events", token_events),
    path("api/", api.urls),
]

# The admin panel's files in development. Uvicorn doesn't serve them by itself, as
# runserver does. In production this adds nothing.
urlpatterns += staticfiles_urlpatterns()
