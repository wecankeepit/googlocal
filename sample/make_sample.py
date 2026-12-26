#!/usr/bin/env python3
"""Write an invented Takeout folder, to try googlocal without anyone's data.

    python sample/make_sample.py sample-data

makes sample-data/Takeout for Sam Example, sam@example.com: about 600 records from 2012
to 2026, in the folders and file formats that Google writes. Everything in it is made up.
The places are landmarks. The same seed always writes the same bytes.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import random
import sys
from datetime import UTC, date, datetime, time, timedelta
from email.message import EmailMessage
from html import escape
from pathlib import Path
from urllib.parse import quote_plus

ME = ("Sam Example", "sam@example.com")
FRIENDS = [("Robin Sample", "robin@example.com"), ("Alex Placeholder", "alex@example.org"),
           ("Kim Testcase", "kim@example.net"), ("Jo Specimen", "jo@example.com"),
           ("Max Mockup", "max@example.org"), ("Lee Dummy", "lee@example.net")]
START, END = datetime(2012, 1, 1, tzinfo=UTC), datetime(2026, 6, 30, tzinfo=UTC)
#: When the invented export was made: the date of every file.
EXPORTED = datetime(2026, 7, 1, 12, tzinfo=UTC)

#: name, address, latitude, longitude
PLACES = [
    ("Eiffel Tower", "Paris, France", 48.8583701, 2.2944813),
    ("Sydney Opera House", "Sydney, Australia", -33.8567844, 151.2152967),
    ("Colosseum", "Rome, Italy", 41.8902102, 12.4922309),
    ("Golden Gate Bridge", "San Francisco, CA, USA", 37.8199286, -122.4782551),
    ("Statue of Liberty", "New York, NY, USA", 40.6892494, -74.0445004),
    ("Machu Picchu", "Cusco Region, Peru", -13.1631412, -72.5449629),
    ("Taj Mahal", "Agra, India", 27.1751448, 78.0421422),
    ("Big Ben", "London, UK", 51.5007292, -0.1246254),
    ("Christ the Redeemer", "Rio de Janeiro, Brazil", -22.951916, -43.2104872),
    ("Great Pyramid of Giza", "Giza, Egypt", 29.9792345, 31.1342019),
]
#: These stand without "the".
BARE = {"Machu Picchu", "Big Ben", "Christ the Redeemer"}
THINGS = ["paper boats", "purple pancakes", "talking teapots", "moon cheese", "square wheels",
          "sleepy robots", "invisible ink", "cloud painting", "left-handed kites", "singing cacti",
          "pocket volcanoes", "upside-down cake", "tiny umbrellas", "wooden dinosaurs"]
QUESTIONS = ["how to fold {}", "best museum of {}", "{} near me", "history of {}", "{} for beginners",
             "why do people like {}", "{} recipe", "weather for {}"]

rng = random.Random(2012)


def when(start: datetime = START, end: datetime = END) -> datetime:
    return start + timedelta(seconds=rng.randrange(int((end - start).total_seconds())))


def moments(n: int, start: datetime = START, end: datetime = END) -> list[datetime]:
    """n moments spread evenly over the years, each somewhere in its own share."""
    step = (end - start) / n
    return [when(start + i * step, start + (i + 1) * step) for i in range(n)]


def iso(t: datetime, unit: str = "milliseconds") -> str:
    return t.isoformat(timespec=unit).replace("+00:00", "Z")


def usec(t: datetime) -> int:
    return int(t.timestamp()) * 1_000_000


def e7(x: float) -> int:
    return round(x * 10**7)


def ident(n: int = 11) -> str:
    return "".join(rng.choices("abcdefghjkmnpqrstuvwxyz23456789", k=n))


def the(name: str) -> str:
    return name if name in BARE else f"the {name}"


def question() -> str:
    return rng.choice(QUESTIONS).format(rng.choice(THINGS))


class Takeout:
    def __init__(self, root: Path):
        self.root = root

    def text(self, rel: str, body: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8", newline="")

    def json(self, rel: str, doc) -> None:
        self.text(rel, json.dumps(doc, indent=2, ensure_ascii=False))

    def csv(self, rel: str, header: list[str], rows: list[list]) -> None:
        out = io.StringIO()
        csv.writer(out, lineterminator="\n").writerows([header, *rows])
        self.text(rel, out.getvalue())


def mail(t: Takeout) -> None:
    out = []
    for i, at in enumerate(moments(90)):
        friend, sent = rng.choice(FRIENDS), rng.random() < 0.3
        thing = rng.choice(THINGS)
        m = EmailMessage()
        m["X-GM-THRID"] = str(1000 + i)
        m["X-Gmail-Labels"] = "Sent" if sent else rng.choice(["Inbox", "Inbox,Important", "Archived"])
        m["Message-ID"] = f"<sample-{i}@mail.example.com>"
        m["Date"] = at.strftime("%a, %d %b %Y %H:%M:%S +0000")
        m["Subject"] = rng.choice(["About {}", "Your order of {}", "The {} club meets again",
                                   "Pictures of {}"]).format(thing)
        a, b = (ME, friend) if sent else (friend, ME)
        m["From"], m["To"] = f"{a[0]} <{a[1]}>", f"{b[0]} <{b[1]}>"
        m.set_content(f"Hello {b[0].split()[0]},\n\nthis is an invented message about {thing}. "
                      f"Meet me at {the(rng.choice(PLACES)[0])}.\n\n{a[0].split()[0]}\n")
        out.append(f"From {1000 + i}@xxx {at:%a %b %d %H:%M:%S} +0000 {at.year}\n{m.as_string()}\n")
    t.text("All mail Including Spam and Trash.mbox", "".join(out))


def activity(t: Takeout) -> None:
    def page(service: str, cells: list[tuple[str, str, str, datetime]]) -> str:
        body = "".join(
            '<div class="outer-cell mdl-cell mdl-cell--12-col mdl-shadow--2dp"><div class="mdl-grid">'
            '<div class="header-cell mdl-cell mdl-cell--12-col"><p class="mdl-typography--title">'
            f'{service}<br></p></div>'
            '<div class="content-cell mdl-cell mdl-cell--6-col mdl-typography--body-1">'
            f'{verb}\u00a0<a href="{escape(url)}">{escape(title)}</a><br>'
            f"{at:%b} {at.day}, {at.year}, {at.hour % 12 or 12}:{at:%M:%S %p} UTC<br></div>"
            '<div class="content-cell mdl-cell mdl-cell--6-col mdl-typography--body-1 '
            'mdl-typography--text-right"></div>'
            '<div class="content-cell mdl-cell mdl-cell--12-col mdl-typography--caption">'
            f"<b>Products:</b><br>&emsp;{service}<br></div></div></div>"
            for verb, title, url, at in cells)
        return ("<html><head><title>My Activity History</title></head><body><div class=\"mdl-grid\">"
                f"{body}</div></body></html>")

    searches = []
    for at in reversed(moments(70)):
        q = question()
        searches.append(("Searched for", q, "https://www.google.com/search?q=" + quote_plus(q), at))
    t.text("My Activity/Search/MyActivity.html", page("Search", searches))
    maps = []
    for at in reversed(moments(12)):
        name = rng.choice(PLACES)[0]
        maps.append(("Searched for", name, "https://www.google.com/maps/search/" + quote_plus(name), at))
    t.text("My Activity/Maps/MyActivity.html", page("Maps", maps))
    t.json("My Activity/Gemini Apps/MyActivity.json", [
        {"header": "Gemini Apps", "title": f"Prompted Tell me a story about {rng.choice(THINGS)}",
         "time": iso(at), "products": ["Gemini Apps"], "activityControls": ["Gemini Apps Activity"],
         "safeHtmlItem": [{"html": "<p>Once upon a time, in an invented land...</p>"}]}
        for at in reversed(moments(8, datetime(2024, 3, 1, tzinfo=UTC)))])


def youtube(t: Takeout) -> None:
    top = "YouTube and YouTube Music"
    watched = [(ident(), f"{rng.choice(THINGS).capitalize()}, part {i + 1}", at)
               for i, at in enumerate(moments(50))]
    t.json(f"{top}/history/watch-history.json", [
        {"header": "YouTube", "title": f"Watched {title}",
         "titleUrl": f"https://www.youtube.com/watch?v={video}",
         "subtitles": [{"name": "The Example Channel",
                        "url": "https://www.youtube.com/channel/UCexample0000000000000001"}],
         "time": iso(at), "products": ["YouTube"], "activityControls": ["YouTube watch history"]}
        for video, title, at in reversed(watched)])
    t.json(f"{top}/history/search-history.json", [
        {"header": "YouTube", "title": f"Searched for {q}",
         "titleUrl": "https://www.youtube.com/results?search_query=" + quote_plus(q),
         "time": iso(at), "products": ["YouTube"], "activityControls": ["YouTube search history"]}
        for at in reversed(moments(20)) for q in [question()]])
    t.json(f"{top}/subscriptions/subscriptions.json", [
        {"contentDetails": {"activityType": "all", "newItemCount": 0, "totalItemCount": 10 * (i + 1)},
         "etag": ident(), "id": ident(20), "kind": "youtube#subscription",
         "snippet": {"channelId": "UCexample0000000000000000", "title": f"All about {thing}",
                     "description": f"An invented channel about {thing}.", "publishedAt": iso(at),
                     "resourceId": {"channelId": f"UCexample000000000000{i + 1:04}",
                                    "kind": "youtube#channel"},
                     "thumbnails": {"default": {"url": "https://example.com/channel.png"}}}}
        for i, (at, thing) in enumerate(zip(moments(6), THINGS))])
    lists = [(f"PLexample{i:04}", title, at) for i, (title, at) in enumerate(
        zip(["Rainy days", "Songs for robots"], moments(2)), 1)]
    t.csv(f"{top}/playlists/playlists.csv",
          ["Playlist ID", "Playlist Title (Original)", "Playlist Description (Original)",
           "Playlist Visibility", "Playlist Create Timestamp", "Playlist Update Timestamp"],
          [[pid, title, "", "Private", iso(at, "seconds"), iso(at, "seconds")] for pid, title, at in lists])
    for _, title, made in lists:
        t.csv(f"{top}/playlists/{title}-videos.csv", ["Video ID", "Playlist Video Creation Timestamp"],
              [[video, iso(at, "seconds")] for (video, _, _), at in
               zip(rng.sample(watched, 5), sorted(when(made) for _ in range(5)))])


def chrome(t: Takeout) -> None:
    sites = [("Example Domain", "https://example.com/"), ("Example news", "https://news.example.org/"),
             ("Example maps", "https://maps.example.net/")]
    visits = []
    for at in reversed(moments(80)):
        if rng.random() < 0.5:
            title, url = rng.choice(sites)
        else:
            thing = rng.choice(THINGS)
            title, url = f"All about {thing}", "https://wiki.example.org/" + quote_plus(thing)
        visits.append({"favicon_url": "https://example.com/favicon.ico",
                       "page_transition": rng.choice(["LINK", "TYPED"]), "title": title, "url": url,
                       "time_usec": usec(at), "client_id": "sampleclient"})
    now = int(EXPORTED.timestamp() * 1000)
    t.json("Chrome/History.json", {"Browser History": visits, "Session": [
        {"session_tag": "session_sample", "tab": {
            "tab_id": 1, "window_id": 1, "tab_visual_index": 0, "pinned": False,
            "browser_type": "TYPE_TABBED", "current_navigation_index": 1,
            "last_active_time_unix_epoch_millis": now,
            "navigation": [{"unique_id": i, "virtual_url": url, "title": title,
                            "timestamp_msec": now - 60_000 * (3 - i), "page_transition": "LINK",
                            "password_state": "NO_PASSWORD_FIELD", "http_status_code": 200}
                           for i, (title, url) in enumerate(sites)]}}]})


def calendar(t: Takeout) -> None:
    out = ["BEGIN:VCALENDAR", "PRODID:-//Google Inc//Google Calendar 70.9054//EN", "VERSION:2.0",
           "CALSCALE:GREGORIAN", f"X-WR-CALNAME:{ME[1]}", "X-WR-TIMEZONE:UTC"]
    for i, at in enumerate(moments(40)):
        at = at.replace(minute=0, second=0, hour=rng.randrange(8, 20))
        place = rng.choice(PLACES)
        if i % 5 == 0:
            what = f"Trip to {the(place[0])}"
            times = [f"DTSTART;VALUE=DATE:{at:%Y%m%d}", f"DTEND;VALUE=DATE:{at + timedelta(days=1):%Y%m%d}"]
        else:
            what = rng.choice(["Lunch with {}", "Call {}", "Kite class with {}"]).format(
                rng.choice(FRIENDS)[0])
            times = [f"DTSTART:{at:%Y%m%dT%H%M%SZ}", f"DTEND:{at + timedelta(hours=1):%Y%m%dT%H%M%SZ}"]
        made = at - timedelta(days=7)
        out += ["BEGIN:VEVENT", *times, f"DTSTAMP:{EXPORTED:%Y%m%dT%H%M%SZ}", f"UID:sample-{i}@example.com",
                f"CREATED:{made:%Y%m%dT%H%M%SZ}", f"LAST-MODIFIED:{made:%Y%m%dT%H%M%SZ}",
                f"DESCRIPTION:Bring {rng.choice(THINGS)}.",
                "LOCATION:" + f"{place[0]}, {place[1]}".replace(",", "\\,"),
                "SEQUENCE:0", "STATUS:CONFIRMED", f"SUMMARY:{what}", "TRANSP:OPAQUE", "END:VEVENT"]
    t.text(f"Calendar/{ME[1]}.ics", "\r\n".join([*out, "END:VCALENDAR", ""]))


def keep(t: Takeout) -> None:
    for i, at in enumerate(moments(20)):
        thing = rng.choice(THINGS)
        title = f"Ideas about {thing} {i + 1}"
        note = {"color": "DEFAULT", "isTrashed": False, "isPinned": i % 7 == 0, "isArchived": False,
                "title": title, "userEditedTimestampUsec": usec(at + timedelta(days=rng.randrange(1, 60))),
                "createdTimestampUsec": usec(at)}
        if i % 4 == 0:
            note["listContent"] = [{"text": x, "isChecked": rng.random() < 0.5}
                                   for x in rng.sample(THINGS, 3)]
        else:
            note["textContent"] = f"An invented note. Remember to ask about {thing}."
        t.json(f"Keep/{title}.json", note)


def tasks(t: Takeout) -> None:
    items = []
    for i, at in enumerate(moments(18)):
        done = rng.random() < 0.6
        items.append({"kind": "tasks#task", "id": f"sampletask{i:03}", "title": f"Buy {rng.choice(THINGS)}",
                      "notes": "Not a real errand.", "task_type": "PERSONAL_TASK",
                      "selfLink": f"https://example.com/tasks/{i}", "created": iso(at),
                      "updated": iso(at + timedelta(days=2)), "due": iso(at + timedelta(days=5)),
                      "status": "completed" if done else "needsAction",
                      **({"completed": iso(at + timedelta(days=2))} if done else {})})
    t.json("Tasks/Tasks.json", {"kind": "tasks#taskLists", "items": [
        {"kind": "tasks#tasks", "id": "samplelist", "title": "My Tasks", "updated": iso(END),
         "selfLink": "https://example.com/tasks", "items": items}]})


def contacts(t: Takeout) -> None:
    cards = []
    for i, (name, email) in enumerate(FRIENDS):
        first, last = name.split()
        cards += ["BEGIN:VCARD", "VERSION:3.0", f"FN:{name}", f"N:{last};{first};;;",
                  f"EMAIL;TYPE=INTERNET;TYPE=HOME:{email}", f"TEL;TYPE=CELL:+1 206-555-01{i + 10}",
                  "ORG:The Example Company", f"NOTE:Likes {THINGS[i]}.", "END:VCARD"]
    t.text("Contacts/All Contacts/All Contacts.vcf", "\r\n".join([*cards, ""]))


def chat(t: Takeout) -> None:
    def person(p):
        return {"name": p[0], "email": p[1], "user_type": "Human"}

    for group, people, n in (("DM sample0001", FRIENDS[:1], 25), ("Space sample0002", FRIENDS[1:4], 15)):
        t.json(f"Google Chat/Groups/{group}/group_info.json", {"members": [person(p) for p in (ME, *people)]})
        t.json(f"Google Chat/Groups/{group}/messages.json", {"messages": [
            {"creator": person(rng.choice([ME, *people])),
             "created_date": f"{at:%A, %B} {at.day}, {at.year} at {at.hour % 12 or 12}:{at:%M:%S %p} UTC",
             "text": rng.choice(["Did you see {}?", "I dreamed about {}.", "Let's talk about {}!"]).format(
                 rng.choice(THINGS)),
             "topic_id": ident(), "message_id": f"sample/{ident()}/{ident()}"}
            for at in moments(n, datetime(2018, 1, 1, tzinfo=UTC))]})


def saved_places(t: Takeout) -> None:
    def feature(place, at, **more):
        name, address, lat, lng = place
        return {"type": "Feature", "geometry": {"coordinates": [lng, lat], "type": "Point"},
                "properties": {"Title": name, "Published": iso(at, "seconds"),
                               "Updated": iso(at, "seconds"),
                               "Google Maps URL": "https://www.google.com/maps/search/" + quote_plus(name),
                               "Location": {"Address": address, "Business Name": name}, **more}}

    t.json("Maps (your places)/Saved Places.json", {
        "type": "FeatureCollection", "features": [feature(p, at) for p, at in zip(PLACES, moments(8))]})
    t.json("Maps (your places)/Reviews.json", {
        "type": "FeatureCollection",
        "features": [feature(p, at, **{"Star Rating": stars, "Review Comment": f"Invented review: {words}."})
                     for p, at, stars, words in zip(
                         PLACES, moments(4), (5, 4, 5, 3),
                         ("very tall", "good acoustics", "a bit old", "foggy"))]})


def location(t: Takeout) -> None:
    trips = [(at.replace(minute=0, second=0), rng.choice(PLACES)) for at in moments(12)]
    points, months = [], {}
    for at, (name, address, lat, lng) in trips:
        for i in range(5):
            points.append({
                "latitudeE7": e7(lat + rng.uniform(-0.002, 0.002)),
                "longitudeE7": e7(lng + rng.uniform(-0.002, 0.002)), "accuracy": rng.randrange(5, 40),
                "source": rng.choice(["GPS", "WIFI"]), "deviceTag": 1001,
                "timestamp": iso(at + timedelta(minutes=20 * i))})
        there = {"latitudeE7": e7(lat), "longitudeE7": e7(lng)}
        months.setdefault((at.year, at.month), []).extend([
            {"activitySegment": {
                "startLocation": {"latitudeE7": e7(lat + 0.05), "longitudeE7": e7(lng + 0.05)},
                "endLocation": there, "activityType": rng.choice(["WALKING", "IN_BUS", "CYCLING"]),
                "duration": {"startTimestamp": iso(at - timedelta(hours=1)), "endTimestamp": iso(at)},
                "distance": rng.randrange(6000, 9000), "confidence": "HIGH"}},
            {"placeVisit": {
                "location": {**there, "placeId": "sample-" + name.lower().replace(" ", "-"), "name": name,
                             "address": address, "locationConfidence": 90.0},
                "duration": {"startTimestamp": iso(at), "endTimestamp": iso(at + timedelta(hours=2))},
                "placeConfidence": "HIGH_CONFIDENCE", "visitConfidence": 90,
                "placeVisitType": "SINGLE_PLACE", "placeVisitImportance": "MAIN"}}])
    t.json("Location History/Records.json", {"locations": points})
    t.json("Location History/Settings.json", {"deviceSettings": [
        {"deviceTag": 1001, "devicePrettyName": "Sam's phone", "platformType": "ANDROID",
         "deviceCreationTime": iso(START), "deviceSpec": {"manufacturer": "Example", "brand": "Example",
                                                           "model": "Example Phone"}}]})
    for (year, month), objects in months.items():
        name = f"{year}_{date(year, month, 1):%B}".upper()
        t.json(f"Location History/Semantic Location History/{year}/{name}.json", {"timelineObjects": objects})


def photos(t: Takeout) -> None:
    for i, at in enumerate(moments(40), 1):
        name, _, lat, lng = rng.choice(PLACES)
        title = f"IMG_{i:04}.jpg"
        geo = {"latitude": lat, "longitude": lng, "altitude": 0.0, "latitudeSpan": 0.0, "longitudeSpan": 0.0}

        def stamp(x: datetime) -> dict:
            return {"timestamp": str(int(x.timestamp())),
                    "formatted": f"{x:%b} {x.day}, {x.year}, {x.hour % 12 or 12}:{x:%M:%S %p} UTC"}

        sidecar = {"title": title, "description": f"In front of {the(name)}", "imageViews": str(rng.randrange(20)),
                   "creationTime": stamp(at + timedelta(hours=1)), "photoTakenTime": stamp(at),
                   "geoData": geo, "geoDataExif": geo, "url": f"https://photos.example.com/{i}",
                   "googlePhotosOrigin": {"mobileUpload": {"deviceType": "ANDROID_PHONE"}}}
        if i % 5 == 0:
            sidecar["people"] = [{"name": rng.choice(FRIENDS)[0]}]
        t.json(f"Google Photos/Photos from {at.year}/{title}.supplemental-metadata.json", sidecar)
        if i % 8 == 0:
            t.json(f"Google Photos/Landmarks/{title}.supplemental-metadata.json", sidecar)
    t.json("Google Photos/Landmarks/metadata.json", {
        "title": "Landmarks", "description": "Invented holidays", "access": "protected",
        "date": {"timestamp": str(int(START.timestamp())), "formatted": "Jan 1, 2012, 12:00:00 AM UTC"}})


def fit(t: Takeout) -> None:
    points = []
    for at in moments(15, datetime(2015, 1, 1, tzinfo=UTC)):
        day = at.date()
        rows = []
        for hour in (9, 17):
            steps = rng.randrange(200, 2500)
            begin = datetime.combine(day, time(hour), UTC)
            rows.append([f"{hour:02}:00:00.000+00:00", f"{hour:02}:15:00.000+00:00", round(steps * 0.04, 2),
                         round(steps * 0.75, 2), steps])
            points.append({"fitValue": [{"value": {"intVal": steps}}],
                           "originDataSourceId": "raw:com.google.step_count.delta:sample",
                           "startTimeNanos": usec(begin) * 1000,
                           "endTimeNanos": usec(begin + timedelta(minutes=15)) * 1000,
                           "dataTypeName": "com.google.step_count.delta",
                           "rawTimestampNanos": 0, "modifiedTimeMillis": usec(begin) // 1000})
        t.csv(f"Fit/Daily activity metrics/{day}.csv",
              ["Start time", "End time", "Calories (kcal)", "Distance (m)", "Step count"], rows)
    t.json("Fit/All Data/derived_com.google.step_count.delta_sample.json", {
        "Data Source": "derived:com.google.step_count.delta:sample", "Data Points": points})


def make(to: Path) -> Path:
    """Write <to>/Takeout and return its path."""
    root = to / "Takeout"
    if root.exists():
        raise FileExistsError(f"{root} is already there")
    rng.seed(2012)
    t = Takeout(root)
    for part in (mail, activity, youtube, chrome, calendar, keep, tasks, contacts, chat, saved_places,
                 location, photos, fit):
        part(t)
    t.text("archive_browser.html", "<html><body><h1>Sam Example's invented archive</h1></body></html>\n")
    for path in root.rglob("*"):
        os.utime(path, (EXPORTED.timestamp(),) * 2)
    return root


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("folder", type=Path, help="where to write the Takeout folder")
    try:
        print(make(ap.parse_args().folder))
    except FileExistsError as e:
        sys.exit(str(e))
