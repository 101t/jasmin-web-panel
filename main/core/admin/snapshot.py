from django import forms
from django.contrib import admin, messages
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from ..models import ConfigSnapshot


class TakeSnapshotForm(forms.ModelForm):
    """Saving the form captures the live configuration; a Jasmin error shows up as a form error."""
    class Meta:
        model = ConfigSnapshot
        fields = ('note',)

    def clean(self):
        from main.core.smpp.snapshot import Snapshots
        cleaned = super().clean()
        if self.instance.pk is None:
            self.instance.name = timezone.now().strftime('snap%Y%m%d%H%M%S')
            try:
                with Snapshots() as snapshots:
                    self.instance.data = ConfigSnapshot.dumps(snapshots.capture())
                    snapshots.save_profile(self.instance.name)
            except Exception as e:
                raise forms.ValidationError(_('Could not save the configuration from Jasmin: %s') % e)
        return cleaned


@admin.register(ConfigSnapshot)
class ConfigSnapshotAdmin(admin.ModelAdmin):
    form = TakeSnapshotForm
    list_display = ('name', 'note', 'created_by', 'created')
    search_fields = ('name', 'note')
    readonly_fields = ('name', 'created_by', 'created', 'changes_since_previous', 'changes_since_snapshot')
    actions = ('restore',)

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields if obj else ()

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    @staticmethod
    def _diff_html(text):
        return format_html('<pre style="max-height:30rem;overflow:auto;white-space:pre-wrap">{}</pre>',
                           text or _('No changes.'))

    @admin.display(description=_('Changes since the previous snapshot'))
    def changes_since_previous(self, obj):
        previous = ConfigSnapshot.objects.filter(created__lt=obj.created).order_by('-created').first()
        if not previous:
            return _('This is the first snapshot.')
        return self._diff_html(ConfigSnapshot.diff(previous.listings(), obj.listings(), previous.name, obj.name))

    @admin.display(description=_('What restoring would change (live → snapshot)'))
    def changes_since_snapshot(self, obj):
        from main.core.smpp.snapshot import Snapshots
        try:
            with Snapshots() as snapshots:
                live = snapshots.capture()
        except Exception as e:
            return _('Could not read the live configuration: %s') % e
        return self._diff_html(ConfigSnapshot.diff(live, obj.listings(), 'live', obj.name))

    @admin.action(description=_('Restore the selected snapshot into Jasmin'))
    def restore(self, request, queryset):
        from main.core.smpp.snapshot import Snapshots
        if queryset.count() != 1:
            self.message_user(request, _('Select exactly one snapshot to restore.'), messages.ERROR)
            return
        snapshot = queryset.get()
        try:
            with Snapshots() as snapshots:
                # Keep what is live now, so the restore itself can be undone.
                backup = ConfigSnapshot(name=timezone.now().strftime('snap%Y%m%d%H%M%S'), created_by=request.user,
                                        note='Before restoring %s' % snapshot.name)
                backup.data = ConfigSnapshot.dumps(snapshots.capture())
                snapshots.save_profile(backup.name)
                backup.save()
                snapshots.load_profile(snapshot.name)
        except Exception as e:
            self.message_user(request, _('Restore failed: %s') % e, messages.ERROR)
            return
        self.message_user(request, _('Restored %(name)s. The previous configuration is saved as %(backup)s.') % {
            'name': snapshot.name, 'backup': backup.name}, messages.SUCCESS)
