import json
import os

from PIL import Image
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods

from main.core.models import ActivityLog, APIToken, EmailServer
from main.core.notify import send_mail_reset_email
from main.core.utils import display_form_validations, is_json, get_query, paginate
from main.users.forms import ChangePhotoForm, ChangePasswordForm, ProfileForm
from main.users.models import User
from main.users import totp
from .signin import _cache_call, _count_failure, totp_accepted


@login_required
def profile_view(request):
    if request.POST:
        s = request.POST.get("s")
        if s == "profile":
            try:
                form = ProfileForm(request.POST)
                if form.is_valid():
                    email = request.POST.get("email") or ""
                    email = email.strip()
                    user = User.objects.get(pk=request.user.pk)
                    user.first_name = request.POST.get("first_name")
                    user.last_name = request.POST.get("last_name")
                    if email and user.email != email:
                        user.email = email
                        if EmailServer.objects.filter(active=True).exists():
                            user.is_email = False
                            send_mail_reset_email(request=request)
                            messages.info(request, _("Please check your email inbox to verify your email address"))
                    user.save()
                    messages.success(request, _("Congrats!, Your profile has been updated successfully"))
                else:
                    display_form_validations(form=form, request=request)
            except Exception:
                messages.error(request, _("Oops, An error occured while updating profile"))
        elif s == "avatar":
            form = ChangePhotoForm(request.POST, request.FILES)
            if form.is_valid():
                f = request.FILES.get("avatar_file")
                if not f:
                    return JsonResponse(dict(message=str(_("No image file provided.")), state=400), status=400)
                if f.size > 2 * 1024 * 1024:
                    return JsonResponse(dict(message=str(_("Avatar image must be 2 MB or smaller.")), state=400), status=400)
                avatar_data = request.POST.get("avatar_data", "")
                x, y, w, h = 0.0, 0.0, 0.0, 0.0
                if is_json(avatar_data):
                    parsed = json.loads(avatar_data)
                    try:
                        x = float(parsed.get("x") or 0.0)
                        y = float(parsed.get("y") or 0.0)
                        w = float(parsed.get("w") or 0.0)
                        h = float(parsed.get("h") or 0.0)
                    except (TypeError, ValueError):
                        x, y, w, h = 0.0, 0.0, 0.0, 0.0
                img_directory = os.path.join(settings.MEDIA_ROOT, "avatars")
                os.makedirs(img_directory, exist_ok=True)
                final_path = os.path.join(img_directory, f"user_{request.user.pk}.jpg")
                try:
                    with Image.open(f) as im:
                        if im.format not in ("JPEG", "PNG", "WEBP"):
                            return JsonResponse(
                                dict(message=str(_("Only JPEG, PNG, and WEBP avatars are allowed.")), state=400),
                                status=400,
                            )
                        rgb_im = im.convert("RGB")
                        if w > 0 and h > 0:
                            rgb_im = rgb_im.crop((x, y, w + x, h + y))
                        rgb_im.thumbnail((512, 512), Image.Resampling.LANCZOS)
                        rgb_im.save(final_path, "JPEG", optimize=True, quality=95)
                except Exception:
                    return JsonResponse(
                        dict(message=str(_("Invalid or unsupported image file.")), state=400),
                        status=400,
                    )
                filename = f"{settings.MEDIA_URL}avatars/user_{request.user.pk}.jpg"
                user = User.objects.filter(pk=request.user.pk).first()
                if user:
                    user.img = filename
                    user.save()
                return JsonResponse(dict(
                    message=str(_("Amazing!, Your profile picture has been updated successfully")),
                    state=200,
                    result="%(filename)s?s=%(timenow)s" % dict(filename=filename, timenow=timezone.now())
                ))
        elif s == "avatar_reset":
            try:
                user = User.objects.get(pk=request.user.pk)
                user.img = settings.DEFAULT_USER_AVATAR
                user.save()
                messages.success(request, _("OK, Your avatar profile has been reseted successfully"))
            except:
                messages.error(request, _("Oops, An error occured while removing avatar"))
        elif s == "password":
            password = request.POST.get("password")
            password1 = request.POST.get("password1")
            # password2 = request.POST.get("password2")
            form = ChangePasswordForm(request.POST)
            user = User.objects.get(pk=request.user.pk)
            if user.check_password(password):
                if form.is_valid():
                    user.set_password(password1)
                    user.save()
                    update_session_auth_hash(request, user)
                    messages.success(request, "OK, Your password has been changed successfully")
                else:
                    display_form_validations(form=form, request=request)
            else:
                messages.warning(request, "Error, Your password incorrect, please try again")
        return redirect(reverse("users:profile_view"))
    return render(request, "auth/profile.html")


@never_cache
@login_required
@require_http_methods(["GET", "HEAD", "POST"])
@sensitive_post_parameters("current_password", "otp")
@sensitive_variables("new_api_key")
def settings_view(request):
    """Two-factor sign-in and the REST API token of the signed-in user."""
    user = request.user
    action = request.POST.get("action")
    new_api_key = None
    if action == "totp_setup":
        request.session["totp_pending"] = totp.new_secret()
    elif action == "totp_enable":
        secret = request.session.get("totp_pending")
        if secret and totp.verify(secret, request.POST.get("otp")) is not None:
            user.totp_secret = secret
            user.save(update_fields=["totp_secret"])
            del request.session["totp_pending"]
            messages.success(request, _("Two-factor sign-in is on."))
        else:
            messages.error(request, _("The code did not match, scan the key again and retry."))
    elif action == "totp_disable":
        if totp.verify(user.totp_secret, request.POST.get("otp")) is not None:
            user.totp_secret = ""
            user.save(update_fields=["totp_secret"])
            messages.success(request, _("Two-factor sign-in is off."))
        else:
            messages.error(request, _("The code did not match."))
    elif action == "token_create":
        if user.is_staff:
            lockout_key = f"api_token_reauth:{user.pk}"
            if _cache_call(0, "get", lockout_key, 0) >= settings.LOGIN_MAX_ATTEMPTS:
                messages.error(request, _("Too many failed confirmation attempts. Try again later."))
            elif user.check_password(request.POST.get("current_password", "")) and (
                    not user.totp_secret or totp_accepted(user, request.POST.get("otp"))):
                _cache_call(None, "delete", lockout_key)
                new_api_key = APIToken.rotate(user)
            else:
                _count_failure(lockout_key)
                messages.error(request, _("Confirm your password and, if enabled, a fresh two-factor code."))
    elif action == "token_revoke":
        APIToken.objects.filter(user=user).delete()
        messages.success(request, _("API token revoked."))
    if action and new_api_key is None:
        return redirect(reverse("users:settings_view"))
    pending = request.session.get("totp_pending")
    return render(request, "auth/settings.html", dict(
        totp_pending=pending,
        totp_uri=pending and totp.provisioning_uri(pending, user.username, settings.SITE_TITLE),
        api_token=APIToken.objects.filter(user=user).only("created").first(),
        new_api_key=new_api_key,
    ))


@login_required
def activity_log_view(request):
    activitylogs = ActivityLog.objects.filter(user=request.user)
    search = request.GET.get("search")
    if search:
        entry_query = get_query(search, ("ip", "path",))
        activitylogs = activitylogs.filter(entry_query)
    activitylogs = paginate(objects=activitylogs, per_page=24, page=request.GET.get("page"))
    return render(request, "auth/activity_log.html", {
        "activitylogs": activitylogs,
        "page_range": activitylogs.paginator.get_elided_page_range(activitylogs.number, on_each_side=2, on_ends=1),
    })
