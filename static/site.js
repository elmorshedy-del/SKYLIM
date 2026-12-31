/* Marketing site behaviour.
   - The server owns every price: the browser sends the journey, receives a quote id,
     and returns that id when reserving.
   - Analytics: GA4-recommended ecommerce events in window.dataLayer (read by Google Tag
     Manager when installed) plus first-party attribution sent with quotes and reservations.
     The purchase itself is recorded server-side when Stripe confirms payment. */
(function () {
  'use strict';
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var PAGE = JSON.parse(($('#page-config') || {}).textContent || '{}');
  var ET = 'America/New_York';
  var S = { service: 'transfer', quote: null, trip: null, cfg: null };
  var reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  /* ============================================================ analytics */
  var store = {
    get: function (k, ses) { try { return JSON.parse((ses ? sessionStorage : localStorage).getItem(k)); } catch (e) { return null; } },
    set: function (k, v, ses) { try { (ses ? sessionStorage : localStorage).setItem(k, JSON.stringify(v)); } catch (e) {} }
  };
  window.dataLayer = window.dataLayer || [];
  function track(event, params) {
    var p = params || {}; p.event = event; window.dataLayer.push(p);
    // Direct GA4 (no Tag Manager) only understands gtag() calls, so mirror the event.
    if (window.__mrDirectGA && typeof window.gtag === 'function') {
      var g = {}; for (var k in p) { if (k !== 'event') g[k] = k === 'ecommerce' && p[k] ? undefined : p[k]; }
      if (p.ecommerce) { g.currency = p.ecommerce.currency; g.value = p.ecommerce.value; g.items = p.ecommerce.items; }
      window.gtag('event', event, g);
    }
  }
  function trackEcommerce(event, q, extra) {
    window.dataLayer.push({ ecommerce: null });
    // Use service-level items only. Quote endpoints can include private street addresses.
    var hourly = q.route.service === 'hourly';
    var item = { item_id: hourly ? 'hourly-' + q.route.hours + 'h' : 'private-transfer',
      item_name: hourly ? 'Hourly chauffeur service' : 'Private transfer',
      item_category: hourly ? 'hourly' : 'transfer', price: (q.amount_cents || 0) / 100, quantity: 1 };
    var p = { ecommerce: { currency: 'USD', value: (q.amount_cents || 0) / 100, items: [item] } };
    for (var k in extra || {}) p[k] = extra[k];
    track(event, p);
  }
  var session = store.get('mr_session', true) || { id: (Math.random().toString(36).slice(2) + Date.now().toString(36)).slice(0, 24) };
  store.set('mr_session', session, true);

  /* Attribution: last non-direct touch wins; first visit date is kept. No personal data. */
  var KEYS = ['utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content', 'gclid', 'gbraid', 'wbraid', 'fbclid', 'msclkid'];
  (function captureAttribution() {
    var qs = new URLSearchParams(location.search), touch = {}, any = false;
    KEYS.forEach(function (k) { if (qs.get(k)) { touch[k] = qs.get(k).slice(0, 200); any = true; } });
    var ref = document.referrer && document.referrer.indexOf(location.host) < 0 ? document.referrer.split('?')[0] : '';
    if (!any && ref) { touch.referrer = ref; any = true; }
    var saved = store.get('mr_attr') || {};
    if (any) { touch.landing_page = location.pathname; saved = touch; }
    saved.first_seen = saved.first_seen || new Date().toISOString().slice(0, 10);
    store.set('mr_attr', saved);
  })();
  function attribution() {
    var a = store.get('mr_attr') || {};
    var ga = (document.cookie.match(/(?:^|; )_ga=GA\d\.\d\.(\d+\.\d+)/) || [])[1];
    if (ga) a.ga_client_id = ga;
    return a;
  }
  document.addEventListener('click', function (e) {
    var el = e.target.closest('[data-track]');
    if (el) track('cta_click', { cta_location: el.getAttribute('data-track') });
    var tel = e.target.closest('a[href^="tel:"]'); if (tel) track('phone_click');
    var mail = e.target.closest('a[href^="mailto:"]'); if (mail) track('email_click');
  });

  /* ================================================================== api */
  /* Cookies stay out of API calls, except where a Celeste Stars device pass matters (withPass). */
  function api(method, url, body, withPass) {
    return fetch(url, { method: method, headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: body ? JSON.stringify(body) : undefined, credentials: withPass ? 'same-origin' : 'omit' }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) {
          var d = j.detail;
          var err = new Error(j.message || (Array.isArray(d) ? 'Some details weren\u2019t accepted. Please check them and try again.' : d) ||
            'Something went wrong. Please try again.');
          err.code = j.error; err.fields = Array.isArray(d) ? d : []; throw err;
        }
        return j;
      });
    });
  }
  api('GET', '/api/config').then(function (c) {
    S.cfg = c;
    /* the page has no address for the Stars link (/stars answers only while the programme is on): give it one */
    if (c.stars && c.stars.on) $$('[data-stars-link]').forEach(function (a) { a.href = '/stars'; a.hidden = false; });
  }).catch(function () {});

  /* A shared referral link (/?ref=CODE) is remembered on this device for the days the server allows. */
  var REF_KEY = 'cs_ref';
  (function captureReferral() {
    var code = new URLSearchParams(location.search).get('ref');
    if (code && /^[A-Za-z0-9-]{4,24}$/.test(code)) store.set(REF_KEY, { code: code.toUpperCase(), at: Date.now() });
  })();

  // Built pages carry the introductory offer's end date; once it has passed, show the regular price.
  $$('[data-offer-ends]').forEach(function (el) {
    if (Date.now() <= Date.parse(el.getAttribute('data-offer-ends'))) return;
    if (el.hasAttribute('data-offer-note')) { el.hidden = true; return; }
    $$('[data-offer]', el).forEach(function (b) { b.parentNode.removeChild(b); });
    $$('s[data-regular]', el).forEach(function (s) {
      var b = document.createElement('b'); b.className = s.className; b.textContent = s.textContent;
      s.parentNode.replaceChild(b, s);
    });
  });

  /* ================================================================ dates */
  function etParts(d) {
    var p = {};
    new Intl.DateTimeFormat('en-US', { timeZone: ET, year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit', hour12: false }).formatToParts(d).forEach(function (x) { p[x.type] = x.value; });
    return p;
  }
  function fmtWhen(iso) {
    return new Date(iso).toLocaleString('en-US', { timeZone: ET, weekday: 'short', month: 'short', day: 'numeric',
      hour: 'numeric', minute: '2-digit' }) + ' ET';
  }
  function money(c) { return '$' + (c / 100).toLocaleString('en-US', { minimumFractionDigits: c % 100 ? 2 : 0 }); }
  function routeLabel(q) {
    return q.route.service === 'hourly' ? q.route.origin + ' · ' + q.route.hours + ' hours'
      : q.route.origin + ' → ' + q.route.destination;
  }

  var when = $('#q-when'), dateIn = $('#q-date');
  function etDate(d) { var p = etParts(d); return p.year + '-' + p.month + '-' + p.day; }
  if (dateIn) {                                   /* tomorrow by default; never a past day */
    dateIn.value = etDate(new Date(Date.now() + 24 * 3600e3));
    dateIn.min = etDate(new Date());
  }

  /* ============================================================ steppers */
  /* The party changes which pickup times can be offered, so a change reloads them. */
  $$('[data-stepper]').forEach(function (s) {
    var out = $('output', s);
    $$('.step-b', s).forEach(function (b) {
      b.addEventListener('click', function () {
        out.textContent = Math.max(+out.dataset.min, Math.min(+out.dataset.max, +out.textContent + +b.dataset.step));
        paintFit();
        loadSlots();
      });
    });
  });

  /* The party whose fare was chosen elsewhere on the page ("3-6"): the form's guests move into it, no further. */
  function setParty(range) {
    var out = $('#q-pax'), ends = range.split('-');
    out.textContent = Math.max(+ends[0], Math.min(+ends[1], +out.textContent));
    paintFit();
  }

  /* Live luggage fit: large bag = 2 units, carry-on = 1; space grows as fewer seats are needed. */
  function capacityFor(guests) {
    var caps = (PAGE.luggageCapacity || []).slice().sort(function (a, b) { return a[0] - b[0]; });
    for (var i = 0; i < caps.length; i++) if (guests <= caps[i][0]) return caps[i][1];
    return 0;
  }
  function paintFit() {
    var bar = $('#q-fit-bar'); if (!bar) return;
    var guests = +$('#q-pax').textContent, used = 2 * +$('#q-bags').textContent + +$('#q-carry').textContent;
    var cap = capacityFor(guests), pct = cap ? Math.min(100, Math.round(100 * used / cap)) : 100, ok = used <= cap;
    bar.style.width = Math.max(4, pct) + '%';
    $('#q-fit').classList.toggle('snug', !ok);
    $('#q-fit-tx').textContent = ok ? (pct > 85 ? 'Fits — a full load' : 'Fits comfortably')
      : 'More than our guide — we will call to confirm it fits';
  }
  paintFit();
  var fitHelp = $('#q-fit-help');
  if (fitHelp) fitHelp.addEventListener('click', function () {
    var g = $('#q-guide'); g.hidden = !g.hidden; fitHelp.setAttribute('aria-expanded', !g.hidden);
    if (!g.hidden) track('luggage_guide_opened');
  });

  /* ======================================================== service tabs */
  function setService(svc) {
    S.service = svc;
    $$('.mt').forEach(function (t) { var on = t.dataset.service === svc; t.classList.toggle('on', on); t.setAttribute('aria-selected', on); });
    $$('[data-for]').forEach(function (n) { n.hidden = n.getAttribute('data-for') !== svc; });
  }
  $$('.mt').forEach(function (t) { t.addEventListener('click', function () { setService(t.dataset.service); }); });

  /* ====================================================== the address box */
  /* Pickup and Destination take an address, a town, a ZIP code or an airport. The server matches what is typed (POST
     /api/places/suggest): with Google once its key is set, else in the site's own list of towns. A suggestion with a
     code is a place to quote already; one of Google's gets its code when it is chosen (POST /api/places/resolve).
     `sure` marks the one the text means: the box takes it without a tap when the rider moves on.
     The area list stays in the page, hidden, holding the chosen place: the times, the quote and the presets read it.
     It shows again only if the server can't search. */
  var BOX = {};                                              /* the boxes, by the id of the list each stands for */
  var HINT = 'Address, town or airport', CHOOSE = 'Choose a match from the list.';
  var NOTE_FROM = 6;                                         /* letters typed before the list says what is missing */
  var TOUCH = !!window.matchMedia && matchMedia('(pointer:coarse)').matches;

  function sessionToken() {
    if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (ch) {
      var r = Math.random() * 16 | 0; return (ch === 'x' ? r : (r & 3 | 8)).toString(16);
    });
  }
  function make(tag, className, parent, text) {
    var el = document.createElement(tag);
    if (className) el.className = className;
    if (text) el.textContent = text;
    return parent.appendChild(el);
  }

  function addressBox(sel) {
    var id = sel.id + '-addr', holder = document.createDocumentFragment(), wrap = make('span', 'addr', holder);
    var input = make('input', 'addr-in', wrap), panel = make('div', 'addr-panel', wrap), list = make('ul', '', panel);
    var lacks = make('p', 'addr-note', panel), credit = make('p', 'addr-by', panel, 'Google Maps');
    var says = make('span', 'addr-says', wrap);
    var label = sel.closest('label'), session = sessionToken(), timer, seq = 0, active = -1;
    var items = [], note = '', answered = '';                /* what the server found, and the text it was asked for */
    var waiting = false, left = false;                       /* an answer is on its way; the rider has moved on */
    var chosen = { code: '', text: '', address: '' };

    input.type = 'text'; input.id = id; input.placeholder = HINT; input.maxLength = 120; input.spellcheck = false;
    list.id = id + '-list'; panel.hidden = true; says.id = id + '-says'; credit.translate = false;
    [['autocomplete', 'off'], ['autocapitalize', 'words'], ['enterkeyhint', 'next'], ['role', 'combobox'],
      ['aria-label', label ? $('.field-l', label).textContent : ''], ['aria-autocomplete', 'list'],
      ['aria-expanded', 'false'], ['aria-controls', list.id], ['aria-describedby', says.id + ' q-err']
    ].forEach(function (a) { input.setAttribute(a[0], a[1]); });
    list.setAttribute('role', 'listbox'); lacks.setAttribute('role', 'status'); says.setAttribute('role', 'status');
    sel.parentNode.insertBefore(holder, sel); sel.hidden = true;
    if (label) label.htmlFor = id;

    function typed() { return input.value.trim(); }
    function say(text) { says.textContent = text; }
    function open(on) {
      panel.hidden = !on; input.setAttribute('aria-expanded', String(on && items.length > 0)); mark(-1);
      /* on a phone the field moves to the top, so the list has the room above the keyboard */
      if (on && TOUCH) (label || wrap).scrollIntoView({ block: 'start', behavior: 'smooth' });
    }
    function mark(i) {
      active = i;
      $$('li', list).forEach(function (li, j) { li.setAttribute('aria-selected', String(j === i)); });
      if (i >= 0) input.setAttribute('aria-activedescendant', id + '-' + i); else input.removeAttribute('aria-activedescendant');
    }
    function draw() {
      list.innerHTML = '';
      items.forEach(function (it, i) {
        /* Google's matches stand apart from the site's own (its terms), and are credited below */
        var li = make('li', it.id && i && !items[i - 1].id ? 'addr-google' : '', list);
        li.id = id + '-' + i; li.setAttribute('role', 'option');
        make('b', '', li, it.main); if (it.secondary) make('small', '', li, it.secondary);
        li.addEventListener('click', function () { choose(i); });
      });
      list.hidden = !items.length;
      lacks.textContent = items.length || typed().length >= NOTE_FROM ? note : '';
      credit.hidden = !items.some(function (it) { return it.id; });
      open(items.length > 0 || !!lacks.textContent);
    }

    function forget() {                                      /* the text has changed: a new question */
      seq++; clearTimeout(timer); waiting = left = false; answered = ''; say('');
    }
    /* the place: chosen from the list, taken as sure, or set by a link */
    function set(code, text, address) {
      var opt = $$('option', sel).filter(function (o) { return o.value === code; })[0];
      if (!opt) { opt = make('option', '', sel, text); opt.value = code; }
      chosen = { code: code, text: text, address: address || '' };
      sel.value = code; sel.hidden = true; input.value = text;
      session = sessionToken();                              /* one Google session per place chosen */
      forget(); items = []; open(false); showError('');
      sel.dispatchEvent(new Event('change', { bubbles: true }));
    }
    function choose(i) {
      var it = items[i]; if (!it) return;
      if (it.code) {
        set(it.code, it.address || it.main, it.address);
        track('address_chosen', { precise: false });
      } else {
        var text = it.main + (it.secondary ? ', ' + it.secondary : ''), mine = ++seq;
        input.value = text; open(false); waiting = true;
        api('POST', '/api/places/resolve', { id: it.id, text: text, session: session }).then(function (r) {
          if (mine !== seq) return;
          set(r.code, r.address || r.label, r.address);
          track('address_chosen', { precise: !!r.precise });
        }).catch(function (e) { if (mine === seq) { waiting = false; items = []; note = e.message; answered = text; say(note); } });
      }
      if (TOUCH) input.blur();                               /* closes the keyboard */
    }
    function search() {
      var text = typed(), mine = ++seq;
      clearTimeout(timer); waiting = true;
      api('POST', '/api/places/suggest', { text: text, session: session }).then(function (r) {
        if (mine !== seq) return;
        waiting = false; answered = text; items = r.suggestions; note = r.note;
        if (left) settle(); else draw();
      }).catch(function () {
        if (mine !== seq) return;
        waiting = false; open(false); sel.hidden = false;
        say('We can’t look up addresses right now. Choose your area below.');
      });
    }
    /* the rider moves on (or presses Enter): the place the text means is taken, else the box says what to add */
    function settle() {
      left = true;
      if (sel.value || waiting || !typed()) open(false);
      else if (answered !== typed()) { open(false); search(); }
      else if (items[0] && items[0].sure) choose(0);
      else if (document.activeElement === input) draw();
      else { open(false); say(note || CHOOSE); }
    }

    input.addEventListener('input', function () {
      forget();
      if (sel.value) { sel.value = ''; sel.dispatchEvent(new Event('change', { bubbles: true })); }
      if (typed().length > 1) timer = setTimeout(search, 180); else { items = []; open(false); }
    });
    input.addEventListener('focus', function () {
      left = false;
      if (sel.value) setTimeout(function () { if (document.activeElement === input) input.select(); }, 0);
      else if (answered) draw();
    });
    input.addEventListener('blur', settle);
    input.addEventListener('keydown', function (e) {
      var n = items.length, shown = !panel.hidden && n;
      if (e.key === 'ArrowDown' && n) { e.preventDefault(); if (!shown) open(true); mark((active + 1) % n); }
      else if (e.key === 'ArrowUp' && shown) { e.preventDefault(); mark((active - 1 + n) % n); }
      else if (e.key === 'Enter') {
        e.preventDefault();
        if (shown && (active >= 0 || (answered === typed() && !note))) choose(Math.max(active, 0)); else settle();
      } else if (e.key === 'Escape' && !panel.hidden) { e.preventDefault(); open(false); }
    });
    /* a press in the list keeps the cursor in the box, and a tap there isn't one on the label around it */
    panel.addEventListener('mousedown', function (e) { e.preventDefault(); });
    panel.addEventListener('click', function (e) { e.preventDefault(); });
    sel.addEventListener('change', function () { if (!sel.hidden && sel.value) box.show(); });

    var box = BOX[sel.id] = {
      input: input,
      show: function () {                                    /* what the list holds: a preset, or an area chosen there */
        var o = sel.options[sel.selectedIndex];
        /* an airline airport is an address; for a private one the reservation asks which terminal (FBO) */
        chosen = { code: sel.value, text: sel.value ? o.textContent : '',
          address: (PAGE.terminals || {})[sel.value] ? o.textContent : '' };
        forget(); items = []; input.value = chosen.text; input.placeholder = HINT;
      },
      type: function (text) {                                /* an address in a booking link */
        sel.value = ''; box.show(); input.value = text.slice(0, input.maxLength); settle();
      },
      ask: function (area) {                                 /* a journey from a county: where in it? */
        sel.value = ''; box.show(); input.placeholder = 'Address or town in ' + area;
      },
      town: function (name, state) {                         /* a town of the fare map, at the price it shows there */
        var text = name + ', ' + state, mine;
        sel.value = ''; box.show(); input.value = text; waiting = true; mine = ++seq;
        api('GET', '/api/places/town?name=' + encodeURIComponent(name) + '&state=' + state).then(function (r) {
          if (mine === seq) set(r.code, r.label, '');
        }).catch(function () { if (mine === seq) box.type(text); });
      },
      chosen: function () { return chosen.code && chosen.code === sel.value ? chosen : null; },
      waiting: function () { return waiting; },
      missing: function () {
        return !sel.hidden || !typed() ? '' : waiting ? 'One moment, we are finding the address.' : note || CHOOSE;
      }
    };
    box.show();
  }

  /* A place from a link: one of the list's, a county to find the address in, or an address. */
  function preset(sel, code) {
    var box = BOX[sel.id], area = (PAGE.areas || []).indexOf(code) >= 0;
    sel.value = code || '';                                  /* "The Hamptons & East End, NY": the Hamptons */
    if (area) box.ask(sel.options[sel.selectedIndex].textContent.split(/[,(&]/)[0].trim().replace(/^The /, 'the '));
    else if (sel.value || !code) box.show();
    else box.type(code);
  }
  function placeText(sel) { var c = BOX[sel.id].chosen(); return c ? c.text : ''; }
  function placeAddress(sel) { var c = BOX[sel.id].chosen(); return c ? c.address : ''; }
  function askPlace(sel, plain) {                            /* the quote can't go without it: say so, and go there */
    var box = BOX[sel.id];
    showError(box.missing() || plain);
    if (!box.waiting()) (sel.hidden ? box.input : sel).focus();
  }

  /* Reservation presentation only: native inputs and API actions remain unchanged.
     Swap one stage at a time, keeping accessible content and the measured sheet height in sync. */
  var flowResize = null;
  function motionOff() { return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches; }
  function flowDirection(el, back) { el.dataset.flowDirection = back ? 'back' : 'forward'; }
  function focusStage(id) {
    var heading = $(id);
    if (heading && !heading.closest('[hidden]')) heading.focus({ preventScroll: true });
  }
  function resizeFlow(panel, before) {
    var after = panel.offsetHeight;
    if (!motionOff() && panel.animate && Math.abs(before - after) > 1) {
      flowResize = panel.animate([{height: before + 'px'}, {height: after + 'px'}],
        {duration: 250, easing: 'cubic-bezier(0,0,0,1)'});
    }
  }
  function swapFlow(from, to, back, heading) {
    if (!from || !to) return;
    var changed = to.hidden, panel = to.closest('dialog'), before = panel && panel.offsetHeight;
    if (flowResize) { flowResize.cancel(); flowResize = null; }
    if (changed) flowDirection(to, back);
    from.hidden = true; to.hidden = false;
    if (!changed || !panel || !panel.open) return;
    panel.scrollTop = 0;
    resizeFlow(panel, before);
    if (heading && !($('#book') && $('#book').open)) focusStage(heading);
  }

  /* ================================================================ quote */
  var form = $('#quote-form'), result = $('#quote-result');
  function showError(msg) { var e = $('#q-err'); e.textContent = msg; e.hidden = !msg; }
  var started = false;
  if (form) form.addEventListener('change', function () { if (!started) { started = true; track('quote_start'); } });

  function requestQuote() {
    var from = $('#q-from').value, to = $('#q-to').value;
    if (!from) { askPlace($('#q-from'), 'Choose where we collect you.'); return; }
    if (S.service === 'transfer' && !to) { askPlace($('#q-to'), 'Choose your destination.'); return; }
    if (S.arranged) { showError(''); showArrange(true); return; }     /* no times online: send the details */
    if (!when.value) { showError('Choose a pickup time.'); ($('.slot', $('#q-slot-grid')) || dateIn).focus(); return; }
    showError('');
    var btn = $('button[type="submit"]', form); btn.disabled = true; btn.textContent = 'Checking availability…';
    var body = { service: S.service, origin: from, destination: S.service === 'transfer' ? to : null,
      hours: S.service === 'hourly' ? +$('#q-hours').value : null, pickup_local: when.value,
      passengers: +$('#q-pax').textContent, large_bags: +$('#q-bags').textContent,
      carry_ons: +$('#q-carry').textContent, session_id: session.id, attribution: attribution() };
    return api('POST', '/api/quotes', body).then(function (q) {
      S.quote = q; S.trip = body;
      renderQuote(q);
      if (q.amount_cents) trackEcommerce('view_item', q, { bookable: q.bookable, instant: q.instant, availability: q.availability || 'n/a' });
    }).catch(function (e) { showError(e.message); })
      .then(function () { btn.disabled = false; btn.textContent = 'Reserve'; });
  }

  function renderQuote(q) {
    $('#r-route').textContent = routeLabel(q);
    $('#r-price').textContent = q.amount_cents ? money(q.amount_cents) : 'Priced personally';
    var was = $('#r-was'), offer = $('#r-offer');
    was.textContent = q.offer ? money(q.list_amount_cents) : '';
    offer.hidden = !q.offer;
    offer.textContent = q.offer ? q.offer.label + ' — ' + q.offer.percent_off + '% off our regular price of '
      + money(q.list_amount_cents) + ' until '
      + new Date(q.offer.ends).toLocaleDateString('en-US', { month: 'long', day: 'numeric', timeZone: 'America/New_York' }) : '';
    var rate = $('#r-rate');                 /* a fare at the Solo & Couples Rate: whom it covers, what a larger party pays */
    rate.hidden = !q.rate;
    $('b', rate).textContent = q.rate ? q.rate.name + '.' : ''; $('span', rate).textContent = q.rate ? q.rate.detail : '';
    $('#r-meta').textContent = fmtWhen(q.pickup_at) + ' · ' + (q.price_status === 'custom' ? 'We will confirm a price personally'
      : 'All-inclusive' + (q.price_status === 'estimate' && !q.instant ? ' · confirmed before payment' : ''));
    var msgs = $('#r-msgs'); msgs.innerHTML = '';
    q.messages.filter(function (m) { return m.code !== 'estimate'; }).forEach(function (m) {
      var li = document.createElement('li'); li.textContent = m.message; msgs.appendChild(li);
    });
    var alts = $('#r-alts'); alts.innerHTML = '';
    (q.alternatives || []).forEach(function (a) {
      var b = document.createElement('button'); b.type = 'button'; b.className = 'chip'; b.textContent = a.label;
      b.addEventListener('click', function () { when.value = a.pickup_local; track('alternative_time_selected'); requestQuote(); });
      alts.appendChild(b);
    });
    var book = $('#r-book');
    book.dataset.mode = q.bookable ? (q.instant ? 'instant' : 'request') : 'bespoke';
    book.textContent = q.bookable ? (q.instant ? 'Reserve' : 'Request this journey') : 'Arrange this journey';
    book.hidden = !q.bookable && (q.alternatives || []).length > 0;
    swapFlow(form, result, false, "#r-title");
  }

  if (form) {
    form.addEventListener('submit', function (e) { e.preventDefault(); requestQuote(); });
    $('#r-edit').addEventListener('click', function () {
      swapFlow(result, form, true, "#quote-h");
    });
    $('#r-book').addEventListener('click', function () {
      if (this.dataset.mode === 'bespoke') { showArrange(true); return; }
      openSheet();
    });
    var qs = new URLSearchParams(location.search);
    addressBox($('#q-from')); addressBox($('#q-to'));
    if (qs.get('from')) preset($('#q-from'), qs.get('from'));
    if (qs.get('to')) preset($('#q-to'), qs.get('to'));
    if (qs.get('service') === 'hourly') setService('hourly');
  }

  /* Service cards and popular journeys pre-fill the form */
  $$('[data-service]').forEach(function (el) {
    if (el.classList.contains('mt')) return;
    el.addEventListener('click', function () {
      var svc = el.dataset.service;
      if (svc === 'transfer' || svc === 'hourly') { setService(svc); result.hidden = true; form.hidden = false; showArrange(false); }
    });
  });
  /* Popular journeys, and the Pricing page's fare map cards (static/fare-map.js, drawn later): pre-fill the pickup
     and drop-off and open the reservation card. Delegated, so links added after load work too. */
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a.jr, a[data-journey]');
    if (!a) return;
    e.preventDefault(); setService('transfer');
    preset($('#q-to'), a.dataset.to);
    if (a.dataset.town) BOX['q-from'].town(a.dataset.town, a.dataset.state); else preset($('#q-from'), a.dataset.from);
    if (a.dataset.guests) setParty(a.dataset.guests);
    result.hidden = true; form.hidden = false; showArrange(false);
    openPanel('reserve');
    track(a.hasAttribute('data-journey') ? 'fare_map_journey_selected' : 'popular_journey_selected',
          { journey: a.dataset.from + '-' + a.dataset.to });
    loadSlots();
  });

  /* ============================================ pickup times, appointment-style */
  /* Only times that can really be reserved are shown (POST /api/slots applies the same rules as a quote).
     Picking one prices the trip at once. A newer request always wins over a slower, older one. */
  var slotGrid = $('#q-slot-grid'), slotMsg = $('#q-slots-msg'), slotTimer, slotSeq = 0;
  var ARRANGED = ['custom_route', 'authority_arranged'];   /* routes we take by request: the details are sent instead */
  function slotsMessage(text) { slotMsg.textContent = text; slotMsg.hidden = !text; }
  function setArranged(on) {
    S.arranged = on;
    $('#quote-form button[type="submit"]').textContent = on ? 'Arrange this journey' : 'Reserve';
  }
  function loadSlots() { if (slotGrid) { clearTimeout(slotTimer); slotTimer = setTimeout(fetchSlots, 200); } }
  function fetchSlots() {
    var from = $('#q-from').value, to = $('#q-to').value, seq = ++slotSeq;
    when.value = ''; slotGrid.innerHTML = ''; $('#q-slots-legend').hidden = true; setArranged(false);
    if (!from || (S.service === 'transfer' && !to) || !dateIn.value) {
      slotsMessage('Choose your journey and date to see available pickup times.'); return;
    }
    slotsMessage('Checking availability…');
    api('POST', '/api/slots', { service: S.service, origin: from, destination: S.service === 'transfer' ? to : null,
      hours: S.service === 'hourly' ? +$('#q-hours').value : null, date: dateIn.value,
      passengers: +$('#q-pax').textContent, large_bags: +$('#q-bags').textContent,
      carry_ons: +$('#q-carry').textContent }).then(function (r) {
      if (seq !== slotSeq) return;
      if (r.messages.length) {
        slotsMessage(r.messages.map(function (m) { return m.message; }).join(' '));
        setArranged(r.messages.every(function (m) { return ARRANGED.indexOf(m.code) >= 0; }));
        return;
      }
      if (!r.slots.length) { slotsMessage('Fully booked on this day. Try another date, or call or text ' + r.phone + '.'); return; }
      slotsMessage('');
      var anyRequest = false;
      r.slots.forEach(function (s) {
        var b = document.createElement('button'), req = s.mode === 'request';
        b.type = 'button'; b.className = 'slot num' + (req ? ' req' : ''); b.textContent = s.label;
        b.dataset.local = s.pickup_local; b.setAttribute('aria-pressed', 'false');
        if (req) { var tag = document.createElement('small'); tag.textContent = 'on request'; b.appendChild(tag); anyRequest = true; }
        b.addEventListener('click', function () { pickSlot(b); });
        slotGrid.appendChild(b);
      });
      $('#q-slots-legend').hidden = !anyRequest;
      track('slots_viewed', { count: r.slots.length });
    }).catch(function (e) { if (seq === slotSeq) slotsMessage(e.message); });
  }
  function pickSlot(b) {
    $$('.slot', slotGrid).forEach(function (x) { x.setAttribute('aria-pressed', x === b ? 'true' : 'false'); });
    when.value = b.dataset.local;
    track('slot_selected');
    requestQuote();
  }
  if (form && slotGrid) {
    ['#q-from', '#q-to', '#q-hours', '#q-date'].forEach(function (id) { $(id).addEventListener('change', loadSlots); });
    $$('.mt').forEach(function (t) { t.addEventListener('click', loadSlots); });
    loadSlots();                                  /* landing pages arrive with the route pre-selected */
  }

  /* ======================================================== reservation */
  var sheet = $('#book'), bform = $('#book-form'), step = 1;
  var TITLES = { 1: 'Your Details', 2: 'Your Cabin', 3: 'Review', 4: 'Done' };
  var MODE_DEFAULTS = { quiet: ['normal', 'off', 'minimal'], work: ['cool', 'off', 'minimal'],
    relax: ['cool', 'soft', 'minimal'], family: ['normal', 'soft', 'normal'] };
  function field(n) { return bform.elements[n]; }
  function prefill(n, value) {           /* what the rider hasn't changed follows the journey priced */
    var f = field(n); if (!f) return;
    if (!f.value || f.value === f.dataset.auto) { f.value = value || ''; f.dataset.auto = f.value; }
  }

  function openSheet() {
    var q = S.quote; if (!q || !sheet) return;
    $('#book-sum').innerHTML = '';
    var left = document.createElement('div'); left.className = 'trip-summary-text';
    var route = document.createElement('b'); route.textContent = routeLabel(q);
    var time = document.createElement('small'); time.textContent = fmtWhen(q.pickup_at);
    left.appendChild(route); left.appendChild(time);
    var right = document.createElement('b'); right.className = 'num trip-summary-price'; right.textContent = money(q.amount_cents);
    $('#book-sum').appendChild(left); $('#book-sum').appendChild(right);
    var isTransfer = S.trip.service === 'transfer';
    $$('[data-transfer]', bform).forEach(function (n) { n.hidden = !isTransfer; $('input', n).required = isTransfer; });
    var airport = (PAGE.airports || []).indexOf(S.trip.origin) >= 0 || (PAGE.airports || []).indexOf(S.trip.destination) >= 0;
    $$('[data-airport]', bform).forEach(function (n) { n.hidden = !airport; });
    var halls = (PAGE.terminals || {})[S.trip.origin], meet = $('[data-meet]', bform);
    if (meet) {                              /* commercial airport pickups: meet inside (default) or at the curb */
      meet.hidden = !halls;
      var pick = field('terminal'), kept = pick.value;
      while (pick.options.length > 1) pick.remove(1);
      (halls || []).forEach(function (name) {
        var o = document.createElement('option'); o.value = o.textContent = name; pick.appendChild(o);
      });
      pick.value = (halls || []).indexOf(kept) >= 0 ? kept : '';
      prefill('terminal', (halls || []).filter(function (h) {      /* typed with the airport: "JFK Terminal 4" */
        return (placeAddress($('#q-from')) + ',').indexOf(h + ',') >= 0;
      })[0]);
      $('[data-terminal]', bform).hidden = !halls || halls.length < 2;
    }
    prefill('pickup_address', placeAddress($('#q-from')));
    if (isTransfer) prefill('dropoff_address', placeAddress($('#q-to')) || PAGE.places[S.trip.destination] || '');
    go(1);
    if (sheet.showModal) sheet.showModal(); else sheet.setAttribute('open', '');
    focusStage('#book-h');
    document.body.classList.add('sheet-open');
    trackEcommerce('begin_checkout', q, { instant: q.instant });
  }
  function go(n) {
    var previous = step, progress = $('#book-progress'), before = sheet.offsetHeight;
    step = n; sheet.dataset.bookStep = String(n);
    $$('.pane', bform).forEach(function (p) {
      var active = +p.dataset.pane === n;
      if (active && sheet.open && previous !== n) flowDirection(p, n < previous);
      else if (active) delete p.dataset.flowDirection;
      p.hidden = !active;
      if (active) p.scrollTop = 0;
    });
    progress.hidden = n === 4;
    $$('[data-progress]', progress).forEach(function (item) {
      var i = +item.dataset.progress;
      item.classList.toggle('is-complete', i < n);
      if (i === n) item.setAttribute('aria-current', 'step');
      else item.removeAttribute('aria-current');
    });
    $('#book-h').textContent = n === 4 ? $('#done-h').textContent : TITLES[n];
    $('#book-step').textContent = n <= 3 ? 'Step ' + n + ' of 3' : '';
    $('#book-back').hidden = !(n > 1 && n < 4);
    $('#book-skip').hidden = n !== 2;
    nextLabel();
    $('#book-ft').hidden = n === 4; $('#book-sum').hidden = n === 4;
    bookError('');
    if (n === 3) buildReview();
    else if (n < 3) $('.trip-summary-price', sheet).textContent = money(S.quote.amount_cents);
    if (n === 4 && sheet.open) {
      if (flowResize) { flowResize.cancel(); flowResize = null; }
      resizeFlow(sheet, before);
    }
    track('reservation_step', { step: n });
    if (sheet.open) focusStage('#book-h');
  }
  function nextLabel() {
    $('#book-next').textContent = step === 3 ? (S.quote.instant ? 'Reserve & Pay ' + money(toPay()) : 'Send request') : 'Continue';
  }
  function fillRows(dl, rows) {
    dl.innerHTML = '';
    rows.forEach(function (r) {
      var dt = document.createElement('dt'), dd = document.createElement('dd');
      dt.textContent = r[0]; dd.textContent = r[1]; if (r[2]) dd.className = r[2];
      dl.appendChild(dt); dl.appendChild(dd);
    });
  }

  /* ------------------------------------------------ Celeste Stars on the Review step */
  /* The browser only asks ("use my Stars", a referral code); /api/stars/preview prices it exactly as the server will
     charge it, and a reservation made with a different amount is refused (amount_changed). A balance appears only
     on a device that has proved the email, by a "My Stars" link or the 6-digit code asked for here. */
  var ST = { use: false, typed: null, view: null, seq: 0, codeFor: null };
  function starsCfg() { var c = S.cfg && S.cfg.stars; return c && c.on && (c.spend || c.referrals) ? c : null; }
  function referral() {
    if (ST.typed) return ST.typed;
    var r = store.get(REF_KEY), days = (starsCfg() || {}).referral_days || 60;
    return r && r.code && Date.now() - r.at < days * 864e5 ? r.code : null;
  }
  function toPay() { return ST.view ? ST.view.amount_cents : S.quote.amount_cents; }
  function starsEmail() { return field('email').value.trim(); }
  function starsPreview() {
    var box = $('#book-stars');
    if (!box) return Promise.resolve();
    if (!starsCfg() || !S.quote) { ST.view = null; box.hidden = true; paintPrice(); return Promise.resolve(); }
    var seq = ++ST.seq;
    return api('POST', '/api/stars/preview', { quote_id: S.quote.quote_id, email: starsEmail(),
      phone: field('phone').value.trim() || null, use_stars: ST.use, referral_code: referral() }, true)
      .then(function (v) { if (seq === ST.seq) { ST.view = v.on ? v : null; paintStars(); } })
      .catch(function () { if (seq === ST.seq) { ST.view = null; paintStars(); } });
  }
  function paintStars() {
    var v = ST.view, box = $('#book-stars');
    box.hidden = !v || !(v.spend || v.referrals);
    if (!box.hidden) {
      var s = v.stars || {}, note = $('#stars-note'), canUse = !v.verified || s.available > 0;
      $('#stars-use-row').hidden = !v.spend || !canUse;
      $('#stars-use').checked = ST.use;
      $('#stars-use-label').textContent = v.verified && s.available_label
        ? 'Use ' + s.available_label + ' of your ' + s.balance_label : 'Use my ' + v.name;
      note.textContent = v.spend && v.verified && !s.available       /* the server says why: too few, or this fare */
        ? 'You have ' + s.balance_label + '. ' + (s.why_not || 'Stars can be used once you have ' + s.usable_from + '.') : '';
      note.hidden = !note.textContent;
      showCode(v.spend && ST.use && !v.verified);
      var r = v.referral || {}, msg = $('#ref-msg');
      $('#ref-row').hidden = !v.referrals;
      msg.textContent = r.applied && v.referral_cents ? 'A friend\u2019s welcome with code ' + r.code + ': '
        + money(v.referral_cents) + ' off your first ride.' : (r.message || '');
      msg.hidden = !msg.textContent;
      $('#ref-box').hidden = !!r.applied;
    }
    paintPrice();
  }
  function paintPrice() {
    var v = ST.view, q = S.quote, rows = [];
    if (v && (v.referral_cents || (v.stars && v.stars.cents))) {
      rows.push(['Fare', money(v.fare_cents)]);
      if (v.referral_cents) rows.push(['Friend\u2019s welcome', '\u2212' + money(v.referral_cents), 'credit']);
      if (v.stars && v.stars.cents) rows.push([v.name + ' \u00b7 ' + v.stars.label, '\u2212' + money(v.stars.cents), 'credit']);
      rows.push(['Total', money(v.amount_cents) + ' all-inclusive']);
    } else rows.push(['Total', money(q.amount_cents) + ' all-inclusive']);
    fillRows($('#book-price'), rows);
    $('.trip-summary-price', sheet).textContent = money(toPay());
    nextLabel();
  }
  function showCode(on) {
    $('#stars-code').hidden = !on;
    if (on && ST.codeFor !== starsEmail()) sendCode();
  }
  function sendCode() {
    var msg = $('#stars-code-msg');
    ST.codeFor = starsEmail();
    msg.textContent = 'Sending a code to ' + ST.codeFor + '\u2026';
    api('POST', '/api/stars/code', { email: ST.codeFor }, true)
      .then(function (r) { msg.textContent = r.message + ' Enter it here to use your Stars.'; })
      .catch(function (e) { msg.textContent = e.message; ST.codeFor = null; });
  }
  function verifyCode() {
    var code = $('#stars-code-in').value.replace(/\D/g, ''), msg = $('#stars-code-msg'), btn = $('#stars-verify');
    if (code.length !== 6) { msg.textContent = 'Enter the 6 digits from the email.'; return; }
    btn.disabled = true;
    api('POST', '/api/stars/verify', { email: starsEmail(), code: code }, true)
      .then(function () { $('#stars-code-in').value = ''; ST.codeFor = null; return starsPreview(); })
      .catch(function (e) { msg.textContent = e.message; })
      .then(function () { btn.disabled = false; });
  }
  function bookError(msg) { var e = $('#book-err'); e.textContent = msg; e.hidden = !msg; }
  /* The server's own rules (ContactIn and TripIn, app/web/public_api.py), checked here first, so a rider is told
     which box to correct and how. A box the server still refuses is worded from the same list (refused). */
  var EMAIL = /^[^\s@]{1,64}@[^\s@]{1,190}\.[a-z]{2,24}$/i;
  var FIX = {
    pickup_address: 'Please enter the pickup address: street and town, or terminal.',
    dropoff_address: 'Please enter the drop-off address: street and town, or terminal.',
    flight_number: 'Please enter just the flight or tail number, such as UA 1234.',
    name: 'Please enter your full name.',
    phone: 'Please enter a mobile number with 10 to 15 digits.',
    email: 'Please check your email address. It should look like name@example.com.',
    notes: 'Please shorten your notes to 500 characters.',
    message: 'Please shorten your details a little.',
    child_details: 'Please shorten the child\u2019s age and weight.',
    requests: 'Please shorten your requests to 500 characters.'
  };
  function fits(el) {
    var v = el.value.trim();
    if (el.type === 'checkbox') return !el.required || el.checked;
    if (!v) return !el.required;
    if (el.type === 'email') return EMAIL.test(v);
    if (el.type === 'tel') { var digits = v.replace(/\D/g, '').length; return digits >= 10 && digits <= 15; }
    return el.checkValidity() && !(el.minLength > 0 && v.length < el.minLength);   /* browsers skip minlength on filled-in text */
  }
  function validPane(n) {
    var flight = field('flight_number'), pane = '.pane[data-pane="' + n + '"] ';
    flight.value = flight.value.replace(/[^A-Za-z0-9]+/g, ' ').trim();             /* "KL-641" is a flight too */
    var wrong = $$(pane + 'input:not([type=radio]), ' + pane + 'textarea', bform).filter(function (el) {
      if (el.closest('[hidden]')) return false;
      var bad = !fits(el);
      el.classList.toggle('bad', bad);
      return bad;
    });
    if (!wrong.length) return true;
    wrong[0].focus();
    bookError(n === 3 ? 'Please accept the terms to continue.'
      : (wrong.length === 1 && FIX[wrong[0].name]) || 'Please complete the highlighted fields.');
    return false;
  }
  /* What the server refused in `form` (its reply names each box): marks those boxes, and gives the first of them and
     how to correct it. The box people never see is now and then filled in by a browser or a password manager: it is
     emptied, so the rider's next press goes through. */
  function refused(e, form) {
    var names = (e.fields || []).map(function (d) { return (d.loc || []).slice(-1)[0]; });
    var boxes = names.filter(function (n) { return FIX[n] && form.elements[n]; }).map(function (n) { return form.elements[n]; });
    if (names.indexOf('website') >= 0) form.elements.website.value = '';
    boxes.forEach(function (el) { el.classList.add('bad'); });
    if (boxes.length) return { box: boxes[0], message: FIX[boxes[0].name] };
    if (names.length && names.every(function (n) { return n === 'website'; })) {
      return { message: 'Your browser added something extra to the form. We\u2019ve removed it. Please press the button again.' };
    }
    var tel = $('#contact a[href^="tel:"]');
    return { message: names.length && tel ? 'We couldn\u2019t accept one of the details. Please call or text ' +
      tel.textContent + ' and we\u2019ll reserve it with you.' : e.message };
  }
  function prefs() {
    var v = function (n) { var el = bform.querySelector('input[name="' + n + '"]:checked'); return el ? el.value : undefined; };
    return { mode: v('mode'), temperature: v('temperature'), music: v('music'), conversation: v('conversation'),
      still_water: field('still_water').checked, child_seat: field('child_seat').value,
      child_details: field('child_details').value.trim() || null, requests: field('requests').value.trim() || null };
  }
  function cabinChoice(name) {   /* a cabin choice as the Cabin step names it (Quiet, Comfortable), not its code */
    var el = bform.querySelector('input[name="' + name + '"]:checked');
    var label = el && bform.querySelector('label[for="' + el.id + '"]');
    return label ? (label.querySelector('b') || label).textContent.trim() : (el ? el.value : '');
  }
  function buildReview() {
    var q = S.quote, pr = prefs(), rows = [['When', fmtWhen(q.pickup_at)], ['From', field('pickup_address').value]];
    if (meetChoice()) rows.push(['Meeting', cabinChoice('pickup_style') + (field('terminal').value ? ' · ' + field('terminal').value : '')]);
    if (S.trip.service === 'transfer') rows.push(['To', field('dropoff_address').value]);
    else rows.push(['Duration', S.trip.hours + ' hours']);
    rows.push(['Guests', S.trip.passengers + ' · ' + S.trip.large_bags + ' large · ' + S.trip.carry_ons + ' carry-on']);
    if (q.rate) rows.push(['Rate', q.rate.name + '. ' + q.rate.detail]);
    rows.push(['Cabin', cabinChoice('mode') + ' · ' + cabinChoice('temperature') + (pr.child_seat !== 'none' ? ' · Child seat' : '')],
      ['Contact', field('name').value]);
    fillRows($('#book-review'), rows);
    ST.view = null;                       /* priced afresh for this quote, email and phone */
    paintPrice();
    starsPreview();
    /* The cancellation terms this reservation is made under, and what they mean for this pickup. */
    var terms = q.policy || {}, note = $('#book-refund-note');
    if (terms.summary) $('#book-terms-note').textContent = terms.summary;
    $('#book-payment-note').textContent = q.instant
      ? 'Secure payment by Stripe. Your receipt is sent by email.'
      : 'No payment is taken at this step. If your request is confirmed, we will email you a secure payment link.';
    if (note) { note.textContent = terms.note || ''; note.hidden = !terms.note; }
  }
  function meetChoice() {
    var meet = $('[data-meet]', bform), on = meet && !meet.hidden && $('[name=pickup_style]:checked', bform);
    return on ? on.value : null;
  }
  function submit() {
    if (ST.use && ST.view && ST.view.spend && !ST.view.verified) {
      bookError('Enter the 6-digit code we emailed you, or untick \u201cUse my Stars\u201d.'); return;
    }
    var btn = $('#book-next'); btn.disabled = true; btn.textContent = S.quote.instant ? 'Opening secure payment…' : 'Sending…';
    var body = {
      quote_id: S.quote.quote_id,
      contact: { name: field('name').value.trim(), email: field('email').value.trim(), phone: field('phone').value.trim() },
      trip: { pickup_address: field('pickup_address').value.trim(),
        dropoff_address: S.trip.service === 'transfer' ? field('dropoff_address').value.trim() : 'As directed (hourly)',
        flight_number: field('flight_number').value.trim() || null, notes: field('notes').value.trim() || null,
        pickup_style: meetChoice(), terminal: meetChoice() ? (field('terminal').value || null) : null },
      preferences: prefs(), remember_preferences: field('remember_preferences').checked,
      accept_policy_version: (S.quote.policy && S.quote.policy.version) || (S.cfg && S.cfg.policy.version) || PAGE.policyVersion,
      source: (attribution().utm_source) || 'direct', attribution: attribution(), website: field('website').value,
      use_stars: !!(ST.view && ST.view.verified && ST.use),
      referral_code: ST.view && ST.view.referral && ST.view.referral.applied ? ST.view.referral.code : null,
      expected_amount_cents: ST.view ? ST.view.amount_cents : null
    };
    api('POST', '/api/bookings', body, true).then(function (r) {
      if (r.checkout_url) {
        trackEcommerce('add_payment_info', S.quote, { payment_type: 'stripe_checkout' });
        window.location.assign(r.checkout_url);
        return;
      }
      trackEcommerce('generate_lead', S.quote, { instant: r.instant });
      $('#done-h').textContent = r.instant ? 'Reserved — Payment Pending' : 'Request Received';
      $('#done-text').textContent = r.instant
        ? 'Reference ' + r.ref + '. Your time is held — complete payment from your trip page to confirm.'
        : 'Reference ' + r.ref + '. We are confirming the details and will email you shortly — no payment has been taken. If you don\u2019t see our email, please check your spam or junk folder.';
      $('#done-link').href = r.trip_url;
      go(4);
    }).catch(function (e) {
      if (e.code === 'amount_changed' || e.code === 'stars_unverified') {   /* Stars or a code changed since the preview */
        return starsPreview().then(function () {
          bookError(e.code === 'amount_changed' ? 'Your total has just changed. Please check it below, then reserve again.'
            : 'Please confirm your email to use your Stars.');
        });
      }
      if (e.code === 'policy_changed') {          /* the owner changed the terms mid-booking: show the new ones */
        return Promise.resolve(requestQuote()).then(function () {
          if (S.quote && S.quote.bookable) buildReview();
          bookError('Our cancellation terms have just been updated. Please read them below, then reserve again.');
        });
      }
      if (e.code === 'quote_expired') {           /* prices are held for a while: check it again, as it stands now */
        var old = S.quote;
        return Promise.resolve(requestQuote()).then(function () {
          var q = S.quote;
          if (!q || q === old) {                  /* the new price couldn't be fetched */
            bookError('That price has expired. Close this window and request a new price.');
          } else if (!q.bookable || !q.amount_cents) {
            bookError('That price had expired, and that time is no longer open. Close this to see the nearest open times.');
          } else {
            buildReview();
            bookError(q.amount_cents === old.amount_cents
              ? 'That price had expired, so we checked again: it\u2019s still ' + money(q.amount_cents) + '. Please reserve again.'
              : 'That price had expired, so we checked again: it\u2019s now ' + money(q.amount_cents) + '. Please check it below, then reserve again.');
          }
        });
      }
      if (e.code === 'slot_taken') {
        bookError('That time was just reserved by someone else. Close this to see the nearest open times.');
        requestQuote(); return;
      }
      var no = refused(e, bform), pane = no.box && no.box.closest('.pane');
      if (pane) { go(+pane.dataset.pane); setTimeout(function () { no.box.focus(); }, 80); }   /* back to the step it is on */
      bookError(no.message);
    }).then(function () { btn.disabled = false; nextLabel(); });
  }
  if (bform) {
    $('#book-next').addEventListener('click', function () {
      if (!validPane(step)) return;
      if (step < 3) go(step + 1); else submit();
    });
    $('#book-skip').addEventListener('click', function () { go(3); });
    $('#book-back').addEventListener('click', function () { if (step > 1) go(step - 1); });
    bform.addEventListener('input', function (e) { if (e.target.classList) e.target.classList.remove('bad'); });
    $$('input[name="mode"]', bform).forEach(function (r) {
      r.addEventListener('change', function () {
        MODE_DEFAULTS[r.value].forEach(function (v, i) {
          var el = bform.querySelector('input[name="' + ['temperature', 'music', 'conversation'][i] + '"][value="' + v + '"]');
          if (el) el.checked = true;
        });
      });
    });
    field('child_seat').addEventListener('change', function () { $('[data-child]', bform).hidden = this.value === 'none'; });
    if ($('#book-stars')) {
      $('#stars-use').addEventListener('change', function () { ST.use = this.checked; starsPreview(); });
      $('#stars-verify').addEventListener('click', verifyCode);
      $('#stars-resend').addEventListener('click', sendCode);
      $('#ref-apply').addEventListener('click', function () {
        ST.typed = $('#ref-in').value.trim().toUpperCase() || null; starsPreview();
      });
      [['#stars-code-in', '#stars-verify'], ['#ref-in', '#ref-apply']].forEach(function (p) {
        $(p[0]).addEventListener('keydown', function (e) {    /* Enter would submit (close) the dialog form */
          if (e.key === 'Enter') { e.preventDefault(); $(p[1]).click(); }
        });
      });
    }
    sheet.addEventListener('click', function (e) { if (e.target === sheet) sheet.close(); });
    sheet.addEventListener('close', function () {
      if (step === 4 && panels.reserve && panels.reserve.open) panels.reserve.close();   /* the request is sent */
      lockPage();
    });
  }

  /* ======================================================= arranged journeys */
  /* A journey we cannot reserve online is arranged personally, in the reservation panel in place of the card. */
  var arrange = $('#arrange'), bookingBox = $('#booking');
  function party(guests, bags, carry) { return 'Guests: ' + guests + ', large bags: ' + bags + ', carry-ons: ' + carry; }
  function showArrange(on) {
    if (!arrange) return;
    if (on && S.arranged) {                       /* from the card itself: no price, no time yet */
      var day = new Date(dateIn.value + 'T12:00:00Z').toLocaleDateString('en-US',
        { timeZone: 'UTC', weekday: 'short', month: 'short', day: 'numeric' });
      arrange.elements.message.value = (S.service === 'hourly'
        ? placeText($('#q-from')) + ' · ' + $('#q-hours').value + ' hours' : placeText($('#q-from')) + ' → ' + placeText($('#q-to')))
        + '\n' + day + ', pickup time: \n'
        + party($('#q-pax').textContent, $('#q-bags').textContent, $('#q-carry').textContent);
      arrange.elements.topic.selectedIndex = 3;
    } else if (on && S.quote) {
      arrange.elements.message.value = routeLabel(S.quote) + '\n' + fmtWhen(S.quote.pickup_at) + '\n'
        + party(S.trip.passengers, S.trip.large_bags, S.trip.carry_ons);
      arrange.elements.topic.selectedIndex = 3;
    }
    if (on) swapFlow(bookingBox, arrange, false, '#arrange-h');
    else swapFlow(arrange, bookingBox, true, result.hidden ? '#quote-h' : '#r-title');
  }
  if (arrange) {
    $('#arrange-back').addEventListener('click', function () { showArrange(false); });
    arrange.addEventListener('submit', function (e) {
      e.preventDefault();
      var out = $('.form-out', arrange), email = arrange.elements.email.value.trim();
      if (!EMAIL.test(email) || !arrange.elements.message.value.trim()) {
        out.textContent = 'Please add your email and a few details.'; return;
      }
      var btn = $('button[type="submit"]', arrange); btn.disabled = true;
      api('POST', '/api/inquiries', { kind: 'custom_quote', email: email, name: arrange.elements.name.value.trim() || null,
        phone: arrange.elements.phone.value.trim() || null,
        message: arrange.elements.topic.value + '\n\n' + arrange.elements.message.value.trim(),
        source: attribution().utm_source || null, website: arrange.elements.website.value })
        .then(function () { arrange.reset(); out.textContent = 'Thank you. We will be in touch personally.';
          track('generate_lead', { lead_type: 'bespoke', currency: 'USD', value: 0 }); })
        .catch(function (err) { var no = refused(err, arrange); out.textContent = no.message; if (no.box) no.box.focus(); })
        .then(function () { btn.disabled = false; });
    });
  }

  /* ============================================== reserve and contact panels */
  /* The reservation card and Contact us open over the page, from the header and every link to #reserve or
     #contact. An open panel is a step in the browser's history, so Back closes it rather than leaving. */
  var panels = { reserve: $('#reserve-sheet'), contact: $('#contact-sheet') }, pushed = null;
  function lockPage() { document.body.classList.toggle('sheet-open', !!document.querySelector('dialog[open]')); }
  function openPanel(name, push) {
    var d = panels[name]; if (!d || d.open) return;
    var other = panels[name === 'reserve' ? 'contact' : 'reserve'];
    if (other && other.open) { other.close(); history.replaceState(history.state, '', '#' + name); if (pushed) pushed = name; }
    else if (push !== false && location.hash !== '#' + name) { history.pushState({ panel: name }, '', '#' + name); pushed = name; }
    if (d.showModal) d.showModal(); else d.setAttribute('open', '');
    lockPage();
  }
  Object.keys(panels).forEach(function (name) {
    var d = panels[name]; if (!d) return;
    $$('[data-close]', d).forEach(function (b) { b.addEventListener('click', function () { d.close(); }); });
    d.addEventListener('click', function (e) { if (e.target === d) d.close(); });
    d.addEventListener('close', function () {
      lockPage();
      if (location.hash !== '#' + name) return;                  /* Back, or the other panel took its place */
      if (pushed === name) { pushed = null; history.back(); }
      else history.replaceState(null, '', location.pathname + location.search);
    });
  });
  window.addEventListener('popstate', function () {
    var want = location.hash.slice(1);
    Object.keys(panels).forEach(function (name) {
      if (panels[name] && panels[name].open && name !== want) { pushed = null; panels[name].close(); }
    });
    if (sheet && sheet.open && want !== 'reserve') sheet.close();
    if (panels[want]) openPanel(want, false);
  });
  document.addEventListener('click', function (e) {
    var a = e.target.closest && e.target.closest('a[href="#reserve"], a[href="#contact"]');
    if (!a) return;
    e.preventDefault(); openPanel(a.getAttribute('href').slice(1));
  });
  if (panels[location.hash.slice(1)]) openPanel(location.hash.slice(1), false);

  /* ================================================================ menu */
  /* Below 1100px the header's links fold into a menu (site.css). */
  var menuBtn = $('.menu');
  function setMenu(open) { if (menuBtn) menuBtn.setAttribute('aria-expanded', open ? 'true' : 'false'); }
  function menuOpen() { return !!menuBtn && menuBtn.getAttribute('aria-expanded') === 'true'; }
  if (menuBtn) {
    menuBtn.addEventListener('click', function () { setMenu(!menuOpen()); });
    document.addEventListener('click', function (e) {
      if (menuOpen() && (!e.target.closest('.nav-in') || e.target.closest('#menu a'))) setMenu(false);
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && menuOpen()) { setMenu(false); menuBtn.focus(); }
    });
  }

  /* ========================================================= hero motion */
  /* The photographs breathe slowly (site.css) and take turns, hero.1, hero.2, … (marketing/images.py): each
     holds for HOLD, then the next fades in over it. A photograph is fetched when its turn first comes, not
     with the page, and the turn waits until it is ready. The button pauses and resumes both. With reduced
     motion the first photograph simply stays. Turning waits while the hero is out of view or the page is
     hidden, and the current slide gets its full time again when it resumes. */
  var hero = $('.hero'), motion = $('.motion'), slides = $$('.hero-slide');
  var HOLD = 8000, turnTimer = 0, current = 0, heroInView = true;
  function turning() { return !hero.classList.contains('paused') && heroInView && !document.hidden; }
  function schedule() { clearTimeout(turnTimer); if (turning()) turnTimer = setTimeout(turn, HOLD); }
  function turn() {
    var next = (current + 1) % slides.length, slide = slides[next], img = $('img', slide);
    slides.forEach(function (s) { s.classList.remove('was'); });   /* all beneath the slide on show */
    slide.classList.add('next');                               /* displayed but clear: it loads now */
    img.loading = 'eager';
    (img.decode ? img.decode() : Promise.resolve()).catch(function () {}).then(function () {
      if (!img.naturalWidth || !turning()) { schedule(); return; }  /* not loaded, or paused: try later */
      void getComputedStyle(slide).opacity;                    /* settle it clear, so the fade starts there */
      slides[current].classList.remove('on');
      slides[current].classList.add('was');                    /* stays beneath while the next fades in */
      slide.classList.remove('next');
      slide.classList.add('on');
      current = next;
      schedule();
    });
  }
  if (hero && motion) motion.addEventListener('click', function () {
    motion.setAttribute('aria-pressed', hero.classList.toggle('paused') ? 'true' : 'false');
    if (slides.length > 1) schedule();
  });
  if (hero && slides.length > 1 && !reduce) {
    slides[0].classList.add('on');
    $('.hero-visual').classList.add('turning');
    slides.forEach(function (s) {
      s.addEventListener('transitionend', function (e) {        /* once covered, the last slide can go */
        if (e.target === s && e.propertyName === 'opacity' && s.classList.contains('on')) {
          slides.forEach(function (x) { if (x !== s) x.classList.remove('was'); });
        }
      });
    });
    document.addEventListener('visibilitychange', schedule);
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(function (es) { heroInView = es[0].isIntersecting; schedule(); }).observe(hero);
    } else schedule();
  }

  /* ====================================================== cabin carousel */
  /* The Escalade's cabin photographs (sections.cabin), one at a time: the arrows, the thumbnails, ←/→ while the
     carousel has focus, and a sideways swipe on the photograph. The others are fetched once the carousel is first
     touched, hovered or focused, and a photograph is shown once it has loaded, its label and title with it. */
  $$('[data-gallery]').forEach(function (g) {
    var photos = $$('.gallery-image img', g), thumbs = $$('[data-slide]', g), pic = $('.gallery-image', g);
    var label = $('[data-label]', g), title = $('[data-title]', g), want = 0, swipe = null;
    function fetchAll() { photos.forEach(function (img) { img.loading = 'eager'; }); }
    function show(n) {
      var i = want = (n + photos.length) % photos.length, img = photos[i];
      thumbs.forEach(function (b, k) { b.setAttribute('aria-pressed', k === i ? 'true' : 'false'); });
      img.loading = 'eager';
      (img.decode ? img.decode() : Promise.resolve()).catch(function () {}).then(function () {
        if (i !== want) return;                                  /* a later choice took its place */
        photos.forEach(function (p, k) { p.hidden = k !== i; });
        label.textContent = thumbs[i].getAttribute('data-label');
        title.textContent = thumbs[i].getAttribute('data-title');
      });
    }
    ['pointerenter', 'focusin', 'touchstart'].forEach(function (t) {
      g.addEventListener(t, fetchAll, { once: true, passive: true });
    });
    g.addEventListener('click', function (e) {
      var b = e.target.closest('button'); if (!b) return;
      if (b.hasAttribute('data-slide')) show(+b.getAttribute('data-slide'));
      else if (b.hasAttribute('data-step')) show(want + +b.getAttribute('data-step'));
    });
    g.addEventListener('keydown', function (e) {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      e.preventDefault(); show(want + (e.key === 'ArrowRight' ? 1 : -1));
    });
    pic.addEventListener('pointerdown', function (e) { swipe = e.pointerType === 'touch' ? [e.clientX, e.clientY] : null; });
    pic.addEventListener('pointercancel', function () { swipe = null; });
    pic.addEventListener('pointerup', function (e) {
      if (!swipe) return;
      var dx = e.clientX - swipe[0], dy = e.clientY - swipe[1]; swipe = null;
      if (Math.abs(dx) > 42 && Math.abs(dx) > 1.4 * Math.abs(dy)) show(want + (dx < 0 ? 1 : -1));
    });
  });

  /* ========================================================= page polish */
  $$('[data-year]').forEach(function (n) { n.textContent = new Date().getFullYear(); });
  /* On phones and tablets Reserve stays within reach: the bar at the foot of the screen appears once the
     header, with its own Reserve, has scrolled away. */
  var mbar = $('#mbar'), top = $('#top');
  if ('IntersectionObserver' in window) {
    if (mbar && top) new IntersectionObserver(function (es) { mbar.classList.toggle('show', !es[0].isIntersecting); }).observe(top);
    if (!reduce) {
      var io = new IntersectionObserver(function (es) {
        es.forEach(function (en) { if (en.isIntersecting) { en.target.classList.add('in'); io.unobserve(en.target); } });
      }, { rootMargin: '0px 0px -5% 0px', threshold: 0.03 });
      $$('.sec .h2, .cabin-head .h2, .svc-cards li, .svc-more li, .pillars li, .steps li, .gallery, .fit-cards, .split-art, .phone, .journeys li, .hourly-card, .stars-art, .stars-intro, .stars-metrics li, .stars-ref h2')
        .forEach(function (el) { el.classList.add('reveal'); io.observe(el); });

      /* The footer's logo plays its motion once, when most of it is in view (motion: marketing/brand.py).
         Without this script, or with reduced motion, it is simply shown. */
      var logos = new IntersectionObserver(function (es) {
        es.forEach(function (en) {
          if (!en.isIntersecting) return;
          en.target.classList.remove('pre'); en.target.classList.add('play'); logos.unobserve(en.target);
        });
      }, { threshold: 0.6 });
      $$('.brand-reveal').forEach(function (el) { el.classList.add('pre'); logos.observe(el); });
    }
  }
})();
