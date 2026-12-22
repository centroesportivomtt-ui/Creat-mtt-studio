"""Leitura RICA da cena e da fala no MESMO passe do Gemini (22/12, pedido do dono: "interpretação principalmente. Busque as
melhores ferramentas que interpretam cenas, vídeo, emoções").

O levantamento de 22/12 manteve o Gemini com vídeo e áudio como leitor principal: nada que rode no nosso servidor ouve a fala em
português e vê a cena ao mesmo tempo. O que faltava era PEDIR mais dele: o vídeo já está pago, e o mesmo JSON passa a trazer, por
momento, a ação, o produto e se ele aparece, o texto legível, quem está falando, para onde se olha/aponta, se serve de imagem de
apoio, o som da cena e o papel no corte; e, por fala, a ideia, a ênfase, a emoção, a função e duas imagens de apoio.

Aqui ficam as peças puras (sem rede), usadas pelo visao_vertex.py: o texto do pedido, a leitura do JSON (inteiro, com campo
faltando ou cortado no meio), a normalização e a conta de quantos quadros por segundo cada bloco leva.

QUADROS POR SEGUNDO (documentação do Vertex lida em 22/12/2026, docs/multimodal/video-understanding e model-reference/inference):
`videoMetadata.fps` vai na mesma parte do vídeo, vale para inlineData e fileData, aceita de >0 a 24, padrão 1, e "never
upsamples above the source video's native frame rate" (o proxy tem 4 fps: 4 é o máximo útil). Cada quadro custa 70 fichas
(resolução média) ou 280 (alta) mais 5 do carimbo de tempo; o áudio, 32 por segundo. Acima de 1 fps os tempos podem voltar em
MM:SS.sss (visao_vertex._segundos já lê).

CONTA DO CUSTO POR MINUTO DE FONTE (Gemini 3.1 Pro, US$ 2/M entrada e US$ 12/M saída, pensamento incluído):
  hoje, bloco normal: (75+32)*60 = 6.420 fichas de entrada + ~2.500 de saída -> 0,0128 + 0,0300 = US$ 0,043/min
  hoje, bloco close:  (285+32)*60 = 19.020 + ~2.500                           -> 0,0380 + 0,0300 = US$ 0,068/min
  (conferência: o projeto real de 60,3 min custou US$ 4,33 na leitura, com repetições e três modelos: US$ 0,072/min)
  leitura rica: +~1.200 fichas de saída/min (SAIDA_RICA) e +~600 de pedido/min (SISTEMA_RICO), a 1 fps:
  normal 0,0140 + 0,0444 = US$ 0,058/min (1,36x); close 0,0392 + 0,0444 = US$ 0,084/min (1,23x)
  O que sobra até 1,6x (TETO_CUSTO) vira quadro por segundo onde há ação rápida. O teto vale para o ARQUIVO inteiro: bloco
  parado fica em 1 fps e a sobra dele vai para o bloco com ação, que pode chegar a 4 fps."""
from __future__ import annotations

import json
import re
import subprocess

VERSAO_LEITURA = "leitura-2"      # marca a análise que tem os campos ricos; sem ela o catálogo sai igual ao de antes

PAPEIS = ("gancho", "prova", "reacao", "transicao", "respiro")
FUNCOES = ("piada", "promessa", "prova", "preco", "chamada")

PEDIDO_RICO = (
    " LEITURA RICA (no MESMO JSON; OMITA o campo quando não houver o que dizer, nunca escreva vazio, null nem «nenhum»). "
    "Em cada momento, além dos campos de sempre: "
    "\"acao\": o que acontece, verbo + objeto, até 6 palavras («corta a picanha na tábua»); "
    "\"produto\": o produto ou objeto principal citado ou mostrado; \"aparece\": true se ele está VISÍVEL na imagem, false se só é falado; "
    "\"texto_tela\": texto que dá para LER na imagem (placa, preço, rótulo), copiado letra por letra, até 8 palavras; ilegível = omita; "
    "\"fala_de\": de quem é a BOCA que se vê falando (nome da equipe ou função); se a voz vem de fora da imagem, \"fora\"; sem fala, omita; "
    "\"ponto\": {\"x\":0-1,\"y\":0-1}, o CENTRO do produto na imagem na metade do momento (0,0 = canto de cima à esquerda), só com aparece true; "
    "\"mira\": {\"x\":0-1,\"y\":0-1}, o ponto da imagem para onde a pessoa olha ou aponta, na mesma escala, só quando for claro; "
    "\"apoio\": 0 a 3, o quanto serve de imagem de apoio por cima de outra fala (3 = mostra bem o produto, as mãos ou o lugar, SEM rosto falando; "
    "0 = rosto falando ou imagem ruim); \"som\": som característico da cena em até 3 palavras (chiado da chapa, faca na tábua, multidão); "
    "\"papel\": um de gancho|prova|reacao|transicao|respiro, só quando for claro. "
    "Depois de momentos, \"falas\":[...]: uma por frase COMPLETA que pode entrar no filme (pule conversa de bastidor e frase sem sentido; até 7 por "
    "minuto), cada uma {\"n\":\"3-5\" (os números # da transcrição que ela cobre), \"t0\":s, \"t1\":s, \"ideia\": a ideia central em até 8 palavras, "
    "\"enfase\": UMA palavra dita na frase, a que a voz mais destaca, \"emocao\":\"estado·energia N\" pelo TOM da voz, "
    "\"virada\":«de tensão para humor em \"palavra\"» só se a emoção muda dentro da frase, "
    "\"funcao\": um de piada|promessa|prova|preco|chamada, só se for, "
    "\"apoio\":[duas imagens CONCRETAS e filmáveis para cobrir esta frase, {\"pt\":\"picanha chiando na brasa\",\"en\":\"picanha sizzling on grill\","
    "\"em\":s}]}; em cada apoio, \"em\" é o segundo DESTE trecho em que essa imagem aparece de verdade; se não aparece, omita \"em\". "
    "Nada de imagem abstrata (sucesso, qualidade): coisa, lugar, mão, gesto. "
    "Por fim \"musica\":{\"genero\":..,\"instrumentos\":..,\"bpm\":número,\"clima\":..}: a trilha instrumental que combina com este trecho. "
    "A ordem das chaves é: resumo, pessoas, camera, serve_para, musica, momentos, falas."
)


# ---------------------------------------------------------------- JSON inteiro, com campo faltando ou cortado
def _objetos(texto: str, ini: int, fim: int, chaves: tuple[str, ...]) -> list[dict]:
    """Os objetos completos entre `ini` e `fim`; o que estiver quebrado no meio é pulado (cada um é lido sozinho)."""
    dec, out, i = json.JSONDecoder(strict=False), [], ini
    while True:
        i = texto.find("{", i, fim)
        if i < 0:
            return out
        try:
            obj, j = dec.raw_decode(texto, i)
        except ValueError:
            i += 1
            continue
        if isinstance(obj, dict) and any(k in obj for k in chaves):
            out.append(obj)
        i = j


def ler_resposta(texto: str) -> tuple[dict | None, bool]:
    """(resposta, foi consertada?). Resposta cortada no meio (saída estourou) ou com um item quebrado: aproveita os momentos e as
    falas que vieram inteiros. A chamada já foi paga; antes ela ia para o lixo e o bloco era lido (e pago) de novo por quadros."""
    from motor.cerebro.gemini_vertex import _json
    try:
        d = json.loads(_json(texto), strict=False)
        return (d, False) if isinstance(d, dict) else (None, False)
    except ValueError:
        pass
    t = texto or ""
    m = re.search(r'"momentos"\s*:\s*\[', t)
    if not m:
        return None, False
    f = re.search(r'"falas"\s*:\s*\[', t[m.end():])
    corte = m.end() + f.start() if f else len(t)
    momentos = _objetos(t, m.end(), corte, ("t0",))
    if not momentos:
        return None, False
    d: dict = {"momentos": momentos, "falas": _objetos(t, m.end() + f.end(), len(t), ("ideia", "enfase")) if f else []}
    for k in ("resumo", "pessoas", "camera", "serve_para"):
        c = re.search(rf'"{k}"\s*:\s*("(?:[^"\\]|\\.)*")', t[:m.start()])
        if c:
            try:
                d[k] = json.loads(c.group(1), strict=False)
            except ValueError:
                pass
    return d, True


# ---------------------------------------------------------------- normalização
_NADA = {"", "-", "nenhum", "nenhuma", "null", "none", "n/a", "nada", "omitir", "sem texto", "ilegivel", "ilegível", "vazio"}


def _txt(x, palavras: int, letras: int) -> str | None:
    """Texto curto numa linha só (o catálogo é uma linha por item), sem os «nenhum» que o modelo escreve em vez de omitir."""
    if isinstance(x, (list, tuple)):
        x = ", ".join(str(i) for i in x)
    if not isinstance(x, (str, int, float)) or isinstance(x, bool):
        return None
    s = " ".join(" ".join(str(x).split()).split()[:palavras])[:letras].strip()
    return None if s.lower() in _NADA else s


def _opcao(x, opcoes: tuple[str, ...]) -> str | None:
    from unicodedata import category, normalize
    s = "".join(c for c in normalize("NFD", str(x or "").strip().lower()) if category(c) != "Mn")
    return s if s in opcoes else None


def _bool(x) -> bool | None:
    if isinstance(x, bool):
        return x
    return {"true": True, "sim": True, "false": False, "nao": False, "não": False}.get(str(x).strip().lower())


def _numero(x) -> float | None:
    if isinstance(x, bool):
        return None
    try:
        v = float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) < 1e9 else None


def ponto(x) -> list[float] | None:
    """{"x","y"} em fração do quadro em pé. O Gemini às vezes devolve na escala 0-1000 dele: volta para fração. Fora disso, nada."""
    if not isinstance(x, dict):
        return None
    a, b = _numero(x.get("x")), _numero(x.get("y"))
    if a is None or b is None:
        return None
    if max(a, b) > 1.0:
        if max(a, b) <= 1.05 or max(a, b) > 1000:
            return None
        a, b = a / 1000.0, b / 1000.0
    return [round(a, 3), round(b, 3)] if a >= 0 and b >= 0 else None


def momento_rico(m: dict) -> dict:
    """Só os campos novos que vieram preenchidos e fazem sentido (campo ausente = não sabemos, nunca um valor inventado)."""
    out: dict = {}
    for k, (p, n) in {"acao": (8, 60), "produto": (5, 40), "texto_tela": (10, 60), "fala_de": (4, 30), "som": (4, 30)}.items():
        v = _txt(m.get(k), p, n)
        if v:
            out[k] = v
    if out.get("produto"):
        ap = _bool(m.get("aparece"))
        if ap is not None:
            out["aparece"] = ap
        c = ponto(m.get("ponto"))
        if c and ap is not False:                        # produto só falado não tem lugar na imagem
            out["ponto"] = c
    p = ponto(m.get("mira"))
    if p:
        out["mira"] = p
    n = _numero(m.get("apoio"))
    if n is not None and 0 <= n <= 3:
        out["apoio"] = int(round(n))
    papel = _opcao(m.get("papel"), PAPEIS)
    if papel:
        out["papel"] = papel
    return out


def completar_momento(m: dict) -> dict:
    """Campo de sempre faltando não derruba mais a leitura inteira (antes um momento sem `tipo` jogava fora o que foi pago)."""
    nota = _numero(m.get("nota"))
    return {**m, "tipo": _txt(m.get("tipo"), 3, 30) or "outro", "desc": m.get("desc") or m.get("acao") or "",
            "nota": int(max(1, min(5, round(nota)))) if nota is not None else 3}


MOMENTOS_MIN = 90             # o teto de sempre por arquivo
FICHAS_MOMENTO = 30           # uma linha M.. do catálogo com a emoção


def teto_momentos(orcamento: int | None = None) -> int:
    """Quantos momentos de UM arquivo cabem em metade do catálogo (a outra metade é das falas)."""
    import os
    return max(MOMENTOS_MIN, int((orcamento or int(os.environ.get("EDITOR_ORCAMENTO_ENTRADA") or 15000)) * 0.5 / FICHAS_MOMENTO))


def podar(momentos: list[dict], teto: int) -> list[dict]:
    """Arquivo longo com momentos demais: saem os de nota menor. No empate da última nota que entra, ficam os AUGE e depois os espalhados
    por igual no tempo (cortar pela ordem jogava fora o fim da gravação). Devolve na ordem do tempo."""
    if len(momentos) <= teto:
        return momentos
    ficam: list[int] = []
    for nota in sorted({m["nota"] for m in momentos}, reverse=True):
        grupo = [i for i, m in enumerate(momentos) if m["nota"] == nota]
        vagas = teto - len(ficam)
        if len(grupo) > vagas:
            auges = [i for i in grupo if str(momentos[i].get("emocao") or "").upper().startswith("AUGE")][:vagas]
            resto, k = [i for i in grupo if i not in set(auges)], vagas - len(auges)
            ficam += auges + [resto[int((j + 0.5) * len(resto) / k)] for j in range(k)]
            break
        ficam += grupo
    return sorted((momentos[i] for i in ficam), key=lambda m: (m["t0"], m["t1"]))


def _faixa_n(x, segs: list[dict]) -> tuple[float, float] | None:
    """«3-5» (números # da transcrição que foi no pedido) -> tempo exato da fala na fonte."""
    ns = [int(v) for v in re.findall(r"\d+", ",".join(map(str, x)) if isinstance(x, list) else str(x if x is not None else ""))]
    if not ns or min(ns) < 1 or max(ns) > len(segs) or max(ns) - min(ns) > 12:
        return None
    return float(segs[min(ns) - 1]["s"]), float(segs[max(ns) - 1]["e"])


def falas_ricas(brutas, segs: list[dict], t0: float, t1: float, para_fonte) -> list[dict]:
    """As leituras de fala do bloco no relógio da FONTE. O número da transcrição vale mais que o segundo que o modelo deu; sem os
    dois, a leitura é descartada (não há onde pôr)."""
    out = []
    for f in brutas if isinstance(brutas, list) else []:
        if not isinstance(f, dict):
            continue
        faixa = _faixa_n(f.get("n"), segs)
        if faixa is None or not (t0 - 1 <= faixa[0] and faixa[1] <= t1 + 15):
            v = para_fonte([{"t0": f.get("t0"), "t1": f.get("t1")}], t0, t1)
            if not v:
                continue
            faixa = (v[0]["t0"], v[0]["t1"])
        item: dict = {"t0": round(faixa[0], 2), "t1": round(faixa[1], 2)}
        for k, (p, n) in {"ideia": (8, 80), "enfase": (3, 40), "emocao": (6, 50), "virada": (10, 80)}.items():
            v = _txt(f.get(k), p, n)
            if v:
                item[k] = v
        fn = _opcao(f.get("funcao"), FUNCOES)
        if fn:
            item["funcao"] = fn
        apoio = []
        for a in f.get("apoio") if isinstance(f.get("apoio"), list) else []:
            a = {"pt": a} if isinstance(a, str) else a
            pt = _txt(a.get("pt"), 8, 60) if isinstance(a, dict) else None
            if not pt:
                continue
            x = {"pt": pt}
            en = _txt(a.get("en"), 8, 60)
            if en:
                x["en"] = en
            if a.get("em") is not None:
                em = para_fonte([{"t0": a["em"], "t1": _mais(a["em"])}], t0, t1)
                if em:
                    x["em"] = em[0]["t0"]
            apoio.append(x)
        if apoio:
            item["apoio"] = apoio[:2]
        if len(item) > 2:
            out.append(item)
    return out


def _mais(x):
    from motor.provedores.visao_vertex import _segundos
    try:
        return _segundos(x) + 1.0
    except (TypeError, ValueError):
        return None


def musica_do_trecho(x) -> dict | None:
    if not isinstance(x, dict):
        return None
    out = {k: v for k, v in (("genero", _txt(x.get("genero"), 5, 40)), ("instrumentos", _txt(x.get("instrumentos"), 10, 80)),
                             ("clima", _txt(x.get("clima"), 6, 50))) if v}
    bpm = _numero(x.get("bpm"))
    if bpm is not None and 50 <= bpm <= 190:
        out["bpm"] = int(round(bpm))
    return out or None


# ---------------------------------------------------------------- quadros por segundo por bloco
FICHAS_QUADRO = {"MEDIA_RESOLUTION_HIGH": 280, "MEDIA_RESOLUTION_MEDIUM": 70}
FICHAS_CARIMBO = 5
FICHAS_AUDIO_S = 32
SAIDA_HOJE = 2500           # fichas de saída por minuto de fonte antes da leitura rica (6 a 11 mil por bloco de ~3 min, pensamento junto)
SAIDA_RICA = 1200           # o que a leitura rica acrescenta por minuto: o exemplo de tests/leitura_exemplo.py dá ~600; o dobro cobre mais falas e pensamento
SISTEMA_RICO = 600          # o pedido maior e os # da transcrição, por minuto
PESO_SAIDA = 5              # 1 ficha de saída vale 5 de entrada (3.1 Pro 6x, Gemini 4 e Flash 5x; o menor deixa a conta mais apertada)
TETO_CUSTO = 1.6            # nunca passa de 1,6x o custo de antes por minuto (combinado de 22/12)
FPS_BASE, FPS_MAX = 1.0, 4.0
TETO_FICHAS_BLOCO = 180_000 # acima de 200 mil fichas no pedido o 3.1 Pro dobra de preço
ACAO_PIXELS = 0.15          # segundo com 15%+ da imagem mudando entre quadros vizinhos (4 fps) = ação rápida


def fichas_minuto(res: str, fps: float = 1.0, rica: bool = True) -> float:
    """Custo de um minuto de fonte em «fichas de entrada» (a saída entra com o peso do preço dela)."""
    ent = 60.0 * ((FICHAS_QUADRO.get(res, 70) + FICHAS_CARIMBO) * fps + FICHAS_AUDIO_S)
    return ent + PESO_SAIDA * SAIDA_HOJE + ((SISTEMA_RICO + PESO_SAIDA * SAIDA_RICA) if rica else 0.0)


def acao(clip, fps: float = FPS_MAX) -> float:
    """Fração (0 a 1) dos segundos do proxy com ação rápida: mão, faca, gente passando, câmera andando. Medido no próprio proxy
    reduzido a 64x64 (o tremor de mão quase some nessa escala). Medido em 22/12 no material local: pessoa falando parada muda ~7%
    da imagem, andar pela loja ~50%."""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(clip), "-an", "-vf", "scale=64:64:flags=area,format=gray",
                        "-f", "rawvideo", "pipe:"], capture_output=True, timeout=300)
    q = np.frombuffer(r.stdout[: len(r.stdout) // 4096 * 4096], np.uint8).reshape(-1, 64, 64).astype(np.int16)
    if len(q) < 3:
        return 0.0
    muda = (np.abs(np.diff(q, axis=0)) > 16).mean(axis=(1, 2))
    n = max(1, int(round(fps)))
    seg = [float(np.median(muda[i:i + n])) for i in range(0, len(muda), n)]
    return round(float(np.mean([s >= ACAO_PIXELS for s in seg])), 3)


def sobra(blocos: list[tuple[float, str, float]], fps: list[float], credito: float = 0.0) -> float:
    """O que ainda cabe até TETO_CUSTO depois destes blocos, somado ao que já sobrava (em fichas de entrada)."""
    return credito + sum(d / 60 * (TETO_CUSTO * fichas_minuto(r, 1.0, False) - fichas_minuto(r, f, True)) for (d, r, _), f in zip(blocos, fps))


def planejar_fps(blocos: list[tuple[float, str, float]], credito: float = 0.0) -> list[float]:
    """[(segundos, resolução, fração de ação)] -> quadros por segundo de cada bloco, com a soma dentro de TETO_CUSTO.
    Quem tem ação pede até 4 fps; se a soma não cabe, todos descem na mesma proporção. `credito`: a sobra dos blocos já lidos."""
    if not blocos:
        return []
    quer = [FPS_BASE + (FPS_MAX - FPS_BASE) * max(0.0, min(1.0, a)) for _, _, a in blocos]
    folga = sobra(blocos, [FPS_BASE] * len(blocos), credito)
    extra = sum(d / 60 * (fichas_minuto(r, f) - fichas_minuto(r, 1.0)) for (d, r, _), f in zip(blocos, quer))
    k = 1.0 if extra <= max(0.0, folga) else max(0.0, folga) / extra
    out = []
    for (d, r, _), f in zip(blocos, quer):
        teto = (TETO_FICHAS_BLOCO / max(1.0, d) - FICHAS_AUDIO_S) / (FICHAS_QUADRO.get(r, 70) + FICHAS_CARIMBO)
        v = int(min(FPS_BASE + k * (f - FPS_BASE), teto, FPS_MAX) * 10 + 1e-6) / 10     # para baixo: nunca passa do teto por arredondar
        out.append(v if v >= 1.2 else FPS_BASE)
    return out
