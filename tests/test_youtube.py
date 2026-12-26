"""YouTube's history as JSON, and playlists as an index with one file of videos each."""
import pytest
from conftest import context, epoch

from googlocal.handlers import youtube
from googlocal.targets import YOUTUBE_SUBSCRIPTION_CSV


def _history(title, url="https://www.youtube.com/x", **more):
    return youtube.history_row_from_json({"header": "YouTube", "title": title, "titleUrl": url,
                                          "time": "2016-01-02T03:04:05.900Z", **more})


def test_the_verb_is_split_from_the_title():
    row = _history("Watched Kites & Boats", subtitles=[{"name": "An Example Channel", "url": "u"}])
    assert (row["action"], row["title"], row["ts_epoch"]) == ("Watched", "Kites & Boats", epoch(2016, 1, 2, 3, 4, 5))
    assert row["source_format"] == "json" and "An Example Channel" in row["details"]
    row = _history("Searched for paper boats")
    assert (row["action"], row["title"]) == ("Searched for", "paper boats")


@pytest.mark.parametrize("title", ["Watched a video that has been removed", "Used Shorts creation tools"])
def test_without_a_link_the_whole_title_is_the_action(title):
    row = _history(title, url=None)
    assert (row["action"], row["title"], row["title_url"]) == (title, None, None)


INDEX = """Playlist ID,Playlist Title (Original),Playlist Create Timestamp,Playlist Update Timestamp,Playlist Visibility
PLnew,Kites,2016-02-01T10:00:00+00:00,2016-09-01T10:00:00+00:00,Private
PLold,Kites,2014-02-01T10:00:00+00:00,2015-09-01T10:00:00+00:00,Private
PLsong,Songs you don't know,2016-03-01T10:00:00+00:00,,Private
"""


def _videos(tmp_path, name, *times):
    folder = tmp_path / "YouTube and YouTube Music" / "playlists"
    folder.mkdir(parents=True)
    (folder / "playlists.csv").write_text(INDEX)
    (folder / name).write_text("Video ID,Playlist Video Creation Timestamp\n"
                               + "".join(f"video{i},{t}\n" for i, t in enumerate(times)))
    return list(youtube.parse_playlist_videos(folder / name, context(f"playlists/{name}")))


def test_two_playlists_of_one_title_are_told_apart_by_their_first_moment(tmp_path):
    rows = _videos(tmp_path, "Kites-videos.csv", "2016-08-01T10:00:00+00:00", "2016-02-01T10:00:00+00:00")
    assert [r["playlist_id"] for r in rows] == ["PLnew", "PLnew"]


def test_if_that_does_not_tell_nothing_is_guessed(tmp_path):
    [err] = _videos(tmp_path, "Kites-videos(1).csv", "2013-01-01T00:00:00+00:00")
    assert isinstance(err, ValueError) and "not guessing" in str(err)


def test_a_title_changed_for_the_file_system_still_finds_its_playlist(tmp_path):
    [row] = _videos(tmp_path, "Songs you don_t know-videos.csv", "2016-03-01T10:00:00+00:00")
    assert row["playlist_id"] == "PLsong"


def test_the_csv_of_subscriptions_never_writes_the_count_it_does_not_have():
    t = YOUTUBE_SUBSCRIPTION_CSV
    assert "total_item_count" not in {*t.key, *t.attrition, *t.revisable}
