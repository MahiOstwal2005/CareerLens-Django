from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.forms import UserCreationForm

from django.utils.safestring import mark_safe
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.template.loader import render_to_string
from django.core.mail import EmailMultiAlternatives
from django.utils.html import strip_tags
from django.contrib.sites.shortcuts import get_current_site
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm
from .mongo_sync import check_user_exists_in_mongo

class UserRegisterForm(UserCreationForm):
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Enter your email address'})
    )
    agree_terms = forms.BooleanField(
        required=True,
        label=mark_safe('I agree to the <a href="/users/terms/" target="_blank" class="text-primary text-decoration-none fw-semibold">Terms & Conditions</a>'),
        error_messages={
            'required': 'You must agree to the Terms & Conditions to create an account.'
        },
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_agree_terms'})
    )

    class Meta:
        model = User
        fields = ['username', 'email']

    def clean_username(self):
        username = self.cleaned_data.get('username', '').strip()
        if not username:
            raise forms.ValidationError("Username is required.")

        # 1. Check SQLite database
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("A user with this username already exists.")

        # 2. Check MongoDB Atlas database
        if check_user_exists_in_mongo(username=username):
            raise forms.ValidationError("A user with this username already exists.")

        return username

    def clean_email(self):
        email = self.cleaned_data.get('email', '').strip().lower()
        if not email:
            raise forms.ValidationError("Email is required.")

        # 1. Check SQLite database
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email address already exists. Please log in.")

        # 2. Check MongoDB Atlas database
        if check_user_exists_in_mongo(email=email):
            raise forms.ValidationError("An account with this email address already exists. Please log in.")

        return email


class EmailOrUsernameAuthenticationForm(AuthenticationForm):
    """
    Login form that accepts either Username or Email address.
    """
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = "Username or Email"
        self.fields['username'].widget.attrs.update({
            'placeholder': 'Enter username or email',
            'autofocus': True,
        })
        self.fields['password'].widget.attrs.update({
            'placeholder': 'Enter password',
        })


class CustomPasswordResetForm(forms.Form):
    email_or_username = forms.CharField(
        label="Email or Username",
        max_length=254,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter your registered email or username',
            'autocomplete': 'username',
            'autofocus': True,
        })
    )

    def clean_email_or_username(self):
        ident = self.cleaned_data['email_or_username'].strip()
        UserModel = get_user_model()
        users = UserModel._default_manager.filter(
            Q(email__iexact=ident) | Q(username__iexact=ident),
            is_active=True
        )
        if not users.exists():
            raise forms.ValidationError("No active account found with that email or username.")

        has_email = any(u.email for u in users)
        if not has_email:
            raise forms.ValidationError("This account does not have an email address associated with it. Please contact support.")
        return ident

    def get_users(self, ident):
        UserModel = get_user_model()
        return UserModel._default_manager.filter(
            Q(email__iexact=ident) | Q(username__iexact=ident),
            is_active=True
        )

    def save(self, domain_override=None,
             subject_template_name='users/password_reset_subject.txt',
             email_template_name='users/password_reset_email.html',
             use_https=False, token_generator=default_token_generator,
             from_email=None, request=None, html_email_template_name=None,
             extra_email_context=None):
        ident = self.cleaned_data["email_or_username"].strip()
        users = self.get_users(ident)
        for user in users:
            if not user.email:
                continue
            if not domain_override:
                if request is not None:
                    try:
                        current_site = get_current_site(request)
                        site_name = current_site.name
                        domain = current_site.domain
                    except Exception:
                        site_name = 'CareerLens'
                        domain = '127.0.0.1:8000'
                else:
                    site_name = 'CareerLens'
                    domain = '127.0.0.1:8000'
            else:
                site_name = domain = domain_override

            context = {
                'email': user.email,
                'domain': domain,
                'site_name': site_name,
                'uid': urlsafe_base64_encode(force_bytes(user.pk)),
                'user': user,
                'token': token_generator.make_token(user),
                'protocol': 'https' if use_https else 'http',
                **(extra_email_context or {}),
            }

            subject = render_to_string(subject_template_name, context)
            subject = ''.join(subject.splitlines())
            body = render_to_string(email_template_name, context)
            plain_text = strip_tags(body)

            email_message = EmailMultiAlternatives(
                subject=subject,
                body=plain_text,
                from_email=from_email or getattr(settings, 'DEFAULT_FROM_EMAIL', 'CareerLens <noreply@careerlens.com>'),
                to=[user.email]
            )
            email_message.attach_alternative(body, 'text/html')
            try:
                email_message.send()
                print(f"[CareerLens] Password reset email successfully dispatched via SMTP to {user.email}")
            except Exception as e:
                print(f"[CareerLens] SMTP send failed ({e}).")
                reset_url = f"{context['protocol']}://{context['domain']}/users/password-reset-confirm/{context['uid']}/{context['token']}/"
                print(f"[CareerLens] Fallback Reset Link: {reset_url}")

from .models import UserProfile

class UserProfileForm(forms.ModelForm):
    class Meta:
        model = UserProfile
        fields = ['profile_picture', 'college', 'program', 'semester', 'skills', 'areas_of_interest', 'github_url', 'linkedin_url', 'email_notifications', 'dark_mode']
        labels = {
            'github_url': 'GitHub Profile URL',
            'linkedin_url': 'LinkedIn Profile URL',
        }
        widgets = {
            'profile_picture': forms.FileInput(attrs={'class': 'form-control'}),
            'college': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g., University of Science'}),
            'program': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g., B.Tech Computer Science'}),
            'semester': forms.NumberInput(attrs={'class': 'form-control'}),
            'skills': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Python, Django, React, etc.'}),
            'areas_of_interest': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Web Development, Data Science, etc.'}),
            'github_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://github.com/yourusername'}),
            'linkedin_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://linkedin.com/in/yourusername'}),
            'email_notifications': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'dark_mode': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
