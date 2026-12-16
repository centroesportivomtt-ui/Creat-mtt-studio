"""Segunda opinião da transcrição: Parakeet TDT 0.6B v3 (via onnx-asr) ouvindo o mesmo áudio que o Whisper (16/12, onda 6).

Por que existe: no Super Kal o Whisper inventou frases em inglês por baixo da música ("Oography class") e elas viraram legenda.
No garimpo de 16/12 o Parakeet, no mesmo trecho, não inventou nada; em fala limpa os dois saem praticamente iguais. O Whisper
continua sendo o ouvido principal (erra menos no português informal); o Parakeet é a testemunha.

Como funciona:
1. o áudio é cortado em janelas de 20 a 25 s, no ponto mais quieto (`transcricao_fw.cortes_por_energia`), sem detector de voz
   (janela longa segura o Parakeet no português; ele não trava no idioma);
2. em cada janela as duas transcrições são comparadas palavra a palavra (`confirmadas`: mesma sequência, ou palavra parecida a
   até 0,6 s);
3. a janela é MARCADA quando os dois discordam muito (menos da metade das palavras do Whisper confirmadas), quando há música
   alta (`musica_nas_janelas`: som alto fora da voz do Silero) ou quando o Whisper saiu em inglês;
4. numa janela marcada POR DISCORDÂNCIA sai toda palavra que SÓ o Whisper ouviu; o resolvedor e a legenda leem a transcrição já
   sem elas. Janela do Parakeet que não saiu em português não vale como opinião (só derruba Whisper que também saiu em inglês).
   16/12 (fechamento da onda 6, achado do revisor): "nunca entrega menos". Parakeet que não ouviu nada (vazio ou menos de
   PALAVRAS_MIN palavras numa janela em que o Whisper ouviu PALAVRAS_MIN ou mais: voz baixa, distante, música alta) não é
   testemunha, e música por baixo SOZINHA só marca a janela (vai ao relatório): não apaga palavra que os dois confirmam ou que
   o Parakeet só deixou de ouvir.

Quedas seguras: sem onnx-asr ou sem o modelo no disco, tenta o Parakeet do sherpa-onnx (`transcricao_parakeet`); sem nenhum,
a transcrição do Whisper sai como sempre, com aviso no log. Erro no meio também devolve o Whisper intacto.

Saída: o mesmo objeto `transcricao` do schema (que não aceita campos novos); o relatório da comparação (janelas, motivos,
palavras retiradas) fica em `ultimo_relatorio`, no passo da mesa (`passos.anotar`) e no log. Custo: US$ 0 (local, CPU).
Crédito obrigatório dos pesos (CC-BY-4.0): "Parakeet TDT 0.6B v3, NVIDIA, CC-BY-4.0".
"""
from __future__ import annotations

import difflib
import logging
import os
import pathlib
import threading
import time

import numpy as np

from motor.provedores.transcricao_fw import FasterWhisper, cortes_por_energia, ler_16k, normalizar, segmentar_palavras

log = logging.getLogger("motor.segunda_opiniao")

MODELO_ONNX = "nemo-parakeet-tdt-0.6b-v3"
ARQUIVOS_INT8 = ("encoder-model.int8.onnx", "decoder_joint-model.int8.onnx", "vocab.txt", "config.json")
JANELA_MAX_S, JANELA_BUSCA_S = 25.0, 5.0       # janelas de 20 a 25 s (corte no ponto mais quieto dos últimos 5 s)
CONCORDA_MIN = 0.5            # menos que isso das palavras do Whisper confirmadas = "discordam muito"
PALAVRAS_MIN = 3              # janela com menos palavras do Whisper não se julga por discordância (só por música/inglês)
PERTO_S = 0.6                 # palavra parecida a até isso no tempo confirma
PARECIDA = 0.75               # semelhança mínima de grafia (difflib) para confirmar
MUSICA_FRACAO = 0.35          # som alto fora da voz em pelo menos 35% da janela = música (ou ruído alto) por baixo
CREDITO = "Parakeet TDT 0.6B v3, NVIDIA, CC-BY-4.0"

_MODELOS: dict = {}
_TRAVA = threading.Lock()

# palavras curtas mais comuns de cada língua: decidem se um trecho "saiu em inglês" (o Whisper forçado em pt às vezes sai)
_PT = set("""de que e o a do da em um para é com não uma os no se na por mais as dos como mas foi ao ele das tem à seu sua ou
ser quando muito há nos já está eu também só pelo pela até isso ela entre era depois sem mesmo aos ter seus quem nas me esse
eles estão você tinha foram essa num nem suas meu às minha numa pelos elas qual nós tenho lhe deles essas esses pelas este
dele te vocês meus minhas nosso nossa nossos nossas dela esta estes estas aquele aquela isto aquilo estou aqui gente tá pra
né aí então vai vou bem tudo agora hoje porque coisa cara assim ainda lá ali onde sim olha vamos tô""".split())
_EN = set("""the and you is of to that it in what this with for are was on be have not but they his at from by she or an
we there can your all were her would my their which will one about if so out up them who get like just know how oh
yeah class""".split())


_PT_N = {normalizar(p) for p in _PT}


def parece_portugues(texto: str) -> bool | None:
    """True/False pelo vocabulário de função; None quando não há palavra que decida (texto curto, só nomes ou números)."""
    ws = normalizar(texto).split()
    pt = sum(1 for w in ws if w in _PT_N)
    en = sum(1 for w in ws if w in _EN)
    if pt == 0 and en == 0:
        return None
    if en >= 2 and en > pt:
        return False
    return pt >= en


def confirmadas(ws: list, ps: list, perto: float = PERTO_S, parecida: float = PARECIDA) -> list[bool]:
    """Para cada palavra do Whisper `ws` ([s, e, txt, conf]): o Parakeet (`ps`) também ouviu? Vale a mesma sequência
    (difflib sobre as palavras normalizadas) ou uma palavra parecida (grafia >= `parecida`) a até `perto` s."""
    nw = [normalizar(w[2]) for w in ws]
    np_ = [normalizar(p[2]) for p in ps]
    ok = [False] * len(ws)
    sm = difflib.SequenceMatcher(a=nw, b=np_, autojunk=False)
    for bl in sm.get_matching_blocks():
        for k in range(bl.size):
            if nw[bl.a + k]:
                ok[bl.a + k] = True
    for i, w in enumerate(ws):
        if not nw[i]:                           # "palavra" só de pontuação não pesa contra ninguém
            ok[i] = True
        if ok[i]:
            continue
        meio = (w[0] + w[1]) / 2
        for p, t in zip(ps, np_):
            if t and abs((p[0] + p[1]) / 2 - meio) <= perto and difflib.SequenceMatcher(a=nw[i], b=t).ratio() >= parecida:
                ok[i] = True
                break
    return ok


def _palavras(tr: dict) -> list[list]:
    return [list(w[:4]) for s in tr.get("segmentos") or [] for w in (s.get("palavras") or [])]


def _na_janela(ws: list, a: float, b: float) -> list[int]:
    return [i for i, w in enumerate(ws) if a <= (w[0] + w[1]) / 2 < b]


def musica_nas_janelas(audio: np.ndarray, sr: int, janelas: list[dict]) -> list[bool] | None:
    """Há música (ou ruído alto) por baixo de cada janela? Som acima do limiar de volume da fala FORA da voz do Silero em
    pelo menos MUSICA_FRACAO da janela. None quando o Silero não está disponível (fica só a discordância)."""
    from motor import audio_fala as AF
    trechos = AF.trechos_de_voz(audio, sr)
    if trechos is None:
        return None
    env = AF.envelope(audio, sr, vad=False)
    e = env["db"]
    voz = AF.mascara_de_trechos(trechos, len(e))
    fora = (e > env["limiar"]) & ~voz
    out = []
    for j in janelas:
        i0, i1 = int(j["start"] / AF.PASSO), min(len(e), int(np.ceil(j["end"] / AF.PASSO)))
        out.append(bool(i1 > i0 and float(fora[i0:i1].mean()) >= MUSICA_FRACAO))
    return out


def comparar(tr_whisper: dict, janelas: list[dict], musica: list[bool] | None = None) -> dict:
    """Função pura. `janelas`: [{start, end, palavras (do Parakeet, [[s, e, txt, conf]]), texto}]. Devolve o relatório:
    {"janelas": [{s, e, palavras, confirmadas, concordancia, pt_parakeet, pt_whisper, musica, marcada, motivos,
    retirar (índices das palavras do Whisper)}], "retirar": [índices], "marcadas": n}."""
    ws = _palavras(tr_whisper)
    rel = {"janelas": [], "retirar": [], "marcadas": 0}
    for k, j in enumerate(janelas):
        a, b = float(j["start"]), float(j["end"])
        idx = _na_janela(ws, a, b)
        ps = [p for p in j.get("palavras") or [] if a - 0.5 <= (p[0] + p[1]) / 2 < b + 0.5]
        ok = confirmadas([ws[i] for i in idx], ps) if idx else []
        conc = (sum(ok) / len(ok)) if ok else None
        pt_p = parece_portugues(j.get("texto") or " ".join(p[2] for p in ps))
        pt_w = parece_portugues(" ".join(ws[i][2] for i in idx))
        tem_musica = bool(musica[k]) if musica is not None and k < len(musica) else False
        ouviu = len([p for p in ps if normalizar(p[2])])
        # 16/12 (fechamento da onda 6): testemunha que não ouviu quase nada não depõe (senão a janela inteira de fala some)
        surdo = len(idx) >= PALAVRAS_MIN and ouviu < PALAVRAS_MIN
        valido = pt_p is not False and not surdo       # Parakeet que saiu em inglês, ou surdo, não é testemunha
        motivos = []
        discordam = bool(idx and valido and len(idx) >= PALAVRAS_MIN and conc is not None and conc < CONCORDA_MIN)
        if discordam:
            motivos.append(f"discordam ({round(100 * conc)}% das palavras confirmadas)")
        if idx and tem_musica:
            motivos.append("música por baixo")
        if idx and pt_w is False:
            motivos.append("o Whisper saiu em inglês")
        retirar = []
        if motivos:
            if valido and (discordam or pt_w is False):
                retirar = [i for i, o in zip(idx, ok) if not o]
            elif not valido and pt_w is False:         # sem testemunha válida: só cai o Whisper que também inventou inglês
                retirar = list(idx)
            if surdo:
                motivos.append(f"o Parakeet quase não ouviu nada ({ouviu} palavra(s)): não vale como opinião")
            elif not valido:
                motivos.append("o Parakeet não saiu em português (não vale como opinião)")
        rel["janelas"].append({"s": round(a, 2), "e": round(b, 2), "palavras": len(idx), "confirmadas": int(sum(ok)),
                               "concordancia": None if conc is None else round(conc, 2), "pt_parakeet": pt_p,
                               "pt_whisper": pt_w, "musica": tem_musica, "marcada": bool(motivos), "motivos": motivos,
                               "retirar": retirar})
        rel["retirar"] += retirar
        rel["marcadas"] += bool(motivos)
    return rel


def aplicar(tr_whisper: dict, retirar: list[int]) -> tuple[dict, list[list]]:
    """Tira da transcrição as palavras de índice `retirar` (na ordem de `_palavras`). Segmento que perde palavra é refeito com
    as que sobraram (texto, início e fim); segmento que fica vazio sai. Devolve (transcrição nova, palavras retiradas)."""
    if not retirar:
        return tr_whisper, []
    fora = set(retirar)
    segs, tiradas, k = [], [], 0
    for s in tr_whisper.get("segmentos") or []:
        pal = s.get("palavras") or []
        fica = []
        for w in pal:
            (tiradas if k in fora else fica).append(w)
            k += 1
        if len(fica) == len(pal):
            segs.append(s)
        elif fica:
            segs.append({**s, "s": round(float(fica[0][0]), 2), "e": round(float(fica[-1][1]), 2),
                         "texto": " ".join(str(w[2]).strip() for w in fica).strip(), "palavras": fica})
    return {**tr_whisper, "segmentos": segs}, tiradas


# ------------------------------------------------------------------ o Parakeet via onnx-asr
def dir_modelo(cfg) -> pathlib.Path:
    return pathlib.Path(os.environ.get("EDITOR_PARAKEET_ONNX_DIR", "") or (pathlib.Path(cfg.dados) / "modelos" / "parakeet-tdt-0.6b-v3-onnx"))


def disponivel(cfg) -> str | None:
    """None quando o Parakeet via onnx-asr pode rodar; senão o motivo (pacote ausente ou arquivo do modelo faltando)."""
    try:
        import onnx_asr  # noqa: F401
    except Exception as e:  # noqa: BLE001
        return f"onnx-asr ausente ({type(e).__name__})"
    d = dir_modelo(cfg)
    faltam = [n for n in ARQUIVOS_INT8 if not (d / n).is_file()]
    return f"modelo do Parakeet incompleto em {d} (faltam {', '.join(faltam)})" if faltam else None


class ParakeetOnnx:
    """Provedor de transcrição Parakeet TDT 0.6B v3 int8 via onnx-asr (CPU, ~1,5 GB de RAM, 7 a 11x o tempo real).
    Sem detector de voz; janelas de 20 a 25 s. Confiança por palavra = exp(média do logprob dos tokens)."""
    nome = "parakeet"

    def __init__(self, cfg):
        motivo = disponivel(cfg)
        if motivo:
            raise RuntimeError(motivo)
        self.dir = dir_modelo(cfg)
        self.threads = max(1, int(getattr(cfg, "threads", 1) or 1))
        self.modelo = "parakeet-tdt-0.6b-v3-onnx-int8"

    def _carregar(self):
        k = (str(self.dir), self.threads)
        with _TRAVA:
            if k not in _MODELOS:
                # 16/12 (fechamento, achado do revisor): nada de HF_HUB_OFFLINE no ambiente (vazava para os filhos, como o
                # escuta_filho do Whisper). `disponivel` já exige os 4 arquivos na pasta: o onnx-asr lê do disco e não baixa.
                import onnx_asr
                import onnxruntime as rt
                so = rt.SessionOptions()
                so.intra_op_num_threads = self.threads
                _MODELOS[k] = onnx_asr.load_model(MODELO_ONNX, str(self.dir), quantization="int8",
                                                  sess_options=so).with_timestamps()
            return _MODELOS[k]

    def janelas(self, audio: np.ndarray, sr: int = 16000, progresso=None) -> list[dict]:
        """[{start, end, texto, palavras [[s, e, txt, conf]]}] com tempos do arquivo."""
        m = self._carregar()
        out = []
        cortes = cortes_por_energia(audio, sr, max_s=JANELA_MAX_S, busca_s=JANELA_BUSCA_S)
        for n, c in enumerate(cortes):
            a, b = int(c["start"] * sr), int(c["end"] * sr)
            pedaco = np.ascontiguousarray(audio[a:b], dtype=np.float32)
            ws: list[list] = []
            texto = ""
            if len(pedaco) >= int(0.3 * sr):
                with _TRAVA:                                         # uma janela por vez: memória do worker é limitada
                    r = m.recognize(pedaco, sample_rate=sr)
                texto = (r.text or "").strip()
                ws = palavras_de_tokens(r.tokens or [], r.timestamps or [], r.end_timestamps, r.logprobs, c["start"], c["end"])
            out.append({"start": c["start"], "end": c["end"], "texto": texto, "palavras": ws})
            if progresso:
                progresso((n + 1) / len(cortes))
        return out

    def transcrever(self, wav: pathlib.Path, *, idioma: str = "pt", palavras: bool = True, dicas=None, progresso=None, **_) -> dict:
        jan = self.janelas(ler_16k(wav), 16000, progresso)
        ws = [w for j in jan for w in j["palavras"]]
        return {"provedor": "parakeet", "modelo": self.modelo, "idioma": idioma, "vad": False,
                "segmentos": segmentar_palavras([w + [None] for w in ws])}


def palavras_de_tokens(tokens: list, inicios: list, fins: list | None, logprobs: list | None, base: float, fim_janela: float) -> list[list]:
    """Tokens do Parakeet (espaço na frente = palavra nova) -> palavras [[s, e, txt, conf]] em tempo do arquivo."""
    ws: list[list] = []
    lps: list[list] = []
    for k, tok in enumerate(tokens):
        t = float(inicios[k]) + base if k < len(inicios) else base
        if fins is not None and k < len(fins):
            e = float(fins[k]) + base
        else:
            e = float(inicios[k + 1]) + base if k + 1 < len(inicios) else min(fim_janela, t + 0.4)
        lp = float(logprobs[k]) if logprobs is not None and k < len(logprobs) else None
        novo = tok.startswith((" ", "▁")) or not ws
        txt = tok.lstrip(" ▁")
        if novo:
            ws.append([t, e, txt, 0.0])
            lps.append([] if lp is None else [lp])
        else:
            ws[-1][2] += txt
            ws[-1][1] = e
            if lp is not None:
                lps[-1].append(lp)
    out = []
    for w, l in zip(ws, lps):
        if not w[2].strip():
            continue
        conf = float(np.exp(np.mean(l))) if l else 0.75
        out.append([round(w[0], 2), round(max(w[1], w[0] + 0.02), 2), w[2].strip(), round(min(1.0, max(0.0, conf)), 2)])
    return out


def _testemunha(cfg):
    """O Parakeet que dá para rodar aqui: onnx-asr (preferido) ou sherpa-onnx (o de antes); None com o motivo no log."""
    try:
        return ParakeetOnnx(cfg)
    except Exception as e:  # noqa: BLE001
        motivo = str(e)
    try:
        from motor.provedores.transcricao_parakeet import Parakeet
        return Parakeet(cfg)
    except Exception as e:  # noqa: BLE001
        log.warning("segunda opinião desligada: %s; sherpa-onnx: %s", motivo, e)
        return None


def liberar() -> None:
    """16/12 (fechamento da onda 6, achado do revisor): solta o Parakeet (~1,5 GB) depois de cada transcrição. Carregar de novo
    leva segundos; segurar 1,5 GB por worker numa máquina dividida não. EDITOR_PARAKEET_MANTER=1 mantém na memória."""
    if (os.environ.get("EDITOR_PARAKEET_MANTER") or "").strip().lower() in ("1", "sim", "true", "on"):
        return
    with _TRAVA:
        _MODELOS.clear()


def parakeet_ou_whisper(cfg):
    """16/12 (fechamento da onda 6, achado do revisor): o nome `parakeet-onnx` nunca quebra a análise. Sem onnx-asr ou sem o
    modelo, cai para o faster-whisper de sempre, com aviso no log."""
    try:
        return ParakeetOnnx(cfg)
    except Exception as e:  # noqa: BLE001
        log.warning("Parakeet (onnx-asr) indisponível (%s): a transcrição vai pelo faster-whisper", e)
        return FasterWhisper(cfg)


def janelas_da_testemunha(testemunha, audio: np.ndarray, wav: pathlib.Path) -> list[dict]:
    if hasattr(testemunha, "janelas"):
        return testemunha.janelas(audio, 16000)
    # Parakeet do sherpa-onnx: transcreve o arquivo inteiro (janelas próprias de ~20 s); recorta pelas mesmas janelas daqui
    tr = testemunha.transcrever(wav, idioma="pt", palavras=True)
    ps = _palavras(tr)
    out = []
    for c in cortes_por_energia(audio, 16000, max_s=JANELA_MAX_S, busca_s=JANELA_BUSCA_S):
        pw = [ps[i] for i in _na_janela(ps, c["start"], c["end"])]
        out.append({"start": c["start"], "end": c["end"], "texto": " ".join(p[2] for p in pw), "palavras": pw})
    return out


def revisar_com_testemunha(tr_whisper: dict, wav: pathlib.Path, cfg, testemunha=None) -> tuple[dict, dict]:
    """(transcrição filtrada, relatório). Qualquer falha devolve a do Whisper intacta, com o motivo no relatório."""
    t0 = time.time()
    if not _palavras(tr_whisper):
        return tr_whisper, {"usada": False, "motivo": "transcrição sem palavras"}
    testemunha = testemunha or _testemunha(cfg)
    if testemunha is None:
        return tr_whisper, {"usada": False, "motivo": "Parakeet indisponível (onnx-asr/sherpa-onnx ou modelo ausente)"}
    try:
        audio = ler_16k(wav)
        jan = janelas_da_testemunha(testemunha, audio, wav)
        musica = musica_nas_janelas(audio, 16000, jan)
        rel = comparar(tr_whisper, jan, musica)
        nova, tiradas = aplicar(tr_whisper, rel["retirar"])
    except Exception as e:  # noqa: BLE001 - a testemunha nunca derruba a transcrição
        log.warning("segunda opinião falhou (%s: %s): fica o Whisper", type(e).__name__, e)
        return tr_whisper, {"usada": False, "motivo": f"{type(e).__name__}: {e}"}
    rel.update(usada=True, testemunha=getattr(testemunha, "modelo", getattr(testemunha, "nome", "parakeet")),
               musica_medida=musica is not None, retiradas=[w[2] for w in tiradas], segundos=round(time.time() - t0, 2),
               custo_usd=0.0, credito=CREDITO)
    return nova, rel


class WhisperComSegundaOpiniao(FasterWhisper):
    """faster-whisper com o Parakeet de testemunha (EDITOR_TRANSCRICAO=faster-whisper+parakeet). O nome continua
    "faster-whisper" (schema e assinatura do cache da análise iguais: transcrição já guardada não é refeita).
    A testemunha roda quando há palavras e não é a conferência (que pede `lote`); `segunda_opiniao=` força ou desliga."""

    def __init__(self, cfg, **kw):
        super().__init__(cfg, **kw)
        self.cfg = cfg
        self.ultimo_relatorio: dict | None = None

    def transcrever(self, wav: pathlib.Path, *, idioma: str = "pt", palavras: bool = True, dicas=None, progresso=None,
                    segunda_opiniao: bool | None = None, **kw) -> dict:
        r = super().transcrever(wav, idioma=idioma, palavras=palavras, dicas=dicas, progresso=progresso, **kw)
        usar = segunda_opiniao if segunda_opiniao is not None else (palavras and not kw.get("lote") and not kw.get("forcar_dicas"))
        if not usar or (os.environ.get("EDITOR_SEGUNDA_OPINIAO") or "1").strip().lower() in ("0", "nao", "não", "off", "false"):
            return r
        try:
            nova, rel = revisar_com_testemunha(r, pathlib.Path(wav), self.cfg)
        finally:
            liberar()
        self.ultimo_relatorio = rel
        if rel.get("usada"):
            log.info("segunda opinião (%s, US$ 0): %d de %d janela(s) marcada(s), %d palavra(s) só do Whisper retiradas: %s",
                     rel.get("testemunha"), rel["marcadas"], len(rel["janelas"]), len(rel["retiradas"]),
                     " ".join(rel["retiradas"][:20]))
            try:
                from motor.etapas import passos
                passos.anotar(segunda_opiniao=str(rel.get("testemunha")), janelas_marcadas=rel["marcadas"],
                              palavras_retiradas=len(rel["retiradas"]))
            except Exception:  # noqa: BLE001
                pass
        return nova
