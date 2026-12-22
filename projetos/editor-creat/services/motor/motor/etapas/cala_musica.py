"""A música se cala na hora certa (22/12). Receita do filme do açougue que o dono aprovou: "música que muda de cena e se cala na
piada" ("NÃO.", "tempero o quê?") e volta logo depois. Um editor humano faz isso o tempo todo; o motor só baixava a música sob a
fala (ducking), e o silêncio de verdade, que faz a frase cair, não existia.

- A direção marca `trilha.cala`: [{bloco, palavra?, ate?}] (até 3). Some no começo da palavra (ou da 1a fala do bloco) e volta no
  fim da frase (`ate: "frase"`, o padrão) ou no fim do bloco (`ate: "bloco"`).
- Sem marca da direção: a leitura do material diz quais falas são PIADA (`falas[].funcao`); as que estão no filme calam a música na
  última frase dela, no máximo 2 por filme.
- Vira `edl.trilha.cala` = [[de, ate]] em segundos do filme. A montagem corta com 0,09 s de saída e 0,16 s de volta.
Guardas: nunca no 1o segundo, no fecho, na virada da música (os 4 s que abrem o bloco do auge, `drop_em`; 22/12, açougue v10: a
piada fechava o bloco do auge, 11 s depois da virada, e o silêncio era recusado pelo bloco inteiro), a menos de 5 s de outro silêncio, nem por mais de 2,6 s. Pedido que não
cabe vira aviso; nada aqui derruba o filme.
"""
from __future__ import annotations

import re
import unicodedata

MAX_PEDIDOS, MAX_SOZINHO = 3, 2
MIN_S, MAX_S = 0.45, 2.6
ENTRE_S = 5.0
INICIO_S = 1.2
FIM_S = 2.4                      # perto do fecho a música é que fecha o filme
AUGE_S = 4.0                     # a virada da música cai no começo do bloco do auge: só ali o silêncio a estragaria
ANTES_S = 0.05                   # cala um tico antes da palavra
DEPOIS_S = 0.22                  # e a frase ainda ecoa no silêncio antes de a música voltar


def _n(x) -> str:
    t = unicodedata.normalize("NFKD", str(x or "").lower())
    return re.sub(r"[^a-z0-9]+", "", "".join(c for c in t if not unicodedata.combining(c)))


def _piadas(catalogo: dict | None) -> set[str]:
    return {str(f.get("id")) for c in (catalogo or {}).get("clipes") or [] for f in c.get("falas") or []
            if isinstance(f, dict) and f.get("funcao") == "piada" and f.get("id")}


def _frase_final(pal: list, a: float, b: float) -> tuple[float, float] | None:
    """A última frase dita entre a e b (começa depois de pontuação final ou de uma pausa de 0,3 s): é nela que a piada cai."""
    ws = [w for w in pal if a - 0.05 <= float(w[0]) < b]
    if not ws:
        return None
    ini = 0
    for i in range(1, len(ws)):
        if (re.search(r"[.!?…]$", str(ws[i - 1][2]).strip()) or float(ws[i][0]) - float(ws[i - 1][1]) >= 0.3) and float(ws[-1][1]) - float(ws[i][0]) >= 0.25:
            ini = i
    return float(ws[ini][0]), float(ws[-1][1])


def _fim_da_frase(pal: list, i: int, limite: float) -> float:
    fim = float(pal[i][1])
    for w, nx in zip(pal[i:], [*pal[i + 1:], None]):
        fim = max(fim, float(w[1]))
        if nx is None or float(nx[0]) >= limite or re.search(r"[.!?…]$", str(w[2]).strip()) or float(nx[0]) - float(w[1]) >= 0.3:
            break
    return fim


def aplicar(edl: dict, direcao: dict | None, catalogo: dict | None = None) -> list[str]:
    """Escreve `edl.trilha.cala` no lugar e devolve os avisos. Filme sem música, sem marca e sem piada: EDL igual."""
    tr = edl.get("trilha") or {}
    if not isinstance(tr, dict) or not tr.get("chave"):
        return []
    avisos: list[str] = []
    dt = (direcao or {}).get("trilha") or {}
    blocos = {b["id"]: b for b in edl.get("blocos") or []}
    pal = sorted(((edl.get("legendas") or {}).get("palavras") or []), key=lambda w: float(w[0]))
    dur = float(edl.get("duracao") or 0)
    auge = blocos.get(dt.get("drop_em"))
    pedidos: list[tuple[float, float, str, bool]] = []                    # (de, ate, rótulo, pedido pela direção)
    for x in (dt.get("cala") or [])[:MAX_PEDIDOS]:
        b = blocos.get((x or {}).get("bloco"))
        if b is None:
            avisos.append(f"música calada no bloco {(x or {}).get('bloco')}: o bloco não está no filme")
            continue
        a0, b0 = float(b["t0"]), float(b["t1"])
        ks = [i for i, w in enumerate(pal) if a0 - 0.05 <= float(w[0]) < b0]
        alvo = _n(x.get("palavra"))
        k = next((i for i in ks if alvo and _n(pal[i][2]) == alvo), None)
        if alvo and k is None and ks:                       # 22/12 (açougue): «pega-marido» são duas palavras na legenda, e a pausa da piada sumia
            from motor.etapas import camadas as CAM
            a = CAM.achar(str(x["palavra"]), [pal[i] for i in ks], perto=a0)
            if a["achou"]:
                k = min(ks, key=lambda i: abs(float(pal[i][0]) - a["t"]))
        if alvo and k is None:
            avisos.append(f"música calada em «{str(x['palavra'])[:30]}» ({b['id']}): a palavra não é dita nesse bloco; a música seguiu")
            continue
        if k is None and not ks:
            continue
        k = ks[0] if k is None else k
        fim = b0 if x.get("ate") == "bloco" else _fim_da_frase(pal, k, b0)
        pedidos.append((float(pal[k][0]), fim, str(x.get("palavra") or b["id"]), True))
    if not (dt.get("cala") or []):
        piadas = _piadas(catalogo)
        for v in sorted(edl.get("voz") or [], key=lambda v: float(v.get("t0") or 0)):
            if v.get("fala") in piadas:
                fr = _frase_final(pal, float(v["t0"]), float(v["t1"]))
                if fr:
                    pedidos.append((*fr, f"piada {v['fala']}", False))
    out: list[list[float]] = []
    sozinho = 0
    for a, b, nome, pedido in sorted(pedidos):
        if not pedido and sozinho >= MAX_SOZINHO:
            break
        a, b = max(0.0, a - ANTES_S), min(dur, b + DEPOIS_S)
        b = min(max(b, a + MIN_S), a + MAX_S)
        motivo = ("é no começo do filme" if a < INICIO_S else "é no fecho" if b > dur - FIM_S
                  else "é na virada da música, no auge" if auge and a < float(auge["t0"]) + AUGE_S and b > float(auge["t0"]) - 0.5
                  else f"fica a menos de {ENTRE_S:.0f} s de outro silêncio" if out and a - out[-1][1] < ENTRE_S else None)
        if motivo:
            if pedido:
                avisos.append(f"música calada em «{nome}» ficou de fora: {motivo}")
            continue
        out.append([round(a, 3), round(b, 3)])
        sozinho += not pedido
    if out:
        tr["cala"] = out
    return avisos
