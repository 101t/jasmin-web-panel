import difflib
import json

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .timestamped import TimeStampedModel


class ConfigSnapshot(TimeStampedModel):
    """A saved copy of the gateway configuration.

    ``name`` is the jcli profile (``persist -p``) Jasmin keeps it under, which restore loads back;
    ``data`` holds the jcli listings at that time, for showing what changed.
    """
    class Meta:
        verbose_name = _("Config Snapshot")
        verbose_name_plural = _("Config Snapshots")
        ordering = ("-created",)

    name = models.CharField(_("Jasmin profile"), max_length=40, unique=True, editable=False)
    note = models.CharField(_("Note"), max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   editable=False)
    data = models.TextField(_("Configuration"), default="{}", editable=False)

    def __str__(self):
        return self.name

    @staticmethod
    def new_name():
        # Microseconds: two snapshots in one second must not share (and overwrite) a Jasmin profile.
        return timezone.now().strftime('snap%Y%m%d%H%M%S%f')

    @staticmethod
    def dumps(listings):
        return json.dumps(listings, sort_keys=True)

    def listings(self):
        return json.loads(self.data or "{}")

    @staticmethod
    def diff(old, new, old_label="before", new_label="after"):
        """Unified diff of two ``{command: output}`` listings, one section per jcli command."""
        def lines(listings):
            out = []
            for command in sorted(listings):
                out.append("## %s" % command)
                out.extend(listings[command].split("\n"))
            return out
        return "\n".join(difflib.unified_diff(lines(old), lines(new), old_label, new_label, lineterm=""))
