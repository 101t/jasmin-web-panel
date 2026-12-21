from django.utils.translation import gettext_lazy as _
from django.views.decorators.debug import sensitive_variables
from rest_framework.authentication import BasicAuthentication, TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed

from main.core.models import APIToken


class APITokenAuthentication(TokenAuthentication):
    @sensitive_variables('key')
    def authenticate_credentials(self, key):
        if len(key) > 64:
            raise AuthenticationFailed(_('Invalid token.'))
        try:
            token = APIToken.objects.select_related('user').get(digest=APIToken.hash_key(key))
        except APIToken.DoesNotExist:
            raise AuthenticationFailed(_('Invalid token.')) from None
        if not token.user.is_active or not token.user.is_staff:
            raise AuthenticationFailed(_('Invalid token.'))
        return token.user, token


class AccountBasicAuthentication(BasicAuthentication):
    @sensitive_variables('password')
    def authenticate_credentials(self, userid, password, request=None):
        user, auth = super().authenticate_credentials(userid, password, request)
        if user.totp_secret:
            raise AuthenticationFailed(_('Use an API token when two-factor sign-in is enabled.'))
        return user, auth
