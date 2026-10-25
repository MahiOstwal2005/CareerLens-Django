from django.contrib import admin
from .models import UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = (
        'user',
        'tier',
        'college',
        'program',
        'semester',
        'resumes_scanned_this_month',
        'portfolios_scanned_total',
        'dark_mode',
        'email_notifications',
    )
    list_filter = ('tier', 'semester', 'dark_mode', 'email_notifications', 'college')
    search_fields = ('user__username', 'user__email', 'college', 'program', 'skills', 'areas_of_interest')
    list_editable = ('tier',)
    list_per_page = 20
