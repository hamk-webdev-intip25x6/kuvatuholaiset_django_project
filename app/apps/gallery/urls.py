from django.urls import path
from . import views

app_name = 'gallery'

urlpatterns = [
    path('', views.index_view, name='index'),
    path('folder/create/', views.folder_create, name='folder_create'),
    path('folder/<int:pk>/update/', views.folder_update, name='folder_update'),
    path('folder/<int:pk>/delete/', views.folder_delete, name='folder_delete'),
    path('upload/', views.photo_upload, name='photo_upload'),
    path('photos/move/', views.photo_bulk_move, name='photo_bulk_move'),
    path('photos/delete/', views.photo_bulk_delete, name='photo_bulk_delete'),
    path('photo/<int:pk>/data/', views.photo_detail_json, name='photo_detail_json'),
    path('photo/<int:pk>/favourite/', views.photo_toggle_favourite, name='photo_toggle_favourite'),
    path('photo/<int:pk>/update/', views.photo_update, name='photo_update'),
    path('photo/<int:pk>/delete/', views.photo_delete, name='photo_delete'),
    path('photo/<int:pk>/download/', views.photo_download, name='photo_download'),

    # Optional alias prefix for /gallery/ paths
    path('gallery/folder/create/', views.folder_create),
    path('gallery/folder/<int:pk>/update/', views.folder_update),
    path('gallery/folder/<int:pk>/delete/', views.folder_delete),
    path('gallery/upload/', views.photo_upload),
    path('gallery/photos/move/', views.photo_bulk_move),
    path('gallery/photos/delete/', views.photo_bulk_delete),
    path('gallery/photo/<int:pk>/data/', views.photo_detail_json),
    path('gallery/photo/<int:pk>/favourite/', views.photo_toggle_favourite),
    path('gallery/photo/<int:pk>/update/', views.photo_update),
    path('gallery/photo/<int:pk>/delete/', views.photo_delete),
    path('gallery/photo/<int:pk>/download/', views.photo_download),
]
