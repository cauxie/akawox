import secrets, string
from decimal import Decimal
from django.db import models
from django.contrib.auth.models import User
from django.db.models import Sum

def code():
    return "".join(secrets.choice(string.ascii_uppercase+string.digits) for _ in range(8))

class UserProfile(models.Model):
    ROLE=(("organizer","Organizer"),("contributor","Contributor"))
    user=models.OneToOneField(User,on_delete=models.CASCADE,related_name="profile")
    role=models.CharField(max_length=20,choices=ROLE,default="contributor")
    phone_number=models.CharField(max_length=20,blank=True)
    bank_name=models.CharField(max_length=80,blank=True)
    account_number=models.CharField(max_length=20,blank=True)
    account_name=models.CharField(max_length=100,blank=True)
    def __str__(self): return f"{self.user.username} ({self.role})"

class AkawoGroup(models.Model):
    CYCLE=(("weekly","Weekly"),("monthly","Monthly"))
    group_name=models.CharField(max_length=100)
    organizer=models.ForeignKey(User,on_delete=models.CASCADE,related_name="organized_groups")
    description=models.TextField(blank=True)
    contribution_cycle=models.CharField(max_length=10,choices=CYCLE,default="monthly")
    contribution_amount=models.DecimalField(max_digits=12,decimal_places=2)
    withdrawal_schedule=models.CharField(max_length=120,blank=True,help_text="e.g. Payout every last Friday")
    referral_code=models.CharField(max_length=12,unique=True,default=code)
    is_active=models.BooleanField(default=True)
    created_at=models.DateTimeField(auto_now_add=True)
    def __str__(self): return self.group_name
    @property
    def total_collected(self):
        return Contribution.objects.filter(member__group=self,status="completed").aggregate(s=Sum("amount"))["s"] or Decimal("0")
    @property
    def total_withdrawn(self):
        return Withdrawal.objects.filter(group=self,status="approved").aggregate(s=Sum("amount"))["s"] or Decimal("0")
    @property
    def wallet_balance(self): return self.total_collected-self.total_withdrawn
    @property
    def member_count(self): return self.group_members.count()

class GroupMember(models.Model):
    user=models.ForeignKey(User,on_delete=models.CASCADE,related_name="memberships")
    group=models.ForeignKey(AkawoGroup,on_delete=models.CASCADE,related_name="group_members")
    joined_at=models.DateTimeField(auto_now_add=True)
    class Meta: unique_together=("user","group")
    def __str__(self): return f"{self.user.username} · {self.group.group_name}"
    @property
    def total_contributed(self):
        return self.contributions.filter(status="completed").aggregate(s=Sum("amount"))["s"] or Decimal("0")
    @property
    def total_withdrawn(self):
        return self.withdrawals.filter(status="approved").aggregate(s=Sum("amount"))["s"] or Decimal("0")

class Payment(models.Model):
    STATUS=(("initiated","Initiated"),("success","Success"),("failed","Failed"))
    contributor=models.ForeignKey(GroupMember,on_delete=models.CASCADE,related_name="payments")
    payer=models.ForeignKey(User,on_delete=models.SET_NULL,null=True,blank=True)
    amount=models.DecimalField(max_digits=12,decimal_places=2)
    reference=models.CharField(max_length=100,unique=True)
    status=models.CharField(max_length=20,choices=STATUS,default="initiated")
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)

class Contribution(models.Model):
    STATUS=(("pending","Pending confirmation"),("completed","Completed"),("rejected","Rejected"))
    METHOD=(("paystack","Paystack"),("manual","Cash / transfer"))
    member=models.ForeignKey(GroupMember,on_delete=models.CASCADE,related_name="contributions")
    amount=models.DecimalField(max_digits=12,decimal_places=2)
    reference=models.CharField(max_length=100,unique=True)
    method=models.CharField(max_length=20,choices=METHOD,default="manual")
    paid_by=models.ForeignKey(User,on_delete=models.SET_NULL,null=True,blank=True)
    status=models.CharField(max_length=20,choices=STATUS,default="pending")
    note=models.TextField(blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    confirmed_at=models.DateTimeField(null=True,blank=True)

class Withdrawal(models.Model):
    STATUS=(("pending","Pending"),("approved","Approved"),("rejected","Rejected"))
    member=models.ForeignKey(GroupMember,on_delete=models.CASCADE,related_name="withdrawals")
    group=models.ForeignKey(AkawoGroup,on_delete=models.CASCADE,related_name="withdrawals")
    amount=models.DecimalField(max_digits=12,decimal_places=2)
    status=models.CharField(max_length=20,choices=STATUS,default="pending")
    note=models.TextField(blank=True)
    decided_by=models.ForeignKey(User,on_delete=models.SET_NULL,null=True,blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    decided_at=models.DateTimeField(null=True,blank=True)

class Transaction(models.Model):
    TYPES=(("contribution","Contribution"),("withdrawal","Withdrawal"),("payment","Payment"))
    user=models.ForeignKey(User,on_delete=models.CASCADE,related_name="transactions")
    group=models.ForeignKey(AkawoGroup,on_delete=models.SET_NULL,null=True,blank=True)
    amount=models.DecimalField(max_digits=12,decimal_places=2)
    transaction_type=models.CharField(max_length=20,choices=TYPES)
    reference=models.CharField(max_length=100,unique=True)
    status=models.CharField(max_length=20,default="completed")
    created_at=models.DateTimeField(auto_now_add=True)

class Report(models.Model):
    group=models.ForeignKey(AkawoGroup,on_delete=models.CASCADE,related_name="reports")
    contributor=models.ForeignKey(User,on_delete=models.CASCADE)
    message=models.TextField()
    is_resolved=models.BooleanField(default=False)
    created_at=models.DateTimeField(auto_now_add=True)

class Notification(models.Model):
    user=models.ForeignKey(User,on_delete=models.CASCADE,related_name="notifications")
    message=models.TextField()
    link=models.CharField(max_length=200,blank=True)
    is_read=models.BooleanField(default=False)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta: ordering=["-created_at"]
