"""My Activity: HTML pages for most services, JSON for Gemini Apps."""
import json

import pytest
from conftest import context, epoch

from googlocal.handlers import IGNORE, activity, resolve
from googlocal.handlers.activity import iter_cells, parse_cell
from googlocal.targets import ACTIVITY

CELL = ('<div class="outer-cell mdl-cell"><div class="mdl-grid"><div class="header-cell mdl-cell">'
        '<p class="mdl-typography--title">{header}<br></p></div>'
        '<div class="content-cell mdl-cell mdl-typography--body-1">Searched for&nbsp;'
        '<a href="https://www.google.com/search?q=x">{title}</a><br>Jul 4, 2019, 12:00:00\u202fPM EDT<br>{more}</div>'
        '<div class="content-cell mdl-cell mdl-typography--body-1 mdl-typography--text-right"></div>'
        '<div class="content-cell mdl-cell mdl-typography--caption">'
        '<b>Products:</b><br>&emsp;{header}<br></div></div></div>')


def _cell(title="kites", header="Search", more=""):
    return CELL.format(title=title, header=header, more=more)


def test_a_cell_s_fields():
    row = parse_cell(_cell())
    assert (row["header"], row["action"], row["title"], row["title_url"], row["ts_epoch"], row["products"]) == (
        "Search", "Searched for", "kites", "https://www.google.com/search?q=x", epoch(2019, 7, 4, 16), '["Search"]')
    assert parse_cell(_cell("Kites &amp; Boats"))["title"] == "Kites & Boats"


def test_no_cell_is_lost_where_two_reads_meet(tmp_path):
    p = tmp_path / "MyActivity.html"
    p.write_text("<html><body>" + _cell() * 400 + "</body></html>")
    assert len(list(iter_cells(p))) == 400


@pytest.mark.parametrize("directory, header, stored", [
    ("Images", "Images", ("Image Search", "Image Search")),
    ("Image Search", "Images", ("Image Search", "Image Search")),
    ("Image Search", "Image Search", ("Image Search", "Image Search")),
    ("Ads", "Images", ("Ads", "Images")),               # an advertiser, not the service
])
def test_a_renamed_service_keeps_one_name(tmp_path, directory, header, stored):
    p = tmp_path / "MyActivity.html"
    p.write_text(_cell(header=header) + "</body>")
    [row] = activity.parse_my_activity(p, context(f"My Activity/{directory}/MyActivity.html"))
    assert (row["activity_product"], row["header"]) == stored


# -- a conversation with Search's AI Mode follows the entry's timestamp

Q = "<p><strong>Your prompt:</strong><br>%s</p>"
A = "<p><strong>Search&#39;s response:</strong><br>%s</p>"


def _turns(more):
    details = json.loads(parse_cell(_cell(more=more))["details"] or "{}")
    return [(t["from"], t["text"]) for t in details.get("conversation", [])]


def test_every_question_and_answer_is_kept_in_order():
    assert _turns(Q % "best kites" + A % "Try a box kite.</p><p><strong>Why:</strong> they &amp; last."
                  + Q % "and for<br>beaches?" + A % "The same again.") == [
        ("Your prompt", "best kites"), ("Search's response", "Try a box kite.\nWhy: they & last."),
        ("Your prompt", "and for\nbeaches?"), ("Search's response", "The same again.")]


def test_a_question_ends_with_its_paragraph():
    assert _turns(Q % "best kites" + "<p><strong>A new label:</strong><br>text</p>") == [("Your prompt", "best kites")]
    assert _turns("") == []


# -- Gemini Apps

PROMPT = {"header": "Gemini Apps", "title": "Prompted name three\nblue animals", "time": "2016-01-02T03:04:05.678Z",
          "products": ["Gemini Apps"], "activityControls": ["Gemini Apps Activity"],
          "safeHtmlItem": [{"html": "<p>Whale, jay, dragon.</p>"}], "attachedFiles": ["animals.pdf"]}


def _gemini(tmp_path, *records):
    p = tmp_path / "MyActivity.json"
    p.write_text(json.dumps(records))
    return list(activity.parse_gemini_json(p, context("My Activity/Gemini Apps/MyActivity.json")))


def test_the_prompt_is_kept_whole_and_the_answer_beside_it(tmp_path):
    [row] = _gemini(tmp_path, {**PROMPT, "somethingNew": 7})
    assert row["action"] == PROMPT["title"] and row["ts_epoch"] == epoch(2016, 1, 2, 3, 4, 5)
    assert json.loads(row["details"]) == {"somethingNew": 7, **{
        k: PROMPT[k] for k in ("activityControls", "safeHtmlItem", "attachedFiles")}}
    assert {*ACTIVITY.revisable, *ACTIVITY.attrition} <= set(row)


def test_one_bad_record_costs_one_record(tmp_path):
    out = _gemini(tmp_path, PROMPT, {"title": "Prompted x"}, {**PROMPT, "titleUrl": "https://example.com"}, PROMPT)
    assert [isinstance(r, Exception) for r in out] == [False, True, True, False]


def test_a_json_page_of_any_other_service_is_reported_not_skipped():
    assert resolve("my_activity", "Search/MyActivity.html") is activity.parse_my_activity
    assert resolve("my_activity", "Gemini Apps/MyActivity.json") is activity.parse_gemini_json
    assert resolve("my_activity", "Search/MyActivity.json") is None
    assert resolve("my_activity", "Gemini Apps/MyActivity.xml") is None
    for attachment in ("photo.png", "notes.txt", "no extension", "data.json", "page.html"):
        assert resolve("my_activity", f"Gemini Apps/{attachment}") is IGNORE
