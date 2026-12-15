// Os agentes da creat.MTT em vetor: cada um com o sinal do seu papel. Sem imagem externa, nítido em qualquer tela.
(function () {
  const PELE = { balcao: "#b07650", nimbus: "#f1c9a5", faisca: "#c98b62", verbo: "#8d5a3b", paleta: "#f3d2b3", orbita: "#a8714f", eco: "#e2b48c" };
  const CABELO = { balcao: "#1f1612", nimbus: "#2b2b33", faisca: "#ff8a3c", verbo: "#1d1410", paleta: "#5a2e1a", orbita: "#121212", eco: "#3a2a20" };

  // camadas por agente (desenhadas sobre o busto padrão)
  const EXTRA = {
    balcao: { // atendimento: cabelo arrumado, gravata vermelha e balão de conversa
      cabelo: '<path d="M19 28c-1-9 5-15 13-15s14 6 13 15c-2-4-6-7-13-7s-11 3-13 7z" fill="C"/>',
      acima: '<path d="M30 49h4l-1 3 2 8h-6l2-8z" fill="#ff2a2a"/><path d="M44 9h13a3 3 0 0 1 3 3v7a3 3 0 0 1-3 3h-7l-4 4v-4h-2a3 3 0 0 1-3-3v-7a3 3 0 0 1 3-3z" fill="#fff" stroke="#14141a" stroke-width="1"/><circle cx="47.5" cy="15.5" r="1.2" fill="#14141a"/><circle cx="51" cy="15.5" r="1.2" fill="#14141a"/><circle cx="54.5" cy="15.5" r="1.2" fill="#14141a"/>',
    },
    nimbus: { // direção: penteado lateral, fone de diretor com microfone
      cabelo: '<path d="M19 27c0-9 6-14 13-14s13 5 13 13c-3-3-9-5-15-4-4 1-8 3-11 5z" fill="C"/>',
      acima: '<path d="M18 30c0-9 6-15 14-15s14 6 14 15" fill="none" stroke="#14141a" stroke-width="2.4"/><rect x="15" y="28" width="5" height="8" rx="2" fill="#14141a"/><path d="M17 36c0 5 4 8 9 8" fill="none" stroke="#14141a" stroke-width="1.8"/><circle cx="27" cy="44" r="1.8" fill="#ff2a2a"/>',
    },
    faisca: { // criação: cabelo espetado e a faísca
      cabelo: '<path d="M18 27l2-9 4 5 3-8 4 6 4-7 3 7 4-5 2 11c-5-3-10-4-14-4s-8 1-12 4z" fill="C"/>',
      acima: '<path d="M48 8l-6 10h5l-4 9 9-12h-5l3-7z" fill="#ffd23f" stroke="#14141a" stroke-width="1"/>',
    },
    verbo: { // roteiro: gorro e lápis na orelha
      cabelo: '<path d="M18 26c0-8 6-13 14-13s14 5 14 13v1H18z" fill="#e9a400"/><rect x="17" y="24" width="30" height="5" rx="2.5" fill="#b37f00"/>',
      acima: '<g transform="rotate(-35 47 33)"><rect x="41" y="31.5" width="13" height="3" rx="1" fill="#ffd23f" stroke="#14141a" stroke-width=".8"/><path d="M54 31.5l3 1.5-3 1.5z" fill="#14141a"/></g>',
    },
    paleta: { // arte: boina inclinada e cabelo comprido
      cabelo: '<path d="M18 30c-1-10 5-16 14-16s15 6 14 16c0 6-1 11-3 14h-3c2-5 2-10 1-14-4-2-10-2-16 0-1 4-1 9 1 14h-3c-3-3-5-8-5-14z" fill="C"/>',
      acima: '<path d="M16 21c3-7 12-10 20-9 6 1 11 4 12 8-6 2-26 3-32 1z" fill="#b45cff"/><circle cx="34" cy="11.5" r="1.8" fill="#b45cff"/>',
    },
    orbita: { // edição: boné para trás e visor
      cabelo: '<path d="M18 25c1-7 7-11 14-11s13 4 14 11c-8-2-20-2-28 0z" fill="#17b5a5"/><rect x="40" y="22" width="9" height="3.5" rx="1.7" fill="#0e7d72"/>',
      acima: '<rect x="20.5" y="27" width="23" height="7" rx="3.5" fill="#14141a" opacity=".85"/><rect x="22.5" y="28.6" width="19" height="2" rx="1" fill="#5ff0e0" opacity=".9"/>',
      semOlhos: true,
    },
    eco: { // som: fones grandes e onda
      cabelo: '<path d="M19 27c0-9 6-14 13-14s13 5 13 14c-4-4-8-5-13-5s-9 1-13 5z" fill="C"/>',
      acima: '<path d="M17 31c0-10 7-17 15-17s15 7 15 17" fill="none" stroke="#3d9bff" stroke-width="3"/><rect x="13" y="28" width="7" height="11" rx="3" fill="#3d9bff"/><rect x="44" y="28" width="7" height="11" rx="3" fill="#3d9bff"/><path d="M55 27c2 2 2 8 0 10M58 24c3 4 3 12 0 16" fill="none" stroke="#3d9bff" stroke-width="1.6" stroke-linecap="round"/>',
    },
  };

  let n = 0;
  function avatar(id, cor) {
    const gid = `g-${id}-${++n}`; // id único por cópia: um gradiente dentro de tela escondida não pinta as outras
    const e = EXTRA[id] || {};
    const pele = PELE[id] || "#e2b48c";
    const cab = (e.cabelo || "").replace(/="C"/g, `="${CABELO[id] || "#222"}"`);
    const olhos = e.semOlhos ? "" :
      `<g class="olhos"><ellipse cx="27" cy="31" rx="1.8" ry="2.1" fill="#14141a"/><ellipse cx="37" cy="31" rx="1.8" ry="2.1" fill="#14141a"/></g>`;
    return `<svg viewBox="0 0 64 64" aria-hidden="true" class="av">
      <defs><radialGradient id="${gid}" cx="50%" cy="35%" r="70%"><stop offset="0" stop-color="${cor}" stop-opacity=".95"/><stop offset="1" stop-color="${cor}" stop-opacity=".55"/></radialGradient></defs>
      <circle cx="32" cy="32" r="31" fill="url(#${gid})"/>
      <g class="corpo">
        <path d="M12 64c1-11 9-17 20-17s19 6 20 17z" fill="#15151b"/>
        <path d="M27 47l5 6 5-6" fill="none" stroke="${cor}" stroke-width="2"/>
        <rect x="28" y="40" width="8" height="8" rx="3" fill="${pele}"/>
        <ellipse cx="32" cy="31" rx="12" ry="13.5" fill="${pele}"/>
        ${cab}
        ${olhos}
        <path d="M28.5 37.5c2 1.6 5 1.6 7 0" fill="none" stroke="#14141a" stroke-width="1.4" stroke-linecap="round"/>
        ${e.acima || ""}
      </g>
    </svg>`;
  }

  window.AVATAR = avatar;
})();
