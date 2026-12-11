/* QUOMP — behaviour for the design system. One classic script; assigns window.QUOMP. No network, no dependencies. */
(function () {
  'use strict';
  var REDUCED = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;

  // Fibonacci lattice: n evenly spread points on a unit sphere
  function lattice(n) {
    var pts = [], g = Math.PI * (3 - Math.sqrt(5));
    for (var i = 0; i < n; i++) {
      var y = 1 - (i / (n - 1)) * 2, r = Math.sqrt(1 - y * y), th = g * i;
      pts.push({ x: Math.cos(th) * r, y: y, z: Math.sin(th) * r, lat: Math.asin(y), lon: th });
    }
    return pts;
  }

  // Dot count and dot size grow with the orb so it stays a field of dots at every size
  function density(px) {
    if (px <= 24) return { n: 48, dot: 0.9 };
    if (px <= 40) return { n: 90, dot: 1.1 };
    if (px <= 80) return { n: 180, dot: 1.4 };
    return { n: 420, dot: 1.9 };
  }

  /**
   * AgentOrb — the agent thinking. A slowly turning sphere of ink dots; depth is shown by size and opacity.
   * state: 'thinking' (turns, a wave runs through it, a lit band scans) | 'idle' (turns very slowly, quiet)
   * QUOMP.orb(element, { state, size }) → { setState(s), destroy() }
   */
  function orb(el, opts) {
    opts = opts || {};
    var state = opts.state || el.getAttribute('data-q-orb') || 'thinking';
    var size = opts.size || el.clientWidth || 64;
    var canvas = el.tagName === 'CANVAS' ? el : document.createElement('canvas');
    if (canvas !== el) { el.innerHTML = ''; el.appendChild(canvas); }
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(size * dpr); canvas.height = Math.round(size * dpr);
    canvas.style.width = size + 'px'; canvas.style.height = size + 'px';
    canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', state === 'thinking' ? 'QUOMP is thinking' : 'QUOMP is idle');
    var ctx = canvas.getContext('2d');
    var d = density(size), pts = lattice(d.n);
    var ink = getComputedStyle(el).getPropertyValue('--ink').trim() || '#171717';
    var raf = 0, t0 = performance.now(), visible = true, alive = true;
    var proj = new Array(pts.length);

    function frame(now) {
      var t = (now - t0) / 1000;
      var thinking = state === 'thinking';
      var spin = t * (thinking ? 0.55 : 0.12), tilt = 0.42;
      var cs = Math.cos(spin), ss = Math.sin(spin), ct = Math.cos(tilt), st = Math.sin(tilt);
      var R = size * 0.42 * dpr, c = size * dpr / 2;
      var band = Math.sin(t * 1.1) * 0.85;           // lit latitude band (thinking only)
      for (var i = 0; i < pts.length; i++) {
        var p = pts[i];
        var k = 1;
        if (thinking) k = 1 + 0.022 * Math.sin(p.y * 6 - t * 2.6);                // rings ripple up through the shell
        else k = 1 + 0.015 * Math.sin(t * 0.8);                                   // idle: barely breathing
        var x = p.x * k, y = p.y * k, z = p.z * k;
        var x1 = x * cs + z * ss, z1 = -x * ss + z * cs;   // spin around y
        var y2 = y * ct - z1 * st, z2 = y * st + z1 * ct;  // tilt toward the viewer
        var depth = (z2 + 1) / 2;                          // 0 back … 1 front
        var lit = thinking ? Math.max(0, 1 - Math.abs(p.y - band) * 4) : 0;
        proj[i] = { x: c + x1 * R, y: c + y2 * R, z: z2,
          r: d.dot * dpr * (0.45 + 0.75 * depth + 0.5 * lit),
          a: (thinking ? 0.12 : 0.08) + (thinking ? 0.78 : 0.55) * depth * depth + 0.35 * lit };
      }
      proj.sort(function (a, b) { return a.z - b.z; });
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = ink;
      for (var j = 0; j < proj.length; j++) {
        var q = proj[j];
        ctx.globalAlpha = Math.min(1, q.a);
        ctx.beginPath(); ctx.arc(q.x, q.y, q.r, 0, 6.2832); ctx.fill();
      }
      ctx.globalAlpha = 1;
      if (!REDUCED && visible && alive) raf = requestAnimationFrame(frame);
    }

    var io = typeof IntersectionObserver === 'function' ? new IntersectionObserver(function (e) {
      var was = visible; visible = e[0].isIntersecting;
      if (visible && !was && !REDUCED && alive) raf = requestAnimationFrame(frame);
    }) : null;
    if (io) io.observe(canvas);
    raf = requestAnimationFrame(frame);

    return {
      setState: function (s) {
        state = s; canvas.setAttribute('aria-label', s === 'thinking' ? 'QUOMP is thinking' : 'QUOMP is idle');
        if (REDUCED) requestAnimationFrame(frame);
      },
      destroy: function () { alive = false; cancelAnimationFrame(raf); if (io) io.disconnect(); }
    };
  }

  // Auto-mount every <span class="qx-orb" data-q-orb="thinking|idle" style="--s:64px">
  function mountAll(root) {
    var els = (root || document).querySelectorAll('[data-q-orb]');
    for (var i = 0; i < els.length; i++) {
      if (els[i].__qorb) continue;
      els[i].__qorb = orb(els[i], { size: parseFloat(getComputedStyle(els[i]).width) || 64 });
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { mountAll(); });
  else setTimeout(mountAll, 0);

  window.QUOMP = { orb: orb, mountAll: mountAll };
})();
