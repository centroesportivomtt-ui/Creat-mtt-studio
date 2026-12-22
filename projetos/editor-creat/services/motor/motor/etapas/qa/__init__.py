"""Etapa QA (frente C): conferência automática OBRIGATÓRIA antes de entregar (ARQUITETURA §9). Uma checagem por arquivo.

    conferir(final, edl, cfg, mix=, stems=, overlay_dir=, evidencias=) -> relatório válido em qa.schema.json

Cada módulo de checagem exporta ID, BLOQUEIA e `checar(c: Conferencia) -> {ok, valor?, detalhe?, evidencia?}`.
Uma checagem que quebra vira reprovação com o erro no detalhe (nunca passa calada). A versão só é aprovada se nenhuma
checagem que bloqueia falhar. As lições do dono estão aqui: frase repetida no mix/stems, tom de sala com voz, logo
conferida a 100%, LUFS, pico real, quadro preto, legenda x fala, zona segura, regras da memória e, desde 19/11, fala
cortada antes de terminar, voz da equipe dentro da peça e cobertura com a pessoa distraída na tela.
"""
from __future__ import annotations

import contextlib
import importlib
import json
import os
import pathlib
import re
import subprocess
import sys
import time

import numpy as np

from motor import config
from motor.etapas import ErroDefinitivo, ainda_e_minha, etapa
from motor.etapas.montagem.comum import SR, gravar_json, hash_obj, sha256_arquivo

_PY_SCHEMAS = str(config.SCHEMAS / "py")
if _PY_SCHEMAS not in sys.path:
    sys.path.insert(0, _PY_SCHEMAS)

_BASE = ("formato", "duracao", "sincronia", "lufs", "true_peak", "quadros_pretos", "zona_segura", "legenda_x_fala",
         "fala_cortada", "voz_externa", "cobertura_sintonia",
         "frase_repetida", "tom_sala_sem_voz", "logo_100", "legenda_sobre_rosto", "telas_desfocadas", "regra_memoria", "cor_medida", "fatos",
         # 09/12: quatro regras do dono que só existiam como texto. AVISAM e não seguram a entrega (BLOQUEIA = False) até
         # serem calibradas em filme real (detector novo sem calibragem já prendeu filme em laço: frase_repetida, voz_externa)
         "estab_borda", "voz_natural", "legenda_contraste", "logo_animada",
         "sons_reais")                    # M6: o que entrou do banco de sons reais e voz escondida no stem 'reais'
# 15/12 (releitura, onda 3, item 8 e C5): o que a conferência não tinha. pedido_atendido (o pedido do dono item a item; segura
# o item não atendido), retencao (primeiro estímulo, maior trecho sem novidade, convite no fim; segura só o ar morto com prova
# no filme), variedade (a cara dos últimos filmes; avisa) e taxa_fala (fala acima de 1,1x sem decisão do diretor; avisa).
# Antes do olho_ia: pedido não atendido ou ar morto provado já reprovam, e o olho pago não gasta (ja_reprovou).
NOVAS_ONDA3 = ("pedido_atendido", "retencao", "variedade", "taxa_fala")
# 16/12 (onda 9, regra nova da produção: "nenhuma legenda com palavra que não exista; sem certeza da transcrição, a palavra sai"):
# legenda_palavras (bloqueia). Entra pela mesma porta das da onda 3: só quando o qa.schema.json aceita o id (o schema é de outro
# escritor; o patch está em /tmp/claude-0/onda9/qa_schema_legenda_palavras.patch). Roda também no portão (CHECAGENS_AUDIO).
NOVAS_ONDA9 = ("legenda_palavras", "duracao_pedida")   # 19/12: duracao_pedida (avisa com o porquê; etapas/duracao_pedida.py)
# 22/12 (açougue v14: a transição de rabisco deixou a tela inteira amarela por 0,8 s e nada mediu): tela_cor_unica (bloqueia),
# medida no filme pronto, sem IA. Mesma porta: só entra com o id no qa.schema.json.
NOVAS_2212 = ("tela_cor_unica",)


def ids_do_schema() -> set[str] | None:
    """Os ids de checagem que o qa.schema.json aceita (None se o schema não se lê)."""
    try:
        from validar import esquema
        return set(esquema("qa")["properties"]["checagens"]["items"]["properties"]["id"]["enum"])
    except Exception:  # noqa: BLE001
        return None


def _esquema_qa_props() -> set[str] | None:
    """As chaves de topo que o qa.schema.json aceita (None se o schema não se lê): chave nova só entra quando o contrato a tem."""
    try:
        from validar import esquema
        return set(esquema("qa")["properties"])
    except Exception:  # noqa: BLE001
        return None


def registradas(base: tuple, novas: tuple, aceitos: set[str] | None) -> tuple[str, ...]:
    """15/12: a lista de checagens com as novas da onda 3 SÓ quando o contrato do relatório (qa.schema.json, enum de `id`) já
    as aceita. Um id fora do enum faz `conferir` levantar "relatório de QA fora do schema" e derrubaria TODA conferência; o
    schema é de outro escritor, então a checagem nova entra sozinha quando o id chega lá (e não antes). olho_ia sempre por último."""
    return tuple(base) + tuple(n for n in novas if aceitos is not None and n in aceitos) + ("olho_ia",)


CHECAGENS = registradas(_BASE, NOVAS_ONDA3 + NOVAS_ONDA9 + NOVAS_2212, ids_do_schema())      # olho_ia por último: não gasta em versão que já reprovou


def normalizar(txt: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", str(txt).lower())
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    return " ".join("".join(ch if ch.isalnum() else " " for ch in t).split())


def nome_janela(fid: str, a: float, b: float) -> str:
    """Nome de cache da transcrição de uma janela de fonte (o teste usa para montar o transcritor falso)."""
    return f"janela:{fid}:{float(a):.2f}-{float(b):.2f}"


def _env_int(nome: str) -> int | None:
    try:
        v = int(str(os.environ.get(nome, "")).strip())
    except ValueError:
        return None
    return v if v > 0 else None


def escuta_paralela(cfg) -> tuple[int, int]:
    """(transcrições ao mesmo tempo, threads do CTranslate2 em cada uma) da conferência.

    EDITOR_QA_PARALELO (padrão 3; 1 desliga) e o orçamento EDITOR_QA_THREADS (senão EDITOR_ESCUTA_THREADS, senão
    EDITOR_THREADS), dividido igualmente. O texto não muda: cada áudio passa pelo mesmo algoritmo, um por thread
    (medido em 01/12: mesma saída, palavra e tempo, com 2 ou 4 threads e com 3 em paralelo)."""
    total = _env_int("EDITOR_QA_THREADS") or _env_int("EDITOR_ESCUTA_THREADS") or max(1, int(getattr(cfg, "threads", 2) or 2))
    n = max(1, min(_env_int("EDITOR_QA_PARALELO") or 3, total))
    return n, max(1, total // n)


class LoteDivergiu(RuntimeError):
    """A leitura em lote não deu o mesmo quadro que o seek: quem chamou refaz pelo caminho de sempre."""


class Conferencia:
    """Tudo que as checagens precisam, carregado só quando alguma pede (transcrição é cara: cache por arquivo)."""

    def __init__(self, final: pathlib.Path, edl: dict, cfg, *, mix=None, stems=None, overlay_dir=None, evidencias=None, fontes=None, cor=None,
                 montagem: dict | None = None, previas: dict | None = None, contexto: dict | None = None):
        self.cor = cor or []
        # 15/12 (onda 3): o que a conferência precisa saber de fora do filme: a lista viva dos pedidos do dono ("pedidos"), os
        # filmes anteriores guardados ("historico") e a direção da versão ("direcao"). Sem ele, cada checagem usa o que o EDL tem.
        self.contexto = contexto
        self.montagem = montagem or {}          # montagem.json (sons reais: o que entrou e o que faltou)
        self.final = pathlib.Path(final)
        self.edl = edl
        self.cfg = cfg
        self.mix = pathlib.Path(mix) if mix else None
        self.stems = {k: pathlib.Path(v) for k, v in (stems or {}).items()}
        self.overlay_dir = overlay_dir
        self.evid = pathlib.Path(evidencias or (self.final.parent / "qa"))
        self.evid.mkdir(parents=True, exist_ok=True)
        self.fontes = fontes
        fmt = edl.get("formato", {})
        self.W, self.H, self.FPS = int(fmt.get("w", 1080)), int(fmt.get("h", 1920)), float(fmt.get("fps", 30))
        self._probe = None
        self._audio = None
        self._tr: dict = {}
        self._transcritor = False
        self._futuros: dict = {}                # nome -> Future da transcrição adiantada (antecipar)
        self._pool = None
        self._fonte_audio: dict = {}
        self.memo: dict = {}                    # medidas que mais de uma checagem usa (envelope da fonte, F0...)
        self._previas: dict = dict(previas or {})   # 02/12: transcrições feitas durante a composição (adiantar_escuta)

    # ---------- mídia
    def probe(self) -> dict:
        if self._probe is None:
            r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                "stream=codec_type,codec_name,profile,width,height,r_frame_rate,pix_fmt,sample_rate,channels,duration,nb_frames:format=duration",
                                "-of", "json", str(self.final)], capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError(f"ffprobe não leu o final: {r.stderr[-300:]}")
            self._probe = json.loads(r.stdout)
        return self._probe

    def stream(self, tipo: str) -> dict | None:
        return next((s for s in self.probe().get("streams", []) if s.get("codec_type") == tipo), None)

    def audio_final(self) -> np.ndarray:
        if self._audio is None:
            r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(self.final), "-vn", "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                               capture_output=True)
            x = np.frombuffer(r.stdout, np.float32)
            self._audio = x[: len(x) // 2 * 2].reshape(-1, 2).copy()
        return self._audio

    def quadro(self, t: float) -> np.ndarray | None:
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(self.final), "-frames:v", "1",
                            "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True)
        n = self.W * self.H * 3
        if len(r.stdout) < n:
            return None
        return np.frombuffer(r.stdout[:n], np.uint8).reshape(self.H, self.W, 3).copy()

    def indice_quadro(self, t: float) -> int:
        """O quadro que `quadro(t)` devolve: o primeiro com tempo >= t arredondado a 3 casas (o -ss do ffmpeg com seek exato).
        Medido em 02/12 no ffmpeg 6.1 (o da imagem): 1590 tempos (grade, aleatórios, exatos e +-0,5 ms), 0 diferenças."""
        import math
        return max(0, math.ceil(float(f"{max(0.0, t):.3f}") * self.FPS - 1e-6))

    def quadros_em(self, ts, *, threads: int = 4):
        """(t, quadro) para cada t de `ts` (ordem crescente), IGUAIS aos de `quadro(t)`, numa leitura só do arquivo (o
        `select` do ffmpeg converte para BGR só os quadros pedidos). 02/12: legenda_sobre_rosto fazia um seek por amostra
        (66 s no v238). A primeira, a do meio e a última amostra são conferidas byte a byte contra `quadro(t)`; se alguma
        diferir, levanta `LoteDivergiu` e quem chamou refaz tudo pelo caminho de sempre (um seek por t)."""
        ts = list(ts)
        idx = [self.indice_quadro(t) for t in ts]
        if len(ts) < 6 or any(b < a for a, b in zip(idx, idx[1:], strict=False)):
            for t in ts:
                yield t, self.quadro(t)
            return
        unicos = sorted(set(idx))
        expr = "+".join(f"eq(n,{k})" for k in unicos)
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-threads", str(max(1, threads)), "-i", str(self.final), "-an",
               "-vf", f"select='{expr}'", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
        n = self.W * self.H * 3
        conferir = {0, len(ts) // 2, len(ts) - 1}
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        prox, atual_k, atual, fim = 0, None, None, False
        try:
            for j, (t, k) in enumerate(zip(ts, idx)):
                while atual_k != k and not fim:
                    b = proc.stdout.read(n)
                    if len(b) < n:
                        fim, atual_k, atual = True, None, None
                        break
                    atual_k, atual = unicos[prox], np.frombuffer(b, np.uint8).reshape(self.H, self.W, 3)
                    prox += 1
                q = atual.copy() if (atual_k == k and atual is not None) else None
                if j in conferir:
                    ref = self.quadro(t)
                    if (ref is None) != (q is None) or (ref is not None and not np.array_equal(ref, q)):
                        raise LoteDivergiu(f"quadro em {t:.3f} s difere do seek")
                yield t, q
        finally:
            proc.stdout.close()
            proc.kill()
            proc.wait()

    def audio_fonte(self, fid: str, sr: int = 16000) -> tuple[np.ndarray, float] | None:
        """Áudio inteiro da FONTE `fid` (mono, cache por fonte) e o offset dela: o tempo s do EDL cai em s - offset no arquivo.
        None quando a conferência não recebeu as fontes (sem como ouvir a fala na origem: quem chama devolve NÃO VERIFICADO).
        Fonte que falta no disco levanta (a checagem que quebra reprova)."""
        if self.fontes is None:
            return None
        k = (fid, sr)
        if k not in self._fonte_audio:
            from motor.etapas.montagem.comum import ler_audio
            self._fonte_audio[k] = (ler_audio(self.fontes.audio(fid), sr=sr, cfg=self.cfg), float(self.fontes.offset(fid)))
        return self._fonte_audio[k]

    # ---------- diálogo (onda 4, D46/D47): só vale com edl.origem.vozes == "varias"
    def modo_vozes(self) -> str:
        """O que o pedido diz sobre quem fala: "uma", "varias" ou "auto" (padrão)."""
        return str((self.edl.get("origem") or {}).get("vozes") or "auto")

    def sincronia(self, fonte_voz: str, fonte_plano: str) -> dict | None:
        """A conferência MEDE de novo o atraso entre as duas câmeras (não confia em edl.origem.sincronia), com cache.
        Devolve {"offset_s", "conf", "razao", "delta"} (tempo de fonte do plano = tempo de fonte da voz + delta) ou None
        (sem as fontes, áudio que não se lê ou sincronia sem confiança)."""
        k = ("sincronia", fonte_voz, fonte_plano)
        if k not in self.memo:
            self.memo[k] = None
            try:
                av, ap = self.audio_fonte(fonte_voz, 16000), self.audio_fonte(fonte_plano, 16000)
            except Exception:  # noqa: BLE001 - fonte que não se lê: sem sincronia (vale a regra de sempre)
                av = ap = None
            if av is not None and ap is not None:
                from motor.etapas import sincronia_cameras as SINC
                m = SINC.offset(av[0], ap[0], 16000, **SINC.busca_por_gravacao(self.edl.get("fontes") or {}, fonte_voz, fonte_plano))
                if m is not None:
                    self.memo[k] = {**m, "delta": round(SINC.delta_fonte(m, av[1], ap[1]), 4)}
        return self.memo[k]

    def transcrever_janela(self, fid: str, a: float, b: float) -> dict | None:
        """Transcrição, pelo mesmo transcritor da conferência, do trecho [a, b] (tempo de fonte do EDL) da fonte `fid` (cache
        por janela). As palavras voltam em tempo relativo à janela. None sem as fontes ou sem transcritor."""
        nome = nome_janela(fid, a, b)
        if nome in self._tr or nome in self._futuros:
            return self.transcrever(nome, None)
        au = self.audio_fonte(fid, 16000)
        if au is None or b - a <= 0.05:
            return None
        import soundfile as sf
        x, off = au
        i, j = max(0, round((a - off) * 16000)), max(0, round((b - off) * 16000))
        arq = self.evid / f"_{nome.replace(':', '_').replace('/', '_')}.wav"
        sf.write(str(arq), np.asarray(x[i:j], np.float32), 16000, subtype="PCM_16")
        try:
            return self.transcrever(nome, arq)
        finally:
            arq.unlink(missing_ok=True)

    def salvar_quadro(self, img, nome: str) -> str:
        import cv2
        p = self.evid / nome
        cv2.imwrite(str(p), img)
        return f"qa/{nome}"

    # ---------- transcrição (provedor da frente A; sem ele, as checagens de fala ficam 'não verificado')
    def transcritor(self):
        if self._transcritor is False:
            try:
                from motor.provedores import provedor
                tr = provedor("transcricao", self.cfg)
                if getattr(tr, "concorrente", False):
                    # a conferência tem o próprio orçamento de threads (EDITOR_QA_THREADS / EDITOR_ESCUTA_THREADS), dividido
                    # entre as transcrições simultâneas; num_workers = n para o CTranslate2 rodar as n juntas de verdade
                    n, th = escuta_paralela(self.cfg)
                    tr = type(tr)(self.cfg, threads=th, trabalhadores=n)
                self._transcritor = tr
            except Exception:  # noqa: BLE001
                self._transcritor = None
        return self._transcritor

    def transcrever(self, nome: str, arq: pathlib.Path, *, normalizar_nivel: bool = False) -> dict | None:
        """Transcrição (cache por nome). normalizar_nivel: leva o áudio a -20 LUFS antes (stem baixo, tipo tom de sala).
        Se `antecipar` já mandou este nome para a fila, espera o resultado de lá (mesmos parâmetros, mesmo texto)."""
        if nome in self._tr:
            return self._tr[nome]
        fut = self._futuros.pop(nome, None)
        if fut is None:
            pv = self.previa(nome, arq, normalizar_nivel)
            if pv is not None:
                self._tr[nome] = pv
                return pv
        self._tr[nome] = fut.result() if fut is not None else self._transcrever_agora(nome, arq, normalizar_nivel)
        return self._tr[nome]

    def previa(self, nome: str, arq, normalizar_nivel: bool = False) -> dict | None:
        """A transcrição feita na montagem (`adiantar_escuta`), só se for EXATAMENTE a que a conferência faria agora: mesmo
        nome, o mesmo arquivo (sha256 dos bytes), o mesmo nivelamento e o mesmo transcritor (provedor, modelo, beam,
        temperaturas e modo em lote). Qualquer diferença: None, e a conferência transcreve como sempre."""
        e = self._previas.get(nome)
        if not e or arq is None or not pathlib.Path(arq).exists():
            return None
        if bool(e.get("normalizar")) != bool(normalizar_nivel) or not isinstance(e.get("resultado"), dict):
            return None
        tr = self.transcritor()
        if tr is None or e.get("transcritor") != assinatura_transcritor(tr):
            return None
        try:
            if e.get("sha256") != sha256_arquivo(pathlib.Path(arq)):
                return None
        except OSError:
            return None
        return e["resultado"]

    def _transcrever_agora(self, nome: str, arq, normalizar_nivel: bool = False, apagar: bool = False) -> dict | None:
        """O trabalho de `transcrever`, sem mexer no cache (roda também nas threads de `antecipar`). apagar: o wav é
        temporário desta chamada (janela adiantada) e sai no fim."""
        try:
            tr = self.transcritor()
            if tr is None or arq is None or not pathlib.Path(arq).exists():
                return None
            alvo = pathlib.Path(arq)
            if normalizar_nivel:
                import soundfile as sf
                x, sr = sf.read(str(arq), dtype="float32", always_2d=True)
                x = x.mean(1)
                if float(np.abs(x).max()) < 1e-7:
                    return {"segmentos": [], "silencio": True}
                try:
                    import pyloudnorm as pyln
                    lf = pyln.Meter(sr).integrated_loudness(x.astype(np.float64))
                    g = 10 ** ((-20 - lf) / 20) if np.isfinite(lf) else 1.0
                except Exception:  # noqa: BLE001
                    g = 0.1 / (np.sqrt(np.mean(x ** 2)) + 1e-9)
                x = np.clip(x * g, -1, 1)
                alvo = self.evid / f"_{nome}_norm.wav"
                sf.write(str(alvo), x, sr, subtype="PCM_16")
            try:
                extra = {"lote": True} if getattr(tr, "aceita_lote", False) else {}     # EDITOR_WHISPER_LOTE decide (padrão: não)
                return tr.transcrever(alvo, idioma="pt", palavras=True, **extra)
            except BaseException as e:  # noqa: BLE001 - MemoryError incluso; KeyboardInterrupt/SystemExit sobem
                if isinstance(e, (KeyboardInterrupt, SystemExit)):
                    raise
                return {"segmentos": [], "erro": f"{type(e).__name__}: {e}"}
            finally:
                if normalizar_nivel:
                    alvo.unlink(missing_ok=True)
        finally:
            if apagar and arq is not None:
                pathlib.Path(arq).unlink(missing_ok=True)

    def antecipar(self, nomes) -> list[str]:
        """Manda para uma fila de threads, logo no começo da conferência, as transcrições que as checagens de `nomes` vão
        pedir (mix, stems e, no diálogo, as janelas de fonte da frase_repetida), com os MESMOS nomes de cache e parâmetros.
        Elas correm juntas e por baixo das checagens de imagem; cada checagem só espera a dela. Só com transcritor que aceita
        chamadas simultâneas (faster-whisper) e EDITOR_QA_PARALELO >= 2. Devolve os nomes adiantados."""
        nomes = set(nomes)
        n, _ = escuta_paralela(self.cfg)
        if n < 2 or not ({"legenda_x_fala", "fala_cortada", "frase_repetida", "tom_sala_sem_voz"} & nomes):
            return []
        tr = self.transcritor()
        if tr is None or not getattr(tr, "concorrente", False):
            return []
        tarefas = self.tarefas_escuta(nomes, janelas=True)
        for t in list(tarefas):                         # 02/12: a que a montagem já transcreveu (e confere) não volta à fila
            pv = self.previa(t[0], t[1], t[2])
            if pv is not None:
                self._tr[t[0]] = pv
                if t[3]:
                    pathlib.Path(t[1]).unlink(missing_ok=True)
        tarefas = [t for t in tarefas if t[0] not in self._tr and t[0] not in self._futuros]
        if len(tarefas) < 2:          # uma só: não há o que paralelizar, a checagem transcreve na hora como antes
            for _, arq, _, apagar in tarefas:
                if apagar:
                    pathlib.Path(arq).unlink(missing_ok=True)
            return []
        from concurrent.futures import ThreadPoolExecutor
        self._pool = ThreadPoolExecutor(max_workers=n, thread_name_prefix="qa-escuta")
        for nome, arq, normal, apagar in tarefas:
            self._futuros[nome] = self._pool.submit(self._transcrever_agora, nome, arq, normal, apagar)
        return [t[0] for t in tarefas]

    def tarefas_escuta(self, nomes, *, janelas: bool = True) -> list[tuple]:
        """(nome, arquivo, normalizar_nivel, apagar_depois) de cada transcrição que as checagens de `nomes` vão pedir, com os
        MESMOS nomes de cache e parâmetros que elas usam. `janelas`: inclui as janelas de fonte do diálogo (wav temporário)."""
        nomes = set(nomes)
        tarefas: list[tuple] = []
        if {"legenda_x_fala", "fala_cortada", "frase_repetida"} & nomes:
            tarefas.append(("mix", self.mix if self.mix is not None else self.final, False, False))
        ts = self.edl.get("tom_sala") or {}
        difuso = bool(ts.get("difuso"))
        if "ambiente" in self.stems:
            # frase_repetida pula o ambiente difuso sem sílaba; tom_sala_sem_voz só transcreve o tom de sala não difuso
            sem_silaba = False
            if difuso and "frase_repetida" in nomes:
                with contextlib.suppress(Exception):      # na dúvida, adianta (se ninguém usar, só gastou CPU)
                    sem_silaba = modulacao_db(self.stems["ambiente"]) <= 2.5
            if ("frase_repetida" in nomes and not (difuso and sem_silaba)) or ("tom_sala_sem_voz" in nomes and ts and not difuso):
                tarefas.append(("stem_ambiente", self.stems["ambiente"], True, False))
        if "direto" in self.stems and "frase_repetida" in nomes:
            tarefas.append(("stem_direto", self.stems["direto"], True, False))
        if janelas and "frase_repetida" in nomes and self.modo_vozes() == "varias" and self.fontes is not None:
            # janela que não se prepara aqui é ouvida na hora, pela própria checagem
            with contextlib.suppress(Exception):
                import soundfile as sf

                from motor.etapas.qa.frase_repetida import janelas_no_filme
                for fid, js in janelas_no_filme(self.edl).items():
                    for a, b in js:
                        nome = nome_janela(fid, a, b)
                        au = self.audio_fonte(fid, 16000)
                        if au is None or b - a <= 0.05 or nome in self._tr or any(t[0] == nome for t in tarefas):
                            continue
                        x, off = au
                        i, j = max(0, round((a - off) * 16000)), max(0, round((b - off) * 16000))
                        arq = self.evid / f"_pre_{nome.replace(':', '_').replace('/', '_')}.wav"
                        sf.write(str(arq), np.asarray(x[i:j], np.float32), 16000, subtype="PCM_16")
                        tarefas.append((nome, arq, False, True))
        return tarefas

    def encerrar(self) -> None:
        """Fim da conferência: transcrição adiantada que ninguém pediu é cancelada (a que já começou termina antes de
        sair) e o wav de janela adiantada que sobrou some."""
        if self._pool is not None:
            self._pool.shutdown(wait=True, cancel_futures=True)
            self._pool = None
        self._futuros.clear()
        for p in self.evid.glob("_pre_janela_*.wav"):
            p.unlink(missing_ok=True)

    @staticmethod
    def nao_verificado(tr: dict | None, onde: str = "mix") -> dict | None:
        """Transcrição ausente (sem transcritor) ou que quebrou (MemoryError, modelo faltando) NÃO é "sem problema":
        a checagem reprova e bloqueia, com o motivo. Lição de 17/11: o laço de voz não pode passar calado."""
        if tr is None:
            return {"ok": False, "bloqueia": True,
                    "detalhe": f"NÃO VERIFICADO: transcritor indisponível para o {onde}; a versão não é entregue sem ouvir"}
        if tr.get("erro"):
            return {"ok": False, "bloqueia": True,
                    "detalhe": f"NÃO VERIFICADO: a transcrição do {onde} quebrou ({str(tr['erro'])[:160]}); a versão não é entregue sem ouvir"}
        return None

    @staticmethod
    def palavras(tr: dict | None, conf_min: float = 0.0) -> list[list]:
        """[[s, e, palavra_normalizada, conf]] sem as frases-fantasma do Whisper."""
        if not tr:
            return []
        try:
            from motor.provedores.transcricao_fw import eh_fantasma
        except Exception:  # noqa: BLE001
            eh_fantasma = lambda _t: False  # noqa: E731
        out = []
        for s in tr.get("segmentos", []):
            if eh_fantasma(s.get("texto", "")):
                continue
            for w in s.get("palavras") or []:
                n = normalizar(w[2])
                if n and (w[3] if len(w) > 3 and w[3] is not None else 1.0) >= conf_min:
                    out.append([w[0], w[1], n, w[3] if len(w) > 3 else None])
        return out

    # ---------- EDL
    def palavras_legenda(self) -> list[list]:
        """[t0, t1, texto] das legendas (do EDL ou das camadas 'legenda' prontas do filme legado). Ver `palavras_legenda_edl`."""
        return palavras_legenda_edl(self.edl)


def palavras_legenda_edl(edl: dict) -> list[list]:
    """[t0, t1, texto] das legendas (do EDL ou das camadas 'legenda' prontas do filme legado).

    Sem `legendas.palavras`, as frases de `legenda_revelada` entram palavra a palavra, com o tempo da frase dividido
    por igual (aproximação: para a régua de ouvido ficar exata, mande as palavras com tempo em `legendas.palavras`)."""
    pal = [[w[0], w[1], str(w[2])] for w in (edl.get("legendas") or {}).get("palavras", [])]
    if not pal:
        for m in edl.get("motion", []):
            if m["modelo"] == "legenda":
                for w in m["props"].get("palavras", []):
                    pal.append([w.get("i", m["de"]), w.get("f", m["ate"]), str(w.get("p", ""))])
            elif m["modelo"] == "legenda_revelada":
                for fr in m["props"].get("frases", []):
                    # " / " é a quebra manual de linha do kit (split /\s+\/\s+/), não palavra: não entra na régua
                    ws = [x.strip("*") for x in str(fr.get("texto", "")).split() if x.strip("*") and x.strip("*") != "/"]
                    de, ate = float(fr.get("de", m["de"])), float(fr.get("ate", m["ate"]))
                    passo = (ate - de) / max(1, len(ws))
                    pal += [[round(de + j * passo, 3), round(de + (j + 1) * passo, 3), x] for j, x in enumerate(ws)]
    return sorted(pal)


def assinatura_transcritor(tr) -> str:
    """O que muda o texto da transcrição sem estar no arquivo: provedor, modelo, beam, temperaturas e o modo em lote/dicas
    do ambiente. As threads e os trabalhadores não entram (medido em 01/12: mesma saída com 2 ou 4 threads e 3 em paralelo)."""
    return hash_obj(type(tr).__name__, getattr(tr, "nome", None), str(getattr(tr, "modelo", None)), getattr(tr, "beam", None),
                    getattr(tr, "temperaturas", None), os.environ.get("EDITOR_WHISPER_LOTE"), os.environ.get("EDITOR_WHISPER_DICAS"))


def adiantar_escuta(edl: dict, cfg, *, mix, stems: dict | None, pasta: pathlib.Path, fontes=None) -> dict:
    """02/12 (item 4): as transcrições que a conferência vai pedir do mix e dos stems, feitas na MONTAGEM, enquanto o vídeo é
    composto (o áudio fica pronto antes). Mesmo transcritor, mesmos nomes e parâmetros da conferência; cada uma é gravada com o
    sha256 do arquivo ouvido em <pasta>/escuta.json. A conferência só usa a que bate (`Conferencia.previa`); a que falta ou não
    bate, ela transcreve como sempre. Só com transcritor local que aceita chamadas simultâneas (faster-whisper): nada pago roda
    aqui. Devolve {"arquivo", "nomes", "s"} ou {} quando não há o que adiantar. Nunca levanta."""
    t0 = time.time()
    try:
        pasta = pathlib.Path(pasta)
        shutil_rm = __import__("shutil").rmtree
        shutil_rm(pasta, ignore_errors=True)
        pasta.mkdir(parents=True, exist_ok=True)
        c = Conferencia(pasta / "_sem_final.mp4", edl, cfg, mix=mix, stems=stems, evidencias=pasta, fontes=fontes)
        tr = c.transcritor()
        if tr is None or not getattr(tr, "concorrente", False):
            return {}
        tarefas = c.tarefas_escuta(CHECAGENS, janelas=False)
        if not tarefas:
            return {}
        n, _ = escuta_paralela(cfg)
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=max(1, min(n, len(tarefas))), thread_name_prefix="escuta-adiantada") as ex:
            futs = {t[0]: (t, ex.submit(c._transcrever_agora, t[0], t[1], t[2], False)) for t in tarefas}
        assin = assinatura_transcritor(tr)
        saida: dict = {}
        for nome, (t, f) in futs.items():
            r = f.result()
            if not isinstance(r, dict) or r.get("erro"):
                continue                              # quebrou: a conferência transcreve de novo (e reprova se quebrar lá)
            saida[nome] = {"sha256": sha256_arquivo(pathlib.Path(t[1])), "normalizar": bool(t[2]), "transcritor": assin, "resultado": r}
        if not saida:
            return {}
        arq = pasta / "escuta.json"
        tmp = pasta / "escuta.json.tmp"
        tmp.write_text(json.dumps(saida, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, arq)
        return {"arquivo": str(arq), "nomes": sorted(saida), "s": round(time.time() - t0, 1)}
    except Exception as e:  # noqa: BLE001 - adiantar é só atalho: nunca derruba a montagem
        return {"erro": f"{type(e).__name__}: {str(e)[:160]}", "s": round(time.time() - t0, 1)}


def carregar_previas(arq) -> dict:
    """O escuta.json da montagem (vazio se não existe ou não se lê)."""
    try:
        if arq and pathlib.Path(arq).is_file():
            d = json.loads(pathlib.Path(arq).read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        pass
    return {}


# Checagens recém-chegadas que ainda estão em revisão: medem e avisam, mas não seguram a entrega. Sai daqui = bloqueia.
# Desde a integração de 19/11, fala_cortada, voz_externa e cobertura_sintonia BLOQUEIAM (ordem do dono: "QA que
# bloqueia"); o recuo para uma delas é explícito no EDL (qa.cortes_confirmados, qa.vozes_confirmadas, plano.cobertura).
# olho_ia (revisão por IA, item C) segue em observação até vermos como se comporta em peças reais.
EM_OBSERVACAO: tuple[str, ...] = ()          # vazio desde 19/11: o olho de IA também segura a entrega (dono: "resolva tudo")

# 02/12 (QA mais rápido, nada afrouxado): checagens de imagem pesadas que não leem o resultado de outra checagem nem mexem no
# estado compartilhado da conferência. Começam juntas, em threads, no início da conferência; o laço segue na ordem de sempre e,
# quando chega a vez delas, só espera o resultado (o item, o passo da mesa e a ordem do relatório não mudam). Medido no v238:
# legenda_sobre_rosto 66 s e zona_segura 14 s, em série. EDITOR_QA_IMAGEM_PARALELA=0 volta ao laço em série.
PARALELAS: tuple[str, ...] = ("legenda_sobre_rosto", "zona_segura")


def _rodar(nome: str, c: Conferencia) -> dict:
    mod = importlib.import_module(f"motor.etapas.qa.{nome}")
    t = time.time()
    try:
        r = mod.checar(c) or {}
    except Exception as e:  # noqa: BLE001 - checagem que quebra reprova (nunca passa calada)
        r = {"ok": False, "detalhe": f"a checagem quebrou: {type(e).__name__}: {e}"[:400]}
    item = {"id": mod.ID, "ok": bool(r.get("ok")), "bloqueia": bool(r.get("bloqueia", mod.BLOQUEIA))}
    for k in ("valor", "detalhe", "evidencia"):
        if r.get(k) is not None:
            item[k] = r[k]
    item.setdefault("detalhe", "")
    if mod.ID in EM_OBSERVACAO and item["bloqueia"]:
        item["bloqueia"] = False
        if not item["ok"]:
            item["detalhe"] = "[em observação, ainda não segura a entrega] " + item["detalhe"]
    item["detalhe"] = (item["detalhe"] + f" [{time.time() - t:.1f} s]").strip()
    return item


def conferir(final, edl: dict, cfg, *, mix=None, stems=None, overlay_dir=None, evidencias=None, fontes=None, cor=None,
             video_chave: str | None = None, so: list[str] | None = None, progresso=None, montagem: dict | None = None,
             previas: dict | None = None, contexto: dict | None = None) -> dict:
    t0 = time.time()
    if previas is None and montagem and os.environ.get("EDITOR_QA_ADIANTADO", "1") != "0":
        previas = carregar_previas(((montagem.get("qa_previo") or {}) if isinstance(montagem.get("qa_previo"), dict) else {}).get("arquivo"))
    c = Conferencia(final, edl, cfg, mix=mix, stems=stems, overlay_dir=overlay_dir, evidencias=evidencias, fontes=fontes, cor=cor,
                    montagem=montagem, previas=previas, contexto=contexto)
    itens = []
    nomes = [n for n in CHECAGENS if not so or n in so]
    pool_img = None
    from motor.etapas import passos
    try:
        # mix, stems e janelas do diálogo transcritos juntos, por baixo das checagens de imagem; se adiantar quebrar, cada
        # checagem transcreve na hora, como antes (mais lento, mesmo texto)
        with contextlib.suppress(Exception):
            c.antecipar(nomes)
        adiantadas: dict = {}
        if os.environ.get("EDITOR_QA_IMAGEM_PARALELA", "1") != "0":
            par = [n for n in nomes if n in PARALELAS]
            if par:
                from concurrent.futures import ThreadPoolExecutor
                pool_img = ThreadPoolExecutor(max_workers=len(par), thread_name_prefix="qa-imagem")
                adiantadas = {n: pool_img.submit(_rodar, n, c) for n in par}
        for i, nome in enumerate(nomes):
            c.ja_reprovou = any((not x["ok"]) and x["bloqueia"] for x in itens)     # checagem paga não roda em versão já reprovada
            # mesa ao vivo: um passo da Lupa por checagem, com o resultado e o achado (o detalhe da checagem, sem o tempo)
            with passos.passo(f"qa.{nome}", ferramenta=f"motor.etapas.qa.{nome}", nome=nome) as ps:
                item = adiantadas.pop(nome).result() if nome in adiantadas else _rodar(nome, c)
                itens.append(item)
                ps.anotar(resultado="ok" if item["ok"] else ("reprovou" if item["bloqueia"] else "aviso"))
                det = re.sub(r"\s*\[\d+(\.\d+)? s\]$", "", item.get("detalhe") or "").strip()
                ps.achou(("reprovou: " if not item["ok"] and item["bloqueia"] else "") + det if det else ("reprovou" if not item["ok"] and item["bloqueia"] else None))
            if progresso:
                progresso((i + 1) / len(nomes), f"Conferência: {nome}")
    finally:
        if pool_img is not None:
            pool_img.shutdown(wait=True, cancel_futures=True)
        c.encerrar()
    rel = {"versao": "1", "projeto": edl.get("projeto", "p"), "video": video_chave or str(final),
           "aprovado": not any((not x["ok"]) and x["bloqueia"] for x in itens), "checagens": itens, "tempo_s": round(time.time() - t0, 1)}
    try:                                                   # 16/12 (fecho da onda 8): o carimbo das réguas de áudio (conserto_local.consertar)
        from motor.etapas import audio_vales as _AV
        if "regua" in (_esquema_qa_props() or ()):
            rel["regua"] = _AV.REGUA_AUDIO
    except Exception:  # noqa: BLE001, S110 - sem o carimbo o conserto trata o relatório como antigo (mede de novo antes de agir)
        pass
    from validar import erros
    e = erros("qa", rel)
    if e:
        raise ErroDefinitivo("relatório de QA fora do schema: " + "; ".join(e[:3]))
    return rel


# 16/12 (onda 7, ordem do dono: "sai a versão e depois olham os quadros para ver o defeito"): as checagens que bloqueiam e só
# precisam do ÁUDIO (mix e stems da montagem, fontes e EDL), nunca do vídeo pronto. O portão (motor/etapas/prevoo.py) monta só o
# áudio e roda ESTAS checagens, pelas MESMAS funções da conferência (_rodar -> checar), antes de gastar o render do vídeo.
CHECAGENS_AUDIO: tuple[str, ...] = ("legenda_x_fala", "fala_cortada", "voz_externa", "tom_sala_sem_voz",
                                     # 16/12 (onda 9): não precisa do vídeo (confiança das análises das fontes e, para a palavra
                                     # suspeita, a segunda transcrição da janela da fonte); só roda quando está em CHECAGENS
                                     "legenda_palavras")


def conferir_audio(edl: dict, cfg, *, mix, stems: dict | None, fontes=None, evidencias=None, so: tuple[str, ...] | list[str] | None = None,
                   contexto: dict | None = None) -> list[dict]:
    """16/12 (onda 7): as checagens de áudio da conferência como função reusável, sem o filme pronto. Mesma `Conferencia`, mesmo
    `_rodar` e mesma ordem de CHECAGENS (legenda_x_fala antes de fala_cortada: a transcrição do mix vem do mesmo cache). O vídeo
    não existe ainda: o caminho do final aponta para o mix (nenhuma destas checagens lê o vídeo; `fala_cortada` e `legenda_x_fala`
    usam `c.mix` quando ele existe). Devolve os itens no formato do relatório ({id, ok, bloqueia, valor?, detalhe, evidencia?}).
    Checagem que quebra reprova (o `_rodar` de sempre)."""
    nomes = [n for n in CHECAGENS if n in (so or CHECAGENS_AUDIO) and n in CHECAGENS_AUDIO]
    evid = pathlib.Path(evidencias) if evidencias else pathlib.Path(mix).parent / "portao"
    c = Conferencia(pathlib.Path(mix), edl, cfg, mix=mix, stems=stems, evidencias=evid, fontes=fontes, contexto=contexto)
    itens = []
    try:
        with contextlib.suppress(Exception):
            c.antecipar(nomes)
        for nome in nomes:
            c.ja_reprovou = any((not x["ok"]) and x["bloqueia"] for x in itens)
            itens.append(_rodar(nome, c))
    finally:
        c.encerrar()
    return itens


def _resumo_no_passo(rel: dict) -> None:
    """'Passou em 20 de 21 conferências' no passo raiz do QA (mesa ao vivo)."""
    from motor.etapas import passos
    total = len(rel.get("checagens") or [])
    ok = sum(1 for x in rel.get("checagens") or [] if x.get("ok"))
    seguram = [x["id"] for x in rel.get("checagens") or [] if not x.get("ok") and x.get("bloqueia")]
    passos.anotar(aprovadas=ok, total=total)
    passos.achou(f"Passou em {ok} de {total} conferências" + (f"; segurou a entrega: {', '.join(seguram[:4])}" if seguram else ""))


def resumo(rel: dict) -> str:
    falhas = [f"{x['id']}: {x.get('detalhe', '')}" for x in rel["checagens"] if not x["ok"] and x["bloqueia"]]
    return "aprovado" if rel["aprovado"] else "reprovado — " + " | ".join(falhas)


def resumo_coluna(rel: dict, chave: str) -> dict:
    """O que vai na coluna versoes.qa: JSON curto que o site lê direto (aprovado + cada checagem), e a chave do relatório."""
    return {"aprovado": rel["aprovado"], "chave": chave, "tempo_s": rel.get("tempo_s"),
            "checagens": [{"id": x["id"], "ok": x["ok"], "bloqueia": x["bloqueia"], "detalhe": (x.get("detalhe") or "")[:200]}
                          for x in rel["checagens"]]}


def chave_conferencia(sha: str, edl: dict) -> str:
    """O que decide se um qa.json antigo ainda vale: o arquivo conferido (sha256), o conjunto de checagens (e quais estão em
    observação, que muda o que bloqueia), o EDL inteiro
    (edl.qa traz as dispensas: cortes_confirmados, vozes_confirmadas, falas_confirmadas) e as regras da memória do dono.
    Lição de 19/11: com a chave só no sha256, as três checagens novas nunca rodavam num final já conferido."""
    try:
        from motor.memoria.loja import Loja
        regras = Loja().checagens()
    except Exception:  # noqa: BLE001 - sem memória, a chave muda quando ela voltar (e o QA roda de novo)
        regras = None
    return hash_obj(sha, list(CHECAGENS), list(EM_OBSERVACAO), edl, regras, reguas_das_checagens())


def reguas_das_checagens() -> dict:
    """21/12: a régua de uma checagem que mudou a MEDIDA também invalida o relatório guardado (o «Conferir de novo» aparece e o
    relatório antigo não é reaproveitado). Só entra aqui a checagem que declara `REGUA`."""
    out = {}
    try:
        from motor.etapas.qa import legenda_contraste
        out["legenda_contraste"] = legenda_contraste.REGUA
        from motor.etapas.qa import fatos as _fatos
        out["fatos"] = _fatos.REGUA
        from motor.etapas.qa import legenda_palavras as _lp
        out["legenda_palavras"] = _lp.REGUA
        from motor.etapas.qa import zona_segura as _zs
        out["zona_segura"] = _zs.REGUA
        from motor.etapas.qa import olho_ia as _olho
        out["olho_ia"] = f"{_olho.VERSAO}.{_olho.REGRA}"                        # 22/12: a batida v16 caiu por alarme falso e não dava para conferir de novo
    except Exception:  # noqa: BLE001
        pass
    return out


def pode_reaproveitar(ant: dict, chave_ant: str | None, chave: str) -> bool:
    """Função pura: o relatório antigo só vale se a chave bate E ele traz toda checagem de CHECAGENS."""
    return bool(chave_ant) and chave_ant == chave and set(CHECAGENS) <= {x.get("id") for x in ant.get("checagens") or []}


# 16/12 (onda 8, ordem do dono: "é para usar tudo"): o JÚRI CEGO roda sozinho no fim da conferência. Toda versão que PASSOU é
# comparada com a anterior aprovada do mesmo projeto (qa/juri_cego.aviso_da_conferencia) e o resultado entra como AVISO: nunca
# muda `aprovado`, nunca bloqueia, nunca libera, gasto zero. Versão reprovada não é julgada.
# Onde o aviso aparece: no passo da mesa ("qa.juri_cego"), na coluna versoes.qa (o site lista checagem que não bloqueia como
# aviso), na saída do job e em saidas/<p>/<v>/juri_cego.json. No qa.json ele só entra como checagem quando o contrato
# (qa.schema.json, enum de `id`, de outro escritor) aceitar "juri_cego": id fora do enum deixaria o relatório fora do schema.
def juri_no_fim(ctx, arm, p: str, v: str, rel: dict) -> dict | None:
    """O item de aviso do júri para a versão aprovada (None se reprovada, sem anterior aprovada, desligado ou em falha).
    `rel` não muda de `aprovado`; ganha a checagem "juri_cego" só se o schema aceitar. Nunca levanta."""
    try:
        if not isinstance(rel, dict) or rel.get("aprovado") is not True or os.environ.get("EDITOR_JURI_CEGO", "1") == "0":
            return None
        from motor.etapas import passos
        from motor.etapas.qa import juri_cego as JC
        with passos.passo("qa.juri_cego", ferramenta="motor.etapas.qa.juri_cego", nome="juri_cego") as ps:
            item = JC.aviso_da_conferencia(arm, p, v, con=getattr(ctx, "con", None), qa=rel)
            if item is None:
                ps.anotar(resultado="ok")
                ps.achou("Sem versão anterior aprovada para comparar.")     # fecho: não afirma «primeira» (pode haver anterior sem EDL)
                return None
            ps.anotar(resultado="ok" if item["ok"] else "aviso")
            ps.achou(item["detalhe"])
        aceitos = ids_do_schema()
        if aceitos is not None and JC.ID in aceitos:
            antes = list(rel.get("checagens") or [])
            rel["checagens"] = [x for x in antes if x.get("id") != JC.ID] + [item]
            from validar import erros
            if erros("qa", rel):                           # o contrato não aceitou o formato: o relatório fica como estava
                rel["checagens"] = antes
        return item
    except Exception as e:  # noqa: BLE001 - o júri é aviso: nunca derruba nem muda a conferência
        import logging
        logging.getLogger("motor.qa").warning("júri cego de %s/%s não rodou: %s", p, v, e)
        return None


def _coluna_com_juri(col: dict, item: dict | None) -> dict:
    """A coluna versoes.qa com o aviso do júri (uma checagem que não bloqueia; o site mostra como aviso)."""
    if not item:
        return col
    col = dict(col)
    col["checagens"] = [x for x in col.get("checagens") or [] if x.get("id") != item["id"]] + [
        {"id": item["id"], "ok": item["ok"], "bloqueia": False, "detalhe": (item.get("detalhe") or "")[:200]}]
    return col


def _saida_juri(item: dict | None) -> dict:
    return {"juri_cego": {"veredito": (item.get("valor") or {}).get("veredito"), "aviso": item.get("detalhe"),
                          "pior_em": (item.get("valor") or {}).get("pior_em"), "melhor_em": (item.get("valor") or {}).get("melhor_em")}} if item else {}


@etapa("qa")
def etapa_qa(ctx) -> dict:
    from motor.etapas.montagem.comum import Fontes
    p, v = ctx.projeto, ctx.alvo or "v1"
    arm = ctx.armazenamento
    base = f"saidas/{p}/{v}"
    for k in ("edl.json", "final.mp4", "montagem.json"):
        if not arm.existe(f"{base}/{k}"):
            raise ErroDefinitivo(f"QA sem {base}/{k}")
    edl = json.loads(pathlib.Path(arm.caminho_local(f"{base}/edl.json")).read_text(encoding="utf-8"))
    mont = json.loads(pathlib.Path(arm.caminho_local(f"{base}/montagem.json")).read_text(encoding="utf-8"))
    final = pathlib.Path(arm.caminho_local(f"{base}/final.mp4"))
    sha = sha256_arquivo(final)
    chave = chave_conferencia(sha, edl)
    if arm.existe(f"{base}/qa.json") and arm.existe(f"{base}/qa.sha256") and arm.existe(f"{base}/qa.chave"):
        ant = json.loads(pathlib.Path(arm.caminho_local(f"{base}/qa.json")).read_text(encoding="utf-8"))
        chave_ant = pathlib.Path(arm.caminho_local(f"{base}/qa.chave")).read_text().strip()
        if pathlib.Path(arm.caminho_local(f"{base}/qa.sha256")).read_text().strip() == sha and pode_reaproveitar(ant, chave_ant, chave):
            ainda_e_minha(ctx)                              # 10/12: conferência parada não muda o estado da versão
            juri = juri_no_fim(ctx, arm, p, v, dict(ant))    # 16/12 (onda 8): aviso; a cópia não mexe no relatório guardado
            ctx.con.execute("UPDATE versoes SET estado=?, qa=? WHERE projeto=? AND id=? AND estado!='entregue'",
                            ("aprovada_qa" if ant["aprovado"] else "reprovada_qa",
                             json.dumps(_coluna_com_juri(resumo_coluna(ant, f"{base}/qa.json"), juri), ensure_ascii=False), p, v))
            _resumo_no_passo(ant)
            return {"aprovado": ant["aprovado"], "reaproveitado": True, "resumo": resumo(ant), "sha256": sha,
                    "checagens": [x for x in ant["checagens"] if not x["ok"] and x["bloqueia"]], **_externo(edl), **_saida_juri(juri)}
    stems = {n: str(arm.caminho_local(k)) for n, k in (mont.get("chaves", {}).get("stems") or {}).items()}
    for n, local in (mont.get("stems_locais") or {}).items():        # stem privado (som do banco isolado): só no disco de trabalho
        if n not in stems and local and pathlib.Path(local).exists():
            stems[n] = str(local)
    mix = arm.caminho_local(mont["chaves"]["mix"]) if mont.get("chaves", {}).get("mix") else None
    evid = pathlib.Path(ctx.cfg.dados) / "tmp" / "qa" / p / v
    rel = conferir(final, edl, ctx.cfg, mix=mix, stems=stems, overlay_dir=mont.get("overlay_dir"), evidencias=evid, cor=mont.get("cor"),
                   fontes=Fontes(edl, arm, ctx.cfg.dados), video_chave=f"{base}/final.mp4", progresso=ctx.progresso, montagem=mont,
                   contexto=contexto_da_etapa(ctx.con, arm, p, v, edl))
    for arq in sorted(evid.glob("*")):
        if arq.is_file() and not arq.name.startswith("_"):
            arm.gravar(f"{base}/qa/{arq.name}", arq)
    import io
    aprovado_antes = rel["aprovado"]
    juri = juri_no_fim(ctx, arm, p, v, rel)                 # 16/12 (onda 8): júri cego automático, só aviso (versão aprovada)
    rel["aprovado"] = aprovado_antes                        # o júri nunca libera nem segura: o veredito da conferência é este
    arm.gravar(f"{base}/qa.json", io.BytesIO(json.dumps(rel, ensure_ascii=False, indent=1).encode()))
    arm.gravar(f"{base}/qa.sha256", io.BytesIO(sha.encode()))
    arm.gravar(f"{base}/qa.chave", io.BytesIO(chave.encode()))
    ainda_e_minha(ctx)                                      # 10/12: conferência parada não muda o estado da versão
    ctx.con.execute("UPDATE versoes SET estado=?, qa=? WHERE projeto=? AND id=?",
                    ("aprovada_qa" if rel["aprovado"] else "reprovada_qa",
                     json.dumps(_coluna_com_juri(resumo_coluna(rel, f"{base}/qa.json"), juri), ensure_ascii=False), p, v))
    _resumo_no_passo(rel)
    # saída curta (vai para o job e, se reprovar, para a próxima direção corrigir)
    return {"aprovado": rel["aprovado"], "resumo": resumo(rel), "sha256": sha,
            "checagens": [{"id": x["id"], "ok": False, "detalhe": x.get("detalhe", ""), "valor": x.get("valor")}
                          for x in rel["checagens"] if not x["ok"] and x["bloqueia"]], **_externo(edl), **_saida_juri(juri)}


def contexto_da_etapa(con, arm, p: str, v: str, edl: dict) -> dict:
    """15/12 (onda 3): o contexto das checagens novas, lido do banco e do armazenamento. Cada parte que falha fica de fora
    (a checagem cai no que o EDL tem); nunca derruba a conferência. Não entra na chave da conferência de propósito: a entrega
    confere a mesma chave (`entrega.py`), e o que muda aqui (pedido novo, outro filme guardado) já vem com versão nova.
    - projeto: o projeto do job (a fala_cortada lê por ele os pedidos do dono no banco; nunca pelo EDL);
    - pedidos: a lista viva do projeto (projetos.dados["pedidos"], sem os revogados), com a assinatura de antes de cada pedido;
    - atendidos_antes: os itens de mudança já atendidos numa versão anterior (pedido_atendido.atendidos_antes);
    - direcao: a direção que gerou a versão (direcao_<n>.json; a do conserto rápido é a da versão de origem, `origem.de`);
    - historico: os últimos filmes de outros projetos (variedade.carregar_historico)."""
    out: dict = {"projeto": p, "versao": v}             # 16/12 (corte pedido): o projeto do JOB; a fala_cortada lê os pedidos do dono por ele
    # 17/12 (onda 11, A2): a versão vai no livro de gastos do olho do pedido_atendido (custo por filme e por versão)
    try:
        from motor import pedido as PED
        r = con.execute("SELECT dados FROM projetos WHERE id=?", (p,)).fetchone()
        out["pedidos"] = PED.vivos(json.loads((r["dados"] if r else None) or "{}"))
    except Exception:  # noqa: BLE001, S110 - sem a lista, pedido_atendido usa as restrições do EDL
        pass
    try:        # 22/12: o pedido do começo e o nome do projeto são fonte do texto de tela (fatos: «só o dito vai para a tela»)
        ped = arm.ler_json(f"projetos/{p}/pedido.json")
        out["pedido"] = {k: ped[k] for k in ("texto", "cliente", "obrigatorio") if ped.get(k)}
        r = con.execute("SELECT nome FROM projetos WHERE id=?", (p,)).fetchone()
        out["nome_projeto"] = (r["nome"] if r else None) or ""
    except Exception:  # noqa: BLE001, S110 - sem o pedido, vale o que o resolvedor guardou no EDL (origem.texto_dito)
        pass
    try:
        # 15/12 (fechamento da onda 3): item de mudança já atendido numa versão anterior não segura a versão que volta ao que
        # era (o dono pediu «volta a música de antes»): os EDLs desde a versão que respondeu ao pedido mostram o que já foi feito
        from motor.etapas.qa import pedido_atendido as PA
        out["atendidos_antes"] = PA.atendidos_antes(out.get("pedidos"), v, lambda n: arm.ler_json(f"saidas/{p}/v{n}/edl.json"))
    except Exception:  # noqa: BLE001, S110 - sem o histórico, o item de mudança não atendido segura (como antes)
        pass
    try:
        vistos, alvo = set(), v
        while alvo and alvo not in vistos and len(vistos) < 12:
            vistos.add(alvo)
            n = int(re.sub(r"\D", "", str(alvo)) or 0)
            try:
                out["direcao"] = arm.ler_json(f"projetos/{p}/direcao_{n}.json")
                break
            except Exception:  # noqa: BLE001 - versão sem direção própria (conserto rápido): a da origem
                alvo = ((arm.ler_json(f"saidas/{p}/v{n}/edl.json") if alvo != v else edl).get("origem") or {}).get("de")
    except Exception:  # noqa: BLE001, S110 - sem a direção, taxa_fala não acha decisão (só avisa)
        pass
    try:
        from motor.etapas.qa import variedade
        out["historico"] = variedade.carregar_historico(arm, con, p)
    except Exception:  # noqa: BLE001, S110 - sem histórico, variedade diz que não comparou
        pass
    return out


def _externo(edl: dict) -> dict:
    """02/12: EDL mandado de fora (POST .../edl) vai na saída: reprovado, o pipeline para na 1a vez (sem laço de conserto local)."""
    from motor.etapas.conserto_local import veio_de_fora
    ce = veio_de_fora(edl)
    return {"edl_externo": ce} if ce else {}


__all__ = ["conferir", "Conferencia", "normalizar", "resumo", "CHECAGENS", "hash_obj", "gravar_json"]


# 16/12 (onda 7, fecho; Super Kal p_89aa45e10e: `tom_sala_sem_voz` segurou a V8 e a V9 com "modulação do envelope 6,8 dB (tem
# modulação de fala)"; o conserto trocou o trecho de origem e o número não mexeu: 6,88 -> 6,84 dB). A régua media o desvio do
# envelope de 50 ms do stem INTEIRO, em banda cheia. Reconstruído do EDL da V9 e da fonte C01 (a001.wav), com a curva de nível
# da cama que a montagem relatou: a modulação não era fala. Era (1) a automação da cama, que segue o fundo de cada trecho de
# fala (-60 a -36 dB, degraus nas emendas: 6,84 dB, o número exato da V9) e (2) o ronco grave do carro em C01 (abaixo de
# 120 Hz, banda estreita: o envelope balança devagar), que parado media 2,71 dB. Nenhum dos dois é sílaba. Agora a régua mede o
# que é fala: o envelope de 50 ms na BANDA DE FALA (250 a 4000 Hz, onde mora a sílaba) menos o nível lento (mediana móvel de
# 1 s: o degrau da cama e o "respiro" do lugar saem; a sílaba, 4 a 8 por segundo, fica). Medido (régua antiga -> nova, limite
# 2,5): tom C01 parado 2,71 -> 0,37; cama da V9 6,84 -> 0,38; fala real C03 5,51 -> 5,34, C04 5,67 -> 6,28, C01 3,45 -> 8,04;
# fala real 12 dB ABAIXO do tom, misturada nele, 2,55 -> 3,24 (a régua nova ouve mais fala, não menos).
BANDA_FALA_HZ = (250.0, 4000.0)
NIVEL_LENTO_S = 1.0


def modulacao_db(arq) -> float:
    """Desvio padrão (dB) da modulação de SÍLABA: envelope de 50 ms na banda de fala (BANDA_FALA_HZ) menos o nível lento (mediana
    móvel de NIVEL_LENTO_S), sem os 2 s das pontas. Fala tem sílabas (>= 3-5 dB); o tom de sala difuso (espectro médio + fase
    aleatória), com ou sem a automação de nível da cama, fica abaixo de 1 dB. Usado para provar 'sem voz por construção'."""
    import soundfile as sf
    x, sr = sf.read(str(arq), dtype="float32")
    return modulacao_silaba(x, sr)


def modulacao_silaba(x, sr: int) -> float:
    """`modulacao_db` num array (mono ou estéreo)."""
    import numpy as np
    from scipy.ndimage import median_filter
    from scipy.signal import butter, sosfiltfilt
    x = np.asarray(x, np.float64)
    if x.ndim > 1:
        x = x.mean(1)
    x = x[2 * sr:-2 * sr] if len(x) > 6 * sr else x
    h = int(0.05 * sr)
    n = len(x) // h
    if n < 10:
        return 99.0
    if len(x) > 64:
        hi = min(BANDA_FALA_HZ[1], sr / 2 * 0.95)
        x = sosfiltfilt(butter(4, [BANDA_FALA_HZ[0], hi], btype="band", fs=sr, output="sos"), x)
    env = 20 * np.log10(np.sqrt(np.mean(x[:n * h].reshape(n, h) ** 2, axis=1)) + 1e-9)
    k = max(3, int(round(NIVEL_LENTO_S / 0.05)) | 1)
    return float(np.std(env - median_filter(env, size=k, mode="nearest")))
