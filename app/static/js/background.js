/* NEXLOG living background.
   A lightweight canvas scene: a drifting mesh of connected nodes, signal
   pulses travelling along the links, and slow-rising code glyphs from the
   project's own vocabulary. Mouse-reactive, DPR-capped and battery-friendly
   (pauses when the tab is hidden, respects prefers-reduced-motion). */
(function () {
  "use strict";

  var canvas = document.getElementById("bg-canvas");
  if (!canvas) return;

  var ctx = canvas.getContext("2d");
  if (!ctx) return;

  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  var width = 0;
  var height = 0;
  var dpr = 1;
  var elapsed = 0;
  var running = false;
  var rafId = null;
  var lastTime = 0;
  var resizeTimer = null;

  var nodes = [];
  var pulses = [];
  var glyphs = [];

  var mouse = { x: -9999, y: -9999, active: false };

  var COLORS = [
    { r: 85, g: 227, b: 255 },
    { r: 145, g: 132, b: 255 },
    { r: 95, g: 242, b: 182 },
    { r: 255, g: 138, b: 208 }
  ];

  var GLYPHS = [
    "const", "=>", "{ }", "</>", "async", "fn()", "01", "deploy", "git push",
    "SELECT *", "GET /api", "npm run", "[]", "null", "true", "200 OK",
    "POST /posts", "while", "#dev", "auth.me()", "flask run", "await", "{}"
  ];

  function rand(min, max) {
    return Math.random() * (max - min) + min;
  }

  function pick(list) {
    return list[Math.floor(Math.random() * list.length)];
  }

  function rgba(color, alpha) {
    return "rgba(" + color.r + "," + color.g + "," + color.b + "," + alpha.toFixed(3) + ")";
  }

  function linkDistance() {
    return width < 640 ? 104 : width < 1100 ? 132 : 152;
  }

  function buildScene() {
    var area = width * height;
    var count = Math.round(Math.min(92, Math.max(30, area / 17500)));

    nodes = [];
    for (var i = 0; i < count; i++) {
      var speed = rand(7, 19);
      var angle = rand(0, Math.PI * 2);
      nodes.push({
        x: rand(0, width),
        y: rand(0, height),
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed,
        r: rand(1.1, 2.3),
        color: pick(COLORS),
        phase: rand(0, Math.PI * 2),
        twinkle: rand(0.6, 1.6)
      });
    }

    glyphs = [];
    var glyphCount = width < 640 ? 9 : width < 1100 ? 15 : 20;
    for (var g = 0; g < glyphCount; g++) {
      glyphs.push({
        x: rand(0, width),
        y: rand(0, height),
        text: pick(GLYPHS),
        size: rand(10, 15.5),
        speed: rand(5, 15),
        alpha: rand(0.07, 0.2),
        color: pick(COLORS),
        drift: rand(-0.18, 0.18),
        phase: rand(0, Math.PI * 2),
        wobble: rand(0.25, 0.7)
      });
    }

    pulses = [];
    var pulseCount = Math.max(4, Math.round(count / 11));
    for (var p = 0; p < pulseCount; p++) {
      spawnPulse(true);
    }
  }

  function spawnPulse(randomProgress) {
    if (nodes.length < 2) return;
    var a = Math.floor(Math.random() * nodes.length);
    var b = Math.floor(Math.random() * nodes.length);
    if (a === b) b = (b + 1 + Math.floor(Math.random() * (nodes.length - 1))) % nodes.length;

    var maxDist = linkDistance() * 1.35;
    var dx = nodes[a].x - nodes[b].x;
    var dy = nodes[a].y - nodes[b].y;
    if (dx * dx + dy * dy > maxDist * maxDist) {
      // Find a nearby partner instead so the pulse always sits on a link.
      var best = -1;
      var bestDist = Infinity;
      for (var i = 0; i < nodes.length; i++) {
        if (i === a) continue;
        var ddx = nodes[a].x - nodes[i].x;
        var ddy = nodes[a].y - nodes[i].y;
        var d = ddx * ddx + ddy * ddy;
        if (d < bestDist) {
          bestDist = d;
          best = i;
        }
      }
      if (best === -1) return;
      b = best;
    }

    pulses.push({
      a: a,
      b: b,
      t: randomProgress ? Math.random() : 0,
      speed: rand(0.22, 0.55),
      color: Math.random() < 0.5 ? nodes[a].color : nodes[b].color
    });
  }

  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    width = window.innerWidth;
    height = window.innerHeight;

    canvas.width = Math.max(1, Math.floor(width * dpr));
    canvas.height = Math.max(1, Math.floor(height * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    buildScene();

    if (reduceMotion) {
      draw();
    }
  }

  /* ------------------------------------------------------------------ */
  /* Simulation                                                          */
  /* ------------------------------------------------------------------ */
  function step(dt) {
    var i, node, glyph, dx, dy, distSq, dist;

    for (i = 0; i < nodes.length; i++) {
      node = nodes[i];

      if (mouse.active) {
        dx = node.x - mouse.x;
        dy = node.y - mouse.y;
        distSq = dx * dx + dy * dy;
        if (distSq < 190 * 190 && distSq > 0.01) {
          dist = Math.sqrt(distSq);
          var force = (1 - dist / 190) * 26;
          node.x += (dx / dist) * force * dt;
          node.y += (dy / dist) * force * dt;
        }
      }

      node.x += node.vx * dt;
      node.y += node.vy * dt;

      if (node.x < -20) node.x = width + 20;
      if (node.x > width + 20) node.x = -20;
      if (node.y < -20) node.y = height + 20;
      if (node.y > height + 20) node.y = -20;
    }

    for (i = 0; i < glyphs.length; i++) {
      glyph = glyphs[i];
      glyph.y -= glyph.speed * dt;
      glyph.x += (glyph.drift + Math.sin(elapsed * glyph.wobble + glyph.phase) * 0.22) * dt;
      if (glyph.y < -24) {
        glyph.y = height + 24;
        glyph.x = rand(0, width);
        glyph.text = pick(GLYPHS);
      }
      if (glyph.x < -80) glyph.x = width + 60;
      if (glyph.x > width + 80) glyph.x = -60;
    }

    var maxLink = linkDistance() * 1.35;
    for (i = pulses.length - 1; i >= 0; i--) {
      var pulse = pulses[i];
      var a = nodes[pulse.a];
      var b = nodes[pulse.b];
      if (!a || !b) {
        pulses.splice(i, 1);
        continue;
      }
      var pdx = a.x - b.x;
      var pdy = a.y - b.y;
      if (pdx * pdx + pdy * pdy > maxLink * maxLink) {
        pulses.splice(i, 1);
        spawnPulse(false);
        continue;
      }
      pulse.t += pulse.speed * dt;
      if (pulse.t >= 1) {
        pulses.splice(i, 1);
        spawnPulse(false);
      }
    }
  }

  /* ------------------------------------------------------------------ */
  /* Rendering                                                           */
  /* ------------------------------------------------------------------ */
  function draw() {
    ctx.clearRect(0, 0, width, height);

    var maxDist = linkDistance();
    var maxSq = maxDist * maxDist;
    var mouseSq = 175 * 175;
    var i, j, a, b, dx, dy, distSq, alpha, t;

    // Code glyphs (behind the mesh)
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    for (i = 0; i < glyphs.length; i++) {
      var glyph = glyphs[i];
      var fade = Math.min(1, glyph.y / 120, (height - glyph.y) / 120);
      if (fade <= 0) continue;
      var shimmer = 0.72 + 0.28 * Math.sin(elapsed * 0.8 + glyph.phase);
      ctx.font = "500 " + glyph.size.toFixed(1) + "px 'JetBrains Mono', 'Cascadia Code', monospace";
      ctx.fillStyle = rgba(glyph.color, glyph.alpha * fade * shimmer);
      ctx.fillText(glyph.text, glyph.x, glyph.y);
    }

    // Links
    ctx.lineWidth = 1;
    for (i = 0; i < nodes.length; i++) {
      a = nodes[i];
      for (j = i + 1; j < nodes.length; j++) {
        b = nodes[j];
        dx = a.x - b.x;
        dy = a.y - b.y;
        distSq = dx * dx + dy * dy;
        if (distSq > maxSq) continue;
        alpha = (1 - Math.sqrt(distSq) / maxDist) * 0.32;
        if (alpha <= 0.012) continue;
        ctx.strokeStyle = "rgba(118, 166, 255, " + alpha.toFixed(3) + ")";
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.stroke();
      }
    }

    // Links from the pointer glow brighter and pull the mesh into focus
    if (mouse.active) {
      for (i = 0; i < nodes.length; i++) {
        a = nodes[i];
        dx = a.x - mouse.x;
        dy = a.y - mouse.y;
        distSq = dx * dx + dy * dy;
        if (distSq > mouseSq) continue;
        alpha = (1 - Math.sqrt(distSq) / 175) * 0.6;
        ctx.strokeStyle = "rgba(85, 227, 255, " + alpha.toFixed(3) + ")";
        ctx.lineWidth = 1.1;
        ctx.beginPath();
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(mouse.x, mouse.y);
        ctx.stroke();
      }
      ctx.lineWidth = 1;
      var halo = ctx.createRadialGradient(mouse.x, mouse.y, 0, mouse.x, mouse.y, 110);
      halo.addColorStop(0, "rgba(85, 227, 255, 0.1)");
      halo.addColorStop(1, "rgba(85, 227, 255, 0)");
      ctx.fillStyle = halo;
      ctx.beginPath();
      ctx.arc(mouse.x, mouse.y, 110, 0, Math.PI * 2);
      ctx.fill();
    }

    // Signal pulses on the links
    for (i = 0; i < pulses.length; i++) {
      var pulse = pulses[i];
      a = nodes[pulse.a];
      b = nodes[pulse.b];
      if (!a || !b) continue;
      t = pulse.t;
      var px = a.x + (b.x - a.x) * t;
      var py = a.y + (b.y - a.y) * t;
      var tx = a.x + (b.x - a.x) * Math.max(0, t - 0.14);
      var ty = a.y + (b.y - a.y) * Math.max(0, t - 0.14);
      var grad = ctx.createLinearGradient(tx, ty, px, py);
      grad.addColorStop(0, rgba(pulse.color, 0));
      grad.addColorStop(1, rgba(pulse.color, 0.85));
      ctx.strokeStyle = grad;
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(tx, ty);
      ctx.lineTo(px, py);
      ctx.stroke();

      ctx.fillStyle = rgba(pulse.color, 0.16);
      ctx.beginPath();
      ctx.arc(px, py, 6, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = rgba(pulse.color, 0.95);
      ctx.beginPath();
      ctx.arc(px, py, 1.7, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.lineWidth = 1;

    // Nodes
    for (i = 0; i < nodes.length; i++) {
      a = nodes[i];
      var twinkle = 0.62 + 0.38 * Math.sin(elapsed * a.twinkle + a.phase);
      ctx.fillStyle = rgba(a.color, 0.13 * twinkle);
      ctx.beginPath();
      ctx.arc(a.x, a.y, a.r * 3.4, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = rgba(a.color, 0.78 * twinkle);
      ctx.beginPath();
      ctx.arc(a.x, a.y, a.r, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  /* ------------------------------------------------------------------ */
  /* Loop                                                                */
  /* ------------------------------------------------------------------ */
  function frame(now) {
    if (!running) return;
    var dt = (now - lastTime) / 1000;
    if (!isFinite(dt) || dt <= 0) dt = 0.016;
    dt = Math.min(dt, 0.05);
    lastTime = now;
    elapsed += dt;

    step(dt);
    draw();

    rafId = window.requestAnimationFrame(frame);
  }

  function start() {
    if (running || reduceMotion) return;
    running = true;
    lastTime = performance.now();
    rafId = window.requestAnimationFrame(frame);
  }

  function stop() {
    running = false;
    if (rafId !== null) {
      window.cancelAnimationFrame(rafId);
      rafId = null;
    }
  }

  function handleResize() {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(function () {
      resize();
      if (!reduceMotion && !document.hidden) {
        stop();
        start();
      }
    }, 140);
  }

  function setMouse(event) {
    if (reduceMotion) return;
    if (event.pointerType === "touch") return;
    mouse.x = event.clientX;
    mouse.y = event.clientY;
    mouse.active = true;
  }

  function clearMouse() {
    mouse.active = false;
  }

  resize();

  if (!reduceMotion) {
    window.addEventListener("resize", handleResize, { passive: true });
    window.addEventListener("pointermove", setMouse, { passive: true });
    document.addEventListener("pointerleave", clearMouse, { passive: true });
    window.addEventListener("blur", clearMouse);

    document.addEventListener("visibilitychange", function () {
      if (document.hidden) {
        stop();
      } else {
        start();
      }
    });

    // Pause when the user prefers reduced motion changes at runtime.
    var motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (motionQuery.addEventListener) {
      motionQuery.addEventListener("change", function (event) {
        reduceMotion = event.matches;
        stop();
        if (reduceMotion) {
          mouse.active = false;
          draw();
        } else {
          start();
        }
      });
    }

    start();
  }
})();
