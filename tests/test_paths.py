"""Names on disk, and the products they stand for. A mistake here is silent: no error,
and no rows."""
import unicodedata

import pytest

from googlocal.paths import fold, nfc, on_disk, relpath
from googlocal.products import product_for_dir, product_for_root_file
from googlocal.scan import walk_root
from googlocal.structure import find_roots

GERMAN = "Meine Aktivitäten"


def test_a_decomposed_name_is_the_same_name():
    decomposed = unicodedata.normalize("NFD", GERMAN)
    assert decomposed != GERMAN and nfc(decomposed) == GERMAN
    assert product_for_dir(decomposed) == "my_activity"


def test_ampersand_and_underscore_are_equivalent():
    assert fold("Google Play Movies & TV") == fold("Google Play Movies _ TV")
    assert product_for_dir("Google Play Movies _ TV") == "play_movies"


@pytest.mark.parametrize("name, product", [
    ("Google My Business", "my_business"), ("Google Fi", "fi"), ("Location History", "location_history"),
    ("YouTube", "youtube"), ("Photos", "photos"), ("Some New Google Product", None)])
def test_a_folder_s_product(name, product):
    assert product_for_dir(name) == product


def test_a_mailbox_at_the_root_is_mail():
    assert product_for_root_file("All mail Including Spam and Trash-1_2.mbox") == "gmail"
    assert product_for_root_file("unrelated.zip") is None


def test_every_scanned_file_can_be_opened_by_its_stored_name(tmp_path):
    folder = tmp_path / "NotebookLM" / unicodedata.normalize("NFD", "Café")
    folder.mkdir(parents=True)
    (folder / unicodedata.normalize("NFD", "Señor Example.json")).write_text("{}")
    (tmp_path / "NotebookLM" / "Ünï.json").write_text("{}")
    (tmp_path / "NotebookLM" / "plain.json").write_text("{}")
    names = [r.relpath for r in walk_root(tmp_path)]
    assert "NotebookLM/Café/Señor Example.json" in names and len(names) == 3
    assert all(on_disk(tmp_path, n).read_text() == "{}" for n in names)


def test_a_missing_file_keeps_the_name_that_was_asked_for(tmp_path):
    assert on_disk(tmp_path, "NotebookLM/Café.json") == tmp_path / "NotebookLM/Café.json"
    assert relpath(tmp_path / "a" / "b.json", tmp_path) == "a/b.json"


def test_dot_files_are_counted_and_never_parsed(tmp_path):
    for name in ("Drive/Trash/.part", "Drive/.config/settings.json", "Drive/report.pdf", ".DS_Store"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"x")
    assert {r.relpath: r.disposition for r in walk_root(tmp_path)} == {
        "Drive/Trash/.part": "dotfile", "Drive/.config/settings.json": "dotfile",
        ".DS_Store": "dotfile", "Drive/report.pdf": "unhandled"}


# -- which folder is the archive

def _tree(tmp_path, *folders, name="Takeout", index=False):
    for f in folders:
        (tmp_path / name / f).mkdir(parents=True)
    if index:
        (tmp_path / name / "archive_browser.html").write_text("<html></html>")
    return [r.path.name for r in find_roots(tmp_path)]


def test_three_products_make_an_archive_whatever_its_name(tmp_path):
    assert _tree(tmp_path, "Keep", "Tasks", "Chrome", name="my export") == ["my export"]


def test_one_product_is_enough_with_google_s_own_index(tmp_path):
    assert _tree(tmp_path, "Timeline", "Something else", index=True) == ["Takeout"]


def test_one_product_is_enough_when_nothing_else_is_there(tmp_path):
    assert _tree(tmp_path, "Maps") == ["Takeout"]


def test_an_unknown_folder_without_the_index_is_not_an_archive(tmp_path):
    assert _tree(tmp_path, "Maps", "Holiday Photos") == []


def test_a_small_folder_not_named_takeout_is_not_an_archive(tmp_path):
    assert _tree(tmp_path, "Maps", name="Backups", index=True) == []
