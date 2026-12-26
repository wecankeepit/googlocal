"""Files kept whole: JSON with its oddities, maps, files without an extension, voicemails."""
import json
import zipfile

import pytest
from conftest import context

from googlocal.handlers import fi, rawjson
from googlocal.handlers.rawjson import _csv_quoted_json


def _json(tmp_path, data, name="x.json"):
    (tmp_path / name).write_bytes(data)
    return list(rawjson.parse_json_document(tmp_path / name, context(f"Google Pay/{name}")))


def test_google_s_prefix_is_removed_from_the_start_only(tmp_path):
    [row] = _json(tmp_path, b")]}'\n{\n}")
    assert row["doc"] == "{}" and row["doc_kind"] == "object"
    [row] = _json(tmp_path, b'{"a": ")]}\'"}')
    assert row["doc"] == '{"a":")]}\'"}'
    [err] = _json(tmp_path, b'{"a": ")]}\'"}x')
    assert isinstance(err, Exception)


def test_an_empty_file_is_recorded_and_no_failure(tmp_path):
    [row] = _json(tmp_path, b"\n")
    assert row["element_count"] == 0 and row["doc"] == "null"


# Nest writes each line as a JSON object inside a quoted CSV field.
LINE = b'"{""log_time"":""2016-01-02T03:04:05"",""id"":""USER_EXAMPLE"",""payload"":{}}"'
#: ... and a JSON string inside that, escaped once too often.
TWICE = (b'"{""log_time"":""2016-01-02T03:04:05"",""screens"":""[{\\\\""key\\\\"":1,\\\\""value\\\\"":'
         b'\\\\""blue\\\\""}]"",""version"":""\\\\""1.0\\\\""""}"')


def test_nest_s_lines(tmp_path):
    assert _csv_quoted_json(LINE) == {"log_time": "2016-01-02T03:04:05", "id": "USER_EXAMPLE", "payload": {}}
    twice = _csv_quoted_json(TWICE)
    assert twice["screens"] == '[{"key":1,"value":"blue"}]' and twice["version"] == '"1.0"'
    [row] = _json(tmp_path, LINE + b"\n" + LINE + b"\n", "t.jsonl")
    assert row["element_count"] == 2


@pytest.mark.parametrize("bad", [b'{"a": 1', b'"a","b"', b"plain text", b'"{not json}"'])
def test_other_malformed_lines_are_refused(bad):
    with pytest.raises(ValueError):          # orjson.JSONDecodeError is one
        _csv_quoted_json(bad)


def test_a_map_reads_the_same_zipped_or_not(tmp_path):
    kml = ('<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>Trip</name><Placemark><name>Pier</name>'
           "<Point><coordinates>1,2,0</coordinates></Point></Placemark></Document></kml>")
    (tmp_path / "a.kml").write_text(kml)
    with zipfile.ZipFile(tmp_path / "a.kmz", "w") as z:
        z.writestr("doc.kml", kml)
    [bare], [zipped] = (list(rawjson.parse_kmz_document(tmp_path / n, context("a"))) for n in ("a.kml", "a.kmz"))
    assert bare == zipped and json.loads(bare["doc"])["placemarks"][0]["name"] == "Pier"


@pytest.mark.parametrize("data, kind", [
    (b"<!DOCTYPE html><html><head><title>Quiz</title></head><body><p>Q1</p></body></html>", "html"),
    (b"# Notes\nline two\n", "text"), (b"\x89PNG\r\n\x1a\n\x00\x00", None)])
def test_without_an_extension_the_content_decides(tmp_path, data, kind):
    (tmp_path / "Quiz").write_bytes(data)
    [row] = rawjson.parse_sniffed_document(tmp_path / "Quiz", context())
    assert isinstance(row, ValueError) if kind is None else row["doc_kind"] == kind


VOICEMAIL = "Content/Voicemails V1/Voicemail.2016.01.02 03.04.05 Z.mp3"


def test_a_voicemail_is_its_bytes_and_the_moment_in_its_name(tmp_path):
    p = tmp_path / "v.mp3"
    p.write_bytes(b"ID3\x04" + b"\0" * 100)
    [row] = fi.parse_voicemail(p, context(VOICEMAIL))
    assert row["recorded_at"] == "2016-01-02T03:04:05+00:00" and row["audio"] == p.read_bytes()
    [err] = fi.parse_voicemail(p, context("Content/Voicemails V1/Voicemail.x.mp3"))
    assert isinstance(err, ValueError) and "name" in str(err)
    p.write_bytes(b"<html>not audio</html>")
    [err] = fi.parse_voicemail(p, context(VOICEMAIL))
    assert isinstance(err, ValueError) and "begins" in str(err)
    assert fi.is_mp3(b"\xff\xfb\x90\x00") and not fi.is_mp3(b"\xff\x00\x00\x00")
