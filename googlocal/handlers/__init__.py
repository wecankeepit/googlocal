"""Handler registration.

Rules are matched against the path BELOW the product directory, so they are
independent of how Google names or localizes the directory above. Order is match
order; IGNORE means "recognized and deliberately unwanted", which is a different
statement from no match at all -- the latter is drift and gets recorded.
"""

from __future__ import annotations

from . import (
    activity,
    blogger,
    calendar,
    chat,
    chrome,
    contacts,
    device_timeline,
    fi,
    fit,
    groups,
    hangouts,
    home,
    keep,
    location,
    mail,
    play,
    rawjson,
    tasks,
    voice,
    youtube,
)
from .registry import IGNORE, Rule, register, resolve, rules

register(
    # --- Location History -------------------------------------------------
    # Pre-2017 exports name the raw file after the folder; 2022+ renamed it to
    # Records.json. The optional space is real: some exports write
    # "Location History.json", some "LocationHistory.json".
    Rule("location_history", r"Location ?History\.json$", location.parse_records),
    Rule("location_history", r"Records\.json$", location.parse_records),
    # Which device each deviceTag is.
    Rule("location_history", r"Settings\.json$", location.parse_settings),
    # Semantic Location History is loaded by `googlocal semantic`, which needs to
    # insert parents before children and so cannot use the per-file handler shape.
    Rule("location_history", r"Semantic Location History/", IGNORE,
         "loaded out-of-band by semantic_ingest"),
    Rule("location_history", r"Timeline Edits\.json$", IGNORE, "handler pending"),
    Rule("location_history", r"Tokens\.json$", IGNORE),
    # The history itself moved onto the phone in 2024; this file says that encrypted
    # backups exist.
    Rule("location_history", r"Encrypted Backups\.txt$", rawjson.parse_text_document),
    # A Timeline exported from the PHONE, scanned with --source device. Android names
    # it Timeline.json. "Timeline Edits.json" (a Takeout file, ignored above) does not
    # match: the word must stand alone between _ or ends.
    Rule("location_history", r"(?i)([^/]*_)?timeline(_[^/]*)?\.json$",
         device_timeline.parse_device_timeline),
    Rule("location_history", r"(?i).*\.json\.sha256$", IGNORE,
         "a checksum sidecar written when a device export was copied; not data"),

    # --- Chrome -----------------------------------------------------------
    Rule("chrome", r"(BrowserHistory|History)\.json$", chrome.parse_history),
    # Two tables: saved form values, and the account's own address profile.
    Rule("chrome", r"Addresses and more\.json$", chrome.parse_autofill),

    # --- Blogger ----------------------------------------------------------
    Rule("blogger", r".*feed\.atom$", blogger.parse_atom),
    Rule("blogger", r".*\.csv$", rawjson.parse_csv_document),
    # A blog's theme. The template's source IS the content, so it lands as text lines,
    # not as the visible text the HTML lander would extract from markup.
    Rule("blogger", r"(?i).*/theme-[^/]*\.html$", rawjson.parse_text_document),

    # --- Products landed whole that are not JSON ---------------------------
    # By extension within each product, so that a new file of a known kind lands;
    # anything else is still drift. chrome and calendar have modelled files beside
    # these, so theirs are by name. The CSV lander sniffs the delimiter: some of
    # these are TAB-separated. Google Pay's "My Activity.html" is landed as a
    # document, not parsed as activity: My Activity's own export already has a
    # "Google Pay" service, and the same events must not enter `activity` twice.
    Rule("calendar", r"meet_settings\.json$", rawjson.parse_json_document),
    Rule("alerts", r"(?i).*\.json$", rawjson.parse_json_document),
    Rule("books", r"(?i).*\.html$", rawjson.parse_html_document),
    Rule("checkin", r"(?i).*\.html$", rawjson.parse_html_document),
    Rule("discover", r"(?i).*\.csv$", rawjson.parse_csv_document),
    Rule("google_account", r"(?i).*\.html$", rawjson.parse_html_document),
    Rule("news", r"(?i).*\.txt$", rawjson.parse_text_document),
    Rule("save", r"(?i).*\.csv$", rawjson.parse_csv_document),
    Rule("chrome", r"(Device Information|OS Settings|Settings)\.json$",
         rawjson.parse_json_document),
    Rule("chrome", r"Reading List\.html$", rawjson.parse_html_document),
    Rule("corto", r"(?i).*\.txt$", rawjson.parse_text_document),
    Rule("fi", r".*Voicemails[^/]*/Voicemail\.[^/]*\.mp3$", fi.parse_voicemail),
    Rule("fi", r"(?i).*\.txt$", rawjson.parse_text_document),
    Rule("gemini", r"(?i).*\.html$", rawjson.parse_html_document),
    Rule("google_one", r"(?i).*\.html$", rawjson.parse_html_document),
    Rule("google_pay", r"(?i).*\.csv$", rawjson.parse_csv_document),
    Rule("google_pay", r"(?i).*\.html$", rawjson.parse_html_document),
    # `groups` is not one thing: members.csv and topics.mbox are other people, while
    # the `user data/` CSVs are the account's own searches and favorites. Order
    # matters: members before the generic lander.
    Rule("groups", r".*/members\.csv$", groups.parse_members),
    Rule("groups", r".*\.csv$", rawjson.parse_csv_document),
    # These too are landed by extension, and (?i) because some arrive with an
    # UPPER-CASE one. A header-only CSV lands as an empty array: a row appearing
    # later lands instead of vanishing.
    Rule("notebooklm", r"(?i).*\.html$", rawjson.parse_html_document),
    Rule("notebooklm", r"(?i).*\.(mp4|wav|m4a|mp3)$", IGNORE,
         "bulk media: NotebookLM's generated audio/video overviews, regenerable "
         "from the notebook's sources; the bytes stay in the archive"),
    Rule("notebooklm", r"(?i).*\.(pptx|png|pdf)$", IGNORE,
         "generated artifact (slide deck, infographic, the deck as PDF); the bytes "
         "stay in the archive"),
    # Names that lost their extension to truncation. The slides first: each is a PNG
    # of one slide of a generated deck. Then anything else extensionless under
    # Artifacts/ (a mind map, a quiz, flashcards, a long note) is landed by what it
    # contains. No dot in the last segment, so "... metadata.json" still reaches the
    # JSON rule.
    Rule("notebooklm", r"(?i).*_-_Slide_\d+$", IGNORE,
         "one slide of a generated deck, as a PNG whose name lost its extension; "
         "the bytes stay in the archive"),
    Rule("notebooklm", r"[^/]+/Artifacts/(?:[^/]+/)?[^/.]+$", rawjson.parse_sniffed_document),
    Rule("play_games_services", r"(?i).*\.html$", rawjson.parse_html_document),
    Rule("play_games_services", r"(?i).*\.png$", IGNORE, "the account's avatar image"),
    Rule("mymaps", r"(?i).*\.kmz$", rawjson.parse_kmz_document),
    Rule("earth", r"(?i).*\.km[lz]$", rawjson.parse_kmz_document),
    Rule("meet", r"(?i).*\.csv$", rawjson.parse_csv_document),
    Rule("google_wallet", r"(?i).*\.pdf$", IGNORE,
         "boarding passes and tickets as a rendered PDF. Not in the JSON beside it, "
         "and this project has no PDF text extraction; the bytes stay in the archive"),
    Rule("search_notifications", r"(?i).*\.csv$", rawjson.parse_csv_document),
    Rule("shopping", r"(?i).*\.csv$", rawjson.parse_csv_document),
    Rule("support_content", r"(?i).*\.txt$", rawjson.parse_text_document),
    # NOT mail.parse_mbox, though the format is identical: a group's posts are kept
    # apart from the account's own mail.
    Rule("groups", r".*topics\.mbox$", groups.parse_group_mbox),
    # Streamed: it can be far above the raw-landing limit.
    Rule("home_graph", r"HomeHistory\.json$", home.parse_home_history),
    Rule("chrome", r"(Autofill|Extensions|SyncSettings|SearchEngines|Bookmarks|"
                   r"Dictionary|ReadingList|OSSettings|DeviceInformation)\.",
         IGNORE, "handler pending"),

    # --- Keep -------------------------------------------------------------
    Rule("keep", r"[^/]+\.json$", keep.parse_note),
    # Every note is also rendered to HTML beside its JSON; the JSON is complete,
    # so the HTML is pure duplication.
    Rule("keep", r"[^/]+\.html$", IGNORE, "redundant rendering of the JSON"),
    Rule("keep", r"[^/]+\.(jpg|jpeg|png|gif|3gp|txt)$", IGNORE, "note attachments"),

    # --- Tasks ------------------------------------------------------------
    Rule("tasks", r"Tasks\.json$", tasks.parse_tasks),

    # --- Contacts ---------------------------------------------------------
    Rule("contacts", r".*\.(jpg|jpeg|png|gif)$", IGNORE, "contact photos"),
    # Everything else in Contacts is a vCard, and Takeout does not always add the .vcf
    # extension, so this deliberately matches broadly. A non-vCard would simply yield
    # no cards rather than an error.
    Rule("contacts", r".*", contacts.parse_vcf),

    # --- Calendar ---------------------------------------------------------
    Rule("calendar", r".*\.ics$", calendar.parse_ics),

    # --- Google Chat ------------------------------------------------------
    Rule("hangouts_chat", r"Groups/[^/]+/group_info\.json$", chat.parse_group),
    Rule("hangouts_chat", r"Groups/[^/]+/messages\.json$", chat.parse_messages),
    Rule("hangouts_chat", r"Users/", IGNORE, "per-user profile stubs"),
    # tasks.json is a space's task list, not an attachment.
    Rule("hangouts_chat", r"Groups/[^/]+/tasks\.json$", rawjson.parse_json_document),
    Rule("hangouts_chat", r"Groups/[^/]+/", IGNORE, "message attachments"),

    # --- Google Play Store ------------------------------------------------
    Rule("play", r"Installs\.json$", play.parse_installs),
    # Landed whole. An explicit list, not a product-wide pattern, so a file Google adds
    # is still drift.
    Rule("play", r"(Library|Order History|Purchase History|Reviews|Subscriptions|"
                 r"Devices|Play Settings|Promotion History|Redemption History|"
                 r"Play Points|Play Document Personalization Settings)\.json$",
         rawjson.parse_json_document),

    # --- My Activity ------------------------------------------------------
    # HTML, but for Gemini Apps, which arrives as JSON. There is no JSON handler for the
    # other services, and deliberately no IGNORE rule for one: their MyActivity.json must
    # show up as unhandled, not be skipped as unwanted.
    Rule("my_activity", r"Gemini Apps/My\s*Activity(-\d+)?\.json$", activity.parse_gemini_json),
    # Beside it, files given to Gemini or made by it, under any name and type, some cut
    # short or with no extension. Not a catch-all: another "MyActivity" file here is
    # still drift.
    Rule("my_activity", r"Gemini Apps/(?!My\s*Activity)[^/]+$", IGNORE, "attachments"),
    Rule("my_activity", r"[^/]+/My\s*Activity(-\d+)?\.html$", activity.parse_my_activity),
    Rule("my_activity", r"[^/]+/.*\.(mp3|mp4|jpg|png|csv)$", IGNORE, "attachments"),

    # --- YouTube ----------------------------------------------------------
    # History is the same outer-cell HTML as My Activity and lands in `activity`.
    Rule("youtube", r"history/(watch|search)-history\.html$", youtube.parse_history),
    # The same history as JSON, in My Activity's shape. Rows match the HTML parser's
    # identity: see youtube.history_row_from_json.
    Rule("youtube", r"history/(watch|search)-history\.json$", youtube.parse_history_json),
    Rule("youtube", r"subscriptions/subscriptions\.json$", youtube.parse_subscriptions),
    Rule("youtube", r"subscriptions/subscriptions\.csv$", youtube.parse_subscriptions_csv),
    # Newer playlists: an index (playlists.csv, playlists(1).csv) and one
    # "<title>-videos.csv" per playlist. Before the older two-section rule below, which
    # would claim them and fail on the missing "Playlist Id".
    Rule("youtube", r"playlists/playlists(\(\d+\))?\.csv$", youtube.parse_playlists_index),
    Rule("youtube", r"playlists/.*-videos(\(\d+\))?\.csv$", youtube.parse_playlist_videos),
    Rule("youtube", r"playlists/.*\.csv$", youtube.parse_playlist),
    # The account's own YouTube content and settings, landed whole.
    Rule("youtube", r"(comments|live chats|channels)/[^/]+\.csv$", rawjson.parse_csv_document),
    Rule("youtube", r"music \(library and uploads\)/[^/]+\.csv$", rawjson.parse_csv_document),
    # Private messages carry other people's text. Landed, not in the search index.
    Rule("youtube", r"messages/conversation_[^/]+\.csv$", rawjson.parse_csv_document),
    # Every other file under music uploads is audio, some with no extension at all.
    Rule("youtube", r"music \(library and uploads\)/", IGNORE, "bulk media (music uploads)"),
    Rule("youtube", r"(videos|music-uploads|video metadata)/", IGNORE, "bulk media"),
    Rule("youtube", r".*\.(mp4|mkv|mov|webm|m4a|mp3|3gp|avi|jpg|png)$", IGNORE, "bulk media"),
    # No catch-all for data files: it would make every YouTube data file without a rule
    # vanish instead of surfacing as unhandled.

    # --- Google Voice -----------------------------------------------------
    Rule("voice", r"(Calls|Spam)/.*\.html$", voice.parse_record),
    Rule("voice", r".*\.(mp3|mp4|3gp|jpg|jpeg|png|gif|amr|vcf)$", IGNORE,
         "voicemail audio and MMS attachments"),
    # The same, written WITHOUT an extension. Only that exact shape: an extension-less
    # file of any other name is still drift.
    Rule("voice", r"(Calls|Spam)/[^/]*Z-\d+-\d+$", IGNORE,
         "an MMS attachment Google wrote without an extension"),
    Rule("voice", r"Phones\.vcf$", IGNORE, "handler pending"),
    Rule("voice", r".*\.html$", IGNORE, "handler pending"),

    # --- Fit --------------------------------------------------------------
    Rule("fit", r"Daily activity metrics/\d{4}-\d{2}-\d{2}\.csv$", fit.parse_daily),
    # The whole-history daily summary, one row per day. Landed whole: the per-day files
    # above carry the detail.
    Rule("fit", r"Daily activity metrics/Daily activity metrics\.csv$",
         rawjson.parse_csv_document),
    Rule("fit", r"All Data/.*\.json$", fit.parse_all_data),
    Rule("fit", r"Activities/", IGNORE, "TCX workout files, handler pending"),
    Rule("fit", r"All Sessions/", IGNORE, "handler pending"),

    # --- Mail -------------------------------------------------------------
    # Takeout writes the mbox at the export ROOT, beside the product folders,
    # while Mail/ holds only user settings.
    Rule("gmail", r".*\.mbox$", mail.parse_mbox),
    Rule("gmail", r"User Settings/", IGNORE, "handler pending"),

    # --- Drive ------------------------------------------------------------
    # File BYTES, without per-file metadata sidecars (those need an advanced setting in
    # Takeout). What is genuinely known is the file census, exposed as the `drive_file`
    # view -- so the bytes themselves are deliberately not read.
    Rule("drive", r".*", IGNORE, "content bytes; metadata via the drive_file view"),
)

# --- The long tail ---------------------------------------------------------
#
# Products that are small, structurally unique, and not yet worth a bespoke
# table. Their JSON lands whole in `raw_document`, which makes them queryable now
# and promotable to typed tables later without re-ingesting.
#
# This is deliberately an EXPLICIT list rather than a global fallback. A global
# fallback would also swallow unmatched paths inside the modelled products above,
# and those are exactly the drift worth hearing about.
RAW_JSON_PRODUCTS = (
    "maps", "mymaps", "local_actions", "nest", "books", "fi", "blogger",
    "profile", "save", "news", "home_graph", "google_pay", "groups",
    "play_games_services", "checkin", "google_account", "my_business",
    "google_one", "support_content", "shopping", "google_store",
    "apps_marketplace", "my_orders", "reminders", "search_ugc",
    "assistant_notes", "shopping_lists", "cloud_print", "poly", "stadia",
    "arts_and_culture", "discover", "classroom", "course_kit", "earth",
    "feedback", "google_ads", "google_cloud_search", "google_finance",
    "google_wallet", "meet", "developer_platform", "hats_surveys",
    "pixel_telemetry", "play_console", "play_movies", "streetview",
    "search_notifications", "corto", "gemini", "notebooklm", "workflows",
    "backlight", "fitbit", "child_safety_content_return",
)

register(*[
    Rule(product, r".*\.jsonl?$", rawjson.parse_json_document,
         "landed whole as jsonb (.jsonl read as an array of lines)")
    for product in RAW_JSON_PRODUCTS
])
#: Products that land JSON with companions beside it (an HTML rendering, an
#: attachment), and therefore the only ones where a non-JSON file may be ignored. For
#: a product that ships no JSON, the csv or atom IS the data, and ignoring it would
#: silence the drift alarm in exactly the case it exists to catch.
#:
#: To add one: check it really lands JSON, do not assume from the product's name.
JSON_WITH_COMPANIONS = (
    "feedback", "google_store", "home_graph", "local_actions", "maps",
    "my_business", "my_orders", "nest", "play_movies", "profile", "stadia",
)

register(*[
    Rule(product, r".*\.(html|csv|txt|vcf|ics|kml|kmz|jpg|jpeg|png|gif|pdf|mp3|"
                  r"mp4|m4a|aac|zip|atom|xml|tcx|geojson|bin|webp|3gp|obj|usdz|"
                  r"gltf|mtl|glb|opml|ics|eml)$",
         IGNORE, "non-JSON companion of a product that lands JSON")
    for product in JSON_WITH_COMPANIONS
])
# Extensionless odds and ends: Blogger theme files, product READMEs.
register(*[
    Rule(product, r".*(README|theme-\w+|LICENSE)$", IGNORE, "documentation/theme asset")
    for product in RAW_JSON_PRODUCTS
])

# Photos: album metadata and shared-album comments are read by `googlocal photos`,
# which loads albums before harvesting; land the rest as documents.
register(
    Rule("photos", r".*/metadata\.json$", IGNORE, "album metadata, read by photos harvest"),
    Rule("photos", r".*/shared_album_comments\.json$", rawjson.parse_json_document),
    Rule("photos", r"(Google Photos/)?shared_album_comments\.json$",
         rawjson.parse_json_document),
    # Small top-level Photos documents: print subscriptions, memory titles.
    Rule("photos", r"(Google Photos/)?[^/]+\.json$", rawjson.parse_json_document),
    Rule("hangouts", r"Hangouts\.json$", hangouts.parse_hangouts),
    Rule("hangouts", r".*", IGNORE, "conversation attachments"),
)

__all__ = ["IGNORE", "Rule", "register", "resolve", "rules"]
