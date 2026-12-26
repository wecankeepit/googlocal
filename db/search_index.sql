-- Rebuild the full-text index over every kind of record. Run it after each ingest:
-- `googlocal index`, or `psql -f`.
--
-- Idempotent: truncate and fill again, in one transaction, so an interrupted rebuild
-- leaves the previous index as it was. Whoever searches meanwhile waits for it to end.
--
-- The table's shape comes from Dogsheep Beta (https://github.com/dogsheep/dogsheep-beta):
-- see db/schema.sql. Location points are not indexed: they have no text. Place visits,
-- which have a name and an address, are.
begin;

truncate search_index;

insert into search_index (type, key, account_id, title, body, at, category)
select 'mail', encode(message_id_md5, 'hex'), account_id,
       subject, body_text, sent_at,
       case when labels @> '["Sent"]'::jsonb then 1 else 3 end
from mail_message;

insert into search_index (type, key, account_id, title, body, at, category)
-- The key must carry every column of the source's primary key. activity_product is part
-- of it: the same action at the same instant appears under more than one product.
select 'activity', activity_product || ':' || ts_epoch || ':' ||
       encode(identity_md5, 'hex'), account_id,
       -- Cut for the index only; `activity` keeps it whole. A text whose tsvector is over
       -- 1 MB would abort the whole rebuild.
       left(coalesce(action || ' ' || coalesce(title, ''), title), 200000),
       title_url, at, 1
from activity;

insert into search_index (type, key, account_id, title, body, at, category)
select 'chat', group_dir || ':' || ts_epoch || ':' || creator_email || ':' ||
       encode(text_md5, 'hex'),
       account_id, creator_name, text, sent_at, 1
from chat_message where text is not null;

-- Keyed on `note_key`, not `source_file`: Google derives the file name from the note's
-- text, and two notes can have had the same one.
insert into search_index (type, key, account_id, title, body, at, category)
select 'note', note_key, account_id, title, text_content, edited_at, 1
from keep_note;

-- `notes` is the body. The addresses of whoever assigned or created a task are left out
-- of the index. `at` is the due date where there is one, and otherwise when the task was
-- last touched, so that undated tasks sort somewhere real instead of nowhere.
insert into search_index (type, key, account_id, title, body, at, category)
select 'task', task_id, account_id, title, nullif(trim(notes), ''),
       coalesce(due_at, completed_at, updated_at), 1
from task;

insert into search_index (type, key, account_id, title, body, at, category)
select 'photo', id::text, account_id, title, description, taken_at, 1
from photo;

insert into search_index (type, key, account_id, title, body, at, category)
select 'event', source_file || ':' || uid || ':' || recurrence_id, account_id,
       summary, coalesce(description, '') || ' ' || coalesce(location, ''),
       starts_at, 1
from calendar_event;

-- Keyed on the resolved identity, not on the digest of the card, which changes with every
-- edit.
insert into search_index (type, key, account_id, title, body, at, category)
select 'contact', group_name || ':' || contact_key, account_id,
       full_name, coalesce(note, '') || ' ' || coalesce(organizations::text, ''),
       null, 2
from contact;

-- Voicemail transcripts and SMS bodies are separate kinds of text worth finding.
insert into search_index (type, key, account_id, title, body, at, category)
select 'voicemail', source_file, account_id,
       coalesce(contact_name, contact_number), transcript, started_at, 3
from voice_record where transcript is not null;

insert into search_index (type, key, account_id, title, body, at, category)
select 'sms', source_file || ':' || seq, account_id,
       coalesce(sender_name, sender_number), text, sent_at, 3
from voice_message where text is not null;

insert into search_index (type, key, account_id, title, body, at, category)
select 'place', id::text, account_id, name, address,
       to_timestamp(start_epoch), 4
from place_visit where name is not null;

insert into search_index (type, key, account_id, title, body, at, category)
select 'browse', encode(url_md5, 'hex') || ':' || ts_epoch, account_id,
       title, url, ts, 4
from chrome_history;

insert into search_index (type, key, account_id, title, body, at, category)
select 'video', channel_id, account_id, title, description, subscribed_at, 2
from youtube_subscription;

-- Saved and labeled places from Maps. Category 2 (saved), not 4 (visited):
-- saving a place is an intention, not a visit.
insert into search_index (type, key, account_id, title, body, at, category)
select 'saved_place', source || ':' || name || ':' || coalesce(lat::text,'') ||
       ',' || coalesce(lng::text,''), account_id,
       coalesce(business_name, name), address, published_at, 2
from saved_place;

-- Category 1 (created): a review is something you wrote.
insert into search_index (type, key, account_id, title, body, at, category)
select 'review', coalesce(published_at::text,'') || ':' ||
       coalesce(lat::text,'') || ',' || coalesce(lng::text,''), account_id,
       coalesce(business_name, address), comment, published_at, 1
from place_review;

-- Category 3 (received): the camera said so. There is no text beyond the kind of alert.
insert into search_index (type, key, account_id, title, body, at, category)
select 'nest', device_id || ':' || extract(epoch from notified_at)::text || ':' ||
       notification_type, account_id,
       replace(notification_type, '_', ' '), null, notified_at, 3
from nest_notification;

insert into search_index (type, key, account_id, title, body, at, category)
select 'hangout', event_id, account_id, event_type, text, sent_at, 1
from hangouts_event where text is not null;

commit;

analyze search_index;
