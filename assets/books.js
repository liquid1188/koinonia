/* Koinonia books: the browser on the Books page and the page for one book. Data comes from assets/books.json. */
(function () {
  'use strict';
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var base = document.body.dataset.base || '';
  var lib = $('[data-lib]'), one = $('[data-book]');
  if (!lib && !one) return;
  var I = 0, T = 1, A = 2, K = 3, Y = 4, C = 5, S = 6, F = 7, P = 8;
  var HUES = [255, 275, 300, 330, 350, 15, 35, 160, 185, 200, 225];
  var plain = function (s) { return (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, ''); };
  var el = function (tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  var hue = function (s) { var h = 0; for (var i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0; return HUES[h % HUES.length]; };
  var page = function (id) { return base + 'read/books/book/?id=' + encodeURIComponent(id); };

  function cover(b, size) {
    if (b[C]) {
      var im = el('img'); im.alt = ''; im.loading = 'lazy'; im.decoding = 'async'; im.referrerPolicy = 'no-referrer'; im.width = 180; im.height = 270;
      im.src = 'https://covers.openlibrary.org/b/id/' + b[C] + '-' + (size || 'M') + '.jpg';
      return im;
    }
    var t = el('span', 'bk-type'); t.style.setProperty('--h', hue(b[K]));
    t.appendChild(el('span', 'bk-type-t', b[T])); t.appendChild(el('span', 'bk-type-a', b[A]));
    return t;
  }
  function card(b) {
    var li = el('li'), a = el('a', 'bk'); a.href = page(b[I]);
    a.appendChild(cover(b)); a.appendChild(el('span', 'bk-title', b[T])); a.appendChild(el('span', 'bk-author', b[A]));
    li.appendChild(a); return li;
  }

  fetch(base + 'assets/books.json?v=2').then(function (r) { return r.json(); }).then(function (data) {
    var books = data.books, shelves = data.shelves;
    books.forEach(function (b) { b.x = plain(b[T] + ' ' + b[A]); });
    if (lib) browser(books, shelves);
    if (one) book(books, shelves);
  }).catch(function () { var w = $('[data-book-wait]'); if (w) w.textContent = 'The library could not be loaded. Try again in a moment.'; });

  /* ---------- the browser ---------- */
  function browser(books, shelves) {
    var grid = $('[data-lib-grid]', lib), q = $('[data-lib-q]', lib), sort = $('[data-lib-sort]', lib), more = $('[data-lib-more]', lib),
      count = $('[data-lib-count]', lib), title = $('[data-lib-title]', lib), who = $('[data-lib-author]', lib), chips = $$('[data-lib-shelf]', lib);
    var qs = new URLSearchParams(location.search);
    var st = { q: qs.get('q') || '', shelf: qs.get('shelf') || '', author: qs.get('author') || '', sort: qs.get('sort') || 'popular', n: 0 };
    var step = window.matchMedia && matchMedia('(max-width:760px)').matches ? 30 : 60; st.n = step;
    q.value = st.q; sort.value = st.sort;
    var sorts = {
      popular: function (a, b) { return b[P] - a[P]; },
      'new': function (a, b) { return (b[Y] - a[Y]) || (b[P] - a[P]); },
      title: function (a, b) { return a[T].replace(/^(The|A|An) /, '').localeCompare(b[T].replace(/^(The|A|An) /, '')); },
      author: function (a, b) { return a[A].localeCompare(b[A]) || (b[P] - a[P]); }
    };
    function draw(push) {
      var words = plain(st.q).split(/\s+/).filter(Boolean);
      var list = books.filter(function (b) {
        if (st.author && b[K] !== st.author && b[K].indexOf(st.author + '-and-') !== 0) return false;
        if (st.shelf === 'now') { if (!(b[F] & 1)) return false; }
        else if (st.shelf === 'fan') { if (!(b[F] & 2)) return false; }
        else if (st.shelf && b[S] !== st.shelf) return false;
        return words.every(function (w) { return b.x.indexOf(w) >= 0; });
      }).sort(sorts[st.sort] || sorts.popular);
      grid.textContent = '';
      var frag = document.createDocumentFragment();
      list.slice(0, st.n).forEach(function (b) { frag.appendChild(card(b)); });
      grid.appendChild(frag);
      more.hidden = list.length <= st.n;
      count.textContent = list.length ? list.length.toLocaleString('en-US') + (list.length === 1 ? ' book' : ' books') : 'No books match. Try fewer words.';
      chips.forEach(function (c) { c.setAttribute('aria-pressed', c.dataset.libShelf === st.shelf); });
      var name = st.author && (books.filter(function (b) { return b[K] === st.author; })[0] || [])[A];
      title.textContent = name ? 'Books by ' + name : (shelves[st.shelf] || (st.shelf === 'now' ? 'Current writers' : st.shelf === 'fan' ? 'Books with a Catholic following' : 'All books'));
      who.hidden = !st.author;
      if (st.author) { who.textContent = ''; var x = el('button', 'linkish', 'Show every author'); x.type = 'button'; x.addEventListener('click', function () { st.author = ''; st.n = step; draw(true); }); who.appendChild(x); }
      if (push) {
        var p = new URLSearchParams(); ['q', 'shelf', 'author'].forEach(function (k) { if (st[k]) p.set(k, st[k]); }); if (st.sort !== 'popular') p.set('sort', st.sort);
        history.replaceState(null, '', location.pathname + (p.toString() ? '?' + p : '') + '#all');
      }
    }
    var t;
    q.addEventListener('input', function () { clearTimeout(t); t = setTimeout(function () { st.q = q.value.trim(); st.n = step; draw(true); }, 120); });
    sort.addEventListener('change', function () { st.sort = sort.value; st.n = step; draw(true); });
    chips.forEach(function (c) { c.addEventListener('click', function () { st.shelf = c.dataset.libShelf; st.n = step; draw(true); }); });
    var on = chips.filter(function (c) { return c.dataset.libShelf === st.shelf; })[0];
    if (on && st.shelf && on.scrollIntoView) on.scrollIntoView({ inline: 'center', block: 'nearest' });
    more.addEventListener('click', function () { st.n += step; draw(false); });
    draw(false);
    if (st.q || st.shelf || st.author) lib.scrollIntoView();
  }

  /* ---------- one book ---------- */
  function book(books, shelves) {
    var id = new URLSearchParams(location.search).get('id') || '', b = books.filter(function (x) { return x[I] === id; })[0], main = $('[data-book-main]');
    main.textContent = '';
    if (!b) {
      main.appendChild(el('h1', '', 'That book is not in the library'));
      var back = el('a', 'btn btn-hero', 'Browse all books'); back.href = base + 'read/books/'; main.appendChild(back); return;
    }
    document.title = b[T] + ', by ' + b[A] + ' | Koinonia';
    if (window.koinoniaRemember) window.koinoniaRemember({ t: b[T], u: location.pathname + location.search, r: 'read' });
    var ol = b[I].indexOf('OL') === 0, find = encodeURIComponent(b[T] + ' ' + b[A].replace(/^(Fr|Sr|St|Bishop|Cardinal|Pope|Blessed|Dom|Archbishop)\.? /, ''));
    var fig = el('div', 'book-cover'); fig.appendChild(cover(b, 'L')); main.appendChild(fig);
    var body = el('div', 'book-body');
    body.appendChild(el('h1', '', b[T]));
    var by = el('p', 'book-by'), al = el('a', '', b[A]); al.href = base + 'read/books/?author=' + encodeURIComponent(b[K].split('-and-')[0]) + '#all';
    by.appendChild(document.createTextNode('by ')); by.appendChild(al); if (b[Y]) by.appendChild(document.createTextNode(', first published ' + b[Y]));
    body.appendChild(by);
    var tags = el('p', 'jump');
    if (shelves[b[S]]) { var sh = el('a', '', shelves[b[S]]); sh.href = base + 'read/books/?shelf=' + b[S] + '#all'; tags.appendChild(sh); }
    if (b[F] & 2) { var fan = el('a', '', 'Here for its Catholic following'); fan.href = base + 'read/books/?shelf=fan#all'; tags.appendChild(fan); }
    if (tags.children.length) body.appendChild(tags);
    var act = el('p', 'book-actions');
    var save = el('button', 'btn btn-hero', 'Save'); save.type = 'button'; act.appendChild(save);
    [['Find a copy', 'https://bookshop.org/search?keywords=' + find], ['Find it in a library', 'https://search.worldcat.org/search?q=' + find],
      ol ? ['Open Library', 'https://openlibrary.org/works/' + b[I]] : null].forEach(function (l) {
      if (!l) return; var a = el('a', 'btn btn-glass', l[0]); a.href = l[1]; a.rel = 'noopener'; act.appendChild(a);
    });
    body.appendChild(act); main.appendChild(body);

    /* saved on this device, in the same list as every other listing */
    var key = 'k-saved', url = location.href.split('#')[0];
    var read = function () { try { return JSON.parse(localStorage.getItem(key)) || []; } catch (e) { return []; } };
    var paint = function () {
      var list = read(), on = list.some(function (x) { return x.u === url; });
      save.textContent = on ? 'Saved' : 'Save'; save.setAttribute('aria-pressed', on);
      $$('[data-saved-count]').forEach(function (n) { n.hidden = !list.length; n.textContent = list.length; });
    };
    save.addEventListener('click', function () {
      var list = read(), on = list.some(function (x) { return x.u === url; });
      list = on ? list.filter(function (x) { return x.u !== url; }) : [{ n: b[T], u: url, d: 'A book by ' + b[A] + '.', m: b[T].charAt(0) }].concat(list);
      try { localStorage.setItem(key, JSON.stringify(list)); } catch (e) { /* private mode */ }
      paint();
    });
    paint();

    var row = function (sel, list, titleSel, titleText, allSel, href) {
      var sec = $(sel); if (!list.length) return;
      $(titleSel).textContent = titleText; $(allSel).href = href;
      var ul = $('ul', sec); list.slice(0, 14).forEach(function (x) { ul.appendChild(card(x)); }); sec.hidden = false;
    };
    var first = b[K].split('-and-')[0];
    var same = books.filter(function (x) { return x !== b && (x[K] === first || x[K].indexOf(first + '-and-') === 0); }).sort(function (x, y) { return y[P] - x[P]; });
    row('[data-book-by]', same, '[data-book-by-title]', 'More by ' + b[A].split(' and ')[0], '[data-book-by-all]', base + 'read/books/?author=' + encodeURIComponent(first) + '#all');
    var shelf = books.filter(function (x) { return x !== b && x[S] === b[S] && x[C] && x[K] !== b[K]; }).sort(function (x, y) { return y[P] - x[P]; });
    if (shelves[b[S]]) row('[data-book-shelf]', shelf, '[data-book-shelf-title]', 'More in ' + shelves[b[S]], '[data-book-shelf-all]', base + 'read/books/?shelf=' + b[S] + '#all');

    /* the description is read from Open Library when the page opens, and is not kept here */
    if (!ol) return;
    fetch('https://openlibrary.org/works/' + b[I] + '.json').then(function (r) { return r.json(); }).then(function (w) {
      var d = w.description; d = (d && d.value) || d; if (typeof d !== 'string' || d.length < 60) return;
      d = d.split(/\n-{4,}|\(\[source\]|\[source\]|\n\s*Contains:|\*\*Contains/i)[0].replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').replace(/\[\d+\]:.*$/gm, '').replace(/[*_]{1,2}/g, '').trim();
      if (d.length < 60) return;
      var box = $('[data-book-desc]'); d.split(/\n{2,}|\r\n\r\n/).slice(0, 6).forEach(function (para) { if (para.trim()) box.appendChild(el('p', '', para.trim().slice(0, 1400))); });
      $('[data-book-ol]').href = 'https://openlibrary.org/works/' + b[I]; $('[data-book-source]').hidden = false; $('[data-book-about]').hidden = false;
    }).catch(function () { /* no description is fine */ });
  }
})();
