"""BIBLIOTECA da casa: trilhas e efeitos sonoros com licença registrada (fila do dono, item E).

Regra: nada toca num filme sem licença registrada que permita uso comercial (vídeo de cliente e anúncio).
- `<dados>/biblioteca/trilhas.json` e `sfx.json`: um item por som, com a ficha da licença (tipo, fonte, autor, link dos
  termos, atribuição, quem registrou e quando). O áudio fica no armazenamento em `biblioteca/{trilhas,sfx}/<id>.wav`
  (no volume do servidor; o backup leva as fichas, não o áudio).
- Entrada por link (Dropbox ou Drive, como o material): baixa, converte para WAV 48 kHz, mede duração e, na trilha,
  o andamento (BPM) e a fase da batida, que o resolvedor usa para cortar na batida.
- `trilhas_validas()` é o que o diretor e o resolvedor enxergam: só item ativo, com licença válida e áudio presente.
  Efeito sonoro com o nome que o modelo pede (abre, chip, cta, embaralha, impacto, risco…) substitui o sintético.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import tempfile
import threading
import time

import numpy as np

TIPOS_LICENCA = {"propria": "gravada ou composta pela creat.MTT", "comprada": "biblioteca paga (Artlist, Epidemic, Musicbed…)",
                 "gerada_ia": "gerada por IA em plano que permite uso comercial", "livre": "livre de direitos (CC0, licença Pixabay…)"}
NOMES_SFX = ("abre", "chip", "cta", "embaralha", "impacto", "risco", "whoosh_curto", "hit_boom_grave")
ID_OK = re.compile(r"^[a-z0-9][a-z0-9_-]{1,40}$")
SR = 48000
_TRAVA = threading.Lock()


def _agora() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _raiz(cfg) -> pathlib.Path:
    return pathlib.Path(cfg.dados) / "biblioteca"


def _arq(cfg, tipo: str) -> pathlib.Path:
    return _raiz(cfg) / ("trilhas.json" if tipo == "trilha" else "sfx.json")


def ler(cfg, tipo: str) -> list[dict]:
    try:
        d = json.loads(_arq(cfg, tipo).read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _gravar(cfg, tipo: str, itens: list[dict]) -> None:
    arq = _arq(cfg, tipo)
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_name(arq.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(itens, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, arq)


def problema_licenca(lic: dict | None) -> str | None:
    """None se a licença permite usar em vídeo de cliente; senão, o motivo (em pt-BR)."""
    if not isinstance(lic, dict):
        return "sem licença registrada"
    if lic.get("tipo") not in TIPOS_LICENCA:
        return "tipo de licença desconhecido"
    if not str(lic.get("fonte") or "").strip():
        return "falta dizer de onde veio (fonte)"
    if lic.get("uso_comercial") is not True:
        return "licença não confirmada para uso comercial"
    return None


def _audio_ok(arm, item: dict) -> bool:
    try:
        return bool(item.get("chave")) and arm is not None and arm.existe(item["chave"])
    except Exception:  # noqa: BLE001
        return False


def trilhas_validas(cfg, arm=None) -> tuple[list[dict], list[str]]:
    """(trilhas que podem tocar, avisos do que ficou de fora). Item antigo sem licença fica de fora."""
    ok, fora = [], []
    for t in ler(cfg, "trilha"):
        if t.get("ativo") is False:
            continue
        prob = problema_licenca(t.get("licenca"))
        if prob:
            fora.append(f"trilha {t.get('id')}: {prob}")
        elif arm is not None and not _audio_ok(arm, t):
            fora.append(f"trilha {t.get('id')}: áudio não encontrado")
        else:
            ok.append(t)
    return ok, fora


def pasta_sfx(cfg) -> pathlib.Path:
    """Onde a montagem procura `<nome>.wav` licenciado (montagem/trilha.som olha `<pasta>/sfx/<nome>.wav`)."""
    return pathlib.Path(cfg.dados) / "armazenamento" / "biblioteca"


# ---------------------------------------------------------------- medição
def ler_wav(p: pathlib.Path) -> tuple[np.ndarray, int]:
    import soundfile as sf
    x, sr = sf.read(str(p), dtype="float32", always_2d=True)
    return x.mean(axis=1), sr


def andamento(x: np.ndarray, sr: int) -> tuple[float | None, float]:
    """(BPM, fase em s da 1ª batida) pela autocorrelação do fluxo de energia (onsets). None se não houver pulso claro."""
    hop = max(1, sr // 100)                              # 10 ms
    n = len(x) // hop
    if n < 400:
        return None, 0.0
    q = x[: n * hop].astype(np.float64).reshape(n, hop)
    e = np.log10((q * q).mean(axis=1) + 1e-10)
    fluxo = np.maximum(0.0, np.diff(e, prepend=e[0]))
    fluxo -= fluxo.mean()
    ac = np.correlate(fluxo, fluxo, "full")[n - 1:]
    if ac[0] <= 0:
        return None, 0.0
    ac /= ac[0]
    lag_min, lag_max = int(6000 / 180), int(6000 / 70)     # 70 a 180 BPM, em quadros de 10 ms
    lags = np.arange(lag_min, min(lag_max, n - 1) + 1)
    if not len(lags):
        return None, 0.0
    pont = ac[lags] + 0.5 * ac[np.minimum(2 * lags, n - 1)]   # reforça o lag cujo dobro também bate
    k = int(lags[int(np.argmax(pont))])
    if ac[k] < 0.08:
        return None, 0.0
    # refino sub-quadro pela parábola
    a, b, c = ac[k - 1], ac[k], ac[min(k + 1, n - 1)]
    desl = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
    periodo = (k + float(np.clip(desl, -0.5, 0.5))) / 100.0
    bpm = 60.0 / periodo
    # fase: deslocamento do pente de batidas que mais coincide com os onsets
    passo = periodo * 100
    melhor, fase = -1.0, 0.0
    for f in range(int(passo)):
        idx = (f + np.arange(0, n / passo) * passo).astype(int)
        idx = idx[idx < n]
        s = float(fluxo[idx].sum())
        if s > melhor:
            melhor, fase = s, f / 100.0
    return round(bpm, 2), round(fase, 3)


def converter(origem: pathlib.Path, destino: pathlib.Path, *, max_s: float) -> float:
    """Qualquer áudio (ou vídeo com áudio) -> WAV 48 kHz estéreo 16 bits. Devolve a duração."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_name(destino.name + ".tmp.wav")
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(origem), "-vn", "-t", f"{max_s:.0f}", "-ac", "2", "-ar", str(SR),
                        "-c:a", "pcm_s16le", str(tmp)], capture_output=True, text=True)
    if r.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise ValueError("esse arquivo não tem áudio que eu consiga ler")
    import soundfile as sf
    dur = float(sf.info(str(tmp)).duration)
    if dur < 0.05:
        tmp.unlink(missing_ok=True)
        raise ValueError("o áudio está vazio")
    os.replace(tmp, destino)
    return dur


# ---------------------------------------------------------------- entrada
def _ident(titulo: str, existentes: set[str]) -> str:
    import unicodedata
    base = unicodedata.normalize("NFKD", titulo.lower())
    base = re.sub(r"[^a-z0-9]+", "-", "".join(c for c in base if not unicodedata.combining(c))).strip("-")[:30] or "som"
    i, ident = 1, base
    while ident in existentes:
        i += 1
        ident = f"{base}-{i}"
    return ident


def registrar(cfg, arm, arquivo: pathlib.Path, *, tipo: str, titulo: str, licenca: dict, clima: str | None = None,
              nome: str | None = None, origem_url: str | None = None, geracao: dict | None = None, ficha: dict | None = None,
              ident: str | None = None) -> dict:
    """Converte, mede e registra. Recusa sem licença válida. Efeito com o mesmo nome substitui o anterior.
    `geracao`: ficha da trilha gerada por IA (modelo, rota, pedido, custo, bpm alvo; motor/provedores/musica_lyria.py).
    `ficha` (15/12, onda 2): campos do acervo medidos na catalogação (energia, clima canônico, loudness, origem, tags...);
    só entram as chaves de CAMPOS_FICHA. `ident`: id fixo do acervo (o mesmo do índice), para subir de novo sem duplicar."""
    if tipo not in ("trilha", "sfx"):
        raise ValueError("tipo deve ser trilha ou sfx")
    prob = problema_licenca(licenca)
    if prob:
        raise ValueError(f"não registro som sem licença válida: {prob}")
    if tipo == "sfx" and (not nome or not ID_OK.match(nome)):
        raise ValueError("o efeito precisa de um nome curto (ex.: impacto, chip, cta)")
    with _TRAVA:
        itens = ler(cfg, tipo)
        if tipo == "trilha" and ident is not None:
            if not ID_OK.match(ident):
                raise ValueError("id do acervo inválido")
        else:
            ident = nome if tipo == "sfx" else _ident(titulo, {i.get("id") for i in itens})
        chave = f"biblioteca/{'trilhas' if tipo == 'trilha' else 'sfx'}/{ident}.wav"
        with tempfile.TemporaryDirectory() as d:
            wav = pathlib.Path(d) / "a.wav"
            dur = converter(arquivo, wav, max_s=600 if tipo == "trilha" else 15)
            bpm, fase = andamento(*ler_wav(wav)) if tipo == "trilha" else (None, 0.0)
            ouvida = {}
            if tipo == "trilha":                                  # o editor ouve a música: virada, partes e tom (motor/musica.py)
                try:
                    from motor import musica
                    ouvida = musica.mapa(*ler_wav(wav), bpm, fase)
                except Exception:  # noqa: BLE001 - música sem mapa continua valendo (corte na batida como antes)
                    ouvida = {}
            arm.gravar(chave, wav)
        item = {"id": ident, "tipo": tipo, "titulo": titulo.strip()[:80], "chave": chave, "dur": round(dur, 2), "ativo": True,
                "licenca": {**{k: licenca.get(k) for k in ("tipo", "fonte", "autor", "termos_url", "atribuicao")},
                            "uso_comercial": True, "registrado_em": _agora()}, "origem_url": origem_url}
        if tipo == "trilha":
            item.update(bpm=bpm or 120.0, bpm_medido=bpm is not None, fase=fase, clima=(clima or "").strip()[:40] or None)
            item.update({k: v for k, v in ouvida.items() if v})
            # 15/12 (onda 2): ficha do acervo (energia, loudness, origem...). O clima fica como veio: a escolha traduz texto livre
            # ("animado", "oferta") para o clima canônico na hora (`clima_canonico`), sem reescrever fichas antigas.
            for k, v in (ficha or {}).items():
                if (k in CAMPOS_FICHA or k in CAMPOS_MEDIDOS) and v is not None:
                    item[k] = v
            if ficha and ficha.get("bpm"):
                item["bpm_medido"] = True
        if geracao:
            item["geracao"] = {**{k: geracao[k] for k in ("modelo", "rota", "prompt", "custo_usd", "bpm_alvo", "dur_pedida", "curva",
                                                           "marca_dagua", "mime") if geracao.get(k) is not None}, "gerada_em": _agora()}
        itens = [i for i in itens if i.get("id") != ident] + [item]
        _gravar(cfg, tipo, itens)
        return item


def retirar(cfg, tipo: str, ident: str) -> bool:
    with _TRAVA:
        itens = ler(cfg, tipo)
        achou = False
        for i in itens:
            if i.get("id") == ident:
                i["ativo"], i["retirado_em"], achou = False, _agora(), True
        if achou:
            _gravar(cfg, tipo, itens)
        return achou


def sfx_da_casa() -> list[dict]:
    """Efeitos da casa embutidos no kit (sempre disponíveis; um efeito registrado com o mesmo nome vence)."""
    from motor import config
    try:
        d = json.loads((config.KIT / "assets" / "sfx" / "sfx.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [dict(s, origem="kit") for s in d.get("sfx", []) if (config.KIT / "assets" / "sfx" / s.get("arquivo", "")).exists()]


def listar(cfg, arm=None) -> dict:
    def ficha(i):
        prob = problema_licenca(i.get("licenca"))
        return {**{k: i.get(k) for k in ("id", "tipo", "titulo", "dur", "bpm", "bpm_medido", "clima", "ativo", "licenca", "geracao",
                                         "energia", "tom", "virada", "origem", "descricao")},
                "pode_tocar": bool(i.get("ativo", True)) and prob is None and (arm is None or _audio_ok(arm, i)), "problema": prob}
    proprios = [ficha(i) for i in ler(cfg, "sfx")]
    ativos = {s["id"] for s in proprios if s.get("ativo", True)}
    casa = [dict({k: s.get(k) for k in ("id", "tipo", "titulo", "dur", "licenca")}, ativo=True, pode_tocar=s["id"] not in ativos, origem="kit",
                 problema=("substituído pelo efeito que você registrou" if s["id"] in ativos else None)) for s in sfx_da_casa()]
    return {"trilhas": [ficha(i) for i in ler(cfg, "trilha")], "sfx": proprios + casa,
            "tipos_licenca": TIPOS_LICENCA, "nomes_sfx": list(NOMES_SFX)}


# ================================================================ acervo com ficha (onda 2, 15/12)
# Por quê (releitura de 15/12, item crítico 6): a biblioteca no ar tinha UMA trilha ("70 Abas") e ela tocou nos 108 EDLs,
# de supermercado a bastidor; e trilha pedida que não existia virava a primeira da lista. Daqui para baixo: cada trilha tem
# ficha medida (clima, energia, bpm, tom, partes, virada, loudness), a escolha é por clima e energia, não repete a trilha
# dos últimos filmes do mesmo cliente e nunca troca em silêncio (todo desvio do pedido vira aviso com o motivo).

CLIMAS_CANONICOS: dict[str, tuple[str, ...]] = {
    "energetico": ("energetico", "energia", "animado", "agito", "festa", "explosivo", "intenso", "esporte", "academia", "treino",
                   "pulsante", "eletronico", "edm", "dance", "viral", "adrenalina", "rapido"),
    "emocional": ("emocional", "emocao", "emocionante", "sensivel", "delicado", "nostalgico", "saudade", "piano", "inspirador",
                  "esperanca", "depoimento", "tocante", "afeto", "familia", "homenagem"),
    "corporativo": ("corporativo", "institucional", "empresa", "profissional", "confiavel", "tecnologia", "moderno", "comunicado",
                    "apresentacao", "negocio", "luxo", "premium", "elegante", "sofisticado", "clean"),
    "varejo": ("varejo", "oferta", "promocao", "preco", "supermercado", "mercado", "loja", "desconto", "liquidacao", "feirao",
               "compras", "alegre", "divertido", "feliz", "produto", "encarte"),
    "cinematografico": ("cinematografico", "cinema", "epico", "trailer", "dramatico", "grandioso", "suspense", "tensao", "revelacao",
                        "filme", "abertura", "heroico", "misterio"),
    "lofi": ("lofi", "lo-fi", "calmo", "suave", "relaxado", "tranquilo", "chill", "bastidor", "cafe", "aconchegante", "leve",
             "intimista", "ambiente", "jazz"),
    "urbano": ("urbano", "hip hop", "hiphop", "trap", "rap", "rua", "street", "confiante", "atitude", "808", "moda", "boom bap",
               "drill", "grave"),
    "tropical": ("tropical", "brasileiro", "brasil", "samba", "funk", "pagode", "forro", "bossa", "axe", "verao", "praia",
                 "carnaval", "piseiro", "baile", "nordeste", "mpb"),
}
CAMPOS_FICHA = ("energia", "energia_alvo", "energia_medida", "lufs", "pico_dbtp", "ganho_db", "origem", "tags", "descricao",
                "instrumentos", "clipe_pct", "silencio_max_s", "brilho", "densidade", "ouvida_em", "acervo")
# medidas que a catalogação já fez com o andamento certo (bpm declarado pelo compositor ou pelo pedido, conferido no áudio):
# o registrar mediria de novo só pelo pulso e erra metade/dobro/3:2 em música sincopada (funk, samba, trap; medido em 15/12)
CAMPOS_MEDIDOS = ("bpm", "fase", "virada", "secoes", "tom", "tom_origem", "bpm_ouvido")
ALVO_LUFS, TETO_DBTP = -14.0, -1.0
JANELA_RECENTES = 3                      # últimos filmes do mesmo cliente que a escolha não repete (prova da onda 2)


def _sem_acento(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def clima_canonico(texto: str | None) -> str | None:
    """Texto livre do diretor ou da ficha ("animado, oferta de verão") -> um dos 8 climas do acervo, ou None.
    Ganha o clima com mais palavras no texto; empate fica com o que aparece primeiro."""
    t = _sem_acento(texto or "").replace("_", " ").replace("-", " ")
    if not t.strip():
        return None
    melhor, pos_m, pts_m = None, 10 ** 9, 0
    for canon, chaves in CLIMAS_CANONICOS.items():
        achadas = [t.find(k.replace("-", " ")) for k in chaves if k.replace("-", " ") in t]
        if not achadas:
            continue
        pts, pos = len(achadas), min(achadas)
        if pts > pts_m or (pts == pts_m and pos < pos_m):
            melhor, pos_m, pts_m = canon, pos, pts
    return melhor


# ---------------------------------------------------------------- ouvir a trilha (análise de áudio)
def loudness(x: np.ndarray, sr: int) -> float:
    """LUFS integrado (BS.1770, pyloudnorm, o mesmo medidor do master da montagem). x mono ou (n, 2)."""
    import pyloudnorm as pyln
    v = float(pyln.Meter(sr).integrated_loudness(np.asarray(x, dtype=np.float64)))
    return v if np.isfinite(v) else -99.0


def pico_real(x: np.ndarray) -> float:
    """Pico real aproximado (dBTP) por sobreamostragem 4x."""
    from scipy.signal import resample_poly
    y = np.asarray(x, dtype=np.float64)
    if y.ndim == 1:
        y = y[:, None]
    p = 0.0
    for c in range(y.shape[1]):
        for i in range(0, len(y), 48000 * 20):          # em pedaços: música de 3 min sem pico de memória
            p = max(p, float(np.abs(resample_poly(y[i:i + 48000 * 20, c], 4, 1)).max(initial=0.0)))
    return round(20 * np.log10(p + 1e-12), 2)


def clipes(x: np.ndarray) -> float:
    """% de amostras em platô de clipe: 3+ amostras seguidas no mesmo valor perto do fundo de escala (>= 0,98)."""
    y = np.asarray(x, dtype=np.float32)
    if y.ndim == 2:
        y = np.abs(y).max(axis=1)
    else:
        y = np.abs(y)
    alto = y >= 0.98
    if not alto.any():
        return 0.0
    igual = np.concatenate([[False], np.isclose(y[1:], y[:-1], atol=1e-5)]) & alto
    plato = igual & np.concatenate([[False], igual[:-1]])           # 3 seguidas: a atual e a anterior repetem
    return round(100.0 * float(plato.sum()) / len(y), 4)


def silencios(x: np.ndarray, sr: int, limiar_db: float = -50.0) -> tuple[float, float]:
    """(maior silêncio interno em s, % de silêncio) em janelas de 100 ms abaixo de `limiar_db` dBFS RMS.
    Os 2 s finais não contam (cauda do acorde final é natural)."""
    y = np.asarray(x, dtype=np.float32)
    if y.ndim == 2:
        y = y.mean(axis=1)
    h = sr // 10
    n = len(y) // h
    if n == 0:
        return 0.0, 100.0
    q = y[: n * h].reshape(n, h)
    db = 10 * np.log10(np.einsum("ij,ij->i", q, q, dtype=np.float64) / h + 1e-12)
    corpo = db[: max(1, n - 20)]
    mudo = corpo < limiar_db
    maior, corrida = 0, 0
    for m in mudo:
        corrida = corrida + 1 if m else 0
        maior = max(maior, corrida)
    return round(maior * 0.1, 2), round(100.0 * float(mudo.mean()), 2)


def _densidade_brilho(y: np.ndarray, sr: int) -> tuple[float, float]:
    """(ataques por segundo, centroide espectral médio em Hz): os dois ouvidos da energia além do andamento."""
    hop = max(1, sr // 100)
    n = len(y) // hop
    if n < 50:
        return 0.0, 0.0
    q = y[: n * hop].astype(np.float64).reshape(n, hop)
    e = np.log10((q * q).mean(axis=1) + 1e-10)
    fl = np.maximum(0.0, np.diff(e, prepend=e[0]))
    lim = fl.mean() + 1.5 * fl.std()
    picos = (fl[1:-1] > lim) & (fl[1:-1] >= fl[:-2]) & (fl[1:-1] >= fl[2:])
    dens = float(picos.sum()) / (len(y) / sr)
    nfft = 4096
    freqs = np.fft.rfftfreq(nfft, 1 / sr)
    cents = []
    for i in range(0, len(y) - nfft, max(nfft, len(y) // 60)):
        m = np.abs(np.fft.rfft(y[i:i + nfft] * np.hanning(nfft)))
        if m.sum() > 1e-6:
            cents.append(float((freqs * m).sum() / m.sum()))
    return round(dens, 2), round(float(np.median(cents)) if cents else 0.0, 1)


def energia_de(bpm: float | None, densidade: float, brilho: float) -> int:
    """Energia 1..5 pelo que se ouve: andamento, ataques por segundo e brilho. Pesos ajustados em 15/12 nas 34 trilhas do acervo
    contra a energia pedida a cada uma (24 de 34 iguais, nenhuma a mais de 2 de distância); o arpejo rápido de uma balada
    contava como "muitos ataques" e dava energia 5 a piano lento, por isso os ataques pesam pouco. Passe o andamento CERTO
    (o conferido), não o medido cru: o medidor erra 3:2 e dobro em música sincopada."""
    b = float(np.clip(((bpm or 100.0) - 70.0) / 80.0, 0, 1))        # 70 bpm -> 0, 150 -> 1
    d = float(np.clip((densidade - 1.0) / 6.0, 0, 1))               # 1 ataque/s -> 0, 7 -> 1
    br = float(np.clip((brilho - 900.0) / 2600.0, 0, 1))            # 900 Hz -> 0, 3,5 kHz -> 1
    s = 0.40 * b + 0.10 * d + 0.50 * br
    return int(np.clip(1 + round(s * 4.4), 1, 5))


def ouvir(x: np.ndarray, sr: int) -> dict:
    """Ficha medida de uma trilha (x mono ou estéreo): dur, bpm, fase, tom, partes, virada, loudness, pico, clipe, silêncio,
    densidade, brilho e energia medida. É o que o acervo grava e o que o resolvedor usa (bpm/fase/virada/secoes)."""
    from motor import musica
    y = np.asarray(x, dtype=np.float32)
    mono = y.mean(axis=1) if y.ndim == 2 else y
    bpm, fase = andamento(mono, sr)
    mp = musica.mapa(mono, sr, bpm, fase)
    dens, bri = _densidade_brilho(mono, sr)
    sil_max, sil_pct = silencios(mono, sr)
    return {"dur": round(len(mono) / sr, 2), "bpm": bpm, "bpm_medido": bpm is not None, "fase": fase, "tom": mp.get("tom"),
            "virada": mp.get("virada"), "secoes": mp.get("secoes") or [], "lufs": round(loudness(y, sr), 2),
            "pico_dbtp": pico_real(y), "clipe_pct": clipes(y), "silencio_max_s": sil_max, "silencio_pct": sil_pct,
            "densidade": dens, "brilho": bri, "energia_medida": energia_de(bpm, dens, bri)}


def problemas_audio(f: dict, *, alvo_lufs: float = ALVO_LUFS) -> list[str]:
    """O que impede a trilha de entrar no acervo (vazio = boa). Lê a ficha de `ouvir` da versão JÁ normalizada."""
    out = []
    if f.get("dur", 0) < 25:
        out.append(f"curta demais ({f.get('dur')} s; o acervo pede pelo menos 25 s)")
    if f.get("clipe_pct", 0) > 0.01:
        out.append(f"clipe em {f['clipe_pct']}% das amostras")
    if f.get("silencio_max_s", 0) > 1.5:
        out.append(f"silêncio de {f['silencio_max_s']} s no meio")
    if abs(f.get("lufs", -99) - alvo_lufs) > 1.0:
        out.append(f"loudness {f.get('lufs')} LUFS fora do alvo {alvo_lufs} (±1)")
    if f.get("pico_dbtp", 0) > TETO_DBTP + 0.3:
        out.append(f"pico real {f.get('pico_dbtp')} dBTP acima de {TETO_DBTP}")
    if not f.get("secoes"):
        out.append("sem partes medidas (a música não muda de energia)")
    return out


def inicio_som(x: np.ndarray, sr: int, limiar_db: float = -50.0) -> int:
    """Primeira amostra com som (acima de `limiar_db`), menos 10 ms. `normalizar` corta o silêncio antes dela."""
    y = np.asarray(x, dtype=np.float32)
    env = np.abs(y).max(axis=1) if y.ndim == 2 else np.abs(y)
    acima = np.nonzero(env > 10 ** (limiar_db / 20))[0]
    return int(max(0, acima[0] - int(0.01 * sr))) if len(acima) else 0


def fase_com_bpm(x: np.ndarray, sr: int, bpm: float) -> float:
    """Fase (s da 1a batida) para um andamento conhecido: o pente de batidas que mais coincide com os ataques."""
    y = np.asarray(x, dtype=np.float32)
    mono = y.mean(axis=1) if y.ndim == 2 else y
    hop = max(1, sr // 100)
    n = len(mono) // hop
    if n < 50 or not bpm:
        return 0.0
    q = mono[: n * hop].astype(np.float64).reshape(n, hop)
    e = np.log10((q * q).mean(axis=1) + 1e-10)
    fluxo = np.maximum(0.0, np.diff(e, prepend=e[0]))
    passo = 6000.0 / bpm
    melhor, fase = -1.0, 0.0
    for f in range(int(passo)):
        idx = (f + np.arange(0, n / passo) * passo).astype(int)
        idx = idx[idx < n]
        s = float(fluxo[idx].sum())
        if s > melhor:
            melhor, fase = s, f / 100.0
    return round(fase, 3)


def bpm_confere(medido: float | None, declarado: float | None, tol: float = 0.04) -> tuple[float | None, bool]:
    """(andamento, bateu). Bate quando o medido é o declarado ou uma razão comum de erro do medidor (1/2, 2, 2/3, 3/2, 3/4,
    4/3): aí vale o declarado (exato). Sem declarado vale o medido. Quando não bate, quem chama decide: na trilha feita por
    código o declarado é a verdade (a grade foi escrita nele); na gerada por IA, o medido (o modelo nem sempre obedece)."""
    if not declarado:
        return medido, medido is not None
    if not medido:
        return float(declarado), False
    for r in (1.0, 0.5, 2.0, 2 / 3, 1.5, 0.75, 4 / 3):
        if abs(medido / (declarado * r) - 1) <= tol:
            return float(declarado), True
    return float(declarado), False


def normalizar(x: np.ndarray, sr: int, *, alvo_lufs: float = ALVO_LUFS, teto_dbtp: float = TETO_DBTP) -> tuple[np.ndarray, float]:
    """Leva a trilha a `alvo_lufs` (ganho único) e segura o pico real em `teto_dbtp` com limitador suave (só onde passa).
    Devolve (áudio, ganho em dB). Silêncio do começo sai (a música começa no primeiro som)."""
    y = np.asarray(x, dtype=np.float32)
    if y.ndim == 1:
        y = np.stack([y, y], 1)
    y = y[inicio_som(y, sr):]
    ganho = alvo_lufs - loudness(y, sr)
    y = (y * 10 ** (ganho / 20)).astype(np.float32)
    # limitador com antecipação (5 ms): o ganho de cada amostra é o mínimo exigido na vizinhança, alisado; só age nos picos.
    # (15/12: o joelho por tanh deixava trilha com pico alto até 1,7 LU abaixo do alvo, ex.: carrinho-cheio a -15,7 LUFS)
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    jan = max(3, int(0.005 * sr))
    margem = 0.4
    for _ in range(5):                                     # o pico real (entre amostras) pode passar: baixa o limiar e repete
        teto = 10 ** ((teto_dbtp - margem) / 20)
        for _ in range(3):
            a = np.abs(y).max(axis=1)
            if a.max() <= teto:
                break
            r = np.minimum(1.0, teto / np.maximum(a, 1e-9))
            g = uniform_filter1d(minimum_filter1d(r, size=2 * jan + 1), size=jan)
            y = (y * g[:, None]).astype(np.float32)
        pk = pico_real(y)
        if pk <= teto_dbtp:
            break
        margem += pk - teto_dbtp + 0.1
    pk = pico_real(y)
    if pk > teto_dbtp:                                     # garantia final: ganho global pelo excesso (como o master da montagem)
        y = y * np.float32(10 ** ((teto_dbtp - pk - 0.05) / 20))
    return y.astype(np.float32), round(float(ganho), 2)


# ---------------------------------------------------------------- escolher a trilha
def _energia_alvo(dt: dict | None) -> int | None:
    """Energia que a direção pede: média entre o pico e a média da curva (a trilha precisa aguentar o auge sem gritar o filme todo)."""
    c = [int(v) for v in ((dt or {}).get("curva") or []) if isinstance(v, (int, float))]
    if not c:
        return None
    return round((max(c) + sum(c) / len(c)) / 2)


def _sorteio(semente: str, tid: str) -> float:
    import hashlib
    return int(hashlib.sha1(f"{semente}|{tid}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def escolher(trilhas: list[dict], *, pedida: str | None = None, clima: str | None = None, energia: int | None = None,
             recentes: list[str] | tuple = (), semente: str = "", respeitar_pedida: bool = False) -> tuple[dict | None, list[str]]:
    """(trilha, avisos). Regras de 15/12:
    - `pedida` que existe e não tocou nos últimos filmes do cliente: é ela.
    - `pedida` que existe mas tocou nos últimos filmes: troca pela melhor do mesmo clima, COM aviso; só fica se `respeitar_pedida`
      (pedido do dono pelo nome, ex.: troca de música escolhida na tela).
    - `pedida` que não existe: aviso com o nome pedido e o que entrou no lugar (nunca a primeira da lista em silêncio).
    - sem pedida: a de clima canônico igual, energia mais perto e fora de `recentes`; o desempate varia com a `semente`
      (o projeto), para dois filmes do mesmo clima não saírem sempre com a mesma.
    `recentes`: ids das trilhas dos últimos filmes do mesmo cliente, do mais novo ao mais velho."""
    avisos: list[str] = []
    if not trilhas:
        if pedida:
            avisos.append(f"trilha {pedida} pedida, mas o acervo está vazio: o filme sai sem música")
        return None, avisos
    rec = [r for r in (recentes or []) if r]
    por_id = {t.get("id"): t for t in trilhas}
    c_alvo = clima_canonico(clima)
    if pedida and pedida in por_id:
        t = por_id[pedida]
        if pedida not in rec or respeitar_pedida:
            if pedida in rec:
                avisos.append(f"trilha {pedida} já tocou num dos últimos filmes deste cliente; mantida porque foi pedida pelo nome")
            return t, avisos
        c_alvo = c_alvo or clima_canonico(t.get("clima"))
        energia = energia or t.get("energia")

    def custo(t: dict) -> float:
        ct = clima_canonico(t.get("clima"))
        c = 0.0 if not c_alvo or ct == c_alvo else (1.6 if ct else 1.2)
        e = t.get("energia")
        if energia and e:
            c += 0.6 * abs(int(e) - int(energia))
        return c + 0.35 * _sorteio(semente, str(t.get("id")))

    livres = [t for t in trilhas if t.get("id") not in rec]
    # 15/12 (revisão da onda 2): trilha sem ficha (sem clima e sem energia, como a 70-abas de antes do acervo) só toca quando
    # pedida pelo nome. Na escolha automática ela vencia por estar sozinha e o filme refeito saía com a mesma música de sempre.
    # Se o acervo inteiro é sem ficha (bancada, testes), vale como antes.
    com_ficha = [t for t in livres if t.get("clima") or t.get("energia")]
    livres = com_ficha or livres
    if not livres:
        # todas tocaram nos últimos filmes: repete a que tocou há mais tempo (a última da lista de recentes)
        idade = {tid: i for i, tid in enumerate(rec)}
        escolha = max(trilhas, key=lambda t: (idade.get(t.get("id"), -1), -custo(t)))
        avisos.append(f"todas as trilhas do acervo tocaram nos últimos filmes deste cliente; repeti a mais antiga ({escolha.get('id')})")
        if pedida and pedida not in por_id:
            avisos.insert(0, f"trilha {pedida} não está no acervo; usei {escolha.get('id')}")
        return escolha, avisos
    escolha = min(livres, key=custo)
    if c_alvo and clima_canonico(escolha.get("clima")) != c_alvo:
        avisos.append(f"não há trilha de clima {c_alvo} livre no acervo; usei {escolha.get('id')} ({escolha.get('clima') or 'sem clima'})")
    if pedida and pedida in por_id:
        avisos.append(f"trilha {pedida} tocou num dos últimos filmes deste cliente; troquei por {escolha.get('id')}, do mesmo clima")
    elif pedida:
        avisos.insert(0, f"trilha {pedida} não está no acervo; usei {escolha.get('id')} pelo clima {c_alvo or 'pedido'}")
    return escolha, avisos


def escolher_da_direcao(trilhas: list[dict], dt: dict | None, *, cliente: str | None = None, projeto: str | None = None,
                        recentes: list[str] | None = None, respeitar_pedida: bool = False, cfg=None) -> tuple[dict | None, list[str]]:
    """O que o resolvedor chama (no lugar de `_trilha`): lê `trilha.id`/`ids`, `clima` e `curva` da direção e devolve
    (trilha, avisos). `recentes` None: lê o livro de uso do cliente (`recentes`), fora o projeto atual."""
    dt = dt or {}
    pedida = dt.get("id") or (dt.get("ids") or [None])[0]
    if recentes is None:
        recentes = []
        if cliente:
            try:
                from motor import config
                c = cfg or config.carregar()
                recentes = recentes_do_cliente(c, cliente, fora_projeto=projeto)
                # 15/12 (revisão da onda 2): ajuste pontual e conserto mantêm a trilha.id da versão anterior. Se essa trilha
                # também tocou num dos últimos filmes do cliente, a v2 trocava a música sem ninguém pedir. A trilha que o
                # PRÓPRIO projeto já toca continua, sem aviso.
                if pedida and pedida == trilha_do_projeto(c, projeto):
                    recentes = [r for r in recentes if r != pedida]
            except Exception:  # noqa: BLE001 - sem o livro, escolhe só por clima e energia
                recentes = []
    return escolher(trilhas, pedida=pedida, clima=dt.get("clima"), energia=_energia_alvo(dt), recentes=recentes,
                    semente=str(projeto or ""), respeitar_pedida=respeitar_pedida)


def sugerir_troca(trilhas: list[dict], atual: str | None, *, clima: str | None = None, energia: int | None = None,
                  recentes: list[str] | tuple = (), semente: str = "") -> tuple[dict | None, str]:
    """«Mude a música» sem nome: (trilha nova, motivo). Nunca devolve a atual nem uma dos últimos filmes do cliente; sem
    alternativa, devolve (None, recusa explicada) em vez de repetir em silêncio."""
    fora = {atual, *recentes}
    candidatas = [t for t in trilhas if t.get("id") not in fora]
    if not candidatas:
        n = len(trilhas)
        return None, (f"não troco: o acervo tem {n} trilha{'s' if n != 1 else ''} e todas já tocaram neste filme ou nos últimos "
                      "filmes deste cliente; mande uma música com licença ou peça uma nova")
    t, av = escolher(candidatas, clima=clima, energia=energia, semente=semente)
    return t, f"troquei por {t.get('id')} ({t.get('clima') or 'sem clima'}, energia {t.get('energia') or '?'})" + (f"; {av[0]}" if av else "")


# ---------------------------------------------------------------- livro de uso (o que tocou em cada filme do cliente)
def _arq_uso(cfg) -> pathlib.Path:
    return _raiz(cfg) / "uso_trilhas.json"


def anotar_uso(cfg, *, cliente: str | None, projeto: str, versao: str, trilha: str | None) -> None:
    """Registra a trilha de uma versão (chamar quando o EDL da versão é gravado). Mesmo projeto+versão substitui."""
    if not trilha or not projeto:
        return
    from motor.entregas_r2 import slug
    with _TRAVA:
        arq = _arq_uso(cfg)
        try:
            itens = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            itens = []
        itens = [i for i in itens if not (i.get("projeto") == projeto and i.get("versao") == versao)]
        itens.append({"cliente": slug(cliente) if cliente else None, "projeto": projeto, "versao": versao, "trilha": trilha, "em": _agora()})
        arq.parent.mkdir(parents=True, exist_ok=True)
        tmp = arq.with_name(arq.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(itens[-5000:], ensure_ascii=False, indent=0), encoding="utf-8")
        os.replace(tmp, arq)


def recentes_do_cliente(cfg, cliente: str | None, *, fora_projeto: str | None = None, n: int = JANELA_RECENTES) -> list[str]:
    """Trilhas dos últimos `n` filmes (projetos) do cliente, do mais novo ao mais velho; de cada filme vale a última versão.
    O projeto atual fica de fora: num ajuste pontual a trilha da versão anterior pode continuar."""
    if not cliente:
        return []
    from motor.entregas_r2 import slug
    alvo = slug(cliente)
    try:
        itens = json.loads(_arq_uso(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    filmes: list[str] = []
    ultima: dict[str, str] = {}
    for i in reversed(itens):                                   # do mais novo para o mais velho
        p = i.get("projeto")
        if i.get("cliente") != alvo or not p or p == fora_projeto or p in ultima:
            continue
        ultima[p] = i.get("trilha")
        filmes.append(p)
        if len(filmes) >= n:
            break
    return list(dict.fromkeys(ultima[p] for p in filmes if ultima.get(p)))


def trilha_do_projeto(cfg, projeto: str | None) -> str | None:
    """15/12 (revisão da onda 2): a trilha da última versão anotada deste projeto (None sem livro ou sem versão)."""
    if not projeto:
        return None
    try:
        itens = json.loads(_arq_uso(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return next((i.get("trilha") for i in reversed(itens) if i.get("projeto") == projeto), None)


def preencher_uso_dos_edls(cfg, arm, *, cliente_de=None, criado_de=None, valer: bool = True) -> dict:
    """15/12 (revisão da onda 2): o livro de uso começava vazio e a regra «não repetir as 3 últimas do cliente» só agia
    depois de 3 filmes novos de cada cliente. Isto lê os EDLs já gravados (`saidas/<p>/<v>/edl.json`) e monta o livro em
    ordem de criação, juntando com o que já estava anotado (mesmo projeto+versão: fica o anotado). Idempotente.
    `arm`: armazenamento com listar/ler_json. `cliente_de(p, edl)`: a dona (slug) do projeto; sem ela, `origem.marca.slug`
    do EDL ou, em EDL antigo, a dona deduzida (motor/marca.py) com o cliente do pedido. `criado_de(p, v)`: a data da versão
    (o banco); sem ela, a ordem do número da versão. `valer=False`: só conta (prova a seco). Devolve {lidos, anotados,
    sem_trilha, por_cliente}."""
    import re as _re

    from motor import marca as MARCA
    from motor.entregas_r2 import slug
    try:
        trilhas = ler(cfg, "trilha")
    except Exception:  # noqa: BLE001 - sem o acervo, o id vem do nome do arquivo da trilha
        trilhas = []
    achados = []
    lidos = sem = 0
    for k in sorted(arm.listar("saidas/")):
        m = _re.fullmatch(r"saidas/([^/]+)/(v\d+)/edl\.json", k)
        if not m:
            continue
        p, v = m.groups()
        try:
            edl = arm.ler_json(k)
        except Exception:  # noqa: BLE001, S112 - EDL ilegível fica de fora
            continue
        lidos += 1
        chave = ((edl or {}).get("trilha") or {}).get("chave")
        if not chave:
            sem += 1
            continue
        tid = next((t.get("id") for t in trilhas if t.get("chave") == chave), None) or pathlib.PurePosixPath(str(chave)).stem
        cli = (cliente_de(p, edl) if cliente_de else None) or ((edl.get("origem") or {}).get("marca") or {}).get("slug")
        if not cli and MARCA.dona_do_edl(edl) == MARCA.CLIENTE:     # EDL antigo de cliente: o slug sai dos textos de tela
            txt = json.dumps([mm.get("props") for mm in edl.get("motion") or [] if not str(mm.get("modelo", "")).startswith("legenda")],
                             ensure_ascii=False)
            cli = MARCA._achar_cliente(txt, MARCA._clientes_conhecidos(None))
        cli = cli or MARCA.SLUG_CASA
        em = (criado_de(p, v) if criado_de else None) or f"0000-v{int(v[1:]):05d}"
        achados.append({"cliente": slug(cli) if cli else None, "projeto": p, "versao": v, "trilha": tid, "em": em})
    with _TRAVA:
        arq = _arq_uso(cfg)
        try:
            itens = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            itens = []
        ja = {(i.get("projeto"), i.get("versao")) for i in itens}
        novos = [a for a in achados if (a["projeto"], a["versao"]) not in ja]
        por_cliente: dict[str, int] = {}
        for a in novos:
            por_cliente[str(a["cliente"])] = por_cliente.get(str(a["cliente"]), 0) + 1
        if not valer:
            return {"lidos": lidos, "anotados": len(novos), "sem_trilha": sem, "por_cliente": por_cliente, "gravado": False}
        juntos = sorted(itens + novos, key=lambda i: str(i.get("em") or ""))
        arq.parent.mkdir(parents=True, exist_ok=True)
        tmp = arq.with_name(arq.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(juntos[-5000:], ensure_ascii=False, indent=0), encoding="utf-8")
        os.replace(tmp, arq)
    return {"lidos": lidos, "anotados": len(novos), "sem_trilha": sem, "por_cliente": por_cliente, "gravado": True}


def anotar_uso_do_edl(cfg, *, cliente: str | None, projeto: str, versao: str, edl: dict, trilhas: list[dict]) -> str | None:
    """Anota no livro a trilha que a versão toca, lida do EDL (a chave do áudio vira o id do acervo). Devolve o id."""
    chave = ((edl or {}).get("trilha") or {}).get("chave")
    if not chave:
        return None
    tid = next((t.get("id") for t in trilhas if t.get("chave") == chave), None) or pathlib.PurePosixPath(str(chave)).stem
    anotar_uso(cfg, cliente=cliente, projeto=projeto, versao=versao, trilha=tid)
    return tid
