/** Builds the example site into web/dist. It needs nothing but Node.js: node web/build.mjs */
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
  .replace('<title>Timeline</title>', '<title>googlocal: an example timeline</title><meta name="description" content="One night sky of an invented person\'s Google history, made with googlocal.">'));
writeFileSync(here('dist/site.js'), `export default ${JSON.stringify({ server: site.server })};\n`);
for (const name of ['records.json', 'records.js', 'page.js', 'page.css', 'wikiware']) cpSync(here(name), here(`dist/${name}`), { recursive: true, filter: (file) => !file.endsWith('.d.ts') });
cpSync(here('site.json'), here('functions/site.json'));
console.log('web/dist is ready');
