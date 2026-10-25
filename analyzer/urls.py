from django.urls import path
from . import views
from . import api_views

urlpatterns = [
    path('history/', views.history, name='history'),
    path('pricing/', views.pricing, name='pricing'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('upload/', views.upload_resume, name='upload_resume'),
    path('result/<int:pk>/', views.result, name='result'),
    path('checkout/<str:plan>/', views.create_checkout_session, name='create_checkout_session'),
    path('success/', views.payment_success, name='payment_success'),
    path('cancel/', views.payment_cancel, name='payment_cancel'),
    path('webhook/', views.stripe_webhook, name='stripe_webhook'),
    path('manage-plan/', views.manage_plan, name='manage_plan'),
    path('downgrade/', views.downgrade_to_free, name='downgrade_to_free'),
    path('builder/resume/', views.resume_builder, name='resume_builder'),
    path('builder/portfolio/', views.portfolio_builder, name='portfolio_builder'),
    # REST API Interface for User-Defined Models
    path('api/', api_views.api_root, name='api_root'),
    path('api/resumes/', api_views.api_resume_list, name='api_resume_list'),
    path('api/resumes/<int:pk>/', api_views.api_resume_detail, name='api_resume_detail'),
    path('api/ats-results/', api_views.api_ats_results, name='api_ats_results'),
    path('api/profiles/', api_views.api_user_profiles, name='api_user_profiles'),
]

