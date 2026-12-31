/* The Pricing page's fare map (marketing/fare_map.py builds the section and its data; static/fare-map.css styles it).
   Choose a state (the map zooms to it), where to (Newark, JFK or Midtown) and how many are riding (D.parties: 1–2
   guests or 3–6): every main town shows that party's all-in fare right beside its dot; pointing at a town (or its row
   in the list) draws its route, and a tap opens a card with both parties' fares that pre-fills the reservation
   (site.js) or, where the journey is arranged on request, opens Contact us. The smaller towns are open dots whose fare
   shows on hover; every town is in the list below the map, a column for each party.
   The labels: each sits right beside its own dot, never over another label or dot, and never across a border or a
   coastline (a pixel map of the land, drawn from the same outlines, says what lies under every spot). Where towns
   crowd, a label may sit a little way off over open water or land, joined to its dot by a fine straight line that
   crosses no other label, line or dot; a label with nowhere to go gives way (its town an open dot, its fare on hover or
   a tap). The places are worked out for the state and the map's size, never the destination or the party, so the labels
   hold still as those change. */
(function () {
  var data = document.getElementById('pm-data'), map = document.getElementById('pm-map');
  if (!data || !map || !window.ResizeObserver) return;
  var D = JSON.parse(data.textContent), G = {plane: '<path d="M12 3.2c-.7 0-1.1.8-1.1 1.8v4.6L4.2 13.8v1.7l6.7-1.9v4l-1.9 1.4v1.2L12 19.4l3 .8v-1.2l-1.9-1.4' +
      'v-4l6.7 1.9v-1.7l-6.7-4.2V5c0-1-.4-1.8-1.1-1.8z"/>',
    city: '<path d="M4 20.5h16M6.5 20.5v-9h3.5v9M10 20.5V6h4v14.5M14 20.5v-11h3.5v11M12 6V3"/>'};
  /* past the launch offer's end the regular price shows, even before the next build (as site.js does) */
  var OFFER_OVER = !!D.offerEnds && Date.now() > Date.parse(D.offerEnds);
  var svg = document.getElementById('pm-svg');
  var arcsG = document.getElementById('pm-arcs'), geoL = document.getElementById('pm-geo');
  var destL = document.getElementById('pm-dests'), pinL = document.getElementById('pm-pins');
  var list = document.getElementById('pm-list'), cap = document.getElementById('pm-cap'), pop = document.getElementById('pm-pop');
  var note = document.getElementById('pm-asknote'), shadow = document.getElementById('pm-sh'), leads = document.getElementById('pm-leads');
  function buttons(of) { return Array.prototype.slice.call(document.querySelectorAll(of)); }
  var stBtns = buttons('.pm-states button'), toBtns = buttons('.pm-bar [data-to]'), partyBtns = buttons('.pm-bar [data-party]');
  var TO_NAME = {ewr: 'Newark (EWR)', jfk: 'JFK', manhattan: 'Midtown Manhattan'};
  var S = {st: 'NJ', to: {NJ: D.defaultTo.NJ, NY: D.defaultTo.NY, CT: D.defaultTo.CT}, party: D.parties[0].id, vb: null, anim: 0};
  var NS = 'http://www.w3.org/2000/svg', PHONE = window.matchMedia('(max-width:760px)');
  var CALM = window.matchMedia('(prefers-reduced-motion: reduce)');

  /* ---- the view: the state's frame (a closer one on phones, where given), widened or deepened to the map's shape */
  function frameOf(st) { var s = D.states[st]; return PHONE.matches && s.pframe ? s.pframe : s.frame; }
  function viewAt(f, ar) {                       /* a frame widened or deepened to the shape `ar` (width / height) */
    var far = f[2] / f[3];
    if (ar > far) { var vw = f[3] * ar; return [f[0] - (vw - f[2]) / 2, f[1], vw, f[3]]; }
    var vh = f[2] / ar; return [f[0], f[1] - (vh - f[3]) / 2, f[2], vh];
  }
  function viewFor(st) { return viewAt(frameOf(st), map.clientWidth / map.clientHeight); }
  /* the map takes the state's shape (tall for New Jersey), within what the screen leaves room for */
  function heightFor(st) {
    var f = frameOf(st), w = map.clientWidth, fit = w * f[3] / f[2], ih = window.innerHeight;
    if (PHONE.matches) {
      var room = Math.max(.85 * w, Math.min(1.5 * w, ih - 210));   /* under the choices above it and the Reserve bar */
      return Math.round(Math.min(room, Math.max(.85 * w, fit)));
    }
    var top = Math.max(600, Math.min(820, ih - 90));
    return Math.round(Math.min(top, Math.max(600, fit)));
  }
  function sizeFor(st) {
    if (PHONE.matches) map.style.aspectRatio = 'auto';   /* the height is set here: with a ratio too, the width would follow it */
    map.style.height = heightFor(st) + 'px';
  }
  function reshape(vb, ar) {                     /* the same view, cut to another shape about its centre */
    var cx = vb[0] + vb[2] / 2, cy = vb[1] + vb[3] / 2, w = vb[2], h = vb[3];
    if (w / h > ar) h = w / ar; else w = h * ar;
    return [cx - w / 2, cy - h / 2, w, h];
  }
  function px(vb, x, y) { return [(x - vb[0]) / vb[2] * map.clientWidth, (y - vb[1]) / vb[3] * map.clientHeight]; }
  function setView(vb) {
    S.vb = vb;
    svg.setAttribute('viewBox', vb.join(' '));
    var unit = map.clientWidth / vb[2];
    shadow.setAttribute('stdDeviation', (7 / unit).toFixed(2));
    shadow.setAttribute('dy', (3 / unit).toFixed(2));
    arcsG.querySelectorAll('.arc').forEach(function (a) { a.setAttribute('stroke-width', (1.1 / unit).toFixed(3)); });
    place();
  }
  var ARROW = {'-1,0': '←', '1,0': '→', '0,-1': '↑', '0,1': '↓', '-1,1': '↙', '1,1': '↘', '-1,-1': '↖', '1,-1': '↗'};
  function place() {
    var vb = S.vb, W = map.clientWidth, H = map.clientHeight, on = S.to[S.st];
    [geoL, pinL].forEach(function (layer) {
      layer.querySelectorAll('[data-x]').forEach(function (el) {
        var p = px(vb, +el.dataset.x, +el.dataset.y); el.style.left = p[0] + 'px'; el.style.top = p[1] + 'px';
      });
    });
    /* a destination beyond the view waits at its edge, an arrow pointing the way, while it is the one chosen */
    destL.querySelectorAll('.dest').forEach(function (el) {
      var p = px(vb, +el.dataset.x, +el.dataset.y), m = PHONE.matches ? 20 : 24, inside = p[0] > 0 && p[0] < W && p[1] > 0 && p[1] < H;
      var x = Math.min(Math.max(p[0], m), W - m), y = Math.min(Math.max(p[1], m), H - m), chosen = el.dataset.to === on;
      el.hidden = !inside && !chosen;
      el.classList.toggle('edge', !inside && chosen);
      el.dataset.off = inside ? '' : '1';
      el.querySelector('.dl').dataset.arrow = ARROW[Math.sign(Math.round(p[0] - x)) + ',' + Math.sign(Math.round(p[1] - y))] || '';
      el.style.left = x + 'px'; el.style.top = y + 'px';
    });
  }

  /* ---- what lies under each pixel of the map: 2 the chosen state, 1 another state, 0 water. Kept as running sums,
     so what lies under any box is known at once */
  var M = {key: ''};
  function mask() {
    var W = map.clientWidth, H = map.clientHeight, vb = S.vb, key = [S.st, W, H].concat(vb).join(' ');
    if (M.key === key) return M;
    M = {key: key, W: W, H: H, ok: false};
    var cv = document.createElement('canvas'), ctx = cv.getContext && cv.getContext('2d', {willReadFrequently: true});
    if (!ctx || !window.Path2D || !W || !H) return M;
    cv.width = W; cv.height = H;
    ctx.setTransform(W / vb[2], 0, 0, H / vb[3], -vb[0] * W / vb[2], -vb[1] * H / vb[3]);
    var lands = Array.prototype.slice.call(svg.querySelectorAll('.land'));
    lands.sort(function (a, b) { return (a.dataset.st === S.st) - (b.dataset.st === S.st); });   /* the chosen state on top */
    lands.forEach(function (p) { ctx.fillStyle = p.dataset.st === S.st ? '#f00' : '#0f0'; ctx.fill(new Path2D(p.getAttribute('d'))); });
    var pix = ctx.getImageData(0, 0, W, H).data, W1 = W + 1, s1 = new Int32Array(W1 * (H + 1)), s2 = new Int32Array(W1 * (H + 1));
    for (var y = 0; y < H; y++) {
      var r1 = 0, r2 = 0, up = y * W1, row = up + W1;
      for (var x = 0; x < W; x++) {
        var o = (y * W + x) * 4;
        if (pix[o + 3] > 127) { if (pix[o] > pix[o + 1]) r2++; else r1++; }
        s1[row + x + 1] = s1[up + x + 1] + r1; s2[row + x + 1] = s2[up + x + 1] + r2;
      }
    }
    M.s1 = s1; M.s2 = s2; M.ok = true;
    return M;
  }
  /* what a box lies on, with a margin around it: 2, 1 or 0 as above, 3 across a border or a coastline, -1 unknown */
  function under(r, pad) {
    var m = mask(); if (!m.ok) return -1;
    var W1 = m.W + 1, x0 = Math.max(0, Math.floor(r[0] - pad)), y0 = Math.max(0, Math.floor(r[1] - pad)),
        x1 = Math.min(m.W, Math.ceil(r[2] + pad)), y1 = Math.min(m.H, Math.ceil(r[3] + pad));
    if (x1 <= x0 || y1 <= y0) return -1;
    function n(s) { return s[y1 * W1 + x1] - s[y0 * W1 + x1] - s[y1 * W1 + x0] + s[y0 * W1 + x0]; }
    var c2 = n(m.s2), c1 = n(m.s1), c0 = (x1 - x0) * (y1 - y0) - c1 - c2;
    return (c0 > 2) + (c1 > 2) + (c2 > 2) > 1 ? 3 : c2 > 2 ? 2 : c1 > 2 ? 1 : 0;
  }

  /* ---- where a label may go: beside its dot on a side or a corner, at a near or a farther gap, slid a little along
     its side; the dot always stays within the label's span, so the label reads as that dot's */
  function rel(el) {                              /* an element's box in map pixels */
    var a = el.getBoundingClientRect(), m = map.getBoundingClientRect();
    return [a.left - m.left, a.top - m.top, a.right - m.left, a.bottom - m.top];
  }
  function touch(a, b, pad) { return a[0] < b[2] + pad && a[2] > b[0] - pad && a[1] < b[3] + pad && a[3] > b[1] - pad; }
  function hits(r, boxes, pad) {
    for (var i = 0; i < boxes.length; i++) if (touch(r, boxes[i], pad)) return true;
    return false;
  }
  var SIDES = {r: 1, l: 1.2, t: 1.7, b: 1.7, tr: 2.4, br: 2.4, tl: 2.6, bl: 2.6};   /* beside the dot reads best */
  var ALIGN = {r: 'flex-start', tr: 'flex-start', br: 'flex-start', l: 'flex-end', tl: 'flex-end', bl: 'flex-end'};
  var STACK = {t: 'flex-end', tl: 'flex-end', tr: 'flex-end', b: 'flex-start', bl: 'flex-start', br: 'flex-start'};
  function boxAt(sd, x, y, w, h, g, k) {
    var c = g * .75;
    switch (sd) {
      case 'r': return [x + g, y - h / 2 + k, x + g + w, y + h / 2 + k];
      case 'l': return [x - g - w, y - h / 2 + k, x - g, y + h / 2 + k];
      case 't': return [x - w / 2 + k, y - g - h, x + w / 2 + k, y - g];
      case 'b': return [x - w / 2 + k, y + g, x + w / 2 + k, y + g + h];
      case 'tr': return [x + c, y - c - h, x + c + w, y - c];
      case 'br': return [x + c, y + c, x + c + w, y + c + h];
      case 'tl': return [x - c - w, y - c - h, x - c, y - c];
      default: return [x - c - w, y + c, x - c, y + c + h];
    }
  }
  function spots(x, y, w, h, pref, gaps) {
    var out = [];
    Object.keys(SIDES).forEach(function (sd) {
      var side = sd === 'r' || sd === 'l', ks = side ? [0, -5, 5, -9, 9].filter(function (k) { return Math.abs(k) <= h / 2 - 4; }) :
        sd === 't' || sd === 'b' ? [0, -.28 * w, .28 * w] : [0];
      gaps.forEach(function (g, gi) {
        ks.forEach(function (k) {
          out.push({b: boxAt(sd, x, y, w, h, g, k), sd: sd,
            cost: (sd === pref ? 0 : SIDES[sd]) + [0, 1.1, 2.6][gi] + Math.abs(k) / (side ? 11 : w)});
        });
      });
    });
    return out;
  }
  function seeded(s) { return function () { s = s * 16807 % 2147483647; return (s - 1) / 2147483646; }; }
  /* every label's place at once: each takes its best free spot, the most hemmed-in first, and a label may move a
     neighbour to make room; a few orders are tried and the map that reads best is kept (the same one every time) */
  function gapTo(x, y, r) { return Math.hypot(Math.max(r[0] - x, 0, x - r[2]), Math.max(r[1] - y, 0, y - r[3])); }
  function cut(s, b, pad) {                       /* does the segment pass through the box? (Liang-Barsky) */
    var dx = s[2] - s[0], dy = s[3] - s[1], t0 = 0, t1 = 1,
        P = [-dx, dx, -dy, dy], Q = [s[0] - b[0] + pad, b[2] + pad - s[0], s[1] - b[1] + pad, b[3] + pad - s[1]];
    for (var k = 0; k < 4; k++) {
      if (P[k] === 0) { if (Q[k] < 0) return false; continue; }
      var t = Q[k] / P[k];
      if (P[k] < 0) { if (t > t1) return false; if (t > t0) t0 = t; } else { if (t < t0) return false; if (t < t1) t1 = t; }
    }
    return true;
  }
  function cross(a, b) {                          /* do two segments cross? */
    function o(p, q, r) { return Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])); }
    return o([a[0], a[1]], [a[2], a[3]], [b[0], b[1]]) !== o([a[0], a[1]], [a[2], a[3]], [b[2], b[3]]) &&
           o([b[0], b[1]], [b[2], b[3]], [a[0], a[1]]) !== o([b[0], b[1]], [b[2], b[3]], [a[2], a[3]]);
  }
  /* where towns crowd: a spot a little way off, the label's near edge facing the dot along a fine straight line */
  function callouts(x, y, w, h, lens) {
    var out = [];
    lens.forEach(function (L, li) {
      for (var a = 0; a < 360; a += 30) {
        var ux = Math.cos(a * Math.PI / 180), uy = -Math.sin(a * Math.PI / 180), ex = x + ux * L, ey = y + uy * L, bx, by, sd;
        if (Math.abs(ux) > .8) { bx = ux > 0 ? ex : ex - w; by = ey - h / 2; sd = ux > 0 ? 'r' : 'l'; }
        else { bx = ex - w / 2; by = uy > 0 ? ey : ey - h; sd = uy > 0 ? 'b' : 't'; }
        var b = [bx, by, bx + w, by + h], e = [Math.min(Math.max(x, b[0]), b[2]), Math.min(Math.max(y, b[1]), b[3])];
        out.push({b: b, sd: sd, ln: [x, y, e[0], e[1]], d: 9, cost: 8 + li * .8 + (a % 90 ? .3 : 0)});
      }
    });
    return out;
  }
  function solve(items, pad) {
    var n = items.length, at = [], all = [];
    items.forEach(function (it, k) { at[k] = all.length; it.cands.forEach(function (c) { all.push({c: c, it: it}); }); });
    var N = all.length, clashes = new Uint8Array(N * N);
    /* two labels clash where they touch, where one sits nearer the other's dot than that dot's own label does, or where
       a line crosses the other label or its line */
    for (var a = 0; a < N; a++) for (var b = a + 1; b < N; b++) {
      var A = all[a], B = all[b];
      if (A.it === B.it) continue;
      if (touch(A.c.b, B.c.b, pad) || gapTo(A.it.x, A.it.y, B.c.b) < A.c.d + 3 || gapTo(B.it.x, B.it.y, A.c.b) < B.c.d + 3 ||
          (A.c.ln && cut(A.c.ln, B.c.b, 2)) || (B.c.ln && cut(B.c.ln, A.c.b, 2)) || (A.c.ln && B.c.ln && cross(A.c.ln, B.c.ln))) {
        clashes[a * N + b] = clashes[b * N + a] = 1;
      }
    }
    function cost(k, c) { return c < 0 ? items[k].need : items[k].cands[c].cost; }
    function clash(k, c, pick) {                  /* the labels already placed that this spot would touch */
      var out = [], g = (at[k] + c) * N;
      for (var j = 0; j < n; j++) if (j !== k && pick[j] >= 0 && clashes[g + at[j] + pick[j]]) out.push(j);
      return out;
    }
    var rand = seeded(20261216), best = null;
    for (var run = 0; run < 12; run++) {
      var key = items.map(function (it) { return it.cands.length - it.need / 10 + (run ? rand() * 8 : 0); });
      var order = items.map(function (it, k) { return k; }).sort(function (x, y) { return key[x] - key[y]; });
      var pick = items.map(function () { return -1; });
      order.forEach(function (k) {
        for (var c = 0; c < items[k].cands.length; c++) if (!clash(k, c, pick).length) { pick[k] = c; return; }
      });
      for (var pass = 0, moved = true; pass < 6 && moved; pass++) {
        moved = false;
        for (var k = 0; k < n; k++) {
          var now = cost(k, pick[k]);
          for (var c = 0; c < items[k].cands.length && items[k].cands[c].cost < now - 1e-9; c++) {
            var cl = clash(k, c, pick);
            if (!cl.length) { pick[k] = c; moved = true; break; }
            if (cl.length > 1) continue;
            var j = cl[0], was = pick[j], mine = pick[k], room = now + cost(j, was) - items[k].cands[c].cost, to = -1;
            pick[k] = c; pick[j] = -1;
            for (var d = 0; d < items[j].cands.length && items[j].cands[d].cost < room - 1e-9; d++) {
              if (d !== was && !clash(j, d, pick).length) { to = d; break; }
            }
            if (to >= 0 || items[j].need < room - 1e-9) { pick[j] = to; moved = true; break; }
            pick[k] = mine; pick[j] = was;
          }
        }
      }
      var sc = 0; for (var q = 0; q < n; q++) sc += cost(q, pick[q]);
      if (!best || sc < best.sc - 1e-9) best = {sc: sc, pick: pick};
    }
    return best ? best.pick : [];
  }

  /* a destination's name as it shows when chosen, and a town's label at its widest: every fare it can show, "On
     request" included, but not a destination every town of the state is arranged on request to (no fare shows then) */
  function onSize(el) {
    var c = el.cloneNode(true), dl = c.querySelector('.dl');
    c.hidden = false; c.className = 'dest on' + (el.dataset.off ? ' edge' : ''); c.style.visibility = 'hidden';
    dl.className = 'dl'; dl.style.transform = '';
    destL.appendChild(c); var s = [dl.offsetWidth, dl.offsetHeight]; destL.removeChild(c);
    return s;
  }
  function sizeOf(el, t, skip) {
    var tag = el.querySelector('.tag'), pr = el.querySelector('.pr'), keep = pr.textContent, ask = el.classList.contains('ask'), w = 0, h = 0;
    tag.style.minWidth = ''; tag.style.height = '';
    Object.keys(t.fares).forEach(function (to) {
      if (skip[to]) return;
      D.parties.forEach(function (p) {
        pr.textContent = priceText(fareOf(t, to, p.id)); el.classList.toggle('ask', !t.fares[to]);
        w = Math.max(w, tag.offsetWidth); h = Math.max(h, tag.offsetHeight);
      });
    });
    pr.textContent = keep; el.classList.toggle('ask', ask);
    return w ? [w, h] : [tag.offsetWidth, tag.offsetHeight];
  }

  function layout() {
    var W = map.clientWidth, H = map.clientHeight, m = 4, ph = PHONE.matches, st = S.st;
    var towns = townsOf(st), pins = Array.prototype.slice.call(pinL.querySelectorAll('.pin'));
    var asking = map.classList.contains('all-ask'); map.classList.remove('all-ask');   /* measured with the fares shown */
    var dots = [], marks = [], taken = [];
    pins.forEach(function (el, i) {
      if (!el.offsetParent) return;
      var x = parseFloat(el.style.left), y = parseFloat(el.style.top); dots[i] = [x - 6, y - 6, x + 6, y + 6];
    });
    var allDots = dots.filter(Boolean);
    /* the destinations: every mark at its chosen size, every name where it sits when chosen, so the towns' labels hold
       still whichever is chosen; the state's first destination takes its best place first, and one beyond the view
       (named at the map's edge only while chosen) its place last, clear of the other names */
    var q = ph ? 15 : 17, first = D.defaultTo[st], dpos = D.states[st].dpos || {};
    var dests = Array.prototype.slice.call(destL.querySelectorAll('.dest'));
    dests.sort(function (a, b) {
      return (!!a.dataset.off - !!b.dataset.off) || (b.dataset.to === first) - (a.dataset.to === first);
    });
    dests.forEach(function (el) { var x = parseFloat(el.style.left), y = parseFloat(el.style.top); marks.push([x - q, y - q, x + q, y + q]); });
    var named = dests.map(function (el, n) {
      var x = parseFloat(el.style.left), y = parseFloat(el.style.top), sz = onSize(el), best = null;
      var near = marks.filter(function (mk, j) { return j !== n; }), names = taken.slice();
      spots(x, y, sz[0], sz[1], dpos[el.dataset.to] || 'r', [q + 7, q + 12]).forEach(function (c) {
        var b = c.b; if (b[0] < m || b[1] < m || b[2] > W - m || b[3] > H - m) return;
        /* best over water or a neighbour, leaving the state's own land to its towns */
        var u = under(b, 2), cost = c.cost + (u === 3 ? 30 : u === 2 ? 1 : u === 1 ? .3 : 0) + (hits(b, allDots, 2) ? 60 : 0) +
          (hits(b, near, 3) ? 60 : 0) + (hits(b, names, 4) ? 60 : 0);
        if (!best || cost < best.cost) best = {b: b, sd: c.sd, cost: cost};
      });
      if (best && !el.dataset.off) taken.push(best.b);
      return {el: el, x: x, y: y, spot: best};
    });
    named.forEach(function (d) { if (d.spot && d.el.dataset.off) taken.push(d.spot.b); });
    /* the towns: each spot beside its dot that lies clear of the other dots, the destinations and every border */
    var skip = {}, gaps = ph ? [7, 11, 16] : [8, 13, 19], items = [];
    Object.keys(D.dest).forEach(function (to) { skip[to] = towns.every(function (t) { return !t.fares[to]; }); });
    pins.forEach(function (el, i) {
      if (!el.offsetParent) return;
      var t = towns[i], sz = sizeOf(el, t, skip), x = parseFloat(el.style.left), y = parseFloat(el.style.top);
      var others = allDots.filter(function (d) { return d !== dots[i]; }), cands = [], clear = null;
      spots(x, y, sz[0], sz[1], t.pos, gaps).forEach(function (c) {
        var b = c.b; if (b[0] < m || b[1] < m || b[2] > W - m || b[3] > H - m) return;
        var u = under(b, 3); if (u === 3) return;
        if (!clear || c.cost < clear.cost) clear = c;
        if (hits(b, others, 1) || hits(b, marks, 3) || hits(b, taken, 4)) return;
        /* a label reads as its own town's: no other dot lies as near it */
        var d = gapTo(x, y, b);
        if (others.some(function (o) { return gapTo((o[0] + o[2]) / 2, (o[1] + o[3]) / 2, b) < d + 3; })) return;
        cands.push({b: b, sd: c.sd, d: d, cost: c.cost + (u === 0 ? .3 : u === 1 ? 1.4 : 0)});
      });
      if (!t.minor) callouts(x, y, sz[0], sz[1], ph ? [18, 26] : [24, 34, 46]).forEach(function (c) {
        var b = c.b, ln = c.ln; if (b[0] < m || b[1] < m || b[2] > W - m || b[3] > H - m) return;
        var u = under(b, 3); if (u === 3) return;
        if (hits(b, marks, 3) || hits(b, taken, 4)) return;
        /* no other dot near the label: the farther off it sits, the clearer of other dots it must be, so it never reads
           as a neighbour's */
        var far = Math.max(16, .75 * Math.hypot(ln[2] - ln[0], ln[3] - ln[1]));
        if (others.some(function (o) { return gapTo((o[0] + o[2]) / 2, (o[1] + o[3]) / 2, b) < far; })) return;
        if (others.some(function (o) { return cut(ln, o, 2); }) || marks.some(function (o) { return cut(ln, o, 2); }) ||
            taken.some(function (o) { return cut(ln, o, 2); })) return;
        c.cost += u === 0 ? .3 : u === 1 ? 1.4 : 0;
        cands.push(c);
      });
      cands.sort(function (a, b) { return a.cost - b.cost; });
      items.push({i: i, x: x, y: y, w: sz[0], h: sz[1], minor: !!t.minor, need: t.key ? 100 : 40, cands: cands,
        shown: null, spare: cands[0] || clear || {b: boxAt('r', x, y, sz[0], sz[1], gaps[0], 0), sd: 'r'}});
    });
    var main = items.filter(function (it) { return !it.minor; }), pick = solve(main, 4);
    main.forEach(function (it, k) { if (pick[k] >= 0) { it.shown = it.cands[pick[k]]; taken.push(it.shown.b); } });
    leads.setAttribute('width', W); leads.setAttribute('height', H); leads.innerHTML = '';
    main.forEach(function (it) {                    /* a label set off from its dot: the line from the dot's edge */
      var ln = it.shown && it.shown.ln; if (!ln) return;
      var dx = ln[2] - ln[0], dy = ln[3] - ln[1], L = Math.hypot(dx, dy), e = document.createElementNS(NS, 'line');
      e.setAttribute('x1', (ln[0] + dx / L * 5.5).toFixed(1)); e.setAttribute('y1', (ln[1] + dy / L * 5.5).toFixed(1));
      e.setAttribute('x2', (ln[2] - dx / L * 2).toFixed(1)); e.setAttribute('y2', (ln[3] - dy / L * 2).toFixed(1));
      e.dataset.i = it.i; leads.appendChild(e);
    });
    items.forEach(function (it) {                  /* a smaller town's label, and one that gave way, show on hover */
      var tag = pins[it.i].querySelector('.tag'), sp = it.shown || it.spare;
      tag.classList.toggle('off', !it.shown && !it.minor);
      pins[it.i].classList.toggle('quiet', !it.shown && !it.minor);
      tag.style.minWidth = it.w + 'px'; tag.style.height = it.h + 'px';
      tag.style.transform = 'translate(' + (sp.b[0] - it.x) + 'px,' + (sp.b[1] - it.y) + 'px)';
      tag.style.alignItems = ALIGN[sp.sd] || 'center'; tag.style.justifyContent = STACK[sp.sd] || 'center';
    });
    /* the destinations' names in their places: the chosen one full size, the others quieter, closer to their marks; a
       quiet name that would cross a coastline or a border, or touch a label, waits for a hover */
    var labelled = main.filter(function (it) { return it.shown; }).map(function (it) { return it.shown.b; });
    var lit = named.filter(function (d) { return d.spot && !d.el.hidden && d.el.classList.contains('on'); })
      .map(function (d) { return d.spot.b; });                                  /* the chosen destination's name */
    /* the marks as drawn: the chosen one at its full size (it may still be growing), the others as they are */
    var sqs = named.map(function (d, n) {
      return d.el.hidden ? null : d.el.classList.contains('on') ? marks[n] : rel(d.el.querySelector('.sq'));
    });
    named.forEach(function (d, n) {
      var dl = d.el.querySelector('.dl');
      dl.classList.toggle('off', !d.spot);
      if (d.el.hidden || !d.spot) return;
      var w = dl.offsetWidth, h = dl.offsetHeight, b = d.spot.b, sd = d.spot.sd, k = d.el.classList.contains('on') ? 0 : q - 7;
      var left = /r/.test(sd) ? b[0] : /l/.test(sd) ? b[2] - w : (b[0] + b[2] - w) / 2;
      var top = /t/.test(sd) ? b[3] - h : /b/.test(sd) ? b[1] : (b[1] + b[3] - h) / 2;
      var dx = /r/.test(sd) ? -1 : /l/.test(sd) ? 1 : 0, dy = /t/.test(sd) ? 1 : /b/.test(sd) ? -1 : 0, f = dx && dy ? .75 : 1;
      dl.style.transform = 'translate(' + (left + dx * k * f - d.x) + 'px,' + (top + dy * k * f - d.y) + 'px)';
      dl.style.textAlign = /r/.test(sd) ? 'left' : /l/.test(sd) ? 'right' : 'center';
      if (!d.el.classList.contains('on')) {
        var r = rel(dl);
        var others = sqs.filter(function (sq, j) { return sq && j !== n; });
        dl.classList.toggle('off', under(r, 1) === 3 || hits(r, labelled, 3) || hits(r, allDots, 1) || hits(r, lit, 3) ||
          hits(r, others, 1));
      }
    });
    /* place names last, where nothing else is: a sea's on water, a neighbour's on the neighbour, the state's on it */
    var busy = marks.concat(taken);
    geoL.querySelectorAll('.geo').forEach(function (g) {
      g.classList.remove('off');
      var r = rel(g), u = under(r, 3), want = g.classList.contains('g-water') ? 0 : g.classList.contains('g-state') ? 2 : 1;
      /* well clear of every dot, so a place name never reads as a town's label */
      g.classList.toggle('off', hits(r, busy, 6) || hits(r, allDots, ph ? 16 : 22) || r[0] < m || r[1] < m || r[2] > W - m ||
        r[3] > H - m || (u >= 0 && u !== want));
    });
    map.classList.toggle('all-ask', asking);
  }

  /* ---- builders */
  function build() {
    Object.keys(D.dest).forEach(function (k) {
      var d = D.dest[k], b = document.createElement('button');
      b.className = 'dest'; b.dataset.to = k; b.dataset.x = d.x; b.dataset.y = d.y;
      b.setAttribute('aria-label', 'Show fares to ' + TO_NAME[k]);
      b.innerHTML = '<i class="sq"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" ' +
        'stroke-linecap="round" stroke-linejoin="round">' + G[d.glyph] + '</svg></i><span class="dl">' + d.label +
        (d.sub !== d.label ? '<small>' + d.sub + '</small>' : '') + '</span>';
      b.addEventListener('click', function (e) { e.stopPropagation(); chooseTo(k); });
      destL.appendChild(b);
    });
  }
  function townsOf(st) { return D.states[st].pins; }
  function money(n) { return '$' + n.toLocaleString('en-US'); }
  /* a town's fare to a destination for a party (the chosen one unless named): [regular, today] in dollars, or null where
     the journey isn't booked online (arranged on request) */
  function fareOf(t, to, party) { return t.fares[to] && t.fares[to][party || S.party]; }
  function today(f) { return OFFER_OVER ? f[0] : f[1]; }
  function priceText(f) { return f ? money(today(f)) : 'On request'; }
  function struck(f) { return f && today(f) !== f[0] ? '<s>' + money(f[0]) + '</s>' : ''; }

  /* the chosen state, lifted: its fill and outline fade across (static/fare-map.css); its shadow is a copy laid under
     it, hidden while the map moves (a blur redrawn every frame is what made the move stutter) */
  var lift = document.createElementNS(NS, 'path');
  lift.setAttribute('class', 'lift');
  function liftState(st) {
    svg.querySelectorAll('.land.st').forEach(function (p) {
      var on = p.dataset.st === st; p.classList.toggle('on', on);
      if (on) { p.parentNode.appendChild(p); lift.setAttribute('d', p.getAttribute('d')); p.parentNode.insertBefore(lift, p); }
    });
    svg.querySelectorAll('.mesh').forEach(function (p) { p.classList.toggle('on', p.dataset.st === st); });
  }
  function drawState(st) { liftState(st); drawPlaces(st); }
  function drawPlaces(st) {                       /* the state's place names and town pins, hidden until shown */
    geoL.innerHTML = '';
    D.states[st].labels.forEach(function (l) {
      var el = document.createElement('span'); el.className = 'geo g-' + l.kind; el.textContent = l.text;
      el.dataset.x = l.x; el.dataset.y = l.y; geoL.appendChild(el);
    });
    pinL.innerHTML = '';
    townsOf(st).forEach(function (t, i) {
      var b = document.createElement('button');
      b.className = 'pin out' + (t.minor ? ' minor' : '') + (t.desk ? ' desk' : ''); b.dataset.i = i; b.dataset.x = t.x; b.dataset.y = t.y;
      b.innerHTML = '<i class="dot"></i><span class="tag"><span class="nm">' + t.name + '</span><b class="pr"></b></span>';
      b.addEventListener('mouseenter', function () { hi(i, true); });
      b.addEventListener('mouseleave', function () { hi(i, false); });
      b.addEventListener('click', function (e) { e.stopPropagation(); openPop(i); });
      pinL.appendChild(b);
    });
  }

  function fares(animate) {
    var st = S.st, to = S.to[st], towns = townsOf(st);
    /* where every town of the state is arranged on request (Newark, while the licences leave it off), the map shows the
       towns by name and says so once, above it */
    var none = towns.every(function (t) { return !t.fares[to]; });
    map.classList.toggle('all-ask', none);
    if (note) {
      note.hidden = !none;
      note.textContent = none ? 'We arrange journeys from ' + D.names[st] + ' to ' + D.dest[to].label +
        ' personally: tap a town and we will confirm its price.' : '';
    }
    setPicked(toBtns, 'to', to); setPicked(partyBtns, 'party', S.party);
    destL.querySelectorAll('.dest').forEach(function (el) { el.classList.toggle('on', el.dataset.to === to); });
    pinL.querySelectorAll('.pin').forEach(function (el) {
      var t = towns[+el.dataset.i], pr = el.querySelector('.pr'), text = priceText(fareOf(t, to)), was = pr.textContent;
      pr.textContent = text; el.classList.toggle('ask', !t.fares[to]);
      el.setAttribute('aria-label', t.name + ' to ' + TO_NAME[to] + ', ' + text);
      if (animate && text !== was) { pr.classList.remove('tick'); void pr.offsetWidth; pr.style.animationDelay = (+el.dataset.i * 18) + 'ms'; pr.classList.add('tick');
        pr.addEventListener('animationend', function () { pr.classList.remove('tick'); }, {once: true}); }   /* never replays when a pin reappears */
    });
    cap.textContent = 'From ' + D.names[st] + ' to ' + TO_NAME[to];
    drawList(towns, to);
    place();
    layout();
    drawArcs();
  }

  /* every town, A to Z, a column for each party, the chosen one's in ink: two tables, side by side where there is room
     and read as one on a phone. The whole row opens the town's card; its button is what the keyboard reaches. */
  function drawList(towns, to) {
    var order = towns.map(function (t, i) { return i; }).sort(function (a, b) { return towns[a].name < towns[b].name ? -1 : 1; });
    var half = Math.ceil(order.length / 2);
    function cls(p) { return p.id === S.party ? ' class="on"' : ''; }
    var head = '<colgroup><col class="town">' + '<col>'.repeat(D.parties.length) + '</colgroup><thead><tr><th scope="col">Town</th>' + D.parties.map(function (p) {
      return '<th scope="col"' + cls(p) + '>' + p.guests + '</th>'; }).join('') + '</tr></thead>';
    function row(i) {
      var t = towns[i];
      return '<tr data-i="' + i + '"><th scope="row"><button type="button">' + t.name + '</button></th>' + (t.fares[to] ?
        D.parties.map(function (p) {
          var f = fareOf(t, to, p.id); return '<td' + cls(p) + '><span>' + struck(f) + '<b>' + priceText(f) + '</b></span></td>'; }).join('') :
        '<td class="ask" colspan="' + D.parties.length + '">' + priceText(null) + '</td>') + '</tr>';
    }
    list.innerHTML = [order.slice(0, half), order.slice(half)].map(function (part) {
      return '<table aria-labelledby="pm-cap">' + head + '<tbody>' + part.map(row).join('') + '</tbody></table>'; }).join('');
    list.querySelectorAll('tr[data-i]').forEach(function (r) {
      var i = +r.dataset.i;
      r.addEventListener('mouseenter', function () { hi(i, true); });
      r.addEventListener('mouseleave', function () { hi(i, false); });
      r.addEventListener('click', function (e) { e.stopPropagation(); openPop(i); });
    });
  }

  /* each town's route to where it is going, a fine arc: hidden until the town is pointed at or opened */
  function drawArcs() {
    var d = D.dest[S.to[S.st]], unit = map.clientWidth / S.vb[2];
    arcsG.innerHTML = '';
    townsOf(S.st).forEach(function (t, i) {
      var dx = d.x - t.x, dy = d.y - t.y, len = Math.hypot(dx, dy), bend = 0.16 * len;
      var nx = -dy / len, ny = dx / len; if (ny > 0) { nx = -nx; ny = -ny; }      /* always bow upward */
      var cx = (t.x + d.x) / 2 + nx * bend, cy = (t.y + d.y) / 2 + ny * bend;
      var p = document.createElementNS(NS, 'path');
      p.setAttribute('class', 'arc'); p.dataset.i = i;
      p.setAttribute('d', 'M' + t.x + ',' + t.y + 'Q' + cx.toFixed(1) + ',' + cy.toFixed(1) + ' ' + d.x + ',' + d.y);
      p.setAttribute('stroke-width', (1.1 / unit).toFixed(3));
      arcsG.appendChild(p);
    });
  }
  function drawIn(arc) {                          /* the route draws from the town to the destination */
    var L = arc.getTotalLength();
    arc.style.transition = 'none'; arc.style.strokeDasharray = L; arc.style.strokeDashoffset = L;
    arc.getBoundingClientRect();
    arc.style.transition = 'stroke-dashoffset .7s cubic-bezier(.3,.7,.2,1), stroke-opacity .3s'; arc.style.strokeDashoffset = 0;
  }

  function hi(i, on) {
    var pin = pinL.querySelector('.pin[data-i="' + i + '"]'), arc = arcsG.querySelector('.arc[data-i="' + i + '"]');
    var row = list.querySelector('tr[data-i="' + i + '"]');
    [pin, row].forEach(function (el) { if (el) el.classList.toggle('hi', on); });
    if (arc) {
      var shown = arc.classList.contains('hi') || arc.classList.contains('keep');
      arc.classList.toggle('hi', on);
      if (on) { arcsG.appendChild(arc); if (!shown) drawIn(arc); }
    }
  }

  /* the card: both parties' fares, the chosen one marked; choosing the other changes the whole page's choice */
  function cardFares(t, to) {
    var many = D.parties.length > 1;
    return '<div class="who"' + (many ? ' role="radiogroup" aria-label="Guests"' : '') + '>' + D.parties.map(function (p) {
      var f = fareOf(t, to, p.id), tag = many ? 'button type="button" role="radio"' : 'p';
      return '<' + tag + ' data-party="' + p.id + '"><span>' + p.guests + '</span>' + struck(f) + '<b>' + money(today(f)) +
        '</b></' + (many ? 'button' : 'p') + '>'; }).join('') + '</div>';
  }
  function markCard() {
    var go = pop.querySelector('a[data-journey]'); if (!go) return;
    setPicked(Array.prototype.slice.call(pop.querySelectorAll('[role=radio]')), 'party', S.party);
    go.dataset.guests = D.parties.filter(function (p) { return p.id === S.party; })[0].range.join('-');
  }
  function openPop(i) {
    var t = townsOf(S.st)[i], to = S.to[S.st];
    var pin = pinL.querySelector('.pin[data-i="' + i + '"]'), x = parseFloat(pin.style.left), y = parseFloat(pin.style.top);
    var W = map.clientWidth, H = map.clientHeight;
    pop.innerHTML = '<button class="x" aria-label="Close"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" ' +
      'stroke="currentColor" stroke-width="1.75" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button>' +
      '<p class="route">' + t.name + ' → ' + D.dest[to].label + '</p>' + (t.fares[to] ?
        cardFares(t, to) + '<p class="inc">All-in: tolls and gratuity included.</p>' +
        '<a class="go" href="#reserve" data-journey data-from="' + t.from + '" data-to="' + to + '" data-town="' + t.name +
          '" data-state="' + S.st + '">Reserve this ride</a>' :
        '<p class="fare">On request</p><p class="inc">We arrange this journey personally. Tell us when you travel ' +
        'and we will confirm a price.</p><a class="go" href="#contact">Ask us about it</a>');
    markCard();
    closePop(); pop.hidden = false; pin.classList.add('open');
    var arc = arcsG.querySelector('.arc[data-i="' + i + '"]');
    if (arc) { if (!arc.classList.contains('hi')) drawIn(arc); arc.classList.add('keep'); arcsG.appendChild(arc); }
    var w = pop.offsetWidth, h = pop.offsetHeight;
    var left = Math.min(Math.max(x - w / 2, 12), W - w - 12), top = y - h - 18;
    if (top < 12) top = y + 18;
    pop.style.left = left + 'px'; pop.style.top = Math.max(12, Math.min(top, H - h - 12)) + 'px';
  }
  function closePop() {
    pop.hidden = true;
    pinL.querySelectorAll('.pin.open').forEach(function (p) { p.classList.remove('open'); });
    arcsG.querySelectorAll('.arc.keep').forEach(function (a) { a.classList.remove('keep'); });
  }
  pop.addEventListener('click', function (e) {     /* inside the card: its links go on to the page (site.js) */
    var party = e.target.closest('[role=radio]');
    if (e.target.closest('a')) return;
    e.stopPropagation();
    if (e.target.closest('.x')) closePop();
    else if (party) { S.party = party.dataset.party; fares(true); markCard(); }
  });
  document.addEventListener('click', closePop);
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !pop.hidden) closePop(); });

  /* ---- choosing */
  function chooseTo(to) { closePop(); S.to[S.st] = to; fares(true); }
  function chooseParty(party) { closePop(); S.party = party; fares(true); }
  /* one of a row of choices: checked (or, for the states, selected), and the one Tab stops at */
  function setPicked(buttons, key, value) {
    buttons.forEach(function (b) {
      var on = b.dataset[key] === value;
      b.setAttribute(b.getAttribute('role') === 'tab' ? 'aria-selected' : 'aria-checked', on); b.tabIndex = on ? 0 : -1;
    });
  }
  document.querySelectorAll('.pm [role=radiogroup],.pm-states,#pm-pop').forEach(function (row) {   /* the arrows move along it */
    row.addEventListener('keydown', function (e) {
      var step = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[e.key];
      var all = Array.prototype.slice.call(row.querySelectorAll('[role=radio],[role=tab]')), at = all.indexOf(e.target);
      if (!step || at < 0) return;
      e.preventDefault(); var next = all[(at + step + all.length) % all.length]; next.focus(); next.click();
    });
  });
  /* Another state: the old towns and names fade out, the map glides to the new state while its height eases to the
     new state's shape (frame by frame, together, so the picture never jumps or stretches and the page below moves
     smoothly), then the new towns come in one by one. A second choice mid-way starts from wherever the map is. */
  function chooseState(st) {
    if (st === S.st) return;
    closePop();
    setPicked(stBtns, 'st', st);
    var W = map.clientWidth, h0 = map.clientHeight, h1 = heightFor(st), from = S.vb, target = viewAt(frameOf(st), W / h1);
    var t0 = performance.now(), dur = CALM.matches ? 0 : 820, id = ++S.anim, swapped = false;
    if (PHONE.matches) map.style.aspectRatio = 'auto';
    map.style.transition = 'none';                /* the height moves with the picture below, not on its own */
    pinL.querySelectorAll('.pin').forEach(function (p) { p.classList.add('out'); });
    geoL.querySelectorAll('.geo').forEach(function (g) { g.style.opacity = 0; });
    map.classList.add('zooming');
    S.st = st;
    liftState(st);
    /* where the new state is headed shows at once, in the choices above and on the map */
    setPicked(toBtns, 'to', S.to[st]);
    destL.querySelectorAll('.dest').forEach(function (el) { el.classList.toggle('on', el.dataset.to === S.to[st]); });
    function ease(x) { return x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; }
    (function step(now) {
      if (id !== S.anim) return;
      var t = dur ? Math.min(1, (now - t0) / dur) : 1, k = ease(t), h = h0 + (h1 - h0) * k;
      if (!swapped && (t > .35 || t === 1)) {    /* the old pins have faded: the new ones wait, hidden, in their places */
        swapped = true; drawPlaces(st);
        geoL.querySelectorAll('.geo').forEach(function (g) { g.style.opacity = 0; });
      }
      map.style.height = (t === 1 ? h1 : h.toFixed(2)) + 'px';
      setView(reshape(from.map(function (v, j) { return v + (target[j] - v) * k; }), W / h));
      if (t < 1) return requestAnimationFrame(step);
      /* the labels are placed (layout(), a moment's work) only once the map's last frame is on screen, so the move
         itself never pauses */
      requestAnimationFrame(function () { setTimeout(function () {
        if (id !== S.anim) return;
        map.style.transition = '';
        map.classList.remove('zooming');
        fares(true);
        geoL.querySelectorAll('.geo').forEach(function (g) { g.style.opacity = ''; });
        pinL.querySelectorAll('.pin').forEach(function (p, j) { setTimeout(function () { if (id === S.anim) p.classList.remove('out'); }, j * 25); });
      }, 0); });
    })(t0);
  }
  stBtns.forEach(function (b) { b.addEventListener('click', function () { chooseState(b.dataset.st); }); });
  toBtns.forEach(function (b) { b.addEventListener('click', function () { chooseTo(b.dataset.to); }); });
  partyBtns.forEach(function (b) { b.addEventListener('click', function () { chooseParty(b.dataset.party); }); });

  /* ---- start */
  build();
  var q = new URLSearchParams(location.search);
  if (q.get('state') && D.states[q.get('state')]) S.st = q.get('state');
  if (q.get('to')) S.to[S.st] = q.get('to');
  setPicked(stBtns, 'st', S.st);
  drawState(S.st);
  sizeFor(S.st);
  setView(viewFor(S.st));
  fares(false);
  pinL.querySelectorAll('.pin').forEach(function (p) { p.classList.remove('out'); });
  var lastW = 0;
  new ResizeObserver(function () {
    if (map.classList.contains('zooming') || map.clientWidth === lastW) return;
    lastW = map.clientWidth; sizeFor(S.st); setView(viewFor(S.st)); layout(); drawArcs();
  }).observe(map);
  window.pm = {chooseState: chooseState, chooseTo: chooseTo, chooseParty: chooseParty, openPop: openPop};
})();
