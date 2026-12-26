"""Extraction keeps every file, even where Takeout gave two of them one name."""
import hashlib
import io
import tarfile
import zipfile

import pytest

from googlocal import cli
from googlocal.extract import dup_name, extract

FIT = "Fit/All Data/derived_com.google.distance.delta_example_from_activ.json"
MBOX = "All mail Including Spam and Trash.mbox"
ARCHIVE = "00000000-0000-4000-8000-000000000001"


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _tgz(path, *files, dirs=()):
    with tarfile.open(path, "w:gz") as tar:
        for d in dirs:
            entry = tarfile.TarInfo("Takeout/" + d)
            entry.type = tarfile.DIRTYPE
            tar.addfile(entry)
        for rel, data in files:
            entry = tarfile.TarInfo("Takeout/" + rel)
            entry.size, entry.mtime = len(data), 1_500_000_000
            tar.addfile(entry, io.BytesIO(data))
    return path


def _index(files):
    return "archive_browser.html", (f"<div>{ARCHIVE}</div><div>Archive for sam@example.com</div>"
                                    "<h2>Products in Archive (1)</h2><div>Voice</div>"
                                    f"<div>{files:,} files, 3 MB</div>").encode()


def test_dup_name_keeps_the_extension_so_the_same_rule_matches():
    assert dup_name(FIT, "ab" * 32) == FIT[:-5] + "__dupabababab.json"


def test_a_path_twice_in_one_part_keeps_both_versions(tmp_path):
    big, small, tree = b"{" + b"x" * 5000 + b"}", b"{}", tmp_path / "T"
    rep = extract([_tgz(tmp_path / "p.tgz", (FIT, big), (FIT, small), ("a.json", b"1"), ("a.json", b"1"))], tree)
    assert (tree / FIT).read_bytes() == big and (tree / dup_name(FIT, _sha(small))).read_bytes() == small
    assert rep["repeats"] == 1 and len(rep["collisions"]) == 1


def test_a_path_in_two_parts_keeps_both_versions(tmp_path):
    one, two, tree = b"<p>one</p>", b"<p>two</p>", tmp_path / "T"
    extract([_tgz(tmp_path / "a.tgz", ("x/n.html", one)), _tgz(tmp_path / "b.tgz", ("x/n.html", two))], tree)
    assert (tree / "x/n.html").read_bytes() == one and (tree / dup_name("x/n.html", _sha(two))).read_bytes() == two


def test_a_zip_part(tmp_path):
    with zipfile.ZipFile(tmp_path / "p.zip", "w") as z:
        z.writestr("Takeout/Keep/a.json", "{}")
    assert extract([tmp_path / "p.zip"], tmp_path / "T")["written"] == 1
    assert (tmp_path / "T/Keep/a.json").read_text() == "{}"


def test_a_tree_another_tool_extracted_gets_only_what_it_lost(tmp_path):
    big, small = b"B" * 900, b"s"
    part = _tgz(tmp_path / "p.tgz", (FIT, big), (FIT, small), ("ok.json", b"ok"))
    with tarfile.open(part) as t:
        t.extractall(tmp_path / "old", filter="data")
    tree = tmp_path / "old" / "Takeout"
    assert (tree / FIT).read_bytes() == small                             # the big one was lost
    rep = extract([part], tree)
    assert (tree / FIT).read_bytes() == small and (tree / dup_name(FIT, _sha(big))).read_bytes() == big
    assert rep["written"] == 1 and rep["already_there"] == 2
    assert extract([part], tree)["written"] == 0


def test_a_member_escaping_the_tree_is_refused(tmp_path):
    rep = extract([_tgz(tmp_path / "p.tgz", ("../../etc/x", b"no"), ("ok.json", b"{}"))], tmp_path / "T")
    assert rep["refused"] == ["Takeout/../../etc/x"] and not (tmp_path / "etc").exists()


def test_a_bare_mailbox_is_copied_and_the_download_left_alone(tmp_path):
    (tmp_path / MBOX).write_bytes(b"From x\n")
    assert extract([tmp_path / MBOX], tmp_path / "T")["bare"] == [MBOX]
    assert (tmp_path / "T" / MBOX).read_bytes() == (tmp_path / MBOX).read_bytes() == b"From x\n"


@pytest.mark.parametrize("said, complete", [(3, True), (2345, False)])
def test_the_count_in_google_s_index_must_match(tmp_path, said, complete):
    """Google counts an empty folder as a file."""
    part = _tgz(tmp_path / "p.tgz", ("Voice/a.html", b"a"), ("Voice/b.mp3", b"b"), _index(said),
                dirs=["Voice/empty folder"])
    rep = extract([part], tmp_path / "T")
    assert (tmp_path / "T/Voice/empty folder").is_dir() and rep["files"] == 3 and rep["index_files"] == said
    assert (rep["refused"] == []) is complete
    assert cli.main(["extract", str(part), "--to", str(tmp_path / "again")]) == (0 if complete else 3)


def test_a_character_some_disks_refuse_is_written_out(tmp_path):
    odd = "Drive/paper\u0e00boats.pdf"
    rep = extract([_tgz(tmp_path / "p.tgz", (odd, b"%PDF"))], tmp_path / "T")
    assert rep["renamed"] == [(odd, "Drive/paper[U+0E00]boats.pdf")]
    assert (tmp_path / "T/Drive/paper[U+0E00]boats.pdf").read_bytes() == b"%PDF"
