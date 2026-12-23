"""Leitura da FALA e da emoção para a edição (22/12, pedido do dono: "interpretação principalmente").

O Gemini diz o que VIU e OUVIU (provedores/visao_rica.py). Aqui o motor mede a voz por conta própria e só então o catálogo afirma:
- `serie_voz`: a altura da voz (F0) do arquivo a cada 25 ms, gravada uma vez na análise (derivados/<p>/<a>/voz.npy). Com ela, a
  energia (energia.npy) e o tempo das palavras, qualquer trecho é medido depois sem abrir o áudio de novo.
- `medir`: quanto o trecho sobe ou desce contra o normal DAQUELA voz: volume (dB), altura (semitons) e ritmo (sílabas/s).
- `conferir_auge`: «AUGE» precisa de pelo menos DOIS sinais de acordo: a leitura do Gemini e o volume, a altura ou um som forte. O ritmo
  sozinho não confirma (o tempo das palavras vem da transcrição e erra); só soma confiança. Havia som para conferir e ele não
  confirmou: vira «auge?». Não havia (vídeo mudo, pouca voz): o AUGE fica, com confiança baixa.
- `enriquecer`: liga ideia, ênfase, emoção, função e apoio sugerido às falas do catálogo; `musica_sugerida`: o clima do material.

O QUE A MEDIDA NÃO DIZ: volume, altura e ritmo mostram a INTENSIDADE da fala, não se ela é alegre ou brava. O estado (alegria, tensão...)
continua sendo opinião do Gemini; a confiança aqui é só da energia. Os limiares (3 dB, 2 semitons, 15%) são da casa e NÃO foram
calibrados com trechos rotulados à mão: por isso o catálogo fala em alta/média/baixa e nunca em porcentagem.

MODELO DE EMOÇÃO DE VOZ (procurado em 22/12/2026): o emotion2vec_plus_base roda sem GPU, mas a página dos pesos no Hugging Face declara só
«License: model-license», sem o texto (o MIT do GitHub não diz que cobre os pesos), e não cita português. Sem licença comercial clara nos
pesos, não entrou nem desligado."""
from __future__ import annotations

import logging
import math
import re

import numpy as np

log = logging.getLogger("motor.leitura_fala")

VERSAO = "fala-1"
PASSO_VOZ = 0.025
SR = 16000
QUADRO = 640                 # 40 ms
FORCA_VOZ = 0.45             # o mesmo limiar de voz clara de falante.tom_hz
PISO_DB = -50.0

SOBE_DB, SOBE_ST, SOBE_RITMO = 3.0, 2.0, 0.15
OUTRA_PESSOA_ST = 9.0        # 9+ semitons longe da voz de referência é outra pessoa sem rótulo, não emoção
MIN_VOZ_S = 0.4              # menos voz que isto dentro do trecho: sem medida de altura
MIN_BASE_S = 6.0             # o normal de uma voz precisa de pelo menos isto de voz
SOM_FORTE_DB = 12.0          # trecho sem fala: grito, aplauso ou batida 12 dB acima do normal do arquivo (a régua de analise.picos)


# ================================================================ medir a voz
def _f0(x: np.ndarray) -> np.ndarray:
    """F0 por quadro (0 = sem voz clara), autocorrelação com a correção de oitava de falante.tom_hz."""
    H = int(SR * PASSO_VOZ)
    n = 1 + (len(x) - QUADRO) // H if len(x) >= QUADRO else 0
    if n <= 0:
        return np.zeros(0, np.float32)
    q = np.lib.stride_tricks.sliding_window_view(x, QUADRO)[::H][:n].astype(np.float32)
    q = q - q.mean(axis=1, keepdims=True)
    db = 10 * np.log10((q * q).mean(axis=1) + 1e-12)
    ac = np.fft.irfft(np.abs(np.fft.rfft(q * np.hanning(QUADRO).astype(np.float32), 2048, axis=1)) ** 2, axis=1)[:, :QUADRO]
    ac = ac / np.maximum(ac[:, :1], 1e-12)
    a, b = SR // 400, SR // 60
    i = np.arange(n)
    k = ac[:, a:b].argmax(axis=1) + a
    forca = ac[i, k]
    meio = np.clip(np.round(k / 2).astype(int), a, b - 1)
    viz = np.stack([ac[i, np.clip(meio + d, a, b - 1)] for d in (-1, 0, 1)]).max(axis=0)
    sobe = (k // 2 >= a) & (viz >= 0.85 * forca)
    k, forca = np.where(sobe, meio, k), np.where(sobe, viz, forca)
    return np.where((forca > FORCA_VOZ) & (db > PISO_DB), SR / k, 0.0).astype(np.float32)


def serie_voz(wav) -> np.ndarray:
    """A altura da voz do arquivo inteiro, lida em blocos de 30 s (memória fixa). O quadro i começa em i*PASSO_VOZ."""
    import soundfile as sf
    from motor.etapas.falante import reamostrar
    info = sf.info(str(wav))
    passo = int(round(info.samplerate * 30))
    cauda = int(round(info.samplerate * QUADRO / SR))
    total = int(info.frames / info.samplerate / PASSO_VOZ)
    out = []
    with sf.SoundFile(str(wav)) as f:
        for ini in range(0, info.frames, passo):
            f.seek(ini)
            x = f.read(passo + cauda, dtype="float32", always_2d=True).mean(axis=1)
            out.append(_f0(reamostrar(x, info.samplerate))[: int(round(30 / PASSO_VOZ))])
    s = np.concatenate(out) if out else np.zeros(0, np.float32)
    return s[:total] if total else s


def silabas(texto: str) -> int:
    """Conta os grupos de vogais (aproximação para o português); cada algarismo vale duas sílabas."""
    from motor.etapas.catalogo import norm
    t = norm(texto)
    return len(re.findall(r"[aeiouy]+", t)) + 2 * len(re.findall(r"\d", t))


def ritmo(palavras: list) -> float | None:
    """Sílabas por segundo só do tempo em que a pessoa está falando (as pausas não contam)."""
    dur = sum(max(0.0, float(w[1]) - float(w[0])) for w in palavras or [])
    n = sum(silabas(str(w[2])) for w in palavras or [])
    return n / dur if dur >= 0.8 and len(palavras) >= 4 and n else None        # menos que isto é ruído do tempo das palavras


class Som:
    """As séries de um arquivo (altura e energia) e as leituras em cima delas. Série que falta vira medida que falta."""

    def __init__(self, f0=None, db=None, passo_db: float = 0.05, passo_f0: float = PASSO_VOZ):
        self.f0 = None if f0 is None else np.asarray(f0, np.float64).reshape(-1)
        self.db = None if db is None or not len(db) else np.asarray(db, np.float64).reshape(-1)
        self.pf, self.pd = passo_f0, passo_db
        self.com_voz = None                              # por amostra de energia: há voz clara ali?
        if self.f0 is not None and self.db is not None:
            k = ((np.arange(len(self.db)) + 0.5) * self.pd / self.pf).astype(int)
            v = np.concatenate([self.f0 > 0, np.zeros(max(0, (k.max() if len(k) else 0) + 1 - len(self.f0)), bool)])
            self.com_voz = v[k] | v[np.maximum(0, k - 1)]

    def altos(self, t0: float, t1: float) -> np.ndarray:
        """As alturas (Hz) dos quadros com voz no trecho."""
        if self.f0 is None:
            return np.zeros(0)
        x = self.f0[max(0, int(t0 / self.pf)): max(0, int(math.ceil(t1 / self.pf)))]
        return x[x > 0]

    def volumes(self, t0: float, t1: float) -> np.ndarray:
        """Os dB dos trechinhos com voz; sem a série de altura, os que passam do piso de silêncio."""
        if self.db is None:
            return np.zeros(0)
        i0, i1 = max(0, int(t0 / self.pd)), min(len(self.db), int(math.ceil(t1 / self.pd)))
        if i1 <= i0:
            return np.zeros(0)
        x = self.db[i0:i1]
        return x[x > PISO_DB] if self.com_voz is None else x[self.com_voz[i0:i1]]

    def som_forte(self, t0: float, t1: float) -> bool | None:
        """Trecho sem fala: há um som bem acima do normal do arquivo? None = não há som para conferir (sem série ou arquivo mudo)."""
        if self.db is None or float(self.db.max()) <= PISO_DB:
            return None
        x = self.db[max(0, int(t0 / self.pd)): max(0, int(math.ceil(t1 / self.pd)))]
        if not len(x):
            return None
        return bool(x.max() >= max(-20.0, float(np.median(self.db)) + SOM_FORTE_DB))


def base_de(trechos: list[tuple[Som, float, float, list]]) -> dict:
    """O normal de uma voz: mediana do volume, da altura e do ritmo em todas as falas dela. Campo sem material suficiente fica None."""
    vol = [s.volumes(a, b) for s, a, b, _ in trechos]
    alt = [s.altos(a, b) for s, a, b, _ in trechos]
    vol, alt = np.concatenate(vol) if vol else np.zeros(0), np.concatenate(alt) if alt else np.zeros(0)
    rit = [r for r in (ritmo(p) for *_, p in trechos) if r]
    pd = trechos[0][0].pd if trechos else 0.05
    return {"db": float(np.median(vol)) if len(vol) * pd >= MIN_BASE_S else None,
            "hz": float(np.median(alt)) if len(alt) * PASSO_VOZ >= MIN_BASE_S else None,
            "ritmo": float(np.median(rit)) if len(rit) >= 4 else None}


def medir(som: Som, t0: float, t1: float, palavras: list, base: dict, base_db: float | None = None) -> dict | None:
    """O trecho contra o normal da voz: {db, st, ritmo (razão - 1), nivel 1-5, sobe, desce}. None = nada para medir.
    `base_db`: o normal de volume deste ARQUIVO (a distância do microfone muda de um take para o outro)."""
    out: dict = {}
    v = som.volumes(t0, t1)
    ref_db = base_db if base_db is not None else base.get("db")
    if ref_db is not None and len(v) * som.pd >= MIN_VOZ_S:
        out["db"] = round(float(np.median(v)) - ref_db, 1)
    a = som.altos(t0, t1)
    if base.get("hz") and len(a) * som.pf >= MIN_VOZ_S:
        st = 12 * math.log2(float(np.median(a)) / base["hz"])
        if abs(st) < OUTRA_PESSOA_ST:
            out["st"] = round(st, 1)
    r = ritmo(palavras)
    if base.get("ritmo") and r:
        out["ritmo"] = round(r / base["ritmo"] - 1, 2)
    if not out:
        return None
    graus = [max(-2.0, min(2.0, out[k] / lim)) for k, lim in (("db", SOBE_DB), ("st", SOBE_ST), ("ritmo", SOBE_RITMO)) if k in out]
    out["nivel"] = int(max(1, min(5, round(3 + sum(graus) / len(graus)))))
    return out


NOME_SINAL = {"db": "energia", "st": "altura", "ritmo": "ritmo"}


def _direcao(medida: dict | None) -> dict[str, int]:
    """{"energia": 1 | 0 | -1, ...}: subiu, normal ou desceu, só dos sinais medidos."""
    m = medida or {}
    return {NOME_SINAL[k]: (1 if m[k] >= lim - 1e-9 else -1 if m[k] <= -lim + 1e-9 else 0)
            for k, lim in (("db", SOBE_DB), ("st", SOBE_ST), ("ritmo", SOBE_RITMO)) if k in m}


_EMO = re.compile(r"^\s*(?P<auge>auge\s*:)?\s*(?P<estado>[^·:]+?)\s*·\s*energia\s*(?P<n>[1-5])", re.I)


def ler_emocao(txt) -> dict | None:
    m = _EMO.match(str(txt or ""))
    return {"auge": bool(m["auge"]), "estado": m["estado"].strip().lower(), "energia": int(m["n"])} if m else None


def confianca(energia_lida: int, medida: dict | None) -> str | None:
    """A energia que o Gemini deu bate com a voz medida? alta: 2+ medidas de acordo e nenhuma contra; media: 1+ de acordo e não mais
    contra do que a favor; baixa: o resto. None: não deu para medir (o catálogo não diz nada, em vez de inventar)."""
    d = _direcao(medida)
    if not d:
        return None
    alvo = 1 if energia_lida >= 4 else -1 if energia_lida <= 2 else 0
    favor = sum(1 for v in d.values() if v == alvo)
    contra = sum(1 for v in d.values() if (v == -alvo if alvo else v != 0))
    return "alta" if favor >= 2 and not contra else "media" if favor and contra <= favor else "baixa"


def conferir_auge(emocao: str, medida: dict | None, som_forte: bool | None = None) -> tuple[str, dict | None]:
    """(emoção como vai para o catálogo, auge). O AUGE que o Gemini marcou é confirmado por uma testemunha do som: a voz sobe (volume ou
    altura) ou, sem fala, há um som forte no trecho. Conferido e não confirmado, o rótulo «AUGE:» sai. Sem testemunha POSSÍVEL (vídeo
    mudo, sem série de som, voz de menos para ter um normal), ele fica com confiança baixa: a falta de som não desmente a imagem."""
    e = ler_emocao(emocao)
    auge = e["auge"] if e else str(emocao or "").strip().upper().startswith("AUGE")
    if not auge:
        return emocao, None
    sinais = ["leitura"] + [k for k, v in _direcao(medida).items() if v > 0]
    if som_forte and "energia" not in sinais:            # volume da voz e som forte são o mesmo sinal: conta uma vez
        sinais.append("som")
    ok = bool({"energia", "altura", "som"} & set(sinais))
    conferido = som_forte is not None or bool({"db", "st"} & set(medida or {}))
    limpa = emocao if ok or not conferido else re.sub(r"^\s*auge\s*:?\s*", "", emocao, flags=re.I)
    return limpa, {"confirmado": ok, "conferido": conferido, "confianca": "alta" if len(sinais) >= 3 else "media" if ok else "baixa", "sinais": sinais}


# ================================================================ ênfase
def palavra_de_enfase(dita: str | None, palavras: list, som: Som | None) -> tuple[str, float] | None:
    """(palavra, segundo em que ela começa). Vale a palavra do Gemini quando ela foi mesmo dita; senão, a de conteúdo que a voz mais destaca
    (volume, altura e duração acima do resto da fala)."""
    from motor.etapas.catalogo import _PARADAS, GENERICAS, norm
    ws = [(float(w[0]), float(w[1]), str(w[2]).strip(" .,;:!?…\"'«»()")) for w in palavras or [] if norm(str(w[2]))]
    if not ws:
        return None

    def destaque(i: int) -> float:
        a, b, t = ws[i]
        n = (b - a) / max(1, silabas(t)) / 0.2           # sílaba esticada
        if som is not None:
            v, todos = som.volumes(a, b), som.volumes(ws[0][0], ws[-1][1])
            if len(v) and len(todos):
                n += (float(np.median(v)) - float(np.median(todos))) / SOBE_DB
            h, hs = som.altos(a, b), som.altos(ws[0][0], ws[-1][1])
            if len(h) >= 3 and len(hs):
                n += max(-2.0, min(2.0, 12 * math.log2(float(np.median(h)) / float(np.median(hs))) / SOBE_ST))
        return n
    pedidas = set(norm(dita or "").split())
    cands = [i for i, w in enumerate(ws) if set(norm(w[2]).split()) & pedidas]
    longas = [i for i in cands if len(norm(ws[i][2])) >= 3 or norm(ws[i][2]).isdigit()]
    cands = longas or cands
    if not cands:
        if som is None or len(ws) < 4:                   # sem medida ou fala curtinha: melhor não dizer do que chutar
            return None
        cands = [i for i, w in enumerate(ws) if len(norm(w[2])) >= 4 and norm(w[2]) not in _PARADAS and norm(w[2]) not in GENERICAS]
        if not cands:
            return None
    k = max(cands, key=lambda i: (destaque(i), -i))
    return ws[k][2], round(ws[k][0], 2)


# ================================================================ apoio sugerido: existe no material?
def _raizes(txt) -> list[str]:
    from motor.etapas.catalogo import _PARADAS, tokens
    return [w[:5] for w in tokens(str(txt or "")) if len(w) >= 4 and w not in _PARADAS and w not in ("para", "pela", "pelo", "sobre", "pessoa", "mostrando")]


def mostra(m: dict) -> set[str]:
    """O que o momento MOSTRA (raízes de palavra). Produto só falado não conta, e a descrição de quem fala também não («fala da picanha»)."""
    rs: set[str] = set()
    if m.get("aparece") is True:
        rs |= set(_raizes(m.get("produto")))
    if not str(m.get("tipo") or "").startswith("fala") or (m.get("apoio") or 0) >= 2:
        rs |= set(_raizes(m.get("desc"))) | set(_raizes(m.get("acao")))
    if m.get("texto_tela"):                              # texto legível em quadro: há uma placa (e um preço, se for)
        rs |= {"placa", *_raizes(m["texto_tela"])} | ({"preco"} if "$" in m["texto_tela"] else set())
    if m.get("aparece") is False:
        rs -= set(_raizes(m.get("produto")))
    return rs


def _no_material(sug: dict, clipe: dict, fala: dict, vistos: list[tuple[str, dict, set]]) -> dict:
    """{pt, en, no_material, m}. Existe quando o Gemini apontou o segundo em que aparece ou quando um momento do projeto mostra a coisa
    principal (a primeira palavra) e pelo menos 60% da descrição. O momento da própria fala só entra se nenhum outro mostra: a imagem
    existe (a placa do lado de quem fala), mas cobrir a fala com ela mesma é um corte no mesmo plano; quem monta decide pelo `m`."""
    out = {"pt": sug["pt"], **({"en": sug["en"]} if sug.get("en") else {})}

    def propria(c: str, m: dict) -> bool:                # o momento em que a própria frase é dita
        return c == clipe["id"] and m["t0"] < fala["t1"] and m["t1"] > fala["t0"]
    alvo = _raizes(sug["pt"])
    apontado = None
    if sug.get("em") is not None:
        apontado = next((m for m in clipe["momentos"] if m["t0"] - 1 <= sug["em"] <= m["t1"] + 1
                         and not (m.get("aparece") is False and set(_raizes(m.get("produto"))) & set(alvo))), None)
    if apontado is not None and not propria(clipe["id"], apontado):
        return {**out, "no_material": True, "m": apontado["id"]}
    casam = [(not propria(c, m), sum(r in rs for r in alvo) / len(alvo), m.get("apoio") or 0, m["nota"], m) for c, m, rs in vistos
             if alvo and alvo[0] in rs and sum(r in rs for r in alvo) >= 0.6 * len(alvo)]
    m = max(casam, key=lambda x: x[:4])[4] if casam else apontado                    # empate: o primeiro na ordem do material
    if m is not None:
        return {**out, "no_material": True, "m": m["id"]}
    return {**out, "no_material": False}


# ================================================================ o catálogo
MOMENTO_CAMPOS = ("acao", "produto", "aparece", "ponto", "texto_tela", "fala_de", "mira", "apoio", "som", "papel")


def rica(analise: dict) -> bool:
    return bool((analise.get("visao") or {}).get("leitura"))


def _voz_de(f: dict, cid: str) -> str:
    v = f.get("falante") or f.get("voz")
    return f"voz {v}" if v else cid                      # sem rótulo de quem fala, o normal é o do próprio clipe


def _leituras_da_fala(f: dict, lidas: list[dict]) -> list[dict]:
    """As leituras do Gemini que caem nesta fala do catálogo, a que mais cobre primeiro (a fala do catálogo pode juntar duas frases)."""
    def junto(x):
        return min(f["t1"], x["t1"]) - max(f["t0"], x["t0"])
    ok = [(junto(x), x) for x in lidas if junto(x) >= 0.5 * max(0.1, min(x["t1"] - x["t0"], f["t1"] - f["t0"]))]
    return [x for _, x in sorted(ok, key=lambda y: -y[0])]


def enriquecer(clipes: list[dict], analises: list[dict], sons: dict[str, Som], palavras: dict[str, list]) -> None:
    """Muda `clipes` no lugar, só os de análise com leitura rica. `sons`: id do clipe -> Som; `palavras`: id da fala -> palavras
    com tempo ([s, e, texto, conf])."""
    por_voz: dict[str, list] = {}
    for c in clipes:
        for f in c["falas"]:
            if c["id"] in sons:
                por_voz.setdefault(_voz_de(f, c["id"]), []).append((sons[c["id"]], f["t0"], f["t1"], palavras.get(f["id"]) or [], c["id"]))
    bases = {v: base_de([x[:4] for x in xs]) for v, xs in por_voz.items()}
    volume = {(v, cid): base_de([x[:4] for x in xs if x[4] == cid])["db"] for v, xs in por_voz.items() for cid in {x[4] for x in xs}}
    ricos = [(c, a) for c, a in zip(clipes, analises) if rica(a)]
    for c, a in ricos:                                    # momentos primeiro: o apoio das falas olha todos eles
        som = sons.get(c["id"])
        brutos = sorted(a["visao"].get("momentos") or [], key=lambda m: (m["t0"], m["t1"]))
        for m, b in zip(c["momentos"], brutos):
            m.update({k: b[k] for k in MOMENTO_CAMPOS if b.get(k) is not None})
            medida, forte = None, None
            dentro = [f for f in c["falas"] if min(f["t1"], m["t1"]) - max(f["t0"], m["t0"]) > 0.3]
            if som is not None:
                if dentro:
                    f = max(dentro, key=lambda f: min(f["t1"], m["t1"]) - max(f["t0"], m["t0"]))
                    v = _voz_de(f, c["id"])
                    ws = [w for w in palavras.get(f["id"]) or [] if w[0] >= m["t0"] - 0.05 and w[1] <= m["t1"] + 0.05]
                    medida = medir(som, max(f["t0"], m["t0"]), min(f["t1"], m["t1"]), ws, bases[v], volume.get((v, c["id"])))
                else:
                    forte = som.som_forte(m["t0"], m["t1"])
            m["emocao"], auge = conferir_auge(m.get("emocao") or "", medida, forte)
            if auge:
                m["auge"] = auge
    vistos = [(c["id"], m, mostra(m)) for c, _ in ricos for m in c["momentos"]]
    for c, a in ricos:
        som = sons.get(c["id"])
        lidas = a["visao"].get("falas") or []
        for f in c["falas"]:
            ls = _leituras_da_fala(f, lidas)
            g = ls[0] if ls else {}
            for k in ("ideia", "virada", "funcao"):
                if g.get(k):
                    f[k] = g[k]
            ws = palavras.get(f["id"]) or []
            enf = palavra_de_enfase(g.get("enfase"), ws, som)
            if enf:
                f["enfase"], f["enfase_t"] = enf
            v = _voz_de(f, c["id"])
            medida = medir(som, f["t0"], f["t1"], ws, bases[v], volume.get((v, c["id"]))) if som is not None else None
            if medida:
                f["medida"] = medida
            e = ler_emocao(g.get("emocao"))
            if e:
                f["emocao"] = f"{e['estado']}·energia {e['energia']}"
                conf = confianca(e["energia"], medida)
                if conf:
                    f["confianca"] = conf
            apoios, ja = [], set()
            for s in [s for x in ls for s in x.get("apoio") or []]:
                if s["pt"].lower() not in ja and len(apoios) < 2:
                    ja.add(s["pt"].lower())
                    apoios.append(_no_material(s, c, f, vistos))
            if apoios:
                f["apoio_sugerido"] = apoios


# ================================================================ clima do material e pedido de música
# estado mais presente -> clima do acervo (biblioteca.CLIMAS_CANONICOS), gênero, instrumentos e faixa de andamento
CLIMA_DO_ESTADO = {
    "alegria": ("varejo", "pop alegre", "violão, palmas e baixo", (104, 122)),
    "humor": ("varejo", "groove bem-humorado", "baixo, metais curtos e percussão", (98, 116)),
    "empolgacao": ("energetico", "pop eletrônico pulsante", "bateria forte, sintetizador e palmas", (120, 136)),
    "orgulho": ("cinematografico", "cinematográfico inspirador", "piano, cordas e bateria que cresce", (84, 104)),
    "surpresa": ("energetico", "eletrônico com virada", "sintetizador, subida e bumbo", (112, 130)),
    "tensao": ("cinematografico", "suspense", "sintetizador grave e percussão seca", (80, 100)),
    "seriedade": ("corporativo", "corporativo moderno", "piano, pads e batida leve", (88, 104)),
    "cansaco": ("lofi", "lo-fi", "teclado macio e bateria leve", (72, 88)),
    "anuncio": ("varejo", "varejo animado", "guitarra, palmas e bateria", (112, 130)),
    "neutro": ("corporativo", "corporativo leve", "pads, violão e batida leve", (90, 108)),
}
PONTOS_CURVA = 8


def curva(clipes: list[dict]) -> list[dict]:
    """A energia e a emoção do material ao longo do tempo, na ordem da gravação, em até 8 partes de duração parecida (só momentos de nota 3
    ou mais, com a energia que a leitura deu). O filme ainda não existe: é a curva do que há para montar."""
    ms = [(c["id"], m, e) for c in clipes for m in c["momentos"] if m["nota"] >= 3 and (e := ler_emocao(m.get("emocao")))]
    if not ms:
        return []
    total = sum(m["t1"] - m["t0"] for _, m, _ in ms)
    alvo, partes, ac = total / PONTOS_CURVA, [], 0.0
    for x in ms:
        mudou = bool(partes) and partes[-1][0][0] != x[0] and ac >= 0.5 * alvo          # outro clipe: fecha a parte mais cedo
        if not partes or len(partes) < PONTOS_CURVA and (mudou or ac >= alvo):
            partes.append([])
            ac = 0.0
        partes[-1].append(x)
        ac += x[1]["t1"] - x[1]["t0"]
    out = []
    for p in partes:
        peso = [(m["t1"] - m["t0"]) * m["nota"] for _, m, _ in p]
        estados: dict[str, float] = {}
        for w, (_, _, e) in zip(peso, p):
            estados[e["estado"]] = estados.get(e["estado"], 0.0) + w * (0.5 if e["estado"] == "neutro" else 1.0)   # neutro diz pouco
        out.append({"de": p[0][1]["id"], "ate": p[-1][1]["id"], "energia": round(sum(w * e["energia"] for w, (_, _, e) in zip(peso, p)) / sum(peso), 1),
                    "emocao": max(estados, key=lambda k: (estados[k], k))})
    return out


def musica_sugerida(clipes: list[dict], analises: list[dict]) -> dict | None:
    """O pedido de música do material numa frase: gênero, instrumentos, andamento, clima e onde sobe. A sugestão do Gemini que vale é a
    do clipe com mais momento forte; sem ela, sai da emoção mais presente."""
    from motor.etapas.catalogo import norm
    cv = curva([c for c, a in zip(clipes, analises) if rica(a)])
    if not cv:
        return None
    peso: dict[str, float] = {}
    melhor, forca_melhor, sobe = None, -1.0, None
    for c, a in zip(clipes, analises):
        if not rica(a):
            continue
        forca = 0.0
        for m in c["momentos"]:
            e = ler_emocao(m.get("emocao"))
            if m["nota"] < 3 or not e:
                continue
            w = (m["t1"] - m["t0"]) * (m["nota"] - 2)
            forca += w
            if e["estado"] != "neutro":                  # o neutro só decide quando não há outro
                peso[norm(e["estado"])] = peso.get(norm(e["estado"]), 0.0) + w
            ok = (m.get("auge") or {}).get("confirmado", False)
            nota = (ok, e["energia"], m["nota"])
            if sobe is None or nota > sobe[0]:
                sobe = (nota, m, e)
        g = a["visao"].get("musica")
        if g and forca > forca_melhor:
            melhor, forca_melhor = g, forca
    estado = max(peso, key=lambda k: (peso[k], k)) if peso else "neutro"
    clima, genero, instrumentos, (b0, b1) = CLIMA_DO_ESTADO.get(estado, CLIMA_DO_ESTADO["neutro"])
    media = sum(p["energia"] for p in cv) / len(cv)
    g = melhor or {}
    out = {"clima": clima, "genero": g.get("genero") or genero, "instrumentos": g.get("instrumentos") or instrumentos,
           "bpm": int(g.get("bpm") or round(b0 + (b1 - b0) * max(0.0, min(1.0, (media - 1) / 4)))), "curva": cv}
    onde = ""
    if sobe:
        out["sobe_em"] = sobe[1]["id"]
        onde = f"; sobe em {sobe[1]['id']} ({sobe[2]['estado']}, energia {sobe[2]['energia']})"
    out["frase"] = (f"Trilha instrumental, {out['genero']}, com {out['instrumentos']}, {out['bpm']} bpm, clima {g.get('clima') or clima}; "
                    f"começa em energia {round(cv[0]['energia'])}" + onde)[:300]
    return out


# o que o filme fala puxa a música brasileira do assunto (a receita que o dono aprovou no açougue: divertida, com samba no churrasco)
ASSUNTO_MUSICA = ((re.compile(r"\b(churras\w*|cerveja|feijoada|picanha|espetinho|pagode|praia|carnaval)\b"), "tropical", "samba brasileiro bem-humorado", "cavaquinho, violão e percussão", (98, 118)),)
LEVES = ("humor", "alegria", "anuncio", "empolgacao", "neutro")


def musica_do_filme(d: dict, cat: dict) -> dict | None:
    """23/12: o pedido de música quando o catálogo não traz `musica_sugerida` (leitura antiga ou sem o Gemini): a emoção que mais aparece nos
    momentos de nota 3 ou mais e, em filme leve, o assunto da fala. O açougue saía com rock de 190 bpm porque a direção só dizia «energia»."""
    from motor.etapas.catalogo import norm
    from motor.etapas.elementos import filme_que_vende
    peso: dict[str, float] = {}
    usadas = {f.get("id") for b in d.get("blocos") or [] for f in b.get("falas") or []}
    texto = " ".join(str(f.get("texto") or "") for c in cat.get("clipes") or [] for f in c.get("falas") or [] if f.get("id") in usadas)
    for c in cat.get("clipes") or []:
        for m in c.get("momentos") or []:
            e = ler_emocao(m.get("emocao"))
            if e and (m.get("nota") or 0) >= 3:
                k = norm(e["estado"])
                peso[k] = peso.get(k, 0.0) + (m["t1"] - m["t0"]) * (m["nota"] - 2) * (0.5 if k == "neutro" else 1.0)
    if filme_que_vende(d):
        peso.pop("neutro", None)
        peso.setdefault("anuncio", 0.01)
    if not peso:
        return None
    estado = max(peso, key=lambda k: (peso[k], k))
    clima, genero, instrumentos, (b0, b1) = CLIMA_DO_ESTADO.get(estado, CLIMA_DO_ESTADO["neutro"])
    if estado in LEVES:
        clima, genero, instrumentos, (b0, b1) = next(((c, g, i, b) for r, c, g, i, b in ASSUNTO_MUSICA if r.search(norm(texto))),
                                                     (clima, genero, instrumentos, (b0, b1)))
    return {"clima": clima, "genero": genero, "instrumentos": instrumentos, "bpm": round((b0 + b1) / 2), "estado": estado}


# ================================================================ o texto que o diretor lê
# O que cai primeiro quando o catálogo não cabe (do menos útil para a decisão do diretor ao mais útil). O JSON guarda sempre tudo.
RICOS = [
    "leitura rica (produto, apoio, ideia, ênfase, música) fora do texto",
    "leitura rica só nos momentos nota >= 4 e nas falas inteiras (função, ênfase e apoio que existe)",
    "leitura rica só em momento nota >= 4 ou bom de apoio; ideia só de fala longa ou cortada; um apoio por fala",
    "som da cena, boca, mira e virada da emoção fora do texto",
    "tudo inteiro",
]
# Quantos níveis de corte das falas e momentos a mais (catalogo.NIVEIS) a leitura rica pode custar, por nível dela. Fala cortada com a
# ideia do lado ainda se entende; passou disso, a leitura rica sai do texto e o catálogo fica exatamente como era sem ela.
CUSTA_NIVEIS = {4: 0, 3: 1, 2: 2, 1: 2}


def tentativas(nivel_base: int, ultimo: int) -> list[tuple[int, int]]:
    """[(nível das falas e momentos, nível da leitura rica)] na ordem em que se tenta, a partir do nível em que o catálogo já cabia."""
    return [(n, r) for r, a_mais in CUSTA_NIVEIS.items() for n in range(nivel_base, min(ultimo, nivel_base + a_mais) + 1)]


MARCA = {"alta": "✓", "media": "~", "baixa": "?"}
LEGENDA = ("# leitura: em M [produto✓ aparece / ✗ só falado · lê=texto legível · boca=quem fala na imagem · ponto=x,y do CENTRO do produto e mira=x,y para onde se olha ou aponta, de 0 a 1 no quadro da fonte em pé, antes do recorte "
           "(0,0 = canto de cima à esquerda; use o ponto para seta e destaque) · ap0-3=serve de cobertura "
           "(3=ótimo, sem rosto falando) · som · >papel]. Em F depois de » : ideia · ênf=palavra forte · ♥tom·energia com ✓ ~ ? = o som medido confirma, "
           "em parte ou não · função · apoio=imagem que cobre a frase (M.. existe no material; falta = não há). (auge ✓ ~ ?) = confirmado pelo som, em parte, ou sem som para conferir; «auge?» = o som foi medido e não confirmou")

# no nível mínimo só vão estas marcas (a legenda inteira custaria mais que o que ela explica)
LEGENDA_MINIMA = ("# leitura: em M [produto✓ aparece / ✗ só falado · ap0-3=serve de cobertura · >papel]; em F depois de » : ênf=palavra forte · função · "
                  "apoio=M.. que cobre a frase. (auge ✓ ~ ?) = o som confirma, em parte, ou não havia som; «auge?» = medido e não confirmou")


def _xy(p: list[float]) -> str:
    return ",".join(f"{v:.2f}" for v in p)


def texto_momento(m: dict, nivel: int) -> str:
    """« [picanha✓ lê«R$ 39,90» ap3 >prova]»: vai no fim da linha do momento."""
    a = m.get("auge")
    caiu = bool(a) and a["conferido"] and not a["confirmado"]
    if nivel <= 0:                                       # ocupa o mesmo que o «AUGE: » que saiu: o texto não cresce
        return " auge?" if caiu else ""
    au = "" if not a else " auge?" if caiu else f" (auge {MARCA[a['confianca']]})"
    if nivel == 1 and m["nota"] < 4 or nivel == 2 and m["nota"] < 4 and (m.get("apoio") or 0) < 2:
        return au
    p = []
    if m.get("produto"):
        p.append(m["produto"] + {True: "✓", False: "✗"}.get(m.get("aparece"), ""))
    if m.get("ponto") and nivel >= 2:
        p.append("ponto=" + _xy(m["ponto"]))
    if m.get("texto_tela") and nivel >= 2:
        p.append(f"lê«{m['texto_tela']}»")
    if nivel >= 4:
        if m.get("acao") and not set(_raizes(m["acao"])) <= set(_raizes(m.get("desc"))):
            p.append(m["acao"])
        if m.get("fala_de"):
            p.append(f"boca={m['fala_de']}")
        if m.get("mira"):
            p.append("mira=" + _xy(m["mira"]))
        if m.get("som"):
            p.append(f"som {m['som']}")
    if m.get("apoio"):
        p.append(f"ap{m['apoio']}")
    if m.get("papel"):
        p.append(">" + m["papel"])
    return au + (f" [{' · '.join(p)}]" if p else "")


def texto_fala(f: dict, nivel: int, inteira: bool, cortada: bool) -> str:
    """Vai no fim da linha da fala. Fala cortada ganha a ideia primeiro: 8 palavras com o sentido valem mais que 4 do começo da frase."""
    if nivel <= 0 or nivel == 1 and not inteira:
        return ""
    p = []
    if f.get("ideia") and (nivel >= 3 or nivel == 2 and (cortada or len(f["texto"].split()) > 12)):
        p.append(f["ideia"])
    if f.get("enfase"):
        p.append(f"ênf={f['enfase']}")
    if f.get("emocao") and nivel >= 2:
        p.append("♥" + f["emocao"].replace("·energia ", "·") + MARCA.get(f.get("confianca"), ""))
    if f.get("virada") and nivel >= 4:
        p.append(f"vira {f['virada']}")
    if f.get("funcao"):
        p.append(f["funcao"])
    ap = f.get("apoio_sugerido") or []
    if nivel <= 2:
        ap = [a for a in ap if a["no_material"]][:1] or (ap[:1] if nivel == 2 else [])
    if ap:
        if nivel == 1:                                   # o M.. já está descrito na linha dele
            p.append("apoio=" + (ap[0].get("m") or ap[0]["pt"]))
        else:
            p.append("apoio=" + "; ".join(f"{a['pt']} ({a.get('m') or ('existe' if a['no_material'] else 'falta')})" for a in ap))
    return " " + " · ".join(p) if p else ""


def texto_musica(ms: dict, nivel: int) -> str:
    t = f"# música sugerida pelo material: {ms['frase']}"
    if nivel >= 2:
        t += ". Curva (energia 1-5): " + ", ".join(f"{p['de']}..{p['ate']} {p['emocao']} {p['energia']:g}" for p in ms["curva"])
    return t
