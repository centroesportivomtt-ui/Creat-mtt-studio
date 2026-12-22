"""fatos: todo número de produto que aparece na tela (legenda ou cartão) tem fonte conferida (regra do dono, 21/11).
Lê o relatório que a montagem gravou em edl.qa.fatos (motor/etapas/fatos.py). Número sem fonte ou conferência que falhou
vira AVISO bem visível (não trava): o dono usa o editor sozinho e não tem como liberar uma trava sem o Claude (23/11). A
correção do número errado na tela continua automática.
O dono libera um número à mão em edl.qa.numeros_confirmados.

09/12 (portão de áudio, regra 6 do dono: "preço e moeda conferidos no áudio"): todo PREÇO escrito na tela (R$ 9,99, "10 reais")
é comparado com o que a fala diz perto dele, na transcrição do mix que a conferência já faz (a mesma da legenda_x_fala: nada
pago, nada novo). A fala diz outro valor = aviso "a tela diz R$ 9,99 e a fala diz R$ 10,00". Na legenda (que É a fala), preço
que ninguém disse também avisa; em cartão, preço que a fala não cita não é erro. Sem transcrição: "preço x fala não conferido",
sem mudar o resultado. O mesmo aviso aparece quando a verificação de fatos CORRIGIU o preço na tela: a fala continua errada.

22/12 (batida: «OFERTAS IMBATÍVEIS HOJE» no fecho, que ninguém disse; açougue: «CHÃ DE FORA · LOMBO», com a palavra em que os dois
ouvidos discordam): o fato escrito em PALAVRA também precisa de fonte. A régua é a de `etapas/texto_dito.py`, a mesma do resolvedor e
da montagem: texto de tela que afirma oferta, superlativo, «hoje», nome de produto ou usa palavra disputada, sem a fala ou o pedido
do dono dizerem, segura a entrega. O conserto é grátis e automático (`conserto_local`: o pedaço não dito sai do texto).
"""
import re
import unicodedata

ID, BLOQUEIA = "fatos", False
REGUA = "2026-12-22-preco-pela-palavra"       # entra na chave da conferência: relatório de antes desta régua é conferido de novo
JANELA_LEGENDA = 3.0          # s em volta da frase da legenda onde a fala do preço é procurada
JANELA_CARTAO = 4.0           # s em volta do cartão


def checar(c):
    r = _checar_fontes(c)
    try:
        p = precos_x_fala(c)
    except Exception as e:  # noqa: BLE001 - a régua nova nunca derruba a de fontes
        p = {"nota": f"preço x fala não conferido ({type(e).__name__})"}
    try:        # 22/12: texto de tela com afirmação não dita ou palavra disputada (para o defeito não voltar por outro caminho)
        t = textos_nao_ditos(c)
    except Exception as e:  # noqa: BLE001 - a régua nova nunca derruba as outras duas
        t = None
        r["detalhe"] = f"{r.get('detalhe', '')}; texto dito não conferido ({type(e).__name__})".lstrip("; ")
    if t and t.get("notas"):
        r["ok"] = False
        r["bloqueia"] = True
        r["valor"] = {**(r.get("valor") or {}), "texto_nao_dito": t}
        r["detalhe"] = (f"{r.get('detalhe', '')}; TEXTO DE TELA QUE NINGUÉM DISSE: " + " | ".join(t["notas"][:3])).lstrip("; ")
    if not p:
        return r
    if p.get("divergentes"):
        r["ok"] = False
        # 21/12 (batida de loja do Super Kal, filme 1: a legenda dizia «99 reais» num milho de R$ 2,99 e o filme foi entregue com
        # o aviso). O preço da LEGENDA diferente do falado segura a entrega, porque o conserto é sempre do editor, sozinho e de
        # graça (conserto_local.consertar_preco_legenda: junta o preço partido ou tira o número da legenda). O resto segue aviso:
        # o dono não tem como liberar uma trava sem ajuda (23/11)
        # 22/12 (mesmo filme, v10: a legenda mostrava «R$ 49,00» numa Coca-Cola de 49 centavos; a transcrição da direção escreveu
        # o valor errado e a conferência só avisava «não ouvi na fala»). Preço da legenda que NENHUMA escuta confirmou segura
        # igual: o conserto é o mesmo, grátis (o número sai da legenda)
        r["bloqueia"] = bool(p.get("legenda_diverge")) or bool(r.get("bloqueia") and (r.get("valor") or {}).get("texto_nao_dito"))
    r["valor"] = {**(r.get("valor") or {}), "precos_x_fala": p}
    if p.get("nota"):
        r["detalhe"] = f"{r.get('detalhe', '')}; {p['nota']}".lstrip("; ")
    return r


# ---------------- texto de tela x o que foi dito (22/12) ----------------
def textos_nao_ditos(c) -> dict | None:
    """O que a régua do texto dito (`etapas/texto_dito.py`) ainda tiraria deste EDL: {"notas", "de_fora", "disputadas"} ou None quando
    não há nada. As fontes: a fala do filme (EDL), o pedido e os ajustes do dono (contexto da etapa), o que o resolvedor guardou em
    `origem.texto_dito` e as palavras em disputa das análises ao lado do áudio (sem elas, as que o EDL guarda)."""
    from motor.etapas import texto_dito as TD
    ctx = c.contexto if isinstance(getattr(c, "contexto", None), dict) else {}
    dono = [TD.texto_do_dono(ctx.get("pedido")), str(ctx.get("nome_projeto") or "")]
    dono += [str(x.get("texto")) for x in ctx.get("pedidos") or [] if isinstance(x, dict) and x.get("texto")]
    disputadas = None
    if getattr(c, "fontes", None) is not None:
        try:
            disputadas = TD.disputadas_no_filme(c.edl, *TD.analises_ao_lado(c.fontes))
        except Exception:  # noqa: BLE001 - sem as análises valem as disputadas que o EDL guarda
            disputadas = None
    m = TD.medir(c.edl, " | ".join(x for x in dono if x), disputadas=disputadas)
    return m if m["notas"] else None


# ---------------- preço na tela x preço na fala ----------------
_UNIDADES = {"zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
             "nove": 9, "dez": 10, "onze": 11, "doze": 12, "treze": 13, "catorze": 14, "quatorze": 14, "quinze": 15, "dezesseis": 16,
             "dezasseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19}
_DEZENAS = {"vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60, "setenta": 70, "oitenta": 80, "noventa": 90}
_CENTENAS = {"cem": 100, "cento": 100, "duzentos": 200, "duzentas": 200, "trezentos": 300, "trezentas": 300, "quatrocentos": 400,
             "quatrocentas": 400, "quinhentos": 500, "quinhentas": 500, "seiscentos": 600, "seiscentas": 600, "setecentos": 700,
             "setecentas": 700, "oitocentos": 800, "oitocentas": 800, "novecentos": 900, "novecentas": 900}
_TOKEN = re.compile(r"r\$|\d+(?:[.,]\d+)*|[a-z]+")
# 09/12 (revisão): preço falado só conta com marca de dinheiro perto. Hora ("18:30", "8 e 30"), data ("10/12"), medida
# ("2,5 litros") e quantidade ("15 20 pessoas") davam "PREÇO DIFERENTE NA FALA" falso.
_DINHEIRO = ("reais", "real", "conto", "contos")
_CENTAVOS = ("centavos", "centavo")
_PISTA_PRECO = {"r$", "por", "custa", "custam", "custando", "apenas", "so", "sai", "saem", "saindo", "preco", "precinho", "valor",
                "paga", "pague", "pagar", "promocao", "oferta"}
_UNIDADE = {"l", "litro", "litros", "ml", "mililitros", "kg", "quilo", "quilos", "g", "gramas", "grama", "mg", "m", "metro", "metros",
            "cm", "km", "graus", "grau", "porcento", "h", "hora", "horas", "min", "minuto", "minutos", "segundos", "x", "vezes"}
_HORA_DATA = re.compile(r"\d{1,2}(?::|/|h)\d{1,2}(?:[:/]\d{2,4})?")
_FORMATO_VIRGULA = re.compile(r"\d{1,3}(?:\.\d{3})*,\d+|\d+,\d+")


def _sem_acento(t: str) -> str:
    t = unicodedata.normalize("NFKD", str(t).lower())
    return "".join(ch for ch in t if not unicodedata.combining(ch))


def _valor_digitos(tok: str) -> tuple[float, bool]:
    """'9,99' -> (9.99, True); '1.299,90' -> (1299.9, True); '1.299' -> (1299, False); '10' -> (10, False).
    O segundo campo diz "decimal de preço" (exatamente 2 casas): '2,5' -> (2.5, False). Formato inválido ('1,2,3') levanta
    ValueError, que quem chama trata como palavra comum (09/12: antes derrubava a conferência do filme inteiro)."""
    if "," in tok:
        if not _FORMATO_VIRGULA.fullmatch(tok):
            raise ValueError(f"número inválido: {tok!r}")
        inteiro, dec = tok.rsplit(",", 1)
        return float(inteiro.replace(".", "") + "." + dec), len(dec) == 2
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", tok):
        return float(tok.replace(".", "")), False
    if "." in tok:
        inteiro, dec = tok.rsplit(".", 1)
        if len(dec) == 2:                                   # "9.99" (transcritor em formato inglês)
            return float(tok), True
        return float(tok.replace(".", "")), False
    return float(tok), False


def _ordem(v: int) -> int:
    return 1000 if v >= 1000 else 100 if v >= 100 else 10 if v >= 20 else 1


def _numeros(toks: list[tuple[str, float]]) -> list[tuple[str, float, float, bool]]:
    """Junta palavras de número ("noventa e nove" -> 99, "mil e duzentos" -> 1200). Devolve (tipo, valor, t, decimal):
    tipo 'num' ou a palavra original. "nove e noventa" vira DOIS números (9 e 90): o "e" só soma ordem menor."""
    out: list = []
    i = 0
    while i < len(toks):
        w, t = toks[i]
        if w[0].isdigit():
            try:
                v, dec = _valor_digitos(w)
            except ValueError:                              # "1,2,3" (transcritor juntou): palavra comum, o resto segue conferido
                out.append((w, 0.0, t, False))
                i += 1
                continue
            out.append(("num", v, t, dec))
            i += 1
            continue
        if w in _UNIDADES or w in _DEZENAS or w in _CENTENAS or w == "mil":
            total, atual, menor, j = 0, 0, 10 ** 9, i
            while j < len(toks):
                x = toks[j][0]
                v = _UNIDADES.get(x, _DEZENAS.get(x, _CENTENAS.get(x)))
                if x == "mil":
                    total += max(1, atual) * 1000
                    atual, menor = 0, 1000
                    j += 1
                elif v is not None and _ordem(v) < menor:
                    atual += v
                    menor = _ordem(v)
                    j += 1
                else:
                    break
                if j < len(toks) and toks[j][0] == "e" and j + 1 < len(toks):
                    prox = toks[j + 1][0]
                    pv = _UNIDADES.get(prox, _DEZENAS.get(prox, _CENTENAS.get(prox)))
                    if pv is not None and _ordem(pv) < menor:
                        j += 1
                        continue
                    break
            out.append(("num", float(total + atual), t, False))
            i = j
            continue
        out.append((w, 0.0, t, False))
        i += 1
    return out


def _tokens(toks: list[tuple[str, float]]) -> list[tuple[str, float]]:
    """Palavras da fala em tokens; hora e data ("18:30", "10/12", "8h30") viram a palavra "hora" (nunca número de preço)."""
    out = []
    for w, t in toks:
        s = _sem_acento(w)
        if _HORA_DATA.search(s):
            out.append(("hora", t))
            continue
        for tok in _TOKEN.findall(s):
            if tok == "cento" and out and out[-1][0] == "por":     # "por cento" é uma palavra só (senão "cento" vira 100)
                out[-1] = ("porcento", out[-1][1])
            else:
                out.append((tok, t))
        if "%" in s:
            out.append(("porcento", t))
    return out


def precos_falados(toks: list[tuple[str, float]]) -> list[tuple[float, float]]:
    """(valor em reais, tempo) de cada preço na fala: "R$ 9,99", "9,99", "dez reais", "9 reais e 99 (centavos)",
    "por nove e noventa e nove", "um real", "dez conto". Dois números seguidos ("nove noventa e nove", "9 e 99") só contam com
    pista de preço logo antes (por, custa, só, apenas...) ou com "reais"/"centavos" logo depois: "às 8 e 30", "3 e 15",
    "15 20 pessoas" não são preço."""
    nums = _numeros(_tokens(toks))
    out = []
    i = 0
    while i < len(nums):
        tp, v, t, dec = nums[i]
        prox = nums[i + 1] if i + 1 < len(nums) else None
        antes = nums[i - 1][0] if i > 0 else ""
        pista = antes in _PISTA_PRECO
        if tp == "r$" and prox and prox[0] == "num":
            v2, dec2 = prox[1], prox[3]
            if not dec2 and i + 3 < len(nums) and nums[i + 2][0] == "e" and nums[i + 3][0] == "num" and nums[i + 3][1] < 100:
                out.append((v2 + nums[i + 3][1] / 100, t))      # "R$ 9 e 99"
                i += 4
                continue
            out.append((v2, t))
            i += 2
            continue
        if tp == "num":
            if prox and prox[0] in _DINHEIRO:
                cent = 0.0
                k = i + 2
                if k + 1 < len(nums) and nums[k][0] == "e" and nums[k + 1][0] == "num" and nums[k + 1][1] < 100:
                    cent = nums[k + 1][1] / 100
                    k += 2
                    if k < len(nums) and nums[k][0] in _CENTAVOS:
                        k += 1
                out.append((v + cent, t))
                i = k
                continue
            if dec and not (prox and prox[0] in _UNIDADE):                          # "9,99" solto (2 casas, sem unidade depois: "2,50 litros" não)
                out.append((v, t))
                i += 1
                continue
            if prox and prox[0] in _CENTAVOS and v < 100:
                out.append((v / 100, t))
                i += 2
                continue
            if prox and prox[0] == "num" and 10 <= prox[1] < 100 and not prox[3] and v < 1000:   # "por nove noventa e nove"
                depois = nums[i + 2][0] if i + 2 < len(nums) else ""
                if pista or depois in _DINHEIRO + _CENTAVOS:
                    out.append((v + prox[1] / 100, t))
                    i += 2
                    continue
            if (prox and prox[0] == "e" and i + 2 < len(nums) and nums[i + 2][0] == "num" and 10 <= nums[i + 2][1] < 100
                    and not nums[i + 2][3] and v < 10000):       # "por nove e noventa e nove", "9 e 99 reais"
                depois = nums[i + 3][0] if i + 3 < len(nums) else ""
                if depois not in ("mil", "por", "cento", "porcento") and (pista or depois in _DINHEIRO + _CENTAVOS):
                    out.append((v + nums[i + 2][1] / 100, t))
                    i += 3
                    continue
        i += 1
    return out


def preco_da_tela(trecho: str) -> float | None:
    s = _sem_acento(trecho).replace(" ", "")
    m = re.search(r"r\$(\d+(?:[.,]\d+)*)", s) or re.search(r"(\d+(?:[.,]\d+)*)reais", s)
    if not m:
        return None
    try:
        return _valor_digitos(m.group(1))[0]
    except ValueError:                                      # "R$ 1,2,3": não é preço legível; não derruba a conferência
        return None


def _palavras_brutas(tr: dict | None) -> list[tuple[str, float]]:
    """(palavra crua, início) da transcrição, sem as frases-fantasma; a vírgula do "9,99" fica (normalizar a apagaria)."""
    if not tr:
        return []
    try:
        from motor.provedores.transcricao_fw import eh_fantasma
    except Exception:  # noqa: BLE001
        eh_fantasma = lambda _t: False
    out = []
    for s in tr.get("segmentos") or []:
        if eh_fantasma(s.get("texto", "")):
            continue
        for w in s.get("palavras") or []:
            out.append((str(w[2]), float(w[0])))
    return out


def _seg(t: float) -> str:
    return f"{t:.1f} s".replace(".", ",")


def _real(v: float) -> str:
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def precos_x_fala(c) -> dict | None:
    """Confere cada preço da tela com a fala por perto. None = nenhum preço na tela."""
    from motor.etapas import fatos as F
    precos = []
    for a in F.alegacoes(c.edl):
        v = preco_da_tela(a["trecho"])
        if v is not None:
            precos.append({**a, "valor": v})
    if not precos:
        return None
    if not hasattr(c, "transcrever"):
        return {"nota": f"preço x fala não conferido ({len(precos)} preço(s) na tela, sem transcrição)", "precos": len(precos)}
    tr = c.transcrever("mix", c.mix if getattr(c, "mix", None) is not None else c.final)
    if not tr or tr.get("erro"):
        return {"nota": f"preço x fala não conferido ({len(precos)} preço(s) na tela, transcrição indisponível)", "precos": len(precos)}
    brutas = _palavras_brutas(tr)
    falados = precos_falados(brutas)
    soltos_mix = numeros_soltos(brutas)
    trocas = {str(t.get("para") or t.get("correto") or "") for t in ((c.edl.get("qa") or {}).get("fatos") or {}).get("trocas") or []}
    itens, divergentes, nao_ouvidos = [], [], []
    for p in precos:
        jan = JANELA_LEGENDA if p["onde"] == "legenda" else JANELA_CARTAO
        j0, j1 = p["de"] - jan, p["ate"] + jan
        if p["onde"] == "legenda":
            # 22/12 (batida de loja, filme 1 v11: «R$ 2,99» do caldo reprovado pelo «49 centavos» da Coca, dito 4 s antes na mesma
            # frase): na legenda o preço é procurado em volta da PALAVRA dele, não da frase inteira
            tw = tempo_do_preco_na_legenda(c.edl, p)
            if tw is not None:
                j0, j1 = tw[0] - JANELA_PALAVRA, tw[1] + JANELA_PALAVRA
        perto = [(v, t) for v, t in falados if j0 <= t <= j1]
        igual = [x for x in perto if abs(x[0] - p["valor"]) < 0.005]
        it = {"tela": p["trecho"], "onde": p["onde"], "t": round(p["de"], 2), "ate": round(p["ate"], 2), "fala": [_real(v) for v, _ in perto][:4]}
        soltos = [v for v, t in soltos_mix if j0 <= t <= j1]
        if not igual and p["onde"] == "legenda" and ouvido_confirma(c, p["valor"], j0, j1):
            igual = [(p["valor"], p["de"])]
            it["confirmado_na_fonte"] = True
        if not igual and p["onde"] == "legenda":
            # 22/12: a escuta do filme pronto (com a música por baixo) não confirmou. Antes de reprovar ou de avisar, ouve o
            # trecho na GRAVAÇÃO (sem música, só a janela da frase): quem confirma fica; quem ouve outro valor reprova
            ouvido = ouvir_na_fonte(c, p["de"], p["ate"])
            if ouvido is not None:
                fonte = [v for v, t in ouvido[0] if j0 <= t <= j1]
                soltos += [v for v, t in ouvido[1] if j0 <= t <= j1]
                it["fonte"] = [_real(v) for v in fonte][:4]
                # (revisão) o valor de OUTRO preço da mesma legenda não desmente este (dois preços na mesma frase)
                # (só os da MESMA frase: um «R$ 0,49» noutro ponto do filme não absolve o «R$ 49,00» daqui)
                da_frase = [x["valor"] for x in precos if x["onde"] == "legenda" and x is not p
                            and x["de"] < p["ate"] + 0.01 and x["ate"] > p["de"] - 0.01]
                outros = [v for v in fonte if not any(abs(v - o) < 0.005 for o in da_frase)]
                if any(abs(v - p["valor"]) < 0.005 for v in fonte):
                    igual = [(p["valor"], p["de"])]
                    it["confirmado_na_fonte"] = True
                elif outros:
                    perto = [(v, p["de"]) for v in outros]
                    it["fala"] = [_real(v) for v in outros][:4]
        if igual:
            it["status"] = "igual"
        elif perto:
            it["status"] = "diferente"
            divergentes.append(it)
        else:
            it["status"] = "nao_ouvido"
            if p["onde"] == "legenda":
                # (revisão) a régua de preço falado é conservadora de propósito («leva por 10», «dois e noventa e nove» sem
                # «reais» não contam). Se a escuta ouviu os números do valor, o preço não foi desmentido: fica só o aviso
                it["numeros_ouvidos"] = numeros_batem(p["valor"], soltos)
                nao_ouvidos.append(it)
        if any(p["trecho"] in x for x in trocas if x):
            it["corrigido_na_tela"] = True
        itens.append(it)
    partes = []
    if divergentes:
        partes.append("PREÇO DIFERENTE NA FALA: " + "; ".join(
            f"a tela diz {d['tela']} e a fala diz {d['fala'][0]} ({_seg(d['t'])})" + (" (a tela foi corrigida; a fala continua com o outro valor)" if d.get("corrigido_na_tela") else "")
            for d in divergentes[:3]))
    if nao_ouvidos:
        partes.append("preço da legenda que não ouvi na fala: " + ", ".join(f"{n['tela']} ({_seg(n['t'])})" for n in nao_ouvidos[:3]))
    if not partes:
        partes.append(f"{len(precos)} preço(s) da tela conferido(s) com a fala")
    return {"itens": itens, "divergentes": len(divergentes) + len(nao_ouvidos), "nota": "; ".join(partes),
            # (revisão) o preço que a verificação de fatos CORRIGIU na tela fica: a legenda mostra o valor certo e a fala o errado
            "legenda_diverge": [d for d in divergentes + [n for n in nao_ouvidos if not n.get("numeros_ouvidos")]
                                if d["onde"] == "legenda" and not d.get("corrigido_na_tela")]}


def ouvido_confirma(c, valor: float, j0: float, j1: float) -> bool:
    """22/12: o segundo ouvido (o Gemini na gravação; número só com duas escutas iguais) já disse este valor neste ponto do filme. Vale mais
    que o transcritor leve da conferência, que ouve «R 49 00» onde a pessoa diz «49 centavos»."""
    fontes = getattr(c, "fontes", None)
    if fontes is None:
        return False
    try:
        from motor.etapas import legenda_ouvido as LO, ouvido_cerebro as OC
        from motor.etapas.qa import legenda_palavras as LP
        ouv = LO.ouvidos(c.edl, fontes)
        if not ouv:
            return False
        pp = LP.palavras_das_fontes(c.edl, fontes)
        for v in c.edl.get("voz") or []:
            if v.get("fonte") not in ouv:
                continue
            vel, s0, s1, t0 = float(v.get("vel", 1.0) or 1.0), float(v["s0"]), float(v["s1"]), float(v["t0"])
            ws = [w for w in pp.get(v["fonte"]) or [] if s0 - 0.05 <= (float(w[0]) + float(w[1])) / 2 <= s1 + 0.05
                  and j0 <= t0 + ((float(w[0]) + float(w[1])) / 2 - s0) / vel <= j1]
            if any(abs(x - valor) < 0.005 for x in OC.valores(" ".join(str(w[2]) for w in ws))):
                return True
    except Exception:  # noqa: BLE001 - sem o segundo ouvido vale a escuta da conferência
        return False
    return False


def numeros_soltos(toks: list[tuple[str, float]]) -> list[tuple[float, float]]:
    """(valor, tempo) de todo número dito (em dígitos ou por extenso), seja preço ou não."""
    return [(float(v), t) for tp, v, t, _dec in _numeros(_tokens(toks)) if tp == "num"]


def numeros_batem(valor: float, soltos: list[float]) -> bool:
    """Os números ouvidos dão o valor da tela? «R$ 10,00» com «10»; «R$ 2,99» com «2» e «99» (ou «2,99»); «R$ 0,49» com «49»."""
    inteiro, cent = int(valor + 1e-9), int(round((valor - int(valor + 1e-9)) * 100))
    tem = lambda x: any(abs(v - x) < 0.005 for v in soltos)   # noqa: E731
    if tem(valor):
        return True
    if inteiro == 0:
        return cent > 0 and tem(cent)
    return tem(inteiro) and (cent == 0 or tem(cent))


FOLGA_FONTE_ANTES = 1.5        # s da gravação antes da peça de voz (o nome do produto e o «por apenas» vêm antes do número)
FOLGA_FONTE_DEPOIS = 0.8       # s depois («reais», «centavos»)


JANELA_PALAVRA = 2.5           # s em volta da PALAVRA do preço na legenda onde a fala dele é procurada


def tempo_do_preco_na_legenda(edl: dict, p: dict) -> tuple[float, float] | None:
    """(início, fim) no filme das palavras da legenda que mostram o preço `p` (a alegação traz só a janela da frase). None quando
    não dá para achar a palavra: vale a frase inteira."""
    pal = [w for w in ((edl or {}).get("legendas") or {}).get("palavras") or []
           if isinstance(w, (list, tuple)) and len(w) >= 3 and p["de"] - 0.05 <= float(w[0]) <= p["ate"] + 0.05]
    nu = lambda x: str(x).strip().strip(".,;:!?…\"'«»()").lower()   # noqa: E731
    alvo = [nu(x) for x in str(p.get("trecho") or "").split() if nu(x)]
    for i in range(len(pal) - len(alvo) + 1) if alvo else []:
        if [nu(w[2]) for w in pal[i:i + len(alvo)]] == alvo:
            return float(pal[i][0]), float(pal[i + len(alvo) - 1][1])
    junto = " ".join(alvo)
    for w in pal:
        if nu(w[2]) in (junto, "".join(alvo)) or (preco_da_tela(str(w[2])) is not None and abs(preco_da_tela(str(w[2])) - p["valor"]) < 0.005):
            return float(w[0]), float(w[1])
    return None


VIZINHA_NA_FONTE = 3.0         # s: peças da mesma gravação a até isto uma da outra são a mesma frase (uma janela só)
JANELA_FONTE_MAX = 30.0        # s: teto de cada janela ouvida (a escuta é por preço; nunca minutos de gravação)


def janelas_na_fonte(voz: list, de: float, ate: float) -> list[tuple[str, float, float]]:
    """Função pura: (fonte, a, b) das janelas da GRAVAÇÃO a ouvir para a frase que toca entre `de` e `ate` do filme. Peças
    vizinhas na gravação viram uma janela; peças distantes (corte de pulo) ficam cada uma na sua, e nenhuma passa do teto."""
    pecas = []
    for v in voz or []:
        if not (isinstance(v, dict) and v.get("fonte") and float(v.get("t0", 0)) < ate + 0.2 and float(v.get("t1", 0)) > de - 0.2):
            continue
        # (revisão) só o pedaço da peça que toca a frase: numa peça de 60 s o preço do fim ficava fora dos primeiros 30 s
        t0, t1, s0, s1 = float(v.get("t0", 0)), float(v.get("t1", 0)), float(v["s0"]), float(v["s1"])
        esc = (s1 - s0) / (t1 - t0) if t1 - t0 > 1e-6 else 1.0
        pecas.append((str(v["fonte"]), s0 + (max(de, t0) - t0) * esc, s0 + (min(ate, t1) - t0) * esc))
    pecas.sort()
    grupos: list[list] = []
    for fid, s0, s1 in pecas:
        g = grupos[-1] if grupos else None
        if g and g[0] == fid and s0 - g[2] <= VIZINHA_NA_FONTE and max(s1, g[2]) - g[1] <= JANELA_FONTE_MAX:
            g[2] = max(g[2], s1)
        else:
            grupos.append([fid, s0, s1])
    return [(fid, max(0.0, a - FOLGA_FONTE_ANTES), min(b, a + JANELA_FONTE_MAX) + FOLGA_FONTE_DEPOIS) for fid, a, b in grupos]


def _tempo_no_filme(voz: list, fid: str, s: float) -> float:
    """O segundo `s` da gravação `fid` no tempo do filme, pela peça de voz mais próxima dele."""
    pecas = [v for v in voz or [] if isinstance(v, dict) and str(v.get("fonte")) == fid]
    if not pecas:
        return s
    v = min(pecas, key=lambda x: 0.0 if float(x["s0"]) <= s <= float(x["s1"]) else min(abs(s - float(x["s0"])), abs(s - float(x["s1"]))))
    t0, t1, s0, s1 = float(v.get("t0", 0)), float(v.get("t1", 0)), float(v["s0"]), float(v["s1"])
    esc = (s1 - s0) / (t1 - t0) if t1 - t0 > 1e-6 else 1.0
    return t0 + (s - s0) / (esc or 1.0)


def ouvir_na_fonte(c, de: float, ate: float) -> tuple[list[tuple[float, float]], list[tuple[float, float]]] | None:
    """(preços, números soltos), cada um com o TEMPO NO FILME, que a conferência ouve na GRAVAÇÃO (não no filme pronto), nas peças
    de voz que tocam entre `de` e `ate` do filme. None = não deu para ouvir (sem as fontes, sem transcritor ou sem peça de voz ali)."""
    if not hasattr(c, "transcrever_janela"):
        return None
    voz = (getattr(c, "edl", None) or {}).get("voz") or []
    precos: list[tuple[float, float]] = []
    soltos: list[tuple[float, float]] = []
    ouviu = False
    for fid, a, b in janelas_na_fonte(voz, de, ate):
        try:
            tr = c.transcrever_janela(fid, a, b)
        except Exception:  # noqa: BLE001 - a segunda escuta é reforço: sem ela vale a primeira
            tr = None
        if not tr or tr.get("erro"):
            continue
        ouviu = True
        brutas = _palavras_brutas(tr)
        precos += [(x, _tempo_no_filme(voz, fid, a + t)) for x, t in precos_falados(brutas)]
        soltos += [(x, _tempo_no_filme(voz, fid, a + t)) for x, t in numeros_soltos(brutas)]
    return (precos, soltos) if ouviu else None


def _checar_fontes(c):
    from motor.etapas import fatos as F
    qa = c.edl.get("qa") or {}
    rel = qa.get("fatos")
    def chave(x):                                  # "275ml", "275 ml" e "275 ML" são o mesmo trecho
        return "".join(str(x or "").lower().split())
    liberados = {chave(x) for x in qa.get("numeros_confirmados") or []}
    if not rel:
        alegs = F.alegacoes(c.edl)
        if not alegs:
            return {"ok": True, "detalhe": "nenhum número de produto na tela"}
        return {"ok": False, "bloqueia": False, "valor": {"alegacoes": [a["trecho"] for a in alegs][:10]},
                "detalhe": f"{len(alegs)} número(s) na tela sem conferência (versão montada antes da verificação de fatos)"}
    estado = rel.get("estado")
    if estado in ("sem_numeros", "desligado"):
        return {"ok": True, "detalhe": "nenhum número de produto na tela" if estado == "sem_numeros" else "verificação de fatos desligada (EDITOR_FATOS=0)"}
    if estado == "nao_conferido":
        return {"ok": False, "bloqueia": False, "detalhe": f"NÃO CONFERIDO: {rel.get('motivo')}",
                "valor": {"alegacoes": [a["trecho"] for a in rel.get("alegacoes") or []][:10]}}
    if estado == "falhou":
        presos = [a["trecho"] for a in rel.get("alegacoes") or [] if chave(a["trecho"]) not in liberados]
        if not presos:
            return {"ok": True, "detalhe": "conferência falhou, mas o dono confirmou à mão todos os números"}
        return {"ok": False, "bloqueia": False, "valor": {"sem_fonte": presos[:10]},
                "detalhe": f"CONFIRA ANTES DE POSTAR: número na tela sem fonte ({', '.join(presos[:6])}): {rel.get('motivo')}"}
    itens = rel.get("itens") or []
    sem = [it for it in itens if it.get("status") == "sem_fonte" and chave(it.get("dito")) not in liberados]
    corr = [it for it in itens if it.get("status") == "corrigido"]
    val = {"conferidos": len(itens), "corrigidos": [{"dito": it.get("dito"), "correto": it.get("correto"), "fonte": it.get("fonte_url")} for it in corr],
           "sem_fonte": [it.get("dito") for it in sem], "trocas": rel.get("trocas") or [], "conferido_em": rel.get("conferido_em"),
           "custo_usd": (rel.get("uso") or {}).get("custo_usd")}
    partes = [f"{len(itens)} número(s) conferido(s) em {rel.get('conferido_em')}"]
    if corr:
        partes.append("corrigido na tela: " + "; ".join(f"{it.get('dito')} → {it.get('correto')} ({it.get('fonte_tipo')})" for it in corr[:4]))
    if sem:
        partes.append("CONFIRA ANTES DE POSTAR, sem fonte: " + ", ".join(str(it.get("dito")) for it in sem[:6]))
    return {"ok": not sem, "bloqueia": False, "valor": val, "detalhe": "; ".join(partes)}
