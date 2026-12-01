/* Koinonia: menu, country, player, ask, filters, search, prayer tabs, intentions. */
(function () {
  var store = {
    get: function (k, d) { try { var v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
    set: function (k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  };
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var base = document.body.dataset.base || '';
  var getJSON = function (path) { return fetch(base + path).then(function (r) { return r.ok ? r.json() : {}; }).catch(function () { return {}; }); };

  /* ---------- menu (the Menu button, and Rooms on the phone tab bar) ---------- */
  var mb = $('[data-menu]'), nav = $('#nav');
  function toggleMenu(force) {
    var open = nav.classList.toggle('open', force);
    if (mb) { mb.setAttribute('aria-expanded', open); mb.textContent = open ? 'Close' : 'Menu'; }
    return open;
  }
  if (mb && nav) mb.addEventListener('click', function () { toggleMenu(); });
  var sheet = $('#sheet');
  var sheetFrom = null;
  function sheetSet(open, from) {
    if (!sheet) return; sheet.hidden = !open;
    if (open) { sheetFrom = from || null; var f = $('a', sheet); if (f) f.focus({ preventScroll: true }); }
    else if (sheetFrom && sheetFrom.focus) sheetFrom.focus({ preventScroll: true });
    $$('[data-rooms]').forEach(function (b) { b.setAttribute('aria-expanded', open); });
  }
  $$('[data-rooms]').forEach(function (b) { b.addEventListener('click', function () { sheetSet(sheet.hidden, b); }); });
  if (sheet) sheet.addEventListener('click', function (e) { if (e.target === sheet) sheetSet(false); });

  /* ---------- today's Rosary, decade by decade, kept on this device for the day ---------- */
  var pad = function (n) { return (n < 10 ? '0' : '') + n; };
  var nowD = new Date(), dayKey = nowD.getFullYear() + '-' + pad(nowD.getMonth() + 1) + '-' + pad(nowD.getDate());
  var rosary = store.get('k-rosary', null);
  if (!rosary || rosary.d !== dayKey || !rosary.done) rosary = { d: dayKey, done: [] };
  var rosaryLabel = function () {
    var n = rosary.done.length;
    return n >= 5 ? 'Rosary prayed today' : n ? "Today's Rosary, " + n + ' of 5' : "Today's Rosary";
  };
  var rl = $('[data-rosary-list]');
  if (rl) {
    var rosaryNote = $('[data-rosary-note]');
    var paintRosary = function () {
      $$('[data-decade]', rl).forEach(function (b) {
        var on = rosary.done.indexOf(+b.dataset.decade) > -1;
        b.setAttribute('aria-pressed', on); b.parentNode.classList.toggle('done', on);
      });
      if (rosaryNote) { rosaryNote.hidden = false; if (rosary.done.length >= 5) rosaryNote.textContent = 'All five decades prayed today.'; else if (rosary.done.length) rosaryNote.textContent = rosary.done.length + ' of 5 decades prayed today. Kept on this device.'; }
    };
    rl.addEventListener('click', function (e) {
      var b = e.target.closest('[data-decade]'); if (!b) return;
      var i = +b.dataset.decade, at = rosary.done.indexOf(i);
      if (at > -1) rosary.done.splice(at, 1); else rosary.done.push(i);
      store.set('k-rosary', rosary); paintRosary();
    });
    paintRosary();
  }

  /* ---------- the hero follows the clock: one line for the hour, and the fitting prayer first ---------- */
  var nowActs = $('[data-now]');
  if (nowActs) {
    var nowHr = nowD.getHours() + nowD.getMinutes() / 60, nowWd = nowD.getDay();
    var nowHour = (nowHr >= 20 || nowHr < 4) ? ['Night Prayer', 'compline'] : nowHr < 11 ? ['Morning Prayer', 'lauds'] : nowHr < 16 ? ['Midday Prayer', 'sext'] : ['Evening Prayer', 'vespers'];
    var nowLinks = {
      readings: ['Mass readings', nowActs.dataset.readings],
      hours: [nowHour[0], 'https://universalis.com/' + nowHour[1] + '.htm'],
      rosary: [rosaryLabel(), base + 'pray/#today'],
      angelus: ['Pray the Angelus', base + 'pray/#pr-angelus'],
      mass: ['Find a Mass', 'https://www.masstimes.org/']
    };
    var nowPlan = nowWd === 0 && nowHr >= 4 && nowHr < 18 ? ["It is the Lord's Day. Find a Mass near you.", 'mass', 'readings', 'hours']
      : (nowHr >= 20 || nowHr < 4) ? ['Look back over the day, then pray Night Prayer.', 'hours', 'rosary', 'readings']
      : nowHr < 9 ? ["Begin the day with the Church's morning prayer.", 'hours', 'readings', 'rosary']
      : nowHr < 11.5 ? ['Hear what the Church reads at Mass today.', 'readings', 'hours', 'rosary']
      : nowHr < 13 && nowActs.dataset.season !== 'Easter' ? ['It is noon. The Church stops to pray the Angelus.', 'angelus', 'readings', 'rosary']
      : nowHr < 16 ? ['A good hour for the Rosary. Today, the ' + (nowActs.dataset.rosary || '') + ' Mysteries.', 'rosary', 'readings', 'hours']
      : ['Evening Prayer gives the day back to God.', 'hours', 'rosary', 'readings'];
    if (nowPlan[1] === 'rosary' && rosary.done.length >= 5) nowPlan = ['The Rosary is prayed for today.', 'readings', 'hours', 'rosary'];
    var nowSay = $('[data-now-say]');
    if (nowSay) { nowSay.textContent = nowPlan[0]; nowSay.hidden = false; }
    nowActs.textContent = '';
    nowPlan.slice(1).forEach(function (k, i) {
      var a = document.createElement('a'); a.className = 'btn ' + (i ? 'btn-glass' : 'btn-hero'); a.href = nowLinks[k][1];
      if (k === 'hours') { var dot = document.createElement('span'); dot.className = 'live'; dot.setAttribute('aria-hidden', 'true'); a.appendChild(dot); }
      a.appendChild(document.createTextNode(nowLinks[k][0])); nowActs.appendChild(a);
    });
  }
  /* a count of days is worked out on the reader's own calendar */
  $$('[data-until]').forEach(function (el) {
    var u = el.dataset.until.split('-'), n = Math.round((new Date(+u[0], +u[1] - 1, +u[2]) - new Date(nowD.getFullYear(), nowD.getMonth(), nowD.getDate())) / 864e5);
    if (n > 0) el.textContent = n + ' ' + (n === 1 ? el.dataset.one : el.dataset.many); else el.hidden = true;
  });
  var greet = $('[data-greet]');
  if (greet) { var gh = new Date().getHours(); greet.textContent = (gh < 5 ? 'Good evening' : gh < 12 ? 'Good morning' : gh < 18 ? 'Good afternoon' : 'Good evening') + '. '; }

  /* ---------- the top bar is clear over the hero and solid once you scroll ---------- */
  if (document.body.classList.contains('at-top')) {
    var hero = $('.hero,.page-head'), ticking = false;
    /* three states: clear at the very top, tinted glass while the header passes beneath, white after it */
    var setTop = function () {
      ticking = false; var y = window.scrollY, edge = hero ? hero.offsetHeight - 70 : 40;
      document.body.classList.toggle('at-top', y < 10);
      document.body.classList.toggle('over-head', y >= 10 && y < edge);
    };
    window.addEventListener('scroll', function () { if (!ticking) { ticking = true; requestAnimationFrame(setTop); } }, { passive: true });
    setTop();
  }

  /* ---------- shelves: arrows where there is a mouse ---------- */
  var fine = window.matchMedia && matchMedia('(hover:hover) and (pointer:fine)').matches;
  function rowNav(scope) {
    if (!fine) return;
    $$('.row', scope).forEach(function (row) {
      if (row._nav || row.scrollWidth <= row.clientWidth + 8) return;
      var head = row.previousElementSibling;
      if (!head || !head.classList.contains('band-head')) head = row.parentNode.previousElementSibling;
      if (!head || !head.classList.contains('band-head')) return;
      row._nav = true;
      var nav = document.createElement('div'); nav.className = 'row-nav';
      var mk = function (dir, label, d) {
        var b = document.createElement('button'); b.type = 'button'; b.setAttribute('aria-label', label);
        b.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>';
        b.addEventListener('click', function () { row.scrollBy({ left: dir * row.clientWidth * .8, behavior: 'smooth' }); });
        nav.appendChild(b); return b;
      };
      var prev = mk(-1, 'Scroll back', 'M15 5l-7 7 7 7'), next = mk(1, 'Scroll on', 'M9 5l7 7-7 7');
      var sync = function () { prev.disabled = row.scrollLeft < 8; next.disabled = row.scrollLeft + row.clientWidth > row.scrollWidth - 8; };
      row.addEventListener('scroll', sync, { passive: true }); sync();
      var more = head.querySelector('.more'); head.insertBefore(nav, more || null);
    });
  }

  /* ---------- the home switcher: one panel at a time, remembered on this device ---------- */
  (function () {
  var seg = $('[data-tabs]');
  if (!seg) return;
  {
    var tabs = $$('[role=tab]', seg).filter(function (t) { return document.getElementById(t.getAttribute('aria-controls')); });
    $$('[role=tab]', seg).forEach(function (t) { if (tabs.indexOf(t) < 0) t.remove(); });
    var panels = tabs.map(function (t) { return document.getElementById(t.getAttribute('aria-controls')); });
    var wrapP = panels[0].parentNode, at = 0;
    seg.style.setProperty('--n', tabs.length);
    var show = function (i, focus) {
      wrapP.style.setProperty('--dir', i >= at ? 1 : -1); at = i;
      tabs.forEach(function (t, k) { t.setAttribute('aria-selected', k === i); t.tabIndex = k === i ? 0 : -1; panels[k].hidden = k !== i; });
      seg.style.setProperty('--i', i);
      if (focus) tabs[i].focus();
      store.set('k-tab', tabs[i].id);
      rowNav(panels[i]);
    };
    tabs.forEach(function (t, k) {
      t.addEventListener('click', function () { show(k); });
      t.addEventListener('keydown', function (e) {
        if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); show((k + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length, true); }
        else if (e.key === 'Home') { e.preventDefault(); show(0, true); }
        else if (e.key === 'End') { e.preventDefault(); show(tabs.length - 1, true); }
      });
    });
    seg.hidden = false; wrapP.classList.add('is-tabbed');
    var saved = store.get('k-tab', ''), start = Math.max(0, tabs.map(function (t) { return t.id; }).indexOf(saved));
    wrapP.classList.add('no-anim'); show(start);
    requestAnimationFrame(function () { requestAnimationFrame(function () { wrapP.classList.remove('no-anim'); }); });
  }
  })();
  rowNav(document);

  /* ---------- new since the last visit: a count on each tab and a dot on each new thing ---------- */
  var prev = 0;
  try {
    var sp = sessionStorage.getItem('k-prev');
    if (sp === null) { sp = String(store.get('k-visit', 0) || 0); sessionStorage.setItem('k-prev', sp); }
    prev = +sp || 0;
  } catch (e) {}
  if (!store.get('k-first', 0)) store.set('k-first', store.get('k-visit', 0) || Date.now());
  store.set('k-visit', Date.now());
  if (prev) {
    $$('.panel').forEach(function (p) {
      var n = 0;
      $$('[data-t]', p).forEach(function (x) { var w = Date.parse(x.dataset.t); if (w && w > prev) { n++; x.classList.add('is-new'); } });
      var tab = document.querySelector('[aria-controls="' + p.id + '"]');
      if (n && tab) { var b = document.createElement('span'); b.className = 'seg-n'; b.textContent = n > 9 ? '9+' : n; b.setAttribute('aria-label', n + ' new'); tab.appendChild(b); }
    });
  }

  /* ---------- pick up where you left off: the last things opened, kept on this device ---------- */
  var recent = store.get('k-recent', []) || [];
  function remember(item) {
    if (!item || !item.t || !item.u) return;
    recent = recent.filter(function (x) { return x.u !== item.u; });
    item.w = Date.now(); recent.unshift(item); recent = recent.slice(0, 12);
    store.set('k-recent', recent);
  }
  window.koinoniaRemember = remember;
  document.addEventListener('click', function (e) {
    var y = e.target.closest('[data-yt]');
    if (y && y.dataset.yt) { remember({ t: (y.getAttribute('aria-label') || '').replace(/^Play /, '').slice(0, 110), u: 'https://www.youtube.com/watch?v=' + y.dataset.yt, r: 'watch' }); return; }
    var a = e.target.closest('a[href]');
    if (!a || !a.closest('main') || a.closest('.hero,.near-card,.you,.jump,.sources,.panel-links,.band-head,.bod-links,.book-actions')) return;
    if (!/^https?:/.test(a.getAttribute('href')) || a.host === location.host || a.classList.contains('btn') || a.classList.contains('more')) return;
    var card = a.closest('.vid,.epc,.tcard,article,li') || a;
    var from = a.classList.contains('vid-link') ? $('.vid-name', card) : ($('.lead-title', a) || a);
    var text = ((from || a).textContent || '').replace(/\s+/g, ' ').trim();
    if (text.length < 8) return;
    remember({ t: text.slice(0, 110), u: a.href, r: (a.closest('[data-r]') || document.body).dataset.r || '' });
  }, true);
  var you = $('[data-you]');
  if (you) {
    var youBack = $('[data-you-back]', you), youList = $('[data-you-list]', you);
    var ROOM = { read: 'Read', watch: 'Watch', listen: 'Listen', pray: 'Pray', learn: 'Learn', life: 'Life', gather: 'Gather', serve: 'Serve', shop: 'Shop', church: 'Church', near: 'Near you' };
    var paintYou = function () {
      var fresh = recent.filter(function (x) { return Date.now() - x.w < 30 * 864e5; }).slice(0, 3);
      youList.textContent = '';
      fresh.forEach(function (x) {
        var li = document.createElement('li'), a = document.createElement('a'), r = document.createElement('span'), tt = document.createElement('span'), w = document.createElement('span');
        var days = Math.floor((Date.now() - x.w) / 864e5);
        a.href = x.u; if (x.r) a.dataset.r = x.r;
        r.className = 'you-room'; r.textContent = ROOM[x.r] || 'Koinonia';
        tt.className = 'you-t'; tt.textContent = x.t;
        w.className = 'you-w'; w.textContent = days < 1 ? 'Today' : days < 2 ? 'Yesterday' : days + ' days ago';
        a.appendChild(r); a.appendChild(tt); a.appendChild(w); li.appendChild(a); youList.appendChild(li);
      });
      youBack.hidden = !fresh.length; document.documentElement.classList.toggle('has-recent', fresh.length > 0);
    };
    $('[data-you-clear]', you).addEventListener('click', function () { recent = []; store.set('k-recent', recent); paintYou(); });
    paintYou();
  }

  /* ---------- search over any page ---------- */
  var HUE = { Read: 255, Books: 255, Watch: 25, Listen: 300, Pray: 160, Learn: 80, Life: 350, Gather: 200, Serve: 50, Shop: 130, Church: 275, 'Near you': 225,
    Cathedrals: 275, Basilicas: 275, Churches: 275, Dioceses: 275, 'National shrines': 160, 'Universities and colleges': 80, Seminaries: 80, Schools: 80 };
  var so = $('#so'), soq = $('#soq'), sor = $('#sor'), sohint = $('#sohint'), index = null, lastFocus = null;
  function soRender() {
    var words = soq.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    sor.textContent = '';
    var rooms = $('#sorooms'), chips = $('#sochips');
    if (rooms) rooms.hidden = words.length > 0; if (chips) chips.hidden = words.length > 0;
    if (!words.length || !index) { sohint.hidden = false; sohint.textContent = 'Popular searches'; return; }
    var hits = index.filter(function (r) { return words.every(function (w) { return r.q.indexOf(w) > -1; }); });
    hits.sort(function (a, b) { return (b.n.indexOf(words[0]) > -1) - (a.n.indexOf(words[0]) > -1); });
    sohint.hidden = hits.length > 0; if (!hits.length) sohint.textContent = 'Nothing matches. Try a broader word.';
    hits.slice(0, 30).forEach(function (r) {
      var li = document.createElement('li'), a = document.createElement('a');
      a.href = /^https?:/.test(r.u) ? r.u : base + r.u;
      var m = document.createElement('span'); m.className = 'tile-m'; m.style.setProperty('--h', HUE[r.room] || 245); m.textContent = (r.name.replace(/^(The|A|An|St\.?|Saint)\s+/i, '').match(/[A-Za-z0-9]/) || ['+'])[0].toUpperCase();
      var t = document.createElement('div'), b = document.createElement('b'), rm = document.createElement('span'), d = document.createElement('span');
      b.textContent = r.name; rm.className = 'r'; rm.textContent = r.room; b.appendChild(rm); d.className = 'd'; d.textContent = r.desc;
      t.appendChild(b); t.appendChild(d); a.appendChild(m); a.appendChild(t); li.appendChild(a); sor.appendChild(li);
    });
    if (hits.length > 30) {
      var li = document.createElement('li'), a = document.createElement('a');
      a.className = 'so-all'; a.href = base + 'directory/?q=' + encodeURIComponent(soq.value.trim()); a.textContent = 'See all ' + hits.length + ' results';
      li.appendChild(a); sor.appendChild(li);
    }
  }
  function soOpen() {
    if (!so) return; lastFocus = document.activeElement;
    so.hidden = false; document.body.classList.add('so-open'); soq.focus();
    if (!index) getJSON('assets/search.json').then(function (rows) {
      index = (rows.length ? rows : []).map(function (r) {
        return { name: r[0], desc: r[1], u: r[2], room: r[3], n: r[0].toLowerCase(), q: (r[0] + ' ' + r[1] + ' ' + r[3] + ' ' + r[4]).toLowerCase() };
      });
      soRender();
    });
  }
  function soClose() { so.hidden = true; document.body.classList.remove('so-open'); if (lastFocus && lastFocus.focus) lastFocus.focus(); }
  if (so) {
    $$('[data-search-open]').forEach(function (a) { a.addEventListener('click', function (e) { e.preventDefault(); soOpen(); }); });
    $$('[data-so-close]').forEach(function (b) { b.addEventListener('click', soClose); });
    $$('[data-q]', so).forEach(function (b) { b.addEventListener('click', function () { soq.value = b.dataset.q; soq.dispatchEvent(new Event('input')); soq.focus(); }); });
    $$('[data-search-focus]').forEach(function (inp) {
      inp.addEventListener('focus', function () { inp.blur(); soOpen(); });
      var hints = (inp.dataset.hints || '').split('|').filter(Boolean), hi = 0;
      if (hints.length > 1 && !(window.matchMedia && matchMedia('(prefers-reduced-motion:reduce)').matches)) {
        setInterval(function () { if (so.hidden) { hi = (hi + 1) % hints.length; inp.placeholder = hints[hi]; } }, 3200);
      }
    });
    so.addEventListener('click', function (e) { if (e.target === so) soClose(); });
    var morePlaces = false;
    soq.addEventListener('input', function () {
      soRender();
      if (!morePlaces && index && soq.value.trim().length >= 3) {
        morePlaces = true;
        getJSON('assets/search-places.json').then(function (rows) {
          (rows.length ? rows : []).forEach(function (r) {
            index.push({ name: r[0], desc: r[1] + ' in ' + r[3], u: r[2], room: r[1], n: r[0].toLowerCase(), q: (r[0] + ' ' + r[1] + ' ' + r[3]).toLowerCase() });
          });
          soRender();
        });
        getJSON('assets/search-books.json').then(function (rows) {
          (rows.length ? rows : []).forEach(function (r) {
            index.push({ name: r[0], desc: 'A book by ' + r[1], u: 'read/books/book/?id=' + r[2], room: 'Books', n: r[0].toLowerCase(), q: (r[0] + ' ' + r[1] + ' book').toLowerCase() });
          });
          soRender();
        });
      }
    });
    soq.addEventListener('keydown', function (e) {
      var items = $$('a', sor), cur = items.indexOf($('a.is-active', sor));
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault(); if (!items.length) return;
        var next = e.key === 'ArrowDown' ? (cur + 1) % items.length : (cur <= 0 ? items.length - 1 : cur - 1);
        if (cur > -1) items[cur].classList.remove('is-active');
        items[next].classList.add('is-active'); items[next].scrollIntoView({ block: 'nearest' });
      } else if (e.key === 'Enter') { var go = items[cur > -1 ? cur : 0]; if (go) location.href = go.href; }
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && sheet && !sheet.hidden) sheetSet(false);
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); if (so.hidden) soOpen(); else soClose(); return; }
      if (e.key === 'Escape' && !so.hidden) soClose();
      else if (e.key === '/' && so.hidden && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)) { e.preventDefault(); soOpen(); }
    });
  }

  /* ---------- country: guessed from the time zone, kept on this device ---------- */
  function applyCountry(cc, names) {
    var c = names[cc]; if (!c) return;
    $$('[data-country-name]').forEach(function (n) { n.textContent = c.t; });
    $$('[data-country-link]').forEach(function (a) { a.href = base + 'near/' + cc.toLowerCase() + '/'; });
    var moved = 0;
    $$('[data-local-list]').forEach(function (ul) {
      var local = $$('li[data-cc]', ul).filter(function (li) { return (' ' + li.dataset.cc + ' ').indexOf(' ' + cc + ' ') > -1; });
      var few = local.length * 2 <= ul.children.length; /* mark them only where they are the exception */
      local.reverse().forEach(function (li) { if (few) li.classList.add('is-local'); ul.insertBefore(li, ul.firstChild); moved++; });
    });
    $$('[data-localbar]').forEach(function (b) { b.hidden = !moved; });
    $$('[data-near-current]').forEach(function (b) { b.hidden = false; });
    var panel = $('[data-near]');
    if (panel) {
      var href = base + 'near/' + cc.toLowerCase() + '/';
      panel.textContent = '';
      var h = document.createElement('h2'); h.textContent = 'The Church in ' + c.t; panel.appendChild(h);
      var p = document.createElement('p');
      p.textContent = c.d + (c.d === 1 ? ' diocese' : ' dioceses') + (c.e ? ' and ' + c.e + (c.e === 1 ? ' listing' : ' listings') + ' from ' + c.t + '.' : '.');
      panel.appendChild(p);
      var links = document.createElement('p'); links.className = 'near-links';
      [['See the Church in ' + c.t, href, 'btn btn-hero'], ['Find a Mass', 'https://www.masstimes.org/', 'btn btn-glass'], ['Change country', base + 'near/', '']].forEach(function (l) {
        var a = document.createElement('a'); a.href = l[1]; a.textContent = l[0]; if (l[2]) a.className = l[2]; links.appendChild(a);
      });
      panel.appendChild(links);
      var wrap = $('[data-near-wrap]');
      if (wrap && c.p) {
        var im = document.createElement('img'), cr = document.createElement('a');
        im.className = 'near-img'; im.alt = ''; im.loading = 'lazy'; im.referrerPolicy = 'no-referrer';
        im.addEventListener('load', function () { wrap.classList.add('has-photo'); });
        im.addEventListener('error', function () { im.remove(); cr.remove(); });
        im.src = c.p;
        cr.className = 'near-credit'; cr.href = base + 'credits/'; cr.textContent = c.pn + ', photo credit';
        wrap.insertBefore(im, wrap.firstChild); wrap.appendChild(cr);
      }
    }
    $$('[data-make-home]').forEach(function (b) {
      if (b.dataset.makeHome === cc) { b.textContent = 'This is set as your country'; b.disabled = true; }
    });
  }
  var needsCountry = $('[data-local-list],[data-near],[data-near-current],[data-make-home]');
  if (needsCountry) {
    getJSON('assets/countries.json').then(function (names) {
      var saved = store.get('k-cc', null);
      if (saved && saved.cc) { applyCountry(saved.cc, names); return; }
      if (saved && saved.none) return;
      var tz = ''; try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch (e) {}
      if (!tz) return;
      getJSON('assets/tz.json').then(function (map) {
        var cc = map[tz]; if (!cc || !names[cc]) return;
        store.set('k-cc', { cc: cc, auto: true }); applyCountry(cc, names);
      });
    });
    $$('[data-make-home]').forEach(function (b) {
      b.addEventListener('click', function () { store.set('k-cc', { cc: b.dataset.makeHome }); location.reload(); });
    });
    $$('[data-country-clear]').forEach(function (b) {
      b.addEventListener('click', function () { store.set('k-cc', { none: true }); location.reload(); });
    });
  }

  /* ---------- podcast player ---------- */
  var player = $('#player'), audio = $('#audio');
  function openPlayer(d, autoplay, at) {
    if (!player) return;
    player.hidden = false; document.body.classList.add('has-player');
    $('#playerShow').textContent = d.show || '';
    $('#playerTitle').textContent = d.title || '';
    var art = $('#playerArt');
    if (d.art) { art.src = d.art; art.hidden = false; } else { art.hidden = true; }
    if (audio.getAttribute('src') !== d.audio) { audio.src = d.audio; }
    if (at) { audio.addEventListener('loadedmetadata', function once() { audio.currentTime = at; audio.removeEventListener('loadedmetadata', once); }); }
    if (autoplay) { audio.play().catch(function () {}); }
    $$('.play').forEach(function (b) { b.setAttribute('aria-pressed', b.dataset.audio === d.audio ? 'true' : 'false'); });
    store.set('k-now', { audio: d.audio, title: d.title, show: d.show, art: d.art, t: at || 0 });
  }
  document.addEventListener('click', function (e) {
    var b = e.target.closest('.play');
    if (!b) return;
    if (b.dataset.audio === audio.getAttribute('src') && !audio.paused) { audio.pause(); return; }
    openPlayer({ audio: b.dataset.audio, title: b.dataset.title, show: b.dataset.show, art: b.dataset.art }, true);
  });
  if (audio) {
    var last = 0;
    audio.addEventListener('timeupdate', function () {
      if (Math.abs(audio.currentTime - last) < 5) return;
      last = audio.currentTime;
      var n = store.get('k-now', null); if (n) { n.t = audio.currentTime; store.set('k-now', n); }
    });
    $('#playerClose').addEventListener('click', function () {
      audio.pause(); player.hidden = true; document.body.classList.remove('has-player'); store.set('k-now', null);
      $$('.play').forEach(function (b) { b.setAttribute('aria-pressed', 'false'); });
    });
    var saved = store.get('k-now', null);
    if (saved && saved.audio) openPlayer(saved, false, saved.t);
  }

  /* ---------- ask ---------- */
  $$('[data-ask]').forEach(function (f) {
    f.addEventListener('submit', function (e) {
      e.preventDefault();
      var q = f.querySelector('input').value.trim();
      if (!q) return;
      var note = f.querySelector('[data-ask-note]');
      var done = function () { if (note) note.textContent = 'Your question is copied. Paste it into Magisterium AI in the tab that just opened.'; };
      if (navigator.clipboard) navigator.clipboard.writeText(q).then(done, done); else done();
      window.open('https://www.magisterium.com/', '_blank', 'noopener');
    });
  });
  $$('.suggestion').forEach(function (b) {
    b.addEventListener('click', function () { var i = $('#askq'); i.value = b.dataset.q; i.focus(); });
  });

  /* ---------- source filter chips ---------- */
  $$('[data-filter]').forEach(function (bar) {
    var list = document.getElementById(bar.dataset.filter);
    bar.addEventListener('click', function (e) {
      var c = e.target.closest('.chip'); if (!c) return;
      $$('.chip', bar).forEach(function (x) { x.setAttribute('aria-pressed', x === c ? 'true' : 'false'); });
      var v = c.dataset.value;
      $$('[data-source]', list).forEach(function (it) { it.hidden = v && it.dataset.source !== v; });
    });
  });

  /* ---------- search everything ---------- */
  var dq = $('[data-dir-search]');
  if (dq) {
    var items = $$('.dir-item'), cnt = $('#dircount');
    items.forEach(function (i) { i.dataset.q = i.textContent.toLowerCase(); });
    var run = function () {
      var words = dq.value.trim().toLowerCase().split(/\s+/).filter(Boolean), shown = 0;
      items.forEach(function (i) {
        var hit = words.every(function (w) { return i.dataset.q.indexOf(w) > -1; });
        i.hidden = !hit; if (hit) shown++;
      });
      $$('.dir-cat').forEach(function (c) { c.hidden = !$$('.dir-item', c).some(function (i) { return !i.hidden; }); });
      $$('[data-dir-sec]').forEach(function (c) { c.hidden = !$$('.dir-cat', c).some(function (i) { return !i.hidden; }); });
      cnt.textContent = words.length ? (shown ? shown + ' of ' + items.length + ' match' : 'Nothing matches "' + dq.value + '". Try a broader word.') : '';
    };
    dq.addEventListener('input', function () {
      $$('.is-collapsed').forEach(function (u) { u.classList.remove('is-collapsed'); }); $$('.show-all').forEach(function (b) { b.remove(); });
      run();
    });
    var pre = new URLSearchParams(location.search).get('q');
    if (pre) { dq.value = pre; run(); }
  }
  var cq = $('[data-country-search]');
  if (cq) {
    cq.addEventListener('input', function () {
      var q = cq.value.trim().toLowerCase();
      $$('.countries li').forEach(function (li) { li.hidden = q && li.dataset.country.indexOf(q) === -1; });
    });
  }

  /* ---------- prayer tabs ---------- */
  var tabs = $$('.prayer-tabs [role=tab]');
  function select(t) {
    tabs.forEach(function (x) {
      var on = x === t; x.setAttribute('aria-selected', on); x.tabIndex = on ? 0 : -1;
      document.getElementById(x.getAttribute('aria-controls')).hidden = !on;
    });
  }
  tabs.forEach(function (t, i) {
    t.addEventListener('click', function () { select(t); });
    t.addEventListener('keydown', function (e) {
      var d = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
      if (d) { e.preventDefault(); var n = tabs[(i + d + tabs.length) % tabs.length]; select(n); n.focus(); }
    });
  });
  /* a prayer can be opened by its address, as the home page does for the Angelus at noon */
  var openPrayer = function () {
    if (!/^#pr-/.test(location.hash)) return;
    var wantTab = tabs.filter(function (x) { return '#' + x.getAttribute('aria-controls') === location.hash; })[0];
    if (wantTab) { select(wantTab); requestAnimationFrame(function () { (wantTab.closest('.prayers') || wantTab).scrollIntoView({ block: 'start' }); }); }
  };
  if (tabs.length) { openPrayer(); window.addEventListener('hashchange', openPrayer); }

  /* ---------- intentions (stay on this device) ---------- */
  var form = $('[data-intentions]');
  if (form) {
    var ul = $('#intentions'), list = store.get('k-intentions', []);
    var render = function () {
      ul.innerHTML = '';
      list.forEach(function (t, i) {
        var li = document.createElement('li'); var s = document.createElement('span'); s.textContent = t;
        var b = document.createElement('button'); b.type = 'button'; b.textContent = 'Remove';
        b.setAttribute('aria-label', 'Remove intention: ' + t);
        b.addEventListener('click', function () { list.splice(i, 1); store.set('k-intentions', list); render(); });
        li.appendChild(s); li.appendChild(b); ul.appendChild(li);
      });
    };
    form.addEventListener('submit', function (e) {
      e.preventDefault(); var inp = form.querySelector('input'), v = inp.value.trim(); if (!v) return;
      list.unshift(v); list = list.slice(0, 40); store.set('k-intentions', list); inp.value = ''; render();
    });
    render();
  }

  /* ---------- view desktop version (mobile) ---------- */
  var vp = document.querySelector('meta[name=viewport]');
  if (store.get('k-desktop', false)) vp.setAttribute('content', 'width=1200');
  $$('[data-desktop-toggle]').forEach(function (a) {
    if (store.get('k-desktop', false)) a.textContent = 'View mobile version';
    a.addEventListener('click', function (e) {
      e.preventDefault(); var on = !store.get('k-desktop', false); store.set('k-desktop', on);
      vp.setAttribute('content', on ? 'width=1200' : 'width=device-width, initial-scale=1');
      a.textContent = on ? 'View mobile version' : 'View desktop version';
    });
  });

  /* ---------- saved: a bookmark on every listing, kept on this device ---------- */
  var saved = store.get('k-saved', []) || [];
  function isSaved(u) { return saved.some(function (x) { return x.u === u; }); }
  function paintCount() { $$('[data-saved-count]').forEach(function (n) { n.hidden = !saved.length; n.textContent = saved.length; }); }
  function addSaveButtons(root) {
    $$('.dir-item', root).forEach(function (li) {
      if (li.querySelector('.save')) return;
      var a = li.querySelector('a[href]'); if (!a) return;
      var u = a.href, b = document.createElement('button');
      b.type = 'button'; b.className = 'save';
      b.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.5 4h11v16l-5.5-3.8L6.5 20z"/></svg>';
      b.setAttribute('aria-pressed', isSaved(u)); b.setAttribute('aria-label', 'Save ' + a.textContent);
      b.addEventListener('click', function () {
        var on = !isSaved(u);
        if (on) { var p = li.querySelector('p'), t = li.querySelector('.tile-m'); saved.unshift({ n: a.textContent, u: u, d: p ? p.textContent : '', m: t ? t.textContent : a.textContent.charAt(0) }); }
        else saved = saved.filter(function (x) { return x.u !== u; });
        store.set('k-saved', saved); b.setAttribute('aria-pressed', on); paintCount(); renderSaved();
      });
      li.appendChild(b);
    });
  }
  function renderSaved() {
    $$('[data-saved-list]').forEach(function (ul) {
      var lim = +ul.dataset.limit || 999; ul.textContent = '';
      saved.slice(0, lim).forEach(function (x) {
        var li = document.createElement('li'), t = document.createElement('span'), d = document.createElement('div'), a = document.createElement('a'), p = document.createElement('p');
        li.className = 'dir-item'; t.className = 'tile-m'; t.textContent = x.m; a.href = x.u; a.textContent = x.n; p.textContent = x.d;
        d.appendChild(a); d.appendChild(p); li.appendChild(t); li.appendChild(d); ul.appendChild(li);
      });
      addSaveButtons(ul);
    });
    $$('[data-saved-home]').forEach(function (x) { x.hidden = !saved.length; });
    $$('[data-saved-empty]').forEach(function (x) { x.hidden = saved.length > 0; });
  }
  addSaveButtons(document); paintCount(); renderSaved();

  /* ---------- long lists open on request ---------- */
  $$('.shelf .dir-list').forEach(function (ul) {
    if (ul.children.length <= 7) return;
    ul.classList.add('is-collapsed');
    var b = document.createElement('button'); b.type = 'button'; b.className = 'btn btn-quiet show-all'; b.textContent = 'Show all ' + ul.children.length;
    b.addEventListener('click', function () { ul.classList.remove('is-collapsed'); b.remove(); });
    ul.after(b);
  });

  /* ---------- the rail follows the category on screen ---------- */
  var rail = $('.rail');
  if (rail && 'IntersectionObserver' in window) {
    var links = {}; $$('a[href^="#"]', rail).forEach(function (a) { links[a.getAttribute('href').slice(1)] = a; });
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        var a = links[e.target.id]; if (!e.isIntersecting || !a) return;
        $$('a[aria-current]', rail).forEach(function (x) { x.removeAttribute('aria-current'); });
        a.setAttribute('aria-current', 'true');
        if (rail.scrollWidth > rail.clientWidth) rail.scrollTo({ left: a.offsetLeft - 20, behavior: 'smooth' });
      });
    }, { rootMargin: '-25% 0px -65% 0px' });
    $$('.shelf .dir-cat').forEach(function (x) { io.observe(x); });
  }
  /* ---------- video plays here: a tile opens the player over the page ---------- */
  var ytBox = null, ytFrom = null;
  function ytClose() {
    if (!ytBox || ytBox.hidden) return;
    $('.yt-frame', ytBox).textContent = ''; ytBox.hidden = true; document.documentElement.style.overflow = '';
    if (ytFrom && ytFrom.focus) ytFrom.focus();
  }
  function ytOpen(id, title, from) {
    if (!ytBox) {
      ytBox = document.createElement('div'); ytBox.className = 'yt'; ytBox.hidden = true;
      ytBox.setAttribute('role', 'dialog'); ytBox.setAttribute('aria-modal', 'true'); ytBox.setAttribute('aria-label', 'Video');
      ytBox.innerHTML = '<div class="yt-box"><div class="yt-frame"></div><div class="yt-bar"><p class="yt-title"></p><button type="button" class="yt-share" hidden>Share</button><a class="yt-out" target="_blank" rel="noopener">YouTube</a><button type="button" class="yt-close">Close</button></div></div>';
      document.body.appendChild(ytBox);
      ytBox.addEventListener('click', function (e) { if (e.target === ytBox || e.target.closest('.yt-close')) ytClose(); });
      document.addEventListener('keydown', function (e) { if (e.key === 'Escape') ytClose(); });
      $('.yt-share', ytBox).addEventListener('click', function () {
        navigator.share({ title: $('.yt-title', ytBox).textContent, url: $('.yt-out', ytBox).href }).catch(function () {});
      });
    }
    var frame = document.createElement('iframe');
    frame.src = 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(id) + '?autoplay=1&rel=0&playsinline=1';
    frame.title = title || 'Video'; frame.allow = 'autoplay; encrypted-media; picture-in-picture; fullscreen'; frame.allowFullscreen = true;
    frame.referrerPolicy = 'strict-origin-when-cross-origin';
    $('.yt-frame', ytBox).textContent = ''; $('.yt-frame', ytBox).appendChild(frame);
    $('.yt-title', ytBox).textContent = title || ''; $('.yt-out', ytBox).href = 'https://www.youtube.com/watch?v=' + id;
    $('.yt-share', ytBox).hidden = !navigator.share;
    var sound = document.getElementById('audio'); if (sound && !sound.paused) sound.pause();
    ytFrom = from || null; ytBox.hidden = false; document.documentElement.style.overflow = 'hidden';
    $('.yt-close', ytBox).focus();
  }
  document.addEventListener('click', function (e) {
    var tile = e.target.closest('[data-yt]');
    if (!tile || !tile.dataset.yt) return;
    e.preventDefault();
    ytOpen(tile.dataset.yt, (tile.getAttribute('aria-label') || '').replace(/^Play /, ''), tile);
  });
})();
