"""Corte de fala no VALE, com a régua da conferência, do lado de quem corta (resolvedor).

Por que existe (Bastidor 27/11, v139 a v162): o resolvedor cortava cada peça no fim da última palavra do Whisper, e a voz real
continuava 150 a 450 ms («receio» no C11: corte em 72,62 s, voz até 72,91 s; «Sensacional» no C08: o chiado do "s" seguia;
«câmera» no C15: a palavra seguinte colada). Toda direção nova saía com 11 a 24 peças reprovadas em `fala_cortada` e o conserto
levava 5 a 8 rodadas de 5 min. Aqui a primeira montagem já sai certa.

A régua NÃO é copiada: cada candidato a corte passa pelas mesmas funções que a conferência usa.
- fim: `audio_fala.corte_final_ok` (régua 1, com o chiado de "s"/"x"), `qa.fala_cortada.medir_corte` (régua 2, a cauda da
  última sílaba) e `qa.fala_cortada.reguas_do_fim` (régua 3, corte dentro de palavra da transcrição);
- começo: `audio_fala.corte_inicial_ok` (régua 1, com o resto de palavra de `comeco_colado`).
O envelope é o da conferência: `audio_fala.envelope` do arquivo INTEIRO da fonte a 16 kHz (o limiar fala x ambiente depende do
arquivo todo), lido pelo mesmo `ler_audio`, mais o envelope cheio de 10 ms da régua 2 (`fala_cortada.envelope_db`). Os candidatos
ficam na grade de 10 ms do arquivo: nessa grade a janela da régua 2 (que começa 1,0 s antes do corte) cai nos mesmos quadros do
envelope inteiro, e a decisão daqui bate com a da conferência quadro a quadro.

Busca (por ponta): o corte atual passa? fica. Senão, o vale que passa mais perto, até FORA (0,45 s) para fora e DENTRO (0,12 s)
para dentro, sem entrar na primeira/última palavra da peça; dentro do trecho que passa, o corte fica a MARGEM (50 ms) da voz.
Sem vale (fala colada à palavra seguinte, sem pausa): a peça anda até a próxima pausa que passa, no máximo ESTENDER_MAX (1,2 s);
nem assim: o corte vai para o ponto mais baixo da janela e a ponta volta marcada `colada` (quem chama avisa no EDL).

Cache: `envelope_fonte` grava as curvas (10 ms, float32, ~100 valores por segundo) em `derivados/.../fala_env_*.npz`, com o
tamanho e a data do áudio para invalidar. A análise não muda (mudar a assinatura dela refaria todas as análises).
"""
from __future__ import annotations

import hashlib
import io
import math
import pathlib

import numpy as np

from motor import audio_fala as AF

SR = 16000                  # o mesmo da conferência (qa/fala_cortada.SR_FALA)
PASSO = AF.PASSO            # 10 ms
FORA = 0.45                 # busca do vale para fora da peça
DENTRO = 0.12               # e para dentro
ESTENDER_MAX = 1.2          # sem vale: a peça anda até a próxima pausa, no máximo isto
MARGEM = 0.05               # dentro do trecho que passa, o corte fica a 50 ms da voz (respiro; a montagem faz fade de 25 ms)
PALAVRA_DENTRO = 0.04       # a ponta não entra mais que isto na primeira/última palavra da peça (régua 3 do QA tolera 40/50 ms)
EXPANDIR = 0.30             # quanto se anda para medir o trecho que passa
PAUSA_JUNTA = 0.06          # falas seguidas da mesma fonte com menos que isto entre as pontas no vale viram uma peça só
FADE_CAUDA = 0.06           # corte sem vale limpo (cauda curta, murmúrio logo depois): a peça sai com fade de 60 ms
VERSAO_CACHE = 1


# ------------------------------------------------------------------ envelope (o mesmo da conferência)
def envelope(x: np.ndarray, sr: int = SR, *, vad: bool = False) -> dict:
    """`audio_fala.envelope` (régua 1) + `db_cheio`, o envelope de 10 ms em banda cheia da régua 2.
    16/12 (fechamento da onda 6): `vad=True` = a régua com o Silero (só para a direção nova; ver audio_fala.contrato_onda6)."""
    from motor.etapas.qa import fala_cortada as FC
    x = x.mean(1) if x.ndim > 1 else x
    env = AF.envelope(x, sr, vad=vad)
    env["db_cheio"] = FC.envelope_db(np.asarray(x, np.float32), sr)
    return env


def _para_npz(env: dict, assinatura: list) -> bytes:
    buf = io.BytesIO()
    escalares = {k: np.float64(env[k]) for k in ("piso", "alto", "limiar", "limiar_hf") if k in env}
    arrays = {k: np.asarray(env[k], np.float32) for k in ("db", "db_hf", "db_cheio") if k in env}
    np.savez(buf, versao=np.int64(VERSAO_CACHE), assinatura=np.array([str(a) for a in assinatura]), **escalares, **arrays)
    return buf.getvalue()


def _de_npz(dados, assinatura: list) -> dict | None:
    with np.load(dados, allow_pickle=False) as z:
        if int(z["versao"]) != VERSAO_CACHE or [str(a) for a in z["assinatura"]] != [str(a) for a in assinatura]:
            return None
        env = {k: float(z[k]) for k in ("piso", "alto", "limiar", "limiar_hf") if k in z.files}
        env.update({k: np.asarray(z[k], np.float64) for k in ("db", "db_hf", "db_cheio") if k in z.files})
    return env


def chave_cache(chave_audio: str, vad: bool = False) -> str:
    """Onde mora a curva de uma fonte: ao lado do áudio quando ele já está em derivados/, senão em derivados/fala_env/.
    16/12 (fechamento da onda 6): a curva com o Silero mora em outro arquivo (`_vad`); a de volume (filmes antigos) fica intacta."""
    h = hashlib.sha1(chave_audio.encode()).hexdigest()[:10]
    p = pathlib.PurePosixPath(chave_audio)
    suf = "_vad" if vad else ""
    if chave_audio.startswith("derivados/"):
        return str(p.parent / f"fala_env_{p.stem}_{h}{suf}.npz")
    return f"derivados/fala_env/{h}{suf}.npz"


def ouvido(arm=None, cfg=None):
    """`ouvir(chave_audio) -> envelope | None` com cache por fonte. `arm` (armazem_b.Armazem) resolve a chave e guarda a curva;
    sem `arm`, a chave é um caminho de arquivo (testes) e o cache fica só na memória. Áudio que não se lê: None (o resolvedor
    segue com o corte antigo e a conferência continua sendo a régua)."""
    from motor.etapas.montagem.comum import ler_audio
    memo: dict = {}
    crus: dict = {}
    assin: list = []

    def _caminho(chave: str) -> pathlib.Path:
        return pathlib.Path(arm.caminho(chave)) if arm is not None else pathlib.Path(chave)

    def audio(chave: str):
        """Áudio cru a 16 kHz da fonte (só o diálogo pede, para comparar as vozes); None quando não se lê."""
        if chave not in crus:
            try:
                crus[chave] = ler_audio(_caminho(chave), sr=SR, cfg=cfg)
            except Exception:  # noqa: BLE001
                crus[chave] = None
        return crus[chave]

    def assinador():
        """A assinatura de voz da conferência (falante.Assinador); sem modelo, None (fica só a altura da voz)."""
        if not assin:
            try:
                from motor.etapas.falante import Assinador
                assin.append(Assinador(cfg))
            except Exception:  # noqa: BLE001
                assin.append(None)
        return assin[0]

    def ouvir(chave: str) -> dict | None:
        if not chave:
            return None
        vad = bool(ouvir.vad) and AF.vad_ligado()      # 16/12 (fechamento da onda 6): a direção nova liga (direcao._resolver_uma)
        mk = (chave, vad)
        if mk in memo:
            return memo[mk]
        env = None
        try:
            caminho = _caminho(chave)
            st = caminho.stat()
            assinatura = [chave, st.st_size, int(st.st_mtime)] + (["vad"] if vad else [])
            ck = chave_cache(chave, vad)
            if arm is not None and arm.existe(ck):
                try:
                    env = _de_npz(arm.caminho(ck), assinatura)
                except (OSError, ValueError, KeyError):
                    env = None
            if env is None:
                env = envelope(ler_audio(caminho, sr=SR, cfg=cfg), SR, vad=vad)
                if arm is not None:
                    try:
                        arm.gravar_bytes(ck, _para_npz(env, assinatura))
                    except OSError:
                        pass
        except Exception:  # noqa: BLE001 - sem áudio: o corte fica como o resolvedor fazia e a conferência decide
            env = None
        memo[mk] = env
        return env
    ouvir.vad = False                                  # 16/12 (fechamento): volume de antes até a direção nova pedir o Silero
    ouvir.audio = audio
    ouvir.assinador = assinador
    return ouvir


# ------------------------------------------------------------------ a régua (a da conferência, chamada daqui)
def medir_corte(env: dict, x: float) -> dict:
    """Régua 2 da conferência (`fala_cortada.medir_fim`) no envelope inteiro: a janela [x - 1,0; x + 0,6] da conferência começa
    num múltiplo de 10 ms quando x está na grade, e cai nos mesmos quadros de `db_cheio`."""
    from motor.etapas.qa import fala_cortada as FC
    e = env["db_cheio"]
    c = int(round(x / PASSO))
    a = max(0, c - int(round(FC.ANTES / PASSO)))
    janela = np.asarray(e[a:c + int(round(FC.DEPOIS / PASSO))], np.float32)
    return FC.medir_corte(janela, min(len(janela), c - a), piso_r2(env))


def piso_r2(env: dict) -> float | None:
    """16/12 (onda 7): o piso da fonte da régua 2 (`fala_cortada.piso_da_fonte`, p10 do `db_cheio` do arquivo inteiro), o mesmo
    que a conferência passa à `medir_corte` quando a janela não tem contraste. Guardado no próprio envelope (`piso_r2`)."""
    from motor.etapas.qa import fala_cortada as FC
    if "piso_r2" not in env:
        env["piso_r2"] = FC.piso_da_fonte(env["db_cheio"]) if len(env.get("db_cheio", [])) else None
    return env["piso_r2"]


# 16/12 (onda 7, Super Kal p_89aa45e10e, v1/v4/v7/v8/v9 reprovadas pelo MESMO fim «muito» de C03): a régua 4 da conferência
# reprova o fim quando a voz está ATIVA no corte (régua 2, `medir_corte`) E o Whisper não reconhece a última palavra no mix.
# Quem corta não tem o mix (ele nasce depois), e chamava `reguas_do_fim` com ouvida=None: a régua 4 nunca disparava deste lado,
# o corte em 44,37 s (voz ativa, -6,7 dB do pico) saía "ok" e a versão nascia condenada a uma moeda. Na V9, 7 das 10 últimas
# palavras NÃO foram reconhecidas no mix (música por cima). Aqui a régua 4 vale com a hipótese que a conferência tem de
# aceitar como provável: a palavra não será ouvida. Fim com a voz ativa no corte não passa; quem corta procura o vale, estende
# ou devolve a ponta marcada `colada` (e o portão segura antes de montar). Mesma função, mesmo envelope: se a régua 2 da
# conferência mudar, este lado muda junto.
OUVIDA_NO_MIX = False


def fim_passa(env: dict, x: float, pal: list | None = None, off: float = 0.0, ouvida: bool | None = OUVIDA_NO_MIX) -> tuple[bool, str]:
    """O fim em `x` (tempo do ARQUIVO) passa nas réguas 1, 2, 3 e 4 da conferência? `pal` em tempo da fonte (x + off).
    `ouvida`: a última palavra será ouvida no mix? Padrão (16/12): não (régua 4 pessimista); None desliga a régua 4 (antes)."""
    from motor.etapas.qa import fala_cortada as FC
    ok, motivo = AF.corte_final_ok(env, x)
    if not ok:
        return False, motivo
    motivos, _ = FC.reguas_do_fim({"id": "-"}, x + off, medir_corte(env, x), pal, ouvida, None)
    return (not motivos), "; ".join(motivos)


def motivos_do_fim(env: dict, x: float, pal: list | None = None, off: float = 0.0) -> list[dict]:
    """16/12 (onda 7): por que o fim em `x` (tempo do arquivo) seria reprovado pela conferência, régua a régua:
    [{"regua": "audio_fala" | "cauda" | "palavras_fonte" | "mix", "motivo"}]. Vazio = passa. Os nomes são os de
    `qa.fala_cortada.checar` (o portão compara com a conferência sem traduzir)."""
    from motor.etapas.qa import fala_cortada as FC
    out = []
    ok, motivo = AF.corte_final_ok(env, x)
    if not ok:
        out.append({"regua": "audio_fala", "motivo": motivo})
    motivos, _ = FC.reguas_do_fim({"id": "-"}, x + off, medir_corte(env, x), pal, OUVIDA_NO_MIX, None)
    for mot in motivos:
        out.append({"regua": "cauda" if "sílaba" in mot else ("palavras_fonte" if "dentro da palavra" in mot else "mix"), "motivo": mot})
    return out


def inicio_passa(env: dict, x: float) -> tuple[bool, str]:
    """O começo em `x` (tempo do arquivo) passa na régua 1 da conferência (som partido, resto de palavra)?"""
    return AF.corte_inicial_ok(env, x)


# ------------------------------------------------------------------ busca do vale
def _grade(t: float) -> float:
    return round(round(t / PASSO) * PASSO, 2)


def _vale(env: dict, a: float, b: float) -> float:
    e = env["db"]
    i, j = max(0, int(round(a / PASSO))), min(len(e), int(round(b / PASSO)) + 1)
    return round((i + int(np.argmin(e[i:j]))) * PASSO, 2) if j > i else _grade(a)


def _procurar(passa, x: float, lo: float, hi: float, lado: str) -> float | None:
    """Ponto da grade que passa mais perto de x em [lo, hi]; dentro do trecho que passa, a MARGEM da voz (lado "fim": a voz
    fica à esquerda do trecho; "inicio": à direita)."""
    n_lo, n_hi = int(math.ceil(lo / PASSO - 1e-6)), int(math.floor(hi / PASSO + 1e-6))
    c = int(round(x / PASSO))
    memo: dict = {}

    def ok(k: int) -> bool:
        if k not in memo:
            memo[k] = n_lo <= k <= n_hi and k >= 0 and passa(round(k * PASSO, 2))
        return memo[k]
    achou = None
    for d in range(0, max(c - n_lo, n_hi - c) + 1):
        for k in ((c + d, c - d) if lado == "fim" else (c - d, c + d)):
            if ok(k):
                achou = k
                break
        if achou is not None:
            break
    if achou is None:
        return None
    r0 = r1 = achou
    passos_max = int(round(EXPANDIR / PASSO))
    while r0 - 1 >= n_lo and achou - (r0 - 1) <= passos_max and ok(r0 - 1):
        r0 -= 1
    while r1 + 1 <= n_hi and (r1 + 1) - achou <= passos_max and ok(r1 + 1):
        r1 += 1
    m = int(round(MARGEM / PASSO))
    k = min(r0 + m, (r0 + r1) // 2) if lado == "fim" else max(r1 - m, (r0 + r1 + 1) // 2)
    return round(k * PASSO, 2)


def _quer_estender(estender, lado: str, x: float, s: float) -> bool:
    """`estender` é True/False ou uma função (lado, corte atual, corte estendido) -> bool (o diálogo pergunta se é a mesma pessoa)."""
    return estender(lado, x, s) if callable(estender) else bool(estender)


def _cauda(env: dict, x0: float, lo: float, hi: float, pal: list | None, off: float) -> float:
    """Sem vale que passe (cauda curta, chiado, murmúrio de outra pessoa logo depois): o ponto mais baixo logo depois da cauda,
    entre os que passam na régua 2 da conferência (`medir_corte` + `reguas_do_fim`) e não caem dentro de palavra. Ninguém passa:
    o mais baixo fora de palavra. Até FORA (450 ms) depois do corte atual e nunca depois de `hi`."""
    from motor.etapas.qa import fala_cortada as FC
    e = env["db"]
    a = max(x0, lo)
    if hi < a:                                             # a próxima palavra começa antes: o corte fica no começo dela
        return round(min(x0, hi), 2)
    ks = range(int(math.ceil(a / PASSO - 1e-6)), int(math.floor(hi / PASSO + 1e-6)) + 1)
    fora = [k for k in ks if 0 <= k < len(e) and not _dentro_de_palavra(pal, k * PASSO + off)]
    bons = [k for k in fora if not FC.reguas_do_fim({"id": "-"}, k * PASSO + off, medir_corte(env, k * PASSO), pal, OUVIDA_NO_MIX, None)[0]]
    pool = bons or fora
    if not pool:
        return round(a, 2)
    return round(min(pool, key=lambda k: (float(e[k]), k)) * PASSO, 2)


def ajustar_fim(env: dict, x: float, piso: float | None = None, pal: list | None = None, off: float = 0.0,
                teto: float | None = None, estender=True, prox: float | None = None, dialogo=None,
                ini_peca: float | None = None) -> dict:
    """Fim novo (tempo do arquivo) para o corte em `x`.

    `piso`: não corta antes daqui (fim da última palavra da peça menos PALAVRA_DENTRO); `teto`: não passa daqui (outra fala da
    direção, fim do áudio). `prox` (tempo do ARQUIVO): começo da próxima palavra transcrita que a peça não leva. Sem estender, o
    corte NUNCA passa dela (v173: o vale caía dentro de «bastidores» e «Trazer»); só a extensão até o fim de uma palavra com
    vale passa, e aí a peça leva a palavra. `estender`: True/False ou função (lado, x, s) -> bool (diálogo: só a mesma pessoa).
    Sem vale nem extensão: o ponto mais baixo logo depois da cauda (`_cauda`), com fade de FADE_CAUDA.
    `dialogo` (16/12): função (lado, corte) -> bool "a fala colada é de OUTRA pessoa, medida"; com ela, antes da cauda, a ponta
    vai para o vale que a régua do diálogo da conferência aceita ("dialogo"). `ini_peca`: começo da peça (tempo do arquivo).
    Devolve {"s", "como": "ok" | "vale" | "estendido" | "dialogo" | "colada", "nota"[, "fade"]}."""
    dur = len(env["db"]) * PASSO
    teto = min(dur - PASSO, teto) if teto is not None else dur - PASSO
    lim = min(teto, prox) if prox is not None else teto          # sem estender, nunca depois do começo da próxima palavra
    x0 = _grade(x)
    if x0 <= lim and fim_passa(env, x0, pal, off)[0]:
        # na grade de 10 ms a régua 2 daqui cai nos mesmos quadros da conferência (fora dela, a até meio quadro de diferença)
        return {"s": x0, "como": "ok", "nota": ""}
    lo = max(x0 - DENTRO, piso if piso is not None else -1.0, 0.0)

    def passa(t):
        return fim_passa(env, t, pal, off)[0]
    if lim >= lo:
        s = _procurar(passa, x0, lo, min(lim, x0 + FORA), "fim")
        if s is not None:
            return {"s": s, "como": "vale", "nota": f"fim no vale {s - x:+.2f} s"}
    # extensão: só quando leva a próxima palavra transcrita inteira (som sem transcrição, como o murmúrio de outra pessoa, não)
    ini = max(lo, min(lim, x0 + FORA))
    if prox is not None and prox < teto:
        s = _procurar(passa, ini, ini, min(teto, x0 + ESTENDER_MAX), "fim")
        if s is not None and s > prox and _quer_estender(estender, "fim", x, s):
            return {"s": s, "como": "estendido", "nota": f"sem pausa depois da palavra: a frase segue até a pausa, +{s - x:.2f} s"}
    if dialogo is not None:                                       # 16/12 (onda 7): a régua do diálogo da conferência
        # nunca depois do começo da próxima palavra (a palavra da outra pessoa não entra na peça): o mesmo `lim` do vale
        s = _vale_do_dialogo(env, "fim", x0, lo, min(lim, x0 + FORA), pal, off, ini_peca)
        if s is not None and dialogo("fim", s):
            return {"s": s, "como": "dialogo", "nota": f"colada na fala de outra pessoa: fim no vale do diálogo ({s - x:+.2f} s)"}
    s = _cauda(env, x0, lo, min(lim, x0 + FORA), pal, off)
    return {"s": s, "como": "colada", "fade": FADE_CAUDA,
            "nota": f"sem pausa limpa depois da palavra (até {ESTENDER_MAX:.1f} s): corte no ponto mais baixo depois da cauda, com fade"}


def _dentro_de_palavra(pal: list | None, s: float) -> bool:
    """`s` (tempo da fonte) cai no miolo de uma palavra da transcrição? A mesma folga da régua 3 do QA (40 ms no começo, 50 no fim)."""
    return any(float(w[0]) + 0.04 < s < float(w[1]) - 0.05 for w in pal or [])


def _depois_do_vale(env: dict, a: float, hi: float) -> float:
    """Começo sem vale que passe: o FIM do vale mais baixo em [a, hi] (o último quadro abaixo do limiar antes de a voz voltar),
    nunca antes dele acabar (v173: o começo puxado para dentro da fala anterior)."""
    e, lim = env["db"], env["limiar"]
    i, j = max(0, int(math.ceil(a / PASSO - 1e-6))), min(len(e) - 1, int(math.floor(hi / PASSO + 1e-6)))
    if j < i:
        return round(min(a, hi), 2)
    k = i + int(np.argmin(e[i:j + 1]))
    while k + 1 <= j and e[k + 1] <= lim:
        k += 1
    return round(k * PASSO, 2)


def _vale_do_dialogo(env: dict, lado: str, x0: float, lo: float, hi: float, pal: list | None, off: float,
                     ini_peca: float | None) -> float | None:
    """16/12 (onda 7): a ponta colada na fala de OUTRA pessoa que a conferência aceita (`qa.fala_cortada.colada_em_outra`): corte
    no vale (`corte_no_vale`, ±30 ms, 6 dB abaixo do pico do lado da peça) e a palavra inteira do lado da peça
    (`palavra_dentro`); no fim, as réguas 2, 3 e 4 continuam valendo (a conferência as aplica a todo fim). Quem confere que a
    outra fala é de outra pessoa é quem chama (`dialogo`, a assinatura e a altura da voz da conferência). Antes o resolvedor
    não conhecia esta régua: a ponta caía "logo depois do vale" (C03 41,50 s, 130 ms fora do vale do diálogo) e voltava
    colada. Ponto da grade mais perto de `x0` em [lo, hi] (tempo do arquivo), ou None."""
    from motor.etapas.qa import fala_cortada as FC
    if pal is None or hi < lo:
        return None

    def passa(t: float) -> bool:
        if not FC.corte_no_vale(env, t, lado)[0]:
            return False
        if lado == "inicio":
            return FC.palavra_dentro(pal, t + off, t + off, "inicio")[0]
        s0 = (ini_peca if ini_peca is not None else t - 1.0) + off
        if not FC.palavra_dentro(pal, t + off, s0, "fim")[0]:
            return False
        return not FC.reguas_do_fim({"id": "-"}, t + off, medir_corte(env, t), pal, OUVIDA_NO_MIX, None)[0]
    return _procurar(passa, x0, lo, hi, lado)


def ajustar_inicio(env: dict, x: float, teto: float | None = None, piso: float | None = None, pal: list | None = None,
                   off: float = 0.0, estender=True, ant: float | None = None, dialogo=None) -> dict:
    """Começo novo (tempo do arquivo) para o corte em `x`. `teto`: não começa depois daqui (começo da primeira palavra da peça
    mais PALAVRA_DENTRO); `piso`: não volta antes daqui (outra fala da direção); `ant` (tempo do arquivo): fim da palavra
    transcrita anterior, que a peça não leva: sem estender, o começo nunca volta para antes dela. `pal` (tempo da fonte): o
    começo não cai no miolo de uma palavra. Sem vale nem extensão: logo DEPOIS do vale (`_depois_do_vale`).
    Devolve {"s", "como", "nota"} como `ajustar_fim`."""
    x0 = _grade(x)
    if inicio_passa(env, x)[0] and not _dentro_de_palavra(pal, x + off):
        return {"s": x, "como": "ok", "nota": ""}
    piso = max(0.0, piso if piso is not None else 0.0)
    base = max(piso, ant) if ant is not None else piso            # sem estender, nunca antes do fim da palavra anterior
    hi = min(x0 + DENTRO, teto) if teto is not None else x0 + DENTRO

    def passa(t):
        return not _dentro_de_palavra(pal, t + off) and inicio_passa(env, t)[0]
    if hi >= base:
        s = _procurar(passa, x0, max(base, x0 - FORA), hi, "inicio")
        if s is not None:
            return {"s": s, "como": "vale", "nota": f"começo no vale {s - x:+.2f} s"}
    fim_ext = min(hi, max(base, x0 - FORA))
    if ant is not None and ant > piso:
        s = _procurar(passa, fim_ext, max(piso, x0 - ESTENDER_MAX), fim_ext, "inicio")
        if s is not None and s < ant and _quer_estender(estender, "inicio", x, s):
            return {"s": s, "como": "estendido", "nota": f"sem pausa antes da palavra: a frase volta até a pausa, -{x - s:.2f} s"}
    if dialogo is not None:                                       # 16/12 (onda 7): a régua do diálogo da conferência
        # nunca antes do fim da palavra anterior (`base`): a palavra da outra pessoa não entra na peça (C03: sem este piso o
        # vale do diálogo voltava a 41,01 s e levava «já baixa», da outra pessoa)
        s = _vale_do_dialogo(env, "inicio", x0, max(base, x0 - FORA), hi, pal, off, None)
        if s is not None and dialogo("inicio", s):
            return {"s": s, "como": "dialogo", "nota": f"colada na fala de outra pessoa: começo no vale do diálogo ({s - x:+.2f} s)"}
    s = _depois_do_vale(env, max(base, x0 - FORA), hi)
    return {"s": s, "como": "colada", "nota": f"fala colada sem pausa por mais de {ESTENDER_MAX:.1f} s antes do corte: começo logo depois do vale"}


# ------------------------------------------------------------------ diálogo: a continuação é da mesma pessoa?
def mesma_pessoa(env: dict, x: np.ndarray, lado: str, corte: float, peca: tuple[float, float], assinador=None) -> tuple[bool, str]:
    """A fala colada do outro lado do corte (tempo do arquivo) é da MESMA pessoa da peça? As funções da conferência
    (`fala_cortada._fala_vizinha` e `outra_pessoa`: assinatura de voz e altura da voz). Só OUTRA voz medida bloqueia; sem como
    medir (trecho curto), vale como a mesma pessoa."""
    from motor.etapas.qa import fala_cortada as FC
    from motor.etapas.qa import voz_externa as VE
    viz = FC._fala_vizinha(env, corte, lado)
    if viz is None:
        return True, "sem fala colada para comparar"
    a0, a1 = peca
    a0, a1 = (max(a0, a1 - FC.TRECHO_MAX_S), a1) if lado == "fim" else (a0, min(a1, a0 + FC.TRECHO_MAX_S))
    eh, quem = FC.outra_pessoa(VE._trecho(x, SR, a0, a1), VE._trecho(x, SR, viz[0], viz[1]), SR, assinador)
    return eh is not True, quem


# ------------------------------------------------------------------ som direto de apoio: a régua 1b da conferência, antes de montar
def piso_f0(x: np.ndarray, sr: int = SR) -> float:
    """O piso da fonte da régua 1b (`qa.voz_externa._piso_fonte`): percentil 10 do nível do F0 do arquivo INTEIRO."""
    lv = AF.f0_serie(x, sr)[2]
    return float(np.percentile(lv, 10)) if len(lv) else -90.0


def conversa_no_som_direto(x: np.ndarray, piso: float, s0_arq: float, dur: float, sr: int = SR) -> list[tuple[float, float]]:
    """16/12 (onda 7, Super Kal v8 e v9: P00, P05, P11 e P16 reprovados em `voz_externa` pela conversa no som direto de apoio).
    Trechos [(a, b)] (segundos desde o começo do plano, no tempo da fonte) com voz contínua no som direto, com a MESMA conta da
    conferência (`qa.voz_externa.checar`, régua 1b): `audio_fala.f0_serie` do trecho [s0, s0 + dur) e `voz_externa.voz_continua`
    acima do piso do arquivo + 6 dB por >= 0,4 s. Vazio = o som direto passa."""
    from motor.etapas.qa import voz_externa as VE
    ts, f, lv = AF.f0_serie(VE._trecho(x, sr, s0_arq, s0_arq + dur), sr)
    return VE.voz_continua(ts, f, lv, piso)
