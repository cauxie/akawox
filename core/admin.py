from django.contrib import admin
from .models import *
for m in (UserProfile,AkawoGroup,GroupMember,Payment,Contribution,Withdrawal,Transaction,Report,Notification):
    admin.site.register(m)
