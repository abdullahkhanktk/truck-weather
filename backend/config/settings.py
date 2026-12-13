import os
from secrets import token_urlsafe

PRODUCTION = os.environ.get("DJANGO_PRODUCTION") == "1"
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"] if PRODUCTION else (
    os.environ.get("DJANGO_SECRET_KEY") or token_urlsafe(48)
)
DEBUG = not PRODUCTION and os.environ.get("DJANGO_DEBUG") == "1"
host_list = os.environ["DJANGO_ALLOWED_HOSTS"] if PRODUCTION else (
    os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
)
ALLOWED_HOSTS = [host.strip() for host in host_list.split(",") if host.strip()]
ROOT_URLCONF = "config.urls"
USE_TZ = True
DATA_UPLOAD_MAX_MEMORY_SIZE = 4096

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

if PRODUCTION:
    # The local reverse proxy terminates TLS. Bind the WSGI server to loopback.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31_536_000
