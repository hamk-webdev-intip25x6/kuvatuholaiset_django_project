from django.contrib import admin
from .models import Folder, Tag, Photo

@admin.register(Folder)
class FolderAdmin(admin.ModelAdmin):
    list_display = ('name', 'parent', 'owner', 'created_at', 'updated_at')
    search_fields = ('name', 'owner__username')
    list_filter = ('created_at',)
    list_select_related = ('owner', 'parent')
    raw_id_fields = ('parent',)

@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner', 'created_at')
    search_fields = ('name', 'owner__username')

@admin.register(Photo)
class PhotoAdmin(admin.ModelAdmin):
    list_display = ('original_filename', 'owner', 'folder', 'file_format', 'file_size', 'is_favourite', 'date_added')
    search_fields = ('original_filename', 'description', 'owner__username')
    list_filter = ('file_format', 'is_favourite', 'date_added')
