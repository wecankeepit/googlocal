/** The one function of the example site: its prompt box. */
const { onRequest } = require('firebase-functions/v2/https');
require('firebase-admin').initializeApp();

const site = require('./wikiware/site');
exports.googlocalBox = onRequest(site.options, site.handler);
