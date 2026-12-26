"""The timeline shows every dated record once, at its moment, to this computer only."""
import gzip
import http.client
import json
import re
import shutil
import struct
import subprocess
import threading
import time
from array import array
from http.server import ThreadingHTTPServer

import pytest

from googlocal import db
from googlocal import timeline as T
from googlocal.timeline_server import Handler

HTML = T.PAGE.read_text(encoding="utf-8")
HOUR = 3_600_000


def _decode(first, words):
    out, x = [], first
    for w in words:
        x += w
        if w != T.GAP:
            out.append(x)
    return out


def _streams(blob):
    raw = gzip.decompress(blob)
    n = struct.unpack("<I", raw[:4])[0]
    head, at = json.loads(raw[4:4 + n]), 4 + n
    assert at % 4 == 0
    for s in head["streams"]:
        yield s, _decode(s["first"], array("I", raw[at:at + 4 * s["words"]]))
        at += 4 * s["words"]
    assert at == len(raw)


def test_gaps_survive_whatever_their_length():
    times = [-10**13, -10**13, 0, 1, T.GAP + 1, 2 * T.GAP + 5, 10**13]
    n, first, words = T.encode(times)
    assert n == len(times) and _decode(first, words) == times
    assert T.encode([]) == (0, 0, array("I"))


def test_every_kind_has_its_own_star_colour():
    tint = json.loads(re.search(r"TINT=(\{.*?\})", HTML)[1])
    assert {s.kind for s in T.STREAMS} == set(tint) and len(set(tint.values())) == len(tint)
    assert len({s.id for s in T.STREAMS}) == len(T.STREAMS)


def test_links_only_go_to_web_pages():
    assert T._safe_link("javascript:alert(1)") is None and T._safe_link(None) is None
    assert T._safe_link("https://example.com/a") == "https://example.com/a"
    assert T._safe_link("gmail:<a+b@example.com>").endswith("rfc822msgid%3Aa%2Bb%40example.com")


def test_timed_and_all_day_events_share_the_table_without_loss(conn):
    timed, all_day = (next(s for s in T.STREAMS if s.id == i) for i in ("event", "allday"))
    assert conn.execute(f"select count(*) = count(*) filter (where {timed.where})"
                        f" + count(*) filter (where {all_day.where}) from calendar_event").fetchone()[0]


@pytest.mark.parametrize("s", T.STREAMS, ids=lambda s: s.id)
def test_an_hour_lists_the_records_its_stars_stand_for(conn, s):
    row = conn.execute(f"select {T._wall(s.when)} from {s.table} where {s.where} and ({s.when}) is not null"
                       " limit 1").fetchone()
    if row is None:
        pytest.skip("the sample has none")
    hour = row[0] // HOUR * HOUR
    want = conn.execute(f"select count(*) from {s.table} where {s.where} and {T._wall(s.when)} >= %s"
                        f" and {T._wall(s.when)} < %s", (hour, hour + HOUR)).fetchone()[0]
    rows = T.records(conn, hour, hour + HOUR, {s.id})
    assert len(rows) == want and rows == sorted(rows, key=lambda r: r["t"]) and all(r["title"] for r in rows)
    if s.all_day:                                             # in every hour of its day, and in no other
        def there(h):
            return any(r["t"] == row[0] for r in T.records(conn, h, h + HOUR, {s.id}))
        assert there(row[0] + 23 * HOUR) and not there(row[0] + 24 * HOUR)


def test_absurd_ranges_are_answered(conn):
    assert T.records(conn, -4e20, 3e110, {"task"}) and T.records(conn, 5, 5, {"task"}) == []


@pytest.fixture
def get(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "CACHE", tmp_path / "new folder" / "t.gz")
    monkeypatch.setattr(T.build, "__defaults__", (T.CACHE,))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def ask(path, **headers):
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_port, timeout=10)
        c.request("GET", path, headers={k.replace("_", "-"): v for k, v in headers.items()})
        r = c.getresponse()
        return r.status, r.headers, r.read()
    yield ask
    httpd.shutdown()
    httpd.server_close()


def test_the_file_holds_every_time_and_is_private(sample, get):
    assert get("/timeline/data")[0] == 202                    # being built
    for _ in range(100):
        code, _, blob = get("/timeline/data")
        if code == 200:
            break
        time.sleep(0.1)
    streams = {s["id"]: (s, times) for s, times in _streams(blob)}
    assert all(len(t) == s["count"] and t == sorted(t) for s, t in streams.values())
    assert streams["mail"][0]["count"] == 90 and sum(len(t) for _, t in streams.values()) == 622
    assert T.CACHE.stat().st_mode & 0o077 == 0


def test_records_are_served(sample, get):
    code, headers, body = get("/timeline/records?from=-1e15&to=1e15&kinds=mail,photo")
    rows = json.loads(body)
    assert code == 200 and headers["Content-Type"] == "application/json" and len(rows) == 130
    assert set(rows[0]) == {"t", "one", "allDay", "title", "text", "link"}


def test_only_this_page_may_ask(get, monkeypatch):
    monkeypatch.setattr(T, "data", lambda _: None)
    assert get("/timeline", Host="evil.example")[0] == 404 and get("/other")[0] == 404
    for site in ("cross-site", "same-site"):
        assert get("/timeline/records?from=0&to=1&kinds=mail", Sec_Fetch_Site=site)[0] == 403
    assert get("/timeline/records?from=nan&to=1&kinds=mail")[0] == 400
    code, headers, body = get("/")
    nonce = re.search(rb'nonce="([^"]+)"', body)[1].decode()
    assert code == 200 and f"script-src 'nonce-{nonce}'" in headers["Content-Security-Policy"]
    assert b"__NONCE__" not in body and "Access-Control-Allow-Origin" not in headers


def test_a_failure_says_its_kind_and_no_more(get, monkeypatch):
    def broken():
        raise RuntimeError("a detail that is nobody's business")
    monkeypatch.setattr(db, "connect", broken)
    code, _, body = get("/timeline/records?from=0&to=1&kinds=mail")
    assert code == 500 and b"RuntimeError" in body and b"detail" not in body


def test_records_reach_the_page_as_text_never_as_markup():
    assert not re.search(r"innerHTML|insertAdjacentHTML|document\.write|outerHTML|\beval\(", HTML)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_every_moment_has_one_place_in_the_sky():
    """The page's own arithmetic, run outside it: a place gives back the moment it was
    made from, no two moments share one, moments close in time are nearly always close in
    the sky (99 in 100 within 5 times the square root of the time between them),
    and the Big Bang and 10^100 years from now are both inside it."""
    maths = HTML[HTML.index("const S=1e3"):HTML.index("// ---------------------------------------------------------------- data")]
    out = subprocess.run(["node", "--input-type=module", "-e", maths + """
      const bad=[], near=[Date.UTC(2016,0,2,3,4,5,678),Date.UTC(1999,11,31,23,59,59,999),Date.UTC(2000,1,29),0,-1,T0,T0+WIN-1];
      for(const t of near){const [x,y]=place(t); if(timeAt(x,y)!==t)bad.push([t,'back',timeAt(x,y)])}
      let r=7; const next=()=>(r=(r*48271)%2147483647)/2147483647, seen=new Set; let far=0;
      for(let i=0;i<20000;i++){const t=T0+Math.floor(next()*(WIN-DAY)),[x,y]=[...place(t)]; if(timeAt(x,y)!==t)bad.push([t,'back']);
        const d=[1,1e3,HOUR,DAY][i%4],q=place(t+d); if(Math.hypot(q[0]-x,q[1]-y)>5*Math.sqrt(d))far++}
      if(far>200)bad.push([far,'far']);
      for(let t=near[0];t<near[0]+20000;t++){const q=place(t); seen.add(q[0]+' '+q[1])} if(seen.size!==20000)bad.push('shared');
      for(const t of [BANG,-1e9*YR,-1e4*YR,3e3*YR,1e12*YR,END]){const [x,y]=[...place(t)]; if(!(x>=0&&y>=0&&x<=SIDE&&y<=SIDE))bad.push([t,'outside',x/SIDE,y/SIDE]);
        const b=timeAt(x,y); if(Math.abs(toU(b)-toU(t))>1e-4)bad.push([t,'roughly back',b])}
      let last=-1; for(const t of [BANG,-1e9*YR,-1e6*YR,T0-1,T0,0,T0+WIN,1e6*YR,1e50*YR,END]){if(!(toU(t)>=last))bad.push([t,'order']); last=toU(t)}
      if(spanOf(0,0)!==END-BANG)bad.push('whole'); if(/undefined|NaN/.test(length(END-BANG)+length(1)+when(BANG,YR*1e9)+when(0,1)))bad.push('words');
      console.log(JSON.stringify(bad.slice(0,12)))"""], capture_output=True, text=True, timeout=60, check=False)
    assert out.returncode == 0, out.stderr[-800:]
    assert json.loads(out.stdout) == []
