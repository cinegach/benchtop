// BenchTOP feature animations: an illustrative editor window that BenchTOP drives.
// Each scene builds into a 1280x720 stage scaled to fit, plays when visible, and loops.
(() => {
  const W = 1280, H = 720;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const rng = (seed) => () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  const SPRING = "cubic-bezier(.2,1.3,.35,1)", EASE = "cubic-bezier(.2,.8,.2,1)";

  const css = `
  .bt-stage{position:absolute;left:0;top:0;width:${W}px;height:${H}px;transform-origin:0 0;font-family:Outfit,system-ui,sans-serif;color:#e8ebf1;overflow:hidden;background:#0d0e12}
  .bt-stage *{box-sizing:border-box}
  .cam{position:absolute;left:0;top:0;width:${W}px;height:${H}px;transform-origin:0 0;will-change:transform}
  .ed-top{position:absolute;left:0;right:0;top:0;height:44px;background:#17181d;border-bottom:1px solid #26272e;display:flex;align-items:center;padding:0 16px;gap:10px;font-size:13px;color:#9aa0ab}
  .ed-dots{display:flex;gap:7px;margin-right:10px}.ed-dots i{width:11px;height:11px;border-radius:50%;background:#3a3b42}
  .ed-tc{margin-left:auto;font-family:JB,monospace;color:#d6d9e0;font-size:14px;letter-spacing:.04em}
  .ed-viewer{position:absolute;left:250px;top:62px;width:520px;height:292px;background:#000;border:1px solid #26272e;overflow:hidden}
  .ed-viewer img{width:100%;height:100%;object-fit:cover;display:block}
  .ed-pool{position:absolute;left:16px;top:62px;width:216px;height:292px;background:#141519;border:1px solid #23242a;border-radius:6px;padding:10px;display:grid;grid-template-columns:1fr 1fr;gap:8px;align-content:start}
  .ed-pool b{display:block;aspect-ratio:16/9;border-radius:4px;background:#22242b center/cover}
  .ed-tl{position:absolute;left:0;right:0;top:372px;bottom:0;background:#121317;border-top:1px solid #26272e}
  .ed-tabs{height:34px;display:flex;align-items:flex-end;gap:2px;padding-left:96px;border-bottom:1px solid #23242a}
  .ed-tab{font-size:12.5px;padding:8px 14px;border-radius:6px 6px 0 0;background:#191a1f;color:#8a8f99;white-space:nowrap}
  .ed-tab.on{background:#202128;color:#e8ebf1}
  .ed-ruler{position:absolute;left:96px;right:16px;top:34px;height:24px;font-family:JB,monospace;font-size:10.5px;color:#6c717c;border-bottom:1px solid #23242a}
  .ed-ruler span{position:absolute;top:6px}
  .ed-track{position:absolute;left:0;right:16px;height:100px;display:flex}
  .ed-head{width:96px;flex:none;display:flex;align-items:center;padding-left:16px;font-size:12px;color:#8a8f99;font-family:JB,monospace;border-right:1px solid #23242a;background:#15161a}
  .ed-lane{position:relative;flex:1;display:flex;overflow:hidden;padding:6px 0}
  .seg{position:relative;height:100%;overflow:hidden;flex:none;transition:width .9s ${SPRING}}
  .seg .in{position:absolute;inset:0 1px;border-radius:4px}
  .v .seg .in{background:linear-gradient(180deg,#3d5a8a,#2f4a76);border:1px solid #5272a8}
  .v .seg .in::after{content:"";position:absolute;left:4px;top:4px;bottom:4px;width:56px;border-radius:2px;background:var(--th) center/cover;opacity:.9}
  .a .seg .in{background:#1f4a3c;border:1px solid #2f6b56}
  .a .seg svg{position:absolute;inset:6px 2px;width:calc(100% - 4px);height:calc(100% - 12px)}
  .seg .flag{position:absolute;inset:0 1px;border-radius:4px;background:rgba(255,92,122,.0);transition:background .25s}
  .seg.hit .flag{background:rgba(255,92,122,.38);box-shadow:inset 0 0 0 1px rgba(255,120,140,.8)}
  .sweep{position:absolute;top:0;bottom:0;width:2px;background:#5fd2ff;box-shadow:0 0 16px #00aeef;opacity:0}
  .playhead{position:absolute;top:34px;bottom:0;width:2px;background:#ff4d5e;left:96px;z-index:3}
  .playhead::before{content:"";position:absolute;top:0;left:-6px;border:7px solid transparent;border-top-color:#ff4d5e}
  .bt-card{position:absolute;right:22px;top:58px;width:404px;border-radius:18px;padding:18px;background:rgba(14,16,28,.82);border:1px solid rgba(95,210,255,.28);
    box-shadow:0 30px 80px -20px rgba(0,0,0,.8),0 0 0 1px rgba(0,0,0,.4),0 0 60px -20px rgba(0,174,239,.45);backdrop-filter:blur(14px);z-index:5}
  .bt-h{display:flex;align-items:center;gap:10px;margin-bottom:14px}.bt-h img{height:14px}.bt-h .t{margin-left:auto;font-size:11px;letter-spacing:.16em;text-transform:uppercase;color:#8a93a3}
  .bt-title{font-size:22px;font-weight:600;letter-spacing:-.01em;margin-bottom:14px}
  .bt-seg{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;padding:4px;border-radius:12px;background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08);margin-bottom:14px}
  .bt-seg span{text-align:center;font-size:13px;padding:8px 0;border-radius:9px;color:#8a93a3}
  .bt-seg span.on{background:#1e2a3a;color:#e8ebf1;box-shadow:inset 0 0 0 1px rgba(95,210,255,.35)}
  .bt-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-bottom:14px}
  .bt-stat{padding:10px 12px;border-radius:12px;background:rgba(255,255,255,.03);border:1px solid rgba(255,255,255,.08)}
  .bt-stat label{display:block;font-size:9.5px;letter-spacing:.16em;text-transform:uppercase;color:#8a93a3;margin-bottom:4px}
  .bt-stat b{font-family:JB,monospace;font-weight:500;font-size:19px}
  .bt-stat b.c{color:#5fd2ff}
  .bt-btns{display:grid;grid-template-columns:1fr 1fr;gap:10px}
  .bt-btn{text-align:center;font-size:14.5px;font-weight:500;padding:12px 0;border-radius:12px;border:1px solid rgba(255,255,255,.12);background:rgba(255,255,255,.03);transition:transform .35s ${SPRING},box-shadow .5s,background .2s,outline-color .3s;outline:2px solid transparent}
  .bt-btn.p{background:linear-gradient(180deg,#36c6ff,#00a2e4);color:#02121c;border-color:transparent;box-shadow:0 8px 24px -8px rgba(0,174,239,.8)}
  .bt-btn.press{transform:scale(.94)}
  .bt-toast{position:absolute;left:50%;top:330px;transform:translate(-50%,12px);opacity:0;padding:10px 16px;border-radius:999px;font-size:13.5px;background:rgba(10,40,30,.9);border:1px solid rgba(79,224,166,.5);color:#9ff0cf;z-index:6;transition:opacity .35s,transform .6s ${SPRING};white-space:nowrap}
  .bt-toast.on{opacity:1;transform:translate(-50%,0)}
  .cursor{position:absolute;left:0;top:0;width:26px;height:26px;z-index:9;pointer-events:none;filter:drop-shadow(0 3px 6px rgba(0,0,0,.6))}
  .cursor::before,.cursor::after{content:"";position:absolute;left:-22px;top:-22px;width:44px;height:44px;border-radius:50%;opacity:0}
  .cursor::after{border:3px solid #5fd2ff;box-shadow:0 0 18px #00aeef}
  .cursor::before{background:radial-gradient(circle,rgba(95,210,255,.55),rgba(95,210,255,0) 70%)}
  .cursor.click::after{animation:btclick .7s ${EASE}}
  .cursor.click::before{animation:btglow .7s ${EASE}}
  @keyframes btclick{0%{opacity:1;transform:scale(.3)}100%{opacity:0;transform:scale(1.9)}}
  @keyframes btglow{0%{opacity:1;transform:scale(.5)}100%{opacity:0;transform:scale(1.6)}}
  .bt-btn.press{transform:scale(.92);box-shadow:0 0 0 4px rgba(95,210,255,.55),0 0 40px rgba(0,174,239,.9)!important;outline:2px solid #9eeaff;outline-offset:3px}
  .bt-btn.lit{box-shadow:0 0 0 3px rgba(95,210,255,.35),0 0 30px rgba(0,174,239,.6)}
  .bt-cap{position:absolute;left:22px;bottom:18px;font-size:11px;letter-spacing:.14em;text-transform:uppercase;color:rgba(255,255,255,.35);z-index:4}
  `;
  const style = el("style"); style.textContent = css; document.head.appendChild(style);

  const CURSOR = `<svg class="cursor" viewBox="0 0 24 24"><path d="M4 2l15 9.5-6.6 1.6 3.9 7.4-3 1.5-3.9-7.5L4 19z" fill="#fff" stroke="#0b0d14" stroke-width="1.4" stroke-linejoin="round"/></svg>`;

  function frame(root) {
    const st = el("div", "bt-stage");
    st.innerHTML = `<div class="cam">
      <div class="ed-top"><span class="ed-dots"><i></i><i></i><i></i></span><span>Coffee Shop Doc</span><span style="color:#5a5f69">·</span><span>Edit</span><span class="ed-tc">01:00:00:00</span></div>
      <div class="ed-pool"></div>
      <div class="ed-viewer"><img alt=""></div>
      <div class="ed-tl"></div>
      ${CURSOR}</div>
      <div class="bt-cap">Illustration · BenchTOP with DaVinci Resolve Studio</div>`;
    root.appendChild(st);
    const fit = () => { st.style.transform = `scale(${root.clientWidth / W})`; root.style.height = (root.clientWidth * H / W) + "px"; };
    fit(); new ResizeObserver(fit).observe(root);
    return st;
  }

  function cursorCtl(st) {
    const c = st.querySelector(".cursor");
    let pos = [1180, 680];
    c.style.transform = `translate(${pos[0]}px,${pos[1]}px)`;
    return {
      async to(x, y, ms = 900) {
        c.animate([{ transform: `translate(${pos[0]}px,${pos[1]}px)` }, { transform: `translate(${x}px,${y}px)` }], { duration: ms, easing: EASE, fill: "forwards" });
        pos = [x, y]; await sleep(ms);
      },
      async click(btn) {
        c.classList.remove("click"); void c.offsetWidth; c.classList.add("click");
        if (btn) { btn.classList.add("press", "lit"); await sleep(220); btn.classList.remove("press"); setTimeout(() => btn.classList.remove("lit"), 900); }
        await sleep(300);
      },
    };
  }

  // slow, eased camera moves: focus a point at a zoom, never showing past the frame edge
  function camCtl(st) {
    const c = st.querySelector(".cam");
    let cur = "translate(0px,0px) scale(1)";
    const tf = (fx, fy, z) => {
      const tx = Math.min(0, Math.max(W - z * W, W / 2 - z * fx)), ty = Math.min(0, Math.max(H - z * H, H / 2 - z * fy));
      return `translate(${tx}px,${ty}px) scale(${z})`;
    };
    return {
      move(fx, fy, z, ms = 2000) { const to = tf(fx, fy, z); c.animate([{ transform: cur }, { transform: to }], { duration: ms, easing: "cubic-bezier(.65,0,.35,1)", fill: "forwards" }); cur = to; },
      pan(fx, fy, z) { const to = tf(fx, fy, z); c.getAnimations().forEach((a) => a.cancel()); c.style.transform = to; cur = to; },
      reset() { c.style.transform = ""; cur = "translate(0px,0px) scale(1)"; c.getAnimations().forEach((a) => a.cancel()); },
    };
  }

  const count = async (node, to, ms, fmt = (v) => Math.round(v)) => {
    const t0 = performance.now();
    return new Promise((res) => { const f = (t) => { const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 3); node.textContent = fmt(to * e); k < 1 ? requestAnimationFrame(f) : res(); }; requestAnimationFrame(f); });
  };
  const tcode = (sec) => { const m = Math.floor(sec / 60), s = Math.floor(sec % 60), f = Math.floor((sec % 1) * 24); return `01:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}:${String(f).padStart(2, "0")}`; };
  const mins = (v) => `${Math.floor(v / 60)}:${String(Math.round(v % 60)).padStart(2, "0")}`;
  const mmss = (s) => `0:${String(Math.round(s)).padStart(2, "0")}`;

  // ---------- Silence Cutter ----------
  function silence(root) {
    const st = frame(root);
    st.querySelector(".ed-viewer img").src = "img/closeup-graded.jpg";
    st.querySelector(".ed-pool").innerHTML = ["closeup-graded", "wide-graded", "closeup-graded", "wide-graded"].map((n) => `<b style="background-image:url(img/${n}.jpg)"></b>`).join("");
    const tl = st.querySelector(".ed-tl");
    tl.innerHTML = `<div class="ed-tabs"><span class="ed-tab on" id="t1">Interview Assembly v3</span></div>
      <div class="ed-ruler"></div>
      <div class="ed-track v" style="top:62px"><div class="ed-head">V1</div><div class="ed-lane"></div></div>
      <div class="ed-track a" style="top:170px"><div class="ed-head">A1</div><div class="ed-lane"><i class="sweep"></i></div></div>
      <i class="playhead"></i>`;
    st.querySelector(".cam").insertAdjacentHTML("beforeend", `
      <div class="bt-card">
        <div class="bt-h"><img src="img/wordmark-solid.svg" alt="BenchTOP"><span class="t">Live · Studio</span></div>
        <div class="bt-title">Silence Cutter</div>
        <div class="bt-seg"><span>Tight</span><span class="on">Natural</span><span>Gentle</span></div>
        <div class="bt-stats"><div class="bt-stat"><label>Cuts</label><b class="c" data-k="cuts">0</b></div><div class="bt-stat"><label>Removed</label><b data-k="rm">0:00</b></div><div class="bt-stat"><label>Length</label><b data-k="len">0:00</b></div></div>
        <div class="bt-btns"><div class="bt-btn" data-b="an">Analyze</div><div class="bt-btn p" data-b="cut">Cut</div></div>
      </div>
      <div class="bt-toast">Built “Interview Assembly v3 - Cut” next to your edit</div>`);

    // speech and pause lengths, in seconds; pauses are what gets cut
    const plan = [9, 2.2, 7, 1.6, 11, 2.8, 6, 1.4, 8, 3.1, 10, 1.8, 7.5, 2.4, 9, 1.9, 6.3];
    const total = plan.reduce((a, b) => a + b, 0);
    const lanes = st.querySelectorAll(".ed-lane");
    const thumbs = ["closeup-graded", "wide-graded"];
    const r = rng(7);
    const segs = plan.map((d, i) => {
      const silent = i % 2 === 1;
      const pair = [0, 1].map((t) => {
        const s = el("div", "seg" + (silent ? " sil" : ""));
        s.style.width = (d / total) * 100 + "%";
        s.dataset.w = (d / total) * 100;
        const inner = el("div", "in");
        if (t === 0) inner.style.setProperty("--th", `url(img/${thumbs[Math.floor(i / 2) % 2]}.jpg)`);
        else {
          const n = Math.max(6, Math.round(d * 9)); let p = "";
          for (let k = 0; k < n; k++) { const amp = silent ? 0.04 + r() * 0.06 : 0.18 + Math.pow(r(), 0.7) * 0.8; const x = (k + 0.5) / n * 100; p += `M${x} ${50 - amp * 46}V${50 + amp * 46}`; }
          inner.innerHTML = `<svg viewBox="0 0 100 100" preserveAspectRatio="none"><path d="${p}" stroke="#7fe0b4" stroke-width="${Math.min(1.2, 60 / n)}" vector-effect="non-scaling-stroke" fill="none" opacity=".9"/></svg>`;
        }
        s.appendChild(inner); s.appendChild(el("i", "flag"));
        lanes[t].insertBefore(s, t === 1 ? lanes[t].querySelector(".sweep") : null);
        return s;
      });
      return { silent, d, pair };
    });
    tl.querySelector(".ed-ruler").innerHTML = Array.from({ length: Math.floor(total / 15) + 1 }, (_, i) => `<span style="left:${(i * 15 / total) * 100}%">${tcode(i * 15).slice(0, 8)}:00</span>`).join("");
    const cur = cursorCtl(st);
    const cam = camCtl(st);
    const q = (s) => st.querySelector(s);
    const btnA = q('[data-b="an"]'), btnC = q('[data-b="cut"]'), sweep = q(".sweep"), ph = q(".playhead"), tc = q(".ed-tc");
    const laneW = lanes[1].clientWidth || 1168;
    const pauses = segs.filter((s) => s.silent), removed = pauses.reduce((a, s) => a + s.d, 0);

    async function run() {
      // reset
      segs.forEach((s) => s.pair.forEach((p) => { p.style.transition = "none"; p.style.width = p.dataset.w + "%"; p.classList.remove("hit"); }));
      void st.offsetWidth; segs.forEach((s) => s.pair.forEach((p) => (p.style.transition = "")));
      q('[data-k="cuts"]').textContent = "0"; q('[data-k="rm"]').textContent = "0:00"; q('[data-k="len"]').textContent = mins(total);
      tl.querySelector(".ed-tabs").innerHTML = `<span class="ed-tab on">Interview Assembly v3</span>`;
      ph.style.transition = "none"; ph.style.left = "96px"; tc.textContent = "01:00:00:00"; q(".ed-viewer img").src = "img/closeup-graded.jpg";
      q(".bt-toast").classList.remove("on");
      cam.reset();
      await sleep(600);
      cam.move(1060, 200, 1.4, 1100);                      // push in on the BenchTOP panel
      // Analyze: sweep across, pauses light up as it passes
      await cur.to(btnA.offsetLeft + q(".bt-card").offsetLeft + 80, q(".bt-card").offsetTop + btnA.offsetTop + 22);
      await cur.click(btnA);
      cam.move(96 + laneW * 0.25, 560, 1.5, 1000);                       // glide down to the audio as it scans
      await sleep(500);
      sweep.style.opacity = 1;
      const dur = 2200, t0 = performance.now();
      await new Promise((res) => {
        const f = (t) => {
          const k = Math.min(1, (t - t0) / dur); const x = k * laneW; sweep.style.left = x + "px";
          let acc = 0, n = 0;
          segs.forEach((s) => { const w = (s.d / total) * laneW; if (s.silent && acc + w / 2 < x && !s.pair[0].classList.contains("hit")) { s.pair.forEach((p) => p.classList.add("hit")); } if (s.silent && s.pair[0].classList.contains("hit")) n++; acc += w; });
          q('[data-k="cuts"]').textContent = n;
          if (k > 0.25) cam.pan(96 + x, 560, 1.5);
          k < 1 ? requestAnimationFrame(f) : res();
        };
        requestAnimationFrame(f);
      });
      sweep.style.opacity = 0;
      count(q('[data-k="rm"]'), removed, 700, mmss);
      count(q('[data-k="len"]'), removed, 700, (v) => mins(total - v));
      cam.move(1060, 230, 1.4, 1000);                      // back up to the numbers
      await sleep(900);
      // Cut: pauses close, the timeline ripples, a new timeline appears
      await cur.to(q(".bt-card").offsetLeft + btnC.offsetLeft + 90, q(".bt-card").offsetTop + btnC.offsetTop + 22, 600);
      await cur.click(btnC);
      cam.move(420, 560, 1.5, 1000);                       // down to watch the timeline close up
      await sleep(350);
      tl.querySelector(".ed-tabs").innerHTML = `<span class="ed-tab">Interview Assembly v3</span><span class="ed-tab on" style="animation:btin .6s ${SPRING}">Interview Assembly v3 - Cut</span>`;
      pauses.forEach((s, i) => setTimeout(() => s.pair.forEach((p) => (p.style.width = "0%")), i * 90));
      await sleep(pauses.length * 90 + 900);
      cam.move(640, 360, 1, 1300);                          // pull back to the whole edit
      q(".bt-toast").classList.add("on");
      await cur.to(1180, 680, 900);
      // play the result
      ph.style.transition = `left 3.2s linear`; ph.style.left = 96 + laneW * ((total - removed) / total) + "px";
      const p0 = performance.now();
      const kept = segs.filter((x) => !x.silent);
      const view = q(".ed-viewer img");
      await new Promise((res) => { const f = (t) => {
        const k = Math.min(1, (t - p0) / 3200); const s = k * (total - removed); tc.textContent = tcode(s);
        let acc = 0, idx = 0; for (let i = 0; i < kept.length; i++) { acc += kept[i].d; if (s < acc) { idx = i; break; } idx = i; }
        const want = `img/${thumbs[idx % 2]}.jpg`; if (!view.src.endsWith(want)) view.src = want;
        k < 1 ? requestAnimationFrame(f) : res(); }; requestAnimationFrame(f); });
      await sleep(1600);
    }
    return run;
  }

  const kf = el("style"); kf.textContent = `@keyframes btin{from{transform:translateY(10px);opacity:0}to{transform:none;opacity:1}}`; document.head.appendChild(kf);

  const SCENES = { silence };
  document.querySelectorAll("[data-anim]").forEach((root) => {
    const run = SCENES[root.dataset.anim](root);
    let visible = false, looping = false;
    new IntersectionObserver((es) => { visible = es[0].isIntersecting; if (visible && !looping) loop(); }, { threshold: 0.35 }).observe(root);
    async function loop() { looping = true; while (visible) await run(); looping = false; }
  });
})();
