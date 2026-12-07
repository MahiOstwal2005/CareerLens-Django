import os
from django.db import models
from django.contrib.auth.models import User

class Resume(models.Model):
    DOC_TYPE_CHOICES = [
        ('resume', 'Resume'),
        ('portfolio', 'Portfolio'),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    doc_type = models.CharField(max_length=10, choices=DOC_TYPE_CHOICES, default='resume')
    file = models.FileField(upload_to='resumes/', blank=True, null=True)
    portfolio_url = models.URLField(max_length=1000, blank=True, null=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    extracted_text = models.TextField(blank=True, null=True)
    
    @property
    def filename(self):
        if self.file:
            return os.path.basename(self.file.name)
        elif self.portfolio_url:
            return self.portfolio_url
        return "Unknown File"
    
    def __str__(self):
        return f"{self.user.username}'s {self.get_doc_type_display()} - {self.uploaded_at.date()}"

class ATSResult(models.Model):
    resume = models.OneToOneField(Resume, on_delete=models.CASCADE)
    score = models.IntegerField(default=0)
    matched_keywords = models.JSONField(default=list)
    missing_keywords = models.JSONField(default=list)
    feedback = models.TextField()
    analyzed_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Score: {self.score} for {self.resume}"


class MerchantPaymentAccount(models.Model):
    """
    Stores the Project Owner's (Admin's) real receiving PhonePe UPI & Bank Account details.
    All customer payments across the platform are routed strictly to the active account here.
    """
    account_holder_name = models.CharField(max_length=150, default="CareerLens Owner")
    merchant_upi_id = models.CharField(
        max_length=100,
        help_text="Your real PhonePe UPI ID where customer money will be credited (e.g. 9876543210@ybl)"
    )
    bank_name = models.CharField(max_length=150, blank=True, null=True, help_text="e.g. State Bank of India / HDFC Bank")
    account_number = models.CharField(max_length=50, blank=True, null=True, help_text="Bank Account Number (for your settlement reference)")
    ifsc_code = models.CharField(max_length=25, blank=True, null=True, help_text="Bank IFSC Code (e.g. SBIN0001234)")
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Owner Receiving Bank / UPI Account"
        verbose_name_plural = "Owner Receiving Bank / UPI Accounts"

    def __str__(self):
        return f"{self.account_holder_name} ({self.merchant_upi_id}) - {'ACTIVE' if self.is_active else 'INACTIVE'}"


class PaymentTransaction(models.Model):
    PLAN_CHOICES = [
        ('pro', 'Pro Plan'),
        ('premium', 'Premium Plan'),
    ]
    CYCLE_CHOICES = [
        ('monthly', 'Monthly'),
        ('annual', 'Annual'),
    ]
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('SUCCESS', 'Success'),
        ('FAILED', 'Failed'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='payment_transactions')
    transaction_id = models.CharField(max_length=100, unique=True)
    plan = models.CharField(max_length=20, choices=PLAN_CHOICES)
    billing_cycle = models.CharField(max_length=20, choices=CYCLE_CHOICES, default='monthly')
    amount = models.IntegerField(help_text="Amount in INR (₹)")
    payment_method = models.CharField(max_length=50, default='PhonePe UPI')
    upi_id = models.CharField(max_length=100, blank=True, null=True, help_text="Sender / Payer UPI ID")
    receiver_name = models.CharField(max_length=150, default='Kollur Devika Rambhai')
    receiver_upi_id = models.CharField(max_length=100, default='9825322839-2@ybl')
    utr_number = models.CharField(max_length=50, blank=True, null=True)
    checksum_signature = models.CharField(max_length=255, blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    error_reason = models.CharField(max_length=255, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'payment'
        verbose_name = 'payment'
        verbose_name_plural = 'payment'

    def __str__(self):
        return f"{self.transaction_id} - {self.user.username} - ₹{self.amount} ({self.status})"

