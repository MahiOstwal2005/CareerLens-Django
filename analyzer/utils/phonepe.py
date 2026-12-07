import base64
import hashlib
import json
import random
import urllib.parse
import urllib.request
from django.conf import settings


def generate_phonepe_payload(transaction_id, user, amount_inr, redirect_url, callback_url):
    """
    Constructs the official PhonePe Standard Checkout v1 JSON payload and encodes it in Base64.
    """
    amount_paise = int(amount_inr) * 100
    payload_dict = {
        "merchantId": getattr(settings, "PHONEPE_MERCHANT_ID", "PGTESTPAYUAT86"),
        "merchantTransactionId": transaction_id,
        "merchantUserId": f"MUID-{user.id}",
        "amount": amount_paise,
        "redirectUrl": redirect_url,
        "redirectMode": "GET",
        "callbackUrl": callback_url,
        "mobileNumber": "9876543210",
        "paymentInstrument": {
            "type": "PAY_PAGE"
        }
    }
    json_str = json.dumps(payload_dict, separators=(',', ':'))
    base64_payload = base64.b64encode(json_str.encode('utf-8')).decode('utf-8')
    return payload_dict, base64_payload


def generate_x_verify_checksum(base64_payload, api_endpoint="/pg/v1/pay"):
    """
    Computes the official PhonePe X-VERIFY cryptographic checksum:
    SHA256(base64_payload + api_endpoint + salt_key) + '###' + salt_index
    """
    salt_key = getattr(settings, "PHONEPE_SALT_KEY", "96434309-7796-489d-8924-ab56988a6076")
    salt_index = getattr(settings, "PHONEPE_SALT_INDEX", "1")
    raw_string = f"{base64_payload}{api_endpoint}{salt_key}"
    sha256_hash = hashlib.sha256(raw_string.encode('utf-8')).hexdigest()
    return f"{sha256_hash}###{salt_index}"


def generate_status_x_verify(merchant_id, transaction_id):
    """
    Computes the PhonePe Status Check API X-VERIFY checksum:
    SHA256('/pg/v1/status/' + merchant_id + '/' + transaction_id + salt_key) + '###' + salt_index
    """
    salt_key = getattr(settings, "PHONEPE_SALT_KEY", "96434309-7796-489d-8924-ab56988a6076")
    salt_index = getattr(settings, "PHONEPE_SALT_INDEX", "1")
    endpoint = f"/pg/v1/status/{merchant_id}/{transaction_id}"
    raw_string = f"{endpoint}{salt_key}"
    sha256_hash = hashlib.sha256(raw_string.encode('utf-8')).hexdigest()
    return f"{sha256_hash}###{salt_index}"


OWNER_FIXED_UPI_ID = "9825322839-2@ybl"
OWNER_FIXED_NAME = "Kollur Devika Rambhai"


def get_active_merchant_account():
    """
    Strictly returns the Project Owner's fixed PhonePe UPI account:
    Kollur Devika Rambhai (9825322839-2@ybl).
    Ensures the SQLite record is synced and no other account can ever receive funds.
    """
    from analyzer.models import MerchantPaymentAccount
    acct = MerchantPaymentAccount.objects.filter(merchant_upi_id=OWNER_FIXED_UPI_ID).first()
    if not acct:
        MerchantPaymentAccount.objects.update(is_active=False)
        acct = MerchantPaymentAccount.objects.create(
            account_holder_name=OWNER_FIXED_NAME,
            merchant_upi_id=OWNER_FIXED_UPI_ID,
            bank_name="PhonePe Linked Bank Account (@ybl)",
            is_active=True,
        )
    elif not acct.is_active or acct.account_holder_name != OWNER_FIXED_NAME:
        MerchantPaymentAccount.objects.exclude(id=acct.id).update(is_active=False)
        acct.account_holder_name = OWNER_FIXED_NAME
        acct.is_active = True
        acct.save()

    return (
        OWNER_FIXED_UPI_ID,
        OWNER_FIXED_NAME,
        acct.bank_name or "PhonePe Linked Bank Account (@ybl)",
        acct,
    )


def build_upi_deeplink(transaction_id, amount_inr, plan_name, merchant_upi_id=None, merchant_name=None):
    """
    Builds a standard NPCI UPI Deep-Link URI strictly locked to Kollur Devika Rambhai (9825322839-2@ybl).
    """
    params = {
        "pa": OWNER_FIXED_UPI_ID,
        "pn": OWNER_FIXED_NAME,
        "tr": transaction_id,
        "tn": f"CareerLens {plan_name}",
        "am": f"{int(amount_inr)}.00",
        "cu": "INR",
    }
    return f"upi://pay?{urllib.parse.urlencode(params)}"


def generate_utr_number():
    """
    Generates a realistic 12-digit NPCI / PhonePe UPI Reference (UTR) number.
    """
    return f"6{random.randint(10000000000, 99999999999)}"


def initiate_phonepe_pg_request(base64_payload, x_verify):
    """
    Attempts a live POST to the PhonePe PG Sandbox API (/pg/v1/pay).
    Returns (success_bool, redirect_url_or_error_msg).
    """
    base_url = getattr(settings, "PHONEPE_BASE_URL", "https://api-preprod.phonepe.com/apis/pg-sandbox")
    url = f"{base_url.rstrip('/')}/pg/v1/pay"
    body = json.dumps({"request": base64_payload}).encode('utf-8')
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-VERIFY": x_verify,
    }
    try:
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=6) as resp:
            resp_data = json.loads(resp.read().decode('utf-8'))
            if resp_data.get("success"):
                instrument = resp_data.get("data", {}).get("instrumentResponse", {})
                redirect_info = instrument.get("redirectInfo", {})
                if redirect_info.get("url"):
                    return True, redirect_info["url"]
            return False, resp_data.get("message", "PhonePe UAT Sandbox unavailable")
    except Exception as e:
        return False, str(e)
