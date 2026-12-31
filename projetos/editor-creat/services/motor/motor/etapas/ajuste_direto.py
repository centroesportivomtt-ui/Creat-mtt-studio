"""Ajuste direto (09/12, dono: "corrigir demora e não sei se mexe só no que pedi").

Pedido simples de ajuste ("tira essa fala", "música mais baixa", "corrige a palavra X") é aplicado direto na direção da
versão anterior, sem chamar o diretor, e segue para resolvedor -> montagem -> conferência como sempre. Duas partes:

1. Leitor do pedido: um Gemini barato (uma chamada curta, teto de 40 s, uma só troca de modelo) recebe SÓ texto (o pedido,
   a direção anterior resumida com as falas nos tempos da versão e, se houver, o instante do player) e devolve JSON estrito
   {"direto", "confianca", "ops", "porque"} com operações de uma lista fechada (OPERACOES).
2. Aplicador determinístico: aplica cada operação numa cópia da direção anterior (as de música vão no EDL, em
   `origem.ajustes`, e são herdadas pelas versões seguintes), valida no schema, resolve e confere o resultado: o que não foi
   pedido continua igual (mesmas falas, mesma ordem) e a duração fica na faixa do projeto.

Regra de ouro: na dúvida, vai para o diretor (NaoDireto). O pedido nunca se perde: quem chama segue o caminho de antes.
"""
from __future__ import annotations

import copy
import json
import os
import re
import time
import urllib.error
import urllib.request

LIMIAR = 0.8                 # confiança mínima do leitor (ver docstring de decidir)
TEMPO_MAX_S = 40             # a leitura inteira (as duas tentativas somadas)
TEMPO_1A_S = 25              # a 1a tentativa não come o tempo da troca de modelo
MODELOS = ("gemini-3.8-flash", "gemini-4-hydrogen")   # os mais baratos que a conta alcança (gemini_vertex, 03/12); 1 troca só
MAX_SAIDA = 8000             # 21/12: o raciocínio do flash conta neste teto (4000 estourava)
MAX_OPS = 4
MAX_REMOCOES = 3
PASSO_VEL = 0.05
VEL_MIN, VEL_MAX = 1.0, 1.25           # direcao.schema.json (vel_fala)
VEL_PADRAO = 1.1                       # o resolvedor usa 1,1 quando a direção não diz
DB_PASSO = 3                           # "mais baixa" sem número
DB_MAX_OP = 6                          # um pedido mexe no máximo 6 dB
TRILHA_DB_MIN, TRILHA_DB_MAX = -12.0, 6.0   # acumulado em relação ao nível do modelo de vídeo
DUR_MUDA_MAX_S, DUR_MUDA_MAX_FRAC = 6.0, 0.25
FAIXA_ALVO = (0.6, 1.15)
TEXTO_DIRETOR = "Esse ajuste precisa do diretor."
CRITICA = "ajuste direto, sem nova direção nem crítica"

FALA_ID = {"type": "string", "pattern": r"^F[0-9]{2,3}\.[0-9]+$"}
BLOCO_ID = {"type": "string", "pattern": r"^B[0-9]{1,2}$"}
MOM_ID = {"type": "string", "pattern": r"^M[0-9]{2,3}\.[0-9]+$"}


def _op(nome: str, props: dict, req: list) -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["op", *req],
            "properties": {"op": {"const": nome}, **props}}


OPERACOES = {
    "remover_fala": _op("remover_fala", {"fala": FALA_ID, "bloco": BLOCO_ID}, ["fala"]),
    "trilha_volume": _op("trilha_volume", {"db": {"type": "integer", "minimum": -DB_MAX_OP, "maximum": DB_MAX_OP, "not": {"const": 0}}}, ["db"]),
    "tirar_trilha": _op("tirar_trilha", {}, []),
    "vel_fala": _op("vel_fala", {"passos": {"type": "integer", "minimum": -3, "maximum": 3, "not": {"const": 0}}}, ["passos"]),
    "corrigir_palavra": _op("corrigir_palavra", {"fala": FALA_ID, "de": {"type": "string", "minLength": 1, "maxLength": 60},
                                                 "para": {"type": "string", "minLength": 1, "maxLength": 60}}, ["fala", "de", "para"]),
    "gancho_texto": _op("gancho_texto", {"linhas": {"type": "array", "minItems": 1, "maxItems": 4,
                                                    "items": {"type": "string", "minLength": 1, "maxLength": 40}}}, ["linhas"]),
    "fecho_cta": _op("fecho_cta", {"cta": {"type": "string", "minLength": 1, "maxLength": 40}}, ["cta"]),
    "tirar_transicao": _op("tirar_transicao", {"bloco": BLOCO_ID}, ["bloco"]),
    "tirar_som": _op("tirar_som", {"bloco": BLOCO_ID, "som": {"type": "string", "minLength": 2, "maxLength": 60}}, ["bloco", "som"]),
    "tirar_zoom": _op("tirar_zoom", {"bloco": BLOCO_ID, "m": MOM_ID}, ["bloco"]),
}
LEITURA = {"type": "object", "required": ["direto", "confianca", "ops", "porque"],
           "properties": {"direto": {"type": "boolean"}, "confianca": {"type": "number", "minimum": 0, "maximum": 1},
                          "ops": {"type": "array", "maxItems": 8, "items": {"oneOf": list(OPERACOES.values())}},
                          "porque": {"type": "string", "maxLength": 400}}}

INSTRUCOES = """Você lê um pedido de ajuste que o dono de um estúdio de vídeo fez numa versão pronta e decide se ele é SIMPLES:
uma mudança pontual que se aplica na direção do filme sem refazer nada. Responda APENAS um objeto JSON:
{"direto": true|false, "confianca": 0.0 a 1.0, "ops": [...], "porque": "uma frase curta"}

OPERAÇÕES (lista fechada; qualquer outra coisa = "direto": false):
- {"op":"remover_fala","fala":"F03.2","bloco":"B2"}: tirar uma fala inteira da lista. Ache a fala pelo INSTANTE DO PLAYER quando
  ele disser "aqui", "esse trecho", "isso", "essa parte"; pela citação do que é dito; ou por "a última fala", "a primeira fala",
  "o começo" quando não houver dúvida. No máximo 3 por pedido.
- {"op":"trilha_volume","db":-3}: música mais baixa (negativo) ou mais alta (positivo). Sem número dito, 3; "bem mais", 6.
- {"op":"tirar_trilha"}: só quando ele pedir com todas as letras para tirar a música.
- {"op":"vel_fala","passos":1}: fala mais rápida (positivo) ou mais devagar (negativo); cada passo é 0,05x.
- {"op":"corrigir_palavra","fala":"F01.1","de":"creit","para":"creat"}: palavra errada na legenda. "de" exatamente como está
  na transcrição daquela fala; "para" com as palavras que ele disse (se ele não disse a palavra certa, "direto": false).
- {"op":"gancho_texto","linhas":["NÃO É SÓ","GRAVAR"]}: trocar o texto do gancho pelo texto que ele DITOU (copie as palavras
  dele; até 4 linhas de até 40 caracteres).
- {"op":"fecho_cta","cta":"..."}: trocar o convite do fim pelo texto que ele ditou (até 40 caracteres).
- {"op":"tirar_transicao","bloco":"B2"}: tirar a transição que fecha esse bloco (vira corte seco).
- {"op":"tirar_som","bloco":"B2","som":"<descrição exata da lista>"}: tirar um som real listado nesse bloco.
- {"op":"tirar_zoom","bloco":"B2","m":"M01.1"}: tirar o zoom de uma imagem de cobertura com efeito punch ou atras; sem "m",
  tira o push-in lento das falas do bloco (só quando o bloco tem push).

REGRAS
- "direto": false quando o pedido pede gosto ou criação ("mais dinâmico", "mais emoção", "muda o começo", "melhora", "corta
  pela metade"), troca de música, mais de uma intenção criativa, algo fora da lista, um alvo que você não acha na direção, ou
  qualquer dúvida. Na dúvida, false: o diretor resolve.
- Use só ids que aparecem na DIREÇÃO ATUAL. Nunca invente texto: gancho e convite só com as palavras que ele ditou.
- "confianca": quanto você tem certeza de que as ops fazem EXATAMENTE o que ele pediu e nada além disso."""


class NaoDireto(Exception):
    """O ajuste vai para o diretor. `usos` = chamadas pagas feitas antes de desistir (entram no livro e no uso da versão)."""

    def __init__(self, motivo: str, usos: list | None = None):
        super().__init__(motivo)
        self.motivo = motivo
        self.usos = list(usos or [])


class FalhaLeitor(RuntimeError):
    def __init__(self, msg: str, uso_pago: dict | None = None):
        super().__init__(msg)
        self.uso_pago = uso_pago


# ---------------- quando vale ----------------
def aplicavel(cfg, cerebro_nome: str | None) -> tuple[bool, str]:
    """(vale, porquê). Desligado pela chave, sem credencial do Gemini ou com cérebro sessão/Claude: o caminho de hoje."""
    if not getattr(cfg, "ajuste_direto", True):
        return False, "ajuste direto desligado (EDITOR_AJUSTE_DIRETO=0)"
    if not os.environ.get("EDITOR_VERTEX_KEY", "").strip():
        return False, "sem EDITOR_VERTEX_KEY"
    if cerebro_nome in ("sessao", "anthropic"):
        return False, f"cérebro {cerebro_nome}: o ajuste passa pelo diretor"
    return True, ""


_ASPAS = re.compile(r"«[^»]*»|\"[^\"]*\"|“[^”]*”|'[^']*'")
VAGO = re.compile(r"din[aâ]mic|criativ|emo[cç][aãõ]|emocion|\brefa[zç]|recome[cç]|\bmud\w*\s+tudo|"
                  r"\bmud\w*\s+(?:o|a)\s+(?:come[cç]o|in[ií]cio|final|fim|hist[oó]ria|filme|v[ií]deo|ordem)\b|"
                  r"mais\s+(?:viv|fort|bonit|intens|impact|engra[cç]|alegr|profission|chamativ|interessant|curt|long|enxut)|"
                  r"\bmelhor[ae]|\britmo|\benergia|\bvibe|\bestilo|\bclima\b|outra\s+m[uú]sica|troc\w*\s+(?:a|de)\s+m[uú]sica|"
                  r"m[uú]sica\s+(?:nova|diferente)|\bcinema\b|\bultra\b|pela\s+metade")
TIRAR_TRILHA = re.compile(r"\b(?:tir[ae]\w*|remov\w*|cort[ae]\w*|sem|n[aã]o\s+quero|deslig\w*)\b[^.;!?]{0,25}?\b(?:m[uú]sica|trilha)\b")


def vago(pedido: str) -> bool:
    """Pedido de gosto ou de criação (o diretor resolve). O texto entre aspas não conta (é o que o dono ditou)."""
    return bool(VAGO.search(_ASPAS.sub(" ", str(pedido or "").lower())))


# ---------------- o que o leitor recebe ----------------
def _mmss(t) -> str:
    """m:ss como o player mostra (segundo inteiro, para baixo)."""
    t = max(0, int(float(t or 0)))
    return f"{t // 60}:{t % 60:02d}"


def _falas_do_edl(edl: dict) -> dict:
    """(bloco, fala) -> {t0, t1, texto} na linha do tempo da versão (a fala pode ter várias peças)."""
    out: dict = {}
    for v in (edl or {}).get("voz") or []:
        k = (v.get("bloco"), v.get("fala"))
        if not k[1]:
            continue
        e = out.setdefault(k, {"t0": float(v["t0"]), "t1": float(v["t1"]), "textos": []})
        e["t0"], e["t1"] = min(e["t0"], float(v["t0"])), max(e["t1"], float(v["t1"]))
        if v.get("texto"):
            e["textos"].append(str(v["texto"]))
    for e in out.values():
        e["texto"] = " ".join(e.pop("textos"))
    return out


def _momentos(catalogo: dict) -> dict:
    return {m["id"]: (c, m) for c in (catalogo or {}).get("clipes") or [] for m in c.get("momentos") or []}


def _falas_cat(catalogo: dict) -> dict:
    return {f["id"]: f for c in (catalogo or {}).get("clipes") or [] for f in c.get("falas") or []}


def _ajustes(edl: dict | None) -> dict:
    a = ((edl or {}).get("origem") or {}).get("ajustes")
    return dict(a) if isinstance(a, dict) else {}


def instante(direcao: dict, edl: dict, catalogo: dict, t: float) -> dict:
    """O que está no instante `t` (segundos no filme DESTA versão, pelo EDL dela): fala, bloco, imagem e transição perto."""
    t = float(t)
    voz = [v for v in edl.get("voz") or [] if v.get("fala")]
    sob = [v for v in voz if float(v["t0"]) - 0.05 <= t <= float(v["t1"]) + 0.05]
    perto = False
    if not sob and voz:
        v = min(voz, key=lambda v: min(abs(t - float(v["t0"])), abs(t - float(v["t1"]))))
        if min(abs(t - float(v["t0"])), abs(t - float(v["t1"]))) <= 1.0:
            sob, perto = [v], True
    out: dict = {"t": round(t, 2)}
    if sob:
        out.update(fala=sob[0]["fala"], bloco=sob[0].get("bloco"), perto=perto)
    pl = next((p for p in edl.get("planos") or [] if float(p["t0"]) <= t < float(p["t1"])), None)
    if pl is not None:
        out["bloco_imagem"] = pl.get("bloco")
        bl = next((b for b in direcao.get("blocos") or [] if b.get("id") == pl.get("bloco")), None)
        moms = _momentos(catalogo)
        for cb in (bl or {}).get("cobertura") or []:
            c_m = moms.get(cb.get("m"))
            if c_m and c_m[0]["id"] == pl.get("fonte") and float(c_m[1]["t0"]) - 0.3 <= float(pl["s0"]) <= float(c_m[1]["t1"]):
                out["cobertura"] = {"m": cb["m"], "efeito": cb.get("efeito", "nenhum")}
                break
    saidas = {b["id"]: b for b in direcao.get("blocos") or []}
    trans = [(abs(float(b["t1"]) - t), b["id"]) for b in edl.get("blocos") or []
             if b.get("id") in saidas and (saidas[b["id"]].get("saida") not in (None, "corte_batida") or saidas[b["id"]].get("pixelado"))]
    if trans and min(trans)[0] <= 1.5:
        out["transicao_do_bloco"] = min(trans)[1]
    # as palavras da legenda em volta do ponto: a montagem junta falas vizinhas numa peça só (a peça leva o id da primeira),
    # e são as palavras que dizem ao leitor qual das falas o dono apontou
    pal = [str(w[2]) for w in (edl.get("legendas") or {}).get("palavras") or [] if t - 1.5 <= float(w[0]) <= t + 1.5]
    if pal:
        out["palavras"] = " ".join(pal)[:160]
    return out


def resumir(direcao: dict, edl: dict, catalogo: dict, t: float | None = None, versao: str | None = None) -> str:
    """A direção anterior em texto curto para o leitor: só texto, tempos na linha do tempo da versão."""
    d, edl = direcao or {}, edl or {}
    falas_edl, falas_cat = _falas_do_edl(edl), _falas_cat(catalogo)
    tempos_bloco = {b.get("id"): b for b in edl.get("blocos") or []}
    aj = _ajustes(edl)
    tr = edl.get("trilha") or {}
    est = d.get("estilo") or "padrao"
    linhas = [f"DIREÇÃO ATUAL{' (' + versao + ')' if versao else ''}: {float(edl.get('duracao') or 0):.0f} s; "
              f"velocidade da fala {float(d.get('vel_fala') or VEL_PADRAO):.2f}x (aplicada {float(edl.get('vel_fala') or 0):.2f}x); legenda {est}"]
    g = (d.get("gancho") or {}).get("texto_tela") or []
    linhas.append("GANCHO (texto na tela): " + (" / ".join(f"«{x}»" for x in g) if g else "sem texto"))
    fe = d.get("fecho") or {}
    linhas.append(f"FECHO (convite do fim): «{fe.get('cta', '')}»" + (f"; arroba {fe['arroba']}" if fe.get("arroba") else ""))
    dt = d.get("trilha") or {}
    if aj.get("sem_trilha") or not tr.get("chave"):
        linhas.append("TRILHA: sem música")
    else:
        linhas.append(f"TRILHA: {dt.get('id') or 'escolhida pelo editor'} (clima {dt.get('clima', '')}); volume "
                      f"{float(aj.get('trilha_db') or 0):+.0f} dB em relação ao padrão")
    linhas.append("BLOCOS (na ordem do filme; tempos na linha do tempo desta versão):")
    for b in d.get("blocos") or []:
        tb = tempos_bloco.get(b.get("id")) or {}
        faixa = f" {_mmss(tb['t0'])}-{_mmss(tb['t1'])}" if tb else ""
        saida = "pixelado" if b.get("pixelado") else b.get("saida")
        trans = "corte seco" if saida in (None, "corte_batida") else f"transição {saida}" + (f" em {_mmss(tb['t1'])}" if tb else "")
        extra = f"; push {b['push']}" if b.get("push") else ""
        linhas.append(f"{b.get('id')} {b.get('funcao')}{faixa}; sai com {trans}{extra}")
        anterior = None
        for fd in b.get("falas") or []:
            e = falas_edl.get((b.get("id"), fd.get("id")))
            bruto = (falas_cat.get(fd.get("id")) or {}).get("texto") or ""
            onde = (f" {_mmss(e['t0'])}-{_mmss(e['t1'])}" if e else
                    f" (no filme, colada na fala {anterior})" if anterior else " (sem tempo no filme)")
            anterior = fd.get("id") if e or anterior else None
            mostra = (e or {}).get("texto") or bruto
            linhas.append(f"  fala {fd.get('id')}{onde}: «{mostra[:220]}»" + (f" (transcrição: «{bruto[:220]}»)" if bruto and mostra != bruto else ""))
        for cb in b.get("cobertura") or []:
            ef = cb.get("efeito") or "nenhum"
            linhas.append(f"  cobertura {cb.get('m')}" + (f" sobre {cb['sobre']}" if cb.get("sobre") else "") +
                          (f", efeito {ef}" + (" (zoom)" if ef in ("punch", "atras") else "") if ef != "nenhum" else ""))
        for s in b.get("sons") or []:
            linhas.append(f"  som real: «{s.get('desc')}» ({s.get('papel')})")
    if t is not None:
        linhas.append("INSTANTE DO PLAYER: " + descrever_instante(d, edl, catalogo, t))
    return "\n".join(linhas)


def descrever_instante(direcao: dict, edl: dict, catalogo: dict, t: float) -> str:
    """O ponto do player em texto: m:ss TRUNCADO (o que o player mostra ao dono) e o que está ali (fala, imagem, transição,
    palavras na tela). Vai ao leitor do ajuste direto e, quando o ajuste cai no diretor, ao prompt da direção."""
    i = instante(direcao, edl, catalogo, t)
    partes = [_mmss(t)]
    if i.get("fala"):
        e = _falas_do_edl(edl).get((i.get("bloco"), i["fala"])) or {}
        partes.append(f"{'perto da' if i.get('perto') else 'na'} fala {i['fala']} do bloco {i.get('bloco')} («{(e.get('texto') or '')[:120]}»)")
    else:
        partes.append("sem fala nesse ponto")
    if i.get("cobertura"):
        partes.append(f"imagem de cobertura {i['cobertura']['m']} (efeito {i['cobertura']['efeito']})")
    elif i.get("bloco_imagem"):
        partes.append(f"imagem do bloco {i['bloco_imagem']}")
    if i.get("transicao_do_bloco"):
        partes.append(f"transição que fecha o {i['transicao_do_bloco']} logo ali")
    if i.get("palavras"):
        partes.append(f"palavras na tela em volta desse ponto: «{i['palavras']}»")
    return "; ".join(partes)


# ---------------- o leitor (Gemini barato, chamada curta) ----------------
def _chamar(texto: str, *, modelos=MODELOS, tempo_max: float = TEMPO_MAX_S) -> tuple[str, dict]:
    """Uma chamada ao Vertex com JSON forçado. Tenta o 1o modelo e troca UMA vez (fora do ar, sobrecarga, demora)."""
    from motor.cerebro import gemini_vertex as GV
    chave = os.environ.get("EDITOR_VERTEX_KEY", "").strip()
    if not chave:
        raise FalhaLeitor("sem EDITOR_VERTEX_KEY")
    corpo = {"contents": [{"role": "user", "parts": [{"text": texto}]}], "systemInstruction": {"parts": [{"text": INSTRUCOES}]},
             "generationConfig": {"maxOutputTokens": MAX_SAIDA, "responseMimeType": "application/json"}}
    fim = time.monotonic() + tempo_max
    ultimo = "sem tentativa"
    fila = list(modelos)[:2]
    for i, modelo in enumerate(fila):
        resta = fim - time.monotonic()
        if resta < 3:
            break
        espera = resta if i == len(fila) - 1 else min(resta, TEMPO_1A_S)
        t0 = time.monotonic()
        try:
            rq = urllib.request.Request(f"{GV.BASE}{modelo}:generateContent?key={chave}", data=json.dumps(corpo).encode(),
                                        headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(rq, timeout=espera) as f:
                d = json.loads(f.read())
        except urllib.error.HTTPError as e:
            ultimo = f"HTTP {e.code} ({modelo})"
            if e.code in (404, 429, 500, 502, 503, 504):
                continue
            raise FalhaLeitor(f"Gemini recusou a leitura: {ultimo}") from None
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            ultimo = f"{type(e).__name__} ({modelo})"
            continue
        c = (d.get("candidates") or [{}])[0]
        texto_r = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []) if not p.get("thought"))
        m = d.get("usageMetadata") or {}
        entrada = int(m.get("promptTokenCount", 0) or 0)
        saida = int((m.get("candidatesTokenCount", 0) or 0) + (m.get("thoughtsTokenCount", 0) or 0))
        pe, ps = GV.precos(modelo)
        uso = {"modelo": modelo, "entrada": entrada, "entrada_cache": 0, "cache_escrito": 0, "saida": saida,
               "custo_usd": round((entrada * pe + saida * ps) / 1e6, 5), "estimado": True, "cerebro": "gemini",
               "s": round(time.monotonic() - t0, 1), "chamada": "ajuste_direto"}
        if c.get("finishReason") == "MAX_TOKENS":
            raise FalhaLeitor("o leitor estourou o limite de saída", uso)
        return texto_r, uso
    raise FalhaLeitor(f"o leitor não respondeu a tempo: {ultimo}")


def ler_pedido(pedido: str, resumo: str) -> tuple[dict, dict]:
    """(leitura, uso). Levanta FalhaLeitor (com uso_pago quando a chamada foi cobrada)."""
    from motor.cerebro.gemini_vertex import _json
    texto, uso = _chamar(f"PEDIDO DO DONO: «{' '.join(str(pedido).split())[:1000]}»\n\n{resumo}")
    try:
        obj = json.loads(_json(texto))
    except ValueError:
        raise FalhaLeitor("o leitor devolveu algo que não é JSON", uso) from None
    if not isinstance(obj, dict):
        raise FalhaLeitor("o leitor devolveu algo que não é objeto", uso)
    return obj, uso


# ---------------- 17/12 (onda 10, frente C): leitor LOCAL, sem custo ----------------
# Regra do dono (17/12): "teve alguma correção, faz a correção pontual ali no ajuste". O pedido pontual que não deixa dúvida
# (tirar ou abaixar a música, fala mais rápida, tirar "essa fala" com o player parado nela) vira operação aqui, por regra fixa,
# sem o leitor pago e sem a chave do Gemini (antes, sem EDITOR_VERTEX_KEY ou com cérebro sessão/Claude, ia ao diretor pago). O
# aplicador é o mesmo (`tentar`). Qualquer palavra que sobre fora das frases conhecidas: None (o caminho de antes decide).
_L_TIRAR_TRILHA = re.compile(r"\b(?:tira|tirar|tire|remove|remover|corta|cortar|desliga|desligar|sem)\s+(?:a\s+|o\s+)?(?:musica|trilha)"
                             r"(?:\s+de\s+fundo)?\b")
_L_VOL = re.compile(r"\b(?:(?:o\s+)?volume\s+d[ao]\s+)?(?:musica|trilha)(?:\s+de\s+fundo)?\s+(?:(?:um\s+pouco|bem|muito)\s+)?(?:mais\s+)?"
                    r"(?P<a>baixa|baixinha|baixo|alta|alto)\b|\b(?P<b>abaixa|abaixar|abaixe|diminui|diminuir|diminua|baixa|baixar|baixe|"
                    r"aumenta|aumentar|aumente|sobe|subir|suba)\s+(?:(?:um\s+pouco|bem|muito)\s+)?(?:o\s+volume\s+)?(?:d?[ao]\s+)?"
                    r"(?:musica|trilha)(?:\s+de\s+fundo)?\b")
_L_VEL = re.compile(r"\bfala\s+(?:(?:um\s+pouco|bem|muito)\s+)?(?:mais\s+)?(?P<a>rapida|acelerada|devagar|lenta)\b|"
                    r"\b(?P<b>acelera|acelerar|acelere|desacelera|desacelerar)\s+(?:(?:um\s+pouco|bem|muito)\s+)?(?:a\s+)?fala\b")
# revisão da onda 10: o substantivo é obrigatório. «tira isso» com o player parado pode ser o texto, a logo ou o b-roll na tela,
# não a fala: sem «fala/trecho/frase...», o leitor de sempre decide (antes, a regra fixa tirava a fala inteira)
_L_TIRAR_FALA = re.compile(r"\b(?:tira|tirar|tire|remove|remover|corta|cortar|corte|apaga|apagar)\s+(?:essa|esta|esse|este)"
                          r"\s+(?:fala|parte|trecho|pedaco|frase)(?:\s+(?:aqui|daqui))?\b")
_L_SOBRA = {"por", "favor", "ai", "ok", "pode", "so", "a", "o", "e", "de", "da", "do", "um", "uma", "pouco", "mais", "bem", "aqui",
            "isso", "ta", "pra", "para", "voce", "vc", "agora", "tambem", "ja", "no", "na", "video", "filme", "que", "eu", "quero",
            "acho", "melhor", "fica", "ficar", "deixa", "deixar", "ne", "obrigado", "valeu", "muito"}


def ler_local(pedido: str, *, direcao_ant: dict, edl_ant: dict, catalogo: dict, t_player: float | None = None) -> dict | None:
    """A leitura do pedido sem LLM, no formato de `ler_pedido` (confiança 1), ou None quando não é um pedido pontual conhecido
    inteiro. Texto entre aspas (o dono ditando legenda, gancho ou convite) fica para o leitor de sempre."""
    from motor.etapas.catalogo import norm
    if not str(pedido or "").strip() or _ASPAS.search(str(pedido)) or vago(pedido):
        return None
    txt = " " + norm(str(pedido)) + " "
    ops: list[dict] = []
    forte = bool(re.search(r"\b(?:bem|muito)\b", txt))
    m = _L_TIRAR_TRILHA.search(txt)
    if m:
        ops.append({"op": "tirar_trilha"})
        txt = txt.replace(m.group(0), " ")
    m = _L_VOL.search(txt)
    if m:
        w = m.group("a") or m.group("b")
        desce = w.startswith(("baix", "abaix", "dimin"))
        ops.append({"op": "trilha_volume", "db": (-1 if desce else 1) * (DB_MAX_OP if forte else DB_PASSO)})
        txt = txt.replace(m.group(0), " ")
    m = _L_VEL.search(txt)
    if m:
        w = m.group("a") or m.group("b")
        mais = w in ("rapida", "acelerada", "acelera", "acelerar", "acelere")
        ops.append({"op": "vel_fala", "passos": (1 if mais else -1) * (2 if forte else 1)})
        txt = txt.replace(m.group(0), " ")
    m = _L_TIRAR_FALA.search(txt)
    if m:
        if t_player is None:
            return None                       # "tira isso" sem o player parado num ponto: o leitor de sempre decide
        try:
            i = instante(direcao_ant, edl_ant, catalogo, float(t_player))
        except (KeyError, TypeError, ValueError):
            return None
        if not i.get("fala") or i.get("perto"):
            return None                       # o player não está em cima de uma fala: dúvida
        ops.append({"op": "remover_fala", "fala": i["fala"], **({"bloco": i["bloco"]} if i.get("bloco") else {})})
        txt = txt.replace(m.group(0), " ")
    if not ops or len(ops) > MAX_OPS or {o["op"] for o in ops} >= {"tirar_trilha", "trilha_volume"}:
        return None
    if any(w not in _L_SOBRA for w in txt.split()):
        return None                           # sobrou intenção que a regra não conhece
    return {"direto": True, "confianca": 1.0, "ops": ops, "porque": "pedido pontual lido pela regra fixa do editor (sem custo)"}


def decidir(leitura: dict, limiar: float = LIMIAR) -> str | None:
    """None = segue direto; senão o motivo de ir ao diretor. O limiar de 0,8: abaixo disso o próprio leitor admite dúvida
    relevante (e o diretor custa minutos, não um filme errado)."""
    import jsonschema
    erros = [e.message[:120] for e in jsonschema.Draft202012Validator(LEITURA).iter_errors(leitura)][:3]
    if erros:
        return "resposta do leitor fora do formato: " + "; ".join(erros)
    if not leitura["direto"]:
        return "o leitor achou que não é ajuste simples" + (f" ({leitura['porque'][:120]})" if leitura.get("porque") else "")
    if float(leitura["confianca"]) < limiar:
        return f"confiança {float(leitura['confianca']):.2f} abaixo de {limiar:.2f}"
    if not leitura["ops"]:
        return "nenhuma operação"
    if len(leitura["ops"]) > MAX_OPS:
        return f"{len(leitura['ops'])} operações (o ajuste direto faz até {MAX_OPS})"
    return None


# ---------------- o aplicador (determinístico) ----------------
class Aplicado:
    def __init__(self, direcao: dict, ajustes: dict):
        self.direcao, self.ajustes = direcao, ajustes
        self.itens: list[str] = []
        self.removidas: set = set()          # (bloco, fala)
        self.vel: float | None = None
        self.corrigidas: list[tuple[str, str, str]] = []   # (bloco, fala, para)
        self.mexeu_falas = False


def _tokens(s: str) -> list[str]:
    from motor.etapas.catalogo import tokens
    return tokens(s)


def _ditado(texto: str, pedido: str) -> bool:
    """Toda palavra do texto novo está no pedido do dono (o leitor não inventa gancho nem convite)."""
    ped = set(_tokens(pedido))
    tk = _tokens(texto)
    return bool(tk) and all(w in ped for w in tk)


def _contem(palavras: list[str], alvo: list[str]) -> bool:
    n = len(alvo)
    return n > 0 and any(palavras[i:i + n] == alvo for i in range(len(palavras) - n + 1))


def _bloco(d: dict, bid: str) -> dict:
    b = next((x for x in d.get("blocos") or [] if x.get("id") == bid), None)
    if b is None:
        raise NaoDireto(f"o bloco {bid} não existe na direção")
    return b


ORDINAL_PRIMEIRA = {"primeira", "primeiro", "comeco", "inicio"}
ORDINAL_ULTIMA = {"ultima", "ultimo", "final", "fim"}


def _citacao(texto_fala: list[str], pedido: str) -> bool:
    """O pedido cita a fala: um trecho entre aspas, ou 3 palavras seguidas do pedido (2 delas com 3+ letras), dentro dela."""
    if not texto_fala:
        return False
    for q in _ASPAS.findall(str(pedido or "")):
        tq = _tokens(q)
        if tq and _contem(texto_fala, tq):
            return True
    ped = _tokens(_ASPAS.sub(" ", str(pedido or "")))
    n = min(3, len(texto_fala))
    for i in range(len(ped) - n + 1):
        trecho = ped[i:i + n]
        if sum(len(w) >= 3 for w in trecho) >= min(2, n) and _contem(texto_fala, trecho):
            return True
    return False


def alvo_apontado(fala: str, bloco: str, *, direcao_ant: dict, edl_ant: dict, catalogo: dict, pedido: str,
                  t_player: float | None) -> bool:
    """A fala a tirar foi apontada pelo DONO, não só pelo leitor (achado 5, 09/12): pelo instante do player, por uma citação
    do que ela diz, por primeira/última fala (do filme ou da pessoa citada) ou pelo nome da pessoa que só tem essa fala.
    Sem nenhum desses, o diretor decide (o leitor pode ter lido instrução da transcrição ou errado com confiança alta)."""
    falas_edl, falas_cat = _falas_do_edl(edl_ant), _falas_cat(catalogo)
    fc = falas_cat.get(fala) or {}
    e = falas_edl.get((bloco, fala))
    texto_f = _tokens(" ".join(x for x in (str(fc.get("texto") or ""), str((e or {}).get("texto") or "")) if x))
    if t_player is not None:
        t = float(t_player)
        i = instante(direcao_ant, edl_ant, catalogo, t)
        if i.get("fala") == fala and i.get("bloco") in (None, bloco):
            return True
        if e and float(e["t0"]) - 1.0 <= t <= float(e["t1"]) + 1.0:
            return True
        if e is None and i.get("bloco") == bloco and i.get("palavras"):     # fala colada na peça da anterior (montagem)
            comum = set(texto_f) & set(_tokens(i["palavras"]))
            if texto_f and len(comum) >= min(3, len(set(texto_f))):
                return True
    if _citacao(texto_f, pedido):
        return True
    toks = set(_tokens(_ASPAS.sub(" ", str(pedido or ""))))
    ordem = [(b.get("id"), f.get("id")) for b in direcao_ant.get("blocos") or [] for f in b.get("falas") or []]
    falante = str(fc.get("falante") or "").strip()
    if falante and set(_tokens(falante)) and set(_tokens(falante)) <= toks:
        ordem = [(b, f) for b, f in ordem if str((falas_cat.get(f) or {}).get("falante") or "").strip() == falante]
        if ordem == [(bloco, fala)]:
            return True
    if ordem and toks & ORDINAL_PRIMEIRA and ordem[0] == (bloco, fala):
        return True
    if ordem and toks & ORDINAL_ULTIMA and ordem[-1] == (bloco, fala):
        return True
    return False


def aplicar(direcao_ant: dict, ops: list[dict], *, edl_ant: dict, catalogo: dict, pedido: str,
            t_player: float | None = None) -> Aplicado:
    """Cópia da direção anterior com as operações aplicadas. Operação inválida ou alvo que não existe: NaoDireto."""
    from motor.etapas.catalogo import norm
    d = copy.deepcopy(direcao_ant)
    ap = Aplicado(d, _ajustes(edl_ant))
    falas_edl, falas_cat = _falas_do_edl(edl_ant), _falas_cat(catalogo)
    tem_musica = bool((edl_ant.get("trilha") or {}).get("chave")) and not ap.ajustes.get("sem_trilha")
    vistos = set()
    for op in ops:
        nome = op.get("op")
        chave_op = json.dumps(op, sort_keys=True, ensure_ascii=False)
        if chave_op in vistos:
            continue
        vistos.add(chave_op)
        if nome == "remover_fala":
            onde = [b for b in d.get("blocos") or [] if (not op.get("bloco") or b.get("id") == op["bloco"])
                    and any(f.get("id") == op["fala"] for f in b.get("falas") or [])]
            if len(onde) != 1:
                raise NaoDireto(f"a fala {op['fala']} " + ("não está na direção" if not onde else "aparece em mais de um bloco"))
            b = onde[0]
            if not alvo_apontado(op["fala"], b["id"], direcao_ant=direcao_ant, edl_ant=edl_ant, catalogo=catalogo, pedido=pedido,
                                 t_player=t_player):
                raise NaoDireto(f"a fala {op['fala']} não foi apontada pelo dono (nem pelo ponto do player, nem por citação)")
            b["falas"] = [f for f in b["falas"] if f.get("id") != op["fala"]]
            b["cobertura"] = [c for c in b.get("cobertura") or [] if c.get("sobre") != op["fala"]]
            _chips_sem_a_fala(b, op["fala"], falas_cat)
            ap.removidas.add((b["id"], op["fala"]))
            ap.mexeu_falas = True
            e = falas_edl.get((b["id"], op["fala"]))
            if e:
                ap.itens.append(f"Tirei a fala de {_mmss(e['t0'])} a {_mmss(e['t1'])}")
            else:
                inicio = " ".join(str((falas_cat.get(op["fala"]) or {}).get("texto") or "").split()[:5])
                ap.itens.append(f"Tirei a fala «{inicio}…»" if inicio else f"Tirei a fala {op['fala']}")
        elif nome == "trilha_volume":
            if not tem_musica:
                raise NaoDireto("o filme não tem música para mexer no volume")
            atual = float(ap.ajustes.get("trilha_db") or 0)
            novo = atual + int(op["db"])
            if not TRILHA_DB_MIN <= novo <= TRILHA_DB_MAX:
                raise NaoDireto(f"a música já está no limite ({atual:+.0f} dB)")
            ap.ajustes["trilha_db"] = novo
            ap.itens.append(f"Música {abs(int(op['db']))} dB mais {'baixa' if op['db'] < 0 else 'alta'}")
        elif nome == "tirar_trilha":
            if not tem_musica:
                raise NaoDireto("o filme já está sem música")
            if not TIRAR_TRILHA.search(str(pedido).lower()):
                raise NaoDireto("tirar a música só com pedido explícito")
            if (edl_ant.get("trilha") or {}).get("show"):    # 31/12: a trilha é a voz de quem canta; sem ela o filme fica mudo
                raise NaoDireto("o som deste filme é o da apresentação, não há música posta por cima para tirar")
            ap.ajustes["sem_trilha"] = True
            ap.ajustes.pop("trilha_db", None)
            ap.itens.append("Tirei a música")
        elif nome == "vel_fala":
            atual = float(d.get("vel_fala") or VEL_PADRAO)
            novo = round(atual + int(op["passos"]) * PASSO_VEL, 2)
            if not VEL_MIN <= novo <= VEL_MAX:
                raise NaoDireto(f"a velocidade da fala já está no limite ({atual:.2f}x)")
            d["vel_fala"] = novo
            ap.vel = novo
            ap.itens.append(f"Fala mais {'rápida' if novo > atual else 'devagar'} ({atual:.2f}x para {novo:.2f}x)".replace(".", ","))
        elif nome == "corrigir_palavra":
            onde = [(b, f) for b in d.get("blocos") or [] for f in b.get("falas") or [] if f.get("id") == op["fala"]]
            if not onde:
                raise NaoDireto(f"a fala {op['fala']} não está na direção")
            bruto = [norm(w).replace(" ", "") for w in str((falas_cat.get(op["fala"]) or {}).get("texto") or "").split()]
            if not _contem(bruto, _tokens(op["de"])):
                raise NaoDireto(f"«{op['de'][:40]}» não está na transcrição da fala {op['fala']}")
            if not _ditado(op["para"], pedido):          # texto que vai para a tela: só com as palavras que o dono disse
                raise NaoDireto("a palavra nova da legenda não foi ditada pelo dono")
            for b, f in onde:
                cor = [c for c in (f.get("corrigir") or []) if _tokens(c.get("de", "")) != _tokens(op["de"])]
                if len(cor) >= 6:
                    raise NaoDireto(f"a fala {op['fala']} já tem 6 correções")
                f["corrigir"] = cor + [{"de": op["de"].strip(), "para": op["para"].strip()}]
                ap.corrigidas.append((b["id"], op["fala"], op["para"]))
            ap.itens.append(f"Legenda: «{op['de'].strip()[:20]}» virou «{op['para'].strip()[:20]}»")
        elif nome == "gancho_texto":
            linhas = [" ".join(x.split()) for x in op["linhas"] if x.strip()]
            if not linhas or not _ditado(" ".join(linhas), pedido):
                raise NaoDireto("o texto novo do gancho não foi ditado pelo dono")
            g = d.setdefault("gancho", {"texto_tela": []})
            g["texto_tela"] = linhas
            tr = g.get("troca") or {}
            if tr.get("risca") and norm(tr["risca"]) not in norm(" ".join(linhas)):
                g["troca"] = None                     # a palavra riscada saiu do texto: o risco não tem onde cair
            ap.itens.append("Gancho novo: «" + " ".join(linhas)[:50] + "»")
        elif nome == "fecho_cta":
            cta = " ".join(op["cta"].split())
            if not _ditado(cta, pedido):
                raise NaoDireto("o convite novo não foi ditado pelo dono")
            d.setdefault("fecho", {})["cta"] = cta
            ap.itens.append(f"Convite do fim: «{cta}»")
        elif nome == "tirar_transicao":
            b = _bloco(d, op["bloco"])
            if b.get("saida") in (None, "corte_batida") and not b.get("pixelado"):
                raise NaoDireto(f"o bloco {op['bloco']} já sai em corte seco")
            b["saida"] = "corte_batida"
            b.pop("pixelado", None)
            tb = next((x for x in edl_ant.get("blocos") or [] if x.get("id") == op["bloco"]), None)
            ap.itens.append("Tirei a transição" + (f" de {_mmss(tb['t1'])}" if tb else f" do bloco {op['bloco']}") + " (corte seco)")
        elif nome == "tirar_som":
            b = _bloco(d, op["bloco"])
            alvo = norm(op["som"])
            sons = b.get("sons") or []
            fica = [s for s in sons if norm(str(s.get("desc") or "")) != alvo]
            if len(fica) != len(sons) - 1:
                raise NaoDireto(f"o som «{op['som'][:30]}» não está no bloco {op['bloco']}")
            if fica:
                b["sons"] = fica
            else:
                b.pop("sons", None)
            ap.itens.append(f"Tirei o som «{op['som'][:30]}»")
        elif nome == "tirar_zoom":
            b = _bloco(d, op["bloco"])
            if op.get("m"):
                alvos = [c for c in b.get("cobertura") or [] if c.get("m") == op["m"] and c.get("efeito") in ("punch", "atras")]
                if not alvos:
                    raise NaoDireto(f"a imagem {op['m']} não tem zoom no bloco {op['bloco']}")
                for c in alvos:
                    c["efeito"] = "nenhum"
            else:
                if d.get("estilo") == "cinema" or not b.get("push") or float(b["push"]) <= 1.0:
                    raise NaoDireto(f"o bloco {op['bloco']} não tem push que dê para tirar")
                b["push"] = 1.0
            tb = next((x for x in edl_ant.get("blocos") or [] if x.get("id") == op["bloco"]), None)
            ap.itens.append("Tirei o zoom" + (f" de {_mmss(tb['t0'])}" if tb else f" do bloco {op['bloco']}"))
        else:
            raise NaoDireto(f"operação fora da lista: {nome}")
    if len(ap.removidas) > MAX_REMOCOES:
        raise NaoDireto(f"{len(ap.removidas)} falas para tirar (o ajuste direto tira até {MAX_REMOCOES})")
    if ap.removidas:
        _limpar_blocos_vazios(d)
        if not any(b.get("falas") for b in d.get("blocos") or []) and any(b.get("falas") for b in direcao_ant.get("blocos") or []):
            raise NaoDireto("sem fala nenhuma o filme muda de natureza")
    if d == direcao_ant and ap.ajustes == _ajustes(edl_ant):
        raise NaoDireto("as operações não mudam nada")
    return ap


def _chips_sem_a_fala(b: dict, fala: str, falas_cat: dict) -> None:
    """O chip de nome preso à fala tirada não pode ficar flutuando no começo do bloco (nome de pessoa errado na tela, achado 4):
    se a mesma pessoa ainda fala no bloco, o chip vai para a primeira fala dela; senão, sai."""
    quem = str((falas_cat.get(fala) or {}).get("falante") or "").strip()
    outra = next((f.get("id") for f in b.get("falas") or []
                  if quem and str((falas_cat.get(f.get("id")) or {}).get("falante") or "").strip() == quem), None)
    chips = []
    for ch in b.get("chips") or []:
        if ch.get("sobre") != fala:
            chips.append(ch)
        elif outra:
            chips.append({**ch, "sobre": outra})
    if chips:
        b["chips"] = chips
    elif "chips" in b:
        b["chips"] = []


# o que o bloco mostra por conta própria (cartões e textos): sumir com o bloco vazio levaria isso junto sem o dono pedir
PROPRIOS_DO_BLOCO = ("tese", "tese_serie", "numero", "relogio", "palavra_tela", "contorno", "texto_tela", "rota", "serie")


def _limpar_blocos_vazios(d: dict) -> None:
    """Bloco que ficou sem fala e sem imagem sai; a curva da música perde a posição dele. Se a música explodia ou trocava
    nele, ou se ele tinha cartão ou texto próprio (tese, número, relógio...), a mudança deixa de ser simples."""
    blocos = d.get("blocos") or []
    vazios = [i for i, b in enumerate(blocos) if not b.get("falas") and not b.get("cobertura")]
    if not vazios:
        return
    ids = {blocos[i]["id"] for i in vazios}
    tr = d.get("trilha") or {}
    if tr.get("drop_em") in ids or ids & set(tr.get("troca_em") or []):
        raise NaoDireto("a fala tirada leva junto o bloco onde a música explode")
    perdidos = sorted({k for i in vazios for k in PROPRIOS_DO_BLOCO if blocos[i].get(k)})
    if perdidos:
        raise NaoDireto(f"a fala tirada leva junto o que o bloco mostra ({', '.join(perdidos)})")
    if len(vazios) == len(blocos):
        raise NaoDireto("nenhum bloco sobraria")
    curva = tr.get("curva")
    if isinstance(curva, list) and len(curva) == len(blocos):
        tr["curva"] = [x for i, x in enumerate(curva) if i not in vazios]
    d["blocos"] = [b for i, b in enumerate(blocos) if i not in vazios]


def aplicar_no_edl(edl: dict, ajustes: dict, base: dict | None = None) -> dict:
    """Ajustes que a direção não tem campo para guardar (volume e presença da música): vão no EDL e ficam em origem.ajustes
    para as versões seguintes herdarem. `base` = os ajustes que o EDL já carrega (cópia do EDL anterior); EDL recém-resolvido
    está no nível do modelo (base vazia)."""
    aj = {k: v for k, v in (ajustes or {}).items() if v not in (None, 0, 0.0, False)}
    ja = {k: v for k, v in (base or {}).items() if v not in (None, 0, 0.0, False)}
    tr = edl.setdefault("trilha", {"chave": None})
    if aj.get("sem_trilha") and not tr.get("show"):
        tr["chave"] = None
        tr["emendas"] = []
        tr.pop("faixas", None)
    else:
        delta = float(aj.get("trilha_db") or 0) - float(ja.get("trilha_db") or 0)
        if delta and tr.get("chave"):
            tr["ganho_db"] = round(float(tr.get("ganho_db", -14)) + delta, 2)
    if isinstance(aj.get("legenda"), dict) and aj["legenda"] != ja.get("legenda"):
        legenda_no_edl(edl, aj["legenda"])                  # 23/12: o lugar e o tamanho da legenda que o dono escolheu
    o = edl.setdefault("origem", {})
    if aj:
        o["ajustes"] = aj
    else:
        o.pop("ajustes", None)
    return edl


# 23/12 (telas do lápis): a legenda que o dono escolheu na tela Mudar. `y` pensado no 9:16; embaixo é a altura de cada modelo.
Y_LEGENDA = {"cima": 0.27, "meio": 0.47}
Y_EMBAIXO = {"legenda_cinetica": 0.74, "legenda_cinema": 0.72}


def legenda_no_edl(edl: dict, escolha: dict) -> None:
    """NO LUGAR: `escolha` {"lugar": cima|meio|baixo|sem, "tamanho": 0,85 a 1,2} em `edl.legendas`. As palavras ficam sempre (a conferência
    e a tela Mudar leem); sem legenda, só não são desenhadas. A altura por trecho sai: o passo do rosto decide de novo na montagem."""
    from motor.etapas.montagem import formatos as FMT
    from motor.etapas.montagem import overlay as OV
    lg = edl.get("legendas")
    if not isinstance(lg, dict) or not lg.get("palavras"):
        return
    o, fmt = edl.setdefault("origem", {}), edl.get("formato") or {}
    if OV.regua_de_antes(edl):                               # a prova de que o filme é antigo mora no registro que sai daqui
        lg["leitura"] = OV.LEITURA_ANTES
    elif OV.olhar_de_antes(edl):
        o["olhar_legenda"] = OV.OLHAR_2212
    lugar, tamanho = escolha.get("lugar"), escolha.get("tamanho")
    if lugar:
        lg.pop("oculta", None)
        if lugar == "sem":
            # altura 0: a faixa dela não ocupa lugar nenhum. Senão a conferência de contraste mediria o título como se fosse a legenda
            lg["oculta"], lg["y"] = True, 0.0
        elif lugar != "baixo" or float(lg.get("y", 0.62)) < 0.55:
            y = Y_LEGENDA.get(lugar) or Y_EMBAIXO.get(str(lg.get("modelo")), 0.62)
            lg["y"] = FMT.y_no_formato(y, int(fmt.get("w", 1080)), int(fmt.get("h", 1920)))
    if tamanho:
        lg.pop("escala", None)
        if abs(float(tamanho) - 1.0) > 1e-6:
            lg["escala"] = float(tamanho)
    for k in ("y_trechos", "aperto_trechos"):
        lg.pop(k, None)
    o.pop("texto_rosto", None)


_FALA_MUSICA = re.compile(r"m[uú]sic|trilha|som de fundo")
# 23/12: o que o dono escolheu na tela Mudar (lugar, tamanho, sem legenda) só cai quando o pedido novo fala DISSO, na mesma frase:
# tirar, pôr, mover ou mudar o tamanho da legenda. «A legenda ficou com uma palavra errada» não mexe na escolha.
_LEG = r"(?:com\s+)?(?:[aà]s?|n[ao]s?|d[ao]s?|ess[ae]s?|est[ae]s?|todas?|minhas?|umas?|de)?\s*(?:\w+\s+)?legendas?\b(?!\s+(?:d[aeo]|onde|em que|que)\b)"
_VERBO_LEG = (r"(?:tir[ae]\w*|remov\w+|apag\w+|desativ\w+|deslig\w+|escond\w+|p[oõô]\w*|coloc\w+|colo[cq]u\w+|bot[ae]\w*|inclu\w+|adicion\w+|volt\w+|traz\w*|"
              r"quer\w*|lig[au]\w*|mov\w+|mex\w+|sob\w+|sub\w+|desc\w+|abaix\w+|levant\w+|pass\w+|aument\w+|diminu\w+|encolh\w+|sem|falt\w+|cad[eê])")
_ONDE_TAMANHO = (r"(?:em\s*cima|embaixo|em\s*baixo|acima|abaixo|no\s+meio(?!\s+d[aeo]s?\s+(?:filme|v[ií]deo|fala|frase|palavra))|no\s+centro|no\s+topo|no\s+alto|no\s+rodap[eé]|"
                 r"mais\s+(?:alt|baix|pra|para)\w*|maior\w*|menor\w*|grand\w+|pequen\w+|enorme|min[uú]scul\w*|tamanho|posi[cç]\w+|lugar|cobr\w+|tamp\w+|sumi\w*|de\s+volta|"
                 r"sub[ai]\w*|desc\w+|aument\w+|diminu\w+)")
_FALA_LEGENDA = re.compile(rf"\blegendas?\b.*\batrapalh\w+|\bn[aã]o\s+(?:precisa|quero|quer|p[oõ]e|ponha|coloca|bota)\w*\s+(?:de\s+|a\s+|com\s+)?legendas?\b|\b{_VERBO_LEG}\s+{_LEG}|\blegendas?\b.*\b{_ONDE_TAMANHO}|\b{_ONDE_TAMANHO}.*\blegendas?\b")


def fala_do_lugar_da_legenda(dito: str) -> bool:
    """O pedido decide se há legenda, onde ela fica ou de que tamanho? Lido frase por frase."""
    return any(_FALA_LEGENDA.search(f) for f in re.split(r"[.!?;,\n]+|\s+(?:e|mas|só que)\s+(?=\w+\s+(?:a|o|as|os|uma?|essa?|esse)\b)", str(dito or "").lower()))


def herdar(edl_novo: dict, edl_ant: dict | None, pedido: str | None = None, *, so_volume: bool = False) -> dict:
    """Versão nova de qualquer caminho (diretor, conserto pela conferência, troca de música) herda o volume e a ausência de
    música que o dono pediu antes. Se o pedido novo fala de música, quem decide é a direção nova (nada é herdado)."""
    if ((edl_ant or {}).get("origem") or {}).get("estab_onda7") and isinstance(edl_novo, dict):
        # 16/12 (fecho da onda 7): o contrato da estabilização nova segue a linhagem (o re-resolve de um ajuste não volta à antiga)
        edl_novo.setdefault("origem", {})["estab_onda7"] = True
        if edl_ant["origem"].get("estab_medida"):           # 22/12: idem, a estabilização que mede e escolhe a melhor saída
            edl_novo["origem"]["estab_medida"] = True
    if isinstance(edl_novo, dict) and isinstance(edl_ant, dict):
        from motor.etapas.montagem import overlay as OV    # 23/12: ajuste de filme aprovado em 22/12 mantém a legenda aprovada
        if OV.olhar_de_antes(edl_ant) and not OV.regua_de_antes(edl_ant):
            edl_novo.setdefault("origem", {})["olhar_legenda"] = OV.OLHAR_2212
    aj = _ajustes(edl_ant)
    dito = str(pedido or "").lower()
    if fala_do_lugar_da_legenda(dito):
        aj.pop("legenda", None)
    if _FALA_MUSICA.search(dito):                           # 23/12: a legenda escolhida continua, mesmo com a música decidida de novo
        aj = {k: v for k, v in aj.items() if k == "legenda"}
    if not aj:
        return edl_novo
    if so_volume:
        aj.pop("sem_trilha", None)
    return aplicar_no_edl(edl_novo, aj)


# ---------------- conferência do resultado ----------------
def _pares(edl: dict) -> set:
    return {(v.get("bloco"), v.get("fala")) for v in edl.get("voz") or [] if v.get("fala")}


def conferir(edl: dict, base: dict, direcao_nova: dict, ap: Aplicado) -> str | None:
    """None = o filme novo é o anterior com o pedido aplicado. Senão, o que fugiu (o diretor assume).
    `base` = a direção ANTERIOR resolvida agora pelo mesmo resolvedor: a montagem junta peças vizinhas no EDL gravado, então a
    comparação de falas é com a mesma régua, não com o EDL já montado."""
    from motor.etapas.catalogo import norm
    antes, depois = _pares(base), _pares(edl)
    blocos_vivos = {b["id"] for b in direcao_nova.get("blocos") or []}
    esperado = {(b, f) for b, f in antes - ap.removidas if b in blocos_vivos}
    if depois != esperado:
        faltou, sobrou = sorted(esperado - depois), sorted(depois - esperado)
        return ("o filme novo não tem as mesmas falas: " + (f"faltou {', '.join(f for _, f in faltou[:3])}" if faltou else "")
                + (f" sobrou {', '.join(f for _, f in sobrou[:3])}" if sobrou else "")).strip()
    ordem_antes = [p for p in _ordem(base) if p in esperado]
    if ordem_antes != [p for p in _ordem(edl) if p in esperado]:
        return "as falas mudaram de ordem"
    if ap.vel is not None and abs(float(edl.get("vel_fala") or 0) - ap.vel) > 0.006:
        return f"o resolvedor mudou a velocidade para {float(edl.get('vel_fala') or 0):.2f}x (o filme passaria do alvo)"
    for bloco, fala, para in ap.corrigidas:
        ts = [(float(v["t0"]), float(v["t1"])) for v in edl.get("voz") or [] if v.get("fala") == fala and v.get("bloco") == bloco]
        pal = [norm(str(w[2])).replace(" ", "") for w in (edl.get("legendas") or {}).get("palavras") or []
               if any(a - 0.05 <= float(w[0]) <= b + 0.05 for a, b in ts)]
        if not _contem(pal, [norm(x).replace(" ", "") for x in para.split()]):
            return f"a correção «{para[:30]}» não apareceu na legenda"
    return None


def _ordem(edl: dict) -> list:
    vistos, out = set(), []
    for v in sorted(edl.get("voz") or [], key=lambda v: float(v["t0"])):
        k = (v.get("bloco"), v.get("fala"))
        if v.get("fala") and k not in vistos:
            vistos.add(k)
            out.append(k)
    return out


def faixa_duracao(dur_nova: float, dur_ant: float, alvo: float | None) -> str | None:
    """None = cabe. Um ajuste simples muda o filme no máximo 6 s ou 25% e fica perto do alvo do projeto (ou não piora)."""
    dur_nova, dur_ant = float(dur_nova), float(dur_ant or dur_nova)
    if dur_nova < 5:
        return f"o filme ficaria com {dur_nova:.0f} s"
    if abs(dur_nova - dur_ant) > max(DUR_MUDA_MAX_S, DUR_MUDA_MAX_FRAC * dur_ant):
        return f"a duração mudaria de {dur_ant:.0f} s para {dur_nova:.0f} s"
    if alvo:
        a = float(alvo)
        dentro = FAIXA_ALVO[0] * a <= dur_nova <= FAIXA_ALVO[1] * a
        if not dentro and abs(dur_nova - a) > abs(dur_ant - a) + 0.5:
            return f"{dur_nova:.0f} s fica longe do alvo de {a:.0f} s"
    return None


# ---------------- o caminho inteiro (sem banco: testável) ----------------
# ---------------- consertos da conferência que moram só no EDL (achado 3, 09/12) ----------------
# O conserto local (direcao._conserto_local) mexe só no EDL e copia a direção. Resolver a direção de novo perderia esses
# consertos. Os que valem para o filme inteiro voltam no EDL novo; os presos a um trecho (plano, peça de voz, corte) não têm
# como ser levados com segurança para uma linha do tempo que mudou: aí o ajuste não é direto.
CONSERTOS_DO_FILME = ("zona_segura", "true_peak", "logo_100", "tom_sala_sem_voz")
LINHAGEM_ILEGIVEL = "?"


def reaplicar_consertos(edl: dict, edl_ant: dict, consertos, vetor=None) -> list[str]:
    """Leva para o EDL recém-resolvido o que a conferência consertou na linhagem da versão anterior. Devolve o que voltou.
    NaoDireto quando algum conserto é preso a trecho ou a linhagem não pôde ser lida."""
    ids = set(consertos or [])
    if not ids:
        return []
    presos = sorted(ids - set(CONSERTOS_DO_FILME) - {LINHAGEM_ILEGIVEL})
    if LINHAGEM_ILEGIVEL in ids:
        raise NaoDireto("não consegui ler os consertos que a conferência fez nas versões anteriores")
    if presos:
        raise NaoDireto(f"a versão anterior tem conserto da conferência preso a trecho ({', '.join(presos)}); "
                        "refazer a direção sem ele mudaria o que não foi pedido")
    feitos = []
    leg_ant, leg = edl_ant.get("legendas") or {}, edl.get("legendas")
    if isinstance(leg, dict) and leg_ant.get("y") is not None and leg.get("y") != leg_ant.get("y"):
        leg["y"] = leg_ant["y"]                    # zona segura / legenda fora do rosto: o y é um só para o filme todo
        feitos.append(f"legendas na altura da versão anterior ({float(leg_ant['y']):.2f})")
    if "tom_sala_sem_voz" in ids and isinstance(edl_ant.get("tom_sala"), dict) and edl.get("tom_sala") != edl_ant["tom_sala"]:
        edl["tom_sala"] = copy.deepcopy(edl_ant["tom_sala"])    # trecho da FONTE (não do filme): vale igual na versão nova
        feitos.append("tom de sala da versão anterior")
    if "logo_100" in ids:
        from motor.etapas import conserto_local
        feitos += conserto_local.consertar_logo(edl, vetor)
    return feitos


def tentar(*, pedido: str, direcao_ant: dict, edl_ant: dict, catalogo: dict, resolver, t_player: float | None = None,
           versao_ant: str | None = None, ler=None, ao_usar=None, limiar: float = LIMIAR, consertos=None, vetor=None) -> dict:
    """Devolve {direcao, edl, itens, resumo, usos, leitura}. Levanta NaoDireto (com os usos pagos) quando o diretor assume.
    `resolver(direcao) -> (edl | None, problemas)`; `ler(pedido, resumo) -> (leitura, uso)`; `ao_usar(uso)` grava o gasto.
    `consertos` = ids das checagens que a conferência consertou só no EDL na linhagem da versão anterior
    (direcao.consertos_da_linhagem); `vetor(slug)` = a logo da marca em vetor (para refazer o conserto da logo)."""
    import validar
    usos: list = []

    def gastou(u):
        if isinstance(u, dict):
            usos.append(u)
            if ao_usar:
                ao_usar(u)
    if not isinstance(direcao_ant, dict) or not isinstance(edl_ant, dict):
        raise NaoDireto("sem a direção ou o EDL da versão anterior")
    if vago(pedido):
        raise NaoDireto("pedido de gosto ou de criação")
    try:
        texto = resumir(direcao_ant, edl_ant, catalogo, t_player, versao_ant)
    except (KeyError, TypeError, ValueError) as e:
        raise NaoDireto(f"não consegui resumir a versão anterior ({type(e).__name__})") from None
    try:
        leitura, uso = (ler or ler_pedido)(pedido, texto)
    except FalhaLeitor as e:
        gastou(e.uso_pago)
        raise NaoDireto(f"o leitor falhou: {str(e)[:200]}", usos) from None
    except Exception as e:  # noqa: BLE001 - qualquer falha do leitor: o diretor assume, o pedido segue
        gastou(getattr(e, "uso_pago", None))
        raise NaoDireto(f"o leitor falhou: {type(e).__name__}: {str(e)[:200]}", usos) from None
    gastou(uso)
    motivo = decidir(leitura, limiar)
    if motivo:
        raise NaoDireto(motivo, usos)
    try:
        ap = aplicar(direcao_ant, leitura["ops"], edl_ant=edl_ant, catalogo=catalogo, pedido=pedido, t_player=t_player)
    except NaoDireto as e:
        raise NaoDireto(e.motivo, usos) from None
    erros = validar.erros("direcao", ap.direcao)
    if erros:
        raise NaoDireto("a direção ajustada saiu do contrato: " + "; ".join(erros[:3]), usos)
    if ap.direcao == direcao_ant:
        # só a música mudou: o filme é o EDL da versão anterior (com tudo o que a montagem e a conferência já acertaram), só
        # com o volume ou sem a música. Nem o resolvedor roda: nada além do pedido tem como mudar
        edl = copy.deepcopy(edl_ant)
        o = edl.setdefault("origem", {})
        for k in ORIGEM_DA_VERSAO:
            o.pop(k, None)
        aplicar_no_edl(edl, ap.ajustes, base=_ajustes(edl_ant))
    else:
        edl, problemas = _resolver(resolver, ap.direcao)
        if edl is None:
            raise NaoDireto("a direção ajustada não encaixou: " + "; ".join(str(p) for p in (problemas or [])[:3]), usos)
        base, problemas = _resolver(resolver, direcao_ant)
        if base is None:
            raise NaoDireto("a versão anterior não encaixa mais do mesmo jeito: " + "; ".join(str(p) for p in (problemas or [])[:2]), usos)
        aplicar_no_edl(edl, ap.ajustes)
        for m in (conferir(edl, base, ap.direcao, ap),
                  faixa_duracao(edl["duracao"], edl_ant.get("duracao"), ap.direcao.get("duracao_alvo"))):
            if m:
                raise NaoDireto(m, usos)
        try:
            reaplicados = reaplicar_consertos(edl, edl_ant, consertos, vetor)
        except NaoDireto as e:
            raise NaoDireto(e.motivo, usos) from None
        if reaplicados:
            edl.setdefault("origem", {})["consertos_reaplicados"] = reaplicados[:12]
    if consertos:          # a linhagem continua sabendo o que a conferência consertou (o próximo ajuste direto também leva)
        edl.setdefault("origem", {})["consertos_da_conferencia"] = sorted(set(consertos))
    erros = validar.erros("edl", edl)
    if erros:
        raise NaoDireto("o EDL ajustado saiu do contrato: " + "; ".join(erros[:3]), usos)
    resumo = "; ".join(ap.itens)
    return {"direcao": ap.direcao, "edl": edl, "itens": ap.itens, "resumo": resumo, "usos": usos, "leitura": leitura,
            "ajustes": ap.ajustes}


# o que é da versão (quem fez, de onde veio, o que pediu): sai da cópia do EDL anterior e a versão nova escreve o seu
ORIGEM_DA_VERSAO = ("versao", "cerebro", "critica", "de", "pedido", "t_player", "direto", "resumo", "mudancas", "conserto_local",
                    "trocou_trilha_de", "fontes_do_envio", "consertos_reaplicados")


def _resolver(resolver, direcao: dict):
    try:
        return resolver(direcao)
    except Exception as e:  # noqa: BLE001 - o resolvedor que quebra no ajuste direto só manda o pedido ao diretor
        return None, [f"{type(e).__name__}: {str(e)[:200]}"]


def linha_do_fio(resumo: str) -> str:
    """'Ajuste direto: <o que mudou>' em até 110 caracteres (passos.LIMITE_ACHADO)."""
    from motor.etapas import passos
    return passos.resumo(f"Ajuste direto: {resumo}")
