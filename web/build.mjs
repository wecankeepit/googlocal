/** Builds the example site into web/dist. It needs nothing but Node.js: node web/build.mjs */
import { execFileSync } from 'node:child_process';
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const here = (name) => fileURLToPath(new URL(name, import.meta.url));
const site = JSON.parse(readFileSync(here('site.json'), 'utf8'));

// The timeline's page keeps its script and style inside. Here they are files, so that the site can forbid scripts inside a page.
const page = readFileSync(here('../googlocal/timeline.html'), 'utf8');
const style = /<style nonce="__NONCE__">([^]*?)<\/style>/, script = /<script type="module" nonce="__NONCE__">([^]*?)<\/script>/;
if (!style.test(page) || !script.test(page)) throw new Error('googlocal/timeline.html has changed: its style or its script was not found');

rmSync(here('dist'), { recursive: true, force: true });
mkdirSync(here('dist'));
writeFileSync(here('dist/timeline.css'), style.exec(page)[1]);
writeFileSync(here('dist/timeline.js'), script.exec(page)[1]);
writeFileSync(here('dist/index.html'), page
  .replace(style, () => '<link rel="stylesheet" href="timeline.css"><link rel="stylesheet" href="page.css">')
  .replace(script, () => '<script type="module" src="records.js"></script><script type="module" src="timeline.js"></script><script type="module" src="page.js"></script>')
  .replace('<title>Timeline</title>', '<title>googlocal: an example timeline</title><meta name="description" content="One night sky of an invented person\'s Google history, made with googlocal.">'
    + '<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 16 16%27%3E%3Crect width=%2716%27 height=%2716%27 rx=%274%27 fill=%27%23101428%27/%3E%3Cpath d=%27M8 2l1.4 4.6L14 8l-4.6 1.4L8 14l-1.4-4.6L2 8l4.6-1.4z%27 fill=%27%23ffe9a8%27/%3E%3C/svg%3E">'));
writeFileSync(here('dist/site.js'), `export default ${JSON.stringify({ server: site.server })};\n`);
for (const name of ['records.json', 'records.js', 'page.js', 'page.css', 'wikiware']) cpSync(here(name), here(`dist/${name}`), { recursive: true, filter: (file) => !file.endsWith('.d.ts') });
cpSync(here('site.json'), here('functions/site.json'));
// How the program and this page came to be, for the question marks beside their parts.
execFileSync(process.execPath, [here('functions/wikiware/story.js'), here('../annotations.json'), here('story.parts.json'), here('dist/story.json')], { stdio: 'inherit' });

// What the prompt box knows about the records from the start: a line for each, month by month, without the long texts and the kinds that are only numbers or addresses.
const { streams, records } = JSON.parse(readFileSync(here('records.json'), 'utf8'));
const skipped = ['location', 'fit', 'chrome', 'playlist'];
const months = new Map();
for (const [stream, time, title, text] of records.filter(([stream]) => !skipped.includes(streams[stream].id)).sort((a, b) => a[1] - b[1])) {
  const { id, one } = streams[stream];
  const about = id === 'photo' ? text : id === 'chat' ? `${title}: ${text}` : title;
  const month = new Date(time).toLocaleString('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' });
  if (!months.has(month)) months.set(month, []);
  months.get(month).push(`- ${month.split(' ')[0]} ${new Date(time).getUTCDate()}, ${one}: ${about.replace(/\s+/g, ' ').trim()}`);
}
const lines = [...months].flatMap(([month, found]) => [`${month}:`, ...found]);
writeFileSync(here('functions/records.txt'), `${lines.join('\n')}\n`);
console.log('web/dist is ready');
