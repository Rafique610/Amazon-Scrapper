# utils/network_filter.py

from playwright.sync_api import Page, Route

# Safe resource types to block
BLOCKED_RESOURCE_TYPES = {
    "image",
    "media",      # video / audio
}

# Only obvious tracking/advertising domains.
# Leave Amazon domains untouched.
BLOCKED_DOMAINS = {
    "doubleclick.net",
    "googlesyndication.com",
    "google-analytics.com",
    "googletagmanager.com",
    "googleadservices.com",
    "facebook.net",
    "connect.facebook.net",
    "bat.bing.com",
    "scorecardresearch.com",
}


def block_unnecessary_resources(page: Page):
    """Reduce bandwidth while preserving page functionality."""

    def handle_route(route: Route):
        request = route.request

        resource_type = request.resource_type
        url = request.url.lower()

        # Never block resources that are required for rendering
        if resource_type in {
            "document",
            "script",
            "stylesheet",
            "xhr",
            "fetch",
            "websocket",
            "manifest",
            "other",
        }:
            return route.continue_()

        # Block only large resources
        if resource_type in BLOCKED_RESOURCE_TYPES:
            return route.abort()

        # Block known analytics/ads
        if any(domain in url for domain in BLOCKED_DOMAINS):
            return route.abort()

        return route.continue_()

    page.route("**/*", handle_route)