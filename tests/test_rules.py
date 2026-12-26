"""Which handler gets which file. A file nothing claims must stay visible as unhandled;
`IGNORE` is for what is known and not wanted."""
import pytest

from googlocal.handlers import IGNORE, JSON_WITH_COMPANIONS, RAW_JSON_PRODUCTS, chrome, fi, rawjson, resolve, youtube
from googlocal.handlers.registry import rules
from googlocal.ingest import TARGETS

JSON, CSV, TEXT, PAGE = (rawjson.parse_json_document, rawjson.parse_csv_document,
                         rawjson.parse_text_document, rawjson.parse_html_document)
LANDS = [
    ("calendar", "meet_settings.json", JSON),
    ("alerts", "ALERTS-SUBSCRIPTIONS.JSON", JSON),
    ("blogger", "Blogs/Test Blog/theme-classic.html", TEXT),
    ("books", "Example Book/Example Book(1).html", PAGE),
    ("checkin", "Device-1000000000000000001.html", PAGE),
    ("discover", "Not Interested Setting.csv", CSV),
    ("google_account", "sam.ChangeHistory.html", PAGE),
    ("news", "followed_topics.txt", TEXT),
    ("save", "Default list(1).csv", CSV),
    ("chrome", "History.json", chrome.parse_history),
    ("chrome", "Device Information.json", JSON),
    ("chrome", "Settings.json", JSON),
    ("chrome", "Reading List.html", PAGE),
    ("corto", "Conversation History/conversation_1000000000.txt", TEXT),
    ("earth", "Maps/x.kml", rawjson.parse_kmz_document),
    ("fi", "Content/Voicemails V1/Voicemail.2016.01.02 03.04.05 Z.mp3", fi.parse_voicemail),
    ("fi", "User Info V1/GoogleFi.UserInfo.Records.txt", TEXT),
    ("gemini", "gemini_gems_data.html", PAGE),
    ("google_one", "Redeemed Benefits.html", PAGE),
    ("google_pay", "Google transactions/transactions_10000000001.csv", CSV),
    ("google_pay", "My Activity/My Activity.html", PAGE),
    ("notebooklm", "D/Artifacts/Quiz", rawjson.parse_sniffed_document),
    ("notebooklm", "D/Artifacts/x metadata.json", JSON),
    ("youtube", "history/watch-history.json", youtube.parse_history_json),
    ("youtube", "playlists/playlists(1).csv", youtube.parse_playlists_index),
    ("youtube", "playlists/Kites-videos(1).csv", youtube.parse_playlist_videos),
    ("youtube", "playlists/An older list.csv", youtube.parse_playlist),
    ("youtube", "subscriptions/subscriptions.csv", youtube.parse_subscriptions_csv),
    ("youtube", "messages/conversation_AbC.csv", CSV),
    ("youtube", "music (library and uploads)/music library songs.csv", CSV),
]
TEXTING = "Calls/+12065550123 - Text - 2016-01-02T03_04_05Z"


@pytest.mark.parametrize("product, path, handler", LANDS)
def test_a_file_reaches_a_handler_that_has_a_table(product, path, handler):
    assert resolve(product, path) is handler and handler in TARGETS


@pytest.mark.parametrize("product, path", [
    ("voice", TEXTING + "-1-1.jpg"), ("voice", TEXTING + "-1-1"),         # attachments, with a suffix or not
    ("youtube", "videos/clip.mp4"), ("youtube", "x/thumb.jpg"),
    ("youtube", "music (library and uploads)/A song"),
    ("blogger", "Blogs/x/theme-classic"), ("notebooklm", "D/Artifacts/Deck/Deck_-_Slide_3")])
def test_a_file_known_and_not_wanted(product, path):
    assert resolve(product, path) is IGNORE


@pytest.mark.parametrize("product, path", [
    ("voice", "Calls/notes"), ("voice", TEXTING), ("chrome", "Something New.json"),
    ("calendar", "other_settings.json"), ("fi", "Content/Voicemails V1/clip.wav"),
    ("youtube", "my-comments/my-comments.html"), ("youtube", "something new/data.json"),
    (None, "x.json")])
def test_a_file_nothing_claims_stays_visible(product, path):
    assert resolve(product, path) is None


def test_every_handler_in_the_table_has_somewhere_to_put_its_rows():
    assert not {r.handler for r in rules() if r.handler is not IGNORE and r.handler not in TARGETS}


def test_companions_belong_to_products_that_land_json():
    """These products' other files are ignored as companions of their JSON."""
    assert set(JSON_WITH_COMPANIONS) <= set(RAW_JSON_PRODUCTS)
