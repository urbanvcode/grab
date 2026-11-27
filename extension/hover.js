// Grab hover buttons on photos and videos.
// Kept tiny: one listener, no page scanning, nothing runs until the mouse is over a picture or video.
// On posts and stories with several items there are two buttons: "This one" and "All".
(() => {
  if (window.__grabHover) return;
  window.__grabHover = true;
  const MIN = 120;
  let host, bar, current = null, hideTimer = 0;

  const ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6"><path d="M12 4v11M7 10l5 5 5-5M5 20h14"/></svg>';

  function make() {
    host = document.createElement('grab-hover');
    host.style.cssText = 'all:initial;position:fixed;z-index:2147483647;top:0;left:0;display:none';
    const root = host.attachShadow({ mode: 'closed' });
    root.innerHTML = `<style>
      .bar{display:flex;gap:4px}
      button{all:unset;cursor:pointer;display:flex;align-items:center;gap:5px;background:rgba(17,19,22,.86);color:#fff;
        font:600 12px system-ui,Segoe UI,sans-serif;padding:6px 9px;border-radius:8px;box-shadow:0 2px 8px rgba(0,0,0,.4);
        border:1px solid rgba(255,255,255,.15);backdrop-filter:blur(4px);white-space:nowrap}
      button:hover{background:#2fbf8f;color:#06170f;border-color:#2fbf8f}
      button.ok{background:#2fbf8f;color:#06170f} button.bad{background:#e5645c}
      svg{width:14px;height:14px}
    </style><div class="bar"></div>`;
    bar = root.querySelector('.bar');
    bar.addEventListener('click', onClick, true);
    host.addEventListener('mouseenter', () => clearTimeout(hideTimer));
    host.addEventListener('mouseleave', scheduleHide);
    document.documentElement.appendChild(host);
  }

  function mediaAt(x, y) {
    for (const el of document.elementsFromPoint(x, y)) {
      if (el === host) return null;
      if (el.tagName === 'IMG' || el.tagName === 'VIDEO') {
        const r = el.getBoundingClientRect();
        if (r.width >= MIN && r.height >= MIN) return el;
      }
    }
    return null;
  }

  function show(el) {
    if (!host) make();
    current = { el, plan: plan(el) };
    const p = current.plan;
    const btns = p.all && p.one ? [['one', 'This one'], ['all', 'All']] : p.all ? [['all', 'All']] : [['one', 'Grab']];
    bar.innerHTML = btns.map(([a, l]) => `<button data-a="${a}" title="${a === 'all' ? 'Download every photo and video of this post or story' : 'Download this one'}">${ICON}<span>${l}</span></button>`).join('');
    const r = el.getBoundingClientRect();
    host.style.display = 'block';
    const w = host.getBoundingClientRect().width || 80;
    host.style.top = Math.max(4, r.top + 8) + 'px';
    host.style.left = Math.max(4, Math.min(window.innerWidth - w - 8, r.right - w - 8)) + 'px';
  }
  function hide() { if (host) host.style.display = 'none'; current = null; }
  function scheduleHide() { clearTimeout(hideTimer); hideTimer = setTimeout(hide, 350); }

  document.addEventListener('mouseover', e => {
    if (e.target === host) return;
    const el = mediaAt(e.clientX, e.clientY);
    if (el) { clearTimeout(hideTimer); if (el !== current?.el) show(el); }
    else if (current) scheduleHide();
  }, { passive: true, capture: true });
  window.addEventListener('scroll', hide, { passive: true, capture: true });
  window.addEventListener('resize', hide, { passive: true });
  document.addEventListener('fullscreenchange', hide);

  function bestImage(img) {
    let best = img.currentSrc || img.src, bw = 0;
    (img.srcset || '').split(',').forEach(part => {
      const [u, w] = part.trim().split(/\s+/);
      const n = parseInt(w) || 0;
      if (u && n > bw) { bw = n; best = new URL(u, location.href).href; }
    });
    return best;
  }

  // Which item of a carousel is shown: the dot that looks different from the others (1-based, 0 = unknown).
  function carouselIndex(box) {
    for (const parent of box.querySelectorAll('div')) {
      const kids = parent.children;
      if (kids.length < 2 || kids.length > 20) continue;
      let ok = true;
      for (const k of kids) {
        const r = k.getBoundingClientRect();
        if (k.tagName !== 'DIV' || k.children.length || r.width > 10 || r.height > 10 || r.width < 3) { ok = false; break; }
      }
      if (!ok) continue;
      const classes = [...kids].map(k => k.className);
      const odd = classes.findIndex(c => classes.filter(x => x === c).length === 1);
      if (odd >= 0) return odd + 1;
    }
    return 0;
  }

  // What "This one" and "All" download for this picture or video.
  function plan(el) {
    const h = location.hostname, path = location.pathname;
    const src = el.tagName === 'IMG' ? bestImage(el) : (el.currentSrc || el.src || el.querySelector('source')?.src || '');
    const fileOk = /^https?:/.test(src) && !/\.m3u8|\.mpd/.test(src);
    let one = fileOk ? { url: src, kind: 'direct' } : { url: location.href, kind: 'auto', useFound: true };
    let all = null;

    if (/instagram\.com|threads\.net/.test(h)) {
      const story = path.match(/^\/stories\/([^/]+)\/(\d+)?/);
      if (story) {
        // A story: this one = the story open now; all = every story of that account.
        if (!fileOk && story[2]) one = { url: location.href, kind: 'auto' };
        all = { url: `${location.origin}/stories/${story[1]}/`, kind: 'photos' };
      } else {
        let post = /\/(p|reels?|tv)\//.test(path) ? location.href : null;
        if (!post) {
          const box = el.closest('article') || el.closest('div[role="dialog"]') || el.parentElement?.parentElement?.parentElement;
          const a = el.closest('a[href*="/p/"],a[href*="/reel/"]') || box?.querySelector('a[href*="/p/"],a[href*="/reel/"]');
          post = a?.href || null;
        }
        if (post) {
          // Several items only when the post shows carousel dots or arrows.
          const box = el.closest('article') || el.closest('div[role="dialog"]') || document;
          const multi = box.querySelector('button[aria-label="Next"],button[aria-label="Go back"],[role="presentation"] ul li ~ li');
          all = multi ? { url: post, kind: 'photos' } : null;
          if (!fileOk || el.tagName === 'VIDEO') {
            // A video: the post link gets it in full quality. In a carousel, only the item shown now.
            const n = multi ? carouselIndex(box) : 0;
            one = multi && !n ? null : { url: post, kind: 'photos', item: n || undefined };
          }
        }
      }
    } else if (/(^|\.)(x|twitter)\.com$/.test(h)) {
      const a = el.closest('article')?.querySelector('a[href*="/status/"]');
      if (a) {
        if (!fileOk) one = { url: a.href, kind: 'auto' };
        const count = el.closest('article').querySelectorAll('[data-testid="tweetPhoto"]').length;
        all = count > 1 ? { url: a.href, kind: 'photos' } : null;
      }
    } else if (/tiktok\.com|youtube\.com|facebook\.com|reddit\.com/.test(h) && !fileOk) {
      one = { url: location.href, kind: 'auto' };
    }
    return { one, all };
  }

  function onClick(e) {
    const b = e.target.closest('button'); if (!b || !current) return;
    e.preventDefault(); e.stopPropagation();
    const msg = current.plan[b.dataset.a];
    if (!msg) return;
    const label = b.querySelector('span'), text = label.textContent;
    label.textContent = '…';
    chrome.runtime.sendMessage({ grabHover: { ...msg, pageUrl: location.href, title: document.title } }, r => {
      const ok = r && r.ok;
      b.className = ok ? 'ok' : 'bad';
      label.textContent = ok ? 'Added' : (r?.error || 'Grab is off');
      setTimeout(() => { b.className = ''; label.textContent = text; }, 1800);
    });
  }
})();
