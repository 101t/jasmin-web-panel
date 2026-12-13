from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import logging

from django.conf import settings
from django.utils.deprecation import MiddlewareMixin
from django.core.cache import cache
from django.db import transaction, connection
from .utils import get_user_agent, get_client_ip, LazyEncoder
from .models import ActivityLog

logger = logging.getLogger(__name__)
_ACTIVITY_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="activity-log")


class UserAgentMiddleware(MiddlewareMixin):
    """Middleware to process the user agent."""

    def __init__(self, get_response=None):
        self.get_response = get_response

    def __call__(self, request):
        api_write = self.is_api_write(request)
        if api_write:
            try:
                request.body  # read now: the view consumes the stream, the cached body stays readable
            except Exception:
                api_write = False
        if not api_write and self.should_process_request(request):
            self.process_request(request)
        response = self.get_response(request)
        # API clients sign in per request (token/basic): request.user is only known after the view.
        if api_write and request.user.is_authenticated:
            self.process_request(request)
        return response

    @staticmethod
    def is_api_write(request):
        return request.path.startswith('/api/') and request.method in ('POST', 'PUT', 'PATCH', 'DELETE')

    def should_process_request(self, request):
        # Add logic to decide if the request should be processed
        return request.user.is_authenticated and request.path.endswith('/manage/')

    def process_request(self, request):
        user_agent_header = request.META.get('HTTP_USER_AGENT', '')
        if user_agent_header:
            ua_hash = hashlib.sha256(user_agent_header.encode('utf-8', 'ignore')).hexdigest()[:32]
            cache_key = f'user_agent_{ua_hash}'
            cached_user_agent = cache.get(cache_key)
            if not cached_user_agent:
                user_agent = get_user_agent(request)
                cache.set(cache_key, user_agent, 120)  # Cache for 2 minutes
            else:
                user_agent = cached_user_agent
        else:
            user_agent = get_user_agent(request)

        self._enqueue_activity_log_creation(request, user_agent)

    def _enqueue_activity_log_creation(self, request, user_agent):
        # Extract data from request before threading to avoid context issues
        if self.is_api_write(request):
            service = 'api'
            try:
                params = json.loads(request.body or b'{}')
            except ValueError:
                params = request.POST
            if not isinstance(params, dict):
                params = {'data': params}
        else:
            service = request.POST.get("s", "unknown")
            params = request.POST or request.GET or {}
        log_data = {
            'user_id': request.user.id,
            'service': service,
            'method': request.method,
            'params': self.clean_params(params),
            'path': request.path,
            'ip': get_client_ip(request),
            'user_agent': user_agent,
        }

        _ACTIVITY_EXECUTOR.submit(self._create_activity_log_safe, log_data)

    def clean_params(self, params):
        """Clean sensitive parameters before logging."""
        sensitive_keys = ['password', 'passwd', 'pwd', 'secret', 'token', 'api_key', 'apikey']

        def clean(value):
            # API bodies nest: {"user": {"password": ...}} or [{"password": ...}].
            if isinstance(value, dict):
                return {k: '***REDACTED***' if any(s in str(k).lower() for s in sensitive_keys) else clean(v)
                        for k, v in value.items()}
            if isinstance(value, list):
                return [clean(v) for v in value]
            return value
        return clean(dict(params))

    def _create_activity_log_safe(self, log_data):
        """Thread-safe activity log creation with proper DB connection handling."""
        try:
            self._create_activity_log(log_data)
        except Exception as e:
            logger.error(f"Failed to create activity log: {str(e)}", exc_info=True)
        finally:
            # Close database connection for this thread
            connection.close()

    @transaction.atomic
    def _create_activity_log(self, log_data):
        from django.contrib.auth import get_user_model
        User = get_user_model()

        user = User.objects.get(id=log_data['user_id'])
        activity_log = ActivityLog(
            user=user,
            service=log_data['service'],
            method=log_data['method'],
            params=json.dumps(log_data['params'], cls=LazyEncoder),
            path=log_data['path'],
            ip=log_data['ip'],
            user_agent=json.dumps(log_data['user_agent'].__dict__ or {}, cls=LazyEncoder),
        )
        activity_log.save()


def security_headers(get_response):
    """Add the Content-Security-Policy header (CONTENT_SECURITY_POLICY; empty disables it)."""
    def middleware(request):
        response = get_response(request)
        if settings.CONTENT_SECURITY_POLICY:
            response.headers.setdefault('Content-Security-Policy', settings.CONTENT_SECURITY_POLICY)
        return response
    return middleware
