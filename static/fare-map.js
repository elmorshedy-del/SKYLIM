/* The Pricing page's fare map (marketing/fare_map.py builds the section and its data; static/fare-map.css styles it).
   Choose a state (the map zooms to it) and where to (Newark, JFK or Midtown): every town's pin shows its all-in fare,
   with a hairline route to the destination; a tap opens a card that pre-fills the reservation (site.js) or, where the
   journey is arranged on request, opens Contact us. Labels are placed so none overlaps another, a pin or a pointer
   line; one that can't fit shows on hover and is always in the list beside the map. */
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
  var leads = document.getElementById('pm-leads');
  var list = document.getElementById('pm-list'), cap = document.getElementById('pm-cap'), pop = document.getElementById('pm-pop');
  var shadow = document.getElementById('pm-sh');
  var TO_NAME = {ewr: 'Newark (EWR)', jfk: 'JFK', manhattan: 'Midtown Manhattan'};
  var S = {st: 'NJ', to: {NJ: D.defaultTo.NJ, NY: D.defaultTo.NY, CT: D.defaultTo.CT}, vb: null, anim: 0};
  var NS = 'http://www.w3.org/2000/svg';

  /* ---- the view: the state's frame, widened or deepened to the map's shape */
  function viewFor(st) {
    var f = D.states[st].frame, w = map.clientWidth, h = map.clientHeight, ar = w / h, far = f[2] / f[3];
    if (ar > far) { var vw = f[3] * ar; return [f[0] - (vw - f[2]) / 2, f[1], vw, f[3]]; }
    var vh = f[2] / ar; return [f[0], f[1] - (vh - f[3]) / 2, f[2], vh];
  }
  var PHONE = window.matchMedia('(max-width:760px)');
  function sizeFor(st) {
    if (!PHONE.matches) { map.style.height = ''; map.style.aspectRatio = ''; return; }
    map.style.aspectRatio = 'auto';              /* the height is set here: with a ratio too, the width would follow it */
    var f = D.states[st].frame, w = map.clientWidth;
    /* never taller than the screen leaves room for, under the choices above it and the Reserve bar below */
    var room = Math.max(.85 * w, window.innerHeight - 210);
    map.style.height = Math.round(Math.min(1.25 * w, room, Math.max(.85 * w, w * f[3] / f[2]))) + 'px';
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
  function place() {
    var vb = S.vb, W = map.clientWidth, H = map.clientHeight, on = S.to[S.st];
    [geoL, pinL].forEach(function (layer) {
      layer.querySelectorAll('[data-x]').forEach(function (el) {
        var p = px(vb, +el.dataset.x, +el.dataset.y); el.style.left = p[0] + 'px'; el.style.top = p[1] + 'px';
      });
    });
    destL.querySelectorAll('.dest').forEach(function (el) {
      var p = px(vb, +el.dataset.x, +el.dataset.y), m = 24, inside = p[0] > 0 && p[0] < W && p[1] > 0 && p[1] < H;
      var chosen = el.dataset.to === on;
      el.hidden = !inside && !chosen;
      el.classList.toggle('edge', !inside && chosen);
      el.style.left = Math.min(Math.max(p[0], m), W - m) + 'px';
      el.style.top = Math.min(Math.max(p[1], m), H - m) + 'px';
    });
  }

  /* ---- labels: each tries the free places around its pin, nearest first, then further out on a thin line */
  function rel(el) {                              /* an element's box in map pixels */
    var a = el.getBoundingClientRect(), m = map.getBoundingClientRect();
    return [a.left - m.left, a.top - m.top, a.right - m.left, a.bottom - m.top];
  }
  function hits(r, boxes, pad) {
    for (var i = 0; i < boxes.length; i++) {
      var b = boxes[i];
      if (r[0] < b[2] + pad && r[2] > b[0] - pad && r[1] < b[3] + pad && r[3] > b[1] - pad) return true;
    }
    return false;
  }
  function overlap(r, boxes, pad) {               /* how much of r other things cover, in square pixels */
    var sum = 0;
    boxes.forEach(function (b) {
      var w = Math.min(r[2], b[2] + pad) - Math.max(r[0], b[0] - pad), h = Math.min(r[3], b[3] + pad) - Math.max(r[1], b[1] - pad);
      if (w > 0 && h > 0) sum += w * h;
    });
    return sum;
  }
  function cut(x1, y1, x2, y2, b, pad) {          /* does the segment cross the box? (Liang-Barsky) */
    var dx = x2 - x1, dy = y2 - y1, t0 = 0, t1 = 1,
        P = [-dx, dx, -dy, dy], Q = [x1 - b[0] + pad, b[2] + pad - x1, y1 - b[1] + pad, b[3] + pad - y1];
    for (var k = 0; k < 4; k++) {
      if (P[k] === 0) { if (Q[k] < 0) return false; continue; }
      var t = Q[k] / P[k];
      if (P[k] < 0) { if (t > t1) return false; if (t > t0) t0 = t; } else { if (t < t0) return false; if (t < t1) t1 = t; }
    }
    return true;
  }
  function cross(a, b) {                           /* do two segments cross? */
    function o(p, q, r) { return Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])); }
    var a1 = [a[0], a[1]], a2 = [a[2], a[3]], b1 = [b[0], b[1]], b2 = [b[2], b[3]];
    return o(a1, a2, b1) !== o(a1, a2, b2) && o(b1, b2, a1) !== o(b1, b2, a2);
  }
  /* [offset x, offset y, share of the label's width, share of its height] from the pin to the label's corner */
  var NEAR = {r: [10, 0, 0, -.5], l: [-10, 0, -1, -.5], t: [0, -10, -.5, -1], b: [0, 10, -.5, 0],
              tr: [6, -6, 0, -1], tl: [-6, -6, -1, -1], br: [6, 6, 0, 0], bl: [-6, 6, -1, 0]};
  function candidates(pref) {
    var out = [pref].concat(['r', 'l', 't', 'b', 'tr', 'tl', 'br', 'bl'].filter(function (c) { return c !== pref; }));
    [34, 52, 72, 94, 120, 150].forEach(function (d) {
      [0, 180, 315, 45, 135, 225, 270, 90, 340, 200, 20, 160].forEach(function (a) { out.push({d: d, a: a}); });
    });
    return out;
  }
  function boxFor(c, x, y, w, h, s) {
    if (typeof c === 'string') {
      var n = NEAR[c], left = x + n[0] + n[2] * w, top = y + n[1] + n[3] * h;
      return [left, top, left + w, top + h];
    }
    var cx = x + Math.cos(c.a * Math.PI / 180) * (c.d * s + w / 2), cy = y - Math.sin(c.a * Math.PI / 180) * (c.d * s * .8 + h / 2);
    return [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2];
  }
  function edgePoint(x, y, r) {                   /* where a pointer line from the pin meets the label */
    return [Math.min(Math.max(x, r[0]), r[2]), Math.min(Math.max(y, r[1]), r[3])];
  }
  function layout() {
    var W = map.clientWidth, H = map.clientHeight, s = Math.max(.7, Math.min(1, W / 900)), boxes = [], segs = [], m = 4;
    leads.setAttribute('width', W); leads.setAttribute('height', H); leads.innerHTML = '';
    var towns = townsOf(S.st), pins = Array.prototype.slice.call(pinL.querySelectorAll('.pin'));
    pins.forEach(function (el) {
      if (!el.offsetParent) return;
      var x = parseFloat(el.style.left), y = parseFloat(el.style.top); boxes.push([x - 6, y - 6, x + 6, y + 6]);
    });
    function half(el) { return el.classList.contains('on') ? (PHONE.matches ? 12 : 15) : 5; }   /* the square grows: not measured */
    /* destinations first: every marker, then the chosen label (always shown), then the others where they fit */
    var dests = Array.prototype.slice.call(destL.querySelectorAll('.dest:not([hidden])'));
    dests.sort(function (a, b) { return b.classList.contains('on') - a.classList.contains('on'); });
    dests.forEach(function (el) {
      var x = parseFloat(el.style.left), y = parseFloat(el.style.top), g = half(el);
      boxes.push([x - g - 4, y - g - 4, x + g + 4, y + g + 4]);
    });
    dests.forEach(function (el) {
      var x = parseFloat(el.style.left), y = parseFloat(el.style.top), dl = el.querySelector('.dl'), on = el.classList.contains('on');
      dl.classList.remove('off');
      var g = half(el), w = dl.offsetWidth, h = dl.offsetHeight;
      var pref = (D.states[S.st].dpos || {})[el.dataset.to] || 'r', spot = null, best = null, least = Infinity;
      var opts = [pref].concat(['r', 'b', 'l', 't', 'tr', 'br', 'tl', 'bl'].filter(function (c) { return c !== pref; }));
      for (var i = 0; i < opts.length && !spot; i++) {
        var c = opts[i], a = g + 8, d = g + 5;
        var r = c === 'r' ? [x + a, y - h / 2] : c === 'l' ? [x - a - w, y - h / 2] : c === 't' ? [x - w / 2, y - a - h] :
                c === 'b' ? [x - w / 2, y + a] : c === 'tr' ? [x + d, y - d - h] : c === 'br' ? [x + d, y + d] :
                c === 'tl' ? [x - d - w, y - d - h] : [x - d - w, y + d];
        if (c === 'r' || c === 'l') r[1] = Math.min(Math.max(r[1], m + 1), H - m - 1 - h);   /* slide along the side it is on */
        else r[0] = Math.min(Math.max(r[0], m + 1), W - m - 1 - w);
        var box = [r[0], r[1], r[0] + w, r[1] + h];
        if (box[0] < m || box[2] > W - m || box[1] < m || box[3] > H - m) continue;
        if (c === 'r' || c === 'l' ? box[1] > y + g || box[3] < y - g : box[0] > x + g || box[2] < x - g) continue;
        var cost = overlap(box, boxes, 2);
        if (!cost) spot = box; else if (cost < least) { least = cost; best = box; }
      }
      if (!spot && on) spot = best;
      if (!spot) { dl.classList.add('off'); return; }
      dl.style.transform = 'translate(' + (spot[0] - x) + 'px,' + (spot[1] - y) + 'px)';
      boxes.push(spot);
    });
    /* towns, the main ones first; each measured at its widest fare so the labels hold still as the fares change */
    var order = pins.map(function (el, i) { return i; }).sort(function (a, b) { return towns[a].minor - towns[b].minor || a - b; });
    order.forEach(function (i) {
      var el = pins[i], t = towns[i], tag = el.querySelector('.tag'), pr = el.querySelector('.pr'), keep = pr.textContent;
      if (!el.offsetParent) return;
      /* the widest price; "On request" is wider than any price, so only a tag that says it grows to fit */
      var widest = Object.keys(t.fares).filter(function (k) { return t.fares[k]; }).map(function (k) { return priceText(t.fares[k]); })
        .sort(function (a, b) { return b.length - a.length; })[0] || keep;
      if (!t.fares[S.to[S.st]]) widest = keep;
      pr.textContent = widest; tag.style.minWidth = '';
      var w = tag.offsetWidth, h = tag.offsetHeight; pr.textContent = keep;
      var x = parseFloat(el.style.left), y = parseFloat(el.style.top), spot = null, how = null;
      var cs = candidates(t.pos);
      for (var k = 0; k < cs.length && !spot; k++) {
        var b = boxFor(cs[k], x, y, w, h, s);
        if (b[0] <= m || b[2] >= W - m || b[1] <= m || b[3] >= H - m || hits(b, boxes, 3)) continue;
        if (segs.some(function (g) { return cut(g[0], g[1], g[2], g[3], b, 2); })) continue;   /* never over a pointer line */
        if (typeof cs[k] !== 'string') {           /* a pointer line crosses no other pin, label or line */
          var e = edgePoint(x, y, b), seg = [x, y, e[0], e[1]];
          if (boxes.some(function (o) { return !(x >= o[0] && x <= o[2] && y >= o[1] && y <= o[3]) && cut(x, y, e[0], e[1], o, 1); })) continue;
          if (segs.some(function (g) { return cross(g, seg); })) continue;
        }
        spot = b; how = cs[k];
      }
      tag.classList.toggle('off', !spot);
      if (!spot) { spot = boxFor(t.pos, x, y, w, h, s); how = t.pos; } else boxes.push(spot);
      tag.style.minWidth = w + 'px';
      tag.style.transform = 'translate(' + (spot[0] - x) + 'px,' + (spot[1] - y) + 'px)';
      var align = typeof how === 'string' ? ({r: 'flex-start', tr: 'flex-start', br: 'flex-start', l: 'flex-end', tl: 'flex-end',
        bl: 'flex-end'}[how] || 'center') : 'center';
      tag.style.alignItems = align;
      if (typeof how !== 'string' && !tag.classList.contains('off')) {
        var e = edgePoint(x, y, spot), ln = document.createElementNS(NS, 'line');
        ln.setAttribute('x1', x); ln.setAttribute('y1', y); ln.setAttribute('x2', e[0]); ln.setAttribute('y2', e[1]);
        ln.dataset.i = i; leads.appendChild(ln); segs.push([x, y, e[0], e[1]]);
      }
    });
    /* place names last, where nothing else is; a neighbour's or a sea's name never sits on the chosen state */
    var shape = svg.querySelector('.land.st.on'), pt = svg.createSVGPoint && svg.createSVGPoint(), vb = S.vb;
    function onState(r) {
      if (!shape || !pt || !shape.isPointInFill) return false;
      for (var i = 0; i <= 4; i++) for (var j = 0; j <= 2; j++) {
        pt.x = vb[0] + (r[0] + (r[2] - r[0]) * i / 4) / W * vb[2]; pt.y = vb[1] + (r[1] + (r[3] - r[1]) * j / 2) / H * vb[3];
        try { if (shape.isPointInFill(pt)) return true; } catch (e) { return false; }
      }
      return false;
    }
    geoL.querySelectorAll('.geo').forEach(function (g) {
      g.classList.remove('off'); var r = rel(g);
      g.classList.toggle('off', hits(r, boxes, 4) || r[0] < 2 || r[1] < 2 || r[2] > W - 2 || r[3] > H - 2 ||
        (!g.classList.contains('g-state') && onState(r)));
    });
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
  /* a fare is [regular, today] in dollars, or null where the journey isn't booked online (arranged on request) */
  function today(f) { return OFFER_OVER ? f[0] : f[1]; }
  function priceText(f) { return f ? money(today(f)) : 'On request'; }
  function struck(f) { return f && today(f) !== f[0] ? '<s>' + money(f[0]) + '</s>' : ''; }

  function drawState(st) {
    svg.querySelectorAll('.land.st').forEach(function (p) {
      var on = p.dataset.st === st; p.classList.toggle('on', on); if (on) p.parentNode.appendChild(p);
    });
    svg.querySelectorAll('.mesh').forEach(function (p) { p.classList.toggle('on', p.dataset.st === st); });
    geoL.innerHTML = '';
    D.states[st].labels.forEach(function (l) {
      var el = document.createElement('span'); el.className = 'geo g-' + l.kind; el.textContent = l.text;
      el.dataset.x = l.x; el.dataset.y = l.y; geoL.appendChild(el);
    });
    pinL.innerHTML = '';
    townsOf(st).forEach(function (t, i) {
      var b = document.createElement('button');
      b.className = 'pin out' + (t.minor ? ' minor' : ''); b.dataset.i = i; b.dataset.x = t.x; b.dataset.y = t.y;
      b.innerHTML = '<i class="dot"></i><span class="tag"><span class="nm">' + t.name + '</span><b class="pr"></b></span>';
      b.addEventListener('mouseenter', function () { hi(i, true); });
      b.addEventListener('mouseleave', function () { hi(i, false); });
      b.addEventListener('click', function (e) { e.stopPropagation(); openPop(i); });
      pinL.appendChild(b);
    });
  }

  function fares(animate) {
    var st = S.st, to = S.to[st], towns = townsOf(st);
    document.querySelectorAll('.pm-to button').forEach(function (b) { b.setAttribute('aria-checked', b.dataset.to === to); });
    destL.querySelectorAll('.dest').forEach(function (el) { el.classList.toggle('on', el.dataset.to === to); });
    pinL.querySelectorAll('.pin').forEach(function (el) {
      var t = towns[+el.dataset.i], pr = el.querySelector('.pr');
      pr.textContent = priceText(t.fares[to]); el.classList.toggle('ask', !t.fares[to]);
      el.setAttribute('aria-label', t.name + ' to ' + TO_NAME[to] + ', ' + priceText(t.fares[to]));
      if (animate) { pr.classList.remove('tick'); void pr.offsetWidth; pr.style.animationDelay = (+el.dataset.i * 18) + 'ms'; pr.classList.add('tick');
        pr.addEventListener('animationend', function () { pr.classList.remove('tick'); }, {once: true}); }   /* never replays when a pin reappears */
    });
    cap.textContent = 'From ' + D.names[st] + ' to ' + TO_NAME[to];
    var order = towns.map(function (t, i) { return i; }).sort(function (a, b) { return towns[a].name < towns[b].name ? -1 : 1; });
    list.innerHTML = order.map(function (i) {
      var f = towns[i].fares[to];
      return '<li><button data-i="' + i + '"' + (f ? '' : ' class="ask"') + '><span class="t">' + towns[i].name +
        '</span><span class="p"><b>' + priceText(f) + '</b>' + struck(f) + '</span></button></li>';
    }).join('');
    list.querySelectorAll('button').forEach(function (b) {
      var i = +b.dataset.i;
      b.addEventListener('mouseenter', function () { hi(i, true); });
      b.addEventListener('mouseleave', function () { hi(i, false); });
      b.addEventListener('click', function (e) { e.stopPropagation(); openPop(i); });
    });
    place();
    layout();
    drawArcs(animate);
  }

  /* hairline routes from every town to where they are going, drawn in as the destination changes */
  function drawArcs(animate) {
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
      if (!animate) return;
      var L = p.getTotalLength();
      p.style.strokeDasharray = L; p.style.strokeDashoffset = L;
      p.getBoundingClientRect();
      p.style.transition = 'stroke-dashoffset .9s cubic-bezier(.3,.7,.2,1) ' + (i * 22) + 'ms, stroke-opacity .25s';
      p.style.strokeDashoffset = 0;
    });
  }

  function hi(i, on) {
    var pin = pinL.querySelector('.pin[data-i="' + i + '"]'), arc = arcsG.querySelector('.arc[data-i="' + i + '"]');
    var row = list.querySelector('button[data-i="' + i + '"]');
    [pin, row].forEach(function (el) { if (el) el.classList.toggle('hi', on); });
    if (arc) { arc.classList.toggle('hi', on); if (on) arcsG.appendChild(arc); }
  }

  function openPop(i) {
    var t = townsOf(S.st)[i], to = S.to[S.st], f = t.fares[to];
    var pin = pinL.querySelector('.pin[data-i="' + i + '"]'), x = parseFloat(pin.style.left), y = parseFloat(pin.style.top);
    var W = map.clientWidth, H = map.clientHeight;
    pop.innerHTML = '<button class="x" aria-label="Close"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" ' +
      'stroke="currentColor" stroke-width="1.75" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button>' +
      '<p class="route">' + t.name + ' → ' + D.dest[to].label + '</p>' + (f ?
        '<p class="fare"><b>' + money(today(f)) + '</b>' + struck(f) + '</p><p class="inc">All-in: tolls and gratuity included.</p>' +
        '<a class="go" href="#reserve" data-journey data-from="' + t.from + '" data-to="' + to + '">Reserve this ride</a>' :
        '<p class="fare"><b>On request</b></p><p class="inc">We arrange this journey personally. Tell us when you travel ' +
        'and we will confirm a price.</p><a class="go" href="#contact">Ask us about it</a>');
    pop.hidden = false; pinL.querySelectorAll('.pin.open').forEach(function (p) { p.classList.remove('open'); }); pin.classList.add('open');
    var w = pop.offsetWidth, h = pop.offsetHeight;
    var left = Math.min(Math.max(x - w / 2, 12), W - w - 12), top = y - h - 18;
    if (top < 12) top = y + 18;
    pop.style.left = left + 'px'; pop.style.top = Math.min(top, H - h - 12) + 'px';
    pop.querySelector('.x').addEventListener('click', function (e) { e.stopPropagation(); closePop(); });
    pop.addEventListener('click', function (e) { if (!e.target.closest('a')) e.stopPropagation(); });
  }
  function closePop() { pop.hidden = true; pinL.querySelectorAll('.pin.open').forEach(function (p) { p.classList.remove('open'); }); }
  document.addEventListener('click', closePop);
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !pop.hidden) closePop(); });

  /* ---- choosing */
  function chooseTo(to) { pop.hidden = true; S.to[S.st] = to; fares(true); }
  function chooseState(st) {
    if (st === S.st) return;
    pop.hidden = true;
    document.querySelectorAll('.pm-states button').forEach(function (b) { b.setAttribute('aria-selected', b.dataset.st === st); });
    map.style.transition = 'none'; sizeFor(st); void map.offsetHeight; map.style.transition = '';
    var from = reshape(S.vb, map.clientWidth / map.clientHeight), target = viewFor(st), t0 = performance.now(), dur = 750,
      id = ++S.anim;
    pinL.querySelectorAll('.pin').forEach(function (p) { p.classList.add('out'); });
    map.classList.add('zooming');
    S.st = st;
    drawState(st);
    geoL.querySelectorAll('.geo').forEach(function (g) { g.style.opacity = 0; });
    function ease(x) { return x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; }
    (function step(now) {
      if (id !== S.anim) return;
      var k = ease(Math.min(1, (now - t0) / dur));
      setView(from.map(function (v, j) { return v + (target[j] - v) * k; }));
      if (k < 1) return requestAnimationFrame(step);
      map.classList.remove('zooming');
      geoL.querySelectorAll('.geo').forEach(function (g) { g.style.opacity = ''; });
      fares(true);
      pinL.querySelectorAll('.pin').forEach(function (p, j) { setTimeout(function () { p.classList.remove('out'); }, j * 25); });
    })(t0);
  }
  document.querySelectorAll('.pm-states button').forEach(function (b) { b.addEventListener('click', function () { chooseState(b.dataset.st); }); });
  document.querySelectorAll('.pm-to button').forEach(function (b) { b.addEventListener('click', function () { chooseTo(b.dataset.to); }); });

  /* ---- start */
  build();
  var q = new URLSearchParams(location.search);
  if (q.get('state') && D.states[q.get('state')]) S.st = q.get('state');
  if (q.get('to')) S.to[S.st] = q.get('to');
  document.querySelectorAll('.pm-states button').forEach(function (b) { b.setAttribute('aria-selected', b.dataset.st === S.st); });
  drawState(S.st);
  sizeFor(S.st);
  setView(viewFor(S.st));
  fares(false);
  pinL.querySelectorAll('.pin').forEach(function (p) { p.classList.remove('out'); });
  var lastW = 0;
  new ResizeObserver(function () {
    if (map.classList.contains('zooming') || map.clientWidth === lastW) return;
    lastW = map.clientWidth; sizeFor(S.st); setView(viewFor(S.st)); layout(); drawArcs(false);
  }).observe(map);
  window.pm = {chooseState: chooseState, chooseTo: chooseTo, openPop: openPop};
})();
