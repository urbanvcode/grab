const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
let tab, defaultFolder = '', folder = '', found = [], pollTimer;

function say(text, cls = '') { $('#msg').className = 'msg ' + cls; $('#msg').textContent = text; }

// Segmented buttons
function seg(id, value, onChange) {
  const el = $(id);
  const set = v => el.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.v === v));
  set(value);
  el.onclick = e => { const b = e.target.closest('button'); if (!b) return; set(b.dataset.v); onChange?.(b.dataset.v); };
  return () => el.querySelector('.on')?.dataset.v;
}
let quality, kind;

function showFolder() {
  $('#folder').textContent = folder;
  $('#folder').title = folder;
  const changed = folder !== defaultFolder;
  $('#folder').classList.toggle('changed', changed);
  $('#reset').classList.toggle('hidden', !changed);
}

async function refreshFolder() {
  try {
    const r = await grabApi('folder-for', { url: tab.url, quality: quality() });
    const wasDefault = folder === defaultFolder;
    defaultFolder = r.folder;
    if (wasDefault || !folder) folder = r.folder;
    showFolder();
  } catch {}
}

(async () => {
  [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const url = tab?.url || '';
  $('#ptitle').textContent = tab?.title || url;
  try { $('#phost').textContent = new URL(url).hostname.replace(/^www\./, ''); } catch {}
  if (tab?.favIconUrl?.startsWith('http') || tab?.favIconUrl?.startsWith('data:')) $('#fav').src = tab.favIconUrl;

  const st = await chrome.storage.local.get(['useLogin', 'quality', 'kind']);
  $('#login').checked = st.useLogin !== false;

  // Hover-button switches
  const site = (() => { try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return ''; } })();
  const hv = await chrome.storage.local.get(['hover', 'hoverOff']);
  const off = hv.hoverOff || [];
  $('#hover').checked = hv.hover !== false;
  $('#hoverHost').textContent = site || 'this site';
  $('#hoverSite').checked = !off.includes(site);
  $('#hoverSiteRow').classList.toggle('hidden', !site || hv.hover === false);
  $('#hover').onchange = () => {
    chrome.storage.local.set({ hover: $('#hover').checked });
    $('#hoverSiteRow').classList.toggle('hidden', !site || !$('#hover').checked);
    say('Reload the page to see the change.');
  };
  $('#hoverSite').onchange = async () => {
    const list = ((await chrome.storage.local.get('hoverOff')).hoverOff || []).filter(h => h !== site);
    if (!$('#hoverSite').checked) list.push(site);
    chrome.storage.local.set({ hoverOff: list });
    say('Reload the page to see the change.');
  };

  // On / off
  const on = (await chrome.storage.local.get('enabled')).enabled !== false;
  $('#power').checked = on;
  $('#power').onchange = async () => {
    const now = $('#power').checked;
    await chrome.storage.local.set({ enabled: now });
    if (now) return location.reload();               // starts the app and shows everything
    // Off: close the app if it is running (it is never started for this).
    try {
      const r = await fetch(GRAB + '/api/ping', { headers: { 'X-Grab': '1' } });
      if (r.ok) await grabApi('quit', {});
    } catch {}
    showOff();
  };
  function showOff() {
    clearTimeout(pollTimer);
    $('#dot').className = 'dot off'; $('#dot span').textContent = 'Off';
    $('#main').classList.add('hidden'); $('#offline').classList.add('hidden'); $('#disabled').classList.remove('hidden');
    ['#open', '#quit'].forEach(id => $(id).classList.add('hidden'));
  }
  if (!on) return showOff();

  $('#dot span').textContent = 'Starting…';
  await ensureGrab();
  let settings;
  try { settings = await grabApi('settings'); }
  catch {
    $('#dot').className = 'dot off'; $('#dot span').textContent = 'Offline';
    $('#main').classList.add('hidden'); $('#offline').classList.remove('hidden');
    return;
  }
  $('#dot').className = 'dot on'; $('#dot span').textContent = 'Ready';
  // One quality setting, shared with the Grab page and the hover buttons.
  quality = seg('#q', settings.quality, v => { grabApi('settings', { quality: v }).catch(() => {}); refreshFolder(); });
  kind = seg('#kind', st.kind || 'auto', v => chrome.storage.local.set({ kind: v }));
  if (!url.startsWith('http')) { $('#go').disabled = true; say('Open a web page with a video or photo first.'); }
  await refreshFolder();
  const pop = (await chrome.storage.session.get('pop' + tab.id))['pop' + tab.id];
  if (pop) {
    $('#adfrom').textContent = pop.from;
    $('#adwarn').classList.remove('hidden');
    $('#go').disabled = true;
    $('#adanyway').onclick = () => { chrome.storage.session.remove('pop' + tab.id); $('#adwarn').classList.add('hidden'); $('#go').disabled = false; };
  }
  showFound();
  showJobs();
})();

$('#login').onchange = () => chrome.storage.local.set({ useLogin: $('#login').checked });
$('#open').onclick = () => chrome.tabs.create({ url: GRAB + '/' });
$('#quit').onclick = async () => {
  const { jobs = [] } = await grabApi('jobs').catch(() => ({}));
  const busy = jobs.filter(j => j.state === 'running' || j.state === 'queued').length;
  if (busy && !confirm(`${busy} download${busy > 1 ? 's are' : ' is'} still going. Quit Grab anyway?`)) return;
  try { await grabApi('quit', {}); } catch {}
  $('#dot').className = 'dot off'; $('#dot span').textContent = 'Offline';
  $('#main').classList.add('hidden'); $('#offline').classList.remove('hidden');
};
$('#reset').onclick = () => { folder = defaultFolder; showFolder(); };
$('#change').onclick = async () => {
  $('#change').textContent = '…';
  try { const r = await grabApi('choose-folder', { start: folder }); if (r.folder) { folder = r.folder; showFolder(); } }
  finally { $('#change').textContent = 'Change'; }
};

const opts = extra => ({ pageUrl: tab.url, title: tab.title, quality: quality(),
  folder: folder !== defaultFolder ? folder : null, ...extra });

$('#go').onclick = async () => {
  $('#go').disabled = true; $('#go span').textContent = 'Sending…'; say('');
  try {
    await sendToGrab(tab.url, opts({ kind: kind(), alts: found.map(m => m.url) }));
    $('#go span').textContent = 'Added ✓';
    setTimeout(() => { $('#go span').textContent = 'Download'; $('#go').disabled = false; }, 1500);
    showJobs();
  } catch (e) { say(e.message || 'Could not reach Grab.', 'bad'); $('#go span').textContent = 'Download'; $('#go').disabled = false; }
};

// Videos the page has played: used when the site itself is not supported.
async function showFound() {
  found = (await chrome.storage.session.get('tab' + tab.id))['tab' + tab.id] || [];
  // Streams first (they hold every quality), then the biggest and sharpest files.
  const isStream = m => /m3u8|mpd/.test(m.type);
  found.sort((a, b) => (isStream(b) - isStream(a)) || ((b.q || 0) - (a.q || 0)) || ((b.size || 0) - (a.size || 0)));
  const mb = n => n >= 1e9 ? (n / 1e9).toFixed(1) + ' GB' : n >= 1e6 ? Math.round(n / 1e6) + ' MB' : Math.max(1, Math.round(n / 1e3)) + ' KB';
  $('#foundSec').classList.toggle('hidden', !found.length);
  $('#found').innerHTML = found.slice(0, 5).map((m, i) => {
    const label = isStream(m) ? 'Stream' : 'Video';
    const bits = [m.q ? m.q + 'p' : '', m.size ? mb(m.size) : '', isStream(m) ? 'all qualities' : m.type?.toUpperCase()].filter(Boolean);
    const best = i === 0 && found.length > 1 ? ' <span class="tag" style="color:var(--acc)">best</span>' : '';
    return `<div class="item"><div class="st">▶</div><div class="b"><div class="n" title="${esc(m.url)}">${label} ${i + 1}${best}</div>
      <div class="m">${esc(bits.join(' · '))}</div></div>
      <button class="sm" data-f="${i}">Save</button></div>`;
  }).join('');
}
$('#found').onclick = async e => {
  const b = e.target.closest('button[data-f]'); if (!b) return;
  try { await sendToGrab(found[+b.dataset.f].url, opts({ kind: 'video' })); b.textContent = '✓'; showJobs(); }
  catch (err) { say(err.message, 'bad'); }
};

// Live list of the latest downloads, only while the popup is open.
const ICON = { done: '✓', failed: '!', running: '<span class="spin">◌</span>', queued: '…', paused: 'Ⅱ', stopped: '■' };
async function showJobs() {
  clearTimeout(pollTimer);
  let jobs;
  try { ({ jobs } = await grabApi('jobs')); } catch { return; }
  jobs = jobs.slice(0, 4);
  $('#jobsSec').classList.toggle('hidden', !jobs.length);
  $('#jobs').innerHTML = jobs.map(j => {
    const name = j.count ? j.files[j.files.length - 1].split(/[\\/]/).pop() : j.title;
    let meta, cls = '';
    if (j.state === 'running') meta = `${j.progress.toFixed(0)}%${j.speed ? ' · ' + j.speed : ''}${j.eta ? ' · ' + j.eta + ' left' : ''}`;
    else if (j.state === 'failed') { meta = j.error || 'Failed'; cls = 'bad'; }
    else if (j.state === 'done') meta = j.count ? `${j.count} file${j.count > 1 ? 's' : ''} saved` : (j.error || 'Done');
    else meta = j.state === 'queued' ? 'Waiting…' : j.state;
    const act = j.state === 'done' && j.count ? `<button class="sm" data-id="${j.id}" data-a="open">Show</button>`
      : j.state === 'failed' ? `<button class="sm" data-id="${j.id}" data-a="retry">Retry</button>`
      : j.state === 'running' || j.state === 'queued' ? `<button class="sm" data-id="${j.id}" data-a="stop">Stop</button>` : '';
    const bar = j.state === 'running' || j.state === 'queued' ? `<div class="bar"><i style="width:${j.progress}%"></i></div>` : '';
    return `<div class="item"><div class="st ${j.state}">${ICON[j.state] || ''}</div>
      <div class="b"><div class="n" title="${esc(j.url)}">${esc(name)}</div><div class="m ${cls}">${esc(meta)}</div>${bar}</div>${act}</div>`;
  }).join('');
  const busy = jobs.some(j => j.state === 'running' || j.state === 'queued');
  pollTimer = setTimeout(showJobs, busy ? 1000 : 3000);
}
$('#clear').onclick = async () => { await grabApi('clear', {}); showJobs(); };
$('#jobs').onclick = async e => {
  const b = e.target.closest('button[data-id]'); if (!b) return;
  await grabApi('job', { id: b.dataset.id, action: b.dataset.a }); showJobs();
};
