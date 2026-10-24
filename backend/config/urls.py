from django.contrib import admin
from django.urls import path

from .api import api

admin.site.site_header = "OPDly admin"
admin.site.site_title = "OPDly admin"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", api.urls),
]
