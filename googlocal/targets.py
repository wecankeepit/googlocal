"""Where each handler's rows land, and how they merge.

Splitting columns into `attrition` and `revisable` is the whole safety model:
attrition columns merge with COALESCE so a stripped re-export cannot erase data,
revisable columns take the newest value outright. A column in the wrong list is a
silent data-loss bug, so this table is the thing to review carefully.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Target:
    table: str
    key: tuple[str, ...]
    #: Google strips these from ageing records -- merge with COALESCE.
    attrition: tuple[str, ...] = ()
    #: Google recomputes these -- newest export wins.
    revisable: tuple[str, ...] = ()
    #: Columns needing a JSON round-trip on the way in.
    json_cols: frozenset[str] = field(default_factory=frozenset)
    #: ON CONFLICT target, when the unique index covers a GENERATED column that
    #: cannot itself be inserted.
    conflict: tuple[str, ...] | None = None


LOCATION = Target(
    table="location",
    # Only the three fields Google's own format documentation calls durable.
    key=("account_id", "ts_epoch", "lat_e7", "lng_e7"),
    attrition=(
        "accuracy", "altitude", "vertical_accuracy", "velocity", "heading",
        "source", "device_tag", "platform_type", "form_factor", "os_level",
        "battery_charging", "place_id", "activity",
        # The build string: handset and OS version, where platform_type is only
        # ANDROID or IOS.
        "platform",
    ),
    json_cols=frozenset({"activity"}),
)

LOCATION_DEVICE = Target(
    table="location_device",
    key=("account_id", "device_tag"),
    attrition=(
        "pretty_name", "platform_type", "manufacturer", "brand", "model",
        "device", "product", "is_low_ram", "android_os_level", "created_time",
    ),
)

CHROME_HISTORY = Target(
    table="chrome_history",
    key=("account_id", "ts_epoch", "url"),
    # url_md5 is GENERATED: conflicted on, never written.
    conflict=("account_id", "ts_epoch", "url_md5"),
    attrition=("title", "page_transition", "client_id", "favicon_url"),
)


CHROME_AUTOFILL_ENTRY = Target(
    table="chrome_autofill_entry",
    key=("account_id", "field_name", "value"),
    # entry_md5 is GENERATED from (field_name, value): conflicted on, never
    # written. Autofill values are user-typed text and routinely exceed the
    # ~2704-byte btree row limit, the same reason chrome_history keys on a digest.
    conflict=("account_id", "entry_md5"),
    attrition=("first_used_at", "last_used_at", "use_count"),
)

CHROME_AUTOFILL_PROFILE = Target(
    table="chrome_autofill_profile",
    # Chrome's own guid, which is a real identity -- unlike Keep, this product
    # ships one.
    key=("account_id", "guid"),
    attrition=(
        "name_full", "name_first", "name_middle", "name_last", "email_address",
        "phone_number", "company_name", "street_address", "address_line1",
        "address_line2", "apartment", "floor", "city", "state", "zip",
        "country", "language_code", "raw",
    ),
    # Chrome recomputes these every time the profile is used.
    revisable=("use_count", "use_date"),
    json_cols=frozenset({"raw"}),
)

BLOG_POST = Target(
    table="blog_post",
    # Blogger ships a stable entry id, so this keys on identity rather than on
    # content -- the problem Keep has.
    key=("account_id", "entry_id"),
    attrition=(
        "blog", "kind", "title", "content", "author_name", "url", "filename",
        "created_at", "published_at",
    ),
    # Blogger rewrites these when a post is edited, unpublished or binned.
    revisable=("status", "is_trashed", "updated_at"),
)

GROUP_MESSAGE = Target(
    table="group_message",
    # group_email is part of the key: the same message can be cross-posted, and
    # merging two groups' threads on Message-ID alone would be wrong.
    key=("account_id", "group_email", "message_id_md5"),
    attrition=(
        "message_id", "subject", "from_name", "from_addr", "to_addrs",
        "date_epoch", "in_reply_to", "refs", "body_text", "body_truncated",
        "size_bytes", "has_attachments", "attachment_names",
    ),
    json_cols=frozenset({"to_addrs", "refs", "attachment_names"}),
)

HOME_EVENT = Target(
    table="home_event",
    key=("account_id", "structure_name", "raw"),
    # event_md5 is GENERATED from raw: conflicted on, never written. Many of
    # these events carry no id at all and the ids that exist are not unique, so
    # the document itself is the only durable identity.
    conflict=("account_id", "structure_name", "event_md5"),
    attrition=(
        "at", "observed_at", "event_type", "event_data_type", "importance",
        "resource_id", "resource_type", "trait_label", "device_product_id",
        "device_vendor_code",
    ),
    json_cols=frozenset({"raw"}),
)

GROUP_MEMBER = Target(
    table="group_member",
    key=("account_id", "group_email", "member_email"),
    attrition=("display_name", "role", "delivery_setting", "updated_at"),
)

CHROME_SESSION_NAVIGATION = Target(
    table="chrome_session_navigation",
    # Chrome's own per-navigation id, unique within a tab. NOT global_id, which
    # is zero on some rows.
    key=("account_id", "tab_id", "unique_id"),
    attrition=(
        "session_tag", "window_id", "tab_visual_index", "pinned", "browser_type",
        "tab_last_active", "virtual_url", "title", "referrer", "favicon_url",
        "page_transition", "password_state", "http_status_code",
        "from_address_bar", "forward_back", "home_page", "navigated_at",
    ),
    # Which tab was frontmost is a property of the moment the archive was made.
    revisable=("is_current",),
)

KEEP_NOTE = Target(
    table="keep_note",
    key=("account_id", "source_file"),
    # Conflict on the resolved identity, not on the inserted key. Google derives
    # the filename from the note's content, so `source_file` changes when the note
    # is edited and the row would fork instead of merging. A trigger sets
    # `note_key` from the creation time where there is one: see db/schema.sql.
    conflict=("account_id", "note_key"),
    attrition=(
        "title", "text_content", "list_content", "annotations", "attachments",
        "sharees", "color", "is_trashed", "is_pinned", "is_archived",
        "edited_usec", "created_usec",
    ),
)

TASK_LIST = Target(
    table="task_list",
    key=("account_id", "list_id"),
    attrition=("title", "updated_at"),
)

TASK = Target(
    table="task",
    key=("account_id", "task_id"),
    attrition=(
        "list_id", "title", "notes", "status", "task_type", "parent_task_id",
        "due_at", "completed_at", "updated_at",
        # Attrition-prone like the rest: a re-export that omits `links` must not
        # erase them.
        "created_at", "links", "assignee_email", "assigned_by_email",
        "creator_email",
    ),
    json_cols=frozenset({"links"}),
)


CONTACT = Target(
    table="contact",
    key=("account_id", "group_name", "vcard_md5"),
    # Conflict on the resolved identity, not on the digest. vcard_md5 covers the
    # whole card, so any edit to any field would make a new row. A trigger resolves
    # identity by name within a group, refusing the merge when two rows carry
    # different email addresses: see db/schema.sql.
    conflict=("account_id", "group_name", "contact_key"),
    attrition=(
        "full_name", "structured_name", "emails", "phones", "addresses",
        "organizations", "titles", "categories", "note", "birthday", "raw",
    ),
)

CALENDAR = Target(
    table="calendar",
    key=("account_id", "source_file"),
    attrition=("name", "description", "timezone"),
)

CALENDAR_EVENT = Target(
    table="calendar_event",
    key=("account_id", "source_file", "uid", "recurrence_id"),
    attrition=(
        "summary", "description", "location", "rrule", "organizer", "attendees",
        "created_at", "starts_at", "ends_at", "all_day",
    ),
    # Google rewrites these as an event is edited; newest export wins.
    revisable=("status", "transparency", "sequence_no", "modified_at"),
)


CHAT_GROUP = Target(
    table="chat_group",
    key=("account_id", "group_dir"),
    attrition=("members", "member_count"),
)

CHAT_MESSAGE = Target(
    table="chat_message",
    key=("account_id", "group_dir", "ts_epoch", "creator_email", "text_md5"),
    attrition=("creator_name", "creator_type", "text", "annotations"),
)

PLAY_INSTALL = Target(
    table="play_install",
    key=("account_id", "package", "first_install_epoch"),
    attrition=("doc_type", "last_update_epoch", "device_model",
               "device_manufacturer", "device_carrier", "device_name"),
)


ACTIVITY = Target(
    table="activity",
    # identity_md5 is GENERATED from the DURABLE parts only: header, the
    # action's verb and the url without `usg=` -- or, for a url-less row, the
    # full action and title. Conflicted on, never written.
    key=("account_id", "ts_epoch", "activity_product", "header"),
    conflict=("account_id", "ts_epoch", "activity_product", "identity_md5"),
    # Google rewrites these between exports (relabelled places, renamed items,
    # re-signed links), so the newest export's wording wins.
    revisable=("action", "title", "title_url"),
    attrition=("products", "details", "source_format"),
)


YOUTUBE_SUBSCRIPTION = Target(
    table="youtube_subscription",
    key=("account_id", "channel_id"),
    attrition=("title", "description", "subscribed_at", "owner_channel_id"),
    revisable=("total_item_count",),
)

#: subscriptions.csv carries only id, url and title. total_item_count is
#: revisable, and a revisable column takes the newer value even when it is null --
#: so this source must not write it, or an older export's counts would be erased.
YOUTUBE_SUBSCRIPTION_CSV = Target(
    table="youtube_subscription",
    key=("account_id", "channel_id"),
    attrition=("title", "description", "subscribed_at", "owner_channel_id"),
)

YOUTUBE_PLAYLIST = Target(
    table="youtube_playlist",
    key=("account_id", "playlist_id"),
    attrition=("channel_id", "title", "description", "visibility", "created_at"),
    revisable=("updated_at",),
)

YOUTUBE_PLAYLIST_ITEM = Target(
    table="youtube_playlist_item",
    key=("account_id", "playlist_id", "video_id"),
    attrition=("added_at",),
)


VOICE_RECORD = Target(
    table="voice_record",
    key=("account_id", "source_file"),
    attrition=("record_type", "contact_number", "contact_name", "started_at",
               "duration_s", "transcript", "labels", "user_deleted",
               "message_count"),
)

VOICE_MESSAGE = Target(
    table="voice_message",
    key=("account_id", "source_file", "seq"),
    attrition=("sent_at", "sender_number", "sender_name", "text"),
)


FIT_DAILY = Target(
    table="fit_daily_metric",
    key=("account_id", "bucket_start"),
    attrition=(
        "bucket_end", "calories_kcal", "distance_m", "heart_rate_avg",
        "heart_rate_max", "heart_rate_min", "speed_avg", "speed_max", "speed_min",
        "step_count", "weight_avg_kg", "low_lat", "low_lng", "high_lat",
        "high_lng", "inactive_ms", "walking_ms", "extra",
    ),
)

FIT_DATA_POINT = Target(
    table="fit_data_point",
    # One point per STREAM: Fit's device, from_activity and merge_* series
    # are distinct, and a cumulative counter repeats its start with a new end.
    key=("account_id", "data_type", "data_source", "start_nanos", "end_nanos"),
    attrition=("origin_source", "value"),
)


FI_VOICEMAIL = Target(
    table="fi_voicemail",
    # The instant in the file name: the only metadata Google ships.
    key=("account_id", "recorded_at"),
    # A later export's bytes for the same voicemail -- re-tagged, re-muxed -- win.
    revisable=("relpath", "size_bytes", "sha256", "audio"),
)


RAW_DOCUMENT = Target(
    table="raw_document",
    key=("account_id", "relpath"),
    attrition=("product_id", "doc", "doc_kind", "element_count"),
)


MAIL_MESSAGE = Target(
    table="mail_message",
    key=("account_id", "message_id_md5"),
    attrition=(
        "message_id", "thread_id", "subject", "from_name", "from_addr",
        "to_addrs", "cc_addrs", "date_epoch", "labels", "in_reply_to", "refs",
        "body_text", "body_truncated", "size_bytes", "has_attachments",
    ),
)


HANGOUTS_CONVERSATION = Target(
    table="hangouts_conversation",
    key=("account_id", "conversation_id"),
    attrition=("conv_type", "name", "participants"),
)

HANGOUTS_EVENT = Target(
    table="hangouts_event",
    key=("account_id", "event_id"),
    attrition=("conversation_id", "ts_epoch", "sender_gaia_id", "event_type",
               "text", "attachments"),
)


PHOTO = Target(
    table="photo",
    key=("account_id", "title", "photo_taken_epoch"),
    # All of these can be absent from any given sidecar (an album copy carries
    # less than the year-folder copy), so every one merges with COALESCE.
    attrition=(
        "description", "lat", "lng", "altitude", "exif_lat", "exif_lng",
        "device_type", "origin", "archived", "people",
    ),
)


# --- device Timeline export --------------------------------------------------
#
# A device export is Google's CURRENT inference, recomputed on the phone each
# time: a later export can relabel a visit (INFERRED_HOME -> HOME), move its end,
# or change a segment's type. So semantic columns are REVISABLE -- the newest
# export wins. What stays attrition-prone is what a later export could only lose,
# not correct: a visit's placeId, a position's accuracy/altitude/speed.

PLACE_VISIT_DEVICE = Target(
    table="place_visit",
    # parent_visit_id is always null for device rows (the file flattens nesting
    # into hierarchyLevel); it is in the key because the unique constraint is.
    key=("account_id", "start_epoch", "lat_e7", "lng_e7", "parent_visit_id"),
    attrition=("place_id",),
    revisable=("end_epoch", "semantic_type", "place_visit_level", "raw"),
    json_cols=frozenset({"raw"}),
)

ACTIVITY_SEGMENT_DEVICE = Target(
    table="activity_segment",
    key=("account_id", "start_epoch", "start_lat_e7", "start_lng_e7", "activity_type"),
    revisable=("end_epoch", "end_lat_e7", "end_lng_e7", "distance_m", "raw"),
    json_cols=frozenset({"raw"}),
)

DEVICE_ACTIVITY_RECORD = Target(
    table="device_activity_record",
    # One row per second holding ALL of that second's samples. A second can hold
    # more than one record, and keying on the record itself would put confidence
    # values into identity.
    key=("account_id", "ts_epoch"),
    revisable=("samples", "top_type"),
    json_cols=frozenset({"samples"}),
)

TIMELINE_MEMORY = Target(
    table="timeline_memory",
    key=("account_id", "start_epoch", "kind"),
    revisable=("end_epoch", "detail"),
    json_cols=frozenset({"detail"}),
)

LOCATION_PROFILE_PLACE = Target(
    table="location_profile_place",
    key=("account_id", "place_id"),
    # A snapshot of Google's current inference: the newest export is the truth.
    revisable=("lat_e7", "lng_e7", "label"),
)

LOCATION_TRAVEL_MODE = Target(
    table="location_travel_mode",
    key=("account_id", "mode"),
    revisable=("affinity",),
)
