"""Segundo ouvido (22/12): o Gemini OUVE a gravação e corrige o texto da transcrição, antes de o diretor ler e de a legenda nascer.

Por que existe (batida de loja do Super Kal, filme 1, v16): o filme passou em todas as conferências com «tá na sonduria», «tem um
coca», «temos bom garoto» (é Bombom Garoto), «R 49 00» (são 49 centavos) e «quatro» gigante. A transcrição automática erra em loja
barulhenta com confiança alta, e a revisão da legenda (`revisao_legenda`) só LÊ o texto: ela tirou o «bom» de Bombom por achar que
sobrava. Quem escuta o áudio com o contexto do pedido acerta. O texto certo na raiz conserta tudo que vem depois: o catálogo do
diretor, a legenda, os preços da tela e a conferência.

Onde entra:
- `catalogo.ouvido`: depois do ouvido fino (`escuta.ouvir`) e antes do alinhamento palavra a palavra (`escuta.alinhar`), que dá o
  tempo exato às palavras novas;
- `garantir(edl, ...)`: a conferência (`qa/legenda_ouvido.py`) chama para o filme cujas gravações foram lidas antes deste passo.

Como decide:
- a gravação vai em blocos de até BLOCO_S segundos, com os trechos numerados e o texto da transcrição como rascunho;
- a palavra que os dois ouvidos deram igual ganha confiança (0,9); a palavra trocada entra com 0,85 no tempo da antiga;
- número e preço só valem com DUAS escutas iguais: transcrição e Gemini com o mesmo valor, ou, se discordam, uma segunda escuta às
  cegas do trecho (sem mostrar nenhum texto). Sem acordo, o número SAI do texto da fala (nem
  legenda, nem título, nem diretor podem usar) e vai para `duvidas`;
- guardas contra invenção: mais de RITMO_MAX palavras por segundo, resposta com pouca certeza ou que não lembra em nada uma
  transcrição confiante: o trecho fica como estava;
- o que foi dito por quem está fora da câmera volta em `fora` (tempo da fonte), para a legenda poder dar outra cor à voz.

A transcrição de entrada fica guardada (`derivados/<p>/<a>/ouvido_cerebro.json`), com a assinatura: o mesmo áudio com as mesmas
dicas não paga de novo. Nunca derruba nada: sem chave, sem resposta ou com erro, a transcrição fica como estava e a mesa diz.
Custo: cerca de 32 fichas por segundo de áudio (um filme de 2 min de gravação: menos de US$ 0,02). EDITOR_OUVIDO_CEREBRO=0 desliga;
EDITOR_OUVIDO_MAX_MIN (40) é o teto de minutos por rodada."""
from __future__ import annotations

import base64
import concurrent.futures
import copy
import hashlib
import json
import logging
import os
import pathlib
import re
import subprocess
from difflib import SequenceMatcher

log = logging.getLogger("motor.ouvido")

ALGO = "ouvido-1"
BLOCO_S = 75.0
FOLGA_S = 0.6                  # o bloco começa e termina um pouco fora da fala
CONF_DOIS, CONF_TROCA = 0.9, 0.85
CERTEZA_MIN = 60               # abaixo disso o trecho fica como estava
RITMO_MAX = 6.5                # palavras por segundo: acima disso não é fala, é invenção
SEMELHANCA_MIN = 0.45          # sem nenhuma palavra em comum e abaixo disto: não tem a ver com a transcrição confiante
PRAZO_S = 150.0
PARALELO = 3

INSTRUCAO = (
    "Você é o segundo ouvido de uma ilha de edição brasileira. OUÇA o áudio e escreva, para cada trecho numerado, exatamente o que é "
    "dito, em português do Brasil. O texto que acompanha cada trecho é o RASCUNHO de um transcritor automático que erra em lugar "
    "barulhento: confie no som e no sentido da frase, não no rascunho.\n"
    "Regras:\n"
    "1. Escreva só o que se ouve, na ordem em que se ouve. Nunca complete, resuma, corrija a gramática nem troque a gíria (tá, pra, né). "
    "Só a gagueira some: palavra repetida sem querer (a a galera) escreva uma vez.\n"
    "2. Nome de produto, marca, pessoa e lugar: com a grafia certa (ex.: Bombom Garoto, Coca-Cola, Maggi). Os nomes do contexto têm "
    "prioridade quando o som bate com eles.\n"
    "3. Número e preço em algarismos, como a pessoa disse: «nove e noventa e nove» vira 9,99; «quarenta e nove centavos» vira 49 "
    "centavos; «dez reais» vira 10 reais. Nunca escreva R$. Nunca deduza um preço que não foi dito.\n"
    "4. Outra pessoa, longe do microfone ou atrás da câmera: escreva a fala dela no lugar certo do texto E repita as palavras dela em `fora`.\n"
    "5. `certeza` de 0 a 100: quanto você ouviu com clareza aquele trecho. Trecho sem fala ou que não dá para entender: texto vazio "
    "e certeza baixa. Não invente.\n"
    "6. Responda todos os trechos, um item para cada número."
)
ESQUEMA = {"type": "object", "required": ["trechos"], "properties": {"trechos": {"type": "array", "items": {
    "type": "object", "required": ["n", "texto", "certeza"], "properties": {
        "n": {"type": "integer"}, "texto": {"type": "string"}, "certeza": {"type": "integer"},
        "fora": {"type": "array", "items": {"type": "string"}}}}}}}

INSTRUCAO_VALOR = (
    "Ouça o áudio e escreva todos os números e preços que são ditos, na ordem, em algarismos, como a pessoa disse (9,99 ou 49 centavos "
    "ou 10 reais). Só o que se ouve com clareza; nada de deduzir. Sem número dito: lista vazia.")
ESQUEMA_VALOR = {"type": "object", "required": ["valores"], "properties": {"valores": {"type": "array", "items": {"type": "string"}}}}


def ligado() -> bool:
    return os.environ.get("EDITOR_OUVIDO_CEREBRO", "1").strip() != "0"


def _num_env(nome: str, padrao: float) -> float:
    try:
        return float(os.environ.get(nome, "") or padrao)
    except ValueError:
        return padrao


# ------------------------------------------------------------------ texto (puro)
def _fichas(txt) -> list[str]:
    from motor.etapas.qa.legenda_palavras import fichas
    return fichas(txt)


def _chave(txt) -> str:
    return "".join(_fichas(txt))


def separar(texto: str) -> list[str]:
    """O texto em palavras de legenda; «R$» solto não vira palavra e número com a moeda colada perde a moeda."""
    out = []
    for w in str(texto or "").replace("\n", " ").split():
        w = re.sub(r"^R\$\s*", "", w, flags=re.I)
        if _chave(w):
            out.append(w)
    return out


_PRECO = re.compile(r"(\d+)\s*(?:reais|real)\s*(?:e\s*)?(\d{1,2})(?:\s*centavos)?\b"        # 9 reais e 99 centavos
                    r"|(\d+)\s*centavos?\b"                                                # 49 centavos
                    r"|(\d+)[.,](\d{2})\b(?!\d)"                                            # 9,99
                    r"|(\d{1,3})\s+(\d{2})\b(?!\s*(?:reais|real|%|kg|g|ml|l)\b)"               # 9 99
                    r"|(\d+(?:[.,]\d+)?)", re.I)


def valores(texto: str) -> list[float]:
    """Os números ditos, em ordem, na mesma medida: «9 99», «9,99» e «9 reais e 99 centavos» são 9.99; «49 centavos» é 0.49."""
    t = re.sub(r"\br\$?(?=\s*\d)", " ", str(texto or ""), flags=re.I)
    out = []
    for m in _PRECO.finditer(t):
        a, b, c, d, e, f, g, h = m.groups()
        if a:
            out.append(int(a) + int(b) / 100)
        elif c:
            out.append(int(c) / 100)
        elif d:
            out.append(int(d) + int(e) / 100)
        elif f:
            out.append(int(f) + int(g) / 100)
        else:
            out.append(float(h.replace(",", ".")))
    return [round(x, 3) for x in out]


def _tem_numero(txt) -> bool:
    return any(ch.isdigit() for ch in str(txt or ""))


def _dividir(tokens: list[str], s: float, e: float, conf: float) -> list[list]:
    """`tokens` no intervalo [s, e], cada um com o tempo na proporção das letras."""
    pesos = [max(2, len(_chave(t))) for t in tokens]
    tot, t, out = sum(pesos) or 1, float(s), []
    for tk, p in zip(tokens, pesos):
        f = t + (e - s) * p / tot
        out.append([round(t, 3), round(max(f, t + 0.02), 3), tk, conf])
        t = f
    return out


_MOEDA = frozenset(("reais", "real", "centavos", "centavo"))


def atomos(palavras: list[list]) -> list[dict]:
    """As palavras com o número inteiro numa peça só («9», «99», «reais» ou «R», «49,00»): o preço é comparado pelo VALOR, nunca pela
    metade. [{"k", "w": [palavras]}]; a chave do número é o valor («#9.99»)."""
    ks, out, i = [_chave(w[2]) for w in palavras], [], 0

    def num(j):
        return j < len(ks) and _tem_numero(ks[j])
    while i < len(ks):
        j = i
        if num(i) or (ks[i] == "r" and num(i + 1)):
            j = i + 1
            while j < len(ks) and (num(j) or ks[j] in _MOEDA or (ks[j] == "e" and num(j + 1))):
                j += 1
            w = palavras[i:j]
            out.append({"k": "#" + "|".join(str(v) for v in valores(" ".join(str(x[2]) for x in w))), "w": w})
        else:
            j = i + 1
            out.append({"k": ks[i], "w": palavras[i:j]})
        i = j
    return out


def juntar(seg: dict, texto: str, certeza: float, confirmar=None) -> tuple[dict, list[dict], list[dict]]:
    """O trecho da transcrição com o texto que o segundo ouvido deu. `confirmar(s, e) -> list[float]`: a escuta às cegas dos números de um
    intervalo. -> (segmento novo, trocas [{s, de, para}], dúvidas [{s, de, para, motivo}])."""
    velhas = [list(w) for w in seg.get("palavras") or []]
    novas = separar(texto)
    s0, e0 = float(seg["s"]), float(seg["e"])

    def fica(motivo):
        return seg, [], [{"s": round(s0, 2), "de": str(seg.get("texto") or "")[:200], "para": str(texto or "")[:200], "motivo": motivo}]
    if not novas or not velhas:
        return (seg, [], []) if not novas else fica("trecho sem palavras na transcrição")
    if certeza < CERTEZA_MIN:
        return fica(f"certeza {int(certeza)}")
    if len(novas) > 4 and len(novas) / max(0.3, e0 - s0) > RITMO_MAX:
        return fica("palavras demais para o tempo do trecho")
    confs = [float(w[3]) for w in velhas if len(w) > 3 and w[3] is not None]
    va, vb = atomos(velhas), atomos([[0, 0, t] for t in novas])
    ka, kb = [x["k"] for x in va], [x["k"] for x in vb]
    parec = SequenceMatcher(None, "".join(_chave(w[2]) for w in velhas), "".join(_chave(w) for w in novas), autojunk=False).ratio()
    comuns = {k for k in ka if len(k) >= 3} & set(kb)
    if not comuns and parec < SEMELHANCA_MIN and len(velhas) >= 4 and confs and sum(confs) / len(confs) >= 0.8:
        return fica("não lembra em nada a transcrição")
    out, trocas, duvidas = [], [], []

    def por(atoms):
        return [w for x in atoms for w in x["w"]]
    for op, i1, i2, j1, j2 in SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes():
        if op == "equal":
            for x, y in zip(va[i1:i2], vb[j1:j2]):
                conf = max([CONF_DOIS] + [float(w[3]) for w in x["w"] if len(w) > 3 and w[3] is not None])
                if len(x["w"]) == len(y["w"]):
                    out += [[w[0], w[1], n[2], conf] for w, n in zip(x["w"], y["w"])]
                else:                                           # o mesmo valor escrito de outro jeito
                    out += _dividir([n[2] for n in y["w"]], float(x["w"][0][0]), float(x["w"][-1][1]), conf)
            continue
        antigas, tks = por(va[i1:i2]), [w[2] for w in por(vb[j1:j2])]
        de, para = " ".join(str(w[2]) for w in antigas), " ".join(tks)
        if antigas:
            a, b = float(antigas[0][0]), float(antigas[-1][1])
        else:                                                   # palavra que a transcrição não tinha: o vão entre as vizinhas
            a = float(out[-1][1]) if out else s0
            b = float(va[i1]["w"][0][0]) if i1 < len(va) else e0
            falta = 0.09 * len(tks) - (b - a)
            if falta > 0 and out:                               # sem vão: a palavra de antes cede o fim dela
                cede = min(falta, 0.6 * (out[-1][1] - out[-1][0]))
                a -= cede
                out[-1][1] = round(a, 3)
            b = max(b, a + 0.05 * len(tks))
        if _tem_numero(de) or _tem_numero(para):
            na, nb = valores(de), valores(para)
            ouvidos = confirmar(a - 1.2, b + 1.2) if confirmar else None
            if nb and not (ouvidos and all(v in ouvidos for v in nb)):
                # número em dúvida não fica no texto da fala: nem o diretor, nem a legenda, nem a tela podem usar um preço sem prova
                duvidas.append({"s": round(a, 2), "de": de, "para": para, "motivo": "número sem duas escutas iguais"})
                tks = [w[2] for x in atomos([[0, 0, t] for t in tks]) if not x["k"].startswith("#") for w in x["w"]]
                para = " ".join(tks)
            elif na and not nb:                                 # o segundo ouvido não ouviu número nenhum ali
                if ouvidos and all(v in ouvidos for v in na):
                    out += [[*w[:3], CONF_DOIS] for w in antigas]
                    continue
                duvidas.append({"s": round(a, 2), "de": de, "para": para, "motivo": "número que só a transcrição ouviu"})
        out += _dividir(tks, a, b, CONF_TROCA) if tks else []
        trocas.append({"s": round(a, 2), "e": round(b, 2), "de": de, "para": para})
    if not out:
        return fica("ficou sem palavra")
    ant = -1.0
    for w in out:                                               # os tempos nunca andam para trás
        w[0] = round(max(w[0], ant), 3)
        w[1] = round(max(w[1], w[0] + 0.02), 3)
        ant = w[0]
    return {**seg, "texto": " ".join(w[2] for w in out), "palavras": out}, trocas, duvidas


def achar_fora(seg: dict, falas_fora) -> list[list[float]]:
    """[[s, e]] das palavras do trecho que o segundo ouvido disse serem de quem está fora da câmera."""
    pal = seg.get("palavras") or []
    ks = [_chave(w[2]) for w in pal]
    out = []
    for f in falas_fora or []:
        alvo = [_chave(t) for t in separar(f)]
        n = len(alvo)
        i = next((i for i in range(len(ks) - n + 1) if n and ks[i:i + n] == alvo), None)
        if i is not None:
            out.append([round(float(pal[i][0]), 3), round(float(pal[i + n - 1][1]), 3)])
    return sorted(out)


def blocos(segs: list[dict], teto: float = BLOCO_S) -> list[list[int]]:
    out: list[list[int]] = []
    for i, s in enumerate(segs):
        if not str(s.get("texto") or "").strip() or not s.get("palavras"):
            continue
        if out and float(s["e"]) - float(segs[out[-1][0]]["s"]) <= teto:
            out[-1].append(i)
        else:
            out.append([i])
    return out


# ------------------------------------------------------------------ o áudio e a chamada
def recorte(wav: pathlib.Path, t0: float, t1: float) -> bytes:
    t0 = max(0.0, t0)
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{t0:.3f}", "-t", f"{max(0.3, t1 - t0):.3f}", "-i", str(wav), "-vn",
                        "-ac", "1", "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", "pipe:1"], capture_output=True, timeout=120)
    if r.returncode or not r.stdout:
        raise RuntimeError("recorte do áudio falhou: " + r.stderr.decode("utf-8", "replace")[-200:])
    return r.stdout


class Gemini:
    """`perguntar(instrucao, partes, esquema) -> dict`, com o gasto no livro (`registrar(uso)`)."""

    def __init__(self, cfg, registrar=None):
        from motor.cerebro.gemini_vertex import CerebroGemini
        self.g, self.registrar = CerebroGemini(cfg), registrar or (lambda uso: None)

    def __call__(self, instr: str, partes: list, esquema: dict) -> dict:
        from motor.cerebro.anthropic_api import contrato_texto
        from motor.cerebro.gemini_vertex import _json
        partes = [*partes, "Responda APENAS com um objeto JSON que cumpra este contrato:\n" + contrato_texto(esquema)]
        try:
            t, uso = self.g._gerar_pensando(instr, partes, max_saida=24000, json_saida=True, prazo_s=PRAZO_S)
        except Exception as e:
            if isinstance(getattr(e, "uso_pago", None), dict):
                self.registrar(e.uso_pago)
            raise
        self.registrar(uso)
        return json.loads(_json(t))


def _som(mp3: bytes) -> dict:
    return {"inline_data": {"mime_type": "audio/mp3", "data": base64.standard_b64encode(mp3).decode()}}


def ouvir_transcricao(wav, tr: dict, perguntar, dicas: list[str] | None = None, contexto: str = "", cortar=recorte) -> dict:
    """A transcrição corrigida pelo segundo ouvido (dicionário novo, com `ouvido`). Bloco que falha fica como estava; todos falhando,
    levanta o último erro."""
    segs = copy.deepcopy(tr.get("segmentos") or [])
    trocas, duvidas, fora, falhas, feitos = [], [], [], [], 0
    cab = ("Contexto do vídeo: " + contexto.strip()[:600] + "\n" if contexto.strip() else "") + (
        "Nomes que podem aparecer: " + ", ".join(dicas) + ".\n" if dicas else "")

    def confirmar(a, b):
        try:
            r = perguntar(INSTRUCAO_VALOR, [_som(cortar(wav, a, b))], ESQUEMA_VALOR)
            return [v for x in r.get("valores") or [] for v in valores(str(x))]
        except Exception as e:  # noqa: BLE001 - sem a segunda escuta o número fica em dúvida
            log.warning("escuta às cegas falhou: %s", e)
            return None

    def um(ids):
        t0 = max(0.0, float(segs[ids[0]]["s"]) - FOLGA_S)
        t1 = float(segs[ids[-1]]["e"]) + FOLGA_S
        linhas = [f"#{k} [{float(segs[i]['s']) - t0:.1f} s a {float(segs[i]['e']) - t0:.1f} s] {segs[i]['texto']}" for k, i in enumerate(ids, 1)]
        r = perguntar(INSTRUCAO, [_som(cortar(wav, t0, t1)), cab + "Trechos (tempo dentro deste áudio) com o rascunho:\n" + "\n".join(linhas)], ESQUEMA)
        res = {}
        for it in r.get("trechos") or []:
            try:
                n = int(it.get("n"))
            except (TypeError, ValueError, AttributeError):
                continue
            if 1 <= n <= len(ids) and n not in res:
                res[n] = it
        out = []
        for n, it in res.items():
            i = ids[n - 1]
            novo, tc, dv = juntar(segs[i], str(it.get("texto") or ""), float(it.get("certeza") or 0), confirmar)
            out.append((i, novo, tc, dv, achar_fora(novo, it.get("fora"))))
        return out
    lotes = blocos(segs)
    with concurrent.futures.ThreadPoolExecutor(max_workers=PARALELO) as ex:
        for fut in [ex.submit(um, ids) for ids in lotes]:
            try:
                res = fut.result()
            except Exception as e:  # noqa: BLE001 - o bloco fica como a transcrição deu
                falhas.append(e)
                continue
            feitos += 1
            for i, novo, tc, dv, fr in res:
                segs[i] = novo
                trocas += tc
                duvidas += dv
                fora += fr
    if lotes and not feitos:
        raise falhas[-1]
    base = {k: v for k, v in tr.items() if k not in ("alinhamento", "ouvido")}
    return {**base, "segmentos": segs, "ouvido": {"algo": ALGO, "entrada": hash_entrada(tr), "trocas": sorted(trocas, key=lambda x: x["s"])[:400],
                                                  "duvidas": sorted(duvidas, key=lambda x: x["s"])[:200], "fora": sorted(fora)[:200],
                                                  "blocos": len(lotes), "falhas": len(falhas)}}


def hash_entrada(tr: dict) -> str:
    from motor.etapas.escuta import hash_cru
    return hash_cru({k: v for k, v in (tr or {}).items() if k != "ouvido"})


def assinatura(tr: dict, dicas: list[str] | None) -> str:
    return hashlib.sha256(json.dumps([ALGO, hash_entrada(tr), list(dicas or [])], ensure_ascii=False).encode()).hexdigest()[:24]


def feito(tr: dict | None) -> bool:
    return ((tr or {}).get("ouvido") or {}).get("algo") == ALGO


# ------------------------------------------------------------------ o passo
def ouvir(arm, p: str, analises: list[dict], cfg, *, dicas=None, contexto: str = "", perguntar=None, progresso=None) -> dict:
    """`catalogo.ouvido`: corrige `analise.json` de cada gravação com fala, no lugar. -> relatório
    {"estado": "desligado"|"sem_fala"|"pronto"|"queda", "videos", "feitos", "do_cache", "trocas", "duvidas", "fora_do_teto", "frase"}."""
    from motor.cerebro import gemini_vertex as G
    from motor.etapas import analise as A
    base = {"videos": 0, "feitos": 0, "do_cache": 0, "trocas": 0, "duvidas": 0, "fora_do_teto": 0, "frase": None}
    if not ligado() or (perguntar is None and not G.disponivel()):
        return {**base, "estado": "desligado"}
    alvos = [a for a in analises if (a.get("derivados") or {}).get("audio_wav")
             and any(s.get("palavras") for s in (a.get("transcricao") or {}).get("segmentos") or [])]
    if not alvos:
        return {**base, "estado": "sem_fala"}
    rel = {**base, "videos": len(alvos)}
    if perguntar is None:
        from motor.cerebro import gastos
        perguntar = Gemini(cfg, lambda uso: gastos.registrar(cfg, "ouvido", uso or {}, projeto=p, servico="google", ref=f"derivados/{p}#ouvido"))
    resta, ultimo = 60.0 * _num_env("EDITOR_OUVIDO_MAX_MIN", 40.0), None
    for n, an in enumerate(alvos, 1):
        aid, tr = an["arquivo"]["id"], an["transcricao"]
        if feito(tr):
            rel["feitos"] += 1
            rel["do_cache"] += 1
            continue
        arq, sig = f"derivados/{p}/{aid}/ouvido_cerebro.json", assinatura(tr, dicas)
        guardado = arm.ler_json(arq, padrao={}) if arm.existe(arq) else {}
        if guardado.get("assinatura") == sig and isinstance(guardado.get("transcricao"), dict):
            nova = guardado["transcricao"]
            rel["do_cache"] += 1
        else:
            seg = sum(float(s["e"]) - float(s["s"]) for s in tr["segmentos"])
            if seg > resta:
                rel["fora_do_teto"] += 1
                continue
            if progresso:
                progresso(f"Ouvindo com atenção o vídeo {n} de {len(alvos)}", (n - 1) / len(alvos))
            try:
                nova = ouvir_transcricao(arm.caminho(an["derivados"]["audio_wav"]), tr, perguntar, dicas, contexto)
            except Exception as e:  # noqa: BLE001 - sem o segundo ouvido vale a transcrição de sempre
                ultimo = e
                log.warning("segundo ouvido falhou em %s/%s: %s: %s", p, aid, type(e).__name__, str(e)[:200])
                continue
            resta -= seg
            if not nova["ouvido"]["falhas"]:                    # bloco que falhou: a próxima rodada tenta de novo
                arm.gravar_json(arq, {"assinatura": sig, "entrada": tr, "transcricao": nova})
        obj = {**an, "transcricao": nova}
        A.validar_analise(obj)
        arm.gravar_json(f"derivados/{p}/{aid}/analise.json", obj)
        an.clear()
        an.update(obj)
        rel["feitos"] += 1
        rel["trocas"] += len(nova["ouvido"]["trocas"])
        rel["duvidas"] += len(nova["ouvido"]["duvidas"])
    if not rel["feitos"]:
        return {**rel, "estado": "queda", "frase": "O segundo ouvido não respondeu agora; segui com a transcrição que já havia."
                if ultimo else "O material passou do teto do segundo ouvido; segui com a transcrição que já havia."}
    return {**rel, "estado": "pronto"}


def achado(rel: dict) -> str:
    if rel.get("frase"):
        return rel["frase"]
    n = rel.get("trocas") or 0
    txt = f"O Gemini ouviu {rel.get('feitos')} de {rel.get('videos')} gravação(ões): {n} correção(ões) no texto da fala"
    return txt + (f"; {rel['duvidas']} ponto(s) em dúvida" if rel.get("duvidas") else "")


def _aid(edl: dict, fid: str) -> tuple[str, str] | None:
    m = re.match(r"^derivados/([^/]+)/([^/]+)/[^/]+$", str(((edl.get("fontes") or {}).get(fid) or {}).get("audio") or ""))
    return (m.group(1), m.group(2)) if m else None


def garantir(edl: dict, cfg, arm=None, *, dicas=None, perguntar=None) -> dict:
    """As gravações que a voz deste filme usa, ouvidas pelo segundo ouvido (as que ainda não foram), com o alinhamento palavra a palavra
    refeito. Nunca levanta. -> {fonte: True se a análise dela já tem o segundo ouvido}."""
    out: dict[str, bool] = {}
    try:
        if arm is None:
            from motor.etapas.armazem_b import Armazem
            from motor.provedores import provedor
            arm = Armazem(dados=getattr(cfg, "dados", None), provedor=provedor("armazenamento", cfg))
        por_projeto: dict[str, list] = {}
        for fid in sorted({v.get("fonte") for v in edl.get("voz") or [] if v.get("fonte")}):
            x = _aid(edl, fid)
            if not x or not arm.existe(f"derivados/{x[0]}/{x[1]}/analise.json"):
                continue
            an = arm.ler_json(f"derivados/{x[0]}/{x[1]}/analise.json")
            out[fid] = feito(an.get("transcricao"))
            if not out[fid]:
                por_projeto.setdefault(x[0], []).append((fid, an))
        for p, itens in por_projeto.items():
            nomes = list(dicas or [])
            nomes += [n for n in (edl.get("origem") or {}).get("legenda_nomes") or [] if isinstance(n, str) and n not in nomes][:40]
            r = ouvir(arm, p, [a for _, a in itens], cfg, dicas=nomes, perguntar=perguntar)
            if r["estado"] != "pronto":
                continue
            novos = [a for _, a in itens if feito(a.get("transcricao"))]
            try:
                from motor.etapas import escuta
                escuta.alinhar(arm, p, novos, cfg)
            except Exception as e:  # noqa: BLE001 - sem alinhar ficam os tempos na proporção das letras
                log.warning("alinhamento depois do segundo ouvido falhou: %s", e)
            for fid, a in itens:
                out[fid] = feito(a.get("transcricao"))
    except Exception as e:  # noqa: BLE001 - o segundo ouvido nunca derruba a conferência
        log.warning("segundo ouvido na conferência falhou: %s: %s", type(e).__name__, str(e)[:200])
    return out
