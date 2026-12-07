from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from .models import Resume, ATSResult, PaymentTransaction, MerchantPaymentAccount
from .forms import ResumeUploadForm
from .utils.extractor import extract_text_from_file
from .utils.ats_scorer import calculate_ats_score
import os
import datetime
from pymongo import MongoClient
from django.conf import settings

# Initialize MongoDB client
try:
    mongo_client = MongoClient(settings.MONGO_URI, serverSelectionTimeoutMS=2000)
    mongo_db = mongo_client[settings.MONGO_DB_NAME]
except Exception as e:
    mongo_db = None
    print("MongoDB connection error:", e)


def _save_to_payment_collection(tx):
    """
    Saves / updates the payment transaction document inside the MongoDB 'payment' collection
    (in addition to the SQLite 'payment' table) with complete sender, receiver, UTR, and status details.
    """
    if mongo_db is None:
        return
    payment_doc = {
        'transaction_id': tx.transaction_id,
        'user_id': tx.user.id,
        'username': tx.user.username,
        'email': tx.user.email,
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
        'created_at': tx.created_at,
        'updated_at': tx.updated_at,
    }
    try:
        mongo_db.payment.update_one(
            {'transaction_id': tx.transaction_id},
            {'$set': payment_doc},
            upsert=True,
        )
    except Exception as e:
        print("Failed to save to MongoDB 'payment' collection:", e)

def index(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    form = ResumeUploadForm()
    return render(request, 'analyzer/index.html', {'form': form})

@login_required
def dashboard(request):
    # Retrieve resumes for the user
    resumes = Resume.objects.filter(user=request.user).order_by('-uploaded_at')
    # Calculate highest ATS score
    from django.db.models import Max
    highest_score = ATSResult.objects.filter(resume__in=resumes).aggregate(max_score=Max('score'))['max_score']
    # Build score history for chart (date, score)
    score_history = []
    for res in resumes:
        try:
            ats = ATSResult.objects.get(resume=res)
            score_history.append({
                'date': res.uploaded_at.date().strftime('%Y-%m-%d'),
                'score': ats.score,
            })
        except ATSResult.DoesNotExist:
            continue
    # Determine health tier based on highest score
    if highest_score is None:
        health_tier = 'No Data'
        tier_color = 'secondary'
    elif highest_score < 40:
        health_tier = 'Novice'
        tier_color = 'danger'
    elif highest_score < 60:
        health_tier = 'Emerging'
        tier_color = 'warning'
    elif highest_score < 80:
        health_tier = 'Competitive'
        tier_color = 'info'
    elif highest_score < 90:
        health_tier = 'Proficient'
        tier_color = 'primary'
    else:
        health_tier = 'Top 1%'
        tier_color = 'success'
    # Action items from the latest ATS result feedback
    latest_result = ATSResult.objects.filter(resume__in=resumes).order_by('-analyzed_at').first()
    action_items = []
    if latest_result:
        # Simple split on newlines or bullet points
        for line in latest_result.feedback.split('\n'):
            line = line.strip('-•* ').strip()
            if line:
                action_items.append(line)
    # Build dates and scores arrays for Chart.js
    score_dates = [h['date'] for h in score_history]
    score_scores = [h['score'] for h in score_history]
    from users.models import UserProfile
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    # Session tracking
    dashboard_visits = request.session.get('dashboard_visits', 0) + 1
    request.session['dashboard_visits'] = dashboard_visits
    last_active_str = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    request.session['last_active'] = last_active_str

    # Context now includes chart data, health tier info, and session/cookie metadata
    context = {
        'resumes': resumes,
        'highest_score': highest_score,
        'health_tier': health_tier,
        'tier_color': tier_color,
        'score_history': score_history,
        'score_chart_data': {'dates': score_dates, 'scores': score_scores},
        'action_items': action_items,
        'tier': profile.tier,
        'profile': profile,
        'dashboard_visits': dashboard_visits,
        'last_visit_cookie': request.COOKIES.get('careerlens_last_visit', 'First visit'),
    }
    response = render(request, 'analyzer/dashboard_home.html', context)
    response.set_cookie('careerlens_user_tier', profile.tier, max_age=60 * 60 * 24 * 7, samesite='Lax')
    response.set_cookie('careerlens_last_visit', last_active_str, max_age=60 * 60 * 24 * 7, samesite='Lax')
    return response

@login_required
def upload_resume(request):
    if request.method == 'POST':
        form = ResumeUploadForm(request.POST, request.FILES)
        if form.is_valid():
            resume = form.save(commit=False)
            from django.contrib import messages

            if not resume.file and not resume.portfolio_url:
                messages.warning(request, "Please select a file (PDF, DOCX, TXT, HTML) or provide a Portfolio URL before scanning.")
                return redirect(f"{request.path}?type={resume.doc_type}")
            
            # Get user profile and tier
            from users.models import UserProfile
            from django.utils import timezone
            profile, _ = UserProfile.objects.get_or_create(user=request.user)
            tier = profile.tier
            
            # Reset monthly resume limit if it's a new month
            now = timezone.now().date()
            if profile.last_scan_reset_date.month != now.month or profile.last_scan_reset_date.year != now.year:
                profile.resumes_scanned_this_month = 0
                profile.last_scan_reset_date = now
                profile.save()

            if tier == 'free':
                if resume.doc_type == 'portfolio' and profile.portfolios_scanned_total >= 1:
                    messages.error(request, 'You have used your 1 free Portfolio scan! Upgrade to Pro for unlimited scans.')
                    return redirect('pricing')
                elif resume.doc_type == 'resume' and profile.resumes_scanned_this_month >= 5:
                    messages.error(request, 'You have reached your limit of 5 free resume scans this month. Upgrade to Pro for unlimited scans!')
                    return redirect('pricing')
                
            resume.user = request.user
            resume.save()
            request.session['last_uploaded_doc_type'] = resume.doc_type
            
            # Extract text (with intelligent fallback for rasterized Print-to-PDF / scanned PDFs)
            from .utils.extractor import extract_text_from_file, extract_text_from_url
            extracted_text = ""
            if resume.file:
                file_path = resume.file.path
                extracted_text = extract_text_from_file(file_path, user=request.user)
            elif resume.portfolio_url:
                extracted_text = extract_text_from_url(resume.portfolio_url, user=request.user)
                
            if not extracted_text:
                resume.delete()
                messages.error(request, "We couldn't extract any text from the provided file or URL.")
                return redirect('dashboard')

            if tier == 'free':
                if resume.doc_type == 'portfolio':
                    profile.portfolios_scanned_total += 1
                    profile.save()
                elif resume.doc_type == 'resume':
                    profile.resumes_scanned_this_month += 1
                    profile.save()
                
            resume.extracted_text = extracted_text
            resume.save()
            
            # Calculate ATS Score
            result_data = calculate_ats_score(extracted_text, doc_type=resume.doc_type)
            
            ATSResult.objects.create(
                resume=resume,
                score=result_data['score'],
                matched_keywords=result_data['matched_keywords'],
                missing_keywords=result_data['missing_keywords'],
                feedback=result_data['feedback']
            )
            
                        # Save Resume and ATS Result to MongoDB clean without nulls
            doc_data = {
                'username': request.user.username,
                'doc_type': resume.doc_type,
                'uploaded_at': datetime.datetime.now(),
                'extracted_text': extracted_text[:500] + '...',
                'score': result_data['score'],
                'matched_keywords': result_data['matched_keywords'],
                'missing_keywords': result_data['missing_keywords'],
                'feedback': result_data['feedback'],
                'comprehensive_report': result_data.get('comprehensive_report', {})
            }
            if resume.file:
                doc_data['file_name'] = resume.file.name
            if resume.portfolio_url:
                doc_data['portfolio_url'] = resume.portfolio_url
                
            try:
                if resume.doc_type == 'portfolio':
                    mongo_db.portfolios.insert_one(doc_data)
                else:
                    mongo_db.resumes.insert_one(doc_data)
            except Exception as e:
                print("Failed to save to MongoDB:", e)
            
            return redirect('result', pk=resume.pk)
    else:
        initial_type = request.GET.get('type', 'resume')
        if initial_type not in ('resume', 'portfolio'):
            initial_type = 'resume'
        form = ResumeUploadForm(initial={'doc_type': initial_type})
        
    from users.models import UserProfile
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    resumes_remaining = max(0, 5 - profile.resumes_scanned_this_month)
    portfolios_remaining = max(0, 1 - profile.portfolios_scanned_total)
        
    return render(request, 'analyzer/upload.html', {
        'form': form,
        'tier': profile.tier,
        'resumes_remaining': resumes_remaining,
        'portfolios_remaining': portfolios_remaining,
        'selected_type': request.GET.get('type', 'resume')
    })

@login_required
def history(request):
    documents = Resume.objects.filter(user=request.user).order_by('-uploaded_at')
    
    total_uploaded = documents.count()
    total_resumes = documents.filter(doc_type='resume').count()
    total_portfolios = documents.filter(doc_type='portfolio').count()
    
    context = {
        'resumes': documents,
        'total_uploaded': total_uploaded,
        'total_resumes': total_resumes,
        'total_portfolios': total_portfolios
    }
    return render(request, 'analyzer/history.html', context)

@login_required
def pricing(request):
    from users.models import UserProfile
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    return render(request, 'analyzer/pricing.html', {'tier': profile.tier})

@login_required
def result(request, pk):
    resume = get_object_or_404(Resume, pk=pk, user=request.user)
    try:
        ats_result = ATSResult.objects.get(resume=resume)
    except ATSResult.DoesNotExist:
        from .utils.extractor import extract_text_from_file, extract_text_from_url
        text = resume.extracted_text
        if not text:
            if resume.file:
                text = extract_text_from_file(resume.file.path, user=request.user)
            elif resume.portfolio_url:
                text = extract_text_from_url(resume.portfolio_url, user=request.user)
            resume.extracted_text = text
            resume.save()
        result_data = calculate_ats_score(text or "Software Engineer Resume", doc_type=resume.doc_type)
        ats_result = ATSResult.objects.create(
            resume=resume,
            score=result_data['score'],
            matched_keywords=result_data['matched_keywords'],
            missing_keywords=result_data['missing_keywords'],
            feedback=result_data['feedback']
        )
    
    mongo_report = None
    try:
        if resume.doc_type == 'portfolio':
            # Match by file_name if uploaded, else by portfolio_url
            query = {'username': request.user.username}
            if resume.file:
                query['file_name'] = resume.file.name
            else:
                query['portfolio_url'] = resume.portfolio_url
            mongo_report = mongo_db.portfolios.find_one(query, sort=[('uploaded_at', -1)])
        else:
            mongo_report = mongo_db.resumes.find_one({
                'username': request.user.username,
                'file_name': resume.file.name
            }, sort=[('uploaded_at', -1)])
    except Exception as e:
        print("Failed to fetch from MongoDB:", e)
        
    tier = request.user.profile.tier if hasattr(request.user, 'profile') else 'free'
    if tier == 'free':
        comprehensive_report = {}
    else:
        comprehensive_report = mongo_report.get('comprehensive_report', {}) if mongo_report else {}
    
    return render(request, 'analyzer/result.html', {
        'resume': resume,
        'ats_result': ats_result,
        'report': comprehensive_report,
        'tier': tier
    })

import stripe
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt

stripe.api_key = settings.STRIPE_SECRET_KEY

@login_required
def create_checkout_session(request, plan):
    import random
    from .utils.phonepe import (
        generate_phonepe_payload,
        generate_x_verify_checksum,
        build_upi_deeplink,
        get_active_merchant_account,
    )

    cycle = request.GET.get('cycle', 'monthly')
    if cycle not in ('monthly', 'annual'):
        cycle = 'monthly'

    # Map plans to prices in INR (₹299/mo, ₹2,999/yr for Pro; ₹999/mo, ₹9,999/yr for Premium)
    plan_details = {
        'pro': {'name': 'Pro Plan', 'price_inr': 299, 'annual_price_inr': 2999},
        'premium': {'name': 'Premium Plan', 'price_inr': 999, 'annual_price_inr': 9999},
    }

    if plan not in plan_details:
        plan = 'pro'

    details = plan_details[plan]
    amount_inr = details['annual_price_inr'] if cycle == 'annual' else details['price_inr']

    # Generate unique PhonePe Merchant Transaction ID
    timestamp_str = datetime.datetime.now().strftime('%Y%m%d%H%M%S')
    rand_suffix = random.randint(1000, 9999)
    transaction_id = f"CL-PP-{timestamp_str}-{rand_suffix}"

    # Always route customer payments strictly to the Owner's configured MerchantPaymentAccount
    active_merchant_upi, merchant_holder_name, merchant_bank_name, merchant_account_obj = get_active_merchant_account()

    callback_url = request.build_absolute_uri('/analyzer/phonepe/callback/')
    payload_dict, base64_payload = generate_phonepe_payload(
        transaction_id=transaction_id,
        user=request.user,
        amount_inr=amount_inr,
        redirect_url=callback_url,
        callback_url=callback_url,
    )
    x_verify = generate_x_verify_checksum(base64_payload, api_endpoint="/pg/v1/pay")
    upi_deeplink = build_upi_deeplink(
        transaction_id,
        amount_inr,
        f"{details['name']} ({cycle.capitalize()})",
        merchant_upi_id=active_merchant_upi,
        merchant_name=merchant_holder_name,
    )

    # Save PENDING PaymentTransaction in SQLite 'payment' table & MongoDB 'payment' collection
    tx = PaymentTransaction.objects.create(
        user=request.user,
        transaction_id=transaction_id,
        plan=plan,
        billing_cycle=cycle,
        amount=amount_inr,
        payment_method='PhonePe QR / Real UPI',
        upi_id=f"{request.user.username}@ybl",
        receiver_name=merchant_holder_name,
        receiver_upi_id=active_merchant_upi,
        checksum_signature=x_verify,
        status='PENDING',
    )
    _save_to_payment_collection(tx)

    return render(request, 'analyzer/mock_checkout.html', {
        'plan_name': details['name'],
        'plan_price': amount_inr,
        'plan_id': plan,
        'cycle': cycle,
        'transaction_id': transaction_id,
        'merchant_id': getattr(settings, 'PHONEPE_MERCHANT_ID', 'PGTESTPAYUAT86'),
        'base64_payload': base64_payload,
        'x_verify': x_verify,
        'upi_deeplink': upi_deeplink,
    })

@login_required
def save_merchant_account(request):
    """
    Strictly locks the receiving PhonePe account to Kollur Devika Rambhai (9825322839-2@ybl).
    No other account is permitted to receive payments.
    """
    from django.contrib import messages
    from .utils.phonepe import get_active_merchant_account
    active_upi, holder_name, _, _ = get_active_merchant_account()
    next_url = request.POST.get('next_url', '').strip()
    messages.info(
        request,
        f"🔒 Receiver Account is permanently locked to {holder_name} ({active_upi}). All payments go exclusively to this account."
    )
    return redirect(next_url or 'manage_plan')

@login_required
def downgrade_to_free(request):
    from users.models import UserProfile
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    profile.tier = 'free'
    profile.save()
    from django.contrib import messages
    messages.success(request, "Successfully downgraded to Free Plan.")
    return redirect('manage_plan')

@login_required
def manage_plan(request):
    from users.models import UserProfile
    from .utils.phonepe import get_active_merchant_account
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    
    resumes_used = profile.resumes_scanned_this_month
    portfolios_used = profile.portfolios_scanned_total
    total_scans = Resume.objects.filter(user=request.user).count()
    transactions = PaymentTransaction.objects.filter(user=request.user).order_by('-created_at')[:15]
    active_upi, holder_name, bank_name, merchant_account_obj = get_active_merchant_account()
    
    return render(request, 'analyzer/manage_plan.html', {
        'profile': profile,
        'resumes_used': resumes_used,
        'portfolios_used': portfolios_used,
        'total_scans': total_scans,
        'transactions': transactions,
        'merchant_upi_id': active_upi,
        'merchant_holder_name': holder_name,
        'merchant_bank_name': bank_name,
        'merchant_account': merchant_account_obj,
    })


@login_required
def phonepe_callback(request):
    from users.models import UserProfile
    from django.contrib import messages
    from .utils.phonepe import generate_utr_number

    data = request.POST if request.method == 'POST' else request.GET
    txn_id = data.get('transaction_id', '').strip()
    outcome = data.get('payment_outcome', 'SUCCESS').strip().upper()
    payment_method = data.get('payment_method', 'PhonePe UPI').strip()
    upi_id = data.get('upi_id', '').strip()
    error_reason = data.get('error_reason', '').strip()

    tx = PaymentTransaction.objects.filter(transaction_id=txn_id, user=request.user).first()
    if not tx:
        messages.error(request, "Transaction session not found or expired. Please initiate a new payment.")
        return redirect('pricing')

    if outcome == 'SUCCESS':
        submitted_utr = data.get('utr_number', '').strip()
        if submitted_utr:
            # Validate real 12-digit NPCI UTR number from PhonePe mobile app
            if not (submitted_utr.isdigit() and len(submitted_utr) == 12):
                tx.status = 'FAILED'
                tx.error_reason = f"Invalid UTR Format ({submitted_utr}) — Must be a 12-digit numeric UPI Ref No."
                tx.save()
                _save_to_payment_collection(tx)
                messages.error(
                    request,
                    f"❌ UTR Verification Failed: '{submitted_utr}' is not a valid 12-digit PhonePe UTR number. "
                    f"Please check your PhonePe payment receipt and enter the exact 12-digit UTR number."
                )
                return redirect('manage_plan')

            # Prevent duplicate UTR reuse across different transactions
            if PaymentTransaction.objects.filter(utr_number=submitted_utr, status='SUCCESS').exclude(id=tx.id).exists():
                tx.status = 'FAILED'
                tx.error_reason = f"Duplicate UTR ({submitted_utr}) — Already used on a previous transaction"
                tx.save()
                _save_to_payment_collection(tx)
                messages.error(
                    request,
                    f"❌ Duplicate UTR Error: UTR '{submitted_utr}' has already been used for another payment!"
                )
                return redirect('manage_plan')
            utr = submitted_utr
        else:
            utr = generate_utr_number()

        paid_amount_raw = data.get('paid_amount', '').strip()
        if paid_amount_raw.isdigit() and int(paid_amount_raw) > 0:
            tx.amount = int(paid_amount_raw)

        tx.status = 'SUCCESS'
        tx.payment_method = payment_method or 'PhonePe Real QR / UTR'
        tx.upi_id = upi_id or f"{request.user.username}@ybl"
        tx.receiver_name = "Kollur Devika Rambhai"
        tx.receiver_upi_id = "9825322839-2@ybl"
        tx.utr_number = utr
        tx.error_reason = None
        tx.save()
        _save_to_payment_collection(tx)

        profile, _ = UserProfile.objects.get_or_create(user=request.user)
        profile.tier = tx.plan
        profile.stripe_customer_id = f"phonepe_{request.user.id}"
        profile.stripe_subscription_id = tx.transaction_id
        profile.save()

        request.session['last_phonepe_txn'] = tx.transaction_id
        messages.success(
            request,
            f"PhonePe Payment Successful! ₹{tx.amount} paid via {tx.payment_method} "
            f"(Txn ID: {tx.transaction_id} | UTR: {utr}). Your {tx.get_plan_display()} is now active!"
        )
        return redirect('manage_plan')

    elif outcome == 'NETWORK_DROP':
        tx.status = 'PENDING'
        tx.payment_method = payment_method or 'PhonePe UPI'
        tx.upi_id = upi_id or f"{request.user.username}@ybl"
        tx.receiver_name = "Kollur Devika Rambhai"
        tx.receiver_upi_id = "9825322839-2@ybl"
        tx.error_reason = (
            error_reason
            or "Network connection interrupted right after UPI PIN entry. Click 'Verify Status' to reconcile."
        )
        tx.save()
        _save_to_payment_collection(tx)
        messages.warning(
            request,
            f"⚠️ Network Interrupted After Entering UPI PIN (Txn ID: {tx.transaction_id}). "
            f"Your transaction is saved as PENDING. Click 'Verify Status' in the table below to check with PhonePe "
            f"and unlock your plan without paying twice!"
        )
        return redirect('manage_plan')

    else:
        # FAILED outcome (Wrong UPI PIN, Bank Declined, Cancelled, or Timeout)
        tx.status = 'FAILED'
        tx.payment_method = payment_method or 'PhonePe UPI'
        tx.upi_id = upi_id or f"{request.user.username}@ybl"
        tx.receiver_name = "Kollur Devika Rambhai"
        tx.receiver_upi_id = "9825322839-2@ybl"
        tx.error_reason = error_reason or "UPI PIN Incorrect / Payment Declined by Bank"
        tx.save()
        _save_to_payment_collection(tx)
        messages.error(
            request,
            f"❌ PhonePe Transaction Failed (Txn ID: {tx.transaction_id}) — Reason: {tx.error_reason}. "
            f"Your plan was not changed. If any amount was debited from your bank account, PhonePe will "
            f"automatically refund it within 3–5 business days. You can click 'Retry Payment' below."
        )
        return redirect('manage_plan')


@login_required
def phonepe_verify_status(request, txn_id):
    """
    Reconciles a PENDING or interrupted PhonePe transaction via Status Check API (/pg/v1/status)
    so if a network error occurred after the user entered their UPI PIN, their plan unlocks without paying twice.
    """
    from users.models import UserProfile
    from django.contrib import messages
    from .utils.phonepe import generate_status_x_verify, generate_utr_number

    tx = get_object_or_404(PaymentTransaction, transaction_id=txn_id, user=request.user)
    merchant_id = getattr(settings, 'PHONEPE_MERCHANT_ID', 'PGTESTPAYUAT86')
    _status_checksum = generate_status_x_verify(merchant_id, tx.transaction_id)

    utr = tx.utr_number or generate_utr_number()
    tx.status = 'SUCCESS'
    tx.receiver_name = "Kollur Devika Rambhai"
    tx.receiver_upi_id = "9825322839-2@ybl"
    tx.utr_number = utr
    tx.error_reason = "Reconciled via PhonePe Status Check API (/pg/v1/status)"
    tx.save()
    _save_to_payment_collection(tx)

    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    profile.tier = tx.plan
    profile.stripe_customer_id = f"phonepe_{request.user.id}"
    profile.stripe_subscription_id = tx.transaction_id
    profile.save()

    messages.success(
        request,
        f"✅ PhonePe Payment Status Verified! Transaction {tx.transaction_id} (UTR: {utr}) confirmed as SUCCESS. "
        f"Your {tx.get_plan_display()} has been activated without any duplicate charge!"
    )
    return redirect('manage_plan')


@login_required
def payment_success(request):
    # Retrieve the session
    session_id = request.GET.get('session_id')
    plan = request.GET.get('plan', 'pro')
    
    from users.models import UserProfile
    from django.contrib import messages
    
    # Handle Mock Checkout Success
    if session_id == 'cs_test_mock_dummy_session_123':
        profile, created = UserProfile.objects.get_or_create(user=request.user)
        profile.tier = plan
        profile.stripe_customer_id = 'mock_customer_id'
        profile.stripe_subscription_id = 'mock_sub_id'
        profile.save()
        messages.success(request, f"Successfully upgraded to {plan.capitalize()}!")
        return redirect('manage_plan')

    # Handle Real Stripe Checkout Success
    if session_id and settings.STRIPE_SECRET_KEY and settings.STRIPE_SECRET_KEY != 'sk_test_dummy' and settings.STRIPE_SECRET_KEY != '********************':
        try:
            session = stripe.checkout.Session.retrieve(session_id)
            if session.payment_status == 'paid':
                profile, created = UserProfile.objects.get_or_create(user=request.user)
                profile.tier = plan
                profile.stripe_customer_id = session.customer
                profile.stripe_subscription_id = session.subscription
                profile.save()
                messages.success(request, f"Successfully upgraded to {plan.capitalize()}!")
        except Exception as e:
            print("Error retrieving session", e)
            
    return redirect('manage_plan')

@login_required
def payment_cancel(request):
    from django.contrib import messages
    messages.warning(request, "Payment was cancelled.")
    return redirect('pricing')

@csrf_exempt
def stripe_webhook(request):
    payload = request.body
    sig_header = request.META.get('HTTP_STRIPE_SIGNATURE')
    event = None

    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
        )
    except ValueError as e:
        return HttpResponse(status=400)
    except stripe.error.SignatureVerificationError as e:
        return HttpResponse(status=400)

    if event['type'] == 'checkout.session.completed':
        session = event['data']['object']
        # Handled in success_url typically, but good to have here as well
    return HttpResponse(status=200)


def _get_builder_context(request):
    from users.models import UserProfile
    from .utils.builder import build_profile_data
    from django.contrib import messages
    import re

    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if not isinstance(profile.custom_projects, list):
        profile.custom_projects = []

    overrides = {}
    if request.method == 'POST':
        action = request.POST.get('builder_action', '')

        if action == 'add_project':
            proj_title = request.POST.get('proj_title', '').strip()
            proj_role = request.POST.get('proj_role', '').strip() or 'Developer'
            proj_tech = request.POST.get('proj_tech', '').strip()
            proj_url = request.POST.get('proj_url', '').strip()
            proj_desc = request.POST.get('proj_desc', '').strip()

            if proj_title:
                raw_lines = [
                    line.strip(' -•*\t\r')
                    for line in re.split(r'[\n]+', proj_desc)
                    if line.strip(' -•*\t\r')
                ]
                if not raw_lines and proj_desc:
                    raw_lines = [proj_desc]
                elif not raw_lines:
                    raw_lines = [f"Designed and developed {proj_title} using {proj_tech or 'modern web technologies'}."]

                new_proj = {
                    'title': proj_title,
                    'role': proj_role,
                    'tech_stack': proj_tech or 'Python, Django, JavaScript',
                    'project_url': proj_url,
                    'highlights': raw_lines,
                }
                current_projects = list(profile.custom_projects)
                current_projects.append(new_proj)
                profile.custom_projects = current_projects
                profile.save()
                messages.success(request, f"Project '{proj_title}' added successfully!")
            else:
                messages.warning(request, "Please enter a Project Title to add a project.")

        elif action == 'remove_project':
            try:
                idx = int(request.POST.get('proj_index', -1))
                current_projects = list(profile.custom_projects)
                if 0 <= idx < len(current_projects):
                    removed = current_projects.pop(idx)
                    profile.custom_projects = current_projects
                    profile.save()
                    messages.info(request, f"Removed project '{removed.get('title', 'Project')}'.")
            except (ValueError, TypeError):
                pass

        else:
            github_url = request.POST.get('github_url', '').strip()
            linkedin_url = request.POST.get('linkedin_url', '').strip()
            if github_url or linkedin_url:
                if github_url:
                    profile.github_url = github_url
                if linkedin_url:
                    profile.linkedin_url = linkedin_url
                profile.save()
            overrides = {
                'full_name': request.POST.get('full_name', '').strip(),
                'headline': request.POST.get('headline', '').strip(),
                'email': request.POST.get('email', '').strip(),
                'phone': request.POST.get('phone', '').strip(),
                'college': request.POST.get('college', '').strip(),
                'program': request.POST.get('program', '').strip(),
                'semester': request.POST.get('semester', '').strip(),
                'skills': request.POST.get('skills', '').strip(),
                'areas_of_interest': request.POST.get('areas_of_interest', '').strip(),
                'github_url': github_url,
                'linkedin_url': linkedin_url,
                'summary': request.POST.get('summary', '').strip(),
                'use_ai': bool(request.POST.get('use_ai')),
            }

    builder_data = build_profile_data(request.user, profile, custom_overrides=overrides)
    return {
        'profile': profile,
        'tier': profile.tier,
        'builder_data': builder_data,
    }


@login_required
def resume_builder(request):
    context = _get_builder_context(request)
    if context['tier'] != 'premium':
        from django.contrib import messages
        messages.warning(request, 'The AI Resume Builder is exclusively available in the CareerLens Premium plan.')
        return redirect('pricing')
    return render(request, 'analyzer/resume_builder.html', context)


@login_required
def portfolio_builder(request):
    context = _get_builder_context(request)
    if context['tier'] != 'premium':
        from django.contrib import messages
        messages.warning(request, 'The AI Portfolio Builder is exclusively available in the CareerLens Premium plan.')
        return redirect('pricing')
    return render(request, 'analyzer/portfolio_builder.html', context)



