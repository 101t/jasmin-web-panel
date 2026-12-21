from hashlib import sha256
from secrets import token_hex

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.debug import sensitive_variables


class APIToken(models.Model):
    """One personal API key per user. Only its SHA-256 digest is persisted."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    digest = models.CharField(max_length=64, unique=True, editable=False)
    created = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        verbose_name = _('REST API token')
        verbose_name_plural = _('REST API tokens')

    def __str__(self):
        return str(self.user)

    @staticmethod
    @sensitive_variables('key')
    def hash_key(key):
        return sha256(key.encode('utf-8')).hexdigest()

    @classmethod
    @sensitive_variables('key')
    def rotate(cls, user):
        key = token_hex(32)
        cls.objects.update_or_create(user=user, defaults={'digest': cls.hash_key(key), 'created': timezone.now()})
        return key
