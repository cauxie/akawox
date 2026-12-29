from django.conf import settings
def paystack(request):
    key=settings.PAYSTACK_SECRET_KEY or ""
    mode="test" if key.startswith("sk_test") else "live" if key.startswith("sk_live") else ""
    return {"paystack_ready":bool(key),"paystack_mode":mode}
