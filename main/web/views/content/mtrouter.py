from django.utils.translation import gettext as _
from django.shortcuts import render
from django.http import JsonResponse

from main.core.smpp import MTRouter, Users
from main.core.smpp.simulate import simulate
from main.core.tools import as_list, require_post_ajax, staff_required


@staff_required
def mtrouter_view(request):
    context = {
        "mt_router_types": MTRouter.MT_ROUTER_TYPES,
    }
    return render(request, "web/content/mtrouter.html", context)


def _simulated_message(request):
    message = {k: request.POST.get(k, "").strip()
               for k in ("uid", "gid", "source_addr", "destination_addr", "short_message")}
    message["tags"] = as_list(request.POST.get("tags"))
    if message["uid"] and not message["gid"]:
        # GroupFilters match the user's group, which the form need not repeat.
        with Users() as users:
            message["gid"] = (users.get_user(message["uid"], silent=True) or {}).get("gid", "")
    return message


@require_post_ajax
def mtrouter_view_manage(request):
    response = {}
    s = request.POST.get("s")
    if s == "simulate":
        message = _simulated_message(request)
        with MTRouter() as mtrouter:
            response = simulate(mtrouter._list(), message)
        response.update(message=message, status=200)
        return JsonResponse(response)
    with MTRouter() as mtrouter:
        if s == "list":
            response = mtrouter.list()
        elif s == "add":
            # Multi-selects post one value per selected option; .get() would keep only the last (#107).
            response = mtrouter.create(data=dict(
                type=request.POST.get("type"),
                order=request.POST.get("order"),
                rate=request.POST.get("rate"),
                smppconnectors=request.POST.getlist("smppconnectors"),
                filters=request.POST.getlist("filters"),
            ))
            response["message"] = _("MT Router added successfully!")
        elif s == "delete":
            response = mtrouter.destroy(order=request.POST.get("order"))
            response["message"] = _("MT Router deleted successfully!")
        else:
            return JsonResponse({"message": _("Sorry, Command does not matched."), "status": 400}, status=400)
    response["status"] = 200
    return JsonResponse(response)
