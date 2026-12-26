"""What makes two records the same one, for the products where Google gives no id."""
import pytest

NBSP = "\xa0"


# -- activity: the verb and the link, or the whole text where there is no link

def _activity(conn, header, action, title, url):
    return conn.execute("""
        insert into activity (account_id, ts_epoch, activity_product, header, action, title, title_url,
                              first_export_id, last_export_id, export_ts)
        values (1, -1 - (random()*1e9)::bigint, 'T', %s, %s, %s, %s,
                (select min(id) from export), (select min(id) from export), now())
        returning identity_md5""", (header, action, title, url)).fetchone()[0]


def test_a_link_signed_anew_is_the_same_activity(conn):
    u = "https://www.google.com/url?q=example&usg="
    assert _activity(conn, "Help", "Visited", "x", u + "AAAA") == _activity(conn, "Help", "Visited", "x", u + "BBBB")


def test_a_relabelled_place_is_the_same_activity(conn):
    u = "https://www.google.com/maps/@48.8583701,2.2944813,900m"
    assert _activity(conn, "Maps", "", "Viewed area around Paris", u) == \
        _activity(conn, "Maps", "", "Viewed area around the Eiffel Tower", u)


def test_a_renamed_item_is_the_same_purchase(conn):
    u = "https://play.google.com/store/apps/details?id=com.example.kites"
    assert _activity(conn, "Google Play Store", f"Started to purchase{NBSP}Kites", "", u) == \
        _activity(conn, "Google Play Store", f"Started to purchase{NBSP}Kites+", "", u)


def test_a_search_and_a_visit_to_the_same_page_are_two(conn):
    u = "https://play.google.com/store/apps/details?id=com.example.kites"
    assert _activity(conn, "Google Play Store", "Searched for", "kites", u) != \
        _activity(conn, "Google Play Store", "Visited", "Kites", u)


def test_two_searches_without_a_link_are_two(conn):
    assert _activity(conn, "Ads", f"Searched for{NBSP}paper boats", "", None) != \
        _activity(conn, "Ads", f"Searched for{NBSP}paper hats", "", None)


# -- contacts: the name within a group, unless the addresses say two people
#
# Two rows for one person can be merged later. One row made of two people cannot be
# taken apart again. So a doubtful pair stays two.

def _contact(conn, card, email, name="Robin Probe"):
    conn.execute("""
        insert into contact (account_id, group_name, full_name, vcard_md5, emails, raw,
                             first_export_id, last_export_id, export_ts)
        values (1, 'My Contacts', %s, decode(md5(%s), 'hex'), %s::jsonb, %s,
                (select min(id) from export), (select min(id) from export), now())
        on conflict (account_id, group_name, contact_key) do update set raw = excluded.raw""",
                 (name, card, f'[{{"value":"{email}"}}]', f"BEGIN:VCARD {card}"))


def _count(conn, table):
    return conn.execute(f"select count(*) from {table}").fetchone()[0]


def test_an_edited_card_merges(conn):
    before = _count(conn, "contact")
    _contact(conn, "card, first version", "probe@example.com")
    _contact(conn, "card, second version", "probe@example.com")
    assert _count(conn, "contact") == before + 1


def test_two_people_sharing_a_name_stay_two(conn):
    before = _count(conn, "contact")
    _contact(conn, "one", "probe@example.com")
    _contact(conn, "other", "different@example.com")
    assert _count(conn, "contact") == before + 2


def test_a_contact_without_a_name_is_known_by_its_card(conn):
    _contact(conn, "nameless", "nameless@example.com", name=None)
    [(key,)] = conn.execute("select contact_key from contact where full_name is null").fetchall()
    assert key.startswith("m:")


# -- Keep: the creation time, where the export has one
#
# The file is named after the note's title, so it is renamed when the note is edited.

def _note(conn, file, created, title="t"):
    conn.execute("""
        insert into keep_note (account_id, source_file, created_usec, title,
                               first_export_id, last_export_id, export_ts)
        values (1, %s, %s, %s, (select min(id) from export), (select min(id) from export), now())
        on conflict (account_id, note_key) do update set title = excluded.title""", (file, created, title))


def test_a_renamed_note_merges(conn):
    _note(conn, "Kites.json", 1_400_000_000_000_001)
    before = _count(conn, "keep_note")
    _note(conn, "Kites and boats.json", 1_400_000_000_000_001)
    assert _count(conn, "keep_note") == before


def test_an_older_export_without_the_creation_time_merges_too(conn):
    _note(conn, "Kites.json", 1_400_000_000_000_001)
    before = _count(conn, "keep_note")
    _note(conn, "Kites.json", None)
    assert _count(conn, "keep_note") == before


def test_a_new_note_is_a_new_row(conn):
    before = _count(conn, "keep_note")
    _note(conn, "New.json", 1_400_000_000_000_002)
    assert _count(conn, "keep_note") == before + 1


@pytest.mark.parametrize("table, key", [("contact", "contact_key"), ("keep_note", "note_key")])
def test_every_row_has_an_identity(conn, table, key):
    assert conn.execute(f"select count(*) from {table} where {key} is null").fetchone()[0] == 0
