import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from .timestamped import TimeStampedModel

_NUMBER_RE = re.compile(r'^\+?\d{3,20}$')


def parse_recipients(text):
    """Numbers separated by new lines, commas or semicolons, without duplicates, in order."""
    return list(dict.fromkeys(n.strip() for n in re.split(r'[\s,;]+', text or '') if n.strip()))


class Campaign(TimeStampedModel):
    """One message sent to many numbers through Jasmin's HTTP API, now or at a set time."""
    SCHEDULED, SENDING, DONE, CANCELLED = 'scheduled', 'sending', 'done', 'cancelled'
    STATUSES = ((SCHEDULED, _('Scheduled')), (SENDING, _('Sending')), (DONE, _('Done')), (CANCELLED, _('Cancelled')))

    class Meta:
        verbose_name = _("Campaign")
        verbose_name_plural = _("Campaigns")
        ordering = ("-created",)

    name = models.CharField(_("Name"), max_length=100)
    uid = models.CharField(_("Jasmin user (uid)"), max_length=15, blank=True,
                           help_text=_("Sends with this user's stored credentials; empty uses the panel's default "
                                       "HTTP user."))
    source_addr = models.CharField(_("Sender"), max_length=40)
    message = models.TextField(_("Message"))
    recipients = models.TextField(_("Recipients"), help_text=_("One number per line (commas also work)."))
    scheduled_at = models.DateTimeField(_("Send at"), null=True, blank=True, help_text=_("Empty sends right away."))
    status = models.CharField(_("Status"), max_length=10, choices=STATUSES, default=SCHEDULED, editable=False)
    sent = models.PositiveIntegerField(_("Sent"), default=0, editable=False)
    failed = models.PositiveIntegerField(_("Failed"), default=0, editable=False)
    last_error = models.TextField(_("Last error"), blank=True, editable=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   editable=False)

    def __str__(self):
        return self.name

    def recipient_list(self):
        return parse_recipients(self.recipients)

    def clean(self):
        numbers = self.recipient_list()
        if not numbers:
            raise ValidationError({'recipients': _('Add at least one number.')})
        invalid = [n for n in numbers if not _NUMBER_RE.match(n)]
        if invalid:
            raise ValidationError({'recipients': _('Not phone numbers: %s') % ', '.join(invalid[:10])})
