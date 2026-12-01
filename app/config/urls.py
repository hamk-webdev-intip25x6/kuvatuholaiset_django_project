from django.contrib import admin
from django.urls import path, include, re_path
from django.views.i18n import JavaScriptCatalog
from gallery import views as gallery_views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('i18n/', include('django.conf.urls.i18n')),
    path('jsi18n/', JavaScriptCatalog.as_view(), name='javascript-catalog'),
    path('accounts/', include('accounts.urls')),
    path('', include('gallery.urls')),
    re_path(r'^media/(?P<path>.*)$', gallery_views.protected_media_serve, name='media_serve'),
]
