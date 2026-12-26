"""Top-level Takeout directory name -> product `data_id`.

Google renames product directories over time and localizes them per account
language. A name that does not resolve here is not an error -- it is recorded as
an unmapped product in the coverage report, which is exactly how we learn that
Google shipped or renamed something.

Aliases carry historical spellings, such as "Google My Business", "Google Fi" and
"Location History".
"""

from __future__ import annotations

from .paths import fold, nfc

# data_id -> every directory name that has ever meant it.
ALIASES: dict[str, tuple[str, ...]] = {
    "bond": ("Access Log Activity",),
    "alerts": ("Alerts",),
    "checkin": ("Android Device Configuration Service",),
    "arts_and_culture": ("Arts & Culture",),
    "course_kit": ("Assignments",),
    "assistant_notes": ("Assistant Notes and Lists",),
    "blogger": ("Blogger",),
    "calendar": ("Calendar",),
    "chrome": ("Chrome",),
    "classroom": ("Classroom",),
    "cloud_print": ("Cloud Print",),
    "contacts": ("Contacts",),
    "child_safety_content_return": ("Content returned from your appeal",),
    "discover": ("Discover",),
    "drive": ("Drive",),
    "fit": ("Fit",),
    "ai_sandbox": ("Flow",),
    "gemini": ("Gemini",),
    "corto": ("Gemini in Workspace",),
    "google_account": ("Google Account",),
    "google_ads": ("Google Ads",),
    "my_business": ("Google Business Profile", "Google My Business"),
    "hangouts_chat": ("Google Chat",),
    "google_cloud_search": ("Google Cloud Search",),
    "developer_platform": ("Google Developers",),
    "earth": ("Google Earth",),
    "feedback": ("Google Feedback",),
    "fi": ("Google Fi Wireless", "Google Fi"),
    "google_finance": ("Google Finance",),
    "fitbit": ("Google Health",),
    "support_content": ("Google Help Communities",),
    "meet": ("Google Meet",),
    "google_one": ("Google One",),
    "google_pay": ("Google Pay",),
    "photos": ("Google Photos", "Photos"),
    "books": ("Google Play Books",),
    "play_console": ("Google Play Console",),
    "play_games_services": ("Google Play Games Services",),
    "play_movies": ("Google Play Movies & TV",),
    "play": ("Google Play Store",),
    "hats_surveys": ("Google Product Surveys",),
    "shopping": ("Google Shopping",),
    "google_store": ("Google Store",),
    "google_wallet": ("Google Wallet",),
    "apps_marketplace": ("Google Workspace Marketplace",),
    "groups": ("Groups",),
    "hangouts": ("Hangouts",),
    "home_graph": ("Home App",),
    "keep": ("Keep",),
    "gmail": ("Mail",),
    "maps": ("Maps",),
    "local_actions": ("Maps (your places)",),
    "my_activity": ("My Activity", "Meine Aktivitäten"),
    "mymaps": ("My Maps",),
    "nest": ("Nest",),
    "news": ("News",),
    "notebooklm": ("NotebookLM",),
    "assisted_calling": ("Phone Audio",),
    "backlight": ("Pinpoint",),
    "pixel_telemetry": ("Pixel",),
    "poly": ("Poly",),
    "profile": ("Profile",),
    "my_orders": ("Purchases & Reservations",),
    "recorder": ("Recorder",),
    "reminders": ("Reminders",),
    "save": ("Saved",),
    "search_ugc": ("Search Contributions",),
    "search_notifications": ("Search Notifications",),
    "shopping_lists": ("Shopping Lists",),
    "stadia": ("Stadia",),
    "streetview": ("Street View",),
    "tasks": ("Tasks",),
    "location_history": ("Timeline", "Location History", "Location History (Timeline)"),
    "voice": ("Voice",),
    "workflows": ("Workspace Studio",),
    "youtube": ("YouTube and YouTube Music", "YouTube", "YouTube und YouTube Music"),
}

# Folded directory name -> data_id. Built once at import.
_BY_FOLDED: dict[str, str] = {
    fold(name): data_id for data_id, names in ALIASES.items() for name in names
}

# Files that sit at the export root and belong to no product.
ROOT_NOISE = frozenset({fold("archive_browser.html")})


def product_for_dir(name: str) -> str | None:
    """Resolve a top-level directory name to a product `data_id`, or None."""
    return _BY_FOLDED.get(fold(name))


# Loose files at the export root. Takeout sometimes writes a product's payload
# beside the product directories rather than inside one: the whole mailbox, "All
# mail Including Spam and Trash.mbox", can sit at the root while `Mail/` holds only
# settings. Attributing by extension keeps the largest single file in the export
# from being reported as unmapped.
ROOT_FILE_SUFFIX: dict[str, str] = {
    ".mbox": "gmail",
}


def product_for_root_file(name: str) -> str | None:
    """Resolve a loose root-level file to a product `data_id`, or None."""
    lowered = nfc(name).casefold()
    for suffix, data_id in ROOT_FILE_SUFFIX.items():
        if lowered.endswith(suffix):
            return data_id
    return None
