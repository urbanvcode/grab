// Shared by the popup and the background worker. Nothing here runs inside web pages.
const GRAB = 'http://127.0.0.1:47391';

async function grabApi(path, body) {
  const opt = body === undefined ? { headers: { 'X-Grab': '1' } }
    : { method: 'POST', headers: { 'X-Grab': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  const r = await fetch(GRAB + '/api/' + path, opt);
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || 'Grab error');
  return j;
}

// The site's login cookies, so private posts and stories work. Sent only to Grab on this PC.
async function siteCookies(url) {
  try {
    const host = new URL(url).hostname.replace(/^www\./, '');
    const parts = host.split('.');
    const base = parts.slice(-2).join('.');
    const domain = /^(co|com|org|net|ac|gov)\.[a-z]{2}$/.test(base) ? parts.slice(-3).join('.') : base;
    const list = await chrome.cookies.getAll({ domain });
    return list.map(c => ({ domain: c.domain, path: c.path, secure: c.secure, expirationDate: c.expirationDate,
      name: c.name, value: c.value }));
  } catch { return []; }
}

// Start the Grab app if it is not running (needs the installer's helper), then wait for it.
async function ensureGrab() {
  if ((await chrome.storage.local.get('enabled')).enabled === false) return false;   // switched off: never start the app
  const ping = () => fetch(GRAB + '/api/ping', { headers: { 'X-Grab': '1' } }).then(r => r.ok).catch(() => false);
  if (await ping()) return true;
  try { await chrome.runtime.sendNativeMessage('com.grab.host', { cmd: 'start' }); } catch { return false; }
  for (let i = 0; i < 30; i++) {
    await new Promise(r => setTimeout(r, 300));
    if (await ping()) return true;
  }
  return false;
}

async function sendToGrab(url, opts = {}) {
  if ((await chrome.storage.local.get('enabled')).enabled === false) throw new Error('Grab is switched off.');
  if (!(await ensureGrab())) throw new Error('Grab is not running and could not be started.');
  const { useLogin = true } = await chrome.storage.local.get('useLogin');
  const cookies = useLogin ? await siteCookies(opts.pageUrl || url) : [];
  return grabApi('add', { url, cookies, quality: opts.quality, kind: opts.kind || 'auto',
    folder: opts.folder || null, title: opts.title, item: opts.item, alts: opts.alts || [], referer: opts.pageUrl && opts.pageUrl !== url ? opts.pageUrl : null });
}
