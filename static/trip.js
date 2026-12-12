/* Trip and shared-location pages.
   Shows only real location reports: the marker sits at the last fix, the age is
   always visible, and the view turns "stale" instead of guessing when reports stop. */
(function () {
  'use strict';
  var cfgEl = document.getElementById('trip-config');
  if (!cfgEl) return;
  var cfg = JSON.parse(cfgEl.textContent);
  var ET = 'America/New_York';
  var $ = function (s) { return document.querySelector(s); };

  /* ------------------------------------------------ local times (always ET) */
  function fmt(iso) {
    var d = new Date(iso);
    if (isNaN(d)) return iso;
    return d.toLocaleString('en-US', { timeZone: ET, weekday: 'short', month: 'short', day: 'numeric',
      hour: 'numeric', minute: '2-digit' }) + ' ET';
  }
  document.querySelectorAll('[data-local-time]').forEach(function (el) {
    var v = el.getAttribute('data-local-time');
    if (v && v !== 'None') el.textContent = (el.getAttribute('data-prefix') || '') + fmt(v);
  });

  function api(method, url, body) {
    return fetch(url, {
      method: method, headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: body ? JSON.stringify(body) : undefined, credentials: 'omit', cache: 'no-store'
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) {
          var err = new Error(j.message || j.detail || 'Something went wrong.');
          err.code = j.error; err.status = r.status; throw err;
        }
        return j;
      });
    });
  }

  /* ------------------------------------------- status: refresh on change */
  if (cfg.mode !== 'share') {
    var fast = /checkout=returned/.test(location.search) && cfg.status === 'payment_pending';
    setInterval(function () {
      api('GET', '/api/trips/' + cfg.token).then(function (t) {
        if (t.status !== cfg.status) location.replace(location.pathname);
      }).catch(function () {});
    }, fast ? 5000 : 30000);
  }

  /* ------------------------------------------------------------ live map */
  if (cfg.tracking && window.L && document.getElementById('map')) {
    var map = L.map('map', { zoomControl: false, attributionControl: true, scrollWheelZoom: false })
      .setView([40.75, -74.05], 11);
    L.control.zoom({ position: 'bottomright' }).addTo(map);
    L.tileLayer(cfg.tiles, { maxZoom: 19, attribution: cfg.attribution }).addTo(map);
    var marker = null, accuracy = null, lastFix = null, centred = false;
    var carIcon = function (stale) {
      return L.divIcon({ className: '', iconSize: [40, 40], iconAnchor: [20, 20],
        html: '<div class="car-mk' + (stale ? ' stale' : '') + '"><svg width="18" height="18" viewBox="0 0 24 24" ' +
          'fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M5 17h14M3 13l1.6-5A2 ' +
          '2 0 016.5 6.5h11a2 2 0 011.9 1.5L21 13v4H3v-4z"/></svg></div>' });
    };
    var url = cfg.mode === 'share' ? '/api/share/' + cfg.shareToken + '/position' : '/api/trips/' + cfg.token + '/position';

    function clearCar() {          /* no position to show: no car on the map, no "Updated … ago" */
      if (marker) { map.removeLayer(marker); map.removeLayer(accuracy); marker = accuracy = null; }
      lastFix = null; centred = false;
      var age = $('#pos-age'); if (age) age.textContent = '';
    }
    function paint(p) {
      var status = $('#pos-status'), note = $('#pos-note');
      if (p.status_label && $('#share-status')) $('#share-status').textContent = p.status_label;
      if (!p.available) {
        clearCar();
        status.innerHTML = '<span class="dot"></span> ' + (p.message ? 'Waiting for location' : p.status_label);
        if (note) { note.hidden = !p.message; note.className = 'notice'; note.textContent = p.message || ''; }
        return;
      }
      lastFix = new Date(p.reported_at);
      var ll = [p.lat, p.lon];
      if (!marker) {
        marker = L.marker(ll, { icon: carIcon(p.stale), keyboard: false }).addTo(map);
        accuracy = L.circle(ll, { radius: p.accuracy_m || 0, weight: 0, fillOpacity: 0.08, fillColor: '#000' }).addTo(map);
      } else {
        marker.setLatLng(ll); marker.setIcon(carIcon(p.stale));
        accuracy.setLatLng(ll); accuracy.setRadius(p.accuracy_m || 0);
      }
      if (!centred) { map.setView(ll, 14); centred = true; } else if (!map.getBounds().pad(-0.2).contains(ll)) { map.panTo(ll); }
      status.innerHTML = p.stale ? '<span class="dot stale"></span> Last known position'
                                 : '<span class="dot live"></span> Live';
      if (note) { note.hidden = !p.stale; note.className = 'notice warn'; note.textContent = p.message || ''; }
      tickAge();
    }
    function tickAge() {
      var el = $('#pos-age'); if (!el || !lastFix) return;
      var s = Math.max(0, Math.round((Date.now() - lastFix.getTime()) / 1000));
      el.textContent = 'Updated ' + (s < 60 ? s + 's' : Math.floor(s / 60) + 'm ' + (s % 60) + 's') + ' ago';
    }
    var timers = [], ended = false;
    function end(message) {        /* a shared link that has ended: say so, show nothing, stop asking */
      ended = true;
      timers.forEach(clearInterval);
      clearCar();
      document.getElementById('map').hidden = true;
      $('#pos-status').innerHTML = '<span class="dot"></span> ' + message;
      var note = $('#pos-note'); if (note) note.hidden = true;
      $('#share-status').textContent = 'Link Ended';
    }
    function poll() {
      if (ended) return;
      api('GET', url).then(paint).catch(function (e) {
        if (cfg.mode === 'share' && e.status === 404) { end(e.message); return; }
        var st = $('#pos-status'); if (st) st.innerHTML = '<span class="dot stale"></span> ' + e.message;
      });
    }
    poll();
    timers.push(setInterval(poll, 8000), setInterval(tickAge, 1000));
    document.addEventListener('visibilitychange', function () { if (!document.hidden) poll(); });
  }

  /* ------------------------------- shared link with tracking switched off */
  if (cfg.mode === 'share' && !cfg.tracking && !cfg.ended) {   /* no map: keep the trip's stage current */
    var stageTimer, stagePoll = function () {
      api('GET', '/api/share/' + cfg.shareToken + '/position').then(function (p) {
        $('#share-status').textContent = p.status_label;
      }).catch(function (e) {
        if (e.status !== 404) return;
        clearInterval(stageTimer); cfg.ended = true;
        $('#share-status').textContent = 'Link Ended';
        $('#pos-status').innerHTML = '<span class="dot"></span> ' + e.message;
      });
    };
    stageTimer = setInterval(stagePoll, 30000);
    document.addEventListener('visibilitychange', function () { if (!document.hidden && !cfg.ended) stagePoll(); });
  }

  /* -------------------------------------------------------------- actions */
  var share = $('#share-btn');
  if (share) share.addEventListener('click', function () {
    share.disabled = true;
    api('POST', '/api/trips/' + cfg.token + '/share', { hours: 4 }).then(function (r) {
      var out = $('#share-out');
      out.innerHTML = '';
      var a = document.createElement('a'); a.href = r.share_url; a.textContent = r.share_url; out.appendChild(a);
      if (navigator.share) { navigator.share({ title: 'Follow my car', url: r.share_url }).catch(function () {}); }
      else if (navigator.clipboard) { navigator.clipboard.writeText(r.share_url).then(function () {
        out.appendChild(document.createTextNode(' — copied.')); }).catch(function () {}); }  // refused: the link shows
    }).catch(function (e) { $('#share-out').textContent = e.message; })
      .then(function () { share.disabled = false; });
  });
  var unshare = $('#unshare-btn');
  if (unshare) unshare.addEventListener('click', function () {
    api('DELETE', '/api/trips/' + cfg.token + '/share').then(function () { location.reload(); });
  });
  var cancel = $('#cancel-btn');
  function money(c) { return '$' + (c / 100).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
  if (cancel) cancel.addEventListener('click', function () {
    var paid = cancel.dataset.paid === '1', refund = +cancel.dataset.refund || 0, out = $('#cancel-out');
    var ask = !paid ? 'Cancel this trip? Nothing has been charged.'
      : refund ? 'Cancel this trip? ' + money(refund) + ' will be refunded to your original payment method.'
      : 'Cancel this trip? Under the terms you booked with, no refund is due.';
    if (!window.confirm(ask + ' This cannot be undone.')) return;
    cancel.disabled = true;
    api('POST', '/api/trips/' + cfg.token + '/cancel', { expected_refund_cents: paid ? refund : 0 }).then(function (r) {
      out.textContent = r.refund_cents ? 'Cancelled. ' + money(r.refund_cents) + ' is on its way back to you, and a confirmation is in your inbox.'
        : r.refund_failed ? 'Cancelled. Your refund is being arranged, and we will email you.'
        : 'Cancelled. A confirmation is in your inbox.';
      setTimeout(function () { location.reload(); }, 2400);
    }).catch(function (e) {
      out.textContent = e.message;
      if (e.code === 'refund_changed') { setTimeout(function () { location.reload(); }, 2400); return; }
      cancel.disabled = false;
    });
  });
  /* Ride changes (services/ride_changes.py): edit the ride, see the new total, confirm. Nothing changes before. */
  var chBox = $('#change-box'), quoted = null;
  function confirmChange(id, delta, btn, out) {
    btn.disabled = true;
    api('POST', '/api/trips/' + cfg.token + '/changes/' + id + '/confirm', { expected_delta_cents: delta }).then(function (r) {
      if (r.checkout_url) { out.textContent = 'Opening secure payment…'; window.location.assign(r.checkout_url); return; }
      out.textContent = r.refund_cents ? 'Done. ' + money(r.refund_cents) + ' is on its way back to you, and a confirmation is in your inbox.'
        : 'Done. Your ride is changed, and a confirmation is in your inbox.';
      setTimeout(function () { location.replace(location.pathname); }, 2400);
    }).catch(function (e) {
      if (e.code === 'change_expired' || e.code === 'change_stale') clearQuote();   /* first: it empties the message */
      out.textContent = e.message; btn.disabled = false;
    });
  }
  function clearQuote() {
    quoted = null;
    var q = $('#change-quote'); if (q) q.hidden = true;
    var o = $('#change-out'); if (o) o.textContent = '';
  }
  if (chBox) {
    var stops = $('#stops'), max = +stops.getAttribute('data-max');
    var syncStops = function () {
      var rows = stops.querySelectorAll('[data-stop]');
      $('#add-stop').hidden = rows.length >= max;
      rows.forEach(function (li, i) {
        li.querySelector('[data-up]').disabled = i === 0;
        li.querySelector('[data-down]').disabled = i === rows.length - 1;
      });
    };
    syncStops();
    $('#add-stop').addEventListener('click', function () {
      stops.appendChild($('#stop-tpl').content.cloneNode(true));
      syncStops(); clearQuote();
      stops.lastElementChild.querySelector('select').focus();
    });
    stops.addEventListener('click', function (e) {
      var b = e.target.closest('button'); if (!b) return;
      var li = b.closest('[data-stop]');
      if (b.hasAttribute('data-remove')) li.remove();
      else if (b.hasAttribute('data-up') && li.previousElementSibling) stops.insertBefore(li, li.previousElementSibling);
      else if (b.hasAttribute('data-down') && li.nextElementSibling) stops.insertBefore(li.nextElementSibling, li);
      syncStops(); clearQuote();
    });
    chBox.addEventListener('input', clearQuote);
    chBox.addEventListener('change', function (e) { if (e.target.name) clearQuote(); });
    var value = function (name) { var el = chBox.querySelector('[name="' + name + '"]'); return el ? el.value.trim() : null; };
    var wish = function () {
      var w = { stops: [] };
      stops.querySelectorAll('[data-stop]').forEach(function (li) {
        w.stops.push({ place: li.querySelector('select').value, address: li.querySelector('input').value.trim() });
      });
      var place = chBox.querySelector('[name="dropoff_place"]');
      w.dropoff = place ? { place: place.value || null, address: value('dropoff_address') } : { address: value('dropoff_address') };
      if (chBox.querySelector('[name="hours"]')) w.hours = +value('hours');
      var style = chBox.querySelector('[name="pickup_style"]:checked');
      if (style) { w.pickup_style = style.value; w.terminal = value('terminal') || null; }
      return w;
    };
    var priceBtn = $('#change-price-btn'), out = $('#change-out');
    priceBtn.addEventListener('click', function () {
      var w = wish();
      if (w.stops.some(function (s) { return !s.place || s.address.length < 3; })) {
        out.textContent = 'Choose the area and give the address of each stop, or remove it.'; return;
      }
      priceBtn.disabled = true; out.textContent = 'Working out the new total…';
      api('POST', '/api/trips/' + cfg.token + '/changes/quote', w).then(function (q) {
        quoted = q; out.textContent = '';
        $('#change-summary').textContent = q.summary;
        $('#change-old').textContent = money(q.old_fare_cents);
        $('#change-new').textContent = money(q.new_fare_cents);
        $('#change-diff').textContent = q.delta_cents > 0 ? '+' + money(q.delta_cents)
          : q.delta_cents < 0 ? '−' + money(-q.delta_cents) : 'No charge';
        $('#change-confirm-btn').textContent = q.button;
        $('#change-confirm-btn').disabled = false;
        $('#change-quote').hidden = false;
      }).catch(function (e) { out.textContent = e.message; }).then(function () { priceBtn.disabled = false; });
    });
    $('#change-confirm-btn').addEventListener('click', function () {
      if (quoted) confirmChange(quoted.id, quoted.delta_cents, $('#change-confirm-btn'), out);
    });
    if (location.hash === '#change') chBox.open = true;
    window.addEventListener('hashchange', function () { if (location.hash === '#change') chBox.open = true; });
  }
  var pendingBtn = $('#change-pending-btn');
  if (pendingBtn) pendingBtn.addEventListener('click', function () {
    confirmChange(pendingBtn.getAttribute('data-id'), +pendingBtn.getAttribute('data-delta'), pendingBtn,
      $('#change-pending-out'));
  });
  if (cfg.changeWaiting) {           /* back from paying for a change: the page follows once Stripe has confirmed */
    var tries = 0, wait = setInterval(function () {
      if (++tries > 24) { clearInterval(wait); return; }
      api('GET', '/api/trips/' + cfg.token).then(function (t) {
        if (!t.changes || !t.changes.pending) { clearInterval(wait); location.replace(location.pathname); }
      }).catch(function () {});
    }, 2500);
  }
  /* Celeste Stars: the balance is shown only after the rider opens the link we email to the booking address. */
  var starsBtn = $('#stars-link-btn');
  if (starsBtn) starsBtn.addEventListener('click', function () {
    starsBtn.disabled = true;
    api('POST', '/api/stars/link', { trip_token: cfg.token }).then(function (r) {
      $('#stars-link-out').textContent = r.message;
    }).catch(function (e) { $('#stars-link-out').textContent = e.message; starsBtn.disabled = false; });
  });
  /* "Cancel" links in emails land here: open the box (also when the trip page is already open in this tab). */
  function openCancel() {
    if (location.hash !== '#cancel') return;
    var box = $('#cancel-box');
    if (box) box.open = true;
    var sec = $('#cancel');
    if (sec) sec.scrollIntoView({ block: 'center' });
  }
  openCancel();
  window.addEventListener('hashchange', openCancel);
})();
