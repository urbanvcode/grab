importScripts('common.js');

// ---- On / off: off = Grab does nothing at all (no app start, no buttons, no menu, no watching pages) ----
let enabled = true;
const ready = chrome.storage.local.get('enabled').then(r => { enabled = r.enabled !== false; });

async function applyEnabled() {
  await ready;
  await syncHover();
  await syncMenus();
  chrome.action.setBadgeText({ text: enabled ? '' : 'off' });
  chrome.action.setBadgeBackgroundColor({ color: '#5a5f66' });
}

function syncMenus() {
  return new Promise(done => chrome.contextMenus.removeAll(() => {
    if (enabled) {
      chrome.contextMenus.create({ id: 'page', title: 'Grab: download this page', contexts: ['page'] });
      chrome.contextMenus.create({ id: 'link', title: 'Grab: download this link', contexts: ['link'] });
      chrome.contextMenus.create({ id: 'media', title: 'Grab: save this', contexts: ['video', 'audio', 'image'] });
      chrome.contextMenus.create({ id: 'audio', title: 'Grab: sound only (MP3)', contexts: ['page', 'link'] });
    }
    done();
  }));
}

// ---- Hover buttons: only put into pages while switched on; sites switched off are left alone ----
async function syncHover() {
  const { hover = true, hoverOff = [] } = await chrome.storage.local.get(['hover', 'hoverOff']);
  await chrome.scripting.unregisterContentScripts({ ids: ['hover'] }).catch(() => {});
  if (!hover || !enabled) return;
  await chrome.scripting.registerContentScripts([{
    id: 'hover', js: ['hover.js'], matches: ['http://*/*', 'https://*/*'], runAt: 'document_idle',
    excludeMatches: hoverOff.flatMap(h => [`*://${h}/*`, `*://*.${h}/*`]), persistAcrossSessions: true,
  }]);
}
chrome.runtime.onStartup.addListener(applyEnabled);
chrome.storage.onChanged.addListener(ch => {
  if (ch.enabled) { enabled = ch.enabled.newValue !== false; applyEnabled(); }
  else if (ch.hover || ch.hoverOff) syncHover();
});

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (!msg.grabHover) return;
  (async () => {
    await ready;
    if (!enabled) return reply({ ok: false, error: 'Grab is off' });
    const m = msg.grabHover;
    let alts = [];
    if (m.useFound && sender.tab) {
      alts = ((await chrome.storage.session.get('tab' + sender.tab.id))['tab' + sender.tab.id] || []).map(f => f.url);
    }
    try {
      await sendToGrab(m.url, { pageUrl: m.pageUrl, title: m.title, kind: m.kind, alts, item: m.item });
      reply({ ok: true });
    } catch (e) { reply({ ok: false, error: /not running/.test(e.message) ? 'Grab is off' : 'Failed' }); }
  })();
  return true;
});

chrome.runtime.onInstalled.addListener(applyEnabled);

function badge(text, color) {
  chrome.action.setBadgeBackgroundColor({ color });
  chrome.action.setBadgeText({ text });
  setTimeout(() => chrome.action.setBadgeText({ text: '' }), 2500);
}

async function go(url, opts) {
  await ready;
  if (!enabled) return;
  try { await sendToGrab(url, opts); badge('✓', '#2fbf8f'); }
  catch { badge('!', '#e5645c'); }
}

chrome.contextMenus.onClicked.addListener((info, tab) => {
  const pageUrl = tab?.url;
  if (info.menuItemId === 'page') go(pageUrl, { pageUrl, title: tab?.title });
  else if (info.menuItemId === 'link') go(info.linkUrl, { pageUrl });
  else if (info.menuItemId === 'audio') go(info.linkUrl || pageUrl, { pageUrl, quality: 'audio' });
  else if (info.menuItemId === 'media') {
    // blob: video sources cannot be fetched; download the page instead.
    const src = info.srcUrl || '';
    const direct = src.startsWith('http') && !/\.m3u8|\.mpd/.test(src);
    go(direct ? src : pageUrl, { pageUrl, kind: direct ? 'direct' : 'auto' });
  }
});

// Watch which video files and streams each tab loads, so sites Grab does not know still work.
// Only the addresses are noted (no page content), at most 15 per tab, cleared when the tab closes.
const MEDIA = /\.(m3u8|mpd|mp4|webm|m4v|mov)(\?|$)/i;
// Ad networks and ad-video paths: their videos are never listed.
const AD_HOSTS = /(^|\.)(doubleclick\.net|googlesyndication\.com|googleadservices\.com|adnxs\.com|exoclick\.com|exosrv\.com|exdynsrv\.com|juicyads\.com|trafficjunky\.(com|net)|trafficstars\.com|tsyndicate\.com|adsterra\.com|popads\.net|popcash\.net|propellerads\.com|clickadu\.com|hilltopads\.(com|net)|adspyglass\.com|realsrv\.com|magsrv\.com|a-ads\.com|adtng\.com|ero-advertising\.com|plugrush\.com|twinrdsrv\.com|onclckmn\.com|adskeeper\.com|mgid\.com|taboola\.com|outbrain\.com|imasdk\.googleapis\.com|innovid\.com|spotxchange\.com|springserve\.com|vidoomy\.com|aniview\.com|adform\.net|criteo\.com|pubmatic\.com|rubiconproject\.com|openx\.net)$/i;
const AD_PATH = /[\/_.-](ads?|adv|advert|vast|vpaid|preroll|pre-roll|midroll|creatives?|banner|promo|sponsor)[\/_.-]/i;
const hostOf = u => { try { return new URL(u).hostname; } catch { return ''; } };
const isAd = d => AD_HOSTS.test(hostOf(d.url)) || AD_PATH.test(new URL(d.url).pathname) ||
  (d.initiator && AD_HOSTS.test(hostOf(d.initiator))) || (d.documentUrl && AD_HOSTS.test(hostOf(d.documentUrl)));

// Instagram/Facebook put the track kind and quality in a base64 "efg" parameter.
function efgTag(url) {
  try {
    const e = new URL(url).searchParams.get('efg');
    return e ? (JSON.parse(atob(decodeURIComponent(e).replace(/-/g, '+').replace(/_/g, '/'))).vencode_tag || '') : '';
  } catch { return ''; }
}
function header(h, name) { return h?.find(x => x.name.toLowerCase() === name)?.value || ''; }

// Ranges of one video file arrive one after another: they are merged into one entry per file.
const pending = {};
chrome.webRequest.onHeadersReceived.addListener(d => {
  if (!enabled || d.tabId < 0 || d.statusCode >= 400) return;
  const ctype = header(d.responseHeaders, 'content-type').toLowerCase();
  // A video by its address (.mp4, .m3u8 …) or by what the site says it is (many streams have neither in the address).
  const byType = /mpegurl/.test(ctype) ? 'm3u8' : /dash\+xml/.test(ctype) ? 'mpd'
    : /^video\/(mp4|webm|quicktime|x-m4v|x-matroska)/.test(ctype) ? ctype.split('/')[1].split(';')[0].replace(/^x-/, '') : null;
  const type = (d.url.match(MEDIA) || [])[1]?.toLowerCase() || byType;
  if (!type) return;
  const stream = type === 'm3u8' || type === 'mpd';
  // Pieces of a stream are not videos of their own (but "chunklist.m3u8" style playlists are kept).
  if (!stream && (/\.(ts|m4s|aac)(\?|$)/i.test(d.url) || /seg-\d|chunk|fragment|init\.mp4/i.test(d.url))) return;
  if (isAd(d)) return;
  const tag = efgTag(d.url);
  if (ctype.startsWith('audio/') || /audio/i.test(tag)) return;          // sound-only tracks
  const range = header(d.responseHeaders, 'content-range').match(/\/(\d+)/);
  const size = range ? +range[1] : d.statusCode === 200 ? +header(d.responseHeaders, 'content-length') || 0 : 0;
  // Previews and tiny clips are skipped; stream playlists are always tiny text files, so never them.
  if (!stream && size && size < 150 * 1024) return;
  const q = (tag.match(/(\d{3,4})p/) || d.url.match(/[_\-\/.](\d{3,4})p[_\-\/.]/) || [])[1];
  const key = 'tab' + d.tabId;
  // Batch writes so a page loading many pieces does not hammer storage.
  (pending[key] ||= []).push({ url: d.url, type, size: stream ? 0 : size, q: q ? +q : 0, t: Date.now() });
  if (pending[key].length === 1) setTimeout(() => flush(key), 400);
}, { urls: ['<all_urls>'], types: ['media', 'xmlhttprequest', 'other'] }, ['responseHeaders']);

async function flush(key) {
  const add = pending[key] || []; delete pending[key];
  const store = (await chrome.storage.session.get(key))[key] || [];
  for (const m of add) {
    const base = m.url.split('?')[0];
    const old = store.find(x => x.url.split('?')[0] === base);
    if (old) { old.size = Math.max(old.size || 0, m.size); old.q ||= m.q; continue; }
    store.unshift(m);
  }
  await chrome.storage.session.set({ [key]: store.slice(0, 20) });
}

chrome.tabs.onRemoved.addListener(id => chrome.storage.session.remove(['tab' + id, 'pop' + id]));

// Tabs a page opened by itself on another site (pop-unders, ad pop-ups) are marked, so the popup can warn.
chrome.webNavigation.onCreatedNavigationTarget.addListener(async d => {
  const src = await chrome.tabs.get(d.sourceTabId).catch(() => null);
  const a = hostOf(src?.url || '').split('.').slice(-2).join('.'), b = hostOf(d.url).split('.').slice(-2).join('.');
  if (a && b && a !== b) chrome.storage.session.set({ ['pop' + d.tabId]: { from: a, t: Date.now() } });
});
chrome.tabs.onUpdated.addListener((id, info) => { if (info.url) chrome.storage.session.remove('tab' + id); });

chrome.commands.onCommand.addListener(async cmd => {
  if (cmd !== 'grab-page') return;
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (tab?.url?.startsWith('http')) go(tab.url, { pageUrl: tab.url, title: tab.title });
});
