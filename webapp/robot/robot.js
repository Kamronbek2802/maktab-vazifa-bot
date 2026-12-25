/* 🤖 Yuksalish robotlari (2026-12-25): maktab ilovasida «Do'ppili», oila ilovasida yashil «Nihol». Ikkala ilova uchun bitta fayl.
   Ilova bo'ylab uchib yuradi, ish sahifalarida chetdan qarab turadi, yaxshi ish bajarilsa quvonadi. Silansa erkalanadi, bosib turilsa uxlaydi
   (rbUyqu: qayta ochilsa ham uxlab yotadi), bir tegilsa uyg'onadi, bosilsa yordam oynasi: tayyor savollar (AI'siz) va ilova haqidagi savolga bepul AI javobi (robot_ai.py).
   3D shakli: robot3d.js (manbasi robot_manba/robot.mjs), u yuklanguncha va WebGL yo'q bo'lsa .webp turadi. O'chirish: maktab — Profil, oila — Sozlamalar.
   Ilova skriptlaridan KEYIN ulanadi. O'zgartirilsa: node robot_manba/yig.mjs (HTML dagi ?v= yangilanadi). Referat va Qadriyat robotlari ham shu imkoniyatlarga ega. */
(() => {
  const V3 = "af4e7c9020", JOY = "robot/", OILA = !!document.getElementById("app"), ENG = window.ROBOT_TUR === "english", TUR = ENG ? "english" : OILA ? "oila" : "maktab";   // ENG — English kurs ilovasi (Oila ilovasidan ajralgan, tuzilishi bir xil)
  const QISH = [11, 0, 1].includes(new Date().getMonth());   // dekabr–fevral: qishki kiyim, stulda issiq choy va qishki mevalar
  let ROZA = false; try { ROZA = new Intl.DateTimeFormat("en-u-ca-islamic-umalqura", { month: "numeric" }).format(new Date()).replace(/\D/g, "") === "9"; } catch (e) {}   // bu oyda robot faqat o'tiradi, yemaydi
  if (typeof S === "undefined" || typeof render !== "function") return;
  const OYNA = OILA ? "#sheet, #onb:not([hidden])" : ".gsheet:not(.out), #onb:not([hidden])";
  const html = document.documentElement, tinch = matchMedia("(prefers-reduced-motion: reduce)"), R = Math.random;
  const xot = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (e) { return null; } };
  const bugunmi = () => S.tab || "";
  const st = document.createElement("style");
  st.textContent = `
  #rb, #rbg, .rbs { --rba: ${ENG ? "#2F7DF6" : OILA ? "var(--me, #0F8B7A)" : "var(--saffron, #FB8204)"}; --rbm: ${OILA ? "var(--me-soft)" : "var(--saffron-soft)"}; --rbf: ${ENG ? "#1D5FD0" : OILA ? "#0F8B7A" : "#B85A00"}; }
  #rb { position: fixed; left: 0; top: 0; z-index: 16; width: var(--rbs); height: var(--rbs); margin: calc(var(--rbs) / -2) 0 0 calc(var(--rbs) / -2); --rbs: 112px; pointer-events: none; will-change: transform; opacity: 0; transition: opacity .3s; }
  html:is(.tb, .dk, .wd) #rb { --rbs: 148px; }
  #rb.bor { opacity: 1; } #rb.yoq { opacity: 0; visibility: hidden; transition: opacity .25s, visibility 0s .25s; }
  #rb :is(img, canvas) { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; pointer-events: none; }
  #rb.uyq img { transform: rotate(78deg) scale(.86); }
  #rb button { position: absolute; left: 21%; top: 10%; width: 58%; height: 76%; border: 0; padding: 0; background: none; border-radius: 40%; pointer-events: auto; cursor: pointer; touch-action: none; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
  #rb.uyq button { left: 6%; width: 88%; top: 22%; height: 62%; } #rb.yoq button { pointer-events: none; }
  #rb button:focus-visible { outline: 3px solid var(--rba); }
  #rb .rz { display: none; position: absolute; left: 58%; top: 26%; color: var(--rba); font-weight: 700; } #rb.uyq .rz { display: block; }
  #rb .rz i { position: absolute; font-style: normal; opacity: 0; animation: rbz 3.8s linear infinite; font-size: 14px; } #rb .rz i:nth-child(2) { font-size: 18px; animation-delay: -2.53s; } #rb .rz i:nth-child(3) { font-size: 23px; animation-delay: -1.27s; }
  @keyframes rbz { 0% { opacity: 0; transform: translate(0,8px) rotate(-8deg); } 20% { opacity: .95; } 70% { opacity: .8; } 100% { opacity: 0; transform: translate(20px,-40px) rotate(12deg); } }
  #rb .ryu { position: absolute; color: #f0508c; font-size: 20px; animation: rbyu 1.1s ease-out forwards; } @keyframes rbyu { 0% { opacity: 0; transform: translate(-50%,0) scale(.4); } 25% { opacity: 1; } 100% { opacity: 0; transform: translate(-50%,-48px) scale(1.15); } }
  #rbg { position: fixed; left: 0; top: 0; z-index: 16; max-width: min(230px, 62vw); border: 0; padding: 9px 13px; border-radius: 16px; background: var(--sheet); color: var(--ink); font: inherit; font-size: 14px; line-height: 1.35; text-align: left; box-shadow: 0 0 0 1px var(--line), 0 8px 24px rgba(20,24,40,.16); cursor: pointer; opacity: 0; visibility: hidden; transition: opacity .2s, visibility 0s .2s; }
  #rbg.bor { opacity: 1; visibility: visible; transition: opacity .2s; } #rbg b { display: block; font-size: 15px; }
  #rb.ust { z-index: ${OILA ? 55 : 65}; }
  .rbs { display: flex; flex-direction: column; min-height: 0; }
  .rbt0 { display: flex; align-items: center; gap: 10px; margin: 0 0 8px; } .rbj { flex: none; width: 92px; height: 92px; } .rbt0 p { margin: 0; padding: 10px 13px; border-radius: 16px 16px 16px 5px; background: var(--rbm); color: var(--ink); font-size: 14.5px; line-height: 1.4; }
  .rbb { display: flex; flex-direction: column; gap: 8px; max-height: 38vh; overflow-y: auto; overscroll-behavior: contain; } .rbb:empty { display: none; }
  .rbx { max-width: 88%; padding: 9px 13px; border-radius: 16px; font-size: 14.5px; line-height: 1.45; white-space: pre-line; overflow-wrap: anywhere; } .rbx.u { align-self: flex-end; background: var(--rbf); color: #fff; border-bottom-right-radius: 5px; } .rbx.r { align-self: flex-start; background: var(--rbm); color: var(--ink); border-bottom-left-radius: 5px; }
  .rbx button { display: block; min-height: 40px; margin: 8px 0 2px; padding: 8px 14px; border: 0; border-radius: 12px; background: var(--rbf); color: #fff; font: inherit; font-weight: 600; cursor: pointer; }
  .rbx.k i { display: inline-block; width: 7px; height: 7px; margin: 0 2px; border-radius: 50%; background: var(--rba); animation: rbk 1s infinite alternate; } .rbx.k i:nth-child(2) { animation-delay: .25s; } .rbx.k i:nth-child(3) { animation-delay: .5s; } @keyframes rbk { from { opacity: .25; } to { opacity: 1; } }
  .rbq { display: flex; flex-wrap: wrap; gap: 7px; margin: 10px 0 2px; } .rbq button { min-height: 40px; padding: 7px 13px; border: 1px solid var(--line); border-radius: 14px; background: var(--sheet); color: var(--ink); font: inherit; font-size: 14px; text-align: left; cursor: pointer; }
  .rbf { display: flex; gap: 8px; margin: 10px 0 0; } .rbf input { flex: 1; min-width: 0; min-height: 46px; padding: 0 14px; border: 1px solid var(--line); border-radius: 14px; background: var(--sheet); color: var(--ink); font: inherit; font-size: 16px; } .rbf button { flex: none; width: 48px; min-height: 46px; border: 0; border-radius: 14px; background: var(--rbf); color: #fff; font-size: 20px; cursor: pointer; } .rbf button:disabled { opacity: .45; }
  .rbs small { display: block; margin: 7px 2px 0; font-size: 12px; color: var(--ink-3); }
  .rbo { display: flex; align-items: center; justify-content: space-between; gap: 10px; width: 100%; min-height: 48px; margin: 10px 0 0; padding: 8px 12px; border: 1px solid var(--line); border-radius: 12px; background: var(--sheet); color: var(--ink); font: inherit; font-size: 14.5px; text-align: left; cursor: pointer; } .rbo b { font-weight: 600; } .rbo span { color: var(--ink-3); }
  @media (prefers-reduced-motion: reduce) { .rbx.k i { animation: none; } }`;
  document.head.append(st);
  const W = document.createElement("div"); W.id = "rb"; W.className = "yoq";
  W.innerHTML = `<img src="${JOY}${TUR}${QISH ? "_qish" : ""}.webp" alt="" draggable="false"><canvas aria-hidden="true" hidden></canvas><span class="rz" aria-hidden="true"><i>z</i><i>z</i><i>Z</i></span><button aria-label="Yordamçi robot. Savol beriş uçun bosing"></button>`;
  const G = document.createElement("button"); G.id = "rbg"; G.tabIndex = -1;
  document.body.append(W, G);
  const img = W.querySelector("img"), cv = W.querySelector("canvas"), B = W.querySelector("button");

  /* ---------- holat ---------- */
  let A3 = null, holat = "bosh", hT = 0, boshi = false, ochiq = xot("rbYoq") !== "1", uygT = 0, kutmoqda = false;
  const uxlaydi = () => holat === "uyqu";
  function qoy(h, ms) {
    clearTimeout(hT); holat = h;
    W.classList.toggle("uyq", h === "uyqu");
    B.setAttribute("aria-label", h === "uyqu" ? "Robot uxlayapti. Uyğotiş uçun bosing" : "Yordamçi robot. Savol beriş uçun bosing");
    if (A3) { A3.qoy(h); if (tinch.matches) A3.birdan(); }
    if (h !== "uyqu") jim();
    if (ms) hT = setTimeout(() => qoy(asosiy()), ms);
  }
  const asosiy = () => kutmoqda ? "oyla" : "bosh";

  /* ---------- qayerda turishi: yoq — test, dars va duelda ko'rinmaydi; chat — yordam oynasida; poy — ish sahifasida o'ng chetdan qarab turadi; sayr — uchib yuradi */
  const SAYR = ENG ? ["kurs", "lugat", "books", "friends"] : OILA ? ["today", "books", "goals", "stats", "kurs", "money", "spirit"] : ["today", "stats", "klass", "school", "kitob", "tt", "profil", "tools", "ish", "kids", "mentor", "sgr", "swork"];
  const band = () => OILA ? !!(ENG && S.tab === "duel" || S.tab === "lugat" && S.kView === "lgduel" || S.tab === "kurs" && (S.kMock || S.kDay || S.kView) || S.tab === "books" && (S.bkDuel || S.bkTab === "quiz")) : S.tab === "quiz" || html.classList.contains("hidedit");
  const YOZ = "input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=file]), textarea, select, [contenteditable=true]";
  const yozyapti = () => { const e = document.activeElement; return e && e.matches && e.matches(YOZ) && !e.closest(".rbs") ? e : null; };
  const joyi = () => document.querySelector(".rbs .rbj");
  function rejim() {
    if (!ochiq || !boshi || document.querySelector("#splash:not(.out), .slp")) return "yoq";
    if (joyi()) return "chat";
    if (band()) return "yoq";
    if (uxlaydi()) return "uyqu";
    return !SAYR.includes(bugunmi()) || yozyapti() || tinch.matches ? "poy" : "sayr";
  }
  const S_ = () => W.offsetWidth || 112;
  function maydon() {   // robot yuradigan joy: kontent ustuni, pastki menyu, klaviatura va sarlavha hisobga olinadi
    const v = window.visualViewport, h = v ? v.height + v.offsetTop : innerHeight, w = html.clientWidth;
    const q = $(OILA ? "#app" : "#view").getBoundingClientRect(), t = $(OILA ? "#nav" : ".dock"), r = t && t.getBoundingClientRect(), b = $(OILA ? ".hdr" : ".brand"), y = b ? b.getBoundingClientRect().bottom : 0;
    let past = h; if (r && r.height && r.width > w * .6 && r.top > h * .4) past = Math.min(h, r.top - 12);
    return { ch: Math.max(0, q.left - 16), on: Math.min(w, q.right + 16), te: Math.max(70, Math.min(170, y)), pa: past };
  }
  // nuqtada nima bor: tugma va maydonlarni to'sish yomon, matn — yomonroq emas, bo'sh joy — eng yaxshi
  const BOS = "button, a, label, summary, [role=button]";
  function tosiq(x, y) {
    const s = S_(); let n = 0;
    for (const [a, b] of [[0, 0], [-.22, -.2], [.22, -.2], [-.2, .2], [.2, .2], [0, -.32]]) {
      const e = document.elementFromPoint(x + a * s, y + b * s); if (!e) continue;
      const t = e.closest(BOS) || (getComputedStyle(e).cursor === "pointer" ? e : null), matn = [...e.childNodes].some((c) => c.nodeType === 3 && c.data.trim());
      n += e.closest(YOZ) ? 9 : t && t.offsetWidth < 170 ? 8 : (t ? 3 : 0) + (matn ? 3 : 0);
    }
    return n;
  }
  const P = { x: -80, y: 200 }, T = { x: 60, y: 240 }, V = { x: 0, y: 0 }; let olc = 1, olcT = 1, keyin = 0, chet = false, tez = 1, otir = false;
  // qishda qo'ngan joyida stulda o'tirib yeydi: 2 — yeydi, 1 — faqat o'tiradi, 0 — uchyapti
  const stulda = () => !QISH || !otir || oldR !== "sayr" || uxlaydi() || Math.hypot(T.x - P.x, T.y - P.y) > 10 || Math.hypot(V.x, V.y) > 14 ? 0 : ROZA ? 1 : 2;
  function joy(eng) {   // böş joylardan tasodifiy birini tanlaydi; hammasi band bölsa, çetdan möralab turadi
    const m = maydon(), s = S_(), L = [];
    B.style.pointerEvents = G.style.pointerEvents = "none";
    for (let i = 0; i < (eng ? 14 : 26); i++) {
      const x = m.ch + s * .36 + R() * Math.max(1, m.on - m.ch - s * .72), y = m.te + s * .4 + R() * Math.max(1, m.pa - m.te - s * .85);
      L.push([tosiq(x, y) + (Math.hypot(x - P.x, y - P.y) < s ? 3 : 0) + R() * 2, x, y]);
    }
    B.style.pointerEvents = G.style.pointerEvents = "";
    L.sort((a, b) => a[0] - b[0]);
    chet = L[0][0] > 9; otir = L[0][0] < 8 && R() < .75;   // kichik tugma ustida uzoq o'tirmaydi
    if (chet) { const ong = R() < .7; T.x = ong ? m.on - s * .12 : m.ch + s * .12; T.y = L[0][2]; } else { T.x = L[0][1]; T.y = L[0][2]; }
    tez = 1;
  }
  function poyJoy() {   // öng çetda, yozilayotgan joydan uzoqroqda
    const m = maydon(), s = S_(), e = yozyapti(), r = e && e.getBoundingClientRect(); let eng = 1e9, ey = m.pa - s * .5;
    B.style.pointerEvents = G.style.pointerEvents = "none";
    for (let y = m.pa - s * .45; y > m.te + s * .4; y -= s * .22) {
      const n = tosiq(m.on - s * .14, y) + tosiq(m.on - s * .3, y) / 2 + (r && y > r.top - s * .45 && y < r.bottom + s * .45 ? 12 : 0) + (m.pa - y) / 400;
      if (n < eng) { eng = n; ey = y; }
    }
    B.style.pointerEvents = G.style.pointerEvents = "";
    chet = true; T.x = m.on - s * .12; T.y = Math.max(ey, m.te); tez = 1.4;
  }
  function uyquJoy() {   // pastda, tugma (masalan «+ Vazifa») ustida uxlamaydi
    const m = maydon(), s = S_(), L = [];
    B.style.pointerEvents = "none";
    for (const [x, j] of [[m.on - s * .5, 0], [m.ch + s * .5, 1]]) for (const k of [0, .55, 1.1]) { const y = m.pa - s * (.34 + k); L.push([tosiq(x, y + s * .12) + j + k * 2, x, y]); }
    B.style.pointerEvents = ""; L.sort((a, b) => a[0] - b[0]); T.x = L[0][1]; T.y = L[0][2];
  }
  let oldR = "", oldN = "";
  function qaror(t) {
    const r = rejim(), n = bugunmi(), yangi = r !== oldR || n !== oldN;
    W.classList.toggle("yoq", r === "yoq"); W.classList.toggle("ust", r === "chat");
    if (yangi) { if (r === "chat" || r === "yoq") gapYop(); if (r === "chat" && uxlaydi()) { xot("rbUyqu", null); qoy("bosh"); } if (oldR && n !== oldN && r !== "yoq") setTimeout(() => ekranGapi(n), 1200); oldR = r; oldN = n; if (!uxlaydi() && !["salom", "xursand", "erka", "gap", "sovuq"].includes(holat)) qoy(asosiy()); }
    if (G.classList.contains("bor") && document.querySelector(OYNA)) gapYop();
    if (r === "yoq" || ushlab) return;
    olcT = 1;
    if (r === "chat") { const q = joyi().getBoundingClientRect(); T.x = q.left + q.width / 2; T.y = q.top + q.height / 2; olcT = q.width * 1.18 / S_(); tez = 3; chet = false; return; }
    if (r === "uyqu") { if (yangi || t > keyin) { uyquJoy(); keyin = t + 3000; } tez = 1; chet = false; return; }
    if (yangi || t > keyin) {
      if (G.classList.contains("bor") && !yangi) { keyin = t + 1500; return; }
      r === "poy" ? poyJoy() : joy(yangi);
      keyin = t + (r === "poy" ? 4000 : QISH && otir ? 20000 + R() * 8000 : 6500 + R() * 6500);
    }
  }
  addEventListener("resize", () => { keyin = 0; }); addEventListener("focusin", () => { keyin = 0; }); addEventListener("focusout", () => { keyin = 0; });

  /* ---------- gap pufagi ---------- */
  let gT = 0, gAmal = null, gVaqt = 0;
  function gap(bosh, matn, amal, ms = 5200) {
    if (uxlaydi() || ["yoq", "chat"].includes(rejim()) || document.querySelector(OYNA)) return;
    G.innerHTML = (bosh ? `<b>${esc(bosh)}</b>` : "") + esc(matn); gAmal = amal || null; gVaqt = Date.now();
    G.classList.add("bor"); gJoy(); clearTimeout(gT); gT = setTimeout(gapYop, ms);
  }
  function gapYop() { clearTimeout(gT); G.classList.remove("bor"); gAmal = null; }
  function gJoy() {
    const w = G.offsetWidth, h = G.offsetHeight, s = S_(), m = maydon();
    const chap = P.x > (m.ch + m.on) / 2;
    let x = chap ? P.x - s * .4 - w : P.x + s * .4, y = P.y - s * .3 - h / 2;
    if (x < m.ch + 8 || x + w > m.on - 8) { x = P.x - w / 2; y = P.y - s * .5 - h; if (y < m.te - 50) y = P.y + s * .44; }
    x = Math.max(m.ch + 8, Math.min(m.on - w - 8, x)); y = Math.max(8, Math.min(m.pa - h - 4, y));
    G.style.transform = `translate(${x}px,${y}px)`;
  }
  G.onclick = () => { const a = gAmal; gapYop(); haptic(); a ? a() : och(); };
  // har ekranda bir marta (ilova ochiq turganda), ikki gap orasi kamida 40 soniya
  const rol = () => ENG ? "english" : OILA ? "oila" : onbRole();
  const EG = ENG ? { kurs: "Bugungi dars sizni kutyapti", lugat: "Söz va grammatika darsliklari şu yerda", books: "Bugun neça bet öqidingiz?", friends: "Döstlaringizni taklif qiling, birga öqiş qiziq" } : OILA ? { books: "Bugun neça bet öqidingiz?", money: "Xarajatni darrov yozsangiz, esdan çiqmaydi", goals: "Maqsad, sana va retseptlar şu yerda", work: "Muddat qöysangiz, bot eslatib turadi", kurs: "Bugungi dars sizni kutyapti", stats: "Meni öçiriş yoki yoqiş Sozlamalarda" }
    : { stats: "Ösiş şu yerda körinadi", kitob: "Tugatilgan kitob uçun test ham bor", att: "Bemalol belgilang, men şu yerdaman", tools: "Hamma foydali vosita şu yerda", rep: "Word va Excel hisobot bot çatiga keladi", profil: "Meni öçiriş yoki yoqiş ham şu yerda", school: "Bölim topolmasangiz, mendan sörang" };
  const aytdi = new Set();
  function ekranGapi(n) { if (!EG[n] || aytdi.has(n) || bugunmi() !== n || Date.now() - gVaqt < 40000 || yozyapti()) return; aytdi.add(n); gap("", EG[n]); }
  const TASODIF = ["Savolingiz bölsa, ustimga bosing", "Meni silab köring", "Bosib tursangiz, uxlayman", "Ilovadan qanday foydalanişni tuşuntirib beraman"];
  let tN = 0;
  // qishda havoda turganda ahyonda sovqotib, qo'lini ishqalaydi
  if (QISH) setInterval(() => { if (!document.hidden && !tinch.matches && oldR === "sayr" && holat === "bosh" && !stulda() && !ushlab && R() < .4) qoy("sovuq", 2600); }, 9000);
  setInterval(() => { if (!document.hidden && rejim() === "sayr" && Date.now() - gVaqt > 90000 && tN < 4) gap("", TASODIF[tN++ % TASODIF.length]); }, 5000);

  /* ---------- yaxshi ish bajarilsa quvonadi: api() o'raladi (javob o'zgarmaydi) ---------- */
  const xomApi = window.api; let quvT = 0;
  if (typeof xomApi === "function") window.api = function (path, body) {
    const pr = xomApi.apply(this, arguments);
    try { const b = OILA ? body : body && body.method === "POST" && (body.body || {}); if (b) pr.then((d) => ishKor(path, b, d)).catch(() => {}); } catch (e) {}
    return pr;
  };
  function ishKor(path, b, d) {
    if (d && d.queued) return;
    const g = OILA ? (path === "/fapi/done" && b.done ? ["Barakalla!", "Yana bir iş bajarildi"] : path === "/fapi/lugat/done" ? ["Zör!", "Sözlar köpayyapti"] : null)
      : path === "/api/report" && b.submit ? ["Yuborildi!", "Bugungi iş uçun barakalla"] : /\/books\/\d+\/reached$/.test(path) ? ["Barakalla!", "Kitob öqiş davom etyapti"] : /\/ctasks\/\d+\/done$/.test(path) ? ["Bajarildi!", "Bitta topşiriq kamaydi"] : path === "/api/grades" || /\/attendance/.test(path) ? ["", "Saqlandi, rahmat"] : null;
    if (!g || Date.now() - quvT < 20000) return; quvT = Date.now();
    setTimeout(() => { if (uxlaydi() || ["yoq", "chat"].includes(rejim())) return; qoy("xursand", 2600); gap(g[0], g[1], null, 3600); }, 500);
  }

  /* ---------- uyqu tovuşi «uh-pişş»: faqat uxlatilganda, 8 nafas, past ovozda ---------- */
  let aC = null, aG = null, nQol = 0, nOld = 0, nBor = false;
  function jim() { if (aG) { try { aG.gain.setTargetAtTime(0, aC.currentTime, .05); } catch (e) {} aG = null; } }
  function tovush(c, chiq, t) {
    const n = c.createBuffer(1, c.sampleRate * 2, c.sampleRate), d = n.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = R() * 2 - 1;
    const shov = (f0, f1, q, t0, uz, kuch, hujum) => { const s = c.createBufferSource(), f = c.createBiquadFilter(), g = c.createGain(); s.buffer = n; f.type = "bandpass"; f.Q.value = q; f.frequency.setValueAtTime(f0, t0); f.frequency.linearRampToValueAtTime(f1, t0 + uz); g.gain.setValueAtTime(0, t0); g.gain.linearRampToValueAtTime(kuch, t0 + uz * hujum); g.gain.linearRampToValueAtTime(0, t0 + uz); s.connect(f).connect(g).connect(chiq); s.start(t0); s.stop(t0 + uz); return g; };
    const g = shov(340, 620, 2.2, t + .35, 1.25, 1.1, .7), lf = c.createOscillator(), lg = c.createGain(); lf.frequency.value = 24; lg.gain.value = .3; lf.connect(lg).connect(g.gain); lf.start(t + .5); lf.stop(t + 1.5);
    const o = c.createOscillator(), og = c.createGain(); o.frequency.setValueAtTime(210, t + 1.95); o.frequency.exponentialRampToValueAtTime(90, t + 2.04); og.gain.setValueAtTime(.5, t + 1.95); og.gain.exponentialRampToValueAtTime(.001, t + 2.05); o.connect(og).connect(chiq); o.start(t + 1.95); o.stop(t + 2.06);
    shov(3400, 2300, 1.1, t + 2, 1.25, .42, .14);
  }
  function nafasOl() {
    nBor = true; if (nQol <= 0 || rejim() === "yoq") return; nQol--;
    try { aC = aC || new (window.AudioContext || window.webkitAudioContext)(); aC.resume(); if (!aG) { aG = aC.createGain(); aG.gain.value = .2; aG.connect(aC.destination); } tovush(aC, aG, aC.currentTime + .02); } catch (e) {}
  }

  /* ---------- barmoq bilan muomala ---------- */
  let ushlab = false;
  function och() { if (rejim() === "yoq" || document.querySelector(OYNA)) return; suhbat(); }
  function uxlat() { xot("rbUyqu", "1"); nQol = 8; nBor = false; haptic(); gapYop(); qoy("uyqu"); }
  function uygot() { xot("rbUyqu", null); nQol = 0; haptic(); uygT = Date.now(); qoy("salom", 2600); keyin = performance.now() + 3500; if (rejim() !== "chat") gap("Uyğondim!", "Nima yordam kerak?", null, 3200); }
  {
    let x = 0, y = 0, yol = 0, yur = 0, bosT = 0, ish = false;
    const yurak = (a, b) => { const r = W.getBoundingClientRect(), h = document.createElement("span"); h.className = "ryu"; h.textContent = "♥"; h.style.left = (a - r.left) / olc + "px"; h.style.top = (b - r.top) / olc - 10 + "px"; W.append(h); setTimeout(() => h.remove(), 1100); };
    // sahifadagi «tortib yangilaş» va Telegram'ning pastga suriş imo-işorasi robotni silaganda işlamasin
    for (const t of ["touchstart", "touchmove"]) B.addEventListener(t, (e) => { e.stopPropagation(); if (t === "touchmove" && e.cancelable) e.preventDefault(); }, { passive: false });
    B.addEventListener("contextmenu", (e) => e.preventDefault());
    B.addEventListener("pointerdown", (e) => { if (e.button) return; ushlab = true; ish = false; yol = yur = 0; x = e.clientX; y = e.clientY; T.x = P.x; T.y = P.y; try { B.setPointerCapture(e.pointerId); } catch (q) {} clearTimeout(bosT); if (!uxlaydi()) bosT = setTimeout(() => { if (ushlab && !ish && rejim() !== "chat") { ish = true; uxlat(); } }, 800); });
    B.addEventListener("pointermove", (e) => {
      const r = W.getBoundingClientRect(); if (A3) A3.qara(Math.max(-1, Math.min(1, (e.clientX - r.left) / r.width * 2 - 1)), Math.max(-1, Math.min(1, 1 - (e.clientY - r.top) / r.height * 2)));
      if (!ushlab || uxlaydi()) return;
      yol += Math.hypot(e.clientX - x, e.clientY - y); x = e.clientX; y = e.clientY; if (yol < 16) return;
      clearTimeout(bosT); if (!ish) { ish = true; haptic(); gap("Voy, qanday yoqimli!", "Kayfiyatim kötarildi", null, 2600); }
      if (holat !== "erka") qoy("erka"); clearTimeout(hT); if (yol - yur > 55 && !tinch.matches) { yur = yol; yurak(x, y); }
    });
    const tugat = () => { clearTimeout(bosT); if (!ushlab) return; ushlab = false; keyin = Math.max(keyin, performance.now() + 2500); if (holat === "erka") hT = setTimeout(() => qoy(asosiy()), 1300); };
    B.addEventListener("pointerup", tugat); B.addEventListener("pointercancel", tugat);
    B.addEventListener("click", (e) => {
      e.stopPropagation(); if (ish) { ish = false; return; }
      if (uxlaydi()) return uygot();
      haptic(); if (rejim() === "chat") { qoy("salom", 2200); return; }
      const a = G.classList.contains("bor") && gAmal; gapYop(); a ? a() : och();
    });
  }

  /* ---------- bo'limga o'tish: ilovaning o'z tugmalari bosiladi, shuning uchun «orqaga» to'g'ri ishlaydi ---------- */
  const NOM = ENG ? { kurs: "Kurs", ustoz: "Ustoz", mock: "Mock imtihon", tree: "Maqsad daraxti", lugat: "Darsliklar", duel: "Duel", books: "Kitoblar", friends: "A'zolar", stats: "Profil", set: "Sozlamalar" } : OILA ? { today: "Bugun", spirit: "Ruhiyat", books: "Kitob", money: "Xarajat", shop: "Xarid röyxati", goals: "Maqsadlar", dates: "Sanalar", contacts: "Kontaktlar", recipes: "Oşxona", work: "Iş", kurs: "Kurs", stats: "Profil", set: "Sozlamalar" }
    : { today: "Bugun", stats: "Natija", kitob: "Kitob", tt: "Dars jadvali", school: "Maktab", profil: "Profil", fb: "Taklif va şikoyat", kids: "Farzandlarim", contest: "Musobaqa", klass: "Sinf", att: "Davomat", tools: "Vositalar", ish: "Iş", rep: "Hisobot", pos: "Lavozim", mentor: "Ustoz", swork: "Iş", sotuv: "Tölovlar", satt: "Davomat", sgr: "Baholar", sgrep: "Hisobot",
      par: "Ota-onalar", essay: "Inşo mavzulari", ehson: "Ehson hisobi", dates: "Sanalar", grades: "Haftalik baholar", lvl: "Daraja guruhlari", qmon: "Çoraklik monitoring", cwork: "Alohida işlaş", trip: "Sayohat", hlib: "Umumiy hujjatlar", dine: "Oşxona navbatçiligi", events: "Tadbirlar", clubs: "Töğaraklar", career: "Kasbga yönaltiriş", olymp: "Olimpiadalar", moves: "Kelgan-ketgan", topics: "Mavzular", hub: "Hisobotlar", audit: "Özgarişlar tarixi",
      ctask: "Topşiriqlar", meet: "Majlislar", todo: "Rejalarim", docs: "Hujjatlar", bus: "Avtobus", bcast: "Maktabga e'lon", inbox: "Murojaatlar", set: "Sozlamalar" };
  const menyuda = (k) => OILA ? TABS_ALL().some((t) => t[0] === k) : tabs().some((t) => t[0] === k);
  const ICH = ENG ? { ustoz: "kurs", mock: "kurs", tree: "kurs", stats: "kurs", set: "kurs" } : { shop: "money", goals: "goals", dates: "goals", contacts: "goals", recipes: "goals", set: "stats" };
  function bormi(k) {   // shu odamda shu bo'lim bormi
    if (!NOM[k]) return false; if (OILA) return menyuda(ICH[k] || k);
    if (menyuda(k)) return true; const r = rol();
    return r === "parent" ? ["fb", "kids", "contest"].includes(k) : r === "coord" ? !["fb", "kids", "bus", "bcast", "docs", "set", "inbox", "ctask", "meet", "todo"].includes(k) : r === "dir" && isAdm() && (SECS().some((x) => x.go === k) || k === "audit");
  }
  async function ot(k) {
    haptic(); closeSheet(); gapYop();
    if (OILA) {
      if (k === "set") return openSettings();
      if (k === "stats") return goProf();
      if (ENG) { S.kDay = S.kMock = S.kDuelM = null; S.kView = ["ustoz", "mock", "tree"].includes(k) ? k : null; if (k === "books") S.bkTab = S.bkBook = S.bkDuel = null; }
      if (ICH[k] === "goals") S.goSub = k; if (k === "shop") S.mSub = "shop"; if (k === "money") S.mSub = "exp"; if (k === "kurs") { S.kDay = S.kMock = S.kView = null; }
      S.tab = ICH[k] || k;
    } else if (menyuda(k)) { S.klView = S.schView = null; S.asPage = ""; S.sgLg = null; S.tab = k; }
    else if (rol() === "dir") { S.tab = "school"; await render(); return goSec(k); }
    else if (rol() === "coord") { S.tab = "tools"; await render(); const b = document.querySelector(`#view [data-hub="${k}"]`); if (b) b.click(); return; }
    else { if (k === "fb") S.fbAs = "parent"; if (k === "contest") S.contestFrom = "school"; S.tab = k; }
    await render(); scrollTo(0, 0);
  }

  /* ---------- yordam oynasi ---------- */
  const TAK = ["Taklif yoki şikoyatim bor", "Taklif va şikoyat bölimida yozing. Javob şu yerga va bot çatiga keladi.", "fb"], ESK = ["Ekran eski körinyapti", "Sahifaning eng tepasida turib pastga torting. Yordam bermasa, ilovani yopib qayta oçing.", ""];
  const SAVOL = { parent: [["Vazifani qanday yuboraman?", "Bugun bölimida farzandingiz bajargan işlarni belgilang, kitob öqigan bölsa betini kiriting. Keyin pastdagi «Guruhga yuboriş» tugmasini bosing. Muddat tugaguniça tuzatib, qayta yuborsa böladi.", "today"], ["Yana bir farzand qöşmoqçiman", "Avval sinf guruhidagi «Vazifalarni belgilaş» tugmasini bosing. Keyin Farzandlarim sahifasida uni tanlang, koordinator tasdiqlaydi.", "kids"], ["Baho va ösişni qayerdan köraman?", "Natija bölimida kunlar va oylar böyiça ösiş turadi. Töliq öquvçi kartasi Profilda.", "stats"], TAK, ESK],
    coord: [["Davomatni qanday belgilayman?", "Davomat bölimida kelmagan va keçikkan öquvçilarni belgilab, yuboring. Buni har kuni qiliş kerak.", "att"], ["Ota-onalarga e'lon yubormoqçiman", "Vositalar içidagi Ota-onalar bölimida e'lon va sörovnomalar bor. Kim öqigani ham körinadi.", "par"], ["Excel hisobotni qayerdan olaman?", "Hisobotlar sahifasida bölim va davrni tanlang. Fayl bot çatiga keladi.", "hub"], ["Öquvçini boşqa sinfga ötkaziş", "Sinf bölimida öquvçilar röyxatini oçing, öquvçi yonidagi ✎ ni bosib 🔀 ni tanlang.", "klass"], ["Xato qildim, qanday qaytaraman?", "Özgarişlar tarixida kim nima qilgani turadi, şu yerdan tiklaş mumkin.", "audit"], ESK],
    dir: [["Meni qanday işlar kutyapti?", "Maktab sahifasi tepasidagi «Sizni kutmoqda» qismida tasdiq kutayotgan hamma iş turadi.", "school"], ["Hisobotni qayerdan olaman?", "Hisobot bölimida umumiy natija, davomat, kitobxonlik va Word, Excel fayllar bor. Fayl bot çatiga keladi.", "rep"], ["Yangi koordinator qöşmoqçiman", "Lavozim bölimida kerakli lavozimni tanlab, odamni qöşing.", "pos"], ["Topşiriq bermoqçiman", "Topşiriqlar bölimida yangi topşiriq yozib, koordinatorlarni va muddatni tanlang.", "ctask"], ["Xato qildim, qanday qaytaraman?", "Özgarişlar tarixida kim nima qilgani turadi, şu yerdan tiklaş mumkin.", "audit"], ESK],
    mentor: [["Kitobni qanday tasdiqlayman?", "Ustoz bölimida tugatilgan kitoblar turadi. Öquvçi bilan gaplaşib, ✅ tasdiqlang, 🔁 qayta öqişni sörang yoki ❌ rad eting.", "mentor"], ESK],
    seller: [["Tölovni qanday belgilayman?", "Tölovlar bölimida ✅ töladi, ❌ tölamadi degani. Qisman tölagan bölsa, ismini bosib summani yozing.", "sotuv"], ["Kim darsga kelmaganini köriş", "Davomat bölimida hamma sinflar bir joyda.", "satt"], ESK],
    subj: [["Bahoni qanday qöyaman?", "Baholar bölimida guruhingizni oçing, har öquvçiga uy vazifasi va dars uçun 2 dan 5 gaça baho qöyib, «Saqlaş»ni bosing.", "sgr"], ["Hisobot qayerda?", "Hisobot bölimida hafta, oy, çorak va yil böyiça örtaça baholar va Excel bor.", "sgrep"], ESK],
    oila: [["Vazifa qanday qöşiladi?", "Bugun bölimida qöşiş tugmasini bosing, vaqt bersangiz bot eslatadi.", "today"], ["Xarajatni qanday yozaman?", "Xarajat bölimida summani kiriting. Köp takrorlanadigan xarajat uçun tez tugma yasasa böladi.", "money"], ["Pastki menyuni özgartirmoqçiman", "Sozlamalarda «Pastki menyuni sozlaş» bor: tartib, nom va belgini özgartirasiz.", "set"], ["Ma'lumotlarimni saqlab olmoqçiman", "Sozlamalarda «Zaxira (Excel)» tugmasini bosing, fayl bot çatiga keladi.", "set"], ESK],
    english: [["Darsni qanday boşlayman?", "Kurs bölimida bugungi dars turadi: lüğat, grammatika, öqiş, tinglaş, yoziş va gapiriş. Bölaklarni ketma-ket bajarsangiz, natija özi saqlanadi.", "kurs"], ["Tuşunmagan savolimni kimdan söray?", "Kurs bölimidagi Ustozga ingliz tili böyiça savol bering, u tuşuntirib, maşq ham beradi.", "ustoz"], ["Söz yodlaş uçun nima bor?", "Darsliklar bölimida söz va grammatika kitoblari unitlarga bölingan. Öqigan sözlaringiz takrorlaş uçun qaytib turadi.", "lugat"], ["Natijalarimni qayerdan köraman?", "Kurs bölimidagi maqsad daraxtida bosqiçlar, haftalar va bölimlar böyiça natijangiz bor.", "tree"], ["Döst bilan musobaqalaşmoqçiman", "Duel bölimida a'zolardan birini tanlab, unga duel yuboring.", "duel"], ESK] };
  const CH = { L: [], rol: "", koz: 0 };
  function suhbat() {
    const r = rol(); if (CH.rol !== r) { CH.L = []; CH.rol = r; }
    const ism = String(OILA ? S.me.name || "" : (S.me.user || {}).name || "").trim().split(/\s+/)[0];
    const ichi = `<div class="rbs"><div class="rbt0"><div class="rbj"></div><p>Salom${ism ? ", " + esc(ism) : ""}! Ilovadan qanday foydalanişni sörang, tuşuntirib beraman.</p></div>
      <div class="rbb" id="rbB" role="log" aria-live="polite"></div><div class="rbq" id="rbQ"></div>
      <form class="rbf" id="rbF"><input id="rbI" maxlength="300" placeholder="Savolingizni yozing" aria-label="Savolingiz" autocomplete="off" enterkeyhint="send"><button aria-label="Yuboriş">➤</button></form>
      <small>Yozgan savolingizga bepul AI javob beradi, u xato qilişi mumkin. Ism va telefon raqam yozmang.</small></div>`;
    OILA ? sheet(`<h3>Yordamçi robot<button data-close aria-label="Yopiş">✕</button></h3>${ichi}`, { full: false }) : sheetOpen("Yordamçi robot", ichi);
    $(".rbs").parentElement.style.maxHeight = "92vh"; qoy("salom", 1800);
    $("#rbF").onsubmit = (e) => { e.preventDefault(); const q = $("#rbI").value.trim(); if (q.length < 2 || kutmoqda) return; $("#rbI").value = ""; sora(q); };
    chiz();
  }
  function chiz() {
    const b = $("#rbB"); if (!b) return;
    b.innerHTML = CH.L.map(([u, t, go]) => `<div class="rbx ${u ? "u" : "r"}">${esc(t)}${go && bormi(go) ? `<button data-rbgo="${go}">${esc(NOM[go])} bölimini oçiş</button>` : ""}</div>`).join("") + (kutmoqda ? `<div class="rbx r k" aria-label="Javob yozilyapti"><i></i><i></i><i></i></div>` : "");
    b.querySelectorAll("[data-rbgo]").forEach((x) => x.onclick = () => ot(x.dataset.rbgo));
    b.scrollTop = 1e6;
    const L = SAVOL[CH.rol] || [ESK], q = $("#rbQ"), kor = CH.L.length ? L.filter((s) => !CH.L.some((x) => x[1] === s[0])).slice(0, 2) : L;
    q.innerHTML = kor.map((s) => `<button data-rbs="${L.indexOf(s)}">${esc(s[0])}</button>`).join("");
    q.querySelectorAll("[data-rbs]").forEach((x) => x.onclick = () => { const s = L[+x.dataset.rbs]; haptic(); CH.L.push([1, s[0]], [0, s[1], s[2]]); chiz(); gapir(s[1]); });
    const y = $("#rbF button"); if (y) y.disabled = kutmoqda;
  }
  const gapir = (t) => { if (!uxlaydi()) qoy("gap", Math.min(5000, 900 + t.length * 28)); };
  async function sora(q) {
    const h = []; for (let i = 0; i + 1 < CH.L.length; i += 2) if (CH.L[i][0] && !CH.L[i + 1][0] && !CH.L[i + 1][3]) h.push([CH.L[i][1], CH.L[i + 1][1]]);
    haptic(); CH.L.push([1, q]); kutmoqda = true; qoy("oyla"); chiz(); let j;
    try {
      if (DEMO) { await new Promise((r) => setTimeout(r, 700)); j = [0, "Namuna rejimida AI işlamaydi. Telegram içida oçsangiz, savolingizga javob beraman.", "", 1]; }
      else {
        const ac = new AbortController(), tm = setTimeout(() => ac.abort(), 45000);
        try {
          const r = await fetch(OILA ? "/fapi/robot" : "/api/robot", { method: "POST", headers: { "Content-Type": "application/json", "X-Init-Data": tg.initData }, body: JSON.stringify({ q, h: h.slice(-2), rol: CH.rol }), signal: ac.signal });
          const d = await r.json().catch(() => ({})); j = r.ok && d.a ? [0, d.a, d.go] : [0, d.error || "Hozir javob bera olmadim. Birozdan keyin yana sörang.", "", 1];
        } finally { clearTimeout(tm); }
      }
    } catch (e) { j = [0, "Aloqa bölmadi. Internetni tekşirib, yana sörang.", "", 1]; }
    kutmoqda = false; CH.L.push(j); if (CH.L.length > 40) CH.L.splice(0, 2); if ($("#rbB")) { chiz(); gapir(j[1]); } else qoy("bosh");
  }

  /* ---------- harakat sikli ---------- */
  let oldT = 0, qT = 0, chT = 0, yurar = false;
  const yur = () => { if (!yurar) { yurar = true; requestAnimationFrame(kadr); } };
  function kadr(t) {
    if (!ochiq) { yurar = false; return; }
    requestAnimationFrame(kadr);
    if (document.hidden || !boshi) { oldT = t; return; }
    const dt = Math.min((t - oldT) / 1000, .05); oldT = t; if (dt <= 0) return;
    if (t > qT) { qT = t + (oldR === "chat" ? 30 : 180); qaror(t); }
    if (oldR === "yoq") { jim(); return; }
    // prujinali uçiş, tezligi çeklangan
    const dx = T.x - P.x, dy = T.y - P.y, s = S_(), mx = (oldR === "chat" ? 2600 : 330) * (s / 112) * tez, l = Math.hypot(dx, dy);
    if (tinch.matches || oldR === "chat" && l < 60 && Math.abs(olcT - olc) < .05) { P.x = T.x; P.y = T.y; V.x = V.y = 0; }
    else { const hv = Math.min(mx, l * 2.6) / (l || 1), q = 1 - Math.exp(-dt * (oldR === "chat" ? 9 : 3.4)); V.x += (dx * hv - V.x) * q; V.y += (dy * hv - V.y) * q; P.x += V.x * dt; P.y += V.y * dt; }
    olc += (olcT - olc) * (tinch.matches ? 1 : 1 - Math.exp(-dt * 7));
    W.style.transform = `translate(${P.x.toFixed(1)}px,${P.y.toFixed(1)}px) scale(${olc.toFixed(3)})`;
    if (G.classList.contains("bor")) gJoy();
    if (!A3) return;
    const uchar = Math.hypot(V.x, V.y) > 12;
    if (t < chT) return; chT = t + (uchar || ushlab ? 14 : 30);   // turganda ~30 kadr, uçganda töliq
    const d = Math.min((t - (kadr.o || t)) / 1000, .06); kadr.o = t;
    if (tinch.matches) return;
    A3.uch(Math.max(-1, Math.min(1, V.x / 330)), Math.max(-1, Math.min(1, -V.y / 330)));
    if (!ushlab) { const e = oldR === "poy" && yozyapti(), r = e && e.getBoundingClientRect(), m = html.clientWidth;   // poylaganda yozilayotgan joyga qaraydi
      A3.qara(r ? Math.max(-1, Math.min(1, (r.left + r.width / 2 - P.x) / m * 2)) : chet ? (P.x > m / 2 ? -.7 : .7) : Math.sin(t / 2600) * .5, r ? Math.max(-1, Math.min(1, (P.y - r.top - r.height / 2) / 260)) : 0); }
    A3.stul(stulda()); A3.qadam(d);
    const n = A3.nafas(); if (uxlaydi() && (n < nOld || !nBor)) nafasOl(); nOld = n;
  }
  function olcham() { if (A3) A3.olcham(S_(), Math.min(3, (devicePixelRatio || 1) * (S_() < 130 ? 1.3 : 1))); }
  addEventListener("resize", olcham); new MutationObserver(olcham).observe(html, { attributes: true, attributeFilter: ["class"] });
  let yuk = false;
  function yukla3d() {
    if (yuk || !ochiq || navigator.deviceMemory && navigator.deviceMemory <= 1) return; yuk = true;
    const s = document.createElement("script"); s.src = JOY + "robot3d.js?v=" + V3; s.onload = async () => {
      let ket = false; cv.addEventListener("webglcontextlost", (e) => { e.preventDefault(); ket = true; A3 = null; cv.hidden = true; img.hidden = false; });
      try { const a = await ROBOT3D.yarat(cv, TUR, QISH); if (ket) return; A3 = a; } catch (e) { return; }
      A3.qoy(holat); A3.birdan(); cv.hidden = false; img.hidden = true; olcham(); if (holat === "bosh") qoy("salom", 2400);
    }; document.head.append(s);
  }

  /* ---------- yoqish / o'chirish: maktab — Profil, oila — Sozlamalar (alifbo tanlovi ostida) ---------- */
  function tugma() {
    if ($("#rbO")) return;
    const a = OILA ? document.querySelector("#sheet [data-alpha]") : document.querySelector("#view .pfalpha"); if (!a) return;
    const joyi_ = OILA ? a.closest(".seg").nextElementSibling || a.closest(".seg") : a, b = document.createElement("button"); b.id = "rbO"; b.className = "rbo";
    const yoz = () => { b.innerHTML = `<b>🤖 Yordamçi robot</b><span>${ochiq ? "Yoqilgan" : "Öçirilgan"}</span>`; b.setAttribute("aria-pressed", ochiq); }; yoz(); joyi_.after(b);
    b.onclick = () => { ochiq = !ochiq; xot("rbYoq", ochiq ? null : "1"); haptic(); gapYop(); if (ochiq) { xot("rbUyqu", null); yukla3d(); qoy("salom", 2400); yur(); } else { jim(); W.classList.add("yoq"); oldR = ""; } yoz(); };
  }
  setInterval(tugma, 400);

  /* ---------- ishga tushish: ilova ochilgach, uni sekinlashtirmasdan ---------- */
  function salom() {
    if (rejim() !== "sayr") return;
    const ism = String(OILA ? S.me.name || "" : (S.me.user || {}).name || "").trim().split(/\s+/)[0], bosh = ism ? `Salom, ${ism}!` : "Salom!", yangi = !xot("rbKor"); xot("rbKor", "1");
    const p = !OILA && rol() === "dir" && S.me.pending && S.me.pending.total;
    if (yangi) return gap(bosh, "Men yordamçi robotman. Bosing, silang yoki bosib turing", null, 7000);
    if (p) return gap(bosh, `Sizni ${p} ta iş kutyapti`, () => ot("school"), 6500);
    if (!OILA && rol() === "parent" && S.tab === "today" && S.report && !S.report.submitted_at && !S.me.locked && S.me.deadline) return gap(bosh, `Bugungi vazifalarni soat ${S.me.deadline} gaça yuboring`, null, 6500);
    gap(bosh, "Savol bölsa, ustimga bosing", null, 5000);
  }
  const kut = setInterval(() => {
    if (!S.me || document.querySelector("#splash:not(.out)") || !$(OILA ? "#app" : "#view").children.length) return; clearInterval(kut);
    if (!OILA && !roles().length) return;
    setTimeout(() => {
      const m = maydon(); P.x = m.on + 80; P.y = m.te + 120; boshi = true;
      if (xot("rbUyqu")) { qoy("uyqu"); uyquJoy(); P.x = T.x; P.y = T.y; }
      W.classList.add("bor"); if (ochiq) { yur(); setTimeout(yukla3d, 700); setTimeout(salom, 2800); }
    }, 1200);
  }, 250);
})();
