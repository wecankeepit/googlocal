"""Tables read out of documents that `ingest` has already landed whole.

Saved places, reviews and Nest alerts arrive inside JSON documents, which are kept
in `raw_document`. These statements copy their records into typed tables. They run
at the end of every ingest, over every document held, and are idempotent: a record
already present is replaced only by one from a newer export.
"""

from __future__ import annotations

import sys

import psycopg

# Two spellings of a place exist: lower-case `name`/`address`, and `Title` with a
# nested `Location`. `source` is the file name, such as "Saved Places.json".
SAVED_PLACE = """
insert into saved_place (account_id, source, name, lat, lng, address, business_name,
                         country_code, maps_url, published_at, updated_at, properties,
                         first_export_id, last_export_id, export_ts)
select distinct on (account_id, source, name, lat, lng) *
from (
  select r.account_id,
         regexp_replace(r.relpath, '^.*/', '')                  as source,
         coalesce(f->'properties'->>'name', f->'properties'->>'Title') as name,
         (f->'geometry'->'coordinates'->>1)::double precision   as lat,
         (f->'geometry'->'coordinates'->>0)::double precision   as lng,
         coalesce(f->'properties'->>'address',
                  f->'properties'->'Location'->>'Address')      as address,
         f->'properties'->'Location'->>'Business Name'          as business_name,
         f->'properties'->'Location'->>'Country Code'           as country_code,
         f->'properties'->>'Google Maps URL'                    as maps_url,
         (f->'properties'->>'Published')::timestamptz           as published_at,
         (f->'properties'->>'Updated')::timestamptz             as updated_at,
         f->'properties'                                        as properties,
         r.first_export_id, r.last_export_id, r.export_ts
  from raw_document r
  cross join lateral jsonb_array_elements(r.doc->'features') as f
  where r.doc->>'type' = 'FeatureCollection'
    and coalesce(f->'properties'->>'name', f->'properties'->>'Title') is not null
) s
order by account_id, source, name, lat, lng, export_ts desc
on conflict (account_id, source, name, lat, lng) do update set
  address = coalesce(excluded.address, saved_place.address),
  business_name = coalesce(excluded.business_name, saved_place.business_name),
  country_code = coalesce(excluded.country_code, saved_place.country_code),
  maps_url = coalesce(excluded.maps_url, saved_place.maps_url),
  published_at = coalesce(excluded.published_at, saved_place.published_at),
  updated_at = excluded.updated_at, properties = excluded.properties,
  last_export_id = excluded.last_export_id, export_ts = excluded.export_ts
where excluded.export_ts > saved_place.export_ts
"""

# The publication instant with the position is the identity: it survives an edit.
PLACE_REVIEW = """
insert into place_review (account_id, business_name, address, country_code, lat, lng,
                          star_rating, comment, published_at, maps_url, properties,
                          first_export_id, last_export_id, export_ts)
select distinct on (account_id, published_at, lat, lng) *
from (
  select r.account_id,
         f->'properties'->'Location'->>'Business Name'          as business_name,
         f->'properties'->'Location'->>'Address'                as address,
         f->'properties'->'Location'->>'Country Code'           as country_code,
         (f->'geometry'->'coordinates'->>1)::double precision   as lat,
         (f->'geometry'->'coordinates'->>0)::double precision   as lng,
         nullif(f->'properties'->>'Star Rating', '')::smallint  as star_rating,
         f->'properties'->>'Review Comment'                     as comment,
         nullif(f->'properties'->>'Published', '')::timestamptz as published_at,
         f->'properties'->>'Google Maps URL'                    as maps_url,
         f->'properties'                                        as properties,
         r.first_export_id, r.last_export_id, r.export_ts
  from raw_document r
  cross join lateral jsonb_array_elements(r.doc->'features') as f
  where r.product_id = 'local_actions' and r.relpath like '%Reviews.json'
) s
order by account_id, published_at, lat, lng, export_ts desc
on conflict (account_id, published_at, lat, lng) do update set
  business_name = coalesce(excluded.business_name, place_review.business_name),
  address = coalesce(excluded.address, place_review.address),
  country_code = coalesce(excluded.country_code, place_review.country_code),
  star_rating = excluded.star_rating, comment = excluded.comment,
  maps_url = coalesce(excluded.maps_url, place_review.maps_url),
  properties = excluded.properties,
  last_export_id = excluded.last_export_id, export_ts = excluded.export_ts
where excluded.export_ts > place_review.export_ts
"""

NEST_NOTIFICATION = """
insert into nest_notification (account_id, device_id, notified_at, notification_type,
                               first_export_id, last_export_id, export_ts)
select distinct on (account_id, device_id, notified_at, notification_type) *
from (
  select r.account_id,
         e->>'deviceId'                             as device_id,
         to_timestamp((e->>'timestamp')::numeric)   as notified_at,
         e->>'notificationType'                     as notification_type,
         r.first_export_id, r.last_export_id, r.export_ts
  from raw_document r
  cross join lateral jsonb_array_elements(
    case when jsonb_typeof(r.doc) = 'array' then r.doc else '[]' end) as e
  where r.product_id = 'nest' and r.relpath like '%notifications.jsonl'
    and e ? 'deviceId' and e ? 'timestamp' and e ? 'notificationType'
) s
order by account_id, device_id, notified_at, notification_type, export_ts desc
on conflict (account_id, device_id, notified_at, notification_type) do nothing
"""


def refresh(conn) -> None:
    for statement in (SAVED_PLACE, PLACE_REVIEW, NEST_NOTIFICATION):
        try:
            with conn.cursor() as cur:
                cur.execute(statement)
            conn.commit()
        except psycopg.DataError as e:
            # The documents are safe in raw_document; only the copy is missing.
            conn.rollback()
            print(f"  {statement.split()[2]} not refreshed: {e}", file=sys.stderr)
