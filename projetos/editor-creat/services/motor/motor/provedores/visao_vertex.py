"""Visão com Gemini pelo Vertex (crédito do Google do dono): o editor passa a ENXERGAR e OUVIR o que tem em cada cena.

Pedido do Marcos (30/11): o corte tinha rosto sem nexo e nunca mostrava o produto que a fala citava. O catálogo só dizia «b-roll nota 3».
01/12 (estudo da casa, docs/stack-ferramentas-2026.md, item "Visão"; o dono reclamou que a "interpretação de cenas e de falas dos
momentos" estava fraca): a visão deixa de ler quadros parados (1 a cada ~6 s) e passa a mandar o VÍDEO COM ÁUDIO. Cada arquivo vira
blocos de 2 a 5 min; cada bloco vira um proxy leve (480p, ou 720p nos blocos de close/tela) feito com ffmpeg, enviado inline. O modelo
vê a ação, ouve a fala em pt-BR (riso, tom, aplauso) e devolve os momentos com QUEM / O QUE / produto / lugar e a emoção
«estado·energia N·detalhe», com «AUGE:» no ponto mais forte. Os tempos voltam no relógio do BLOCO e aqui somamos o início do bloco:
o catálogo recebe tempo da FONTE.

Caminho antigo (quadros parados, janelas de 6 min) continua como queda segura: sem arquivo de vídeo no contexto, ffmpeg que falha,
proxy acima do limite ou API que recusa o vídeo -> aquele bloco é lido pelos quadros. Qualquer falha geral cai nos momentos
heurísticos: a leitura nunca para por causa da visão.

COMO MANDAR VÍDEO NO VERTEX (conferido em 01/12/2026 na documentação pública, docs.cloud.google.com/vertex-ai/generative-ai/docs/
multimodal/video-understanding):
- inline_data: até 256 MB por anexo nos Gemini 3 em diante; o pedido inteiro até 500 MiB (base64 soma ~33%). gs:// até 2 GiB (exige
  balde no projeto; a chave expressa EDITOR_VERTEX_KEY não tem balde), URL https só até 15 MiB. Por isso: inline, proxy pequeno.
- vídeo com áudio: até ~45 min por vídeo nos Gemini 3.x; amostragem padrão de 1 quadro/s; "um vídeo por pedido, vídeo antes do texto".
- media_resolution por parte (Part.mediaResolution.level, só Gemini 3+): LOW/MEDIUM = 70 tokens por quadro, HIGH = 280 tokens por quadro.
  Áudio: 32 tokens por segundo (ai.google.dev/gemini-api/docs/tokens, conferido 01/12/2026).
CUSTO (Vertex, tabela de preços em cloud.google.com/vertex-ai/generative-ai/pricing, 01/12/2026): entrada de vídeo e áudio tem o MESMO
preço do texto no Gemini 3.1 Pro (US$ 2/M até 200k tokens no pedido; US$ 12/M na saída, pensamento incluído). Por minuto de fonte, só a entrada:
  bloco normal (70+32 = 102 tok/s)   ->  6.120 tokens/min -> US$ 0,012/min no 3.1 Pro (0,024 no 4 Argon a US$ 4/M; 0,0046 no 3.8 Flash)
  bloco de close (280+32 = 312 tok/s) -> 18.720 tokens/min -> US$ 0,037/min no 3.1 Pro (0,075 no 4 Argon)
  Saída: ~6 a 11 mil tokens por bloco com o pensamento (US$ 0,07 a 0,13 no 3.1 Pro).
  Vídeo de 10 min (3 blocos de 200 s): ~US$ 0,35 a 0,55 sem close; ~US$ 0,60 a 0,80 todo em close (3.1 Pro).
  Comparação: o caminho antigo mandava 100 quadros por 10 min a 1.120 tokens cada (imagem no Gemini 3, resolução padrão alta, página media-resolution) = 112k tokens, ~US$ 0,22 de
  entrada: o vídeo com áudio custa o mesmo ou menos na entrada e ainda ouve a fala.
  Bloco de até 300 s com close fica em ~94k tokens: sempre abaixo dos 200k em que o preço dobra.
O custo real de cada chamada sai do usageMetadata (promptTokenCount) e vai para o livro de gastos por PRECOS_GEMINI."""
from __future__ import annotations

import base64
import json
import logging
import math
import os
import pathlib
import subprocess
import tempfile

from motor.cerebro.gemini_vertex import CerebroGemini, _json
from motor.provedores.visao_claude import normalizar_saida
from motor.provedores.visao_local import momentos_heuristicos

log = logging.getLogger("motor.visao")

# --- caminho antigo (quadros parados): queda segura
JANELA_S = 360.0          # um chamado por 6 minutos de arquivo
PASSO_S = 6.0             # um quadro a cada ~6 s
MAX_QUADROS = 60

# --- caminho novo (vídeo com áudio)
BLOCO_ALVO_S = 180.0      # blocos de ~3 min (o arquivo é dividido por igual, cada bloco entre 2 e 5 min)
BLOCO_MAX_S = 300.0
BLOCO_MIN_S = 120.0
PROXY_FPS = 4             # a API amostra 1 quadro/s; 4 fps no proxy guarda o movimento e deixa o arquivo leve
LIMITE_BLOCO_MB = float(os.environ.get("EDITOR_VISAO_BLOCO_MB", "80"))   # bem abaixo dos 256 MB do inline (base64 soma 33%)
CLOSE_AREA = 0.03         # rosto com área >= 3% do quadro = close (vertical ou horizontal)
CLOSE_FRACAO = 0.3        # bloco com close em >= 30% dos quadros-chave (ou com tela de celular/TV) vai em resolução alta
RES_ALTA, RES_MEDIA = "MEDIA_RESOLUTION_HIGH", "MEDIA_RESOLUTION_MEDIUM"

_CORPO = (
    "Devolva só JSON: {\"resumo\":\"1 frase\",\"pessoas\":\"quem aparece\","
    "\"camera\":\"estável/tremida/andando e plano\",\"serve_para\":\"uso no corte\",\"momentos\":[{\"t0\":s,\"t1\":s,\"tipo\":..,\"desc\":..,\"nota\":1-5,\"emocao\":\"\"}]}. "
    "tipo em {fala_dono, fala_evento, broll, produto, ambiente, app_tela, impacto, emocao, outro}. desc: até 18 palavras, em português, dizendo "
    "QUEM aparece e o QUE faz e o que MOSTRA (objeto, produto, marca legível, máquina, comida, lugar): «Xande bebe shake no carro, copo Super Coffee na mão», "
    "«sachê da Bold sobre a bancada», «máquina articulada de academia, instrutor ao lado». Para quem fala, diga se fala PARA a câmera ou com outra pessoa. "
    "Pessoas da equipe (use o nome só se o aspecto bater): Marcos = barba grande e quadrada, cabelo curto crespo, camiseta branca com logo mtt; "
    "Xande (Alexandre) = faixa na cabeça, cachos, óculos de lente colorida, alargador na orelha, tatuagens; Ruan = cabelo ondulado grande. "
    "Terceiros sem nome (instrutores, clientes) descreva só pela função. nota 5 = imagem forte que o corte deve ter. Não descreva o que não está visível. "
    "EMOÇÃO (obrigatória em TODO momento, é o que o diretor usa para montar com vibe): campo emocao no formato «estado·energia N·detalhe», com "
    "estado em {alegria, humor, empolgação, orgulho, surpresa, tensão, seriedade, cansaço, anúncio, neutro}, energia de 1 (calma) a 5 (explosiva) e detalhe curto "
    "do que se VÊ e OUVE: sorriso aberto, riso, olha para a câmera, olha para o lado, gesto grande, sobrancelha levantada, fala acelerada, voz baixa, silêncio, "
    "grito, aplauso. Exemplos: «humor·energia 4·ri alto e olha para a câmera», «seriedade·energia 2·explica baixo, olhar fixo», «empolgação·energia 5·gesto grande e fala acelerada». "
    "Comece a emocao com «AUGE: » quando for o ponto mais forte do trecho (riso, virada, frase de impacto, gesto marcante, revelação), no máximo 1 a cada ~20 s."
)

INSTRUCAO = (
    "Você cataloga material bruto de vídeo para o editor da creat.MTT (estúdio de vídeo do Marcos, Bahia). Recebe quadros de UM arquivo, "
    "cada um precedido do seu tempo em segundos, e a transcrição do trecho. " + _CORPO + " "
    "momentos: de 2 a 8 s cada, em tempos do arquivo, cobrindo os acontecimentos DIFERENTES da janela (12 a 40 momentos)."
)

INSTRUCAO_VIDEO = (
    "Você cataloga material bruto de vídeo para o editor da creat.MTT (estúdio de vídeo do Marcos, Bahia). Recebe UM trecho de vídeo COM ÁUDIO "
    "(fala em português do Brasil) e a transcrição automática do trecho. ASSISTA e OUÇA o trecho inteiro: a ação (o que as pessoas fazem, "
    "pegam, mostram, para onde andam), os produtos e marcas que aparecem, o lugar, o que é dito e COMO é dito (tom, riso, pausa, ênfase, "
    "reação de quem ouve, aplauso, música, barulho do lugar). A transcrição pode errar nomes: confie no que você ouve, mas não invente fala. "
    "Quando a fala cita um produto, lugar ou ação, diga na desc se a imagem MOSTRA aquilo naquele momento. " + _CORPO + " "
    "TEMPOS: em segundos DESTE trecho de vídeo (0 = primeiro quadro do trecho), números com uma casa decimal, nunca MM:SS. "
    "momentos: de 2 a 8 s cada, cobrindo os acontecimentos DIFERENTES do trecho (de 6 a 10 momentos por minuto de vídeo), sem buraco grande "
    "onde algo acontece; o começo e o fim de cada fala importante devem cair dentro do momento dela."
)


# ---------------- fontes de vídeo ----------------
def fontes_video(caminho, ing: dict) -> list[tuple[float, pathlib.Path]]:
    """[(início na fonte em s, arquivo local)] do vídeo original. `caminho(chave)` é o caminho_local do armazenamento.
    Arquivo cortado em trechos (material legado) vira um item por trecho, no relógio da fonte."""
    trechos = (ing.get("derivados") or {}).get("trechos") or []
    if trechos:
        return [(float(t.get("ini") or 0.0), pathlib.Path(caminho(t["chave"]))) for t in trechos]
    return [(0.0, pathlib.Path(caminho(ing["arquivo"]["chave"])))]


def _fontes(contexto: dict) -> list[tuple[float, pathlib.Path]]:
    v = contexto.get("video")
    if callable(v):
        v = v()
    if not v:
        return []
    if isinstance(v, (str, os.PathLike)):
        v = [(0.0, v)]
    out = [(float(a), pathlib.Path(p)) for a, p in v]
    return sorted([x for x in out if x[1].is_file()], key=lambda x: x[0])


def blocos(fontes: list[tuple[float, pathlib.Path]], dur: float) -> list[tuple[float, float, pathlib.Path, float]]:
    """Divide cada fonte em blocos iguais de 2 a 5 min (alvo 3 min). Devolve [(t0, t1 na fonte, arquivo, início do arquivo)].
    Um bloco nunca atravessa dois trechos: cada trecho é um arquivo e o recorte do ffmpeg é feito dentro dele."""
    out = []
    for i, (ini, arq) in enumerate(fontes):
        fim = fontes[i + 1][0] if i + 1 < len(fontes) else dur
        tam = fim - ini
        if tam <= 0.5:
            continue
        n = max(1, round(tam / BLOCO_ALVO_S))
        if tam / n > BLOCO_MAX_S:
            n = math.ceil(tam / BLOCO_MAX_S)
        while n > 1 and tam / n < BLOCO_MIN_S:
            n -= 1
        passo = tam / n
        for k in range(n):
            a = ini + k * passo
            out.append((round(a, 3), round(fim if k == n - 1 else a + passo, 3), arq, ini))
    return out


def resolucao(sinais: dict, t0: float, t1: float) -> str:
    """Resolução alta nos closes (pedido do dono: rosto e produto de perto pedem detalhe) e onde há tela de celular/TV."""
    forcada = os.environ.get("EDITOR_VISAO_RESOLUCAO", "auto").strip().lower()
    if forcada in ("alta", "high"):
        return RES_ALTA
    if forcada in ("media", "média", "medium"):
        return RES_MEDIA
    sinais = sinais or {}
    if any(isinstance(x, dict) and x.get("t0", 1e9) < t1 and x.get("t1", -1) > t0 for x in sinais.get("telas") or []):
        return RES_ALTA
    rs = [r for r in sinais.get("rostos") or [] if t0 <= float(r.get("t", -1)) < t1]
    if not rs:
        return RES_MEDIA
    closes = sum(1 for r in rs if any(len(c) >= 4 and c[2] * c[3] >= CLOSE_AREA for c in r.get("caixas") or []))
    return RES_ALTA if closes / len(rs) >= CLOSE_FRACAO else RES_MEDIA


def proxy(arq: pathlib.Path, ini_arq: float, t0: float, t1: float, saida: pathlib.Path, altura: int) -> pathlib.Path:
    """Proxy leve do bloco com áudio: lado menor = `altura`, 4 fps, H.264 CRF 30, áudio mono 16 kHz AAC 32k (a fala é o que importa).
    O ffmpeg já aplica a rotação do celular (autorotate), então o modelo vê o vídeo em pé como foi gravado."""
    esc = f"scale='if(gt(iw,ih),-2,min({altura},iw))':'if(gt(iw,ih),min({altura},ih),-2)'"     # nunca amplia
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0.0, t0 - ini_arq):.3f}", "-i", str(arq),
           "-t", f"{t1 - t0:.3f}", "-map", "0:v:0", "-map", "0:a:0?", "-vf", f"{esc},fps={PROXY_FPS}", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "30", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "1", "-ar", "16000", "-b:a", "32k", "-movflags", "+faststart", str(saida)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if r.returncode != 0 or not saida.is_file() or saida.stat().st_size < 1000:
        raise RuntimeError(f"ffmpeg não fez o proxy: {r.stderr.strip()[-300:]}")
    return saida


# ---------------- tempos ----------------
def _segundos(x) -> float:
    """Aceita 12.5, "12.5", "12.5s", "01:05", "1:02:03.5" (o modelo às vezes devolve MM:SS mesmo pedindo segundos)."""
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip().rstrip("s").strip()
    if ":" in s:
        tot = 0.0
        for p in s.split(":"):
            tot = tot * 60 + float(p)
        return tot
    return float(s)


def para_fonte(momentos: list, t0: float, t1: float) -> list[dict]:
    """Tempos do BLOCO -> tempos da FONTE (soma o início do bloco). Se o modelo já devolveu tempo da fonte (todos os t0 depois do
    início do bloco e algum t1 além do fim do bloco no relógio do bloco), não soma de novo. Corta no limite do bloco."""
    dur = t1 - t0
    ms = []
    for m in momentos or []:
        if not isinstance(m, dict):
            continue
        try:
            a, b = _segundos(m.get("t0")), _segundos(m.get("t1"))
        except (TypeError, ValueError):
            continue
        ms.append((a, b, m))
    if not ms:
        return []
    absoluto = t0 > 0 and all(a >= t0 - 2 for a, _, _ in ms) and any(b > dur + 2 for _, b, _ in ms)
    out = []
    for a, b, m in ms:
        if not absoluto:
            a, b = a + t0, b + t0
        a, b = max(t0, a), min(t1, b)
        if b - a < 0.3:
            continue
        out.append({**m, "t0": round(a, 2), "t1": round(b, 2)})
    return out


class VisaoVertex:
    nome = "vertex"

    def __init__(self, cfg):
        self.g = CerebroGemini(cfg)
        self.ultimo_uso: dict | None = None
        self.uso_total: dict = {}
        self.queda: str | None = None         # bloco 3 (03/12): por que a última leitura caiu na heurística (vai para a mesa)

    # ---------- uso
    def _somar(self, uso: dict) -> None:
        for k in ("entrada", "saida", "custo_usd"):
            self.uso_total[k] = round(self.uso_total.get(k, 0) + (uso.get(k) or 0), 6)
        self.uso_total["modelo"] = uso.get("modelo")

    def _uso_da_queda(self) -> None:
        """Bloco 3: chamada que respondeu e depois caiu na heurística também custou; o gasto vai para o livro (antes sumia)."""
        if self.uso_total.get("custo_usd"):
            self.ultimo_uso = {**self.uso_total, "cerebro": "vertex", "modo": "queda"}

    # ---------- caminho antigo: quadros parados
    def _janelas(self, quadros: list, dur: float, inicio: float = 0.0, fim: float | None = None, janela: float = JANELA_S):
        qs = sorted(quadros, key=lambda q: q[0])
        fim = dur if fim is None else fim
        t = inicio
        while t < fim - 1e-6:
            pick, ult = [], -1e9
            for tq, arq in qs:
                if t <= tq < min(t + janela, fim) and tq - ult >= PASSO_S - 0.5:
                    pick.append((tq, arq))
                    ult = tq
            if pick:
                yield t, min(t + janela, fim), pick[:MAX_QUADROS]
            t += janela

    def _chamar(self, t0: float, t1: float, pick: list, contexto: dict) -> dict | None:
        partes = []
        for tq, arq in pick:
            p = pathlib.Path(arq)
            if not p.is_file():
                continue
            partes.append(f"Quadro em {tq:.1f} s:")
            partes.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.standard_b64encode(p.read_bytes()).decode()}})
        if not partes:
            return None
        falas = [f" {s['s']:.1f}-{s['e']:.1f} {s['texto']}" for s in contexto["transcricao"]["segmentos"] if t0 - 1 <= s["e"] and s["s"] <= t1 + 1]
        partes.append(f"Janela {t0:.0f}-{t1:.0f} s de um arquivo de {contexto['midia']['duracao']:.0f} s. Falas do trecho:\n" + "\n".join(falas)[:6000])
        texto, uso = self.g._gerar(INSTRUCAO, partes, max_saida=12000, json_saida=True)
        self._somar(uso)
        try:
            return json.loads(_json(texto))
        except (ValueError, KeyError):
            return None

    def _quadros_do_bloco(self, t0: float, t1: float, contexto: dict) -> list[dict]:
        quadros = contexto.get("quadros") or []
        dur = float(contexto["midia"]["duracao"])
        return [x for x in (self._chamar(a, b, pick, contexto) for a, b, pick in self._janelas(quadros, dur, t0, t1)) if x]

    # ---------- caminho novo: vídeo com áudio
    def _video_bloco(self, t0: float, t1: float, arq: pathlib.Path, ini_arq: float, contexto: dict, tmp: pathlib.Path) -> dict | None:
        res = resolucao(contexto.get("sinais") or {}, t0, t1)
        clip = None
        for altura in ((720, 480) if res == RES_ALTA else (480,)):
            clip = proxy(arq, ini_arq, t0, t1, tmp / f"b{t0:09.2f}_{altura}.mp4", altura)
            if clip.stat().st_size <= LIMITE_BLOCO_MB * 1e6:
                break
            clip = None
        if clip is None:
            raise RuntimeError(f"proxy do bloco {t0:.0f}-{t1:.0f} s passou de {LIMITE_BLOCO_MB:.0f} MB")
        dados = base64.standard_b64encode(clip.read_bytes()).decode()
        falas = [f" {max(0.0, s['s'] - t0):.1f}-{s['e'] - t0:.1f} {s['texto']}" for s in contexto["transcricao"]["segmentos"]
                 if t0 - 1 <= s["e"] and s["s"] <= t1 + 1]
        texto_fim = (f"Trecho de {t1 - t0:.0f} s (de {t0:.0f} a {t1:.0f} s de um arquivo de {float(contexto['midia']['duracao']):.0f} s). "
                     "Devolva os tempos NO RELÓGIO DESTE TRECHO (0 a " f"{t1 - t0:.0f}). Transcrição automática, no mesmo relógio:\n"
                     + ("\n".join(falas)[:8000] or " (sem fala transcrita)"))
        ultimo: Exception | None = None
        for com_res in (True, False):          # um modelo que não aceita media_resolution por parte (400) tenta sem ela
            parte = {"inline_data": {"mime_type": "video/mp4", "data": dados}}
            if com_res:
                parte["media_resolution"] = {"level": res}
            try:
                texto, uso = self.g._gerar(INSTRUCAO_VIDEO, [parte, texto_fim], max_saida=16000, json_saida=True)
            except RuntimeError as e:
                ultimo = e
                if com_res and "HTTP 400" in str(e):
                    continue
                raise
            self._somar({**uso})
            self.uso_total["segundos_video"] = round(self.uso_total.get("segundos_video", 0) + (t1 - t0), 1)
            self.uso_total.setdefault("resolucoes", []).append("alta" if com_res and res == RES_ALTA else "media")
            try:
                d = json.loads(_json(texto))
            except ValueError:
                return None
            if not isinstance(d, dict):
                return None
            d["momentos"] = para_fonte(d.get("momentos"), t0, t1)
            return d
        raise ultimo or RuntimeError("vídeo recusado")

    def descrever(self, folha_jpg, tempos, contexto: dict) -> dict | None:
        dur = float(contexto["midia"]["duracao"])
        self.uso_total = {}
        self.ultimo_uso = None
        self.queda = None
        modos: list[str] = []
        try:
            try:
                fontes = _fontes(contexto) if (contexto.get("midia") or {}).get("tem_video", True) else []
            except Exception as e:  # noqa: BLE001 - sem fonte local (armazenamento fora do ar): fica com os quadros
                log.warning("visão vertex: fonte de vídeo indisponível (%s); lendo quadros", e)
                fontes = []
            saidas: list[dict] = []
            if fontes:
                with tempfile.TemporaryDirectory(prefix="visao-") as td:
                    for t0, t1, arq, ini in blocos(fontes, dur):
                        try:
                            d = self._video_bloco(t0, t1, arq, ini, contexto, pathlib.Path(td))
                            if d is None:
                                raise ValueError("resposta sem JSON")
                            saidas.append(d)
                            modos.append("video")
                        except Exception as e:  # noqa: BLE001 - bloco que falha no vídeo é lido pelos quadros
                            log.warning("visão vertex: bloco %.0f-%.0f s sem vídeo (%s: %s); lendo quadros", t0, t1, type(e).__name__, str(e)[:200])
                            q = self._quadros_do_bloco(t0, t1, contexto)
                            saidas.extend(q)
                            modos.append("quadros" if q else "nada")
            else:
                saidas = [x for x in (self._chamar(a, b, pick, contexto) for a, b, pick in self._janelas(contexto.get("quadros") or [], dur)) if x]
                modos = ["quadros"] * len(saidas)
        except Exception as e:  # noqa: BLE001 - a leitura nunca para por causa da visão
            log.warning("visão vertex falhou (%s); usando heurística local", e)
            self.queda = f"Gemini falhou ({type(e).__name__}: {str(e)[:160]})"
            self._uso_da_queda()
            return momentos_heuristicos(contexto)
        if not saidas:
            self.queda = ("Gemini não devolveu momentos" if modos or self.uso_total else "nada para o Gemini ver (sem vídeo nem quadros)")
            self._uso_da_queda()
            return momentos_heuristicos(contexto)
        self.ultimo_uso = {**self.uso_total, "cerebro": "vertex", "modo": "video" if modos and all(m == "video" for m in modos)
                           else ("misto" if "video" in modos else "quadros"), "blocos": modos}
        junto = {"resumo": saidas[0].get("resumo", ""), "pessoas": saidas[0].get("pessoas", ""), "camera": saidas[0].get("camera", ""),
                 "serve_para": saidas[0].get("serve_para", ""), "momentos": [m for x in saidas for m in x.get("momentos", []) if isinstance(m, dict)]}
        try:
            out = normalizar_saida(junto, dur, "vertex")
        except (KeyError, ValueError, TypeError) as e:
            self.queda = f"resposta do Gemini fora do formato ({type(e).__name__})"
            self._uso_da_queda()
            return momentos_heuristicos(contexto)
        out["momentos"].sort(key=lambda m: (m["t0"], m["t1"]))
        return out


def _cli() -> None:  # pragma: no cover - teste manual com a chave do ambiente (UMA chamada; custa centavos)
    """python -m motor.provedores.visao_vertex <video.mp4> [segundos]   (precisa de EDITOR_VERTEX_KEY)
    Lê só o começo do arquivo (padrão 60 s) num bloco, imprime os momentos, o modelo, os tokens e o custo."""
    import sys
    src = pathlib.Path(sys.argv[1])
    seg = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)], capture_output=True, text=True)
    dur = min(seg, float(r.stdout.strip() or seg))
    v = VisaoVertex(None)
    ctx = {"midia": {"duracao": dur, "tem_video": True}, "transcricao": {"segmentos": []}, "sinais": {}, "picos": [], "quadros": [],
           "video": [(0.0, src)]}
    out = v.descrever(None, [], ctx)
    print(json.dumps({"uso": v.ultimo_uso, "visao": out}, ensure_ascii=False, indent=1))


if __name__ == "__main__":  # pragma: no cover
    _cli()
