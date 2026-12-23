"""A IMAGEM DE APOIO QUE FALTA (23/12, açougue: o filme do editor tinha 4 apoios em 72 s, todos foto; o feito à mão e aprovado pelo dono
tem uns 14 em 91 s, quase todos vídeo, um a cada 5 a 6 s).

Por que faltava: o apoio só nascia do que o diretor escrevia (4 itens) e de uma oferta feita antes do encaixe, numa linha do tempo
estimada: nada nos 6 primeiros segundos, nada na última fala, 6 s de distância mínima, cada coisa uma vez só por filme, e só a palavra
exata do dicionário («temperozinho», «salzinho», «bota pra assar» não valiam). Aqui a conta é feita no filme JÁ ENCAIXADO:

1. `medir(edl)`: onde a tela tem novidade forte (imagem de fora, material do cliente cobrindo a fala, efeito, título, fecho) e quanto tempo
   fica só gente falando. Vai para `origem.apoio_medida`; abaixo da meta vira aviso, nunca trava nem laço de conserto.
2. `completar(...)`: no maior vão, a coisa que a fala nomeia ali ganha imagem: primeiro o material do próprio cliente (o produto real, sem
   boca falando), depois vídeo da prateleira, depois foto. Sem coisa nomeada, sem imagem certa ou em cima de piada, efeito, preço e produto
   na mão: fica quem fala (errado é pior que nenhum). Só a prateleira da casa: nenhuma busca paga, nenhuma rede.
O que entrou fica na direção (`cobertura`), com o mesmo formato de sempre: a direção guardada re-resolve igual."""
from __future__ import annotations

import logging

log = logging.getLogger("motor.apoio.completar")

VAZIO_MAX_S = 5.5                     # mais que isto de gente falando sem novidade é tempo morto (o aprovado fica em 5 a 6 s)
A_CADA_S, BOM_A_CADA_S, TETO_A_CADA_S = 6.5, 4.8, 4.2      # a meta que vira aviso; até onde se completa (o aprovado, com os closes do produto, tem 19 em 91 s); o teto
TETO_DE_ARQUIVOS = 30                 # num filme comprido: metade e pouco do teto do projeto (EDITOR_APOIO_FILME_MAX), que guarda duas versões
ABRE_S = 2.6                          # o gancho é de quem fala
RESPIRO_S = 1.3                       # o rosto entre duas imagens: menos que isto é pisca (a lista dita, «sal grosso ou chimichurri», emenda)
LISTA_S = 1.2
PECA_S = 4.0                          # «… o coxão duro, que é uma carne muito boa»: até aqui a «carne» ainda é a peça que a fala acabou de nomear
DURA_S, ENTRA_S = 1.6, 0.4            # o tamanho que uma imagem ocupa na conta, antes de o resolvedor decidir
REPETE_S = 12.0                       # a mesma coisa de novo só depois disto, e com outra imagem
PASSADAS = 4
# a coisa dita sem vídeo próprio aceita o vídeo desta outra, que mostra a mesma coisa (nunca outro produto nem outro preparo)
TAMBEM = {"carne": ("carne_crua", "bife", "cortar"), "carne_crua": ("carne",), "churrasco": ("brasa",), "brasa": ("churrasco", "fogo"), "chimichurri": ("ervas",),
          "corte_boi": ("carne_crua",), "peru": ("ceia",)}


# ---------------------------------------------------------------- a medida
def _so_quem_fala(edl: dict) -> list[tuple[float, float, str]]:
    from motor.etapas.qa import cobertura_sintonia as COB
    planos, voz = edl.get("planos") or [], edl.get("voz") or []
    out = [(float(p["t0"]), float(p["t1"]), "apoio") for p in planos if COB.de_banco(p)]
    out += [(x["a"], x["b"], "material") for x in COB.cruzamentos([p for p in planos if not COB.de_banco(p)], voz) if not x["sincronizado"] and x["b"] - x["a"] >= 0.4]
    out += [(float(e["de"]), float(e["ate"]), "efeito") for e in edl.get("efeitos") or [] if e.get("de") is not None]
    out += [(float(m["de"]), float(m["ate"]), "titulo") for m in edl.get("motion") or [] if m.get("id") in ("gancho", "fecho") or str(m.get("id")).startswith("pergunta_")]
    return sorted(out)


def _juntas(xs: list, folga: float = 0.05) -> list[list[float]]:
    out: list[list[float]] = []
    for a, b in sorted((x[0], x[1]) for x in xs):
        if out and a <= out[-1][1] + folga:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _vaos(cheio: list, dur: float) -> list[tuple[float, float]]:
    pontas = [0.0, *(x for ab in _juntas(cheio) for x in ab), dur]
    return [(a, b) for a, b in zip(pontas[::2], pontas[1::2]) if b - a > 0.05]


def _imagens(xs: list) -> list:
    """As imagens que cobrem fala, uma vez cada (a que atravessa a emenda de duas falas é uma só). A capa, no primeiro quadro, não conta."""
    return [ab for tipo in ("apoio", "material") for ab in _juntas([x for x in xs if x[2] == tipo and x[0] > 0.05], 0.02 if tipo == "material" else -0.02)]


def medir(edl: dict) -> dict:
    """Quanto o filme mostra além de gente falando: {apoios, coberto e em_video (frações), vazio_max_s, vazio_em, meta}."""
    from motor.apoio_externo import prateleira
    dur = float(edl.get("duracao") or 0.0)
    xs = _so_quem_fala(edl)
    imagens = _imagens(xs)
    tipo = lambda p: p.get("apoio_tipo") or (prateleira.item((((edl.get("fontes") or {}).get(p.get("fonte")) or {}).get("licenca") or {}).get("id")) or {}).get("tipo")      # noqa: E731
    fotos = sum(1 for p in edl.get("planos") or [] if p.get("origem") == "apoio" and tipo(p) == "imagem")
    vao = max(_vaos(xs, dur), key=lambda ab: ab[1] - ab[0], default=(0.0, 0.0))
    return {"apoios": len(imagens), "coberto": round(sum(b - a for a, b in imagens) / dur, 2) if dur else 0.0, "em_video": round(1 - fotos / len(imagens), 2) if imagens else 0.0, "vazio_max_s": round(vao[1] - vao[0], 2),
            "vazio_em": [round(vao[0], 2), round(vao[1], 2)], "meta": {"apoios": round(dur / A_CADA_S), "vazio_max_s": VAZIO_MAX_S}}


def registrar(edl: dict) -> None:
    """`origem.apoio_medida` e, abaixo da meta, UM aviso (o da medida de agora no lugar do antigo)."""
    org = edl.setdefault("origem", {})
    m = org["apoio_medida"] = medir(edl)
    av = org["avisos"] = [a for a in org.get("avisos") or [] if not a.startswith("cobertura do filme:")]
    if m["apoios"] < m["meta"]["apoios"] or m["vazio_max_s"] > m["meta"]["vazio_max_s"] + 0.5:
        av.append(f"cobertura do filme: {m['apoios']} imagens de apoio (meta {m['meta']['apoios']}) e {m['vazio_max_s']:.1f} s seguidos só de gente falando "
                  f"({m['vazio_em'][0]:.1f} a {m['vazio_em'][1]:.1f} s): a fala dali não nomeia nada que o material ou a prateleira mostrem".replace(".", ",").replace(" ,", " ."))


# ---------------------------------------------------------------- onde cabe
def serve_para(d: dict, fora) -> bool:
    """Anúncio, com a prateleira valendo. Depoimento, evento e comunicado ficam como o diretor fez, mesmo com uma imagem de fora. A linguagem
    documental ou institucional só fica de fora quando o filme não é de produto: açougue filmado como documentário também mostra a carne."""
    from motor.etapas.elementos import SERIAS, filme_que_vende
    if fora is None or fora.proibido() or not filme_que_vende(d):
        return False
    lg = d.get("linguagem")
    return lg not in SERIAS or (lg != "comunicado_claro" and d.get("modelo") == "anuncio-produto")


def _textos(d: dict, catalogo: dict | None) -> list[tuple[str, list[str]]]:
    """[(fala, palavras)] das falas do filme, na ordem dele."""
    textos = {f["id"]: str(f.get("texto") or "") for c in (catalogo or {}).get("clipes") or [] for f in c.get("falas") or []}
    return [(f.get("id"), textos.get(f.get("id"), "").split()) for b in d.get("blocos") or [] for f in b.get("falas") or []]


def assunto(d: dict, catalogo: dict | None) -> list[str]:
    """Tudo o que as falas do filme nomeiam: a imagem de uma comida de que ele não fala fica de fora."""
    from motor.apoio_externo import prateleira
    return sorted({c for _, ws in _textos(d, catalogo) for *_, c in prateleira.coisas_ditas(ws)})


def da_vez(d: dict, catalogo: dict | None):
    """-> função (fala, palavra) -> o produto de que o filme está tratando ali (prateleira.comida_da_vez): o tempero dito logo depois do peru é o
    tempero do peru."""
    from motor.apoio_externo import prateleira
    from motor.apoio_externo.regras import norm
    falas = _textos(d, catalogo)

    def onde(fala, palavra=None) -> list[str]:
        ate: list[str] = []
        for fid, ws in falas:
            if fid == fala:
                alvo, limpo = norm(palavra).split(), [norm(w).strip(".,;:!?… ") for w in ws]
                k = next((i for i in range(len(ws)) if alvo and limpo[i:i + len(alvo)] == alvo), None)
                return prateleira.comida_da_vez(ate + ws[:len(ws) if k is None else k + len(alvo)])
            ate += ws
        return []
    return onde


def foto_vira_video(d: dict, fora, catalogo: dict | None = None) -> list[str]:
    """A foto da prateleira que a direção trazia dá lugar ao vídeo da MESMA coisa, quando hoje há um. Vídeo de coisa parente não serve (23/12: a
    batata assada do peru virou batata frita): ali fica a foto, com a câmera andando."""
    from motor.apoio_externo import prateleira
    notas = []
    itens = [(b, c) for b in d.get("blocos") or [] for c in b.get("cobertura") or [] if isinstance(c, dict) and isinstance(c.get("apoio"), dict)]
    for _, c in itens:                                         # o vídeo guardado entra na cadência de hoje
        if hasattr(fora, "corrida"):
            c["apoio"] = fora.corrida(c["apoio"])
    vistos, falado, vez = {c["apoio"].get("id") for _, c in itens}, assunto(d, catalogo) if itens else [], da_vez(d, catalogo)
    for b, c in itens:
        f = c["apoio"]
        if f.get("provedor") != prateleira.PROVEDOR or f.get("tipo") != "imagem":
            continue
        q = {"busca": c.get("busca") or f.get("busca"), "busca_en": c.get("busca_en") or f.get("busca_en"), "palavra": c.get("na_palavra")}
        nova = fora._na_prateleira({**q, "produtos": _produtos(b), "assunto": falado, "da_vez": vez(c.get("sobre"), c.get("na_palavra"))}, vistos, tipo="video")
        if nova:
            vistos.add(nova["id"])
            c["apoio"] = nova
            notas.append(f"apoio de «{str(c.get('busca') or f.get('busca'))[:40]}» ({b.get('id')}): a foto deu lugar ao vídeo")
    return notas


def _produtos(b: dict) -> list[str]:
    return [f"{p.get('nome') or ''} {p.get('na_palavra') or ''}" for p in b.get("produtos") or [] if isinstance(p, dict)]


def _expressao(ws: list[str], i: int, n: int) -> str:
    """As palavras em que a imagem se prende: a coisa e, se ela é dita mais de uma vez na fala, as de antes até não haver outra igual."""
    from motor.apoio_externo.regras import norm
    limpo = [norm(w).strip(".,;:!?… ") for w in ws]
    a = i
    while a > 0 and i - a < 4 and sum(limpo[k:k + i + n - a] == limpo[a:i + n] for k in range(len(limpo))) > 1:
        a -= 1
    return " ".join(ws[a:i + n]).strip(".,;:!?… ")[:60]


def _falas(edl: dict, d: dict) -> list[dict]:
    """[{bloco, fala, palavras: [(t0, t1, texto)]}] do filme encaixado, sem a última (a despedida é de quem fala)."""
    pal = [(float(w[0]), float(w[1]), str(w[2])) for w in (edl.get("legendas") or {}).get("palavras") or []]
    voz = edl.get("voz") or []
    ordem = list(dict.fromkeys((v.get("bloco"), v.get("fala")) for v in voz))
    out = []
    for bid, fid in ordem[:-1]:
        b = next((b for b in d.get("blocos") or [] if b.get("id") == bid), None)
        fd = next((x for x in (b or {}).get("falas") or [] if x.get("id") == fid), None)
        if fd is None or fd.get("imagem") == "cobertura" or fd.get("fundo_de"):
            continue
        out.append({"b": b, "fala": fid, "palavras": [w for w in pal if any(v.get("fala") == fid and v.get("bloco") == bid and float(v["t0"]) - 0.06 <= w[0] < float(v["t1"])
                                                                             for v in voz)]})
    return out


def _momento_da_fala(edl: dict, catalogo: dict, t: float) -> str:
    """O tipo do momento da gravação de quem fala em `t` («produto» na mão, «impacto», «emocao»)."""
    v = next((v for v in edl.get("voz") or [] if float(v["t0"]) - 0.05 <= t < float(v["t1"])), None)
    c = next((c for c in (catalogo or {}).get("clipes") or [] if v and c.get("id") == str(v["fonte"]).split("_")[0]), None)
    s = float(v["s0"]) + (t - float(v["t0"])) * float(v.get("vel") or 1.0) if v else 0.0
    return next((str(m.get("tipo") or "") for m in (c or {}).get("momentos") or [] if float(m.get("t0") or 0) <= s < float(m.get("t1") or 0)), "")


def _ditas(edl: dict, d: dict, catalogo: dict, pedido: dict | None = None) -> list[dict]:
    """Cada coisa que a fala nomeia no filme, com o instante e o que vale para ela."""
    from motor.apoio_externo import prateleira, regras
    from motor.etapas import produto_falado as PF
    out, falas = [], _falas(edl, d)
    comida, ate = prateleira.filme_de_comida([w[2] for f in falas for w in f["palavras"]], pedido), []
    for f in falas:
        ws = [w[2] for w in f["palavras"]]
        preco = set(regras.palavras_de_preco(ws))
        for i, n, c in prateleira.coisas_ditas(ws, comida):
            if any(abs(i - k) <= 2 for k in preco):
                continue
            dito, t = " ".join(ws[i:i + n]).strip(".,;:!?… "), f["palavras"][i][0]
            out.append({"b": f["b"], "fala": f["fala"], "t": t, "ate": f["palavras"][i + n - 1][1], "dito": dito, "conceito": c, "na_palavra": _expressao(ws, i, n),
                        "da_vez": prateleira.comida_da_vez(ate + ws[:i + n]), "nomes": PF._nomes_de_produto(dito),
                        "peca": PF._nomes_de_produto(" ".join(w[2] for w in f["palavras"] if t - PECA_S <= w[0] <= t)), "momento": _momento_da_fala(edl, catalogo, t),
                        "perto": " ".join(w[2] for w in f["palavras"] if abs(w[0] - t) < 1.5)})
        ate += ws
    return out


# ---------------------------------------------------------------- qual imagem
class _Imagens:
    """O material do cliente e a prateleira, sem repetir nada do que o filme já mostra."""

    def __init__(self, d: dict, edl: dict, catalogo: dict, analises, fora):
        from motor.etapas import produto_falado as PF
        self.PF, self.d, self.fora, self.assunto = PF, d, fora, assunto(d, catalogo)
        arq = {c.get("id"): c.get("arquivo") for c in (catalogo or {}).get("clipes") or []}
        ocupados: dict = {}
        for x in [*(edl.get("planos") or []), *(edl.get("voz") or [])]:
            a = arq.get(str(x.get("fonte")).split("_")[0]) or str(x.get("fonte") or "")[1:]
            s0 = float(x["s0"])
            ocupados.setdefault(a, []).append((s0, s0 + (float(x["t1"]) - float(x["t0"])) * float(x.get("vel") or 1.0)))
        self.cenas = PF.candidatos(analises, ocupados=ocupados) if analises else []
        self.do_cliente = {n for a in (analises.values() if isinstance(analises, dict) else analises or []) for m in (a.get("visao") or {}).get("momentos") or []
                           if str(m.get("tipo")) == "produto" for n in PF._nomes_de_produto(m.get("desc"))}
        self.vistos = {c["apoio"].get("id") for b in d.get("blocos") or [] for c in b.get("cobertura") or [] if isinstance(c.get("apoio"), dict)}

    def do_material(self, x: dict) -> dict | None:
        """A gravação do cliente que mostra SÓ o produto dito, sem rosto falando. Peça sem nome («carnes») aceita a bancada de carnes, menos
        logo depois de a fala nomear uma: ali a imagem tem de ser a dela (o contrafilé etiquetado entrava em «coxão duro, que é uma carne…»)."""
        for c in sorted(self.cenas, key=lambda c: (c["tipo"] != "produto", -c["nota"], c["t0"] - c["t1"])):
            nomes = self.PF._nomes_de_produto(c["desc"])
            if c["t1"] - c["t0"] >= 1.4 and (nomes == x["nomes"] if x["nomes"] else x["conceito"] in ("carne", "carne_crua") and c["tipo"] == "produto" and (not x.get("peca") or nomes == x["peca"]) and
                                            self.PF._bate("carne", next((w for w in self.PF._raizes(c["desc"]) if w == "carne"), ""))):
                return c
        return None

    def de_fora(self, x: dict) -> dict | None:
        """Vídeo da coisa, vídeo do que mostra a mesma coisa, foto da coisa. O produto que o cliente mostra na gravação nunca vem de fora."""
        from motor.apoio_externo import prateleira, regras
        if x["nomes"] & self.do_cliente or x["momento"] in ("produto", "impacto", "emocao"):
            return None
        cat = prateleira.catalogo()["conceitos"]
        prods = _produtos(x["b"])
        # a cena da situação («botou na brasa») pode mostrar carne no filme de quem vende carne, longe do nome do produto: é o que o aprovado faz
        longe = prods and not any(regras.mesma_coisa(p, x["perto"]) for p in prods)
        for tipo, c in [("video", x["conceito"]), *(("video", c) for c in TAMBEM.get(x["conceito"], ())), ("imagem", x["conceito"])]:
            if c not in cat:
                continue
            q = {"busca": x["dito"] if c == x["conceito"] and prateleira.conceitos_de(x["dito"])[:1] == [c] else cat[c]["nome"], "busca_en": (cat[c].get("en") or [None])[0]}
            if regras.so_a_gravacao(f"{q['busca']} {q['busca_en']}", self.fora.pedido, prods):
                continue
            f = self.fora._na_prateleira({**q, "palavra": x["dito"] if c == x["conceito"] else cat[c]["nome"], "produtos": [] if longe else prods, "assunto": self.assunto, "da_vez": x.get("da_vez"),
                                          **({"situacao": True} if longe else {})}, self.vistos, tipo=tipo)
            if f:
                return {"apoio": f, **q}
        return None


def _oferecer(d: dict, edl: dict, imagens: _Imagens, catalogo: dict, recusadas: set) -> list[tuple[dict, dict, dict]]:
    """Uma passada: escolhe onde e o quê, e põe na `cobertura` dos blocos. -> [(bloco, item, a coisa dita)]."""
    from motor.apoio_externo import fonte as AF
    from motor.apoio_externo import prateleira, regras
    from motor.etapas.broll_frase import momentos_usados
    dur, xs = float(edl.get("duracao") or 0.0), _so_quem_fala(edl)
    # o aviso da piada, o efeito e o título são de quem fala: um respiro em volta deles também
    cheio = [(a - (0.3 if t == "efeito" else 0.0), b + (0.3 if t == "efeito" else 0.0), t) for a, b, t in xs]
    n = len(_imagens(xs))
    fim = max((float(v["t0"]) for v in edl.get("voz") or [] if v.get("fala") == (edl.get("voz") or [{}])[-1].get("fala")), default=dur)
    ditas = [x for x in _ditas(edl, d, catalogo, getattr(imagens.fora, "pedido", None)) if ABRE_S <= x["t"] < fim and (x["fala"], round(x["t"], 1)) not in recusadas]
    conceito_em = [(t, c) for t, c in _ja_mostrado(d, edl)]
    produto_em = _produto_mostrado(edl, catalogo)
    novos: list[tuple[dict, dict, dict]] = []
    teto = max(1, min(TETO_DE_ARQUIVOS, int(dur / TETO_A_CADA_S)))

    letras = [(float(m["de"]), regras.radicais(str((m.get("props") or {}).get("texto") or "").replace("|", " "))) for m in edl.get("motion") or []
              if str(m.get("id")).startswith("texto_")]

    def emenda(x: dict, vao: tuple[float, float]) -> bool:
        """A coisa dita logo depois de outra que já tem imagem («sal grosso ou chimichurri»): a imagem da primeira não pode seguir em cima dela."""
        antes = next((y for a, b, y in cheio if y in ("apoio", "material") and abs(b - vao[0]) < 0.06), None)
        return bool(antes) and -0.1 <= x["t"] - vao[0] < LISTA_S

    def cabe(x: dict, vao: tuple[float, float]) -> bool:
        if any(x["conceito"] == c and abs(x["t"] - t) < REPETE_S for t, c in conceito_em):
            return False
        if any((x["nomes"] or x["peca"]) & nomes and abs(x["t"] - t) < REPETE_S for t, nomes in produto_em):
            return False                                     # o diretor já mostra o produto ali, na gravação do cliente
        return (emenda(x, vao) or x["t"] - ENTRA_S >= vao[0] + (RESPIRO_S if vao[0] > 0 else 0)) and x["ate"] + 0.2 <= vao[1] and (vao[1] - x["t"] >= DURA_S - 0.2)

    def imagem_de(x: dict) -> dict | None:
        cena = imagens.do_material(x)
        achou = {"cena": cena} if cena else imagens.de_fora(x)
        if achou is None:
            ditas.remove(x)
        return achou

    while n + len(novos) < teto:
        pega = None
        falta = n + len(novos) < round(dur / BOM_A_CADA_S)
        # primeiro o que a tela deve: a segunda coisa da lista e a que está escrita em letra grande sem imagem nenhuma («SAL DE PARRILLA»)
        for x in list(ditas):
            vao = next(((a, b) for a, b in _vaos(cheio, dur) if a - 0.35 <= x["t"] < b), None)
            nome = regras.radicais(f"{x['dito']} {prateleira.catalogo()['conceitos'][x['conceito']]['nome']}")
            if vao and cabe(x, vao) and (emenda(x, vao) or any(abs(de - x["t"]) < 1.0 and regras.mesma_coisa(nome, r) for de, r in letras)):
                achou = imagem_de(x)
                if achou and (achou.get("apoio") or {}).get("tipo") != "imagem":
                    pega = (x, achou)
                    break
        for vao in () if pega else sorted(_vaos(cheio, dur), key=lambda ab: ab[0] - ab[1]):
            tam = vao[1] - vao[0]
            if tam <= VAZIO_MAX_S and not (falta and tam >= 2 * RESPIRO_S + 1.0):
                break
            opcoes = [x for x in ditas if vao[0] - 0.35 <= x["t"] < vao[1] and cabe(x, vao)]
            # a coisa no meio do vão parte ele melhor; o produto com nome vale mais que a ação; mais adiante, a preferência é do vídeo
            meio = lambda x: abs((x["t"] + 0.4 - vao[0]) / tam - 0.5)      # noqa: E731, B023
            for x in sorted(opcoes, key=lambda x: (meio(x) - (0.15 if x["nomes"] else 0.0))):
                achou = imagem_de(x)
                if achou is None:
                    continue
                if pega is None or (pega[1].get("apoio") or {}).get("tipo") == "imagem" and (achou.get("apoio") or {}).get("tipo") != "imagem":
                    pega = (x, achou)
                if (achou.get("apoio") or {}).get("tipo") != "imagem":
                    break
            if pega:
                break
        if pega is None:
            break
        x, achou = pega
        ms = momentos_usados(d)
        item = {"sobre": x["fala"], "na_palavra": x["na_palavra"], "dur": DURA_S, "efeito": "nenhum"}
        if "cena" in achou:
            c = achou["cena"]
            imagens.cenas.remove(c)
            item = {"m": next(f"M{k}.1" for k in range(800, 900) if f"M{k}.1" not in ms), **item, "cena": {k: c[k] for k in ("arquivo", "t0", "t1")} | {"desc": c["desc"][:140]}}
        else:
            imagens.vistos.add(achou["apoio"]["id"])
            item = {"m": AF.m_livre(ms), **item, **achou}
        x["b"].setdefault("cobertura", []).append(item)
        novos.append((x["b"], item, x))
        ditas.remove(x)
        conceito_em.append((x["t"], x["conceito"]))
        cheio.append((x["t"] - ENTRA_S, max(x["ate"] + 0.2, x["t"] - ENTRA_S + DURA_S), "apoio"))
    return novos


def _ja_mostrado(d: dict, edl: dict) -> list[tuple[float, str]]:
    """[(quando, conceito)] das imagens de fora que o filme já tem."""
    from motor.apoio_externo import prateleira
    return [(float(p["t0"]), c) for p in edl.get("planos") or [] if p.get("origem") == "apoio"
            for c in prateleira.conceitos_de((p.get("etiqueta") or {}).get("pt"))[:1]]


def _produto_mostrado(edl: dict, catalogo: dict | None) -> list[tuple[float, set]]:
    """[(quando, nomes)] dos produtos que as coberturas do próprio material já mostram no filme, pela leitura do momento."""
    from motor.etapas import produto_falado as PF
    from motor.etapas.qa import cobertura_sintonia as COB
    clipes, out = (catalogo or {}).get("clipes") or [], []
    cobre = COB.coberturas(edl.get("planos") or [], edl.get("voz") or [])
    for p in edl.get("planos") or []:
        base = str(p.get("fonte")).split("_")[0]
        c = next((c for c in clipes if c.get("id") == base or base == "S" + "".join(k for k in str(c.get("arquivo")) if k.isalnum())), None) if p["id"] in cobre else None
        m = next((m for m in (c or {}).get("momentos") or [] if float(m.get("t0") or 0) <= float(p["s0"]) + 0.1 < float(m.get("t1") or 0)), None)
        nomes = PF._nomes_de_produto(str(m.get("desc") or "")) if m else set()
        if nomes:
            out.append((float(p["t0"]), nomes))
    return out


def _entrou(item: dict, edl: dict) -> bool:
    from motor.apoio_externo import fonte as AF
    if item.get("apoio"):
        return any(p.get("fonte") == AF.fonte_id(item["apoio"]) for p in edl.get("planos") or [])
    c = item["cena"]
    return any(str(p.get("fonte")).split("_")[0] == "S" + "".join(k for k in str(c["arquivo"]) if k.isalnum()) and c["t0"] - 0.1 <= float(p["s0"]) <= c["t1"]
               for p in edl.get("planos") or [])


def completar(d: dict, edl: dict, encaixar, *, catalogo: dict | None, analises, fora) -> tuple[dict, list[dict]]:
    """Completa a cobertura do filme encaixado. `encaixar()` re-resolve `d` (sem IA, local) e devolve o EDL ou None. A imagem que o encaixe
    recusou (texto de outra coisa na tela, preço, fala curta) sai da direção e não é tentada de novo. Para quando o filme está na meta ou
    quando a fala não nomeia mais nada que se possa mostrar. Muda `d` no lugar; -> (edl, rastro no formato de broll_frase)."""
    from motor.apoio_externo import fonte as AF
    rastro: list[dict] = []
    recusadas: set = set()
    sujo = False
    for _ in range(PASSADAS):
        novos = _oferecer(d, edl, _Imagens(d, edl, catalogo or {}, analises, fora), catalogo or {}, recusadas)
        if not novos:
            break
        novo = encaixar()
        sujo = False
        for b, item, x in novos:
            if novo is not None and _entrou(item, novo):
                f = item.get("apoio") or {}
                rastro.append({"bloco": b.get("id"), "busca": item.get("busca") or x["dito"], "m": item["m"], "fonte": AF.fonte_id(f) if f else item["cena"]["arquivo"],
                               "t0": 0.0 if f else item["cena"]["t0"], "t1": f["dur"] if f else item["cena"]["t1"], "nota": f.get("nota"), "motivo": "",
                               "palavra": x["na_palavra"], "origem": f"{f['tipo']} da prateleira" if f else "material do cliente",
                               **({"apoio": {"id": f["id"], "provedor": f["provedor"], "licenca": f["licenca"], "pagina": f.get("pagina")}} if f else {})})
                continue
            b["cobertura"] = [c for c in b["cobertura"] if c is not item]
            recusadas.add((x["fala"], round(x["t"], 1)))
            sujo = True
        if novo is None:
            break
        edl = novo
    if sujo:
        edl = encaixar() or edl
    return edl, rastro
