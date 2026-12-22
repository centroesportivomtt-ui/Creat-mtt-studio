"""EFEITOS GRAVADOS: o banco de efeitos sonoros de verdade do editor (comando do dono, 22/12: "sound effects de verdade, não
são sound effects que têm essa característica de vídeo editado por IA").

O que mudou: os sons de transição, título, chip, preço e fecho tinham 7 gravações do kit; o resto era síntese (seno e ruído
filtrado). Aqui o `som` pedido pelo modelo de edição vira um PAPEL ("a troca de plano", "o título que entra", "o preço"), e cada
papel escolhe UMA gravação de uma lista curada (`sfx_gravados.json`), sem repetir no filme.

- LISTA: gravações do pacote Sonniss #GameAudioGDC (uso livre em produção, sem crédito; proibido redistribuir o arquivo solto e
  treinar IA). O repositório é público, então só vai METADADO: o endereço no archive.org com MD5 e tamanho, o corte (início, pico,
  fim), o ganho e a família. Cada arquivo foi baixado, ouvido por um classificador (CLAP) e medido fora do servidor; ficou
  de fora o que tinha voz, música, chiado, pico no lugar errado ou família trocada.
- PICO NO QUADRO: a gravação entra com o PICO dela no instante do corte (o sopro vem antes, o impacto bate junto), em vez de
  começar no corte. O `riser` termina no corte.
- `vestir(sfx, motion, ...)`: põe `real` em cada item do EDL (escolha determinística por projeto; o `som` antigo fica como
  reserva). `preparar(edl, cfg)`: baixa o que falta ANTES do render (mesmo download educado dos sons reais, MD5 conferido).
  `ler(real, cfg)`: só o cache. Faltou no cache: toca a reserva e o relatório diz qual.
- CACHE: <dados>/cache/efeitos, já cortado e no nível (FLAC de 50 a 300 KB). A lista inteira cabe em CACHE_MB; `aquecer` baixa o
  resto aos poucos quando o editor está parado.
Desliga com EDITOR_SFX_GRAVADOS=0 (volta ao kit e à síntese).
"""
from __future__ import annotations

import functools
import hashlib
import io
import json
import math
import os
import pathlib
import re

import numpy as np

SR = 48000
LISTA = pathlib.Path(__file__).with_name("sfx_gravados.json")
ORIGEM = "https://archive.org/download/"
CACHE_MB = 400.0
ARQUIVO_MAX = 9_000_000            # FLAC de origem maior que isto não vale o download para 1 s de efeito
MAX_NO_FILME = 28                  # teto de gravações diferentes por filme (o resto repete a mais antiga do papel)
VERSAO = "g1"

# papel -> famílias, na ordem de preferência. A família vem da curadoria; o papel, de quem pediu o som.
PAPEIS = {
    "troca_rapida": ("whoosh_curto",),                     # whip, chicote, zoom: sopro curto com o pico no corte
    "troca_larga": ("whoosh_longo", "whoosh_curto"),       # máscara, íris, passagem em profundidade
    "corte_seco": ("camera", "clique", "papel", "pop"),    # flash e corte marcado
    "falha": ("glitch", "clique"),                         # glitch, pixel, congelada digital
    "impacto": ("impacto",),
    "subida": ("riser",),                                  # termina no corte do auge
    "ar": ("whoosh_longo", "roupa_toque", "whoosh_curto"),   # fusão lenta: presença, não efeito
    "titulo": ("impacto", "whoosh_curto"),
    "texto": ("papel", "whoosh_curto", "clique", "roupa_toque"),
    "chip": ("pop", "clique", "sino"),
    "preco": ("caixa_dinheiro", "sino", "clique"),
    "embaralha": ("papel", "clique"),
    "risco": ("papel", "whoosh_curto"),
    "fecho": ("sino", "whoosh_longo", "impacto"),
}
SOM_PAPEL = {"whoosh_curto": "troca_rapida", "abre": "troca_larga", "impacto": "impacto", "chip": "chip", "cta": "fecho",
             "embaralha": "embaralha", "risco": "risco"}
FX_PAPEL = {"whip": "troca_rapida", "chicote": "troca_rapida", "zoom_blur": "troca_rapida", "mascara": "troca_larga", "aba71": "troca_larga",
            "pessoa": "troca_larga", "revela": "troca_larga", "impacto": "impacto", "flash": "corte_seco", "match": "corte_seco",
            "corte_batida": "corte_seco", "salto": "corte_seco", "glitch": "falha", "pixelize": "falha", "fade": "ar", "luma": "ar"}
TIPO_PAPEL = {"riser": "subida", "impacto": "impacto", "ambiencia": "ar", "corte_seco": "corte_seco", "whoosh": "troca_rapida"}
# o clima do filme: quanto de força (0 a 1) a gravação pode ter. "calmo" fica com os sopros e toques leves; "pancada", com os fortes
FORCA = {"calmo": (0.0, 0.45), "medio": (0.15, 0.8), "pancada": (0.4, 1.0)}
_RE_PRECO = re.compile(r"R\$|\breais\b|\bcentavos\b|\d ?%", re.I)


def ligado() -> bool:
    return os.environ.get("EDITOR_SFX_GRAVADOS", "1").strip() != "0"


@functools.lru_cache(maxsize=1)
def lista() -> dict:
    """{família: [entrada]}. Sem o arquivo (ou ilegível): {} e o filme usa o kit e a síntese."""
    try:
        d = json.loads(LISTA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict[str, list] = {}
    for e in d.get("sons") or []:
        out.setdefault(e["f"], []).append(e)
    return out


@functools.lru_cache(maxsize=1)
def por_id() -> dict:
    return {int(e["id"]): e for v in lista().values() for e in v}


def _sorteio(sem: str, *partes) -> float:
    return int(hashlib.sha256("|".join([sem, *map(str, partes)]).encode()).hexdigest()[:12], 16) / 16 ** 12


def papel_do_item(c: dict, motion: list) -> str:
    """Para que serve este som: a transição que ele acompanha, ou o grafismo que entra no mesmo instante."""
    tr = c.get("transicao") or {}
    if tr:
        if tr.get("tipo") == "riser" or c.get("ancora") == "fim":
            return "subida"
        return FX_PAPEL.get(str(tr.get("fx")), TIPO_PAPEL.get(str(tr.get("tipo")), "troca_rapida"))
    t = float(c.get("t") or 0)
    junto = [m for m in motion if abs(float(m.get("de", -9)) - t) <= 0.08 and not str(m.get("modelo", "")).startswith("legenda")]
    txt = " ".join(json.dumps(m.get("props") or {}, ensure_ascii=False) for m in junto)
    nomes = {str(m.get("modelo") or "") for m in junto}
    if any(n.startswith("fecho") for n in nomes):
        return "fecho"
    if any(n.startswith("gancho") for n in nomes):
        return "titulo"
    if junto and _RE_PRECO.search(txt):
        return "preco"
    if nomes & {"chip", "chip_serie", "carimbo"}:
        return "chip"
    papel = SOM_PAPEL.get(str(c.get("som") or ""))
    if papel in ("impacto", "fecho", "embaralha", "risco"):
        return papel
    if junto:
        return "texto"
    return papel or "troca_rapida"


def clima_do_filme(origem: dict | None, blocos: list | None = None) -> str:
    """"calmo", "medio" ou "pancada", do que a direção gravou (emoção, ritmo) e da intensidade média dos blocos."""
    txt = " ".join(json.dumps(v, ensure_ascii=False) for k in ("clima", "emocao", "tom", "vibe", "estilo", "linguagem", "ritmo")
                   if (v := (origem or {}).get(k))).lower()
    if re.search(r"calm|emoc|íntim|intim|suave|delicad|docum|triste|saudad|contempl|sério|serio", txt):
        return "calmo"
    ns = [float(b.get("intensidade") or 3) for b in blocos or []]
    media = sum(ns) / len(ns) if ns else 3.0
    return "pancada" if media >= 3.8 else ("calmo" if media <= 2.0 else "medio")


def vestir(sfx: list, motion: list | None = None, *, semente: str = "", clima: str = "medio", evitar=()) -> dict:
    """Escolhe a gravação de cada som, NO LUGAR (`c["real"]`). Nunca a mesma gravação duas vezes no filme enquanto a família
    tiver outra; vizinhos nunca da mesma biblioteca+nome-base (três variações do mesmo sopro em seguida soam iguais).
    Devolve {"vestidos", "sem_gravacao", "papeis": {papel: n}}."""
    rel = {"vestidos": 0, "sem_gravacao": 0, "papeis": {}}
    banco = lista()
    if not ligado() or not banco:
        for c in sfx:
            c.pop("real", None)
        return rel
    lo, hi = FORCA.get(clima, FORCA["medio"])
    evitar = {int(x) for x in evitar or ()}
    usados: dict[int, int] = {}
    ultimo_grupo: dict[str, str] = {}
    ordem = sorted(range(len(sfx)), key=lambda i: (float(sfx[i].get("t") or 0), i))
    for n, i in enumerate(ordem):
        c = sfx[i]
        papel = papel_do_item(c, motion or [])
        rel["papeis"][papel] = rel["papeis"].get(papel, 0) + 1
        melhor = None
        for k, fam in enumerate(PAPEIS[papel]):
            for e in banco.get(fam) or []:
                eid = int(e["id"])
                if len(usados) >= MAX_NO_FILME and eid not in usados:
                    continue
                fora = max(0.0, lo - e["e"], e["e"] - hi)
                nota = (usados.get(eid, 0) * 10 + (3.0 if eid in evitar else 0.0) + (1.5 if ultimo_grupo.get(fam) == e.get("gr") else 0.0)
                        + fora * 4 + k * 0.55 + _sorteio(semente, papel, n, eid))
                if melhor is None or nota < melhor[0]:
                    melhor = (nota, e, fam)
        if melhor is None:
            c.pop("real", None)
            rel["sem_gravacao"] += 1
            continue
        _, e, fam = melhor
        usados[int(e["id"])] = usados.get(int(e["id"]), 0) + 1
        ultimo_grupo[fam] = e.get("gr")
        c["real"] = {"id": int(e["id"]), "familia": fam, "papel": papel, "nome": e["n"][:60]}
        rel["vestidos"] += 1
    return rel


# ---------------------------------------------------------------- cache e download
def pasta(cfg=None) -> pathlib.Path:
    from motor.sons_reais.indice import _dados
    return _dados(cfg) / "cache" / "efeitos"


def _arquivo(e: dict, cfg=None) -> pathlib.Path:
    assin = hashlib.sha1(json.dumps([VERSAO, e["a"], e["p"], e["b"], e["g"]]).encode()).hexdigest()[:8]
    return pasta(cfg) / f"{int(e['id'])}_{assin}.flac"


def cortar(x: np.ndarray, sr: int, e: dict) -> np.ndarray:
    """O trecho curado, em 48 kHz estéreo, com rampas nas pontas (nunca corte seco) e no nível da lista."""
    if x.ndim == 1:
        x = x[:, None]
    x = x[:, :2] if x.shape[1] >= 2 else np.repeat(x, 2, axis=1)
    if sr != SR:
        from scipy.signal import resample_poly
        d = math.gcd(int(sr), SR)
        x = resample_poly(x, SR // d, int(sr) // d, axis=0)
    a, p, b = (int(round(float(e[k]) * SR)) for k in ("a", "p", "b"))
    y = np.array(x[max(0, a):max(a + 1, min(len(x), b))], np.float64)
    if len(y) < 64:
        raise ValueError("trecho curto demais")
    ent = max(48, min(int(0.35 * max(0, p - a)), int(0.12 * SR)))      # entrada: até um terço do caminho até o pico
    sai = max(96, min(int(0.45 * max(0, b - p)), int(0.5 * SR)))
    ent, sai = min(ent, len(y) // 2), min(sai, len(y) // 2)
    y[:ent] *= (np.sin(np.linspace(0, np.pi / 2, ent)) ** 2)[:, None]
    y[-sai:] *= (np.cos(np.linspace(0, np.pi / 2, sai)) ** 2)[:, None]
    y *= 10 ** (float(e["g"]) / 20)
    pico = float(np.abs(y).max())
    if pico > 0.5:                                                    # -6 dBFS é o teto do efeito antes do ganho do EDL
        y *= 0.5 / pico
    return y.astype(np.float32)


def _gravar(e: dict, dados: bytes, cfg) -> pathlib.Path:
    import soundfile as sf

    from motor.sons_reais import baixar as BX
    x, sr, _ = BX.decodificar(dados)
    y = cortar(x, sr, e)
    destino = _arquivo(e, cfg)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(f".{os.getpid()}.tmp")
    buf = io.BytesIO()
    sf.write(buf, y, SR, format="FLAC", subtype="PCM_16")
    tmp.write_bytes(buf.getvalue())
    os.replace(tmp, destino)
    return destino


def no_cache(eid: int, cfg=None) -> pathlib.Path | None:
    e = por_id().get(int(eid))
    if e is None:
        return None
    p = _arquivo(e, cfg)
    return p if p.is_file() and p.stat().st_size > 200 else None


def _baixar(ids: list[int], cfg, sessao=None) -> dict:
    """Um arquivo por vez (a trava do servidor é a mesma dos sons reais). Nunca levanta."""
    from motor.sons_reais import baixar as BX
    from motor.sons_reais import indice as IX
    rel = {"baixados": 0, "faltaram": [], "bytes": 0, "bloqueio": None}
    faltam = [i for i in dict.fromkeys(ids) if i in por_id() and no_cache(i, cfg) is None]
    if not faltam:
        return rel
    try:
        cache = IX.pasta_cache(cfg)
        s = sessao or BX.Sessao(cache, teto_bytes=120_000_000, teto_s=150.0)
    except OSError as err:                      # sem disco: o filme sai com a reserva
        rel["faltaram"] = [{"id": i, "motivo": f"{type(err).__name__}: {str(err)[:80]}"} for i in faltam]
        return rel
    for i in faltam:
        if rel["bloqueio"]:
            rel["faltaram"].append({"id": i, "motivo": rel["bloqueio"]})
            continue
        e = por_id()[i]
        try:
            if int(e["t"]) > ARQUIVO_MAX:
                raise BX.Indisponivel("arquivo grande demais para um efeito", pendente=False)
            with s.trava():
                dados, _ = BX.arquivo_inteiro(s, ORIGEM + e["u"], e["m"], int(e["t"]))
            _gravar(e, dados, cfg)
            rel["baixados"] += 1
        except BX.Bloqueado as err:
            rel["bloqueio"] = err.motivo[:120]
            rel["faltaram"].append({"id": i, "motivo": err.motivo[:120]})
        except Exception as err:  # noqa: BLE001 - uma gravação que não veio nunca derruba o filme
            rel["faltaram"].append({"id": i, "motivo": f"{getattr(err, 'motivo', '') or type(err).__name__}"[:120]})
    rel["bytes"] = s.bytes
    return rel


def preparar(edl: dict, cfg, sessao=None) -> dict:
    """Deixa no cache as gravações que o filme usa. Só aqui a rede é usada; `montar_sfx` lê o cache."""
    ids = [int((c.get("real") or {}).get("id") or 0) for c in edl.get("sfx") or [] if c.get("real")]
    if not ids or not ligado():
        return {"pedidos": 0, "baixados": 0, "faltaram": []}
    r = _baixar(ids, cfg, sessao)
    podar(cfg)
    return {"pedidos": len(set(ids)), **r}


def ler(real: dict | None, cfg=None) -> tuple[np.ndarray, float] | None:
    """(áudio estéreo 48 kHz, segundos do começo até o PICO) da gravação, só do cache. None: use a reserva."""
    if not real or not ligado():
        return None
    e = por_id().get(int(real.get("id") or 0))
    p = no_cache(int(real.get("id") or 0), cfg) if e else None
    if p is None:
        return None
    x = _abrir(str(p), p.stat().st_mtime)
    if x is None:
        return None
    try:
        os.utime(p)
    except OSError:
        pass
    return x, max(0.0, float(e["p"]) - float(e["a"]))


@functools.lru_cache(maxsize=96)
def _abrir(arq: str, _mtime: float) -> np.ndarray | None:
    import soundfile as sf
    try:
        x, sr = sf.read(arq, dtype="float32", always_2d=True)
    except Exception:  # noqa: BLE001 - cache ilegível: apaga e o próximo filme baixa de novo
        pathlib.Path(arq).unlink(missing_ok=True)
        return None
    return x if sr == SR and x.shape[1] == 2 and len(x) else None


def podar(cfg=None, limite_mb: float = CACHE_MB) -> int:
    """Mantém o cache no limite: sai o que está há mais tempo sem uso (e o que a lista não conhece mais)."""
    validos = {_arquivo(e, cfg).name for e in por_id().values()}
    arqs = []
    for p in pasta(cfg).glob("*"):
        try:
            st = p.stat()
        except OSError:
            continue
        if p.suffix == ".flac" and p.name not in validos:
            p.unlink(missing_ok=True)
            continue
        arqs.append((st.st_mtime, st.st_size, p))
    total, tirados = sum(a[1] for a in arqs), 0
    for _, tam, p in sorted(arqs, key=lambda a: a[0]):
        if total <= limite_mb * 1e6:
            break
        p.unlink(missing_ok=True)
        total -= tam
        tirados += 1
    return tirados


def estado(cfg=None) -> dict:
    """Para a tela Sistema e a saúde: quantas gravações existem na lista, por família, e quantas já estão no servidor."""
    fam = {f: len(v) for f, v in lista().items()}
    prontas = sum(1 for i in por_id() if no_cache(i, cfg) is not None)
    return {"ligado": ligado(), "gravacoes": sum(fam.values()), "familias": fam, "no_servidor": prontas}


def aquecer(cfg, n: int = 12) -> dict:
    """Baixa mais `n` gravações da lista (as famílias em rodízio). O worker chama quando a fila está vazia."""
    if not ligado():
        return {"baixados": 0, "faltam": 0}
    filas = [[int(e["id"]) for e in v if no_cache(int(e["id"]), cfg) is None] for v in lista().values()]
    ids = [f[k] for k in range(max(map(len, filas), default=0)) for f in filas if k < len(f)]
    if not ids:
        return {"baixados": 0, "faltam": 0}
    r = _baixar(ids[:n], cfg)
    return {"baixados": r["baixados"], "faltam": len(ids) - r["baixados"], "bloqueio": r["bloqueio"]}
