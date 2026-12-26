# The example site

The same timeline page as `googlocal timeline`, with the invented archive in a file instead of a database, and a prompt box at the foot: a visitor can ask
about the site or change how it looks, in their own browser.

| File | What it is |
|---|---|
| `records.json` | every record the site shows. `make_records.py` writes it from the loaded sample, and refuses any other archive |
| `records.js` | answers the page's two requests from that file |
| `page.js`, `page.css` | what is added to the page |
| `build.mjs` | puts the site together in `dist/`. It needs only Node.js |
| `site.json` | the address of your site and of its prompt-box function; empty here, and then there is no prompt box |
| `wikiware/`, `functions/wikiware/` | the prompt box |
| `functions/wikiware.settings.js` | what the prompt box knows about the site. `build.mjs` adds a line for each record, in `functions/records.txt` |

**Never put your own archive online this way.** Whoever opens the page can read every record in `records.json`.

## Try it

    node web/build.mjs
    python -m http.server 5000 --bind 127.0.0.1 --directory web/dist

## Put it online

It is made for Firebase (a project on the Blaze plan, as it has a function). Put your addresses in `site.json`. Put 64 random hexadecimal characters in
`web/functions/.env` as `OPENROUTER_SEAL=`, and keep that file out of git. Then build, run `npm --prefix web/functions install`, and `npx firebase-tools deploy` in
`web/`. A new function gets its address at the first deploy; put it in `site.json` as `server`, build again, and deploy again.

Without a `gateway` in `site.json` the prompt box has no free AI. Visitors can still use their own OpenRouter account.
