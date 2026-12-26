-- googlocal: every table, for an empty database.
--
-- Loaded by `googlocal init`, or with `psql -f`. All or nothing.
--
-- Every table of records carries account_id, first_export_id, last_export_id and
-- export_ts. export_ts is the instant the export describes; loading compares it, so
-- an old export loaded late never overwrites newer data.
--
-- Keys use only what Google does not change between exports. Text of any length goes
-- into a key as its md5, because a btree index row is limited to about 2,700 bytes.

begin;

-- --- the archive itself -------------------------------------------------------

create table account (
  id                 smallint generated always as identity primary key,
  email              text not null unique,
  label              text,
  created_at         timestamptz not null default now()
);

-- What Takeout offers. data_id is Takeout's own name for it.
create table product (
  data_id            text primary key,
  display_name       text not null,
  is_bulk_media      boolean not null default false,
  selected           boolean not null default true,
  retired            boolean not null default false,
  format_note        text,
  notes              text
);

insert into product (data_id, display_name, is_bulk_media, selected, retired, format_note) values
  ('ai_sandbox', 'Flow', true, false, false, 'images/videos'),
  ('alerts', 'Alerts', false, true, false, 'JSON'),
  ('apps_marketplace', 'Google Workspace Marketplace', false, true, false, 'JSON'),
  ('arts_and_culture', 'Arts & Culture', false, true, false, 'HTML + CSV'),
  ('assistant_notes', 'Assistant Notes and Lists', false, false, true, 'CSV'),
  ('assisted_calling', 'Phone Audio', true, false, false, 'ZIP audio'),
  ('backlight', 'Pinpoint', false, true, false, 'CSV/TXT + uploads'),
  ('blogger', 'Blogger', false, true, false, 'Atom + JSON + media'),
  ('bond', 'Access Log Activity', false, true, false, 'Multiple'),
  ('books', 'Google Play Books', false, true, false, 'HTML'),
  ('calendar', 'Calendar', false, true, false, 'iCalendar + JSON'),
  ('checkin', 'Android Device Configuration Service', false, true, false, 'HTML only'),
  ('child_safety_content_return', 'Content returned from your appeal', false, true, false, null),
  ('chrome', 'Chrome', false, true, false, 'JSON + HTML'),
  ('classroom', 'Classroom', false, true, false, 'JSON/PNG/XML'),
  ('cloud_print', 'Cloud Print', false, false, true, null),
  ('contacts', 'Contacts', false, true, false, 'vCard'),
  ('corto', 'Gemini in Workspace', false, true, false, 'JSON'),
  ('course_kit', 'Assignments', false, true, false, 'JSON'),
  ('developer_platform', 'Google Developers', false, true, false, 'JSON'),
  ('discover', 'Discover', false, true, false, 'CSV'),
  ('drive', 'Drive', false, true, false, 'Multiple'),
  ('earth', 'Google Earth', false, true, false, 'KML + CSV'),
  ('feedback', 'Google Feedback', false, true, false, 'JSON + JPEG'),
  ('fi', 'Google Fi Wireless', false, true, false, 'TXT + MP3'),
  ('fit', 'Fit', false, true, false, 'TCX/CSV/JSON'),
  ('fitbit', 'Google Health', false, true, false, 'TXT/CSV/JSON'),
  ('gemini', 'Gemini', false, true, false, 'HTML'),
  ('gmail', 'Mail', false, true, false, 'MBOX + JSON'),
  ('google_account', 'Google Account', false, true, false, 'HTML only'),
  ('google_ads', 'Google Ads', false, true, false, 'JSON'),
  ('google_cloud_search', 'Google Cloud Search', false, true, false, 'JSON + HTML'),
  ('google_finance', 'Google Finance', false, true, false, 'JSON + TXT'),
  ('google_one', 'Google One', false, true, false, 'HTML only'),
  ('google_pay', 'Google Pay', false, true, false, 'CSV + HTML + JSON'),
  ('google_store', 'Google Store', false, true, false, 'JSON'),
  ('google_wallet', 'Google Wallet', false, true, false, 'JSON + PDF'),
  ('groups', 'Groups', false, true, false, 'CSV + MBOX'),
  ('hangouts', 'Hangouts', false, false, true, 'JSON'),
  ('hangouts_chat', 'Google Chat', false, true, false, 'JSON'),
  ('hats_surveys', 'Google Product Surveys', false, true, false, 'JSON'),
  ('home_graph', 'Home App', false, true, false, 'JSON + aac'),
  ('keep', 'Keep', false, true, false, 'HTML + JSON'),
  ('local_actions', 'Maps (your places)', false, true, false, 'GeoJSON'),
  ('location_history', 'Timeline', false, true, false, 'JSON or KML'),
  ('maps', 'Maps', false, true, false, 'JSON'),
  ('meet', 'Google Meet', false, true, false, 'CSV + JSON'),
  ('my_activity', 'My Activity', false, true, false, 'HTML, or JSON where chosen'),
  ('my_business', 'Google Business Profile', false, true, false, 'JSON/GeoJSON + media'),
  ('my_orders', 'Purchases & Reservations', false, true, false, null),
  ('mymaps', 'My Maps', false, true, false, 'KMZ'),
  ('nest', 'Nest', false, true, false, 'JSON/CSV + video'),
  ('news', 'News', false, true, false, 'TXT'),
  ('notebooklm', 'NotebookLM', false, true, false, 'JSON + HTML'),
  ('photos', 'Google Photos', true, false, false, 'Bulk media'),
  ('pixel_telemetry', 'Pixel', false, true, false, 'JSON'),
  ('play', 'Google Play Store', false, true, false, 'JSON'),
  ('play_console', 'Google Play Console', false, true, false, 'JSON'),
  ('play_games_services', 'Google Play Games Services', false, true, false, 'Multiple'),
  ('play_movies', 'Google Play Movies & TV', false, true, false, 'CSV'),
  ('poly', 'Poly', false, false, true, null),
  ('profile', 'Profile', false, true, false, 'JSON'),
  ('recorder', 'Recorder', true, false, false, 'm4a + TXT'),
  ('reminders', 'Reminders', false, true, false, 'HTML only'),
  ('save', 'Saved', false, true, false, 'CSV + images'),
  ('search_notifications', 'Search Notifications', false, true, false, 'CSV'),
  ('search_ugc', 'Search Contributions', false, true, false, 'JSON/JPG'),
  ('shopping', 'Google Shopping', false, true, false, 'CSV'),
  ('shopping_lists', 'Shopping Lists', false, false, true, 'CSV'),
  ('stadia', 'Stadia', false, false, true, null),
  ('streetview', 'Street View', true, false, false, 'JSON + media'),
  ('support_content', 'Google Help Communities', false, true, false, 'CSV'),
  ('tasks', 'Tasks', false, true, false, 'JSON'),
  ('voice', 'Voice', false, true, false, 'HTML + MP3 + VCF'),
  ('workflows', 'Workspace Studio', false, true, false, 'JSON'),
  ('youtube', 'YouTube and YouTube Music', false, true, false, 'HTML, or JSON where chosen');

-- One download, or one file saved from a phone (source = 'device'; then device_name is
-- the phone, and covers_from and covers_to are the range the file's data covers).
-- job_id is Google's own identifier for the export, where it is known.
create table export (
  id                 integer generated always as identity primary key,
  account_id         smallint not null references account(id),
  label              text not null,
  source             text not null,
  job_id             text,
  part_count         smallint,
  requested_at       timestamptz,
  downloaded_at      timestamptz,
  export_ts          timestamptz not null,
  locale             text not null default 'en',
  root_path          text not null,
  bytes_total        bigint,
  created_at         timestamptz not null default now(),
  device_name        text,
  covers_from        timestamptz,
  covers_to          timestamptz,
  unique (account_id, label),
  check (source in ('historical', 'scheduled', 'manual', 'device'))
);

-- Every file of every export, whether it was read or not. `unhandled` means that no
-- rule claims it: look at those after each export.
create table ingest_file (
  id                 bigint generated always as identity primary key,
  export_id          integer not null references export(id) on delete cascade,
  relpath            text not null,
  product_id         text references product(data_id),
  size_bytes         bigint not null,
  mtime_ns           bigint not null,
  sha256             text,
  handler            text,
  disposition        text not null,
  rows_ok            integer not null default 0,
  rows_err           integer not null default 0,
  parser_version     text,
  ingested_at        timestamptz,
  unique (export_id, relpath),
  check (disposition in ('parsed', 'ignored', 'unhandled', 'skipped', 'dotfile'))
);
create index ingest_file_disposition_idx on ingest_file (export_id, disposition);
create index ingest_file_product_idx on ingest_file (export_id, product_id);

-- One row per record that could not be read. The rest of its file is loaded.
create table ingest_error (
  id                 bigint generated always as identity primary key,
  export_id          integer not null references export(id) on delete cascade,
  ingest_file_id     bigint references ingest_file(id) on delete cascade,
  relpath            text not null,
  row_index          integer,
  error_class        text not null,
  message            text not null,
  raw                jsonb,
  created_at         timestamptz not null default now()
);
create index ingest_error_class_idx on ingest_error (export_id, error_class);

create view coverage as
select e.id as export_id, e.label as export_label,
       coalesce(f.product_id, '(unmapped)') as product_id, f.disposition,
       count(*) as files, sum(f.size_bytes) as bytes,
       sum(f.rows_ok) as rows_ok, sum(f.rows_err) as rows_err
from export e join ingest_file f on f.export_id = e.id
group by e.id, e.label, coalesce(f.product_id, '(unmapped)'), f.disposition;

-- Documents kept whole: products that are small and have no table of their own. They can
-- be queried here, and copied into a table later without loading the export again.
create table raw_document (
  account_id         smallint not null references account(id),
  product_id         text references product(data_id),
  relpath            text not null,
  doc                jsonb not null,
  doc_kind           text,
  element_count      integer,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, relpath)
);
create index raw_document_doc_gin on raw_document using gin (doc jsonb_path_ops);
create index raw_document_product_idx on raw_document (product_id);

-- --- mail, groups and chats ---------------------------------------------------

-- message_id_md5 is the digest of the Message-ID; of Message-ID, date and subject where
-- one ID is on different messages.
create table mail_message (
  account_id         smallint not null references account(id),
  message_id_md5     bytea not null,
  message_id         text,
  thread_id          text,
  subject            text,
  from_name          text,
  from_addr          text,
  to_addrs           jsonb,
  cc_addrs           jsonb,
  date_epoch         bigint,
  labels             jsonb,
  in_reply_to        text,
  refs               jsonb,
  body_text          text,
  body_truncated     boolean not null default false,
  size_bytes         integer,
  has_attachments    boolean,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  sent_at            timestamptz generated always as (to_timestamp(date_epoch)) stored,
  fts                tsvector generated always as (
                       to_tsvector('english', coalesce(subject, '') || ' ' || coalesce(body_text, ''))) stored,
  primary key (account_id, message_id_md5)
);
create index mail_message_date_brin on mail_message using brin (date_epoch);
create index mail_message_from_idx on mail_message (account_id, from_addr);
create index mail_message_fts on mail_message using gin (fts);
create index mail_message_thread_idx on mail_message (account_id, thread_id);

-- Posts to Google Groups, mostly other people's, and so not in mail_message.
-- attachment_names holds file names only.
create table group_message (
  account_id         integer not null references account(id),
  group_email        text not null,
  message_id_md5     bytea not null,
  message_id         text,
  subject            text,
  from_name          text,
  from_addr          text,
  to_addrs           jsonb,
  date_epoch         bigint,
  in_reply_to        text,
  refs               jsonb,
  body_text          text,
  body_truncated     boolean,
  size_bytes         integer,
  has_attachments    boolean,
  first_export_id    integer references export(id),
  last_export_id     integer references export(id),
  export_ts          timestamptz not null,
  sent_at            timestamptz generated always as (case when date_epoch is not null then to_timestamp(date_epoch) end) stored,
  attachment_names   jsonb,
  primary key (account_id, group_email, message_id_md5)
);

create table group_member (
  account_id         integer not null references account(id),
  group_email        text not null,
  member_email       text not null,
  display_name       text,
  role               text,
  delivery_setting   text,
  updated_at         timestamptz,
  first_export_id    integer references export(id),
  last_export_id     integer references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, group_email, member_email)
);

create table chat_group (
  account_id         smallint not null references account(id),
  group_dir          text not null,
  members            jsonb,
  member_count       integer,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, group_dir)
);

create table chat_message (
  account_id         smallint not null references account(id),
  group_dir          text not null,
  ts_epoch           bigint not null,
  creator_email      text not null default '',
  text_md5           bytea not null,
  creator_name       text,
  creator_type       text,
  text               text,
  annotations        jsonb,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  sent_at            timestamptz generated always as (to_timestamp(ts_epoch)) stored,
  primary key (account_id, group_dir, ts_epoch, creator_email, text_md5)
);
create index chat_message_group_idx on chat_message (account_id, group_dir);
create index chat_message_ts_brin on chat_message using brin (ts_epoch);

create table hangouts_conversation (
  account_id         smallint not null references account(id),
  conversation_id    text not null,
  conv_type          text,
  name               text,
  participants       jsonb,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, conversation_id)
);

create table hangouts_event (
  account_id         smallint not null references account(id),
  event_id           text not null,
  conversation_id    text,
  ts_epoch           bigint,
  sender_gaia_id     text,
  event_type         text,
  text               text,
  attachments        jsonb,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  sent_at            timestamptz generated always as (to_timestamp(ts_epoch)) stored,
  primary key (account_id, event_id)
);
create index hangouts_event_conv_idx on hangouts_event (account_id, conversation_id);
create index hangouts_event_ts_brin on hangouts_event using brin (ts_epoch);

create table voice_record (
  account_id         smallint not null references account(id),
  source_file        text not null,
  record_type        text,
  contact_number     text,
  contact_name       text,
  started_at         timestamptz,
  duration_s         integer,
  transcript         text,
  labels             jsonb,
  user_deleted       boolean,
  message_count      integer,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, source_file)
);
create index voice_record_number_idx on voice_record (account_id, contact_number);
create index voice_record_started_idx on voice_record (account_id, started_at);

create table voice_message (
  account_id         smallint not null references account(id),
  source_file        text not null,
  seq                integer not null,
  sent_at            timestamptz,
  sender_number      text,
  sender_name        text,
  text               text,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, source_file, seq)
);
create index voice_message_sent_idx on voice_message (account_id, sent_at);

-- Voicemails as audio. recorded_at is the UTC instant in the file name, the only
-- metadata there is.
create table fi_voicemail (
  account_id         integer not null references account(id),
  recorded_at        timestamptz not null,
  relpath            text not null,
  size_bytes         bigint not null,
  sha256             text not null,
  audio              bytea not null,
  first_export_id    integer references export(id),
  last_export_id     integer references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, recorded_at)
);

-- --- activity and browsing ----------------------------------------------------

-- My Activity, and YouTube watch and search history.
create table activity (
  account_id         smallint not null references account(id),
  ts_epoch           bigint not null,
  activity_product   text not null,
  header             text,
  action             text,
  title              text,
  title_url          text,
  products           jsonb,
  details            jsonb,
  source_format      text not null default 'html',
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  at                 timestamptz generated always as (to_timestamp(ts_epoch)) stored,
  -- What Google rewrites between exports is left out: the `usg` signature it renews in
  -- its redirect links, and, for a record that has a link, the title.
  identity_md5       bytea not null generated always as (decode(md5(
    case when nullif(regexp_replace(coalesce(title_url, ''), '[?&]usg=[^&#]*', '', 'g'), '') is not null
      then 'U' || E'\x1f' || coalesce(header, '')
               || E'\x1f' || btrim(split_part(coalesce(action, ''), chr(160), 1))
               || E'\x1f' || regexp_replace(title_url, '[?&]usg=[^&#]*', '', 'g')
      else 'T' || E'\x1f' || coalesce(header, '') || E'\x1f' || coalesce(action, '')
               || E'\x1f' || coalesce(title, '')
    end), 'hex')) stored,
  primary key (account_id, ts_epoch, activity_product, identity_md5)
);
create index activity_product_idx on activity (account_id, activity_product);
create index activity_ts_brin on activity using brin (ts_epoch);

create table chrome_history (
  account_id         smallint not null references account(id),
  ts_epoch           bigint not null,
  url                text not null,
  url_md5            bytea not null generated always as (decode(md5(url), 'hex')) stored,
  title              text,
  page_transition    text,
  client_id          text,
  favicon_url        text,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  ts                 timestamptz generated always as (to_timestamp(ts_epoch)) stored,
  primary key (account_id, ts_epoch, url_md5)
);
create index chrome_history_ts_brin on chrome_history using brin (ts_epoch);

-- The tabs that were open when the export was made, not a second history.
-- password_state records that a page HAD a password field, never a password.
create table chrome_session_navigation (
  account_id         integer not null references account(id),
  tab_id             bigint not null,
  unique_id          bigint not null,
  session_tag        text,
  window_id          bigint,
  tab_visual_index   integer,
  pinned             boolean,
  browser_type       text,
  is_current         boolean,
  tab_last_active    timestamptz,
  virtual_url        text,
  title              text,
  referrer           text,
  favicon_url        text,
  page_transition    text,
  password_state     text,
  http_status_code   integer,
  from_address_bar   boolean,
  forward_back       boolean,
  home_page          boolean,
  navigated_at       timestamptz,
  first_export_id    integer references export(id),
  last_export_id     integer references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, tab_id, unique_id)
);

-- What Chrome remembered from forms, and saved addresses. This can be anything ever
-- typed into a web page.
create table chrome_autofill_entry (
  account_id         integer not null references account(id),
  field_name         text not null,
  value              text not null,
  entry_md5          bytea not null generated always as (decode(md5(field_name || '\n' || value), 'hex')) stored,
  first_used_at      timestamptz,
  last_used_at       timestamptz,
  use_count          integer,
  first_export_id    integer references export(id),
  last_export_id     integer references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, entry_md5)
);

create table chrome_autofill_profile (
  account_id         integer not null references account(id),
  guid               text not null,
  name_full          text,
  name_first         text,
  name_middle        text,
  name_last          text,
  email_address      text,
  phone_number       text,
  company_name       text,
  street_address     text,
  address_line1      text,
  address_line2      text,
  apartment          text,
  floor              text,
  city               text,
  state              text,
  zip                text,
  country            text,
  language_code      text,
  use_count          integer,
  use_date           bigint,
  raw                jsonb not null,
  first_export_id    integer references export(id),
  last_export_id     integer references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, guid)
);

create table youtube_subscription (
  account_id         smallint not null references account(id),
  channel_id         text not null,
  title              text,
  description        text,
  subscribed_at      timestamptz,
  owner_channel_id   text,
  total_item_count   integer,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, channel_id)
);

create table youtube_playlist (
  account_id         smallint not null references account(id),
  playlist_id        text not null,
  channel_id         text,
  title              text,
  description        text,
  visibility         text,
  created_at         timestamptz,
  updated_at         timestamptz,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, playlist_id)
);

create table youtube_playlist_item (
  account_id         smallint not null references account(id),
  playlist_id        text not null,
  video_id           text not null,
  added_at           timestamptz,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, playlist_id, video_id)
);

create table play_install (
  account_id         smallint not null references account(id),
  package            text not null,
  first_install_epoch bigint not null,
  doc_type           text,
  last_update_epoch  bigint,
  device_model       text,
  device_manufacturer text,
  device_carrier     text,
  device_name        text,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  installed_at       timestamptz generated always as (to_timestamp(first_install_epoch)) stored,
  primary key (account_id, package, first_install_epoch)
);

-- --- places -------------------------------------------------------------------

create table location (
  account_id         smallint not null references account(id),
  ts_epoch           bigint not null,
  lat_e7             integer not null,
  lng_e7             integer not null,
  accuracy           integer,
  altitude           integer,
  vertical_accuracy  integer,
  velocity           integer,
  heading            integer,
  source             text,
  device_tag         bigint,
  platform_type      text,
  form_factor        text,
  os_level           integer,
  battery_charging   boolean,
  place_id           text,
  activity           jsonb,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  ts                 timestamptz generated always as (to_timestamp(ts_epoch)) stored,
  platform           text,
  primary key (account_id, ts_epoch, lat_e7, lng_e7)
);
create index location_device_idx on location (device_tag);
create index location_ts_brin on location using brin (ts_epoch);

-- Which phone each device_tag in `location` is.
create table location_device (
  account_id         smallint not null references account(id),
  device_tag         bigint not null,
  pretty_name        text,
  platform_type      text,
  manufacturer       text,
  brand              text,
  model              text,
  device             text,
  product            text,
  is_low_ram         boolean,
  android_os_level   integer,
  created_time       timestamptz,
  export_ts          timestamptz not null,
  first_export_id    integer references export(id),
  last_export_id     integer references export(id),
  primary key (account_id, device_tag)
);

-- A visit can contain visits: a mall, and the shops in it. parent_visit_id links them.
create table place_visit (
  id                 bigint generated always as identity primary key,
  account_id         smallint not null references account(id),
  start_epoch        bigint not null,
  end_epoch          bigint,
  lat_e7             integer,
  lng_e7             integer,
  center_lat_e7      integer,
  center_lng_e7      integer,
  place_id           text,
  name               text,
  address            text,
  semantic_type      text,
  place_confidence   text,
  visit_confidence   integer,
  location_confidence double precision,
  place_visit_type   text,
  place_visit_importance text,
  edit_confirmation_status text,
  parent_visit_id    bigint references place_visit(id) on delete cascade,
  place_visit_level  smallint not null default 0,
  other_candidates   jsonb,
  raw                jsonb,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  device_tag         bigint,
  unique nulls not distinct (account_id, start_epoch, lat_e7, lng_e7, parent_visit_id)
);
create index place_visit_place_idx on place_visit (place_id);
create index place_visit_start_brin on place_visit using brin (start_epoch);

-- Travel between places.
create table activity_segment (
  id                 bigint generated always as identity primary key,
  account_id         smallint not null references account(id),
  start_epoch        bigint not null,
  end_epoch          bigint,
  start_lat_e7       integer,
  start_lng_e7       integer,
  end_lat_e7         integer,
  end_lng_e7         integer,
  activity_type      text,
  distance_m         integer,
  confidence         text,
  raw                jsonb,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  start_device_tag   bigint,
  end_device_tag     bigint,
  activities         jsonb,
  unique nulls not distinct (account_id, start_epoch, start_lat_e7, start_lng_e7, activity_type)
);
create index activity_segment_start_brin on activity_segment using brin (start_epoch);

-- From a Timeline saved on the phone. device_activity_record is the phone's own guess at
-- what its carrier was doing: one row per second holding all of that second's samples,
-- top_type being the most confident. The file covers only its last 30 days.
create table timeline_memory (
  account_id         smallint not null references account(id),
  start_epoch        bigint not null,
  kind               text not null,
  end_epoch          bigint,
  detail             jsonb,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, start_epoch, kind)
);

create table device_activity_record (
  account_id         smallint not null references account(id),
  ts_epoch           bigint not null,
  samples            jsonb,
  top_type           text,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, ts_epoch)
);

-- Google's inferences: frequent places, HOME and WORK among them, and ways of travel.
create table location_profile_place (
  account_id         smallint not null references account(id),
  place_id           text not null,
  lat_e7             integer,
  lng_e7             integer,
  label              text,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, place_id)
);

create table location_travel_mode (
  account_id         smallint not null references account(id),
  mode               text not null,
  affinity           double precision,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, mode)
);

-- Copied out of raw_document at the end of every ingest: see googlocal/derived.py.
create table saved_place (
  account_id         smallint not null references account(id),
  source             text not null,
  name               text not null,
  lat                double precision,
  lng                double precision,
  address            text,
  business_name      text,
  country_code       text,
  maps_url           text,
  published_at       timestamptz,
  updated_at         timestamptz,
  properties         jsonb,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  unique nulls not distinct (account_id, source, name, lat, lng)
);
create index saved_place_business on saved_place (account_id, business_name);
create index saved_place_latlng on saved_place (lat, lng);

create table place_review (
  account_id         smallint not null references account(id),
  business_name      text,
  address            text,
  country_code       text,
  lat                double precision,
  lng                double precision,
  star_rating        smallint,
  comment            text,
  published_at       timestamptz,
  maps_url           text,
  properties         jsonb,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  unique nulls not distinct (account_id, published_at, lat, lng)
);
create index place_review_latlng on place_review (lat, lng);
create index place_review_rating on place_review (star_rating);

-- --- photos -------------------------------------------------------------------

-- One photo is one row, however many albums hold a copy of it. The image files are not
-- stored: media_relpath says where each is in the export.
create table photo (
  id                 bigint generated always as identity primary key,
  account_id         smallint not null references account(id),
  title              text not null,
  photo_taken_epoch  bigint not null,
  description        text,
  lat                double precision,
  lng                double precision,
  altitude           double precision,
  exif_lat           double precision,
  exif_lng           double precision,
  device_type        text,
  origin             text,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  taken_at           timestamptz generated always as (to_timestamp(photo_taken_epoch)) stored,
  archived           boolean,
  people             jsonb,
  unique (account_id, title, photo_taken_epoch)
);
create index photo_taken_brin on photo using brin (photo_taken_epoch);

create table album (
  id                 bigint generated always as identity primary key,
  account_id         smallint not null references account(id),
  folder             text not null,
  title              text,
  description        text,
  access             text,
  album_date_epoch   bigint,
  location           text,
  lat                double precision,
  lng                double precision,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  unique (account_id, folder)
);

create table photo_copy (
  id                 bigint generated always as identity primary key,
  photo_id           bigint not null references photo(id) on delete cascade,
  album_id           bigint references album(id) on delete set null,
  root               text not null,
  folder             text not null,
  url                text,
  creation_epoch     bigint,
  image_views        integer,
  sidecar_relpath    text not null,
  media_relpath      text,
  media_size         bigint,
  export_id          integer not null references export(id),
  unique (export_id, sidecar_relpath)
);
create index photo_copy_album_idx on photo_copy (album_id);
create index photo_copy_photo_idx on photo_copy (photo_id);

create view photo_album as
select distinct c.photo_id, c.album_id from photo_copy c where c.album_id is not null;

create view photo_person as
select p.account_id, p.id as photo_id, p.title, p.taken_at,
       jsonb_array_elements(p.people)->>'name' as person
from photo p where p.people is not null;

-- --- calendar, contacts, notes, tasks and blogs -------------------------------

create table calendar (
  account_id         smallint not null references account(id),
  source_file        text not null,
  name               text,
  description        text,
  timezone           text,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, source_file)
);

create table calendar_event (
  account_id         smallint not null references account(id),
  source_file        text not null,
  uid                text not null,
  recurrence_id      text not null default '',
  summary            text,
  description        text,
  location           text,
  status             text,
  transparency       text,
  sequence_no        integer,
  starts_at          timestamptz,
  ends_at            timestamptz,
  all_day            boolean not null default false,
  rrule              text,
  organizer          text,
  attendees          jsonb,
  created_at         timestamptz,
  modified_at        timestamptz,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, source_file, uid, recurrence_id),
  -- Google writes the year 1 for an unknown date.
  constraint calendar_event_created_at_plausible
    check (created_at is null or created_at >= '0100-01-01 00:00:00+00')
);
create index calendar_event_start_idx on calendar_event (account_id, starts_at);

create table contact (
  account_id         smallint not null references account(id),
  group_name         text not null,
  vcard_md5          bytea not null,
  full_name          text,
  structured_name    text,
  emails             jsonb,
  phones             jsonb,
  addresses          jsonb,
  organizations      jsonb,
  titles             jsonb,
  categories         jsonb,
  note               text,
  birthday           text,
  raw                text not null,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  contact_key        text not null,
  primary key (account_id, group_name, contact_key)
);
create index contact_name_idx on contact (account_id, full_name);
create index contact_vcard_md5_idx on contact (account_id, group_name, vcard_md5);

-- A contact card carries no id, and its text changes with every edit. So a contact is its
-- name within its group, unless a different email address already holds that name: then
-- they are two people, and this card is identified by its text.
create function contact_identity() returns trigger language plpgsql as $$
declare
  name_k   text := lower(nullif(trim(new.full_name), ''));
  email_k  text := lower(nullif(trim(new.emails->0->>'value'), ''));
  holder   text;
begin
  if name_k is null then
    new.contact_key := 'm:' || encode(new.vcard_md5, 'hex');
    return new;
  end if;
  new.contact_key := 'n:' || name_k;
  if email_k is not null then
    select lower(nullif(trim(c.emails->0->>'value'), '')) into holder
      from contact c
     where c.account_id  = new.account_id
       and c.group_name  = new.group_name
       and c.contact_key = new.contact_key
       and c.vcard_md5  is distinct from new.vcard_md5
     limit 1;
    if holder is not null and holder <> email_k then
      new.contact_key := 'm:' || encode(new.vcard_md5, 'hex');
    end if;
  end if;
  return new;
end $$;
create trigger contact_identity_trg before insert or update on contact
  for each row execute function contact_identity();

create table keep_note (
  account_id         smallint not null references account(id),
  source_file        text not null,
  title              text,
  text_content       text,
  list_content       jsonb,
  annotations        jsonb,
  attachments        jsonb,
  sharees            jsonb,
  color              text,
  is_trashed         boolean,
  is_pinned          boolean,
  is_archived        boolean,
  edited_usec        bigint,
  created_usec       bigint,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  edited_at          timestamptz generated always as (to_timestamp(edited_usec / 1000000.0)) stored,
  note_key           text not null,
  primary key (account_id, note_key)
);
create index keep_note_source_file_idx on keep_note (account_id, source_file);

-- Google names a note's file after its text, so an edit can rename it. The creation time
-- does not change, and is the identity where there is one. An older export has none: such
-- a note takes the key of the note that already has its file name.
create function keep_note_identity() returns trigger language plpgsql as $$
declare inherited text;
begin
  if new.created_usec is not null then
    new.note_key := 'u' || new.created_usec::text;
    return new;
  end if;
  select k.note_key into inherited
    from keep_note k
   where k.account_id = new.account_id
     and k.source_file = new.source_file
   order by (k.created_usec is not null) desc
   limit 1;
  new.note_key := coalesce(inherited, 'f:' || new.source_file);
  return new;
end $$;
create trigger keep_note_identity_trg before insert or update on keep_note
  for each row execute function keep_note_identity();

create table task_list (
  account_id         smallint not null references account(id),
  list_id            text not null,
  title              text,
  updated_at         timestamptz,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, list_id)
);

create table task (
  account_id         smallint not null references account(id),
  task_id            text not null,
  list_id            text not null,
  title              text,
  notes              text,
  status             text,
  task_type          text,
  parent_task_id     text,
  due_at             timestamptz,
  completed_at       timestamptz,
  updated_at         timestamptz,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  created_at         timestamptz,
  links              jsonb,
  assignee_email     text,
  assigned_by_email  text,
  creator_email      text,
  primary key (account_id, task_id)
);
create index task_list_idx on task (account_id, list_id);

create table blog_post (
  account_id         integer not null references account(id),
  blog               text not null,
  entry_id           text not null,
  kind               text,
  status             text,
  is_trashed         boolean,
  title              text,
  content            text,
  author_name        text,
  url                text,
  filename           text,
  created_at         timestamptz,
  published_at       timestamptz,
  updated_at         timestamptz,
  first_export_id    integer references export(id),
  last_export_id     integer references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, entry_id)
);

-- --- health and home ----------------------------------------------------------

create table fit_daily_metric (
  account_id         smallint not null references account(id),
  bucket_start       timestamptz not null,
  bucket_end         timestamptz,
  calories_kcal      double precision,
  distance_m         double precision,
  heart_rate_avg     double precision,
  heart_rate_max     double precision,
  heart_rate_min     double precision,
  speed_avg          double precision,
  speed_max          double precision,
  speed_min          double precision,
  step_count         integer,
  weight_avg_kg      double precision,
  low_lat            double precision,
  low_lng            double precision,
  high_lat           double precision,
  high_lng           double precision,
  inactive_ms        bigint,
  walking_ms         bigint,
  extra              jsonb,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, bucket_start)
);
create index fit_daily_brin on fit_daily_metric using brin (bucket_start);

create table fit_data_point (
  account_id         smallint not null references account(id),
  data_type          text not null,
  start_nanos        bigint not null,
  end_nanos          bigint not null,
  data_source        text not null,
  origin_source      text,
  value              jsonb,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  starts_at          timestamptz generated always as (to_timestamp(start_nanos / 1000000000.0)) stored,
  primary key (account_id, data_type, data_source, start_nanos, end_nanos)
);
create index fit_data_point_brin on fit_data_point using brin (start_nanos);

-- Many events carry no id, so the event's own text is the identity.
create table home_event (
  account_id         integer not null references account(id),
  structure_name     text not null,
  at                 timestamptz,
  observed_at        timestamptz,
  event_type         text,
  event_data_type    text,
  importance         text,
  resource_id        text,
  resource_type      text,
  trait_label        text,
  device_product_id  integer,
  device_vendor_code integer,
  raw                jsonb not null,
  event_md5          bytea not null generated always as (decode(md5(raw::text), 'hex')) stored,
  first_export_id    integer references export(id),
  last_export_id     integer references export(id),
  export_ts          timestamptz not null,
  primary key (account_id, structure_name, event_md5)
);
create index home_event_at_idx on home_event (account_id, at);
create index home_event_type_idx on home_event (account_id, event_type);

-- Copied out of raw_document at the end of every ingest: see googlocal/derived.py.
create table nest_notification (
  account_id         smallint not null references account(id),
  device_id          text not null,
  notified_at        timestamptz not null,
  notification_type  text not null,
  first_export_id    integer not null references export(id),
  last_export_id     integer not null references export(id),
  export_ts          timestamptz not null,
  unique (account_id, device_id, notified_at, notification_type)
);
create index nest_notification_at on nest_notification (notified_at desc);
create index nest_notification_type on nest_notification (notification_type, notified_at desc);

-- --- files --------------------------------------------------------------------

-- Drive's files are counted, not read.
create view drive_file as
select f.export_id, e.account_id, f.relpath,
       regexp_replace(f.relpath, '^.*/', '') as filename,
       regexp_replace(f.relpath, '/[^/]*$', '') as folder,
       lower(substring(f.relpath, '\.([^.]+)$')) as extension,
       f.size_bytes, to_timestamp(f.mtime_ns / 1000000000.0) as modified_at
from ingest_file f join export e on e.id = f.export_id
where f.product_id = 'drive';

-- --- search -------------------------------------------------------------------

create table search_category (
  id                 smallint primary key,
  name               text not null
);

insert into search_category (id, name) values (1, 'created'), (2, 'saved'), (3, 'received'), (4, 'visited');

-- One row per searchable record of any kind, filled by db/search_index.sql. The shape is
-- Dogsheep Beta's (https://github.com/dogsheep/dogsheep-beta): a (type, key) pair, a
-- title, a timestamp and a category number. Added here: the account, a body, and a
-- generated full-text column.
create table search_index (
  type               text not null,
  key                text not null,
  account_id         smallint not null references account(id),
  title              text,
  body               text,
  at                 timestamptz,
  category           smallint,
  fts                tsvector generated always as (
                       setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
                       setweight(to_tsvector('english', coalesce(body, '')), 'B')) stored,
  primary key (type, key, account_id)
);
create index search_index_at on search_index (at desc);
create index search_index_fts_gin on search_index using gin (fts);
create index search_index_type on search_index (type);

commit;
