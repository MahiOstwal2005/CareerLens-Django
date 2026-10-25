from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic import RedirectView

from analyzer.views import index
from analyzer import api_views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', index, name='home'),
    path('terms/', RedirectView.as_view(url='/users/terms/', permanent=False)),
    path('users/', include('users.urls')),
    path('analyzer/', include('analyzer.urls')),
    # Top-level REST API routes
    path('api/', api_views.api_root),
    path('api/resumes/', api_views.api_resume_list),
    path('api/resumes/<int:pk>/', api_views.api_resume_detail),
    path('api/ats-results/', api_views.api_ats_results),
    path('api/profiles/', api_views.api_user_profiles),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

