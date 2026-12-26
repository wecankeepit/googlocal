# googlocal

Everything Google lets you download about yourself, in one database on your own computer: searchable together, and on one timeline.

Try it: [googlocal-wecankeepit.web.app](https://googlocal-wecankeepit.web.app), the timeline with an invented person's archive. Every star is a record.

[Google Takeout](https://takeout.google.com) gives you your data as thousands of files in dozens of formats, with names that change from year to year.
googlocal reads them and loads them into PostgreSQL:

- **Loaded into tables:** Gmail, My Activity (Search, Maps, Gemini and the rest), Chrome, YouTube, Calendar, Contacts, Keep, Tasks, Chat, Hangouts, Voice,
  Location History, saved places and reviews, the details of Google Photos (when, where, who, which album), Fit, Blogger, Groups, Play and Nest.
- **Kept whole:** smaller products, as JSON documents you can query.
- **Nothing dropped silently:** every file of an export is listed as parsed, ignored, skipped or unhandled. `unhandled` is where you see that Google
  has renamed or added something.
- **Safe to repeat:** loading an export twice adds nothing, and a newer one adds what is new. Google drops details from old records over time; a value you once had is kept.

Nothing leaves your computer. The timeline answers only the computer it runs on.

## Try it with the invented archive

You need Python 3.12 or later and PostgreSQL (tried with 16 and 18).

```bash
python -m venv .venv && . .venv/bin/activate && pip install -e '.[test]'
createdb googlocal
python sample/make_sample.py sample-data            # Sam Example: about 600 made-up records

googlocal init
googlocal accounts add sam@example.com
googlocal scan sample-data --account sam@example.com --label sample
googlocal ingest --label sample
googlocal photos --label sample
googlocal semantic --label sample                   # visits and travel
googlocal index
googlocal verify --label sample

googlocal search teapot
googlocal timeline                                  # http://127.0.0.1:8620
```

## Load your own

Ask Takeout for an export, download all its parts, and set your account's language to English first: some dates are written in words.

```bash
googlocal extract takeout-*.tgz --to my-export      # keeps files that Takeout gave the same name
googlocal accounts add you@example.com
googlocal scan my-export --account you@example.com --label 2026-12
```

Then the same commands as above, from `ingest` on, with your label. Set your time zone before you load, and keep it:

| Variable | What it says | Without it |
|---|---|---|
| `GOOGLOCAL_DB` | how to reach the database | `dbname=googlocal` |
| `GOOGLOCAL_DATA` | the folder for the timeline's cache | `~/googlocal-data` |
| `GOOGLOCAL_ZONE` | your time zone, such as `Europe/Paris` | `UTC` |

Use a database of its own for the sample, so that Sam's records don't mix with yours. The database then holds your mail and everywhere you have been: treat it,
and its backups, as you would treat the accounts themselves.

## What it doesn't do

- It doesn't ask Google for the export or download it.
- It doesn't store photos, videos or Drive files, only what is known about them.
- Some files are recognized but not read yet: workouts (TCX), mail settings, Chrome bookmarks and Google Chat attachments among them.
- The items of Keep checklists are stored but not searched. The newest layout of saved places and reviews may be kept as a document only.
- Takeout changes. `googlocal verify` tells you when a file came that nothing claimed.

## What is where

```
googlocal/            scanning, loading, search, timeline
googlocal/handlers/   one reader per product, and the rules that say which file goes to which
googlocal/known_fields.toml   every field these products are known to have, and what becomes of it
db/                   the tables, and the full-text index
sample/               makes the invented archive
web/                  the example site: the timeline without a database, and its prompt box
tests/                pytest. Those that need PostgreSQL make their own database and drop it
```

The search table takes its shape from [Dogsheep Beta](https://github.com/dogsheep/dogsheep-beta).
googlocal is not made or endorsed by Google.

## License

CC0 1.0 Universal: see [LICENSE.md](LICENSE.md).
