import json
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.shortcuts import get_object_or_404
from .models import Resume, ATSResult, PaymentTransaction
from users.models import UserProfile
from .utils.ats_scorer import calculate_ats_score


def _serialize_resume(resume):
    ats_data = None
    try:
        ats = resume.atsresult
        ats_data = {
            'id': ats.id,
            'score': ats.score,
            'matched_keywords': ats.matched_keywords,
            'missing_keywords': ats.missing_keywords,
            'feedback': ats.feedback,
            'analyzed_at': ats.analyzed_at.isoformat(),
        }
    except ATSResult.DoesNotExist:
        ats_data = None

    return {
        'id': resume.id,
        'user': resume.user.username,
        'doc_type': resume.doc_type,
        'doc_type_display': resume.get_doc_type_display(),
        'filename': resume.filename,
        'portfolio_url': resume.portfolio_url,
        'extracted_text_preview': (resume.extracted_text[:250] + '...') if resume.extracted_text else '',
        'uploaded_at': resume.uploaded_at.isoformat(),
        'ats_result': ats_data,
    }


def _serialize_profile(profile):
    return {
        'id': profile.id,
        'username': profile.user.username,
        'email': profile.user.email,
        'tier': profile.tier,
        'college': profile.college,
        'program': profile.program,
        'semester': profile.semester,
        'skills': profile.skills,
        'areas_of_interest': profile.areas_of_interest,
        'portfolio_url': profile.portfolio_url,
        'resume_link': profile.resume_link,
        'resumes_scanned_this_month': profile.resumes_scanned_this_month,
        'portfolios_scanned_total': profile.portfolios_scanned_total,
        'dark_mode': profile.dark_mode,
        'email_notifications': profile.email_notifications,
    }


def api_root(request):
    """
    REST API Root Endpoint providing links to all user-defined model endpoints
    plus active Session and Cookie diagnostics.
    """
    base_url = request.build_absolute_uri('/analyzer/api/')
    return JsonResponse({
        'service': 'CareerLens REST API v1.0',
        'models_exposed': ['Resume', 'ATSResult', 'UserProfile', 'PaymentTransaction'],
        'endpoints': {
            'resumes_collection': base_url + 'resumes/',
            'resume_detail_example': base_url + 'resumes/35/',
            'ats_results_collection': base_url + 'ats-results/',
            'user_profiles_collection': base_url + 'profiles/',
            'payment_transactions_collection': base_url + 'payments/',
        },
        'session_and_cookies': {
            'session_cookie_name': 'careerlens_sessionid',
            'dashboard_visits_in_session': request.session.get('dashboard_visits', 0),
            'last_active_in_session': request.session.get('last_active'),
            'last_uploaded_doc_type': request.session.get('last_uploaded_doc_type'),
            'cookies_received': list(request.COOKIES.keys()),
        }
    }, json_dumps_params={'indent': 2})


@csrf_exempt
def api_resume_list(request):
    """
    REST API Endpoint for the user-defined Resume model:
    - GET /api/resumes/ (optional ?doc_type=resume|portfolio)
    - POST /api/resumes/ (JSON body: {"doc_type": "resume", "extracted_text": "...", "portfolio_url": "..."})
    """
    if request.method == 'GET':
        queryset = Resume.objects.select_related('user', 'atsresult').order_by('-uploaded_at')
        if request.user.is_authenticated and not request.user.is_staff:
            queryset = queryset.filter(user=request.user)

        doc_type = request.GET.get('doc_type')
        if doc_type in ('resume', 'portfolio'):
            queryset = queryset.filter(doc_type=doc_type)

        data = [_serialize_resume(r) for r in queryset]
        return JsonResponse({
            'count': len(data),
            'results': data,
        }, json_dumps_params={'indent': 2})

    elif request.method == 'POST':
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Authentication required to create a Resume record.'}, status=401)
        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'error': 'Invalid JSON payload.'}, status=400)

        doc_type = payload.get('doc_type', 'resume')
        if doc_type not in ('resume', 'portfolio'):
            return JsonResponse({'error': "doc_type must be 'resume' or 'portfolio'."}, status=400)

        extracted_text = payload.get('extracted_text', '').strip()
        portfolio_url = payload.get('portfolio_url', '').strip() or None
        if not extracted_text:
            return JsonResponse({'error': 'extracted_text is required.'}, status=400)

        resume = Resume.objects.create(
            user=request.user,
            doc_type=doc_type,
            portfolio_url=portfolio_url,
            extracted_text=extracted_text,
        )
        score_data = calculate_ats_score(extracted_text, doc_type=doc_type)
        ATSResult.objects.create(
            resume=resume,
            score=score_data['score'],
            matched_keywords=score_data['matched_keywords'],
            missing_keywords=score_data['missing_keywords'],
            feedback=score_data['feedback'],
        )
        return JsonResponse(_serialize_resume(resume), status=201, json_dumps_params={'indent': 2})

    return JsonResponse({'error': 'Method not allowed.'}, status=405)


@csrf_exempt
def api_resume_detail(request, pk):
    """
    REST API Detail Endpoint for a single Resume instance:
    - GET /api/resumes/<pk>/
    - PUT / PATCH /api/resumes/<pk>/
    - DELETE /api/resumes/<pk>/
    """
    resume = get_object_or_404(Resume, pk=pk)
    if request.user.is_authenticated and not request.user.is_staff and resume.user != request.user:
        return JsonResponse({'error': 'Permission denied.'}, status=403)

    if request.method == 'GET':
        return JsonResponse(_serialize_resume(resume), json_dumps_params={'indent': 2})

    elif request.method in ('PUT', 'PATCH'):
        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'error': 'Invalid JSON payload.'}, status=400)

        if 'doc_type' in payload and payload['doc_type'] in ('resume', 'portfolio'):
            resume.doc_type = payload['doc_type']
        if 'portfolio_url' in payload:
            resume.portfolio_url = payload['portfolio_url']
        if 'extracted_text' in payload:
            resume.extracted_text = payload['extracted_text']
        resume.save()
        return JsonResponse(_serialize_resume(resume), json_dumps_params={'indent': 2})

    elif request.method == 'DELETE':
        resume_id = resume.id
        resume.delete()
        return JsonResponse({'status': 'deleted', 'id': resume_id}, json_dumps_params={'indent': 2})

    return JsonResponse({'error': 'Method not allowed.'}, status=405)


def api_ats_results(request):
    """
    REST API Endpoint for the user-defined ATSResult model:
    - GET /api/ats-results/ (optional ?min_score=70)
    """
    if request.method != 'GET':
        return JsonResponse({'error': 'Method not allowed.'}, status=405)

    queryset = ATSResult.objects.select_related('resume', 'resume__user').order_by('-analyzed_at')
    if request.user.is_authenticated and not request.user.is_staff:
        queryset = queryset.filter(resume__user=request.user)

    min_score = request.GET.get('min_score')
    if min_score and min_score.isdigit():
        queryset = queryset.filter(score__gte=int(min_score))

    results = [
        {
            'id': item.id,
            'resume_id': item.resume.id,
            'user': item.resume.user.username,
            'doc_type': item.resume.doc_type,
            'filename': item.resume.filename,
            'score': item.score,
            'matched_keywords': item.matched_keywords,
            'missing_keywords': item.missing_keywords,
            'feedback': item.feedback,
            'analyzed_at': item.analyzed_at.isoformat(),
        }
        for item in queryset
    ]
    return JsonResponse({'count': len(results), 'results': results}, json_dumps_params={'indent': 2})


@csrf_exempt
def api_user_profiles(request):
    """
    REST API Endpoint for the user-defined UserProfile model:
    - GET /api/profiles/
    - PUT / PATCH /api/profiles/ (updates authenticated user's profile)
    """
    if request.method == 'GET':
        queryset = UserProfile.objects.select_related('user').all()
        if request.user.is_authenticated and not request.user.is_staff:
            queryset = queryset.filter(user=request.user)
        tier = request.GET.get('tier')
        if tier in ('free', 'pro', 'premium'):
            queryset = queryset.filter(tier=tier)

        data = [_serialize_profile(p) for p in queryset]
        return JsonResponse({'count': len(data), 'results': data}, json_dumps_params={'indent': 2})

    elif request.method in ('PUT', 'PATCH'):
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Authentication required.'}, status=401)
        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'error': 'Invalid JSON payload.'}, status=400)

        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        for field in ('college', 'program', 'semester', 'skills', 'areas_of_interest', 'portfolio_url', 'resume_link'):
            if field in payload:
                setattr(profile, field, payload[field])
        profile.save()
        return JsonResponse(_serialize_profile(profile), json_dumps_params={'indent': 2})

    return JsonResponse({'error': 'Method not allowed.'}, status=405)


def api_payment_transactions(request):
    """
    REST API Endpoint for the user-defined PaymentTransaction model:
    - GET /api/payments/ (optional ?status=SUCCESS|FAILED|PENDING)
    """
    if request.method != 'GET':
        return JsonResponse({'error': 'Method not allowed.'}, status=405)

    queryset = PaymentTransaction.objects.select_related('user').order_by('-created_at')
    if request.user.is_authenticated and not request.user.is_staff:
        queryset = queryset.filter(user=request.user)

    status_filter = request.GET.get('status')
    if status_filter in ('PENDING', 'SUCCESS', 'FAILED'):
        queryset = queryset.filter(status=status_filter)

    results = [
        {
            'id': tx.id,
            'collection': 'payment',
            'transaction_id': tx.transaction_id,
            'user': tx.user.username,
            'plan': tx.plan,
            'billing_cycle': tx.billing_cycle,
            'amount_inr': tx.amount,
            'payment_method': tx.payment_method,
            'sender_upi_id': tx.upi_id,
            'receiver_name': tx.receiver_name,
            'receiver_upi_id': tx.receiver_upi_id,
            'utr_number': tx.utr_number,
            'checksum_signature': tx.checksum_signature,
            'status': tx.status,
            'error_reason': tx.error_reason,
            'created_at': tx.created_at.isoformat(),
        }
        for tx in queryset
    ]
    return JsonResponse({'collection': 'payment', 'count': len(results), 'results': results}, json_dumps_params={'indent': 2})

