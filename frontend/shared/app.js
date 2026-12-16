/* StanRobotix Scouting — shared client helpers (loaded on every page). */
/* ─── Interface language ───
 * French pages arrive already translated by the server (backend/i18n.py). This part
 * translates what scripts render afterwards (lists, toasts, dialogs) with the same
 * dictionary, loaded from /i18n.js only for French users. window.t() is safe to call
 * in English too: it then returns the text unchanged. */
(function () {
  const I = window.I18N || null;
  const PAT = I ? I.p.map(([src, fr]) => [new RegExp(src, 's'), fr]) : [];
  window.t = function (text, depth) {
    if (!I || text === null || text === undefined || (depth || 0) > 2) return text;
    const raw = String(text), key = raw.replace(/\s+/g, ' ').trim();
    if (!key) return raw;
    let out = I.d[key];
    if (out === undefined) {
      for (const [rx, fr] of PAT) {
        const m = key.match(rx);
        if (m) { out = fr.replace(/\{(\d)\}/g, (_, i) => { const g = m[+i + 1]; return window.t(g, (depth || 0) + 1); }); break; }
      }
    }
    if (out === undefined || out === key) return raw;
    return raw.slice(0, raw.length - raw.trimStart().length) + out + raw.slice(raw.trimEnd().length);
  };
  window.setLanguage = async function (lang) {
    try { await fetch('/api/language', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ lang }) }); } catch (_) { /* offline: cookie unchanged */ }
    location.reload();
  };
  if (!I) return;

  const SKIP = 'script,style,textarea,code,[translate="no"],.material-symbols-outlined,[contenteditable="true"]';
  const ATTRS = ['placeholder', 'title', 'aria-label', 'alt'];
  const done = new WeakSet();
  function textNode(n) {
    if (done.has(n)) { done.delete(n); return; }
    const p = n.parentElement;
    if (!p || p.closest(SKIP)) return;
    const v = n.nodeValue, out = window.t(v);
    if (out !== v) { done.add(n); n.nodeValue = out; }
  }
  function element(el) {
    if (el.closest(SKIP)) return;
    ATTRS.forEach((a) => {
      const v = el.getAttribute(a);
      if (v) { const out = window.t(v); if (out !== v) el.setAttribute(a, out); }
    });
  }
  function walk(root) {
    if (root.nodeType === 3) return textNode(root);
    if (root.nodeType !== 1) return;
    element(root);
    const w = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    while (w.nextNode()) { const n = w.currentNode; if (n.nodeType === 3) textNode(n); else element(n); }
  }
  const mo = new MutationObserver((records) => {
    for (const r of records) {
      if (r.type === 'childList') r.addedNodes.forEach(walk);
      else if (r.type === 'characterData') textNode(r.target);
      else if (r.type === 'attributes') element(r.target);
    }
  });
  document.addEventListener('DOMContentLoaded', () => {
    walk(document.body);   // what page scripts rendered while the page loaded
    mo.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  });
  ['confirm', 'alert', 'prompt'].forEach((f) => { const orig = window[f].bind(window); window[f] = (msg, ...rest) => orig(window.t(msg), ...rest); });
})();

(function () {
  'use strict';

  // ─── HTML escaping: ALWAYS wrap user data in esc() before innerHTML ───
  const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;', '`': '&#96;' };
  window.esc = function (v) {
    if (v === null || v === undefined) return '';
    return String(v).replace(/[&<>"'`]/g, (c) => ESC[c]);
  };

  // ─── Toasts ───
  window.toast = function (message, type) {
    let root = document.getElementById('toast-root');
    if (!root) {
      root = document.createElement('div');
      root.id = 'toast-root';
      root.setAttribute('role', 'status');
      root.setAttribute('aria-live', 'polite');
      document.body.appendChild(root);
    }
    const el = document.createElement('div');
    el.className = 'toast' + (type ? ' toast-' + type : '');
    const icon = type === 'error' ? 'error' : type === 'success' ? 'check_circle' : 'info';
    el.innerHTML = '<span class="material-symbols-outlined">' + icon + '</span><span></span>';
    el.lastChild.textContent = message;
    root.appendChild(el);
    setTimeout(() => { el.style.opacity = '0'; el.style.transition = 'opacity .3s'; }, 3800);
    setTimeout(() => el.remove(), 4200);
  };

  // ─── API helper ───
  window.apiFetch = function (url, options) {
    options = options || {};
    if (!options.credentials) options.credentials = 'same-origin';
    return fetch(url, options);
  };

  /** JSON request; throws Error(message) on HTTP errors. */
  window.api = async function (url, method, body) {
    const opts = { method: method || 'GET', credentials: 'same-origin', headers: { 'Accept': 'application/json' } };
    if (body instanceof FormData) {
      opts.body = body;
    } else if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(url, opts);
    let data = null;
    try { data = await res.json(); } catch (_) { /* non JSON */ }
    if (!res.ok) {
      if (res.status === 401) { window.location.href = '/login?next=' + encodeURIComponent(location.pathname); }
      const err = new Error((data && (data.error && data.message && data.error !== data.message ? data.message : data.error || data.message)) || ('Request failed (' + res.status + ')'));
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  };

  // ─── Offline submission queue (match / pit scouting) ───
  const QKEY = 'scout.pendingSubmissions.v1';
  const readQ = () => { try { return JSON.parse(localStorage.getItem(QKEY) || '[]'); } catch (_) { return []; } };
  const writeQ = (q) => { localStorage.setItem(QKEY, JSON.stringify(q)); updateQueueBadge(); };

  window.offlineQueue = {
    items: readQ,
    add(url, payload, label) {
      const q = readQ();
      q.push({ url, payload, label: label || url, at: new Date().toISOString() });
      writeQ(q);
    },
    async flush() {
      const q = readQ();
      if (!q.length || !navigator.onLine) return 0;
      const left = [];
      let sent = 0;
      for (const item of q) {
        try {
          const res = await fetch(item.url, { method: 'POST', credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(item.payload) });
          if (res.ok) { sent++; continue; }
          if (res.status >= 400 && res.status < 500 && res.status !== 401 && res.status !== 429) {
            const d = await res.json().catch(() => ({}));
            toast('Could not sync ' + item.label + ': ' + (d.error || res.status), 'error');
            continue; // drop permanently invalid items
          }
          left.push(item);
        } catch (_) { left.push(item); }
      }
      writeQ(left);
      if (sent) toast(sent + ' saved submission' + (sent > 1 ? 's' : '') + ' synced', 'success');
      return sent;
    },
  };

  function updateQueueBadge() {
    const n = readQ().length;
    document.querySelectorAll('[data-queue-count]').forEach((el) => {
      el.textContent = n;
      el.closest('[data-queue-indicator]')?.classList.toggle('hidden', n === 0);
    });
  }

  /** POST JSON; if the network is down, keep it in the offline queue. */
  window.submitOrQueue = async function (url, payload, label) {
    try {
      const data = await window.api(url, 'POST', payload);
      return { ok: true, data };
    } catch (e) {
      if (e.status) throw e; // server answered with an error: show it
      window.offlineQueue.add(url, payload, label);
      return { ok: false, queued: true };
    }
  };

  // ─── Theme ───
  window.setTheme = function (theme) {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('scout.theme', theme);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = theme === 'light' ? '#EEF1F5' : '#141B26';
    document.querySelectorAll('[data-theme-icon]').forEach((i) => { i.textContent = theme === 'light' ? 'dark_mode' : 'light_mode'; });
  };
  window.toggleTheme = function () {
    window.setTheme(document.documentElement.dataset.theme === 'light' ? 'dark' : 'light');
  };

  // ─── Modals / sheets ───
  window.openModal = function (id) {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.remove('hidden');
    el.querySelector('[autofocus], input, select, textarea, button')?.focus();
    document.body.style.overflow = 'hidden';
  };
  window.closeModal = function (id) {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.add('hidden');
    document.body.style.overflow = '';
  };
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    document.querySelectorAll('.modal-backdrop:not(.hidden), [data-sheet]:not(.hidden)').forEach((m) => {
      m.classList.add('hidden');
      document.body.style.overflow = '';
    });
  });
  document.addEventListener('click', (e) => {
    const bd = e.target.closest('.modal-backdrop');
    if (bd && e.target === bd) { bd.classList.add('hidden'); document.body.style.overflow = ''; }
    const closer = e.target.closest('[data-close]');
    if (closer) { const t = document.getElementById(closer.dataset.close); t?.classList.add('hidden'); document.body.style.overflow = ''; }
    const opener = e.target.closest('[data-open]');
    if (opener) { e.preventDefault(); window.openModal(opener.dataset.open); }
  });

  window.confirmAction = function (message) { return window.confirm(message); };

  // ─── Season selector: ?year= ───
  window.setSeason = function (year) {
    const url = new URL(window.location.href);
    url.searchParams.set('year', year);
    window.location.href = url.toString();
  };

  window.logout = async function () {
    try { await fetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin' }); } catch (_) { /* ignore */ }
    window.location.href = '/login';
  };

  window.fmtTime = function (unix) {
    if (!unix) return 'TBD';
    return new Date(unix * 1000).toLocaleTimeString(document.documentElement.lang || undefined, { weekday: 'short', hour: '2-digit', minute: '2-digit' });
  };

  // ─── Online / offline state ───
  function syncOnline() {
    document.body.classList.toggle('is-offline', !navigator.onLine);
    if (navigator.onLine) window.offlineQueue.flush();
  }
  window.addEventListener('online', syncOnline);
  window.addEventListener('offline', syncOnline);

  document.addEventListener('DOMContentLoaded', () => {
    const flash = sessionStorage.getItem('scout.flash');
    if (flash) { sessionStorage.removeItem('scout.flash'); window.toast(flash, 'success'); }
    updateQueueBadge();
    syncOnline();
    if ('serviceWorker' in navigator && location.protocol !== 'file:') {
      navigator.serviceWorker.register('/service-worker.js', { scope: '/' }).catch(() => {});
      navigator.serviceWorker.addEventListener('message', (e) => { if (e.data && e.data.type === 'flush-queue') window.offlineQueue.flush(); });
    }
  });
})();

/* Draw autonomous paths + start positions (normalised 0..1 coords) on a canvas
 * placed over the field image. Individual paths are faint, the average start is a square. */
window.drawAutoPaths = function (canvas, matches, opts) {
  if (!canvas) return;
  opts = opts || {};
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.max(1, rect.width * dpr);
  canvas.height = Math.max(1, rect.height * dpr);
  const ctx = canvas.getContext('2d');
  ctx.scale(dpr, dpr);
  const W = rect.width, H = rect.height;
  ctx.clearRect(0, 0, W, H);
  const parse = (v) => { if (!v || v === 'None') return null; try { return typeof v === 'string' ? JSON.parse(v) : v; } catch (_) { return null; } };
  let sx = 0, sy = 0, n = 0;
  (matches || []).forEach((m) => {
    const strokes = parse(m.auto_trajectory);
    if (Array.isArray(strokes)) {
      strokes.forEach((s) => {
        if (!s || !Array.isArray(s.points) || s.points.length < 2) return;
        ctx.beginPath();
        ctx.globalAlpha = opts.single ? 0.95 : 0.35;
        ctx.strokeStyle = s.color && /^#[0-9a-f]{3,8}$/i.test(s.color) ? s.color : '#3E8BFF';
        ctx.lineWidth = opts.single ? 4 : 3; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
        s.points.forEach((p, i) => (i ? ctx.lineTo(p.x * W, p.y * H) : ctx.moveTo(p.x * W, p.y * H)));
        ctx.stroke();
      });
    }
    const sp = parse(m.starting_position);
    if (sp && typeof sp.x === 'number') {
      ctx.globalAlpha = 0.5; ctx.fillStyle = '#F2C230';
      ctx.beginPath(); ctx.arc(sp.x * W, sp.y * H, 5, 0, Math.PI * 2); ctx.fill();
      sx += sp.x; sy += sp.y; n++;
    }
  });
  ctx.globalAlpha = 1;
  if (n > 1 && !opts.single) {
    const x = (sx / n) * W, y = (sy / n) * H;
    ctx.fillStyle = '#F2C230'; ctx.strokeStyle = '#141B26'; ctx.lineWidth = 2;
    ctx.fillRect(x - 9, y - 9, 18, 18); ctx.strokeRect(x - 9, y - 9, 18, 18);
  }
};

/* ─── Scouting payloads: full export format <-> compact QR format ───
 * Full format is what /api/import-scout-data accepts. Compact keeps QR codes small
 * enough to scan from a phone screen in a noisy stand. */
window.scoutPayload = {
  compact(full) {
    const m = full.metadata || {};
    if (full.technical_specs || full.game_compliance) {
      const ts = full.technical_specs || {}, gc = full.game_compliance || {}, a = full.autonomous || {}, d = ts.dimensions || {};
      return { v: 2, p: 1, t: m.team_key, e: m.event_key || undefined, s: m.scout_id || m.scouter_id || 0,
        ts: [ts.drivetrain, ts.motor_type, ts.motor_count, ts.weight_lbs, d.length_in, d.width_in],
        gc: [gc.max_fuel_capacity, gc.climb_level, gc.intake_type, gc.scoring_preference],
        a: [a.leave_starting_line, a.score_fuel_hub, a.collect_extra_fuel, a.climb_tower_l1].map((b) => (b ? 1 : 0)),
        n: (full.analysis || {}).notes || '', x: full.custom && Object.keys(full.custom).length ? full.custom : undefined };
    }
    const a = full.autonomous || {}, t = full.teleop || {}, sp = a.starting_position;
    return { v: 2, m: m.match_key, t: m.team_key, s: m.scouter_id || 0,
      a: [sp && typeof sp.x === 'number' ? [+sp.x.toFixed(3), +sp.y.toFixed(3)] : null, a.start_balls, a.balls_shot, a.balls_scored, a.climb || 'None'],
      tO: [t.intake_speed, t.shooter_accuracy, t.balls_shot, t.passes_bump ? 1 : 0, t.passes_trench ? 1 : 0],
      e: (full.endgame || {}).climb || 'None', n: full.notes || '',
      x: full.custom && Object.keys(full.custom).length ? full.custom : undefined };
  },
  expand(c) {
    if (c.metadata) return c; // already full
    if (c.p === 1) {
      const ts = c.ts || [], gc = c.gc || [], a = c.a || [];
      return { metadata: { team_key: c.t, event_key: c.e, scout_id: c.s || 0 },
        technical_specs: { drivetrain: ts[0], motor_type: ts[1], motor_count: ts[2], weight_lbs: ts[3], dimensions: { length_in: ts[4], width_in: ts[5] } },
        game_compliance: { max_fuel_capacity: gc[0], climb_level: gc[1], intake_type: gc[2], scoring_preference: gc[3] },
        autonomous: { leave_starting_line: a[0] === 1, score_fuel_hub: a[1] === 1, collect_extra_fuel: a[2] === 1, climb_tower_l1: a[3] === 1 },
        analysis: { notes: c.n }, custom: c.x };
    }
    const a = c.a || [], t = c.tO || [], sp = Array.isArray(a[0]) ? a[0] : null;
    return { metadata: { match_key: c.m, team_key: c.t, scouter_id: c.s },
      autonomous: { starting_position: sp ? { x: +sp[0], y: +sp[1] } : null, start_balls: a[1], balls_shot: a[2], balls_scored: a[3], climb: a[4] || 'None' },
      teleop: { intake_speed: t[0], shooter_accuracy: t[1], balls_shot: t[2], passes_bump: t[3] === 1, passes_trench: t[4] === 1 },
      endgame: { climb: c.e }, notes: c.n, custom: c.x };
  },
  label(full) {
    const m = full.metadata || {};
    return (m.match_key ? m.match_key.split('_').pop().toUpperCase() : 'Pit') + ' · ' + String(m.team_key || '?').replace('frc', '');
  },
};

window.chartColor = function (v) {
  const raw = getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  return raw ? 'rgb(' + raw.split(/\s+/).join(',') + ')' : '#888';
};

/* Heatmap of autonomous starting positions and/or paths (normalised 0..1 coords).
 * opts.mode: 'start' | 'path' | 'both' (default both); opts.fold: rotate blue-side data onto the
 * red side (field is rotationally symmetric) so all robots share one half. */
window.drawHeatmap = function (canvas, matches, opts) {
  if (!canvas) return 0;
  opts = opts || {};
  const mode = opts.mode || 'both';
  const rect = canvas.getBoundingClientRect();
  const W = Math.max(1, Math.round(rect.width)), H = Math.max(1, Math.round(rect.height));
  canvas.width = W; canvas.height = H;
  const ctx = canvas.getContext('2d');
  const parse = (v) => { if (!v || v === 'None') return null; try { return typeof v === 'string' ? JSON.parse(v) : v; } catch (_) { return null; } };
  const fold = (p) => (opts.fold && p.x > 0.5 ? { x: 1 - p.x, y: 1 - p.y } : p);
  const pts = [];
  (matches || []).forEach((m) => {
    if (mode !== 'path') {
      const sp = parse(m.starting_position);
      if (sp && typeof sp.x === 'number') pts.push([fold(sp), 3]);
    }
    if (mode !== 'start') {
      const strokes = parse(m.auto_trajectory);
      (Array.isArray(strokes) ? strokes : []).forEach((s) => {
        const ps = (s && s.points) || [];
        for (let i = 0; i < ps.length; i += Math.max(1, Math.floor(ps.length / 40))) pts.push([fold(ps[i]), 0.6]);
      });
    }
  });
  if (!pts.length) { ctx.clearRect(0, 0, W, H); return 0; }
  const off = document.createElement('canvas'); off.width = W; off.height = H;
  const o = off.getContext('2d');
  const R = Math.max(12, W / 28);
  pts.forEach(([p, w]) => {
    const g = o.createRadialGradient(p.x * W, p.y * H, 0, p.x * W, p.y * H, R);
    g.addColorStop(0, `rgba(0,0,0,${Math.min(1, 0.12 * w)})`); g.addColorStop(1, 'rgba(0,0,0,0)');
    o.fillStyle = g; o.fillRect(p.x * W - R, p.y * H - R, R * 2, R * 2);
  });
  const img = o.getImageData(0, 0, W, H), d = img.data;
  let max = 1; for (let i = 3; i < d.length; i += 4) if (d[i] > max) max = d[i];
  const ramp = [[62, 139, 255], [48, 196, 141], [242, 194, 48], [229, 72, 77]];
  for (let i = 0; i < d.length; i += 4) {
    const a = d[i + 3] / max;
    if (a < 0.03) { d[i + 3] = 0; continue; }
    const t = a * (ramp.length - 1), k = Math.min(ramp.length - 2, Math.floor(t)), f = t - k;
    for (let c = 0; c < 3; c++) d[i + c] = ramp[k][c] + (ramp[k + 1][c] - ramp[k][c]) * f;
    d[i + 3] = Math.round(70 + 170 * a);
  }
  ctx.clearRect(0, 0, W, H); ctx.putImageData(img, 0, 0);
  return pts.length;
};

/* ─── Match notifications ───
 * While the app is open (or in a background tab) it asks the server every minute what
 * is due. Real Web Push (app closed) is handled by the service worker when configured. */
window.scoutNotify = {
  supported: () => 'Notification' in window && 'serviceWorker' in navigator,
  on: () => localStorage.getItem('scout.notify.on') === '1',
  async show(item) {
    if (document.visibilityState === 'visible') {
      window.toast(item.title + ' — ' + item.body);
    }
    if (window.scoutNotify.supported() && Notification.permission === 'granted') {
      const reg = await navigator.serviceWorker.getRegistration();
      const opts = { body: item.body, tag: item.key, data: { url: item.url }, icon: '/static/pwa/icon-192.png' };
      if (reg) reg.showNotification(item.title, opts); else new Notification(item.title, opts);
    }
  },
  async poll() {
    if (!window.scoutNotify.on() || !navigator.onLine) return;
    try {
      const r = await fetch('/api/notifications', { credentials: 'same-origin' });
      if (!r.ok) return;
      const d = await r.json();
      if (!d.enabled) { localStorage.removeItem('scout.notify.on'); return; }
      for (const it of d.items) await window.scoutNotify.show(it);
    } catch (_) { /* offline */ }
  },
  async subscribePush(publicKey) {
    const reg = await navigator.serviceWorker.ready;
    if (!reg.pushManager || !publicKey) return false;
    const b64 = (s) => { const p = '='.repeat((4 - (s.length % 4)) % 4); const raw = atob((s + p).replace(/-/g, '+').replace(/_/g, '/')); return Uint8Array.from([...raw].map((c) => c.charCodeAt(0))); };
    let sub = await reg.pushManager.getSubscription();
    if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64(publicKey) });
    await window.api('/api/push/subscribe', 'POST', sub.toJSON());
    return true;
  },
  async unsubscribePush() {
    const reg = await navigator.serviceWorker.getRegistration();
    const sub = reg && reg.pushManager ? await reg.pushManager.getSubscription() : null;
    if (sub) { try { await window.api('/api/push/subscribe', 'DELETE', { endpoint: sub.endpoint }); } catch (_) {} await sub.unsubscribe(); }
  },
};
if (document.body ? document.body.dataset.member === '1' : true) {
  document.addEventListener('DOMContentLoaded', () => {
    if (document.body.dataset.member !== '1') return;
    window.scoutNotify.poll();
    setInterval(window.scoutNotify.poll, 60000);
  });
}

/* ─── Season custom fields ───
 * Renders the questions a team added in its season form editor, reads and restores
 * the answers. Radios are named "cf__<id>" so they never clash with built-in fields. */
window.customForm = {
  html(fields) {
    const e = window.esc;
    return fields.map((f) => {
      const id = 'cf__' + f.id, help = f.help ? `<p class="text-xs text-muted mt-1">${e(f.help)}</p>` : '';
      const head = `<p class="label" id="${id}-l">${e(f.label)}</p>`;
      if (f.type === 'counter') {
        return `<div data-cf="${e(f.id)}" data-type="counter">${head}<div class="counter" data-cf-counter data-max="${+f.max || 99}" role="group" aria-labelledby="${id}-l"><button type="button" class="minus" aria-label="Less">−</button><output>0</output><button type="button" class="plus" aria-label="More">+</button></div>${help}</div>`;
      }
      if (f.type === 'rating') {
        return `<div data-cf="${e(f.id)}" data-type="rating">${head}<div class="seg" role="radiogroup" aria-labelledby="${id}-l">${[1, 2, 3, 4, 5].map((v) => `<input type="radio" name="${id}" id="${id}-${v}" value="${v}"><label for="${id}-${v}">${v}</label>`).join('')}</div>${help}</div>`;
      }
      if (f.type === 'toggle') {
        return `<div data-cf="${e(f.id)}" data-type="toggle"><label class="flex items-center gap-3 p-3 rounded-xl bg-raised border border-line cursor-pointer min-h-[52px]"><input type="checkbox" class="check"> ${e(f.label)}</label>${help}</div>`;
      }
      if (f.type === 'choice') {
        const opts = f.options || [];
        const ctl = opts.length <= 4
          ? `<div class="seg" role="radiogroup" aria-labelledby="${id}-l">${opts.map((o, i) => `<input type="radio" name="${id}" id="${id}-${i}" value="${e(o)}"><label for="${id}-${i}">${e(o)}</label>`).join('')}</div>`
          : `<select class="field" aria-labelledby="${id}-l"><option value="">Choose…</option>${opts.map((o) => `<option>${e(o)}</option>`).join('')}</select>`;
        return `<div data-cf="${e(f.id)}" data-type="choice">${head}${ctl}${help}</div>`;
      }
      return `<div data-cf="${e(f.id)}" data-type="text"><label class="label" for="${id}">${e(f.label)}</label><input id="${id}" class="field" maxlength="500">${help}</div>`;
    }).join('');
  },
  render(root, fields, onChange) {
    root.innerHTML = window.customForm.html(fields);
    root.querySelectorAll('[data-cf-counter]').forEach((c) => {
      const out = c.querySelector('output'), max = +c.dataset.max;
      c._set = (v) => { out.textContent = Math.max(0, Math.min(max, v)); if (onChange) onChange(); };
      c.querySelector('.plus').addEventListener('click', () => { c._set(+out.textContent + 1); if (navigator.vibrate) navigator.vibrate(15); });
      c.querySelector('.minus').addEventListener('click', () => c._set(+out.textContent - 1));
    });
  },
  read(root) {
    const out = {};
    root.querySelectorAll('[data-cf]').forEach((w) => {
      const k = w.dataset.cf, t = w.dataset.type;
      if (t === 'counter') out[k] = +w.querySelector('output').textContent;
      else if (t === 'toggle') out[k] = w.querySelector('input').checked;
      else if (t === 'text') { const v = w.querySelector('input').value.trim(); if (v) out[k] = v; }
      else {
        const v = w.querySelector('input:checked')?.value ?? w.querySelector('select')?.value;
        if (v) out[k] = t === 'rating' ? +v : v;
      }
    });
    return out;
  },
  fill(root, values) {
    if (!values) return;
    root.querySelectorAll('[data-cf]').forEach((w) => {
      const v = values[w.dataset.cf], t = w.dataset.type;
      if (v === undefined || v === null) return;
      if (t === 'counter') w.querySelector('output').textContent = +v || 0;
      else if (t === 'toggle') w.querySelector('input').checked = !!v;
      else if (t === 'text') w.querySelector('input').value = v;
      else {
        const sel = w.querySelector('select');
        if (sel) sel.value = v;
        else w.querySelectorAll('input').forEach((i) => { i.checked = i.value === String(v); });
      }
    });
  },
};
