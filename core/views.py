import hashlib, hmac, json, uuid
from decimal import Decimal, InvalidOperation
import requests
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login as auth_login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Sum, Q
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from .models import *

def notify(user,msg,link=""):
    if user: Notification.objects.create(user=user,message=msg,link=link)
def profile(user):
    p,_=UserProfile.objects.get_or_create(user=user); return p
def money(v):
    try: return Decimal(str(v))
    except (InvalidOperation,TypeError): return None
def member_of(user,group):
    return GroupMember.objects.filter(user=user,group=group).select_related("group","user").first()
def record_tx(user,group,amount,typ,ref):
    Transaction.objects.get_or_create(reference=ref,defaults=dict(user=user,group=group,amount=amount,transaction_type=typ,status="completed"))

def index(request):
    if request.user.is_authenticated: return redirect("dashboard")
    return render(request,"index.html",{"paystack_ready":bool(settings.PAYSTACK_SECRET_KEY)})

def signup_view(request):
    if request.method=="POST":
        u=request.POST.get("username","").strip(); e=request.POST.get("email","").strip().lower()
        p1=request.POST.get("password1",""); p2=request.POST.get("password2",""); role=request.POST.get("role","contributor")
        if role not in ("organizer","contributor"): role="contributor"
        if not u or not e: messages.error(request,"Username and email are required.")
        elif p1!=p2: messages.error(request,"Passwords do not match.")
        elif len(p1)<8: messages.error(request,"Password must be at least 8 characters.")
        elif User.objects.filter(username__iexact=u).exists(): messages.error(request,"That username is taken.")
        elif User.objects.filter(email__iexact=e).exists(): messages.error(request,"That email already has an account.")
        else:
            user=User.objects.create_user(username=u,email=e,password=p1)
            UserProfile.objects.create(user=user,role=role,phone_number=request.POST.get("phone","").strip())
            auth_login(request,user); messages.success(request,"Welcome to AkawoX. Your account is ready.")
            return redirect("dashboard")
    return render(request,"signup.html")

def login_view(request):
    if request.method=="POST":
        ident=request.POST.get("username","").strip()
        user=authenticate(request,username=ident,password=request.POST.get("password",""))
        if not user and "@" in ident:
            found=User.objects.filter(email__iexact=ident).first()
            if found: user=authenticate(request,username=found.username,password=request.POST.get("password",""))
        if user:
            auth_login(request,user); profile(user)
            return redirect(request.POST.get("next") or "dashboard")
        messages.error(request,"Invalid username/email or password.")
    return render(request,"login.html",{"next":request.GET.get("next","")})

@login_required
def select_role_view(request):
    """Choose organizer/contributor. Route name/path kept compatible with the
    original repo (role/ -> select_role) so a mixed old-urls/new-views upload
    no longer crashes with AttributeError."""
    p=profile(request.user)
    if request.method=="POST":
        role=request.POST.get("role","").strip().lower()
        if role not in ("organizer","contributor"):
            messages.error(request,"Choose Organizer or Contributor.")
        else:
            p.role=role; p.save(update_fields=["role"])
            messages.success(request,f"You are set as {role}.")
            return redirect("create_group" if role=="organizer" else "join_group")
    return render(request,"select_role.html",{"profile":p})

@require_POST
def logout_view(request):
    logout(request); messages.success(request,"You have been logged out."); return redirect("index")

@login_required
def dashboard(request):
    p=profile(request.user)
    memberships=GroupMember.objects.filter(user=request.user).select_related("group","group__organizer")
    groups=[m.group for m in memberships]
    contributed=Contribution.objects.filter(member__user=request.user,status="completed").aggregate(s=Sum("amount"))["s"] or Decimal("0")
    withdrawn=Withdrawal.objects.filter(member__user=request.user,status="approved").aggregate(s=Sum("amount"))["s"] or Decimal("0")
    pending=Withdrawal.objects.filter(member__user=request.user,status="pending").count()
    if p.role=="organizer":
        pending+=Withdrawal.objects.filter(group__organizer=request.user,status="pending").exclude(member__user=request.user).count()
    ctx=dict(profile=p,memberships=memberships,groups=groups,contributed=contributed,withdrawn=withdrawn,
             pending_count=pending,unread=Notification.objects.filter(user=request.user,is_read=False).count(),
             recent=Transaction.objects.filter(user=request.user).order_by("-created_at")[:6],
             paystack_ready=bool(settings.PAYSTACK_SECRET_KEY))
    return render(request,"dashboard.html",ctx)

@login_required
def create_group(request):
    if request.method=="POST":
        name=request.POST.get("name","").strip(); amt=money(request.POST.get("contribution_amount"))
        cycle=request.POST.get("contribution_cycle","monthly")
        if not name: messages.error(request,"Give your group a name.")
        elif not amt or amt<=0: messages.error(request,"Enter a contribution amount above ₦0.")
        elif cycle not in ("weekly","monthly"): messages.error(request,"Choose weekly or monthly.")
        else:
            g=AkawoGroup.objects.create(group_name=name,organizer=request.user,description=request.POST.get("description","").strip(),
                contribution_amount=amt,contribution_cycle=cycle,withdrawal_schedule=request.POST.get("withdrawal_schedule","").strip())
            GroupMember.objects.create(user=request.user,group=g)
            pr=profile(request.user); pr.role="organizer"; pr.save(update_fields=["role"])
            messages.success(request,f"Group created. Invite code: {g.referral_code}")
            return redirect("group_detail",group_id=g.id)
    return render(request,"create_group.html")

@login_required
def join_group(request):
    if request.method=="POST":
        code=request.POST.get("referral_code","").strip().upper()
        g=AkawoGroup.objects.filter(referral_code=code,is_active=True).first()
        if not g: messages.error(request,"Invalid invite code. Check it and try again.")
        elif member_of(request.user,g): messages.info(request,"You are already a member of this group."); return redirect("group_detail",group_id=g.id)
        else:
            GroupMember.objects.create(user=request.user,group=g)
            notify(g.organizer,f"{request.user.username} joined {g.group_name}.",reverse("group_detail",args=[g.id]))
            messages.success(request,f"You joined {g.group_name}.")
            return redirect("group_detail",group_id=g.id)
    return render(request,"join_group.html")

@login_required
def my_groups(request):
    memberships=GroupMember.objects.filter(user=request.user).select_related("group","group__organizer")
    return render(request,"groups.html",{"memberships":memberships})

@login_required
def group_detail(request,group_id):
    g=get_object_or_404(AkawoGroup.objects.select_related("organizer"),id=group_id)
    me=member_of(request.user,g)
    if not me and g.organizer!=request.user: return HttpResponseForbidden("You are not a member of this group.")
    members=g.group_members.select_related("user").order_by("joined_at")
    contribs=Contribution.objects.filter(member__group=g).select_related("member__user").order_by("-created_at")[:30]
    withdrawals=g.withdrawals.select_related("member__user").order_by("-created_at")[:20]
    reports=g.reports.select_related("contributor").order_by("-created_at")[:10] if g.organizer==request.user else []
    return render(request,"group_detail.html",dict(group=g,me=me,members=members,contribs=contribs,
        withdrawals=withdrawals,reports=reports,is_organizer=g.organizer==request.user,
        paystack_ready=bool(settings.PAYSTACK_SECRET_KEY)))

@login_required
@require_POST
def contribute(request,group_id):
    g=get_object_or_404(AkawoGroup,id=group_id)
    target_id=request.POST.get("member_id")
    if target_id and g.organizer==request.user:
        member=get_object_or_404(GroupMember,id=target_id,group=g)
    else:
        member=member_of(request.user,g)
        if not member: return HttpResponseForbidden("Join this group first.")
    amt=money(request.POST.get("amount")) or g.contribution_amount
    if amt<=0: messages.error(request,"Amount must be above ₦0."); return redirect("group_detail",group_id=g.id)
    method=request.POST.get("method","manual")
    ref="AKW-"+uuid.uuid4().hex[:16].upper()
    if method=="paystack":
        if not settings.PAYSTACK_SECRET_KEY:
            messages.error(request,"Online payment is not configured yet. Use cash/transfer and the organizer will confirm it.")
            return redirect("group_detail",group_id=g.id)
        if not request.user.email:
            messages.error(request,"Add an email in Settings before paying online."); return redirect("settings")
        Payment.objects.create(contributor=member,payer=request.user,amount=amt,reference=ref)
        try:
            r=requests.post("https://api.paystack.co/transaction/initialize",
                headers={"Authorization":f"Bearer {settings.PAYSTACK_SECRET_KEY}","Content-Type":"application/json"},
                json={"email":request.user.email,"amount":int(amt*100),"reference":ref,
                      "callback_url":request.build_absolute_uri(reverse("payment_callback")),
                      "metadata":{"group_id":g.id,"member_id":member.id}},timeout=20)
            data=r.json()
        except requests.RequestException:
            messages.error(request,"Could not reach Paystack. Try again."); return redirect("group_detail",group_id=g.id)
        if data.get("status") and data.get("data",{}).get("authorization_url"):
            return redirect(data["data"]["authorization_url"])
        Payment.objects.filter(reference=ref).update(status="failed")
        messages.error(request,data.get("message","Payment could not start."))
        return redirect("group_detail",group_id=g.id)
    c=Contribution.objects.create(member=member,amount=amt,reference=ref,method="manual",paid_by=request.user,
        status="completed" if g.organizer==request.user else "pending",note=request.POST.get("note","").strip(),
        confirmed_at=timezone.now() if g.organizer==request.user else None)
    if c.status=="completed":
        record_tx(member.user,g,amt,"contribution",ref)
        messages.success(request,"Contribution recorded and confirmed.")
    else:
        notify(g.organizer,f"{request.user.username} recorded a ₦{amt:,.2f} contribution in {g.group_name} for confirmation.",reverse("group_detail",args=[g.id]))
        messages.success(request,"Contribution recorded. The organizer will confirm it.")
    return redirect("group_detail",group_id=g.id)

@login_required
@require_POST
def decide_contribution(request,contribution_id):
    c=get_object_or_404(Contribution.objects.select_related("member__group","member__user"),id=contribution_id)
    g=c.member.group
    if g.organizer!=request.user: return HttpResponseForbidden("Only the organizer can confirm contributions.")
    if c.status!="pending": messages.info(request,"That contribution was already decided.")
    elif request.POST.get("decision")=="approve":
        c.status="completed"; c.confirmed_at=timezone.now(); c.save(update_fields=["status","confirmed_at"])
        record_tx(c.member.user,g,c.amount,"contribution",c.reference)
        notify(c.member.user,f"Your ₦{c.amount:,.2f} contribution to {g.group_name} was confirmed.",reverse("group_detail",args=[g.id]))
        messages.success(request,"Contribution confirmed.")
    else:
        c.status="rejected"; c.save(update_fields=["status"])
        notify(c.member.user,f"Your contribution record in {g.group_name} was rejected. Contact the organizer.",reverse("group_detail",args=[g.id]))
        messages.success(request,"Contribution rejected.")
    return redirect("group_detail",group_id=g.id)

def settle_payment(reference):
    """Idempotent: callback and webhook can both fire safely."""
    with transaction.atomic():
        pay=Payment.objects.select_for_update().select_related("contributor__group","contributor__user","payer").filter(reference=reference).first()
        if not pay: return None
        if pay.status=="success": return pay
        pay.status="success"; pay.save(update_fields=["status","updated_at"])
        c,_=Contribution.objects.get_or_create(reference=reference,defaults=dict(member=pay.contributor,amount=pay.amount,
            method="paystack",paid_by=pay.payer,status="completed",confirmed_at=timezone.now()))
        if c.status!="completed":
            c.status="completed"; c.confirmed_at=timezone.now(); c.save(update_fields=["status","confirmed_at"])
        record_tx(pay.contributor.user,pay.contributor.group,pay.amount,"contribution",reference)
        notify(pay.contributor.user,f"₦{pay.amount:,.2f} contribution confirmed in {pay.contributor.group.group_name}.",
               reverse("group_detail",args=[pay.contributor.group.id]))
        return pay

def payment_callback(request):
    ref=request.GET.get("reference","")
    if not ref or not settings.PAYSTACK_SECRET_KEY:
        messages.error(request,"Payment could not be verified."); return redirect("dashboard" if request.user.is_authenticated else "index")
    try:
        r=requests.get(f"https://api.paystack.co/transaction/verify/{ref}",
            headers={"Authorization":f"Bearer {settings.PAYSTACK_SECRET_KEY}"},timeout=20); data=r.json()
    except requests.RequestException:
        messages.error(request,"Verification timed out. Check Transactions before paying again."); return redirect("transactions")
    pay=Payment.objects.filter(reference=ref).first()
    ok=(data.get("status") and data.get("data",{}).get("status")=="success" and pay
        and Decimal(data["data"]["amount"])==pay.amount*100 and data["data"].get("currency","NGN")=="NGN")
    if ok:
        settle_payment(ref); messages.success(request,"Payment successful. Contribution confirmed.")
        return redirect("group_detail",group_id=pay.contributor.group.id)
    if pay and pay.status!="success": pay.status="failed"; pay.save(update_fields=["status","updated_at"])
    messages.error(request,"Payment was not successful. No contribution was recorded.")
    return redirect("dashboard" if request.user.is_authenticated else "index")

@csrf_exempt
@require_POST
def paystack_webhook(request):
    if not settings.PAYSTACK_SECRET_KEY: return HttpResponse(status=503)
    sig=request.META.get("HTTP_X_PAYSTACK_SIGNATURE","")
    expected=hmac.new(settings.PAYSTACK_SECRET_KEY.encode(),request.body,hashlib.sha512).hexdigest()
    if not hmac.compare_digest(sig,expected): return HttpResponse(status=400)
    try: data=json.loads(request.body)
    except ValueError: return HttpResponse(status=400)
    if data.get("event")=="charge.success":
        ref=data.get("data",{}).get("reference","")
        pay=Payment.objects.filter(reference=ref).first()
        if pay and Decimal(data["data"].get("amount",0))==pay.amount*100:
            settle_payment(ref)
    return HttpResponse(status=200)

@login_required
@require_POST
def request_withdrawal(request,group_id):
    g=get_object_or_404(AkawoGroup,id=group_id); me=member_of(request.user,g)
    if not me: return HttpResponseForbidden("Join this group first.")
    amt=money(request.POST.get("amount"))
    if not amt or amt<=0: messages.error(request,"Enter an amount above ₦0.")
    elif amt>g.wallet_balance: messages.error(request,f"Amount is above the group wallet balance (₦{g.wallet_balance:,.2f}).")
    elif Withdrawal.objects.filter(member=me,status="pending").exists(): messages.error(request,"You already have a pending withdrawal request in this group.")
    else:
        Withdrawal.objects.create(member=me,group=g,amount=amt,note=request.POST.get("note","").strip())
        if g.organizer!=request.user:
            notify(g.organizer,f"{request.user.username} requested ₦{amt:,.2f} withdrawal from {g.group_name}.",reverse("group_detail",args=[g.id]))
        messages.success(request,"Withdrawal requested. The organizer will review it.")
    return redirect("group_detail",group_id=g.id)

@login_required
@require_POST
def decide_withdrawal(request,withdrawal_id):
    w=get_object_or_404(Withdrawal.objects.select_related("group","member__user"),id=withdrawal_id)
    if w.group.organizer!=request.user: return HttpResponseForbidden("Only the organizer can decide withdrawals.")
    if w.status!="pending": messages.info(request,"That withdrawal was already decided.")
    elif request.POST.get("decision")=="approve":
        if w.amount>w.group.wallet_balance:
            messages.error(request,"Group wallet no longer has enough balance for this withdrawal.")
        else:
            w.status="approved"; w.decided_by=request.user; w.decided_at=timezone.now()
            w.save(update_fields=["status","decided_by","decided_at"])
            record_tx(w.member.user,w.group,w.amount,"withdrawal",f"WDR-{w.id}")
            notify(w.member.user,f"Your ₦{w.amount:,.2f} withdrawal from {w.group.group_name} was approved. Payout is sent to your bank details in Settings.",
                   reverse("group_detail",args=[w.group.id]))
            messages.success(request,"Withdrawal approved and recorded. Send the bank transfer to the member.")
    else:
        w.status="rejected"; w.decided_by=request.user; w.decided_at=timezone.now()
        w.save(update_fields=["status","decided_by","decided_at"])
        notify(w.member.user,f"Your withdrawal request in {w.group.group_name} was rejected.",reverse("group_detail",args=[w.group.id]))
        messages.success(request,"Withdrawal rejected.")
    return redirect("group_detail",group_id=w.group.id)

@login_required
@require_POST
def remove_member(request,group_id,member_id):
    g=get_object_or_404(AkawoGroup,id=group_id)
    if g.organizer!=request.user: return HttpResponseForbidden("Only the organizer can remove members.")
    m=get_object_or_404(GroupMember,id=member_id,group=g)
    if m.user==g.organizer: messages.error(request,"The organizer cannot be removed.")
    elif m.total_contributed>0: messages.error(request,"This member has confirmed contributions, so their record must stay for transparency.")
    else:
        notify(m.user,f"You were removed from {g.group_name}."); m.delete(); messages.success(request,"Member removed.")
    return redirect("group_detail",group_id=g.id)

@login_required
@require_POST
def send_reminder(request,group_id):
    g=get_object_or_404(AkawoGroup,id=group_id)
    if g.organizer!=request.user: return HttpResponseForbidden("Only the organizer can send reminders.")
    n=0
    for m in g.group_members.exclude(user=request.user):
        notify(m.user,f"Reminder: ₦{g.contribution_amount:,.2f} {g.contribution_cycle} contribution for {g.group_name}.",
               reverse("group_detail",args=[g.id])); n+=1
    messages.success(request,f"Reminder sent to {n} member(s).")
    return redirect("group_detail",group_id=g.id)

@login_required
@require_POST
def report_group(request,group_id):
    g=get_object_or_404(AkawoGroup,id=group_id)
    if not member_of(request.user,g): return HttpResponseForbidden("Join this group first.")
    msg=request.POST.get("message","").strip()
    if msg:
        Report.objects.create(group=g,contributor=request.user,message=msg)
        messages.success(request,"Report sent. It is visible to the organizer and platform admin.")
    return redirect("group_detail",group_id=g.id)

@login_required
@require_POST
def resolve_report(request,report_id):
    r=get_object_or_404(Report.objects.select_related("group"),id=report_id)
    if r.group.organizer!=request.user and not request.user.is_staff: return HttpResponseForbidden("Not allowed.")
    r.is_resolved=True; r.save(update_fields=["is_resolved"]); messages.success(request,"Report marked resolved.")
    return redirect("group_detail",group_id=r.group.id)

@login_required
def wallet(request):
    memberships=GroupMember.objects.filter(user=request.user).select_related("group")
    contributed=Contribution.objects.filter(member__user=request.user,status="completed").aggregate(s=Sum("amount"))["s"] or Decimal("0")
    withdrawn=Withdrawal.objects.filter(member__user=request.user,status="approved").aggregate(s=Sum("amount"))["s"] or Decimal("0")
    return render(request,"wallet.html",dict(memberships=memberships,contributed=contributed,withdrawn=withdrawn,
        withdrawals=Withdrawal.objects.filter(member__user=request.user).select_related("group").order_by("-created_at")[:20]))

@login_required
def transactions(request):
    return render(request,"transactions.html",{"items":Transaction.objects.filter(user=request.user).select_related("group").order_by("-created_at")[:100]})

@login_required
def notifications(request):
    items=Notification.objects.filter(user=request.user)[:100]
    return render(request,"notifications.html",{"items":items})

@login_required
@require_POST
def mark_read(request,notification_id=None):
    qs=Notification.objects.filter(user=request.user,is_read=False)
    if notification_id: qs=qs.filter(id=notification_id)
    qs.update(is_read=True); return redirect("notifications")

@login_required
def settings_view(request):
    p=profile(request.user)
    if request.method=="POST":
        request.user.email=request.POST.get("email","").strip(); request.user.save(update_fields=["email"])
        p.phone_number=request.POST.get("phone_number","").strip(); p.bank_name=request.POST.get("bank_name","").strip()
        p.account_number=request.POST.get("account_number","").strip(); p.account_name=request.POST.get("account_name","").strip()
        role=request.POST.get("role",p.role)
        if role in ("organizer","contributor"): p.role=role
        p.save(); messages.success(request,"Settings saved."); return redirect("settings")
    return render(request,"settings.html",{"profile":p})

def simple(template):
    def v(request): return render(request,template)
    return v
terms=simple("terms.html"); policy=simple("policy.html"); support=simple("support.html")
