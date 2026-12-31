/** What the example site adds to the timeline: a line that says what it is, and the shared prompt box. */
import { BLOOMWINNOW } from './wikiware/account.js';
import { startSite } from './wikiware/site.js';
import site from './site.js';

const note = document.createElement('p');
note.className = 'web-note';
note.innerHTML = 'Sam Example\u2019s Google history: 14 years, all invented. '
  + (matchMedia('(pointer: coarse)').matches ? 'Tap a star to read the record. ' : 'Point at a star, or click it to read the record. ')
  + '<a href="https://github.com/wecankeepit/googlocal" target="_blank" rel="noopener">Load your own</a>, on your own computer.';
document.getElementById('stage').append(note);
// The stage takes every press for the sky; a press on the link is for the link.
note.addEventListener('pointerdown', (event) => event.stopPropagation());

if (site.server) {
  startSite({
    name: 'googlocal',
    server: site.server,
    room: 'site',
    answers: 'box',
    story: 'story.json',
    gateway: BLOOMWINNOW,
    tab: BLOOMWINNOW.tab,
    protect: ['.web-note'],
    suggestions: ['What am I looking at?', 'How do I load my own Google data?', 'Make the panels dark green'],
  });
}
