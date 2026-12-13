from django.contrib import admin, messages
from django.utils.translation import gettext_lazy as _

from ..models import Campaign


@admin.register(Campaign)
class CampaignAdmin(admin.ModelAdmin):
    list_display = ('name', 'status', 'scheduled_at', 'recipient_count', 'sent', 'failed', 'created_by', 'created')
    list_filter = ('status',)
    search_fields = ('name', 'source_addr', 'uid')
    fields = ('name', 'uid', 'source_addr', 'message', 'recipients', 'scheduled_at',
              'status', 'sent', 'failed', 'last_error')
    actions = ('cancel',)

    def get_readonly_fields(self, request, obj=None):
        locked = ('status', 'sent', 'failed', 'last_error')
        if obj and obj.status != Campaign.SCHEDULED:
            return self.fields  # already sending or finished
        return locked

    @admin.display(description=_('Recipients'))
    def recipient_count(self, obj):
        return len(obj.recipient_list())

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    @admin.action(description=_('Cancel the selected campaigns'))
    def cancel(self, request, queryset):
        count = queryset.filter(status__in=(Campaign.SCHEDULED, Campaign.SENDING)).update(status=Campaign.CANCELLED)
        self.message_user(request, _('%d campaign(s) cancelled.') % count, messages.SUCCESS)
