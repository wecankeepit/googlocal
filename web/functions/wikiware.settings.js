/** Settings of the shared prompt box. What differs per host is in ../site.json, which the build copies here; the build also writes records.txt, a line for each record. */
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const site = require('./site.json');

const records = readFileSync(join(__dirname, 'records.txt'), 'utf8').trim();

module.exports = {
  site: {
    address: site.address,
    label: new URL(site.address).host,
    origins: [site.address],
    back: '/',
  },
  marks: { ip: 'googlocal-ip', work: 'googlocal', seal: 'googlocal-seal' },
  secrets: ['OPENROUTER_SEAL'],
  limits: site.limits,
  ...(site.gateway ? { gateway: site.gateway } : {}),
  copilot: { clientId: '' },
  web: { agent: 'googlocal-web/1.0 (https://wecankeepit.org)' },
  box: {
    // The sealing words are in functions/.env, not in Secret Manager.
    secrets: [],
    ...(site.database ? { database: site.database } : {}),
    ...(site.report ? { report: site.report } : {}),
    source: {
      repo: 'wecankeepit/googlocal',
      files: /^(README\.md|LICENSE\.md|pyproject\.toml|db\/[\w-]+\.sql|googlocal\/[\w/-]+\.(py|toml|html)|sample\/[\w-]+\.py|web\/[\w.-]+)$/,
    },
    about: `The site is the example of googlocal, open-source Python code that reads the archives Google Takeout gives you and loads them into one PostgreSQL \
database on your own computer, where they can be searched together and seen on a timeline. The code is at github.com/wecankeepit/googlocal. Contact: ionoff.com@proton.me.

This page is googlocal's timeline, with the archive of Sam Example, an invented person: about 600 records from 2012 to 2026, made by sample/make_sample.py. \
No record is real. It can't load a visitor's own Google data: for that, googlocal runs on their computer, and nothing is uploaded anywhere.

How the page works: every dated record is a star, and its color says what kind it is. One square holds all of time, from the Big Bang to 10^100 years from now, and \
each moment has one fixed place in it; zooming in magnifies. Pointing at a star names it, a click opens the record in a panel at the right. The bar below the sky \
says what is in view and has: Frame (drag a box to fly there), Move (drag the sky), zoom out, the zoom slider, zoom in, Back, Home, and Kinds (choose which kinds \
shine). With the keyboard: plus and minus zoom, arrows move, comma and period step from star to star, Enter opens the one nearest the middle. \
You can't move the sky or open a record yourself; say how the visitor does it. 

Sam Example's records on this page, a line for each; location points, step counts, visited web pages and playlist videos are left out. The full records, \
these included, are in web/records.json: [stream number, wall-clock milliseconds, title, text].
${records}`,
    look: 'The sky and its stars are a canvas (#map, #over in #stage), which style rules can only filter as a whole. The bar (#bar), its buttons and the panels (.sheet) \
take their colors from variables on :root: --night, --panel, --ink, --dim, --line, --wash, --head, --accent.',
  },
};
