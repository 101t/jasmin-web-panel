import logging

from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.contrib.auth import login, logout, authenticate
from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.shortcuts import HttpResponseRedirect, render, redirect
from django.db.models import Q
from django.views.decorators.http import require_POST

from main.users.models import User
from main.users import totp
from main.users.forms import SignInForm
from main.core.utils import display_form_validations

logger = logging.getLogger(__name__)


def _safe_next_url(request, candidate):
    if candidate and url_has_allowed_host_and_scheme(
        url=candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return "/"


def _lockout_key(request, username):
    # REMOTE_ADDR, not X-Forwarded-For: a client can rotate that header to dodge the lockout.
    return "login_fail:%s:%s" % (request.META.get("REMOTE_ADDR"), (username or "").lower())


def _cache_call(default, method, *args):
    # Fail open: sessions live in the database, so a Redis outage must not stop every sign-in.
    try:
        return getattr(cache, method)(*args)
    except Exception:
        logger.exception("Cache unavailable: login lockout and 2FA replay checks are off")
        return default


def _count_failure(key):
    _cache_call(None, "add", key, 0, settings.LOGIN_LOCKOUT_SECONDS)
    _cache_call(None, "incr", key)


def totp_accepted(user, code):
    """Check a two-factor code and refuse it if it was already used (a code stays valid ~90 seconds)."""
    step = totp.verify(user.totp_secret, code)
    return step is not None and _cache_call(True, "add", "totp_used:%s:%s" % (user.pk, step), 1, 120)


def signin_view(request):
    form = SignInForm()
    if request.POST:
        form = SignInForm(request.POST)
        if form.is_valid():
            username = request.POST.get("username")
            password = request.POST.get("password")
            next_page = _safe_next_url(request, request.POST.get("next") or request.GET.get("next"))
            key = _lockout_key(request, username)
            if _cache_call(0, "get", key, 0) >= settings.LOGIN_MAX_ATTEMPTS:
                messages.error(request, _("Too many failed login attempts, please try again later"))
                return render(request, "auth/signin.html", dict(form=form), status=429)
            try:
                user = User.objects.get(Q(username=username) | Q(email=username))
                auth = authenticate(request, username=user.username, password=password)
                if auth and user:
                    if user.is_active:
                        if not user.is_email:
                            msg = _("Your Email Address is not verified yet! please verify your email address.")
                            messages.warning(request, message=msg)
                        elif user.totp_secret and not totp_accepted(user, request.POST.get("otp")):
                            _count_failure(key)
                            messages.error(request, _("Invalid or missing two-factor authentication code"))
                        else:
                            _cache_call(None, "delete", key)
                            login(request, user)
                            return redirect(next_page)
                    else:
                        messages.warning(request, _('User banned, please contact support'))
                else:
                    raise ValueError("Invalid credentials")
            except Exception:
                _count_failure(key)
                messages.error(request, _('Login Error, Invalid username or password, please try again'))
        else:
            display_form_validations(form=form, request=request)
    return render(request, "auth/signin.html", dict(form=form))


@require_POST
def logout_view(request):
    logout(request)
    return HttpResponseRedirect('/')
