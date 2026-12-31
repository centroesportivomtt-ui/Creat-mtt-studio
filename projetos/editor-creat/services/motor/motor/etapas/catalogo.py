"""Etapa 'catalogo' (frente B): todas as análises do projeto + pedido -> catálogo compacto.

Duas formas (ARQUITETURA.md §4.2):
- catalogo.json (catalogo.schema.json): para máquinas; o resolvedor mapeia id -> tempos.
- catalogo.txt: o que o cérebro lê. Uma linha por item, sem chaves JSON, cabendo em EDITOR_ORCAMENTO_ENTRADA tokens.

Ids: C<nn> clipe, M<nn>.<k> momento, F<nn>.<k> fala (segmentos da transcrição juntados em falas de até ~14 s).
Determinístico: mesmas análises + mesmo pedido = mesmo texto (o prefixo do prompt fica em cache na API).
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import unicodedata

from motor.cerebro.orcamento import estimar_tokens
from motor.etapas import leitura_fala as LF

EQUIPE = ("MARCOS", "RUAN", "XANDE")
MAX_FALA_S = 14.0
GAP_JUNTA_S = 0.8
PALAVRAS_TRUNCA = 14
DESC_PALAVRAS = 12
# palavras do pedido que não distinguem fala nenhuma (não seguram fala inteira no catálogo)
GENERICAS = set("""video videos reels reel evento eventos bastidor bastidores cobertura termina chamando aparecem aparece
mostrando mostrar quero fazer pessoal gente sobre depois antes final comeco inicio parte todos todas muito mais
para pelo pela base fala falas""".split())
_N = dict(trunca=None, agrega=False, linha=False, resumo=16, curtas=True, desc=12, desc_fala=True, desc_n3=True)
NIVEIS = [  # o texto de 'corte' vai para orcamento.cortes e o cérebro fica sabendo
    dict(_N, corte="tudo inteiro"),
    dict(_N, trunca=PALAVRAS_TRUNCA, corte=f"falas de fora da equipe e sem palavra do pedido truncadas em {PALAVRAS_TRUNCA} palavras"),
    dict(_N, trunca=PALAVRAS_TRUNCA, agrega=True, corte="momentos com nota <= 2 agregados por clipe"),
    dict(_N, trunca=PALAVRAS_TRUNCA, agrega=True, linha=True, corte="clipes sem fala e sem momento >= 3 viram uma linha"),
    dict(_N, trunca=8, agrega=True, linha=True, resumo=10, corte="falas de fora da equipe em 8 palavras; resumo do clipe em 10 palavras"),
    dict(_N, trunca=8, agrega=True, linha=True, resumo=10, curtas=False, corte="falas de fora da equipe com menos de 3 palavras omitidas"),
    dict(_N, trunca=8, agrega=True, linha=True, resumo=10, curtas=False, desc=8, desc_fala=False,
         corte="momentos de fala sem descrição (a fala está nas linhas F); descrições em 8 palavras"),
    dict(_N, trunca=6, agrega=True, linha=True, resumo=8, curtas=False, desc=8, desc_fala=False, desc_n3=False,
         corte="momentos nota 3 sem descrição; falas de fora da equipe em 6 palavras"),
    dict(_N, trunca=4, agrega=True, linha=True, resumo=6, curtas=False, desc=6, desc_fala=False, desc_n3=False,
         corte="falas de fora da equipe em 4 palavras; descrições em 6 palavras"),
]


# ---------------- texto ----------------
def norm(s: str) -> str:
    """minúsculas, sem acento, sem pontuação (para comparar falas)."""
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9 ]+", " ", s).strip()


def tokens(s: str) -> list[str]:
    return norm(s).split()


def _corta(texto: str, n: int) -> tuple[str, bool]:
    p = texto.split()
    return (texto, False) if len(p) <= n else (" ".join(p[:n]) + "…", True)


def _num(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".") if abs(x - round(x)) > 0.05 else str(int(round(x)))


# ---------------- falas ----------------
def falas_do_arquivo(analise: dict) -> list[dict]:
    """Junta segmentos vizinhos do mesmo falante em falas (menos linhas = menos tokens)."""
    out: list[dict] = []
    for s in analise["transcricao"]["segmentos"]:
        texto = (s.get("texto") or "").strip()
        if not texto:
            continue
        f, voz = s.get("falante"), s.get("voz")
        ditado = (s.get("ditado") or {}).get("s")
        ditado_arq = (s.get("ditado") or {}).get("arquivo")
        # junta só a MESMA voz (item 4): o ditado da equipe e a repetição de quem fala viram falas separadas; ditado não junta
        if out and out[-1]["falante"] == f and out[-1].get("voz") == voz and ditado is None and out[-1].get("ditado_s") is None \
                and s["s"] - out[-1]["t1"] <= GAP_JUNTA_S and s["e"] - out[-1]["t0"] <= MAX_FALA_S:
            out[-1]["t1"] = s["e"]
            out[-1]["texto"] += " " + texto
            out[-1]["confs"].append(s.get("conf"))
            out[-1]["palavras"] += s.get("palavras") or []
        else:
            out.append({"t0": s["s"], "t1": s["e"], "falante": f, "texto": texto, "confs": [s.get("conf")], "voz": voz, "ditado_s": ditado,
                        "ditado_arq": ditado_arq, "palavras": list(s.get("palavras") or [])})
    return out


def _energia_serie(analise: dict, armazenamento=None, dados=None, sinal: str = "energia"):
    """Série de energia (dB) do arquivo, se existir (`sinal="voz"`: a altura da voz, 22/12). Nunca falha: sem série, devolve None."""
    chave = (analise.get("sinais", {}).get(sinal) or {}).get("chave")
    if not chave:
        return None
    try:
        import numpy as np
        if armazenamento is not None:
            caminho = armazenamento.caminho_local(chave)
        else:
            import pathlib
            caminho = pathlib.Path(chave) if chave.startswith("/") else pathlib.Path(dados or ".") / "armazenamento" / chave
        if str(caminho).endswith(".json"):
            return np.asarray(json.loads(open(caminho).read()), dtype=float)
        return np.load(caminho)
    except Exception:  # noqa: BLE001
        return None


def _energia_rel(serie, passo, t0, t1, ref) -> float | None:
    if serie is None or ref is None:
        return None
    import numpy as np
    a, b = int(t0 / passo), max(int(t0 / passo) + 1, int(t1 / passo))
    trecho = serie[a:b]
    if len(trecho) == 0:
        return None
    v = float(np.percentile(trecho, 90))
    return round(min(1.0, max(0.0, (v - (ref - 30)) / 30)), 2)


# ---------------- montagem ----------------
def montar(analises: list[dict], pedido: dict | None, projeto: str, *, limite: int = 15000, trilhas: list[dict] | None = None,
           modelos: list[str] | None = None, armazenamento=None, dados=None, cfg=None) -> tuple[dict, str]:
    if cfg is not None and armazenamento is not None:      # item 4: quem fala em cada trecho (ditado da equipe separado)
        from motor.etapas import vozes

        def audio_de(a):
            from motor.etapas.montagem.comum import ler_audio
            return ler_audio(armazenamento.caminho_local(a["arquivo"]["chave"]), sr=vozes.SR, cfg=cfg), 0.0
        analises = vozes.rotular(analises, audio_de, cfg=cfg)
    ordenadas = sorted(analises, key=lambda a: (a["arquivo"].get("gravado_em") is None, a["arquivo"].get("gravado_em") or "",
                                                a["arquivo"]["nome"], a["arquivo"]["id"]))
    clipes = []
    com_leitura = any(LF.rica(a) for a in ordenadas)          # 22/12: análise antiga não tem a leitura rica e sai igual a antes
    sons, palavras_de = {}, {}
    for n, a in enumerate(ordenadas, 1):
        cid = f"C{n:02d}"
        num = cid[1:]
        vis = a.get("visao") or {}
        serie = _energia_serie(a, armazenamento, dados)
        passo = (a["sinais"].get("energia") or {}).get("passo") or 0.02
        ref = None
        if serie is not None and len(serie):
            import numpy as np
            ref = float(np.percentile(serie, 99))
        falas = []
        brutas = falas_do_arquivo(a)
        if com_leitura:
            f0 = _energia_serie(a, armazenamento, dados, "voz")
            if serie is not None or f0 is not None:
                sons[cid] = LF.Som(f0, serie, passo, (a["sinais"].get("voz") or {}).get("passo") or LF.PASSO_VOZ)
            palavras_de.update({f"F{num}.{k}": f["palavras"] for k, f in enumerate(brutas, 1)})
        for k, f in enumerate(brutas, 1):
            item = {"id": f"F{num}.{k}", "t0": round(f["t0"], 2), "t1": round(f["t1"], 2), "falante": f["falante"],
                    "texto": f["texto"], "truncado": False, "energia": _energia_rel(serie, passo, f["t0"], f["t1"], ref)}
            if f.get("voz"):
                item["voz"] = f["voz"]
            falas.append(item)
        for item, f in zip(falas, brutas):                   # ditado: resolvido depois de todos os clipes (pode estar no take seguinte)
            if f.get("ditado_s") is not None:
                item["_dit"] = (f.get("ditado_arq") or a["arquivo"]["id"], f["ditado_s"])
        momentos = []
        for k, m in enumerate(sorted(vis.get("momentos", []), key=lambda m: (m["t0"], m["t1"])), 1):
            momentos.append({"id": f"M{num}.{k}", "t0": round(m["t0"], 2), "t1": round(m["t1"], 2), "tipo": m["tipo"],
                             "nota": int(m["nota"]), "desc": " ".join((m.get("desc") or "").split()[:DESC_PALAVRAS])[:140],
                             "emocao": " ".join(str(m.get("emocao") or "").split())[:70]})
        pessoas = _pessoas(falas, momentos)
        amb = []
        for c in a["sinais"].get("cenas", []):
            if c.get("ambiente") and c["ambiente"] not in amb:
                amb.append(c["ambiente"])
        clipes.append({
            "id": cid, "arquivo": a["arquivo"]["id"], "nome": a["arquivo"]["nome"], "dur": round(a["midia"]["duracao"], 2),
            "resumo": " ".join((vis.get("resumo") or "").split()[:22])[:240],
            "pessoas": pessoas[:160], "camera": _camera(a, vis)[:80], "ambientes": amb, "momentos": momentos, "falas": falas,
            **({"movimento": mv} if (mv := _movimento(a)) else {}),
        })
    _nitidez_relativa(clipes, ordenadas)
    for c in clipes:                                          # ditado -> id da fala (deste ou de outro clipe) onde a voz A repete
        for item in c["falas"]:
            alvo = item.pop("_dit", None)
            if alvo is None:
                continue
            arq, s = alvo
            rep = next((g for c2 in clipes if c2["arquivo"] == arq for g in c2["falas"]
                        if g["t0"] - 0.05 <= s <= g["t1"] + 0.05 and g.get("voz") == "A"), None)
            if rep:
                item["ditado"] = rep["id"]
    if com_leitura:
        try:
            LF.enriquecer(clipes, ordenadas, sons, palavras_de)
            musica = LF.musica_sugerida(clipes, ordenadas)
        except Exception as e:  # noqa: BLE001 - a leitura rica nunca derruba o catálogo: segue com o que já foi preenchido
            logging.getLogger("motor.catalogo").warning("AVISO: leitura rica incompleta (%s: %s)", type(e).__name__, e)
            musica = None
    from motor import acervo_musicas                           # 22/12: centenas de gravações viram um punhado de exemplos e uma linha
    trilhas, banco_txt = acervo_musicas.para_catalogo(trilhas or [], projeto, natal=acervo_musicas.fala_de_natal(
        pedido.get("texto"), *(pedido.get("obrigatorio") or [])))
    cat = {"versao": "1", "projeto": projeto, "orcamento": {"tokens_estimados": 0, "limite": limite, "cortes": []}, "clipes": clipes,
           "trilhas": [{k: t[k] for k in ("id", "clima", "bpm", "dur", "virada", "tom", "secoes") if t.get(k) is not None} for t in trilhas],
           "modelos": modelos or [], **({"banco_musicas": banco_txt} if banco_txt else {}),
           **({"musica_sugerida": musica} if com_leitura and musica else {})}
    return cat, encaixar(cat, pedido, com_leitura=com_leitura)


def encaixar(cat: dict, pedido: dict | None, *, com_leitura: bool, reserva: int = 0) -> str:
    """O texto do catálogo dentro do limite; anota os cortes e as falas truncadas em `cat`. Pode ser chamada de novo.
    `reserva` (22/12, revisão): fichas que a leitura rica tem de deixar livres para o que entra depois no texto (o b-roll por palavra).
    Só a leitura rica cede: as falas e os momentos usam o limite inteiro, como sempre."""
    pedido = pedido or {}
    palavras_pedido = {w for w in tokens(pedido.get("texto", "") + " " + " ".join(pedido.get("obrigatorio", [])))
                       if len(w) >= 5 and w not in GENERICAS}
    clipes, limite = cat["clipes"], cat["orcamento"]["limite"]
    # níveis de compressão, aplicados em ordem até caber (§4.2); cada nível inclui os anteriores
    txt, nivel = "", 0
    protegidas = falas_protegidas(clipes)
    for nivel in range(len(NIVEIS)):
        txt = _texto(cat, nivel, palavras_pedido, protegidas)
        if estimar_tokens(txt) <= limite:
            break
    rico = 0
    if com_leitura:                                           # 22/12: por cima do que já cabia, o máximo da leitura rica que couber
        for n, r in LF.tentativas(nivel, len(NIVEIS) - 1):
            t = _texto(cat, n, palavras_pedido, protegidas, r)
            if estimar_tokens(t) <= limite - reserva:
                txt, nivel, rico = t, n, r
                break
    cat["orcamento"]["cortes"] = [NIVEIS[n]["corte"] for n in range(1, nivel + 1)]
    if com_leitura and rico < len(LF.RICOS) - 1:
        cat["orcamento"]["cortes"].append(LF.RICOS[rico])
    cat["orcamento"]["tokens_estimados"] = estimar_tokens(txt)
    trunca = NIVEIS[nivel]["trunca"]
    for c in clipes:                   # marca no JSON o que foi truncado no texto
        for f in c["falas"]:
            f["truncado"] = bool(trunca) and not _inteira(f, palavras_pedido, protegidas) and len(f["texto"].split()) > trunca
    return txt


def _pessoas(falas, momentos) -> str:
    faixas: dict[str, list[float]] = {}
    for f in falas:
        if f["falante"] in EQUIPE:
            faixas.setdefault(f["falante"], [f["t0"], f["t1"]])
            faixas[f["falante"]] = [min(faixas[f["falante"]][0], f["t0"]), max(faixas[f["falante"]][1], f["t1"])]
    for m in momentos:
        for nome in EQUIPE:
            if nome.lower() in m["tipo"]:
                faixas.setdefault(nome, [m["t0"], m["t1"]])
                faixas[nome] = [min(faixas[nome][0], m["t0"]), max(faixas[nome][1], m["t1"])]
    return ", ".join(f"{n} {_num(a)}-{_num(b)}" for n, (a, b) in faixas.items())


def _movimento(a: dict) -> dict | None:
    """Resumo do movimento para o resolvedor e o diretor (sinais.movimento da análise; análise antiga fica sem)."""
    mv = a["sinais"].get("movimento")
    if not mv:
        return None
    from motor import movimento as MV
    m = a["midia"]
    esc = MV.escala_saida(m.get("w"), m.get("h"))     # tremor em px da SAÍDA 9:16, o mesmo critério do resolvedor
    out = {"tremor": round(mv.get("tremor_p90", 0.0) * esc, 2), "nota": mv.get("nota", 0.0), "borrado_pct": mv.get("borrado_pct", 0.0),
           "melhores": [x[:3] for x in mv.get("melhores") or []][:3], "tremidos": [x[:3] for x in mv.get("tremidos") or []][:3]}
    if mv.get("falhas"):
        out["falhas"] = mv["falhas"]
    amp = MV.ampliacao(m.get("w"), m.get("h"))
    if amp is not None:
        out["ampliacao"] = amp
    return out


MOLE_REL = 0.35        # nitidez_ref abaixo de 35% da mediana do projeto = clipe inteiro mole (foco perdido, lente suja)


def _nitidez_relativa(clipes: list[dict], analises: list[dict]) -> None:
    """A nitidez da série é relativa ao próprio clipe: um clipe TODO fora de foco sairia com nota alta. Aqui ele é
    comparado com a mediana do projeto (precisa de 3 clipes medidos; com menos não há base e nada muda)."""
    import numpy as np
    refs = {c["id"]: float((a["sinais"].get("movimento") or {}).get("nitidez_ref") or 0.0)
            for c, a in zip(clipes, analises) if c.get("movimento")}
    refs = {k: v for k, v in refs.items() if v > 0}
    if len(refs) < 3:
        return
    med = float(np.median(list(refs.values())))
    for c in clipes:
        if c["id"] in refs and med > 0:
            c["movimento"]["nitidez_rel"] = round(refs[c["id"]] / med, 2)


def _qualidade(c: dict) -> float:
    """Nota do clipe para o diretor priorizar o material de mais alta qualidade: firme e nítido, pixel nativo na saída.
    Clipe mole perto do resto do projeto cai na proporção; tremor que não foi medido (quadros sem textura) vale a metade."""
    from motor import movimento as MV
    mv = c["movimento"]
    amp = mv.get("ampliacao") or 1.0
    q = mv["nota"] * (1.0 if amp <= 1.0 else 1.0 / amp)
    rel = mv.get("nitidez_rel")
    if rel is not None and rel < 1.0:
        q *= max(0.0, rel)
    if (mv.get("falhas") or 0.0) > MV.FALHAS_MAX:
        q *= 0.5
    return q


def _camera(a, vis) -> str:
    if a["sinais"].get("movimento"):                  # medição fina a cada 0,5 s vence a dos quadros-chave
        from motor import movimento as MV
        w, h = a["midia"].get("w"), a["midia"].get("h")
        return MV.texto_camera(a["sinais"]["movimento"], w, h, MV.escala_saida(w, h))
    t = a["sinais"].get("tremor") or {}
    trechos = t.get("trechos") or []
    if trechos:
        return "tremido " + " ".join(f"{_num(x[0])}-{_num(x[1])}" for x in trechos[:3])
    return "tremido" if (t.get("media_px") or 0) > 4 else "estável"


def _inteira(f, palavras_pedido, protegidas=frozenset()) -> bool:
    return f["falante"] in EQUIPE or f["id"] in protegidas or bool(palavras_pedido & set(tokens(f["texto"])))


def falas_protegidas(clipes: list[dict]) -> frozenset:
    """Material sem falante rotulado (a frente A ainda não identifica Marcos/Ruan/Xande): toda fala que coincide com um
    momento 'fala' nota >= 4 ("fala com rosto em quadro") fica INTEIRA no catálogo. Sem isso, a fala base do Reel
    (regra do dono: construir sobre a fala dele) seria truncada a 4 palavras nos níveis de compressão.
    Com falante rotulado em qualquer fala do projeto, vale a regra normal (equipe inteira)."""
    ditados = {f["ditado"] for c in clipes for f in c["falas"] if f.get("ditado")}   # a repetição do ditado nunca some
    if any(f.get("falante") for c in clipes for f in c["falas"]):
        return frozenset(ditados)
    ids = set()
    for c in clipes:
        fortes = [m for m in c["momentos"] if m["tipo"].startswith("fala")
                  and (m["nota"] >= 4 or m.get("desc", "").startswith("fala com rosto"))]
        for f in c["falas"]:
            if any(m["t0"] < f["t1"] and m["t1"] > f["t0"] for m in fortes):
                ids.add(f["id"])
    return frozenset(ids | ditados)


def _texto(cat: dict, nivel: int, palavras_pedido: set[str], protegidas=frozenset(), rico: int = 0) -> str:
    """`rico`: quanto da leitura rica entra (leitura_fala.RICOS; 0 = nada, o texto de sempre)."""
    cl = cat["clipes"]
    total = sum(c["dur"] for c in cl)
    tipos = sorted({m["tipo"] for c in cl for m in c["momentos"]})
    def _musica(t):
        extra = (f", {t['tom']}" if t.get("tom") else "") + (f", VIRADA aos {_num(t['virada'])} s" if t.get("virada") else "")
        if t.get("secoes"):
            extra += ", partes " + " ".join(f"{_num(x['t0'])}-{_num(x['t1'])}s:e{x['energia']}" for x in t["secoes"][:8])
        return f"{t['id']} ({_num(t['bpm'])} bpm, {_num(t['dur'])} s{', ' + t['clima'] if t.get('clima') else ''}{extra})"
    trilhas = ", ".join(_musica(t) for t in cat.get("trilhas", []))
    linhas = [f"# PROJETO {cat['projeto']} · {len(cl)} clipes · {_num(total / 60)} min · momentos: {','.join(tipos)}",
              f"# trilhas: {trilhas or 'nenhuma'} · modelos: {', '.join(cat.get('modelos') or []) or 'evento-reel'}",
              *([f"# {cat['banco_musicas']}"] if cat.get("banco_musicas") else []),
              "# C=clipe (arquivo \"nome\" dur · câmera · pessoas · ambientes · resumo) · M=momento t0-t1 tipo nota(1-5) desc ♥emoção(estado·energia 1-5·detalhe; AUGE=ponto forte) · "
              "F=fala t0-t1 FALANTE e.energia «texto». Tempos em s da fonte. Use só estes ids."]
    from motor.etapas import show as SHOW
    if SHOW.achar(cat):                                       # 31/12: o som do filme é o da apresentação (etapas/show.py)
        linhas.append("# SHOW AO VIVO: o som do filme é o da própria apresentação, numa passagem contínua que o editor escolhe. As falas aqui são letra de música: "
                      "não use fala, trilha nem efeito sonoro (`sem_fala`: true). Títulos curtos sobre quem se apresenta e a festa, que sirvam para qualquer passagem.")
    com_mov = [c for c in cl if c.get("movimento")]
    if com_mov:                                       # pedido do dono: foco nos vídeos de mais alta qualidade
        melhores = [c for c in sorted(com_mov, key=lambda c: (-_qualidade(c), c["id"])) if _qualidade(c) >= 0.5][:6]
        from motor import movimento as MV
        evite = [c["id"] for c in com_mov if c["movimento"]["tremor"] > MV.LIMIAR_FORTE and not c["movimento"]["melhores"]
                 or c["movimento"].get("borrado_pct", 0) >= 0.5 or c["movimento"].get("nitidez_rel", 1.0) < MOLE_REL]
        linhas.append("# câmera: 'melhor a-b' = trecho mais nítido e firme"
                      + (f"; prefira {', '.join(c['id'] for c in melhores)}" if melhores else "")
                      + (f"; evite {', '.join(evite)} (tremido forte, borrado ou mole)" if evite else "")
                      + "; horizontal vira vertical ampliando (perde nitidez)")
    if any(f.get("voz") for c in cl for f in c["falas"]):
        linhas.append("# vozA = voz principal (quem fala no vídeo); vozB = outra pessoa (em geral a equipe dirigindo). "
                      "DITADO→F.. = a equipe ditou a frase e a voz principal repetiu em F..: use F.., nunca o ditado.")
    if rico:                                                  # 22/12: a leitura rica do mesmo passe do Gemini, conferida com o som
        linhas.append(LF.LEGENDA if rico > 1 else LF.LEGENDA_MINIMA)
        if cat.get("musica_sugerida"):
            linhas.append(LF.texto_musica(cat["musica_sugerida"], rico))
    P = NIVEIS[nivel]
    trunca = P["trunca"]
    for c in cl:
        mom_bons = [m for m in c["momentos"] if m["nota"] >= 3]
        if P["linha"] and not c["falas"] and not mom_bons:
            linhas.append(f"{c['id']} {c['arquivo']} \"{c['nome'].rsplit('.', 1)[0]}\" {_num(c['dur'])}s · sem fala · {len(c['momentos'])} momentos fracos")
            continue
        resumo = " ".join(c["resumo"].split()[: P["resumo"]])
        cab = [f"{c['id']} {c['arquivo']} \"{c['nome'].rsplit('.', 1)[0]}\" {_num(c['dur'])}s", c["camera"]]
        if c["pessoas"]:
            cab.append(c["pessoas"])
        if c["ambientes"]:
            cab.append("amb " + ",".join(c["ambientes"]))
        if resumo:
            cab.append(resumo)
        linhas.append(" · ".join(cab))
        fracos = [m for m in c["momentos"] if m["nota"] <= 2]
        for m in c["momentos"]:
            if P["agrega"] and m["nota"] <= 2:
                continue
            desc = " ".join(m["desc"].split()[: P["desc"]])
            if (not P["desc_fala"] and m["tipo"].startswith("fala_")) or (not P["desc_n3"] and m["nota"] <= 3):
                desc = ""
            emo = f" ♥{m['emocao']}" if m.get("emocao") else ""     # 01/12: a vibe de cada momento (estado·energia·detalhe; AUGE = ponto forte)
            linhas.append(f" {m['id']} {_num(m['t0'])}-{_num(m['t1'])} {m['tipo']} n{m['nota']} {desc}{emo}{LF.texto_momento(m, rico)}".rstrip())
        if P["agrega"] and fracos:
            tipos_f = sorted({m["tipo"] for m in fracos})
            linhas.append(f" M{c['id'][1:]}.* {'/'.join(tipos_f)} n<=2 ×{len(fracos)} ({' '.join(m['id'].split('.')[1] for m in fracos)})")
        for f in c["falas"]:
            inteira = _inteira(f, palavras_pedido, protegidas)
            if not P["curtas"] and not inteira and len(f["texto"].split()) < 3:
                continue
            texto = f["texto"] if (not trunca or inteira) else _corta(f["texto"], trunca)[0]
            e = f" e.{int(round(f['energia'] * 10))}" if f.get("energia") is not None else ""
            voz = f" voz{f['voz']}" if f.get("voz") else ""
            dit = f" DITADO→{f['ditado']}" if f.get("ditado") else ""
            linhas.append(f" {f['id']} {_num(f['t0'])}-{_num(f['t1'])} {f['falante'] or '?'}{voz}{dit}{e} «{texto}»"
                          + LF.texto_fala(f, rico, inteira, texto != f["texto"]))
    return "\n".join(linhas) + "\n"


def hash_texto(txt: str) -> str:
    return hashlib.sha256(txt.encode("utf-8")).hexdigest()[:16]


# ---------------- etapa ----------------
def _ouvido_fino(ctx, arm, p: str, analises: list[dict], pedido: dict | None) -> dict | None:
    """Passo `catalogo.escuta` (onda 4, D40): o Whisper grande ouve de novo as falas, com os nomes do pedido, antes do catálogo
    (etapas/escuta.py). Atualiza `analises` no lugar; nunca leva o projeto a erro (queda segura = a transcrição rápida)."""
    from motor.etapas import escuta, passos
    modelo = escuta.modelo_fino(ctx.cfg)
    alvos = [a for a in analises if escuta.tem_fala(a)]
    if not modelo or not alvos or ctx.cfg.provedor_efetivo("transcricao") != "faster-whisper":
        return None
    try:
        linha = ctx.con.execute("SELECT dados FROM projetos WHERE id=?", (p,)).fetchone()
        dicas_proj = (json.loads((linha["dados"] if linha else None) or "{}") or {}).get("dicas") or []
    except Exception:  # noqa: BLE001 - sem dados do projeto, as dicas do pedido e da casa bastam
        dicas_proj = []
    try:
        from motor.memoria import loja
        vocab = loja.Loja().vocabulario()
    except Exception:  # noqa: BLE001
        vocab = []
    ctx.progresso(0.05, f"Ouvindo de novo as falas de {len(alvos)} vídeo{'s' if len(alvos) != 1 else ''}.")
    with passos.passo("catalogo.escuta", ferramenta=f"faster-whisper {modelo} por trechos, com os nomes do pedido (local)",
                      videos=len(alvos)) as ps:
        try:
            rel = escuta.ouvir(arm, p, analises, pedido, ctx.cfg, dicas_projeto=dicas_proj, vocabulario=vocab,
                               progresso=lambda m, fr=0.0: ctx.progresso(0.05 + 0.1 * fr, m))
        except Exception as e:  # noqa: BLE001 - o ouvido fino nunca derruba o catálogo
            rel = {"estado": "queda", "motivo": "erro", "videos": len(alvos), "finos": 0, "falas": 0,
                   "frase": escuta.QUEDAS["erro"]}
            import logging
            logging.getLogger("motor.catalogo").warning("ouvido fino quebrou: %s: %s", type(e).__name__, e)
        ps.anotar(videos=rel.get("videos"), falas=rel.get("falas"), finos=rel.get("finos"), pico_mb=rel.get("pico_mb"))
        ps.achou(escuta.achado(rel))
    return rel


def _segundo_ouvido(ctx, arm, p: str, analises: list[dict], pedido: dict | None) -> dict | None:
    """Passo `catalogo.ouvido` (22/12): o Gemini ouve a gravação e corrige o texto da fala (nome de produto, preço, palavra que não
    existe) antes do alinhamento e do catálogo (etapas/ouvido_cerebro.py). Nunca derruba o catálogo."""
    from motor.cerebro import gemini_vertex as G
    from motor.etapas import escuta, ouvido_cerebro as OC, passos
    if not OC.ligado() or not G.disponivel() or not any(escuta.tem_fala(a) for a in analises):
        return None
    try:
        from motor.memoria import loja
        vocab = loja.Loja().vocabulario()
    except Exception:  # noqa: BLE001
        vocab = []
    ctx.progresso(0.14, "O Gemini está ouvindo as falas para acertar cada palavra.")
    with passos.passo("catalogo.ouvido", ferramenta="Gemini (áudio da gravação)", videos=len(analises)) as ps:
        try:
            rel = OC.ouvir(arm, p, analises, ctx.cfg, dicas=escuta.dicas_do_pedido(pedido, None, vocab),
                           contexto=str((pedido or {}).get("texto") or ""), progresso=lambda m, fr=0.0: ctx.progresso(0.14 + 0.01 * fr, m))
        except Exception as e:  # noqa: BLE001 - o segundo ouvido nunca derruba o catálogo
            rel = {"estado": "queda", "videos": len(analises), "feitos": 0, "trocas": 0, "duvidas": 0,
                   "frase": "O segundo ouvido falhou agora; segui com a transcrição que já havia."}
            import logging
            logging.getLogger("motor.catalogo").warning("segundo ouvido quebrou: %s: %s", type(e).__name__, e)
        ps.anotar(videos=rel.get("videos"), feitos=rel.get("feitos"), trocas=rel.get("trocas"), duvidas=rel.get("duvidas"))
        ps.achou(OC.achado(rel))
    return rel


def _alinhamento(ctx, arm, p: str, analises: list[dict]) -> dict | None:
    """Passo `catalogo.alinhamento` (bloco 1): alinhamento forçado palavra por palavra (wav2vec2 em ONNX, como o WhisperX) e os
    termos da casa corrigidos na transcrição, antes do catálogo (etapas/escuta.py, `alinhar`). Nunca derruba o catálogo."""
    from motor.etapas import escuta, passos
    from motor.etapas import alinhar as AL
    with passos.passo("catalogo.alinhamento", ferramenta=f"alinhamento forçado {AL.MODELO_ID} (onnxruntime, local) + termos da casa",
                      videos=len(analises)) as ps:
        try:
            rel = escuta.alinhar(arm, p, analises, ctx.cfg, progresso=lambda m, fr=0.0: ctx.progresso(0.15 + 0.05 * fr, m))
        except Exception as e:  # noqa: BLE001 - o alinhamento nunca derruba o catálogo
            rel = {"estado": "queda", "motivo": "erro", "videos": len(analises), "palavras": 0, "alinhadas": 0, "trocas": 0,
                   "frase": escuta.QUEDAS_ALINHA["erro"]}
            import logging
            logging.getLogger("motor.catalogo").warning("alinhamento quebrou: %s: %s", type(e).__name__, e)
        ps.anotar(videos=rel.get("videos"), palavras=rel.get("palavras"), alinhadas=rel.get("alinhadas"), trocas=rel.get("trocas"),
                  pico_mb=rel.get("pico_mb"))
        ps.achou(escuta.achado_alinha(rel))
    return rel


def chave_entrada(analises: list[dict], pedido, trilhas, vozes: str, broll: str = "", leitura: str = "") -> str:
    """O que, se mudar, refaz o catálogo (o resto reaproveita o catalogo.txt já montado).
    15/12 (revisão da onda 2): as trilhas do acervo entram na chave. O catálogo mostra ao diretor as músicas que existem; sem
    isto, um projeto com catálogo em cache (o Super Kal refeito do zero) continuava vendo só a 70-abas depois da subida do
    acervo, o diretor pedia a 70-abas e o filme saía com a mesma música de sempre.
    16/12 (onda 6, visão): `broll` = assinatura do modelo de busca de b-roll. Vazia (sem modelo) = a mesma chave de antes:
    nenhum catálogo em cache é refeito só por esta mudança.
    22/12: `leitura` = versão da leitura da fala, só quando alguma análise tem a leitura rica (projeto já lido: a mesma chave)."""
    ids_trilhas = sorted(str(t.get("id")) for t in trilhas or [])
    return hash_texto(json.dumps([a["arquivo"]["id"] for a in analises]) + json.dumps(pedido, sort_keys=True, ensure_ascii=False)
                      + json.dumps([len(json.dumps(a)) for a in analises]) + f"|vozes {vozes}" + "|trilhas " + json.dumps(ids_trilhas)
                      + (f"|broll {broll}" if broll else "") + (f"|leitura {leitura}" if leitura else ""))


# ================================================================ B-ROLL DISPONÍVEL (16/12, onda 6, frente visão)
# Por quê: o diretor via cada clipe por um resumo de ~20 palavras e não sabia ONDE, no material, havia imagem para a palavra
# que pede cobertura ("açougue", "cacau", "caixa"). Agora o catálogo ganha uma seção curta com, para as palavras do pedido e as
# que mais se repetem nas falas, os melhores planos do PRÓPRIO material (clipe e trecho no tempo do clipe, nota do SigLIP 2).
# O acervo de b-roll também é buscado, mas fica só no broll.json: a direção ainda não põe b-roll do acervo (caixa de
# ferramentas: "não prometa"). Sem o modelo (motor/etapas/broll_busca.py) não há seção e o catálogo sai igual ao de antes.
BROLL_FRASES_MAX = 12
BROLL_POR_FRASE = 3
_PARADAS = set("""porque quando onde entao assim aqui agora ainda tambem sempre nunca coisa coisas isso esse essa esses essas aquele
aquela aquilo muito muita muitos muitas outro outra outros outras nosso nossa nossos nossas voces vocês estao estava estamos
tinha tenho temos fazer feito fazendo falar falando dizer disse vamos vai vou foram ser sera seria sendo esta estou olha olhar
obrigado obrigada pessoal galera tudo nada cada mesmo mesma porque pode podem poder precisa preciso""".split())


def frases_broll(pedido: dict | None, clipes: list[dict], n: int = BROLL_FRASES_MAX) -> list[str]:
    """As palavras que o diretor provavelmente cobre com imagem: obrigatórias do pedido (inteiras), palavras longas do pedido
    e as palavras de conteúdo que mais se repetem nas falas (2+ vezes). Determinístico (mesma entrada, mesma lista)."""
    pedido = pedido or {}
    out: list[str] = []

    def por(x: str) -> None:
        x = " ".join(str(x or "").split()).strip(" .,;:!?\"'")
        if x and len(x) >= 3 and norm(x) not in {norm(o) for o in out} and len(out) < n:
            out.append(x)
    for o in pedido.get("obrigatorio") or []:
        if isinstance(o, str) and 1 <= len(o.split()) <= 4:
            por(o)
    for w, orig in _palavras(pedido.get("texto", "")):
        if len(w) >= 5 and w not in GENERICAS and w not in _PARADAS:
            por(orig)
    conta: dict[str, int] = {}
    forma: dict[str, str] = {}
    for c in clipes:
        for f in c.get("falas") or []:
            for w, orig in _palavras(f.get("texto", "")):
                if len(w) >= 5 and w not in GENERICAS and w not in _PARADAS:
                    conta[w] = conta.get(w, 0) + 1
                    forma.setdefault(w, orig)
    for w, k in sorted(conta.items(), key=lambda x: (-x[1], x[0])):
        if k < 2:
            break
        por(forma[w])
    return out


def _palavras(s: str) -> list[tuple[str, str]]:
    """(forma sem acento para comparar, forma original em minúsculas para a busca): o SigLIP entende "açougue" melhor que
    "acougue"."""
    return [(norm(w), w) for w in re.findall(r"[^\W\d_]+", str(s or "").lower()) if norm(w)]


def texto_broll(achados: dict[str, list[dict]], clipes: list[dict]) -> str:
    """A seção do catálogo: uma linha por palavra com os planos do próprio material (Cnn e trecho em segundos do clipe)."""
    ids = {c["arquivo"]: c["id"] for c in clipes}
    linhas = []
    for frase, hs in achados.items():
        partes = [f"{ids[h['clipe']]} {_num(h['t0'])}-{_num(h['t1'])} s (nota {h['nota']:.2f})"
                  for h in hs if h.get("origem", "projeto") == "projeto" and h.get("clipe") in ids][:BROLL_POR_FRASE]
        if partes:
            linhas.append(f'- "{frase}": ' + "; ".join(partes))
    if not linhas:
        return ""
    return ("### B-roll disponível (imagem real do material para a palavra: clipe, trecho no tempo do clipe e nota 0-1 da busca "
            "por imagem; use como cobertura quando a fala citar a palavra)\n" + "\n".join(linhas))


def broll_para_diretor(ctx, arm, p: str, analises: list[dict], cat: dict, pedido: dict | None) -> str | None:
    """Indexa o material do projeto (incremental), busca as palavras e grava `projetos/<p>/broll.json`. Devolve a seção do
    catálogo ("" sem achado; o catálogo nunca quebra por causa do b-roll).
    16/12 (fechamento da onda 6, achado do revisor): FALHA (memória, tempo, filho que morreu, modelo indisponível) devolve
    None, e a etapa não grava a chave com o b-roll: a próxima montagem do catálogo tenta de novo, em vez de reaproveitar para
    sempre o catálogo sem a seção."""
    try:
        from motor.etapas import broll_busca as BR
        if not BR.disponivel(ctx.cfg):
            return None
        frases = frases_broll(pedido, cat.get("clipes") or [])
        if not frases:
            return ""
        ctx.progresso(0.5, "Procurando b-roll no próprio material para as palavras do pedido.")
        rel = BR.indexar_projeto(ctx.cfg, arm, p, analises,
                                 progresso=lambda f, m: ctx.progresso(0.5 + 0.3 * f, m))
        achados = BR.buscar(ctx.cfg, arm, frases, projeto=p, acervo=True, k=BROLL_POR_FRASE + 2)
        arm.gravar_json(f"projetos/{p}/broll.json", {"modelo": BR.assinatura_modelo(ctx.cfg), "frases": frases,
                                                     "achados": achados, "indice": rel})
        return texto_broll(achados, cat.get("clipes") or [])
    except Exception as e:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).warning("b-roll por frase não entrou no catálogo: %s", e)
        return None


def caber_broll(txt: str, sec: str, limite: int | None) -> str:
    """16/12 (fechamento da onda 6, achado do revisor): a seção de b-roll entra DEPOIS do corte do catálogo; ela só entra até
    onde cabe no orçamento de tokens (as linhas de baixo saem primeiro; sem nenhuma linha que caiba, a seção fica de fora)."""
    if not sec or not limite:
        return sec
    linhas = sec.rstrip("\n").split("\n")
    cab, corpo = linhas[0], linhas[1:]
    while corpo:
        cand = cab + "\n" + "\n".join(corpo)
        if estimar_tokens(txt.rstrip() + "\n\n" + cand + "\n") <= int(limite):
            return cand
        corpo.pop()
    return ""


try:
    from motor.etapas import ErroDefinitivo, etapa
except ImportError:  # pragma: no cover
    etapa = None

if etapa is not None:
    @etapa("catalogo")
    def rodar(ctx) -> dict:
        from motor.etapas import armazem_b
        import validar  # noqa: F401  (packages/schemas/py no sys.path via armazem_b)
        arm = armazem_b.Armazem(ctx)
        p = ctx.projeto
        analises = [arm.ler_json(k) for k in sorted(arm.listar(f"derivados/{p}/")) if k.endswith("/analise.json")]
        if not analises:
            raise ErroDefinitivo("nenhuma análise pronta para montar o catálogo")
        pedido = arm.pedido(p)
        from motor.etapas import passos
        _ouvido_fino(ctx, arm, p, analises, pedido)
        _segundo_ouvido(ctx, arm, p, analises, pedido)
        _alinhamento(ctx, arm, p, analises)
        from motor import serie
        pedido, analises = serie.preparar(ctx, arm, analises, pedido)      # 21/12: pedido de vários filmes = um projeto por filme
        falas = sum(len((a.get("transcricao") or {}).get("segmentos") or []) for a in analises)
        momentos = sum(len((a.get("visao") or {}).get("momentos") or []) for a in analises)
        passos.anotar(falas=falas, momentos=momentos, videos=len(analises))
        passos.achou(f"{falas} falas e {momentos} momentos de {len(analises)} vídeo{'s' if len(analises) != 1 else ''}, prontos para o diretor")
        trilhas = armazem_b.trilhas(ctx.cfg)
        from motor.memoria import loja
        modelos = loja.Loja().nomes_modelos()
        from motor.etapas import falante as _fal, vozes as _vz
        voz_pronta = _fal.modelo_presente(ctx.cfg)           # o catálogo com e sem vozes rotuladas são diferentes
        try:                                                  # 16/12 (onda 6): vazio sem o modelo de b-roll (chave igual à de antes)
            from motor.etapas import broll_busca as _br
            broll_sig = _br.assinatura_modelo(ctx.cfg)
        except Exception:  # noqa: BLE001
            broll_sig = ""
        leitura_sig = LF.VERSAO if any(LF.rica(a) for a in analises) else ""
        chave_in = chave_entrada(analises, pedido, trilhas, f"{_vz.VERSAO} {voz_pronta}", broll=broll_sig, leitura=leitura_sig)
        meta = arm.ler_json(f"projetos/{p}/catalogo.meta.json", padrao={})
        if meta.get("entrada") == chave_in and arm.existe(f"projetos/{p}/catalogo.txt"):
            return {"catalogo": meta.get("hash"), "tokens": meta.get("tokens"), "reaproveitado": True}
        ctx.progresso(0.2, f"Montando o catálogo de {len(analises)} arquivos.")
        cat, txt = montar(analises, pedido, p, limite=ctx.cfg.orcamento_entrada, trilhas=trilhas, modelos=modelos,
                          armazenamento=ctx.armazenamento, dados=ctx.cfg.dados, cfg=ctx.cfg)
        validar.validar("catalogo", cat)
        if broll_sig:                                         # 16/12 (onda 6): b-roll disponível por palavra, no texto do diretor
            sec = broll_para_diretor(ctx, arm, p, analises, cat, pedido)
            if sec is None:                                   # 16/12 (fechamento): falhou agora; a chave não guarda o b-roll
                chave_in = chave_entrada(analises, pedido, trilhas, f"{_vz.VERSAO} {voz_pronta}", leitura=leitura_sig, broll="")
                sec = ""
            if sec and leitura_sig:                           # 22/12 (revisão): a leitura rica enchia o limite e o b-roll sumia em silêncio
                txt = encaixar(cat, pedido, com_leitura=True, reserva=estimar_tokens("\n\n" + sec + "\n") + 2)
            sec = caber_broll(txt, sec, (cat.get("orcamento") or {}).get("limite"))
            if sec:
                txt = txt.rstrip() + "\n\n" + sec + "\n"
                cat["orcamento"]["tokens_estimados"] = estimar_tokens(txt)
        arm.gravar_json(f"projetos/{p}/catalogo.json", cat)
        arm.gravar_texto(f"projetos/{p}/catalogo.txt", txt)
        h = hash_texto(txt)
        arm.gravar_json(f"projetos/{p}/catalogo.meta.json", {"entrada": chave_in, "hash": h, "tokens": cat["orcamento"]["tokens_estimados"]})
        return {"catalogo": h, "tokens": cat["orcamento"]["tokens_estimados"], "clipes": len(cat["clipes"])}


# ================================================================ CAIXA DE FERRAMENTAS (16/12, releitura, onda 5)
# Por quê: o diretor prometia o que o editor não tem (o diagnóstico de 15/12 achou conceitos que dependiam de recurso inexistente
# e saídas fora da lista). A caixa é GERADA DO CÓDIGO (registro de linguagens, modelos do kit que existem no disco, câmeras,
# looks de cor e o acervo por tipo da biblioteca), o mesmo texto para Claude e Gemini: o que cada recurso faz, quando usar e
# quando não usar. `recursos_inexistentes(direcao)` confere por código os nomes que a direção usou: o que não existe vira
# problema devolvido ao crítico. O texto cuida do tamanho: acima de CAIXA_MAX caracteres, só as linguagens candidatas do
# pedido vão inteiras e as outras viram uma linha.
CAIXA_MAX = 3500
# os modelos do kit que a direção escolhe pelo campo `grafismo` do bloco (texto de tela); os outros o editor põe sozinho
GRAFISMO_DESC = {
    "rotulo": ("rótulo curto ao lado de quem fala (ideia, número, nome de produto)", "a ideia do trecho em 1 a 4 palavras",
               "frase longa ou texto que repete a legenda"),
    "palavra_tela": ("UMA palavra grande no meio da tela, no tempo em que é dita", "a palavra-chave do AUGE do trecho",
                     "em todo bloco (perde a força) ou com outra palavra grande no mesmo bloco"),
    "palavra_cores": ("a palavra dita trocando de cor no ritmo", "oferta, energia, lista de benefícios",
                      "comunicado sóbrio, institucional, cinema"),
    "carimbo": ("selo carimbado com impacto (PROMOÇÃO, NOVO, HOJE)", "oferta com prazo, virada de preço",
                "fato que o material não prova; peça sóbria"),
}
CAMERA_DESC = {
    "parado": ("plano firme, sem zoom", "fala forte, informação, respiro depois de um trecho agitado", "o filme inteiro (vira foto)"),
    "afastar": ("abre a cena devagar (1,14 -> 1,00)", "revelar o lugar, começo de bloco, fecho", "plano curto de impacto"),
    "punch_auge": ("soco de zoom no tempo da palavra", "SÓ no AUGE marcado (trilha.drop_em)", "fora do AUGE (o editor tira e avisa)"),
    "deriva": ("deriva lateral lenta, como quem anda junto", "bastidor, vlog, cobertura", "comunicado, tela com texto legível"),
    "troca_eixo": ("a 2a metade do plano reenquadra fechado do outro lado", "fala longa do mesmo take (evita salto)",
                   "plano com menos de 1,6 s (vira parado)"),
}
# 16/12: as mesmas descrições em uma frase, para a caixa resumida (teto do sistema)
CAMERA_CURTA = {"parado": "firme; fala forte, respiro", "afastar": "abre 1,14->1,00; revelar o lugar", "punch_auge": "soco de zoom, só no AUGE",
                "deriva": "lateral lenta; bastidor, vlog", "troca_eixo": "reenquadra do outro lado; fala longa do mesmo take"}
GRAFISMO_CURTO = {"rotulo": "ideia em 1-4 palavras", "palavra_tela": "UMA palavra grande no AUGE", "palavra_cores": "palavra trocando de cor; oferta",
                  "carimbo": "selo PROMOÇÃO/NOVO; oferta com prazo"}
# 17/12 (onda 11): efeitos-assinatura (`blocos[].efeitos`), o pulo do gato que a montagem executa de verdade
EFEITOS_DESC = {
    "janela_tela": ("a janela, monitor ou parede clara ATRÁS de quem fala vira uma TELA passando o `momento` (a loja, o produto); "
                    "a pessoa continua na frente; o editor acha a janela sozinho e acompanha a câmera. Sem tela na cena, o vídeo "
                    "abre num CARTÃO com moldura num canto livre, enquanto a pessoa fala",
                    "conceito de 'o mundo do cliente entra na sala', bastidor com janela ou monitor atrás",
                    "rosto enorme no quadro com título e legenda juntos (não sobra canto livre: o efeito sai com aviso) ou em cobertura"),
    "texto_objeto": ("as palavras do `texto` SAEM de um ponto (sentido sai, ancora boca = microfone: o que é dito vira título) ou "
                     "ENTRAM nele (sentido entra, ancora orelha_esq/orelha_dir = concha do fone: o que é ouvido some lá dentro); "
                     "o ponto acompanha a pessoa", "fala com microfone ou fone em quadro, frase-chave curta (até 8 palavras)",
                     "texto longo ou em todo bloco"),
    "texto_atras": ("o `texto` como título ATRÁS de quem fala (a pessoa passa na frente das letras)",
                    "virada de bloco com a pessoa de frente em quadro, título de 1 a 4 palavras", "em cobertura ou produto"),
}
# promessas de conceito que o editor não faz hoje (conferência conservadora: só o que certamente não existe no motor)
PROMESSAS_SEM_RECURSO = (
    (re.compile(r"\b(3d|tridimensional)\b", re.I), "3D"),
    (re.compile(r"\b(chroma|tela verde|fundo verde)\b", re.I), "chroma key"),
    (re.compile(r"\b(lip ?sync|sincronia labial|dublagem)\b", re.I), "dublagem/lip sync"),
    (re.compile(r"\b(rotoscop\w*)\b", re.I), "rotoscopia"),
    (re.compile(r"\b(drone|a[eé]rea gerada)\b", re.I), "imagem de drone que o material não tem"),
)


def _modelos_kit() -> set[str]:
    """Os modelos que existem no kit AGORA (packages/kit/kit/modelos/*.js). Sem o kit no disco: conjunto vazio (nada é cortado)."""
    try:
        from motor import config
        return {p.stem for p in (config.KIT / "kit" / "modelos").glob("*.js")}
    except Exception:  # noqa: BLE001
        return set()


def _looks() -> set[str]:
    try:
        from motor.etapas import cor as COR
        return set(COR.LOOKS)
    except Exception:  # noqa: BLE001
        return set()


def _transicoes_conhecidas() -> set[str]:
    """Toda transição que algum caminho do motor monta: o banco das linguagens + os apelidos dos modelos de vídeo."""
    from motor.etapas import linguagens as LING
    out = {t for lg in LING.todas().values() for t in lg.get("transicoes") or []}
    try:
        from motor.memoria.loja import Loja
        lj = Loja()
        for n in lj.nomes_modelos():
            out |= set((lj.modelo(n) or {}).get("transicoes") or {})
    except Exception:  # noqa: BLE001
        out |= {"corte_batida", "whip", "mascara", "aba71", "impacto", "match", "flash", "fade"}
    return out


def linguagens_candidatas(pedido: dict | None, n: int = 3) -> list[str]:
    """As linguagens mais prováveis para o pedido (padrão do modelo/modo, tipo de vídeo e palavras do pedido), na ordem."""
    from motor.etapas import linguagens as LING
    p = pedido or {}
    modelo = {"anuncio": "anuncio-produto", "empresa": "empresa-institucional", "daily_vlog": "daily-vlog"}.get(p.get("tipo_video") or "", "evento-reel")
    pad = LING.padrao_para(modelo, p.get("modo"))
    alvo = set(tokens(" ".join(str(p.get(k) or "") for k in ("texto", "tipo_video", "modo"))))
    pontos = {}
    for lid, lg in LING.todas().items():
        s = 3.0 if lid == pad else 0.0
        s += 2.0 if p.get("tipo_video") in (lg.get("tipos_video") or []) else 0.0
        s += len(alvo & set(tokens(" ".join([lg.get("nome", ""), lg.get("quando_usar", ""), " ".join(lg.get("tipos_video") or [])]))))
        pontos[lid] = s
    return sorted(pontos, key=lambda k: (-pontos[k], LING.ids().index(k)))[:n]


def caixa_de_ferramentas(pedido: dict | None = None, *, acervo_txt: str | None = None, resumir: bool | None = None,
                         minima: bool = False) -> str:
    """O texto da caixa de ferramentas para o prompt do diretor (e do crítico, que lê o mesmo sistema). `acervo_txt`: o
    catálogo por tipo da biblioteca (biblioteca.texto_para_diretor), quando há. `resumir=None` resume só se passar do teto.
    Inteira: todas as linguagens com tudo (o que fazem, quando usar e não usar). Resumida (16/12: o sistema tem teto de 6 000
    tokens, tests/test_b_memoria): a linguagem candidata do pedido vai inteira, as outras numa linha (quando usar), câmeras e
    grafismos numa linha cada e o acervo só com a contagem por tipo."""
    from motor.etapas import linguagens as LING
    kit = _modelos_kit()
    graf = [m for m in GRAFISMO_DESC if not kit or m in kit]
    cab = "## CAIXA DE FERRAMENTAS (gerada do código do editor: só existe o que está aqui; não prometa outra coisa)"
    aviso_acervo = ("Pela direção só entra a TRILHA (`trilha.id`, a do catálogo); filtros de cor, texturas, estilos de legenda e "
                    "b-roll do acervo ainda não entram pela direção: não prometa.")
    partes = [cab]
    partes.append("### Câmera por momento (`camera` no bloco ou na fala)\n" + "\n".join(
        f"- {c}: {d[0]}. Use: {d[1]}. Não use: {d[2]}." for c, d in CAMERA_DESC.items() if c in LING.CAMERAS))
    partes.append("### Texto de tela do bloco (`grafismo`, modelo do kit)\n" + "\n".join(
        f"- {m}: {GRAFISMO_DESC[m][0]}. Use: {GRAFISMO_DESC[m][1]}. Não use: {GRAFISMO_DESC[m][2]}." for m in graf)
        + "\n- Os outros grafismos de cada linguagem (chip, minimapa, cartões, abas...) o editor põe pela âncora e pelos campos do "
          "bloco; nenhum modelo fora da lista da linguagem entra.")
    partes.append("### Efeitos-assinatura (`efeitos` no bloco, até 3, 1,5 a 6 s, na fala `sobre` e na palavra `na_palavra`)\n" + "\n".join(
        f"- {t}: {d[0]}. Use: {d[1]}. Não use: {d[2]}." for t, d in EFEITOS_DESC.items()))
    if acervo_txt:
        partes.append("### Acervo por tipo (o que a biblioteca tem agora). " + aviso_acervo + "\n" + acervo_txt.strip())
    completo = "\n\n".join(partes + [LING.texto_para_prompt()])
    if not minima and (resumir is False or (resumir is None and len(completo) <= CAIXA_MAX)):
        return completo
    cand = linguagens_candidatas(pedido, n=1)
    todas = LING.todas()
    r = [cab,
         "Câmera (`camera` no bloco ou na fala): " + "; ".join(f"{c} ({CAMERA_CURTA[c]})" for c in CAMERA_DESC if c in LING.CAMERAS) + ".",
         "Texto de tela (`grafismo` do bloco): " + "; ".join(f"{m} ({GRAFISMO_CURTO[m]})" for m in graf)
         + ". Os outros grafismos da linguagem o editor põe pela âncora."]
    # 17/12 (onda 11): a caixa resumida está no teto (CAIXA_MAX); os efeitos vão na linha fixa do prompt do diretor
    if acervo_txt:
        r.append("Acervo: " + "; ".join(x.strip().rstrip(":") for x in acervo_txt.splitlines() if x.strip() and not x.lstrip().startswith("-"))
                 + ". " + aviso_acervo)
    r.append("Linguagem (`linguagem`, UMA; o contrato aberto vale dentro dela: `cor`, `grafismo`, `saida`, `camera` por bloco; "
             "`camera` e `vel` 1,0-1,25 por fala; `legenda_estilo`; `trilha.volume_db`/`ducking_db`; `fecho.tipo` logo|texto|nenhum, "
             "até 2 s; fora da linguagem vira aviso e o padrão dela; punch só no AUGE; nada igual duas vezes seguidas).")
    r.append("Candidata deste pedido:\n" + "\n".join(LING.texto_de(i) for i in cand))
    if minima:
        # 16/12 (fechamento da onda 5): o sistema do diretor passou do teto (regras do dono crescem a cada reprovação). A caixa
        # mínima guarda a candidata inteira e só os nomes das outras; quem escolher outra recebe o banco dela pelo resolvedor
        # (transição fora vira aviso e a padrão da linguagem). As regras do dono nunca são cortadas.
        r.append("Outras linguagens (o editor aplica o sistema inteiro delas): " + ", ".join(i for i in LING.ids() if i not in cand) + ".")
        return "\n".join(r)
    r.append("Outras (o editor aplica o sistema inteiro delas; transições na linha):\n" + "\n".join(
        f"- {i}: {str(todas[i]['quando_usar']).split(':')[0].split('.')[0][:70]} [{', '.join(todas[i]['transicoes'])}]"
        for i in LING.ids() if i not in cand))
    return "\n".join(r)


def recursos_inexistentes(direcao: dict | None, trilhas: list[dict] | None = None, modo: str | None = None) -> list[str]:
    """Conferência por código: todo nome de recurso que a direção usou e o editor não tem. Cada item começa com
    «recurso inexistente: » (vai ao crítico como problema; o resolvedor, por sua vez, troca pelo padrão da linguagem e avisa)."""
    from motor.etapas import linguagens as LING
    d = direcao or {}
    out: list[str] = []
    if d.get("linguagem") and d["linguagem"] not in LING.ids():
        out.append(f"recurso inexistente: linguagem «{d['linguagem']}» (há: {', '.join(LING.ids())})")
    trans, looks, kit = _transicoes_conhecidas(), _looks(), _modelos_kit()
    for b in d.get("blocos") or []:
        bid = b.get("id")
        if b.get("saida") and b["saida"] not in trans:
            out.append(f"recurso inexistente: transição «{b['saida']}» no bloco {bid}")
        g = b.get("grafismo")
        if g and (g not in LING.TEXTO_TELA_MODELOS or (kit and g not in kit)):
            out.append(f"recurso inexistente: grafismo «{g}» no bloco {bid} (texto de tela: {', '.join(LING.TEXTO_TELA_MODELOS)})")
        if b.get("camera") and b["camera"] not in LING.CAMERAS:
            out.append(f"recurso inexistente: câmera «{b['camera']}» no bloco {bid} (há: {', '.join(LING.CAMERAS)})")
        if b.get("cor") and looks and b["cor"] not in looks:
            out.append(f"recurso inexistente: cor «{b['cor']}» no bloco {bid}")
        for ef in b.get("efeitos") or []:                 # 17/12 (onda 11)
            if ef.get("tipo") not in EFEITOS_DESC:
                out.append(f"recurso inexistente: efeito «{ef.get('tipo')}» no bloco {bid} (há: {', '.join(EFEITOS_DESC)})")
            elif ef["tipo"] == "janela_tela" and not ef.get("momento"):
                out.append(f"recurso inexistente: janela_tela sem `momento` no bloco {bid} (a tela precisa de um momento do catálogo)")
            elif ef["tipo"] != "janela_tela" and not str(ef.get("texto") or "").strip():
                out.append(f"recurso inexistente: {ef['tipo']} sem `texto` no bloco {bid}")
        for fd in b.get("falas") or []:
            if fd.get("camera") and fd["camera"] not in LING.CAMERAS:
                out.append(f"recurso inexistente: câmera «{fd['camera']}» na fala {fd.get('id')}")
    le = d.get("legenda_estilo") or {}
    if le.get("familia") and le["familia"] not in LING.LEGENDA_FAMILIA_ESTILO:
        out.append(f"recurso inexistente: família de legenda «{le['familia']}» (há: {', '.join(LING.LEGENDA_FAMILIA_ESTILO)})")
    if le.get("cor") and le["cor"] not in LING.LEGENDA_CORES and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(le["cor"])):
        out.append(f"recurso inexistente: cor de legenda «{le['cor']}»")
    fe = d.get("fecho") or {}
    if fe.get("tipo") and fe["tipo"] not in LING.FECHOS:
        out.append(f"recurso inexistente: fecho «{fe['tipo']}» (há: {', '.join(LING.FECHOS)})")
    tr = d.get("trilha") or {}
    if trilhas is not None:
        ids_t = {t.get("id") for t in trilhas}
        for t in [tr.get("id")] + list(tr.get("ids") or []):
            if t and t not in ids_t:
                out.append(f"recurso inexistente: trilha «{t}» (não está na biblioteca)")
    txt = " ".join(str(x) for x in [d.get("conceito") or ""] + list(d.get("alem_do_pedido") or []))
    for rx, nome in PROMESSAS_SEM_RECURSO:
        if rx.search(txt):
            out.append(f"recurso inexistente: o conceito promete {nome}, que o editor não faz; reescreva o conceito com o que existe")
    return list(dict.fromkeys(out))


# ================================================================ QUADROS-CHAVE para o crítico (16/12, onda 5)
def quadros_chave(edl: dict | None, catalogo: dict | None, analises: dict | None, *, n_min: int = 3, n_max: int = 6,
                  drop_em: str | None = None) -> list[dict]:
    """3 a 6 miniaturas JÁ EXISTENTES da análise (derivados.quadros_chave) que mostram o filme: o gancho (1o plano), o AUGE
    (plano do bloco do drop, se houver), planos do meio espaçados e o último antes do fecho. De cada plano, o quadro-chave da
    fonte mais perto do meio do trecho usado. Devolve [{chave, t, clipe, papel, t_filme}] sem repetir chave."""
    if not edl or not analises:
        return []
    arq_de = {c.get("id"): c.get("arquivo") for c in (catalogo or {}).get("clipes") or []}
    planos = [p for p in edl.get("planos") or [] if p.get("fonte")]
    if not planos:
        return []
    # 16/12 (fechamento): `drop_em` vem da direção (quem chama passa); o EDL resolvido não guarda o drop
    drop = drop_em or ((edl.get("trilha") or {}).get("drop_em") or (edl.get("origem") or {}).get("drop_em"))
    escolha: list[tuple[str, dict]] = [("gancho", planos[0])]
    auge = next((p for p in planos if drop and p.get("bloco") == drop), None)
    if auge is not None:
        escolha.append(("auge", auge))
    meio = planos[1:-1]
    k = max(0, n_max - len(escolha) - 1)
    if meio and k:
        passo = max(1, len(meio) // (k + 1))
        escolha += [("meio", p) for p in meio[passo - 1::passo][:k]]
    if len(planos) > 1:
        escolha.append(("fim", planos[-1]))
    out, vistas = [], set()
    for papel, p in escolha:
        an = analises.get(arq_de.get(p["fonte"])) or analises.get(p["fonte"])
        qs = ((an or {}).get("derivados") or {}).get("quadros_chave") or []
        if not qs:
            continue
        dur = float(p.get("t1", 0)) - float(p.get("t0", 0))
        alvo = float(p.get("s0") or 0) + dur * float(p.get("vel") or 1.0) / 2
        q = min(qs, key=lambda q: abs(float(q.get("t") or 0) - alvo))
        if q.get("chave") in vistas:
            continue
        vistas.add(q.get("chave"))
        out.append({"chave": q["chave"], "t": q.get("t"), "clipe": p["fonte"], "papel": papel, "t_filme": p.get("t0")})
        if len(out) >= n_max:
            break
    return out          # menos de n_min só quando o material não tem mais quadros distintos (o crítico vê o que existe)
