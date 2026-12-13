"""Django 4.2"""
from django.utils.translation import gettext_lazy as _
from django.contrib.messages import constants as message_constants
import os
import environ

ROOT_DIR = environ.Path(__file__) - 3  # (/a/b/myfile.py - 3 = /)
APPS_DIR = ROOT_DIR.path('main')
CONF_DIR = ROOT_DIR.path('config')
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

env = environ.Env()
env.read_env('.env')

SECRET_KEY = os.environ.get("SECRET_KEY", default='8na#(#x@0i*3ah%&$-q)b&wqu5ct_a3))d8-sqk-ux*5lol*wl')

# env.bool, not bool(): bool("False") and bool("0") are both True, which used to turn
# DEBUG on for anyone who followed the docs and set DEBUG=False (or DEBUG: 0 in compose).
DEBUG = env.bool("DEBUG", default=False)

SITE_ID = int(os.environ.get("SITE_ID", default='1'))

INSTALLED_APPS = [
    'jet.dashboard',
    'jet',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    "django.contrib.sites",

    'rest_framework',
    'rest_framework.authtoken',

    'main.api',
    'main.core',
    'main.users',
    'main.web',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # Serves collected static files under gunicorn, so the panel keeps its CSS/JS with DEBUG off.
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    "django.contrib.sites.middleware.CurrentSiteMiddleware",
    'main.core.middleware.UserAgentMiddleware',
    'main.core.middleware.security_headers',
    'main.users.middleware.LastUserActivityMiddleware',
]

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [str(APPS_DIR.path('templates')), ],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.template.context_processors.i18n',
                'django.template.context_processors.media',
                'django.template.context_processors.static',
                'django.template.context_processors.tz',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'main.core.context_processors.site',
            ],
        },
    },
]

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator', },
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', },
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator', },
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator', },
]

ASGI_APPLICATION = 'config.asgi.application'

WSGI_APPLICATION = 'config.wsgi.application'

ROOT_URLCONF = 'config.urls'

AUTH_USER_MODEL = 'users.User'

AUTHENTICATION_BACKENDS = (
    'main.users.backends.UserModelBackend',
)

LOGIN_URL = "/account/login/"

ADMIN_URL = os.environ.get('ADMIN_URL', default="admin/")

LOCALE_PATHS = (str(APPS_DIR('locale')), str(CONF_DIR('locale')),)

LANGUAGE_CODE = os.environ.get('LANGUAGE_CODE', default="en")

LANGUAGES = (
    ('en', _('English')),
    ('tr', _('Türkçe')),
)

TIME_ZONE = os.environ.get('TIME_ZONE', default='UTC')

USE_I18N = True

USE_TZ = True

SITE_TITLE = "Jasmin site admin"
SITE_HEADER = "Jasmin administration"
INDEX_TITLE = "Dashboard administration"

SITE_NAME = os.environ.get("SITE_NAME", default="Jasmin Panel")
SITE_NAME_HTML = os.environ.get("SITE_NAME_HTML", default="<b>Jasmin</b> Panel")

MESSAGE_TAGS = {
    message_constants.DEBUG: 'info',
    message_constants.INFO: 'info',
    message_constants.SUCCESS: 'success',
    message_constants.WARNING: 'warning',
    message_constants.ERROR: 'danger',
}

STATIC_ROOT = str(ROOT_DIR('public/static'))

STATIC_URL = '/static/'

STATICFILES_DIRS = (str(APPS_DIR.path('static', )),)

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

STATICFILES_FINDERS = (
    'django.contrib.staticfiles.finders.FileSystemFinder',
    'django.contrib.staticfiles.finders.AppDirectoriesFinder',
)

MEDIA_ROOT = str(ROOT_DIR('public/media'))

MEDIA_URL = '/media/'

REDIS_HOST = os.environ.get("REDIS_HOST", default="redis")
REDIS_PORT = int(os.environ.get("REDIS_PORT", default=6379))
REDIS_DB = int(os.environ.get("REDIS_DB", default=0))
REDIS_PASSWORD = os.environ.get("REDIS_PASSWORD", default="")
if REDIS_PASSWORD:
    REDIS_URL = f'redis://:{REDIS_PASSWORD}@{REDIS_HOST}:{REDIS_PORT}/{REDIS_DB}'
else:
    REDIS_URL = f'redis://{REDIS_HOST}:{REDIS_PORT}/{REDIS_DB}'

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': REDIS_URL,
        'KEY_PREFIX': 'jasmin_cache',
        'TIMEOUT': 300,  # 5 minutes default
    }
}

# Directives that need no change to the templates (they still use inline scripts and CDN assets).
CONTENT_SECURITY_POLICY = os.environ.get(
    'CONTENT_SECURITY_POLICY', default="object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")

# Alerts (connector down/back, SMS pumping): emails through the active Email Server, and/or a JSON
# {"text": ...} POST (Slack, Mattermost, Rocket.Chat incoming webhooks).
ALERT_EMAILS = env.list('ALERT_EMAILS', default=[])
ALERT_WEBHOOK_URL = os.environ.get('ALERT_WEBHOOK_URL', default='')
CONNECTOR_CHECK_SECONDS = int(os.environ.get('CONNECTOR_CHECK_SECONDS', default=60))
# SMS pumping: a user or destination prefix sending PUMPING_SPIKE_FACTOR times its usual volume
# (and at least PUMPING_MIN_MESSAGES) within PUMPING_WINDOW_MINUTES. Needs SUBMIT_LOG.
PUMPING_WINDOW_MINUTES = int(os.environ.get('PUMPING_WINDOW_MINUTES', default=10))
PUMPING_MIN_MESSAGES = int(os.environ.get('PUMPING_MIN_MESSAGES', default=100))
PUMPING_SPIKE_FACTOR = float(os.environ.get('PUMPING_SPIKE_FACTOR', default=5))
PUMPING_PREFIX_LENGTH = int(os.environ.get('PUMPING_PREFIX_LENGTH', default=6))
PUMPING_AUTO_DISABLE = env.bool('PUMPING_AUTO_DISABLE', default=False)
# Bearer token for /api/metrics (Prometheus); the endpoint is off while it is empty.
METRICS_TOKEN = os.environ.get('METRICS_TOKEN', default='')

# Failed sign-ins allowed per IP and username before the form is locked for LOGIN_LOCKOUT_SECONDS.
LOGIN_MAX_ATTEMPTS = int(os.environ.get('LOGIN_MAX_ATTEMPTS', default=5))
LOGIN_LOCKOUT_SECONDS = int(os.environ.get('LOGIN_LOCKOUT_SECONDS', default=900))

DEFAULT_USER_AVATAR = STATIC_URL + "assets/img/user.png"
DEFAULT_USER_FOLDER = "users"
LAST_ACTIVITY_INTERVAL_SECS = 3600

# REST API Settings
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework.authentication.SessionAuthentication',
        'rest_framework.authentication.TokenAuthentication',
        'rest_framework.authentication.BasicAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'main.api.permissions.IsStaffWriter',
    ),
    'DEFAULT_RENDERER_CLASSES': (
        'rest_framework.renderers.JSONRenderer',
        'rest_framework.renderers.BrowsableAPIRenderer',
    ),
    'DEFAULT_THROTTLE_CLASSES': (
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ),
    'DEFAULT_THROTTLE_RATES': {
        'anon': os.environ.get('API_THROTTLE_ANON', '20/minute'),
        'user': os.environ.get('API_THROTTLE_USER', '120/minute'),
    },
    'EXCEPTION_HANDLER': 'main.api.exceptions.exception_handler',
}

HTTP_HOST = os.environ.get('HTTP_HOST', default='http://127.0.0.1')
HTTP_PORT = int(os.environ.get('HTTP_PORT', default=1401))
HTTP_USERNAME = os.environ.get('HTTP_USERNAME', default='jasmin_user')  # noqa
HTTP_PASSWORD = os.environ.get('HTTP_PASSWORD', default='jasmin_pass')  # noqa

SMPP_HOST = os.environ.get('SMPP_HOST', default='127.0.0.1')
SMPP_PORT = int(os.environ.get('SMPP_PORT', default=2775))
SMPP_SYSTEM_ID = os.environ.get('SMPP_SYSTEM_ID', default='jasmin_user')  # noqa
SMPP_PASSWORD = os.environ.get('SMPP_PASSWORD', default='jasmin_pass')  # noqa

# Jasmin SMS Gateway Settings - telnet configurations
TELNET_HOST = os.environ.get('TELNET_HOST', default='127.0.0.1')
TELNET_PORT = int(os.environ.get('TELNET_PORT', default=8990))
TELNET_USERNAME = os.environ.get('TELNET_USERNAME', default='jcliadmin')  # noqa
# no alternative storing as plain text
TELNET_PW = os.environ.get('TELNET_PW', default='jclipwd')  # noqa
# reasonable value for intranet.
TELNET_TIMEOUT = int(os.environ.get('TELNET_TIMEOUT', default=10))
# There should be no need to change this
STANDARD_PROMPT = 'jcli : '
# Prompt for interactive commands
INTERACTIVE_PROMPT = '> '
# This is used for DLR Report
SUBMIT_LOG = env.bool('SUBMIT_LOG', default=False)
# Key for secrets stored encrypted in the database (Jasmin user passwords for Send SMS).
# Defaults to SECRET_KEY; set it to keep those secrets readable when SECRET_KEY is rotated.
FIELD_ENCRYPTION_KEY = os.environ.get('FIELD_ENCRYPTION_KEY', '')

# EvalPyFilter executes arbitrary Python inside Jasmin; keep disabled unless explicitly opted in.
ALLOW_EVALPY_FILTER = env.bool('ALLOW_EVALPY_FILTER', default=False)

DEFAULT_AUTO_FIELD = 'django.db.models.AutoField'

