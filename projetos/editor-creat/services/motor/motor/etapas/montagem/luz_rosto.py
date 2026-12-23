"""LUZ DO ROSTO: a exposição do plano com gente é decidida também pelo rosto (22/12, filme do açougue v10).

Causa medida: o balanço da cena (`cor.balanco`) leva a luma MEDIANA do quadro ao alvo do look. Em cozinha, consultório ou
loja de parede branca a mediana é a parede (0,59 a 0,65), então a exposição DESCIA para 0,85 a 0,90 e o contraste do look
descia mais um pouco: o rosto de pele escura, que na gravação já estava em 0,30 a 0,35, chegava ao filme em 0,16 a 0,28. O
filme aprovado, com as mesmas gravações, mostra o rosto em 0,33 a 0,41.

Regra em 6 linhas:
1. Mede a pele do rosto principal (YuNet em quadro de 960 px) em poucos instantes por LUZ (a mesma fonte com a mesma
   exposição medida), no enquadramento de cada plano. Um número só por luz: planos do mesmo take levam a mesma decisão.
2. O alvo do rosto é proporcional ao alvo do look (`ROSTO_REL`): noite e palco continuam baixos de propósito.
3. A correção é parcial (`APROXIMA`) e tem teto sobre a GRAVAÇÃO (`GANHO_MAX`): quem tem a pele mais escura continua mais
   escuro do que quem tem a pele mais clara; ninguém vira o tom do outro.
4. Primeiro desfaz o escurecimento do quadro (a exposição volta até 1,0, o que a câmera gravou, enquanto a parede não
   estourar); o que faltar vem de uma curva que levanta sombras e meios-tons e morre nas altas (parede e lâmpada intactas).
5. A curva multiplica os três canais pelo mesmo fator: matiz e saturação do pixel não mudam, e nada estoura por ela.
6. Rosto já bem exposto, plano sem rosto, sem detector ou com erro: nada muda, nem a chave do cache.

A decisão fica em `edl.origem.rosto_luz` (como a limpeza de imagem): o render só LÊ. O master 4K de um filme aprovado antes
desta regra não tem o registro e sai com a mesma cor de sempre. EDITOR_ROSTO_LUZ=0 desliga.
"""
from __future__ import annotations

import json
import logging
import os
import pathlib
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from motor.etapas import cor as CR
from motor.etapas.montagem.comum import Fontes, hash_obj, meta

log = logging.getLogger(__name__)

ALGO = "rl1"
LADO = 960                 # lado maior do quadro medido
AMOSTRAS = 6               # quadros lidos por luz (~0,6 s cada em 4K HEVC, em paralelo, com cache em disco)
PASSO = 0.5                # os instantes candidatos do plano (s do filme)
ROSTO_MIN = 0.05           # altura do rosto no quadro do FILME: figurante ao fundo não decide a exposição
CONF_MIN = 0.80
PELE_MIN = 0.35            # fração de pele no miolo da caixa: desenho, embalagem e perfil coberto não contam
PCT = 30                   # o rosto da luz é o percentil 30 das amostras: puxa pelos momentos escuros sem ser o pior quadro
ROSTO_REL = 0.90           # luma do rosto = 0,90 x alvo do look (loja 0,47 -> 0,42)
APROXIMA = 0.7             # anda 70% do caminho (em razão) até o alvo
GANHO_MAX = 1.35           # o rosto nunca passa de 1,35x a luma da gravação
FOLGA = 0.97               # a menos de 3% do desejado já está bem exposto
GAMA_MIN = 0.65            # a curva mais forte
ALTAS = (0.60, 0.92)       # a curva perde força de 0,60 a 0,92 e não existe dali para cima
TETO_ALTAS = 0.93          # as altas do quadro (p98) não passam disto quando a exposição volta
MESMA_LUZ = 0.06           # exposições medidas a menos de 6% uma da outra, na mesma fonte: a mesma luz
_MEDIDAS: dict = {}        # (assinatura da fonte, giro, s) -> medida: uma leitura por processo


def ativo() -> bool:
    return os.environ.get("EDITOR_ROSTO_LUZ", "1") != "0"


# ---------------------------------------------------------------- a curva
def curva(gama: float, x=None) -> np.ndarray:
    """0..1 -> 0..1, monótona, 0 em 0 e identidade a partir de ALTAS[1]. O pé (`a`) limita o ganho no preto (ruído)."""
    x = np.linspace(0.0, 1.0, 256) if x is None else np.asarray(x, np.float64)
    a = 0.08
    c = ((x + a) ** gama - a ** gama) / ((1 + a) ** gama - a ** gama)
    u = np.clip((x - ALTAS[0]) / (ALTAS[1] - ALTAS[0]), 0.0, 1.0)
    return x + (c - x) * (1.0 - u * u * (3.0 - 2.0 * u))


_EXTRAS: dict = {}


def _extra(gama: float) -> np.ndarray:
    """Tabela do que o ganho passa de 1, em 1/255 (o ganho da curva vai no máximo a 1,85, no preto)."""
    g = round(float(gama), 3)
    if g not in _EXTRAS:
        x = np.linspace(0.0, 1.0, 256)
        t = np.zeros(256)
        t[1:] = curva(g, x)[1:] / x[1:] - 1.0
        t[0] = t[1]
        _EXTRAS[g] = np.clip(np.round(t * 255.0), 0, 255).astype(np.uint8)
    return _EXTRAS[g]


def aplicar_curva(img, gama: float):
    """O ganho de cada pixel sai do MAIOR canal dele e vale para os três: matiz e saturação ficam, e o canal mais forte nunca
    passa de 1 (roupa vermelha não estoura). Tudo em 8 bits (~8 ms por quadro 1080x1920; em float eram 180)."""
    import cv2
    if gama >= 1.0 - 1e-6:
        return img
    canais = cv2.split(img)
    k = cv2.LUT(cv2.max(cv2.max(canais[0], canais[1]), canais[2]), _extra(gama))
    return cv2.merge([cv2.add(c, cv2.multiply(c, k, scale=1.0 / 255.0)) for c in canais])


def balanco_do_rosto(bal: dict | None, rosto: dict | None) -> dict | None:
    """O balanço da cena com a exposição que o rosto pediu (nunca menor que a do quadro)."""
    if not bal or not rosto or not rosto.get("exp"):
        return bal
    return {**bal, "exp": max(float(bal["exp"]), float(rosto["exp"]))}


# ---------------------------------------------------------------- medida
def medir_rostos(quadro, detector) -> dict:
    """{"p98", "rostos": [[x, y, w, h, luma, [b, g, r]]]} do quadro da fonte: a pele mediana do miolo de cada rosto."""
    H, W = quadro.shape[:2]
    pesos = CR._WY.astype(np.float32)
    out = []
    for c in detector.detectar(quadro):
        x, y, w, h = c[:4]
        if len(c) > 4 and c[4] < CONF_MIN:
            continue
        a, b = int(max(0.0, x + 0.2 * w) * W), int(max(0.0, y + 0.25 * h) * H)
        miolo = quadro[b:int((y + 0.85 * h) * H), a:int((x + 0.8 * w) * W)]
        if miolo.shape[0] < 6 or miolo.shape[1] < 6:
            continue
        m = CR.mascara_pele(miolo) > 0
        if m.mean() < PELE_MIN:
            continue
        px = miolo[m].astype(np.float32) / 255.0
        luz = px @ pesos
        meio = px[np.abs(luz - np.median(luz)) <= 0.03]        # a cor de quem está na luma mediana, não a mediana por canal
        cor = np.median(meio if len(meio) else px, axis=0)
        out.append([round(float(v), 4) for v in (x, y, w, h, np.median(luz))] + [[round(float(v), 4) for v in cor]])
    return {"p98": round(float(np.percentile(quadro[::4, ::4].astype(np.float32) @ pesos / 255.0, 98)), 4), "rostos": out}


def ler_quadro(arq: str, s: float, giro: int = 0, nice: int = 5):
    """Quadro BGR da fonte no instante `s` (offset já somado), pela mesma leitura e conversão de cor do render do plano."""
    from motor.etapas.montagem import planos as PL
    m = meta(arq)
    f = min(1.0, LADO / max(m.w, m.h))
    w, h = max(2, int(round(m.w * f / 2)) * 2), max(2, int(round(m.h * f / 2)) * 2)
    n = min(max(0, int(s * m.fps + 0.5)), max(0, m.nb - 2))
    vf = f"scale={w}:{h}:flags=area:{PL.entrada_vf(m)}"
    f709 = CR.filtro_para_709(CR.cor_da_fonte(arq), m.faixa)
    if f709:
        vf = f"scale={w}:{h}:flags=area,{f709},scale=in_color_matrix=bt709:in_range=tv"
    q = next(PL.ler(arq, m, n, 1, vf, w, h, 3, nice=nice), None)
    if q is None or not giro:
        return q
    import cv2
    return cv2.rotate(q, {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}[giro])


def _medir_fonte(fontes, fid: str, tempos: list, modelo: str, pasta: pathlib.Path | None, nice: int) -> dict:
    """{s: medida} dos instantes pedidos, com o que já estava medido (processo ou disco). Leitura que falha não entra."""
    from motor.provedores.visao_local import DetectorRostos
    arq, ass = str(fontes.video(fid)), fontes.assinatura(fid)
    giro = fontes.giro(fid) if hasattr(fontes, "giro") else 0
    off = fontes.offset(fid) if hasattr(fontes, "offset") else 0.0
    base = hash_obj(ALGO, ass, giro, LADO, CONF_MIN, PELE_MIN)
    disco = pathlib.Path(pasta) / f"{base}.json" if pasta else None
    if disco is not None and disco.exists():
        try:
            for k, v in json.loads(disco.read_text(encoding="utf-8")).items():
                _MEDIDAS.setdefault((base, k), v)
        except (OSError, ValueError):
            pass
    chaves = {s: f"{s + off:.2f}" for s in tempos}
    faltam = sorted({c for c in chaves.values() if (base, c) not in _MEDIDAS})

    def uma(c):
        try:
            q = ler_quadro(arq, float(c), giro, nice)
            return None if q is None else medir_rostos(q, DetectorRostos(None, modelo=modelo))   # um detector por thread
        except Exception as e:  # noqa: BLE001 - instante que não se lê não decide nada
            log.warning("luz do rosto: não medi %s em %s s (%s: %s)", fid, c, type(e).__name__, str(e)[:120])
            return None
    if faltam:
        with ThreadPoolExecutor(max_workers=3) as ex:
            novas = dict(zip(faltam, ex.map(uma, faltam)))
        _MEDIDAS.update({(base, c): v for c, v in novas.items() if v is not None})
        if disco is not None and any(v is not None for v in novas.values()):
            try:
                disco.parent.mkdir(parents=True, exist_ok=True)
                tmp = disco.with_name(f"{disco.name}.{os.getpid()}.tmp")
                tmp.write_text(json.dumps({k: v for (b, k), v in _MEDIDAS.items() if b == base}), encoding="utf-8")
                os.replace(tmp, disco)
            except OSError:
                pass
    return {s: _MEDIDAS[(base, c)] for s, c in chaves.items() if (base, c) in _MEDIDAS}


# ---------------------------------------------------------------- decisão
def alvo_rosto(cor: str) -> float:
    return ROSTO_REL * float((CR.LOOKS.get(cor) or CR.LOOKS["neutro"])["alvo"])


def desejado(luma: float, cor: str) -> float:
    """A luma que o rosto deve ter depois da cor. Escuro na gravação: anda parte do caminho até o alvo, com teto; claro: o
    look pode baixá-lo, mas não além do alvo."""
    alvo = alvo_rosto(cor)
    if luma >= alvo:
        return alvo
    return min(luma * (alvo / max(luma, 1e-3)) ** APROXIMA, luma * GANHO_MAX)


def decidir(rosto: dict, p98: float, cor: str, bal: dict | None) -> dict | None:
    """`rosto` = {"luma", "bgr"} (0..1) da gravação. {"algo", "exp"?, "gama"?} ou None (já está bem exposto). A conta passa pela
    MESMA função de cor do render (`planos.colorizador`)."""
    from motor.etapas.montagem import planos as PL

    def sai(bgr, r):
        px = np.full((8, 8, 3), np.clip(np.asarray(bgr) * 255 + 0.5, 0, 255), np.uint8)
        return float((PL.colorizador(cor, bal, r)(px)[4, 4] @ CR._WY) / 255.0)
    quer = desejado(float(rosto["luma"]), cor)
    if sai(rosto["bgr"], None) >= quer * FOLGA:
        return None
    r: dict = {"algo": ALGO}
    if bal and float(bal["exp"]) < 1.0:                     # 1. o quadro foi escurecido pela parede: a exposição volta
        teto = max(TETO_ALTAS, sai([p98] * 3, None))
        e0 = float(bal["exp"])
        for e in np.arange(round(e0, 2), 1.0 + 1e-6, 0.01):
            if e <= e0:
                continue
            q = {**r, "exp": round(float(e), 2)}
            if sai([p98] * 3, q) > teto:
                break
            r = q
            if sai(rosto["bgr"], r) >= quer:
                return r
    for g in np.arange(0.99, GAMA_MIN - 1e-6, -0.01):       # 2. o que falta vem das sombras e dos meios-tons
        r = {**r, "gama": round(float(g), 2)}
        if sai(rosto["bgr"], r) >= quer:
            break
    return r


def _segmentos(p: dict) -> list[dict]:
    """As cenas de cor do plano, na ordem (a mesma conta de render_plano): cor, balanço e o trecho da fonte de cada uma."""
    trocas = sorted(p.get("cor_cenas") or [], key=lambda t: float(t["s"]))
    segs = [{"cor": p.get("cor", "neutro"), "balanco": p.get("balanco"), "de": float("-inf")}]
    for t in trocas:
        segs[-1]["ate"] = min(float(t.get("de", t["s"])), float(t["s"]))    # entre `de` e `s` não se sabe de que cena é
        segs.append({"cor": t.get("cor", "neutro"), "balanco": t.get("balanco"), "de": float(t["s"])})
    segs[-1]["ate"] = float("inf")
    return segs


def _luz(seg: dict) -> float | None:
    """A luz da cena sem o look: a exposição medida dividida pela parte que veio do alvo do look."""
    if not seg.get("balanco"):
        return None
    return float(seg["balanco"]["exp"]) / float((CR.LOOKS.get(seg["cor"]) or CR.LOOKS["neutro"])["alvo"]) ** 0.5


def _candidatos(p: dict, seg: dict) -> list[tuple[float, float]]:
    """(t do filme, s da fonte) de meio em meio segundo dentro da cena de cor do plano, sem os quadros da beira."""
    from motor.etapas.montagem.rostos import tempo_fonte
    dur = float(p["t1"]) - float(p["t0"])
    n = max(1, int(dur / PASSO))
    ts = [float(p["t0"]) + dur * (i + 0.5) / n for i in range(n)]
    pares = [(t, round(tempo_fonte(p, t), 1)) for t in ts]
    return [(t, s) for t, s in pares if seg["de"] <= s <= seg["ate"]]


def _espalhar(itens: list, n: int) -> list:
    if len(itens) <= n:
        return itens
    return [itens[int(round(i))] for i in np.linspace(0, len(itens) - 1, n)]


def _rosto_no_plano(p: dict, t: float, med: dict, dims: tuple, W: int, H: int) -> list | None:
    """O maior rosto da medida que aparece no enquadramento do plano, com tamanho de quem é o assunto."""
    from motor.etapas.montagem.rostos import janela_plano
    rs = med["rostos"]
    if not rs:
        return None
    fw, fh = dims
    m = max(rs, key=lambda r: r[2] * r[3])
    x0, y0, ww, wh = janela_plano(p, t, fw, fh, W, H, rosto_cx=m[0] + m[2] / 2, rosto_cy=m[1] + m[3] / 2)
    dentro = [r for r in rs if x0 <= (r[0] + r[2] / 2) * fw <= x0 + ww and y0 <= (r[1] + r[3] / 2) * fh <= y0 + wh
              and r[3] * fh / wh >= ROSTO_MIN]
    return max(dentro, key=lambda r: r[2] * r[3]) if dentro else None


def decidir_planos(planos: list, fontes: Fontes, fmt: dict, modelo: str, *, pasta: pathlib.Path | None = None,
                   nice: int = 5, escuro: str | None = None) -> dict:
    """{id do plano: [decisão de cada cena de cor (ou None)]} só dos planos em que algo muda. `escuro` = o plano da abertura em que a câmera
    ainda acertava a luz (`Resolvedor._abertura`): ele decide sozinho, sem a média do resto do take."""
    W, H = int(fmt.get("w", 1080)), int(fmt.get("h", 1920))
    por_fonte: dict = {}
    for p in planos:
        for i, seg in enumerate(_segmentos(p)):
            por_fonte.setdefault((p["fonte"], p["id"] == escuro), []).append((p, i, seg, _luz(seg)))
    out: dict = {}
    for (fid, _), itens in por_fonte.items():
        luzes: list = []                                    # planos da mesma fonte com a mesma luz decidem juntos
        for it in sorted(itens, key=lambda x: (x[3] is not None, x[3] or 0.0)):
            u = luzes[-1] if luzes else None
            ref = u[0][3] if u else None
            if u and (it[3] is None) == (ref is None) and (ref is None or it[3] <= ref * (1 + MESMA_LUZ)):
                u.append(it)
            else:
                luzes.append([it])
        try:
            m = meta(str(fontes.video(fid)))
            giro = fontes.giro(fid) if hasattr(fontes, "giro") else 0
            dims = (m.h, m.w) if giro in (90, 270) else (m.w, m.h)
            if not m.tem_video:
                continue
            for grupo in luzes:
                _decidir_luz(grupo, fontes, fid, dims, W, H, modelo, pasta, nice, out)
        except Exception as e:  # noqa: BLE001 - a luz do rosto é melhoria: fonte que não se mede fica com a cor da cena
            log.warning("luz do rosto: %s ficou com a exposição do quadro (%s: %s)", fid, type(e).__name__, str(e)[:160])
    return out


def _decidir_luz(grupo: list, fontes, fid: str, dims, W: int, H: int, modelo: str, pasta, nice: int, out: dict) -> None:
    cands = sorted(((p, t, s) for p, _, seg, _ in grupo for t, s in _candidatos(p, seg)), key=lambda c: c[2])
    amostra = _espalhar(cands, AMOSTRAS)
    meds = _medir_fonte(fontes, fid, [s for _, _, s in amostra], modelo, pasta, nice)
    lidas = [(p, t, meds[s]) for p, t, s in amostra if s in meds]
    achados = [r for r in (_rosto_no_plano(p, t, md, dims, W, H) for p, t, md in lidas) if r]
    if not achados or (len(lidas) >= 4 and len(achados) < 2):     # um rosto só em muitas amostras pode ser engano do detector
        return
    achados.sort(key=lambda r: r[4])
    meio = achados[int(round((len(achados) - 1) * PCT / 100.0))]
    luma = max(0.02, round(meio[4] * 50) / 50)               # degraus de 0,02: trocar um corte não muda a cor do filme
    rosto = {"luma": luma, "bgr": [v * luma / max(meio[4], 1e-3) for v in meio[5]]}
    p98 = float(np.median([md["p98"] for _, _, md in lidas]))
    for p, i, seg, _ in grupo:
        d = decidir(rosto, p98, seg["cor"], seg["balanco"])
        if d:
            lista = out.setdefault(p["id"], [None] * (len(p.get("cor_cenas") or []) + 1))
            lista[i] = {**d, "rosto": luma}


# ---------------------------------------------------------------- registro no EDL e uso no render
def registrar(edl: dict, planos: list, fontes: Fontes, modelo: str | None, *, pasta: pathlib.Path | None = None,
              nice: int = 5) -> dict | None:
    """Decide e grava em `edl.origem.rosto_luz`. Sem nada a mudar o EDL fica como estava (nem a marca entra)."""
    (edl.get("origem") or {}).pop("rosto_luz", None)         # a decisão de outra versão (outros planos) nunca sobra aqui
    if not ativo() or not modelo:
        return None
    ds = decidir_planos(planos, fontes, edl.get("formato") or {}, modelo, pasta=pasta, nice=nice,
                        escuro=((edl.get("origem") or {}).get("abertura") or {}).get("escuro"))
    if not ds:
        return None
    reg = edl.setdefault("origem", {})["rosto_luz"] = {"algo": ALGO, "planos": ds}
    return reg


def no_plano(edl: dict, p: dict) -> dict:
    """O plano com a decisão gravada (entra na chave do cache). Sem registro: o mesmo plano, a mesma chave."""
    r = (edl.get("origem") or {}).get("rosto_luz")
    ds = (r.get("planos") or {}).get(p["id"]) if isinstance(r, dict) and r.get("algo") == ALGO else None
    trocas = sorted(p.get("cor_cenas") or [], key=lambda t: float(t["s"]))
    if not ds or not ativo() or len(ds) != len(trocas) + 1:
        return p
    q = dict(p)
    if ds[0]:
        q["rosto_luz"] = ds[0]
    if any(ds[1:]):
        q["cor_cenas"] = [{**t, "rosto_luz": d} if d else t for t, d in zip(trocas, ds[1:])]
    return q
