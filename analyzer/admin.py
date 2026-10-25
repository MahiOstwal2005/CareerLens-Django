from django.contrib import admin
from .models import Resume, ATSResult

admin.site.site_header = "CareerLens Administration"
admin.site.site_title = "CareerLens Admin Portal"
admin.site.index_title = "CareerLens Management & Analytics"


@admin.register(Resume)
class ResumeAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'doc_type', 'filename', 'uploaded_at')
    list_filter = ('doc_type', 'uploaded_at', 'user')
    search_fields = ('user__username', 'user__email', 'file', 'portfolio_url', 'extracted_text')
    date_hierarchy = 'uploaded_at'
    ordering = ('-uploaded_at',)
    list_per_page = 20


@admin.register(ATSResult)
class ATSResultAdmin(admin.ModelAdmin):
    list_display = ('id', 'resume', 'get_user', 'get_doc_type', 'score', 'analyzed_at')
    list_filter = ('resume__doc_type', 'analyzed_at', 'score')
    search_fields = ('resume__user__username', 'feedback')
    date_hierarchy = 'analyzed_at'
    ordering = ('-analyzed_at',)
    list_per_page = 20

    @admin.display(description='User', ordering='resume__user')
    def get_user(self, obj):
        return obj.resume.user.username

    @admin.display(description='Document Type', ordering='resume__doc_type')
    def get_doc_type(self, obj):
        return obj.resume.get_doc_type_display()
