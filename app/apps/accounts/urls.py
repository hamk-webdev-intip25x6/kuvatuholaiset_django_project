from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    path('login/', auth_views.LoginView.as_view(
        template_name='accounts/login.html',
        redirect_authenticated_user=True
    ), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='login'), name='logout'),
    path('register/', views.register_view, name='register'),
    path('theme/', views.theme_preference_view, name='theme_preference'),
    path('settings/', views.account_settings_view, name='account_settings'),
    path('settings/username/', views.change_username_view, name='account_change_username'),
    path('settings/password/', views.change_password_view, name='account_change_password'),
    path('settings/picture/', views.update_profile_picture_view, name='account_update_picture'),
    path('settings/picture/remove/', views.remove_profile_picture_view, name='account_remove_picture'),
    path('settings/delete/', views.delete_account_view, name='account_delete'),
]
