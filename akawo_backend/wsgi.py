import os
from django.core.wsgi import get_wsgi_application
os.environ.setdefault("DJANGO_SETTINGS_MODULE","akawo_backend.settings")
application=get_wsgi_application()
