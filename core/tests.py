from decimal import Decimal
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from .models import *
from .views import settle_payment

class FlowTests(TestCase):
    def setUp(self):
        self.org=User.objects.create_user("org",email="org@test.com",password="password123")
        self.mem=User.objects.create_user("mem",email="mem@test.com",password="password123")
        UserProfile.objects.create(user=self.org,role="organizer"); UserProfile.objects.create(user=self.mem)
        self.g=AkawoGroup.objects.create(group_name="Market Women",organizer=self.org,contribution_amount=Decimal("5000"))
        GroupMember.objects.create(user=self.org,group=self.g)
    def test_join_contribute_confirm_withdraw(self):
        self.client.force_login(self.mem)
        self.client.post(reverse("join_group"),{"referral_code":self.g.referral_code})
        self.assertTrue(GroupMember.objects.filter(user=self.mem,group=self.g).exists())
        self.client.post(reverse("contribute",args=[self.g.id]),{"amount":"5000","method":"manual"})
        c=Contribution.objects.get(member__user=self.mem); self.assertEqual(c.status,"pending")
        self.client.force_login(self.org)
        self.client.post(reverse("decide_contribution",args=[c.id]),{"decision":"approve"})
        c.refresh_from_db(); self.assertEqual(c.status,"completed"); self.assertEqual(self.g.wallet_balance,Decimal("5000"))
        self.client.force_login(self.mem)
        self.client.post(reverse("request_withdrawal",args=[self.g.id]),{"amount":"6000"})
        self.assertFalse(Withdrawal.objects.exists())
        self.client.post(reverse("request_withdrawal",args=[self.g.id]),{"amount":"5000"})
        w=Withdrawal.objects.get()
        self.client.force_login(self.org)
        self.client.post(reverse("decide_withdrawal",args=[w.id]),{"decision":"approve"})
        self.assertEqual(self.g.wallet_balance,Decimal("0"))
    def test_non_member_blocked(self):
        self.client.force_login(self.mem)
        self.assertEqual(self.client.get(reverse("group_detail",args=[self.g.id])).status_code,403)
    def test_settle_idempotent(self):
        m=GroupMember.objects.create(user=self.mem,group=self.g)
        Payment.objects.create(contributor=m,payer=self.mem,amount=Decimal("5000"),reference="REF1")
        settle_payment("REF1"); settle_payment("REF1")
        self.assertEqual(Contribution.objects.filter(reference="REF1").count(),1)
        self.assertEqual(Transaction.objects.filter(reference="REF1").count(),1)
    def test_signup_and_pages(self):
        r=self.client.post(reverse("signup"),{"username":"new","email":"n@test.com","password1":"password123","password2":"password123","role":"contributor"})
        self.assertEqual(r.status_code,302)
        for name in ("dashboard","my_groups","wallet","transactions","notifications","settings","create_group","join_group"):
            self.assertEqual(self.client.get(reverse(name)).status_code,200,name)

from unittest.mock import patch, Mock
from django.test import override_settings
import hashlib, hmac, json

@override_settings(PAYSTACK_SECRET_KEY="sk_test_sandboxkey")
class PaystackSandboxTests(TestCase):
    def setUp(self):
        self.org=User.objects.create_user("o2",email="o2@test.com",password="password123")
        UserProfile.objects.create(user=self.org,role="organizer")
        self.g=AkawoGroup.objects.create(group_name="Sandbox Group",organizer=self.org,contribution_amount=Decimal("5000"))
        self.m=GroupMember.objects.create(user=self.org,group=self.g)
        self.client.force_login(self.org)
    def test_initialize_redirects_to_paystack(self):
        fake=Mock(); fake.json.return_value={"status":True,"data":{"authorization_url":"https://checkout.paystack.com/test123"}}
        with patch("core.views.requests.post",return_value=fake) as post:
            r=self.client.post(reverse("contribute",args=[self.g.id]),{"amount":"5000","method":"paystack"})
        self.assertEqual(r.url,"https://checkout.paystack.com/test123")
        payload=post.call_args.kwargs["json"]; self.assertEqual(payload["amount"],500000)  # kobo
        self.assertTrue(Payment.objects.filter(status="initiated").exists())
    def test_callback_verifies_amount_and_settles_once(self):
        Payment.objects.create(contributor=self.m,payer=self.org,amount=Decimal("5000"),reference="SBX1")
        fake=Mock(); fake.json.return_value={"status":True,"data":{"status":"success","amount":500000,"currency":"NGN"}}
        with patch("core.views.requests.get",return_value=fake):
            self.client.get(reverse("payment_callback"),{"reference":"SBX1"})
            self.client.get(reverse("payment_callback"),{"reference":"SBX1"})
        self.assertEqual(Contribution.objects.filter(reference="SBX1",status="completed").count(),1)
    def test_callback_rejects_wrong_amount(self):
        Payment.objects.create(contributor=self.m,payer=self.org,amount=Decimal("5000"),reference="SBX2")
        fake=Mock(); fake.json.return_value={"status":True,"data":{"status":"success","amount":100,"currency":"NGN"}}
        with patch("core.views.requests.get",return_value=fake):
            self.client.get(reverse("payment_callback"),{"reference":"SBX2"})
        self.assertFalse(Contribution.objects.filter(reference="SBX2").exists())
    def test_webhook_signature(self):
        Payment.objects.create(contributor=self.m,payer=self.org,amount=Decimal("5000"),reference="SBX3")
        body=json.dumps({"event":"charge.success","data":{"reference":"SBX3","amount":500000}}).encode()
        sig=hmac.new(b"sk_test_sandboxkey",body,hashlib.sha512).hexdigest()
        r=self.client.post(reverse("paystack_webhook"),body,content_type="application/json",HTTP_X_PAYSTACK_SIGNATURE=sig)
        self.assertEqual(r.status_code,200)
        self.assertEqual(Contribution.objects.filter(reference="SBX3").count(),1)
        r=self.client.post(reverse("paystack_webhook"),body,content_type="application/json",HTTP_X_PAYSTACK_SIGNATURE="bad")
        self.assertEqual(r.status_code,400)


class RoleTests(TestCase):
    def test_signup_organizer_role_saved(self):
        r=self.client.post(reverse("signup"),{"username":"boss","email":"b@test.com","password1":"password123","password2":"password123","role":"organizer"})
        self.assertEqual(r.status_code,302)
        self.assertEqual(UserProfile.objects.get(user__username="boss").role,"organizer")
    def test_signup_contributor_role_saved(self):
        r=self.client.post(reverse("signup"),{"username":"saver","email":"s@test.com","password1":"password123","password2":"password123","role":"contributor"})
        self.assertEqual(r.status_code,302)
        self.assertEqual(UserProfile.objects.get(user__username="saver").role,"contributor")
    def test_select_role_view_get_and_post(self):
        u=User.objects.create_user("changer",email="c@test.com",password="password123")
        UserProfile.objects.create(user=u,role="contributor")
        self.client.force_login(u)
        self.assertEqual(reverse("select_role"),"/role/")
        self.assertEqual(self.client.get(reverse("select_role")).status_code,200)
        r=self.client.post(reverse("select_role"),{"role":"organizer"})
        self.assertRedirects(r,reverse("create_group"))
        self.assertEqual(UserProfile.objects.get(user=u).role,"organizer")
        r=self.client.post(reverse("select_role"),{"role":"contributor"})
        self.assertRedirects(r,reverse("join_group"))
        self.assertEqual(UserProfile.objects.get(user=u).role,"contributor")
    def test_select_role_rejects_bad_role_and_requires_login(self):
        self.assertEqual(self.client.get(reverse("select_role")).status_code,302)
        u=User.objects.create_user("guard",email="g@test.com",password="password123")
        UserProfile.objects.create(user=u,role="contributor")
        self.client.force_login(u)
        self.client.post(reverse("select_role"),{"role":"admin"})
        self.assertEqual(UserProfile.objects.get(user=u).role,"contributor")
    def test_contributor_joins_group_by_code(self):
        org=User.objects.create_user("org2",email="o@test.com",password="password123")
        UserProfile.objects.create(user=org,role="organizer")
        g=AkawoGroup.objects.create(group_name="Join Test",organizer=org,contribution_amount=Decimal("2000"))
        GroupMember.objects.create(user=org,group=g)
        self.client.post(reverse("signup"),{"username":"joiner","email":"j@test.com","password1":"password123","password2":"password123","role":"contributor"})
        r=self.client.post(reverse("join_group"),{"referral_code":g.referral_code.lower()})
        self.assertRedirects(r,reverse("group_detail",args=[g.id]))
        self.assertTrue(GroupMember.objects.filter(user__username="joiner",group=g).exists())
