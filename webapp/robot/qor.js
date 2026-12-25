/* ❄ Qish effekti (2026-12-25): qor yog'adi, pastda to'planadi; barmoq tegsa to'da to'zib ketadi, tushayotgan qor barmoq bilan suriladi.
   Hamma ilovalarda BIR XIL fayl: Maktab, Oila (webapp/robot/qor.js), English, Referat, Qadriyat, Maktab Platforma. O'zgarsa hammasiga ko'chir.
   Rasm qatlami bosishni to'smaydi (pointer-events:none), hodisalar faqat tinglanadi. 1-dekabrdan fevral oxirigacha o'zi yoqiladi.
   Sozlash (ulashdan oldin): window.QOR_S = { pol:"pastki menyu selektori", bort:"menyudan chiqib turgan dumaloq tugma", z:17,
     toxta:() => true bo'lsa qor yo'q (test, imtihon, o'yin), tugma:() => sozlamada shundan keyin yoqish/o'chirish tugmasi qo'yiladigan element, klass:"tugma sinfi" } */
(() => {
  if (window.QOR) return;
  const C = Object.assign({ pol: "nav", bort: "", z: 17, toxta: null, tugma: null, klass: "" }, window.QOR_S || {});
  const xot = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (e) { return null; } };
  let test = false; try { test = /[?&]qor=1/.test(location.search); } catch (e) {}
  const qish = () => test || [11, 0, 1].includes(new Date().getMonth());
  if (!qish()) return;
  const R = Math.random, tinch = matchMedia("(prefers-reduced-motion: reduce)"), KAT = 5, zaif = (navigator.deviceMemory || 4) <= 2;
  let yoq = xot("qorYoq") === "1", cv = null, x = null, W = 0, H = 0, D = 1, L = [], Z = [], h = [], maq = [], asos = [], pol = 0, yur = false, old = 0, tT = 0, sek = 0, soni = 0, kor = 0, kerak = 1, shamol = 0;

  /* ---------- qor uchquni rasmi: oq o'zak + och ko'k chet, shunda oq sahifada ham, rangli sarlavhada ham ko'rinadi ---------- */
  const UCH = [];
  function uchqun() {
    for (const q of [0, 1]) { const c = document.createElement("canvas"); c.width = c.height = 32; const k = c.getContext("2d"), g = k.createRadialGradient(16, 16, 1, 16, 16, 15);
      g.addColorStop(0, "#fff"); g.addColorStop(q ? .22 : .38, "rgba(250,252,255,.96)"); g.addColorStop(q ? .5 : .62, "rgba(196,215,238,.6)"); g.addColorStop(.82, "rgba(176,202,232,.22)"); g.addColorStop(1, "rgba(170,198,230,0)"); k.fillStyle = g; k.fillRect(0, 0, 32, 32); UCH.push(c); }
  }
  const yangi = (tepa) => { const uz = R(); return { x: R() * W, y: tepa ? -10 - R() * 40 : R() * pol, r: 1.7 + uz * uz * 3.1, vx: 0, vy: 0, t: 20 + uz * 30 + R() * 10, f: R() * 6.28, a: .55 + uz * .45, q: uz < .45 ? 1 : 0 }; };

  /* ---------- pastki sirt: menyu ustidan boshlanadi, chiqib turgan dumaloq tugma ustida ham qor yotadi ---------- */
  function tagi(b) {   // menyu yo'q ekranda pastga yopishgan qator (yozish maydoni, saqlash tugmasi) bo'lsa, qor uning ustida yotadi
    for (let e = document.elementFromPoint(W / 2, b - 5); e && e !== document.body; e = e.parentElement) { const p = getComputedStyle(e).position, r = e.getBoundingClientRect(); if ((p === "fixed" || p === "sticky") && r.top > b * .55 && r.width > W * .6) return r.top; }
    return b;
  }
  function sirt(bosh) {
    const e = C.pol && [...document.querySelectorAll(C.pol)].find((n) => n.offsetWidth), r = e && e.getBoundingClientRect(), v = window.visualViewport, b = v ? Math.min(innerHeight, v.height + v.offsetTop) : innerHeight;
    const y = r && r.width > W * .6 && r.top > b * .5 && r.top < b ? r.top : tagi(b);
    if (Math.abs(y - pol) > 2 && !bosh) for (let i = 0; i < h.length; i++) h[i] = maq[i] * .3;
    pol = y; const n = Math.ceil(W / KAT) + 1;
    if (n !== h.length) { h = new Float32Array(n); maq = new Float32Array(n); asos = new Float32Array(n); const a = R() * 6, c = R() * 6; for (let i = 0; i < n; i++) { const p = i * KAT; maq[i] = 17 + 6 * Math.sin(p / 47 + a) + 6 * Math.sin(p / 103 + c) + 9 * Math.pow(Math.abs(p / W * 2 - 1), 3); } bosh = true; }
    asos.fill(0);
    if (C.bort && y < b) document.querySelectorAll(C.bort).forEach((q) => { const d = q.getBoundingClientRect(), rr = d.width / 2, mx = d.left + rr, my = d.top + d.height / 2; if (!rr || d.top >= y) return;
      for (let i = 0; i < n; i++) { const u = Math.abs(i * KAT - mx); if (u < rr) asos[i] = Math.max(asos[i], y - (my - Math.sqrt(rr * rr - u * u)) - 1); } });
    if (bosh) for (let i = 0; i < n; i++) h[i] = maq[i] * .75;
  }
  function olcham() {
    if (!cv) return; W = innerWidth; H = innerHeight; D = Math.min(zaif ? 1 : 2, devicePixelRatio || 1);
    cv.width = W * D; cv.height = H * D; cv.style.width = W + "px"; cv.style.height = H + "px"; sirt(!h.length);
    soni = Math.round(Math.min(130, Math.max(34, W * H / 6200)) * (zaif ? .5 : 1)); while (L.length < soni) L.push(yangi(false)); L.length = Math.min(L.length, soni);
  }

  /* ---------- barmoq ---------- */
  const B = { x: 0, y: 0, t: 0 };
  function suril(px, py, vx, vy, bos) {   // tushayotgan qorni itaradi, to'dani to'zitadi
    if (!yur || !kerak) return;
    const T = bos ? 58 : 74, k = Math.hypot(vx, vy);
    for (const f of L) { const dx = f.x - px, dy = f.y - py, d = Math.hypot(dx, dy); if (d > T) continue; const w = 1 - d / T, i = bos ? 150 : 40 + Math.min(k, 900) * .25; f.vx += (dx / (d || 1) * i + (bos ? 0 : vx * .75)) * w; f.vy += (dy / (d || 1) * i + (bos ? 0 : vy * .75)) * w; }
    if (yozadi() || py < pol - 62 || py > pol + 14) return;
    const o = Math.round(px / KAT), q = bos ? 9 : 6;
    for (let i = o - q; i <= o + q; i++) { if (i < 0 || i >= h.length || h[i] < 1.5 || py < pol - asos[i] - h[i] - 26) continue;
      const u = 1 - Math.abs(i - o) / (q + 1), ol = h[i] * Math.min(1, u * (bos ? 1.25 : .8)); h[i] -= ol;
      for (let m = Math.min(4, ol / 3 + R()) | 0; m > 0 && Z.length < 170; m--) Z.push({ x: i * KAT + R() * KAT, y: pol - asos[i] - h[i] - R() * ol, r: 1.5 + R() * 2.7, vx: (i - o) * (9 + R() * 16) + (bos ? 0 : Math.max(-420, Math.min(420, vx)) * .5) + (R() - .5) * 70, vy: -(70 + R() * 190) * (.5 + u * .7), a: 1, q: 0, u: 0 }); }
  }
  const nuqta = (e) => e.touches ? e.touches[0] : e;
  const bosdi = (e) => { const p = nuqta(e); if (!p) return; B.x = p.clientX; B.y = p.clientY; B.t = performance.now(); suril(B.x, B.y, 0, 0, true); };
  const yurdi = (e) => { const p = nuqta(e); if (!p) return; const t = performance.now(), dt = Math.max(8, t - B.t) / 1000, yaq = t - B.t < 120, vx = yaq ? (p.clientX - B.x) / dt : 0, vy = yaq ? (p.clientY - B.y) / dt : 0; B.x = p.clientX; B.y = p.clientY; B.t = t; if (yaq && Math.hypot(vx, vy) > 20) suril(B.x, B.y, Math.max(-1500, Math.min(1500, vx)), Math.max(-1500, Math.min(1500, vy)), false); };
  const yozadi = () => { const a = document.activeElement; return !!(a && a.matches && a.matches("input:not([type=checkbox]):not([type=radio]):not([type=button]), textarea, [contenteditable=true]")); };
  const TING = "ontouchstart" in window ? [["touchstart", bosdi], ["touchmove", yurdi], ["mousemove", yurdi], ["mousedown", bosdi]] : [["pointerdown", bosdi], ["pointermove", yurdi]];

  /* ---------- kadr ---------- */
  function kadr(t) {
    if (yoq) { yur = false; return; } requestAnimationFrame(kadr);
    if (document.hidden) { old = t; return; }
    const dt = Math.min((t - old) / 1000, .05); old = t; if (dt <= 0) return;
    if (t > tT) { tT = t + 700; kerak = C.toxta && xavfsiz(C.toxta) ? 0 : 1; if (W !== innerWidth || H !== innerHeight) olcham(); else sirt(false); shamol = Math.sin(t / 9000) * 9 + Math.sin(t / 3700) * 5; }
    kor += ((kerak ? 1 : 0) - kor) * Math.min(1, dt * 4);
    if (!kerak && kor < .02) { if (kor) { x.setTransform(1, 0, 0, 1, 0, 0); x.clearRect(0, 0, cv.width, cv.height); kor = 0; } return; }
    // sekin qurilmada uchqunlar kamayadi (o'rtacha kadr 30 ms dan oshsa)
    sek += (dt * 1000 - sek) * .03; if (sek > 30 && L.length > 26 && R() < .05) { L.pop(); soni = L.length; }
    x.setTransform(D, 0, 0, D, 0, 0); x.clearRect(0, 0, W, H); const yz = yozadi();
    const so = Math.exp(-dt * 1.7), ch = (f) => { x.globalAlpha = f.a * kor; const d = f.r * 2.5; x.drawImage(UCH[f.q], f.x - d / 2, f.y - d / 2, d, d); };
    const tush = (f) => { const i = Math.round(f.x / KAT); if (i < 0 || i >= h.length || f.y < pol - asos[i] - h[i]) return false; if (!yz && f.y < pol + 30) { const m = f.r * .34; for (let j = -2; j <= 2; j++) if (h[i + j] !== undefined && h[i + j] < maq[i + j] * 1.25) h[i + j] += m * (j ? .5 / Math.abs(j) : .7); } return true; };
    for (let n = 0; n < L.length; n++) { const f = L[n]; f.f += dt * (.8 + f.r * .12); f.vx *= so; f.vy *= so; f.x += (f.vx + shamol + Math.sin(f.f) * 9) * dt; f.y += (f.vy + f.t) * dt;
      if (f.x < -12) f.x = W + 10; else if (f.x > W + 12) f.x = -10; if (f.y < -70) f.y = -60;
      if (tush(f)) { L[n] = yangi(true); continue; } ch(f); }
    for (let n = Z.length - 1; n >= 0; n--) { const f = Z[n]; f.u += dt; f.vx *= Math.exp(-dt * 1.5); f.vy = f.vy * Math.exp(-dt * 1.2) + 250 * dt; f.x += f.vx * dt; f.y += f.vy * dt; if (f.u > .12 && (f.vy > 0 && tush(f)) || f.u > 6 || f.x < -20 || f.x > W + 20) { Z.splice(n, 1); continue; } ch(f); }
    if (yz) { x.globalAlpha = 1; return; }
    toda(dt);
  }
  function toda(dt) {
    const n = h.length, s = Math.min(1, dt * 1.6);
    for (let i = 1; i < n - 1; i++) { const o = (h[i - 1] + h[i + 1]) / 2 - h[i]; h[i] += o * s + Math.max(0, maq[i] * .75 - h[i]) * dt * .05; }   // qor qiyaligi sekin yotadi
    x.globalAlpha = kor; const Y = (i) => pol - asos[i] - h[i];
    x.beginPath(); x.moveTo(-2, pol + 1); x.lineTo(-2, Y(0)); for (let i = 0; i < n - 1; i++) x.quadraticCurveTo(i * KAT, Y(i), (i + .5) * KAT, (Y(i) + Y(i + 1)) / 2); x.lineTo(W + 4, Y(n - 1)); x.lineTo(W + 4, pol + 1); 
    for (let i = n - 1; i >= 0; i--) x.lineTo(i * KAT, pol + 1 - asos[i]); x.closePath();
    const g = x.createLinearGradient(0, pol - 34, 0, pol); g.addColorStop(0, "#fff"); g.addColorStop(.55, "#F4F8FD"); g.addColorStop(1, "#D9E6F4"); x.lineJoin = "round"; x.lineWidth = 5; x.strokeStyle = "rgba(130,165,205,.16)"; x.stroke(); x.lineWidth = 2; x.strokeStyle = "rgba(110,148,192,.38)"; x.stroke(); x.fillStyle = g; x.fill(); x.globalAlpha = 1;
  }
  const xavfsiz = (f) => { try { return f(); } catch (e) { return null; } };

  /* ---------- yoqish / o'chirish ---------- */
  function yoqil() {
    if (!cv) { cv = document.createElement("canvas"); cv.id = "qor"; cv.setAttribute("aria-hidden", "true"); cv.style.cssText = `position:fixed;left:0;top:0;pointer-events:none;z-index:${C.z}`; x = cv.getContext("2d"); if (!x) return; document.body.append(cv); uchqun(); addEventListener("resize", olcham); for (const [n, f] of TING) addEventListener(n, f, { passive: true, capture: true }); }
    cv.style.display = ""; olcham();
    if (tinch.matches) { L = []; kor = 1; x.setTransform(D, 0, 0, D, 0, 0); x.clearRect(0, 0, W, H); toda(0); return; }   // harakat kamaytirilgan qurilmada faqat to'da
    if (!yur) { yur = true; old = performance.now(); requestAnimationFrame(kadr); }
  }
  function almash() { yoq = !yoq; xot("qorYoq", yoq ? "1" : null); if (yoq) { if (cv) cv.style.display = "none"; Z = []; } else yoqil(); }
  window.QOR = { almash, yoqiqmi: () => !yoq, holat: () => ({ L: L.length, Z: Z.length, h: h.reduce((a, b) => a + b, 0), pol, sek, kor }) };
  if (C.tugma) setInterval(() => {
    const a = xavfsiz(C.tugma); if (!a || document.getElementById("qorT")) return;
    const b = document.createElement("button"); b.id = "qorT"; b.type = "button"; b.className = C.klass; if (!C.klass) b.style.cssText = "display:flex;align-items:center;justify-content:space-between;gap:10px;width:100%;min-height:48px;margin:10px 0 0;padding:8px 12px;border:1px solid rgba(128,140,160,.35);border-radius:12px;background:transparent;color:inherit;font:inherit;font-size:14.5px;text-align:left;cursor:pointer";
    const yoz = () => { b.innerHTML = (C.ich || ((h) => `<b style="font-weight:600">❄ Qor yoğişi</b><span style="opacity:.65">${h}</span>`))(yoq ? "Öçirilgan" : "Yoqilgan"); b.setAttribute("aria-pressed", !yoq); };
    yoz(); a.after(b); b.addEventListener("click", () => { almash(); yoz(); });
  }, 450);
  const boshla = () => { if (!yoq) setTimeout(yoqil, 1200); };
  document.readyState === "complete" ? boshla() : addEventListener("load", boshla);
})();
