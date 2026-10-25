from django.shortcuts import render, redirect
from django.contrib import messages
from .forms import UserRegisterForm, UserProfileForm, CustomPasswordResetForm, EmailOrUsernameAuthenticationForm
from .mongo_sync import get_mongo_db, sync_user_to_mongodb, sync_all_users_to_mongo
from django.conf import settings

# Initialize MongoDB client
mongo_db = get_mongo_db()

from django.contrib.auth import login

def register(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        form = UserRegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            username = form.cleaned_data.get('username')
            
            # Save and synchronize user to MongoDB Atlas
            try:
                sync_user_to_mongodb(user)
            except Exception as e:
                print("Failed to sync new user to MongoDB Atlas:", e)
                
            # Log the user in immediately
            login(request, user, backend='users.backends.EmailOrUsernameModelBackend')
            messages.success(request, f'Welcome {username}! Your account has been created.')
            return redirect('dashboard')
    else:
        form = UserRegisterForm()
    return render(request, 'users/register.html', {'form': form})

from django.contrib.auth.decorators import login_required
from .models import UserProfile

@login_required
def profile(request):
    profile, created = UserProfile.objects.get_or_create(user=request.user)
    
    # Try to fetch some extra data from MongoDB if needed, or just rely on Django user
    mongo_user = None
    try:
        mongo_user = mongo_db.users.find_one({'django_id': request.user.id})
    except Exception as e:
        print("Failed to fetch user from MongoDB:", e)
        
    context = {
        'user': request.user,
        'profile': profile,
        'role': mongo_user.get('role', 'student/job-seeker') if mongo_user else 'student/job-seeker'
    }
    return render(request, 'users/profile.html', context)

@login_required
def edit_profile(request):
    profile, created = UserProfile.objects.get_or_create(user=request.user)
    
    if request.method == 'POST':
        form = UserProfileForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            form.save()
            
            # Update MongoDB
            try:
                mongo_db.users.update_one(
                    {'django_id': request.user.id},
                    {'$set': {
                        'college': profile.college,
                        'program': profile.program,
                        'semester': profile.semester,
                        'skills': profile.skills,
                        'areas_of_interest': profile.areas_of_interest,
                        'github_url': profile.github_url,
                        'linkedin_url': profile.linkedin_url,
                    }},
                    upsert=True
                )
            except Exception as e:
                print("Failed to update user in MongoDB:", e)
                
            messages.success(request, 'Your profile has been updated!')
            return redirect('profile')
    else:
        form = UserProfileForm(instance=profile)
        
    return render(request, 'users/edit_profile.html', {'form': form})

from django.contrib.auth import logout
from django.views.decorators.http import require_POST

@login_required
@require_POST
def delete_account(request):
    user = request.user
    try:
        mongo_db.users.delete_one({'django_id': user.id})
        mongo_db.resumes.delete_many({'username': user.username})
        mongo_db.portfolios.delete_many({'username': user.username})
    except Exception as e:
        print("Failed to delete user from MongoDB:", e)
    
    # Log out the user to clear the session BEFORE deleting the user object!
    logout(request)
    user.delete()
    
    messages.success(request, 'Your account has been successfully deleted.')
    return redirect('index')

from django.http import JsonResponse

@login_required
@require_POST
def toggle_theme(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    profile.dark_mode = not profile.dark_mode
    profile.save()
    theme_value = 'dark' if profile.dark_mode else 'light'
    request.session['theme'] = theme_value
    response = JsonResponse({'status': 'success', 'dark_mode': profile.dark_mode, 'theme': theme_value})
    response.set_cookie('careerlens_theme', theme_value, max_age=60 * 60 * 24 * 30, samesite='Lax')
    return response


from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy

class UserLoginView(auth_views.LoginView):
    template_name = 'users/login.html'
    form_class = EmailOrUsernameAuthenticationForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        user = form.get_user()
        
        # Verify and sync user to MongoDB Atlas on login
        try:
            sync_user_to_mongodb(user)
        except Exception as e:
            print("Failed to sync user to MongoDB Atlas on login:", e)

        remember_me = self.request.POST.get('remember_me')
        if remember_me:
            # Keep user session active for 30 days
            self.request.session.set_expiry(60 * 60 * 24 * 30)
        else:
            # Expire session on browser close
            self.request.session.set_expiry(0)
        return super().form_valid(form)


def terms_view(request):
    """Render the Terms & Conditions demo page."""
    return render(request, 'users/terms.html')


class CustomPasswordResetView(auth_views.PasswordResetView):
    template_name = 'users/password_reset.html'
    form_class = CustomPasswordResetForm
    email_template_name = 'users/password_reset_email.html'
    subject_template_name = 'users/password_reset_subject.txt'
    success_url = reverse_lazy('password_reset_done')


class CustomPasswordResetDoneView(auth_views.PasswordResetDoneView):
    template_name = 'users/password_reset_done.html'


class CustomPasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = 'users/password_reset_confirm.html'
    success_url = reverse_lazy('password_reset_complete')

    def form_valid(self, form):
        response = super().form_valid(form)
        try:
            if hasattr(self, 'user') and self.user:
                sync_user_to_mongodb(self.user)
        except Exception as e:
            print("Failed to sync reset user to MongoDB Atlas:", e)
        return response


class CustomPasswordResetCompleteView(auth_views.PasswordResetCompleteView):
    template_name = 'users/password_reset_complete.html'

