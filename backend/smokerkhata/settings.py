"""
Django settings for smokerkhata project.
Configured via django-environ. Single settings file adhering to 12-factor principles.
"""

from pathlib import Path
import environ
import os
from django.core.exceptions import ImproperlyConfigured

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# Initialize environ
env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DATABASE_URL=(str, 'sqlite:///' + str(BASE_DIR / 'db.sqlite3')),
    CORS_ALLOWED_ORIGINS=(list, []),
    CONN_MAX_AGE=(int, 60),
    SMS_BACKEND=(str, 'accounts.sms.console.ConsoleSMSBackend'),
    SENTRY_DSN=(str, ''),
    ENVIRONMENT=(str, 'development'),
    GEMINI_API_KEY=(str, ''),
    GEMINI_PRIMARY_MODEL=(str, 'gemini-2.5-flash'),
    GEMINI_FALLBACK_MODEL=(str, 'gemini-2.5-flash-lite'),
    ADMIN_ALLOWED_IPS=(str, ''),
    TRUSTED_PROXY_IPS=(str, ''),
    RAZORPAY_KEY_ID=(str, ''),
    RAZORPAY_KEY_SECRET=(str, ''),
    RAZORPAY_WEBHOOK_SECRET=(str, 'test_secret'),
    PLAY_BILLING_WEBHOOK_SECRET=(str, ''),
    OTP_LOCKOUT_SECONDS=(int, 900),
    OTP_MAX_VERIFY_ATTEMPTS=(int, 3),
    OTP_SENDER=(str, 'accounts.otp.email.EmailOTPSender'),
    EMAIL_BACKEND=(str, 'django.core.mail.backends.console.EmailBackend'),
    EMAIL_HOST=(str, 'smtp-relay.brevo.com'),
    EMAIL_PORT=(int, 587),
    EMAIL_USE_TLS=(bool, True),
    EMAIL_HOST_USER=(str, ''),
    EMAIL_HOST_PASSWORD=(str, ''),
    DEFAULT_FROM_EMAIL=(str, 'Kharcha Khata <no-reply@kharchakhata.com>'),
)

# Read .env file if it exists
env_file = BASE_DIR.parent / '.env'
if env_file.exists():
    environ.Env.read_env(str(env_file))

# Security: require DJANGO_SECRET_KEY and ALLOWED_HOSTS from environment with no fallbacks
try:
    SECRET_KEY = env('DJANGO_SECRET_KEY')
    if not SECRET_KEY:
        raise ImproperlyConfigured("Set the DJANGO_SECRET_KEY environment variable")
except ImproperlyConfigured:
    raise ImproperlyConfigured("Set the DJANGO_SECRET_KEY environment variable")

DEBUG = env('DJANGO_DEBUG')

try:
    ALLOWED_HOSTS = env.list('ALLOWED_HOSTS')
    if not ALLOWED_HOSTS:
        raise ImproperlyConfigured("Set the ALLOWED_HOSTS environment variable")
except ImproperlyConfigured:
    raise ImproperlyConfigured("Set the ALLOWED_HOSTS environment variable")
GEMINI_API_KEY = env('GEMINI_API_KEY')
GEMINI_PRIMARY_MODEL = env('GEMINI_PRIMARY_MODEL')
GEMINI_FALLBACK_MODEL = env('GEMINI_FALLBACK_MODEL')
ADMIN_ALLOWED_IPS = env('ADMIN_ALLOWED_IPS')
TRUSTED_PROXY_IPS = env('TRUSTED_PROXY_IPS')
RAZORPAY_KEY_ID = env('RAZORPAY_KEY_ID')
RAZORPAY_KEY_SECRET = env('RAZORPAY_KEY_SECRET')
RAZORPAY_WEBHOOK_SECRET = env('RAZORPAY_WEBHOOK_SECRET')
PLAY_BILLING_WEBHOOK_SECRET = env('PLAY_BILLING_WEBHOOK_SECRET')
APP_NAME = 'Kharcha Khata'
OTP_LOCKOUT_SECONDS = env('OTP_LOCKOUT_SECONDS')
OTP_MAX_VERIFY_ATTEMPTS = env('OTP_MAX_VERIFY_ATTEMPTS')

# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'whitenoise.runserver_nostatic',
    'django.contrib.staticfiles',

    # Third-party apps
    'rest_framework',
    'django_q',

    # Domain apps (all 16 modular apps per D-09)
    'common.apps.CommonConfig',
    'accounts.apps.AccountsConfig',
    'shops.apps.ShopsConfig',
    'health.apps.HealthConfig',
    'inventory.apps.InventoryConfig',
    'ledgers.apps.LedgersConfig',
    'billing.apps.BillingConfig',
    'cashbook.apps.CashbookConfig',
    'sync.apps.SyncConfig',
    'audit.apps.AuditConfig',
    'reports.apps.ReportsConfig',
    'subscriptions.apps.SubscriptionsConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'common.middleware.AdminIPAllowlistMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'smokerkhata.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'smokerkhata.wsgi.application'
ASGI_APPLICATION = 'smokerkhata.asgi.application'

# Database configuration
DATABASES = {
    'default': env.db('DATABASE_URL')
}
DATABASES['default']['CONN_MAX_AGE'] = env('CONN_MAX_AGE')

# Custom User Model
AUTH_USER_MODEL = 'accounts.User'

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internationalization
LANGUAGE_CODE = 'en-in'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# Logging — redact Indian phone numbers from all log output (PHON-05)
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'phone_masking': {
            '()': 'common.phone.PhoneMaskingFilter',
        },
    },
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'filters': ['phone_masking'],
            'formatter': 'verbose',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'INFO',
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': 'WARNING',
            'propagate': False,
        },
    },
}

# Static files (CSS, JavaScript, Images)
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'
STATICFILES_DIRS = []
static_pwa = BASE_DIR / 'static_pwa'
if static_pwa.exists():
    STATICFILES_DIRS.append(static_pwa)

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Cache configuration - Database Cache (No Redis per specification)
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'cache_table',
        'TIMEOUT': 300,
    }
}

# Django-Q2 configuration - Postgres ORM broker only (No Redis/Celery)
Q_CLUSTER = {
    'name': 'smokerkhata',
    'workers': env.int('WEB_CONCURRENCY', default=2),
    'recycle': 500,
    'timeout': 60,
    'retry': 120,
    'queue_limit': 50,
    'bulk': 10,
    'orm': 'default',
}

# Django REST Framework
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'accounts.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
        'subscriptions.permissions.EnforceSubscriptionStatus',
    ),
    'DEFAULT_RENDERER_CLASSES': (
        'rest_framework.renderers.JSONRenderer',
    ),
    'EXCEPTION_HANDLER': 'common.exceptions.api_exception_handler',
}

# SMS & Email OTP Provider Backends
SMS_BACKEND = env('SMS_BACKEND')
OTP_SENDER = env('OTP_SENDER')
EMAIL_BACKEND = env('EMAIL_BACKEND')
EMAIL_HOST = env('EMAIL_HOST')
EMAIL_PORT = env('EMAIL_PORT')
EMAIL_USE_TLS = env('EMAIL_USE_TLS')
EMAIL_HOST_USER = env('EMAIL_HOST_USER')
EMAIL_HOST_PASSWORD = env('EMAIL_HOST_PASSWORD')
DEFAULT_FROM_EMAIL = env('DEFAULT_FROM_EMAIL')

# Security settings in production
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = env.bool('SECURE_SSL_REDIRECT', default=False)
    SECURE_REDIRECT_EXEMPT = [r'^healthz/?$']
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'

# Sentry initialization
SENTRY_DSN = env('SENTRY_DSN')
if SENTRY_DSN:
    import sentry_sdk
    from sentry_sdk.integrations.django import DjangoIntegration
    from smokerkhata.observability import before_send_scrub_pii

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=[DjangoIntegration()],
        traces_sample_rate=0.1,
        send_default_pii=False,
        before_send=before_send_scrub_pii,
        environment=env('ENVIRONMENT'),
    )
