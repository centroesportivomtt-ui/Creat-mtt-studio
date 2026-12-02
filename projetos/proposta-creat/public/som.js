// Microssons da casa (Eco): síntese com Web Audio, nenhum arquivo para baixar. Só tocam depois de um toque.
(function () {
  let ctx = null, mestre = null;
  let ligado = true;
  try { ligado = localStorage.getItem("creat_som") !== "0"; } catch (_) {}

  function abrir() {
    if (ctx) { if (ctx.state === "suspended") ctx.resume(); return true; }
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return false;
    ctx = new AC();
    mestre = ctx.createGain();
    mestre.gain.value = 0.5;
    mestre.connect(ctx.destination);
    return true;
  }

  function tom(freq, dur, tipo = "sine", vol = 0.2, quando = 0, glide = null) {
    if (!ligado || !abrir() || ctx.state !== "running") return; // contexto ainda travado: não acumula som para depois
    const t = ctx.currentTime + quando;
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.type = tipo; o.frequency.setValueAtTime(freq, t);
    if (glide) o.frequency.exponentialRampToValueAtTime(glide, t + dur);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(vol, t + 0.012);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    o.connect(g).connect(mestre);
    o.start(t); o.stop(t + dur + 0.05);
  }

  function ruido(dur, vol = 0.12, de = 400, ate = 4000, quando = 0) {
    if (!ligado || !abrir() || ctx.state !== "running") return; // contexto ainda travado: não acumula som para depois
    const t = ctx.currentTime + quando;
    const n = Math.floor(ctx.sampleRate * dur);
    const buf = ctx.createBuffer(1, n, ctx.sampleRate);
    const d = buf.getChannelData(0);
    for (let i = 0; i < n; i++) d[i] = Math.random() * 2 - 1;
    const src = ctx.createBufferSource(); src.buffer = buf;
    const f = ctx.createBiquadFilter(); f.type = "bandpass"; f.Q.value = 0.8;
    f.frequency.setValueAtTime(de, t); f.frequency.exponentialRampToValueAtTime(ate, t + dur);
    const g = ctx.createGain();
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(vol, t + dur * 0.6);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    src.connect(f).connect(g).connect(mestre);
    src.start(t); src.stop(t + dur + 0.05);
  }

  window.SOM = {
    get ligado() { return ligado; },
    alternar() { ligado = !ligado; try { localStorage.setItem("creat_som", ligado ? "1" : "0"); } catch (_) {} if (ligado) abrir(); return ligado; },
    destravar() { abrir(); },
    toque() { tom(880, 0.07, "triangle", 0.12); },
    escolha() { tom(660, 0.08, "sine", 0.14); tom(990, 0.12, "sine", 0.1, 0.05); },
    passar() { ruido(0.35, 0.07, 600, 3000); },
    subida() { ruido(1.1, 0.1, 200, 5000); },
    batida() { tom(110, 0.45, "sine", 0.45, 0, 45); tom(1760, 0.05, "square", 0.04); },
    caneta() { ruido(0.9, 0.05, 2500, 6000); },
    agente() { tom(1320, 0.05, "sine", 0.06); },
    pronto() { [523.25, 659.25, 783.99, 1046.5].forEach((f, i) => tom(f, 0.5, "sine", 0.12, i * 0.09)); },
  };
})();
