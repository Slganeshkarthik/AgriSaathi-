"""Allow-listed destinations for redirects after sign-in."""

from agriconnect.features.community.repository import feed_filters


LOGIN_DESTINATIONS = {
    "iot": "portal.iot_dashboard",
    "assistant": "portal.assistant_page",
    "farmer-dashboard": "portal.farmer_dashboard",
    "community": "community.community",
}
LOGIN_VIEWS = {
    "iot": ("section", {"overview", "live", "management", "reliability", "security", "reports"}),
    "farmer-dashboard": ("tool", {"price", "crop", "schemes"}),
}


def login_view(destination, parameters):
    if destination == 'community':
        try:
            filters = feed_filters(parameters)
            return {key: filters[key] for key in ('post', 'crop') if filters[key]}
        except ValueError:
            return {}
    route = LOGIN_VIEWS.get(destination)
    if not route:
        return {}
    parameter, options = route
    value = parameters.get(parameter)
    return {parameter: value} if value in options else {}
