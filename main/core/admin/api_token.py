from django.contrib import admin
from rest_framework.authtoken.models import TokenProxy

from main.core.models import APIToken
from main.core.tools import is_read_only

# The DRF table is kept for upgrade migrations only.
if admin.site.is_registered(TokenProxy):
    admin.site.unregister(TokenProxy)


@admin.register(APIToken)
class APITokenAdmin(admin.ModelAdmin):
    list_display = ('user', 'created')
    list_select_related = ('user',)
    search_fields = ('user__username',)
    fields = readonly_fields = ('user', 'created')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return not is_read_only(request.user) and super().has_delete_permission(request, obj)
