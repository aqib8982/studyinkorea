/* Study In Korea: page switching, deadlines, course search, menu, pop-up and motion.
   Everything on the page is readable without this script; it only adds behaviour. */
(function () {
  'use strict';
  var $ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  var byId = function (id) { return document.getElementById(id); };
  var reduceMotion = window.matchMedia && matchMedia('(prefers-reduced-motion:reduce)').matches;
  document.documentElement.classList.add('js');

  /* ---------- deadlines: "N days left", "Today", "Date passed" from the visitor's date ---------- */
  var now = new Date();
  var today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  function daysLeft(iso) {
    var p = (iso || '').split('-');
    if (p.length < 3) return null;
    return Math.round((new Date(+p[0], +p[1] - 1, +p[2]) - today) / 864e5);
  }
  $('.dl[data-date]').forEach(function (el) {
    var n = daysLeft(el.getAttribute('data-date'));
    if (n === null) return;
    var flag = document.createElement('span');
    flag.className = 'flag ' + (n < 0 ? 'past' : 'soon');
    flag.textContent = n < 0 ? 'Date passed' : n === 0 ? 'Today' : n === 1 ? '1 day left' : n + ' days left';
    if (n < 0) el.classList.add('past');
    el.appendChild(document.createTextNode(' '));
    el.appendChild(flag);
  });
  // Home, "Next deadlines": the five nearest that have not passed on the visitor's date.
  var nextShown = 0;
  $('#nextdl li').forEach(function (li) {
    var n = daysLeft(li.querySelector('.dl').getAttribute('data-date'));
    li.hidden = n < 0 || nextShown >= 5;
    if (!li.hidden) nextShown++;
    li.classList.toggle('xt', nextShown > 3);  // phones show three
  });
  if (byId('nextdl') && !nextShown) {
    byId('nextdl').innerHTML = '<li class="none">The listed deadlines have passed.</li>';
  }
  // Dated notices (data-until = last day) disappear once that day has passed.
  $('[data-until]').forEach(function (el) { if (daysLeft(el.getAttribute('data-until')) < 0) el.hidden = true; });
  // "Apply now" boxes: once the deadline on the page has passed, say so and relabel the button.
  $('.apply[data-date]').forEach(function (box) {
    var n = daysLeft(box.getAttribute('data-date'));
    if (n !== null && n < 0) box.classList.add('closed');
    var o = daysLeft(box.getAttribute('data-opens'));  // opening day still ahead
    if (o !== null && o > 0) box.classList.add('soon');
  });
  // Lists marked data-passed-last keep their order, but entries whose deadline has passed move to the end.
  $('[data-passed-last]').forEach(function (list) {
    var items = Array.prototype.slice.call(list.children);
    var passed = items.filter(function (it) {
      // a university with two intakes has two dates: it has passed only when both have
      var ds = it.hasAttribute('data-date') ? [it.getAttribute('data-date')] : $('.dl[data-date]', it).map(function (e) { return e.getAttribute('data-date'); });
      return ds.length > 0 && ds.every(function (d) { var n = daysLeft(d); return n !== null && n < 0; });
    });
    passed.forEach(function (it) { list.appendChild(it); });
  });

  // Home: universities by intake. A group whose deadlines have all passed moves below one that is still open.
  $('.igroups').forEach(function (box) {
    Array.prototype.slice.call(box.children).filter(function (g) {
      return $('.dl[data-date]', g).every(function (e) { return daysLeft(e.getAttribute('data-date')) < 0; });
    }).reverse().forEach(function (g) { box.appendChild(g); });  // all passed: latest intake first
  });
  // In each group the first 6 (open deadlines first), the rest one tap away (all show without scripts).
  $('.igroup').forEach(function (g) {
    var grid = g.querySelector('.ugrid'), btn = g.querySelector('.umore button');
    if (!grid || !btn || grid.children.length <= 6) return;
    var rest = Array.prototype.slice.call(grid.children, 6);
    rest.forEach(function (t) { t.hidden = true; });
    btn.hidden = false;
    btn.addEventListener('click', function () {
      rest.forEach(function (t) { t.hidden = false; });
      btn.parentNode.removeChild(btn);
      var a = rest[0].querySelector('a') || rest[0]; if (a.focus) a.focus({preventScroll: true});
    });
  });

  /* ---------- reveal on scroll (content stays visible if this cannot run) ---------- */
  var REVEAL = '.band .wrap > h2, .band .wrap > .kick, .band .wrap > .bsub, .band .wrap > .subh, .bhead, .hwc, .hownote, ' +
    '.steps li, .req, .vcard:not(.short), .shelf, .ctcard, .searchbar, .about .wrap > *, .tiles > .tile, .ulist, .acc, .page > .wrap > .uni, .vid, .card, ' +
    '.cities > div, .cbox';
  var io = null;
  function revealed(el) {
    var delay = parseFloat(el.style.transitionDelay) || 0;
    el.classList.add('in');
    setTimeout(function () { el.classList.remove('rv', 'in'); el.style.transitionDelay = ''; }, 1100 + delay);
  }
  function reveal() {
    if (!('IntersectionObserver' in window) || reduceMotion) return;
    if (!io) {
      io = new IntersectionObserver(function (entries) {
        entries.forEach(function (e) { if (e.isIntersecting || e.boundingClientRect.bottom < 0) { io.unobserve(e.target); revealed(e.target); } });
      }, {rootMargin: '0px 0px -8% 0px', threshold: 0.05});
    }
    var page = document.querySelector('.page.on'), inView = [];
    $(REVEAL, page).forEach(function (el) {
      if (el.hasAttribute('data-rv')) return;
      el.setAttribute('data-rv', '1');
      var k = Array.prototype.indexOf.call(el.parentNode.children, el);
      el.style.transitionDelay = (k % 4) * 80 + 'ms';
      el.classList.add('rv');
      var r = el.getBoundingClientRect();
      if (r.top < innerHeight * 0.92 && r.bottom > 0) inView.push(el); else io.observe(el);
    });
    requestAnimationFrame(function () { requestAnimationFrame(function () { inView.forEach(revealed); }); });
    // safety net: anything on screen or above it that has not appeared after 1.5 s is shown
    setTimeout(function () {
      $('.rv:not(.in)', page).forEach(function (el) {
        var r = el.getBoundingClientRect();
        if (r.top < innerHeight) { io.unobserve(el); revealed(el); }  // on screen, or already scrolled past
      });
    }, 1500);
  }
  function resetReveal(page) {
    $('[data-rv]', page).forEach(function (el) {
      el.removeAttribute('data-rv');
      el.classList.remove('rv', 'in');
      el.style.transitionDelay = '';
      if (io) io.unobserve(el);
    });
  }

  /* ---------- YouTube pop-up: closable, back on the next page (it is in every page file), hidden over the footer ---------- */
  var pop = byId('ytpop');
  byId('ytx').addEventListener('click', function () { pop.classList.add('hide'); });
  // On phones, and on Home at every size, it waits until the visitor scrolls past the first screen, so it never covers the top buttons.
  if ((byId('nextdl') || window.matchMedia && matchMedia('(max-width: 700px)').matches) && window.scrollY < innerHeight * 0.8) {
    pop.classList.add('wait');
    var popWait = function () {
      if (window.scrollY < innerHeight * 0.8) return;
      pop.classList.remove('wait'); window.removeEventListener('scroll', popWait);
    };
    window.addEventListener('scroll', popWait, {passive: true});
  }
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { pop.classList.toggle('atfoot', e.isIntersecting); });
    }, {threshold: 0.15}).observe(byId('site-footer'));
  }

  /* ---------- visit counting (Google Analytics; does nothing when it is not set up) ---------- */
  function track(name, params) { try { if (window.gtag) window.gtag('event', name, params || {}); } catch (e) {} }
  function pageName(el) { var p = el && el.closest ? el.closest('.page') : null; return p ? p.id.replace(/^p-/, '') : 'footer'; }
  document.addEventListener('click', function (e) {
    var a = e.target.closest ? e.target.closest('a[href]') : null;
    if (!a) return;
    var href = a.getAttribute('href'), where = pageName(a), label = (a.querySelector('.apopen') || a).textContent.trim().slice(0, 80);
    if (a.closest('.apply')) track('apply_click', {page: where, button: label, link_url: href});
    else if (/wa\.me\//.test(href)) track('whatsapp_click', {page: where});
    else if (/sub_confirmation/.test(href)) track('subscribe_click', {page: where});
    else if (a.closest('.follow, .socbtns') || a.id === 'ytgo' || a.closest('#ytpop')) track('follow_click', {page: where, channel: label});
  }, true);

  /* ---------- WhatsApp profile form: every WhatsApp button opens it; without scripts the button opens plain WhatsApp ----------
     Privacy: the filled address must never sit in a link (Google Analytics records clicked outside links), and the
     fields have no name attribute, so nothing typed can end up in an address of this site or in an event. */
  (function () {
    var dlg = byId('waform'), form = byId('wafm'), plain = '', from = '', counted = false;
    if (!dlg || !dlg.showModal) return;
    var val = function (id) { return byId(id).value.replace(/\s+/g, ' ').trim(); };
    function option(text, before) { var o = document.createElement('option'); o.textContent = text; before.parentNode.insertBefore(o, before); }
    var y = now.getFullYear(), i, notSure = byId('wa-intake').lastElementChild, years = byId('wa-year');
    for (i = y; i > y - 20; i--) { var o = document.createElement('option'); o.textContent = i; years.appendChild(o); }
    years.appendChild(document.createElement('option')).textContent = 'Before ' + (y - 19);
    // the next three intakes; one drops off once its month has started
    for (i = 0; i < 6 && byId('wa-intake').options.length < 5; i++) {
      var m = i % 2 ? 8 : 2, yy = y + (i >> 1);
      if (new Date(yy, m, 1) > today) option((m === 2 ? 'March ' : 'September ') + yy, notSure);
    }
    // on a university page, that university is already chosen (the longest matching address wins)
    var here = (document.querySelector('.page.on') || {id: ''}).id.replace(/^p-/, '') + '-', best = null;
    $('option[data-u]', dlg).forEach(function (o) {
      var u = 'uni-' + o.getAttribute('data-u') + '-';
      if (here.indexOf(u) === 0 && (!best || u.length > best[0])) best = [u.length, o];
    });
    if (best) best[1].selected = true;

    function score() {
      var o = byId('wa-test').selectedOptions[0], on = !!(o && o.hasAttribute('data-score'));
      byId('wa-scorebox').hidden = !on;
      return on;
    }
    function mark(id, text) {
      var el = byId(id), e = byId(id + '-e');
      e.textContent = text; e.hidden = !text;
      if (text) { el.setAttribute('aria-invalid', 'true'); el.setAttribute('aria-describedby', id + '-e'); }
      else { el.removeAttribute('aria-invalid'); el.removeAttribute('aria-describedby'); }
    }
    byId('wa-test').addEventListener('change', function () { byId('wa-score').value = ''; mark('wa-score', ''); score(); });
    form.addEventListener('input', function (e) {
      if (byId(e.target.id + '-e') && e.target.value.trim()) mark(e.target.id, '');
      byId('wamsg').textContent = '';
    });
    document.addEventListener('click', function (e) {
      var a = e.target.closest ? e.target.closest('a[href*="//wa.me/"]') : null;
      if (!a) return;
      e.preventDefault();
      plain = a.href; from = pageName(a);
      score();
      dlg.showModal();
      dlg.scrollTop = 0;
    });
    byId('wax').addEventListener('click', function () { dlg.close(); });
    dlg.addEventListener('mousedown', function (e) { if (e.target === dlg) dlg.close(); });
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var need = [['wa-name', 'Please write your full name.'], ['wa-qual', 'Please choose your qualification.'],
        ['wa-year', 'Please choose a year.'], ['wa-grade', 'Please write your grades.'], ['wa-test', 'Please choose one.'],
        ['wa-score', 'Please write your score.'], ['wa-uni', 'Please choose a university, or "Not sure yet".'],
        ['wa-intake', 'Please choose an intake, or "Not sure yet".'], ['wa-prog', 'Please write the program you want.']];
      var scored = score(), first = null;
      need.forEach(function (n) {
        var missing = !val(n[0]) && (n[0] !== 'wa-score' || scored);
        mark(n[0], missing ? n[1] : '');
        if (missing && !first) first = byId(n[0]);
      });
      if (first) { byId('wamsg').textContent = 'Please complete the fields marked in red.'; first.focus(); return; }
      var q = byId('wa-q').value.trim(), text = ['Assalom o Alaikum, I need guidance about studying in Korea.',
        'Full name: ' + val('wa-name'), 'Highest qualification: ' + val('wa-qual'), 'Year of graduation: ' + val('wa-year'),
        'Grades: ' + val('wa-grade'), 'English test: ' + val('wa-test') + (scored ? ' ' + val('wa-score') : ''),
        'Preferred university: ' + val('wa-uni'), 'Intended program: ' + val('wa-prog'), 'Intended intake: ' + val('wa-intake')]
        .concat(q ? ['My question: ' + q] : []).join('\n').replace(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])/g, '');
      var url = plain + '?text=' + encodeURIComponent(text);
      if (!counted) { counted = true; track('whatsapp_form_complete', {page: from}); }  // never any form content
      byId('wamsg').textContent = 'Now press Send in WhatsApp. If WhatsApp did not open, press the button again.';
      var w = window.open(url, '_blank');  // straight from the press, so phones do not block it
      if (w) { try { w.opener = null; } catch (err) {} } else location.href = url;
    });
  })();

  /* ---------- this page: each page is its own file at its own address (/uni-sejong-masters/) ---------- */
  var page = document.querySelector('.page.on') || byId('p-home');
  (function () {
    var nav = page.getAttribute('data-nav');
    $('.nav nav a').forEach(function (a) {
      if (a.getAttribute('data-n') === nav) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
    });
    reveal();
    // The page view itself is sent by Google's tag in the head (build.py), once per page. Do not send another one here,
    // and do not change page_location or page_title here: that made every view count twice (fixed January 2027).
  })();
  /* ---------- Home search: guides, universities, degrees, courses, videos and pages ---------- */
  (function () {
    var data = byId('qidx');
    if (!data) return;
    var items;
    try { items = JSON.parse(data.textContent); } catch (e) { return; }
    var RANK = {Guide: 0, University: 1, Degree: 2, Page: 3, Course: 4, Video: 5};
    // everyday words students type, mapped to the words the pages use
    var ALIAS = {job: 'earnings', jobs: 'earnings', work: 'earnings', 'part-time': 'earnings', parttime: 'earnings',
      salary: 'earnings', earning: 'earnings', hostel: 'dormitory', dorm: 'dormitory', accommodation: 'dormitory',
      fake: 'restricted', junk: 'restricted', scam: 'restricted', bank: 'cost', expenses: 'cost', fee: 'fees',
      ielts: 'language', toefl: 'language', topik: 'language', bs: 'bachelors', ms: 'masters', mba: 'masters'};
    var norm = function (s) { return (s || '').toLowerCase().replace(/[^a-z0-9\uac00-\ud7a3-]+/g, ' '); };
    var hay = items.map(function (it) { return {it: it, t: norm(it[0]), all: ' ' + norm(it[0] + ' ' + it[3]) + ' '}; });
    function find(q) {
      var words = norm(q).split(' ').filter(Boolean);
      if (!words.length) return [];
      var out = [];
      hay.forEach(function (h) {
        var score = 0;
        for (var i = 0; i < words.length; i++) {
          var w = words[i], a = ALIAS[w];
          var hit = h.all.indexOf(' ' + w) >= 0 || (a && h.all.indexOf(' ' + a) >= 0) || (w.length > 3 && h.all.indexOf(w) >= 0);
          if (!hit) return;
          if (h.t.indexOf(w) >= 0 || (a && h.t.indexOf(a) >= 0)) score += 2;
        }
        out.push({it: h.it, s: score * 10 - (RANK[h.it[1]] || 0)});
      });
      out.sort(function (x, y) { return y.s - x.s; });
      var seen = {};  // one line per address and title
      return out.filter(function (r) { var k = r.it[2] + '|' + r.it[0]; if (seen[k]) return false; seen[k] = 1; return true; }).slice(0, 8);
    }
    ['f', 'g'].forEach(function (p) {  // Home ("f") and the Guides page ("g")
    var box = byId(p + 'q'), list = byId(p + 'res');
    if (!box || !list) return;
    function show() {
      var q = box.value.trim(), res = find(q);
      list.innerHTML = '';
      if (!q) return;
      if (!res.length) {
        var li = document.createElement('li'); li.className = 'fnone';
        li.textContent = 'Nothing found. Try another word, or message me on WhatsApp.';
        list.appendChild(li); return;
      }
      res.forEach(function (r) {
        var li = document.createElement('li'), a = document.createElement('a');
        a.href = r.it[2] === 'home' ? '/' : '/' + r.it[2] + '/';
        var k = document.createElement('span'); k.className = 'fk'; k.textContent = r.it[1];
        a.appendChild(document.createTextNode(r.it[0])); a.appendChild(k);
        li.appendChild(a); list.appendChild(li);
      });
    }
    var sent = '', timer;  // what students search for, once they stop typing
    box.addEventListener('input', function () {
      show(); clearTimeout(timer);
      timer = setTimeout(function () { var q = box.value.trim().toLowerCase(); if (q.length > 2 && q !== sent) { sent = q; track('search', {search_term: q, results: find(q).length}); } }, 1500);
    });
    box.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { var first = list.querySelector('a'); if (first) first.click(); }
      if (e.key === 'Escape') { box.value = ''; show(); }
    });
    document.querySelector('[data-go="' + p + '"]').addEventListener('click', function () { show(); var first = list.querySelector('a'); if (first) first.focus(); else box.focus(); });
    list.addEventListener('click', function (e) { if (e.target.closest('a')) { box.value = ''; setTimeout(show, 0); } });
    });
  })();

  /* ---------- Shorts: one sliding line with arrow buttons and a "1-5 of 11" count ---------- */
  $('.shelf').forEach(function (shelf) {
    var head = shelf.previousElementSibling, nav = head && head.querySelector('.snav');
    if (!nav) return;
    var count = nav.querySelector('.scount'), btns = nav.querySelectorAll('.sar'), items = shelf.children;
    function update() {
      var box = shelf.getBoundingClientRect(), first = 0, last = 0;
      for (var i = 0; i < items.length; i++) {
        var r = items[i].getBoundingClientRect();
        if (r.left >= box.left - 2 && !first) first = i + 1;
        if (r.right <= box.right + 2) last = i + 1;
      }
      var all = first <= 1 && last >= items.length;
      nav.hidden = all;
      count.textContent = first + '\u2013' + last + ' of ' + items.length;
      btns[0].disabled = shelf.scrollLeft <= 2;
      btns[1].disabled = shelf.scrollLeft + shelf.clientWidth >= shelf.scrollWidth - 2;
    }
    [].forEach.call(btns, function (b) {
      b.addEventListener('click', function () {
        var step = Math.max(shelf.clientWidth - 60, 150) * +b.getAttribute('data-dir');
        shelf.scrollBy({left: step, behavior: reduceMotion ? 'auto' : 'smooth'});
      });
    });
    var t; shelf.addEventListener('scroll', function () { clearTimeout(t); t = setTimeout(update, 60); }, {passive: true});
    addEventListener('resize', update);
    shelf.update = update;
    update();
  });
  function updateShelves() { $('.page.on .shelf').forEach(function (s) { if (s.update) s.update(); }); }

  /* ---------- videos play in place: the cover becomes YouTube's player on click ---------- */
  // The player loads only when asked, so pages stay fast; a play here counts as a YouTube view.
  function stopVideos() {
    $('.vframe').forEach(function (box) { box.parentNode.replaceChild(box.cover, box); });
  }
  document.addEventListener('click', function (e) {
    var a = e.target.closest ? e.target.closest('a.vthumb[data-yt]') : null;
    if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
    e.preventDefault();
    stopVideos();  // one video at a time
    var f = document.createElement('iframe');
    track('video_play', {video_id: a.getAttribute('data-yt'), page: pageName(a)});
    f.src = 'https://www.youtube-nocookie.com/embed/' + a.getAttribute('data-yt') + '?autoplay=1&rel=0&playsinline=1';
    f.title = (a.getAttribute('aria-label') || 'Video').replace(/^Play video: /, '');
    f.setAttribute('allow', 'autoplay; encrypted-media; picture-in-picture; fullscreen');
    f.setAttribute('allowfullscreen', '');
    var box = document.createElement('span');
    box.className = 'vthumb vframe';
    box.cover = a;
    box.appendChild(f);
    a.parentNode.replaceChild(box, a);
    f.focus();
  });

  /* ---------- footer year ---------- */
  var year = byId('fyear');
  if (year) year.textContent = new Date().getFullYear();

  /* ---------- mobile menu (below 1040px) ---------- */
  var navBar = document.querySelector('.nav'), toggle = byId('navtog');
  function setMenu(open) {
    navBar.classList.toggle('open', open);
    toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    toggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
  }
  toggle.addEventListener('click', function () { setMenu(!navBar.classList.contains('open')); });
  $('#navlinks a').forEach(function (a) { a.addEventListener('click', function () { setMenu(false); }); });

  /* ---------- Courses: search, degree, city and "Open now"; 20 cards at a time ---------- */
  if (byId('clist')) (function () {
    var STEP = 20, max = STEP, list = byId('clist'), more = byId('cmore');
    var q = byId('q'), lvl = byId('lvl'), city = byId('city'), open = byId('opennow');
    var rows = $('.crsi', list).map(function (li, i) {
      var date = li.getAttribute('data-date'), opens = li.getAttribute('data-opens');
      var n = daysLeft(date), o = daysLeft(opens);
      var kind = n === null ? 3 : n < 0 ? 2 : o !== null && o > 0 ? 1 : 0;  // open, not open yet, passed, no date
      return {li: li, i: i, kind: kind, key: kind === 1 ? opens : date || '', names: $('.pn, .pm', li).map(function (e) { return {el: e, text: e.textContent}; })};
    });
    // the order follows the visitor's date, so it stays right between two builds
    rows.sort(function (a, b) { return a.kind - b.kind || (a.key < b.key ? -1 : a.key > b.key ? 1 : a.i - b.i); });
    rows.forEach(function (r) { list.appendChild(r.li); });
    function mark(n, text) {  // the matched words are highlighted
      var i = text ? n.text.toLowerCase().indexOf(text) : -1;
      n.el.textContent = i < 0 ? n.text : n.text.slice(0, i);
      if (i >= 0) {
        var m = document.createElement('mark');
        m.textContent = n.text.slice(i, i + text.length);
        n.el.appendChild(m);
        n.el.appendChild(document.createTextNode(n.text.slice(i + text.length)));
      }
    }
    function apply() {
      var text = q.value.trim().toLowerCase(), only = open.getAttribute('aria-pressed') === 'true';
      var found = rows.filter(function (r) {
        var ok = (!city.value || r.li.getAttribute('data-city') === city.value) &&
          (!lvl.value || (' ' + r.li.getAttribute('data-tags') + ' ').indexOf(' ' + lvl.value + ' ') > -1) &&
          (!only || r.kind === 0) && (!text || r.li.getAttribute('data-t').indexOf(text) > -1);
        if (!ok) r.li.hidden = true;
        return ok;
      });
      found.forEach(function (r, i) {
        r.li.hidden = i >= max;
        if (i < max) r.names.forEach(function (n) { mark(n, text); });
      });
      byId('count').textContent = 'Showing ' + Math.min(max, found.length) + ' of ' + found.length + (found.length === 1 ? ' course' : ' courses');
      byId('none').classList.toggle('hide', found.length > 0);
      more.hidden = found.length <= max;
      more.textContent = 'Show ' + Math.min(STEP, Math.max(found.length - max, 1)) + ' more';
      return found;
    }
    function start() { max = STEP; apply(); }
    q.addEventListener('input', start);
    lvl.addEventListener('change', start);
    city.addEventListener('change', start);
    open.addEventListener('click', function () { open.setAttribute('aria-pressed', open.getAttribute('aria-pressed') === 'true' ? 'false' : 'true'); start(); });
    more.addEventListener('click', function () {
      var first = max;
      max += STEP;
      var r = apply()[first];
      if (r) r.li.querySelector('a').focus({preventScroll: true});
    });
    window.addEventListener('pageshow', apply);  // coming back: the browser may have filled the search box again
    apply();
  })();
})();
