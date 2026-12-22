"""Batidas, tempos fortes e andamento de uma trilha pelo beat_this (CPJKU, MIT), em PROCESSO SEPARADO (16/12, onda 6).

Por que existe: o detector de andamento da biblioteca (autocorrelação do fluxo de energia, `biblioteca.andamento`) acertou 6 de
12 faixas no garimpo de 16/12; o beat_this acertou 11 de 12, e as viradas de seção caíram a 0-26 ms de um tempo forte. Ele usa
torch (880 MB), que nunca entra no venv do motor: roda pelo comando `beat_this` de outro ambiente, uma vez por faixa, na
ENTRADA do acervo (`biblioteca.registrar`), e o resultado fica gravado no JSON da trilha:
  batidas [s], tempos_fortes [s], compasso (batidas por compasso), bpm (pela mediana dos intervalos), fase (1º tempo forte),
  grade_fonte "beat_this".
O resolvedor, o filme sem fala e a montagem já leem `bpm`/`fase` (com `bpm_medido` verdadeiro, a grade vale no lugar do 120 de
reserva); a montagem lê a grade gravada com `montagem.trilha.grade_gravada`.

Onde está o comando: EDITOR_BEAT_THIS (caminho do executável) > `beat_this` no PATH > /opt/beat-this/bin/beat_this.
O modelo (checkpoint final0, ~80 MB) vem de EDITOR_BEAT_THIS_MODELO (caminho do .ckpt baixado no build); sem ele o beat_this
baixa sozinho para o cache do torch na primeira vez. Sem o comando, sem tempo, ou com saída estranha: None, e a biblioteca
fica com o detector de antes (queda segura, nada quebra). Custo: US$ 0 (local, CPU, ~8x o tempo real).

Uso de bancada:
  python -m motor.ferramentas.batidas faixa.wav            # imprime a grade em JSON
  python -m motor.ferramentas.batidas --acervo [--refazer]  # grava a grade nas trilhas do acervo que ainda não têm
"""
from __future__ import annotations

import json
import logging
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np

log = logging.getLogger("motor.batidas")

PADRAO_EXE = "/opt/beat-this/bin/beat_this"
BATIDAS_MIN = 8               # menos que isso não é grade (faixa curta demais ou sem pulso)
FATOR_TEMPO = 4.0             # tempo-limite: 4x a duração da faixa (o beat_this roda a ~8x o tempo real em CPU)
TEMPO_MIN_S = 120.0


def executavel() -> str | None:
    p = (os.environ.get("EDITOR_BEAT_THIS") or "").strip()
    if p:
        return p if pathlib.Path(p).is_file() and os.access(p, os.X_OK) else None
    achou = shutil.which("beat_this")
    if achou:
        return achou
    return PADRAO_EXE if pathlib.Path(PADRAO_EXE).is_file() and os.access(PADRAO_EXE, os.X_OK) else None


def _modelo_no_volume() -> str:
    """16/12 (fechamento da onda 6): o checkpoint baixado no boot (motor/modelos_onda6.py) em <dados>/modelos/beat_this/; sem ele,
    vazio (o beat_this baixaria sozinho para o cache do torch, que o contêiner perde a cada deploy)."""
    p = pathlib.Path(os.environ.get("EDITOR_DADOS") or "dados") / "modelos" / "beat_this" / "final0.ckpt"
    return str(p) if p.is_file() else ""


def ler_beats(texto: str) -> tuple[list[float], list[int]]:
    """Formato .beats do beat_this: uma linha por batida, `tempo<TAB>número no compasso` (1 = tempo forte)."""
    ts, ns = [], []
    for linha in (texto or "").splitlines():
        partes = linha.strip().split()
        if len(partes) < 2:
            continue
        try:
            t, n = float(partes[0]), int(float(partes[1]))
        except ValueError:
            continue
        if np.isfinite(t) and t >= 0:
            ts.append(t)
            ns.append(n)
    return ts, ns


def grade(batidas: list[float], numeros: list[int] | None = None) -> dict | None:
    """Andamento e fase a partir das batidas. bpm = 60 / mediana dos intervalos (robusto a uma batida perdida); fase = o
    primeiro tempo forte (ou a primeira batida, sem tempos fortes); compasso = a moda do maior número de cada compasso.
    None quando não há grade (poucas batidas ou intervalos absurdos)."""
    b = np.asarray(sorted(float(t) for t in batidas), np.float64)
    if len(b) < BATIDAS_MIN:
        return None
    ibi = np.diff(b)
    ibi = ibi[ibi > 1e-3]
    if not len(ibi):
        return None
    med = float(np.median(ibi))
    bpm = 60.0 / med
    if not 40.0 <= bpm <= 240.0:
        return None
    nums = list(numeros or [])
    fortes = [float(t) for t, n in zip(batidas, nums) if n == 1] if nums else []
    compasso = None
    if nums:
        maiores, atual = [], 0
        for n in nums:
            if n == 1 and atual:
                maiores.append(atual)
            atual = n
        if maiores:
            vals, cont = np.unique(maiores, return_counts=True)
            compasso = int(vals[int(np.argmax(cont))])
    fase = fortes[0] if fortes else float(b[0])
    estavel = float(np.percentile(ibi, 90) - np.percentile(ibi, 10)) / med
    return {"bpm": round(bpm, 2), "fase": round(fase, 3), "batidas": [round(float(t), 3) for t in b],
            "tempos_fortes": [round(t, 3) for t in sorted(fortes)], "compasso": compasso,
            "variacao": round(estavel, 3), "grade_fonte": "beat_this"}


PISO_BATIDA = 8.0            # 16/12 (onda 8): abaixo disto a grade não vale mais que o detector de antes


def _cfg_registro(cfg=None):
    """Onde o uso é registrado: o cfg de quem chamou, ou a pasta de dados do ambiente (a biblioteca chama `medir` sem cfg)."""
    if cfg is not None:
        return cfg
    dados = (os.environ.get("EDITOR_DADOS") or "").strip()
    if not dados:
        return None
    import types
    return types.SimpleNamespace(dados=pathlib.Path(dados))


def ferramenta_da_batida(cfg=None) -> dict:
    """16/12 (onda 8): a batida pergunta ao roteador (motor/ferramentas_registro.no_fluxo). `usar` = "beat_this" quando o
    comando existe nesta máquina (pelo mesmo `executavel` daqui: EDITOR_BEAT_THIS, PATH ou /opt/beat-this); senão o padrão
    de antes, "detector_atual" (autocorrelação da biblioteca). Nunca levanta."""
    try:
        from motor import ferramentas_registro as R

        def dfn(f):
            if f.get("id") == "beat_this":
                return (True, "disponível") if executavel() is not None else (False, "falta o programa beat_this")
            return R.disponivel(f, cfg)
        e = R.no_fluxo(_cfg_registro(cfg), "batida", PISO_BATIDA, padrao="detector_atual", disponivel_fn=dfn)
        if e.get("erro"):                                 # roteador desligado ou ilegível: a regra de antes (beat_this se existe)
            e["usar"] = "beat_this" if executavel() is not None else "detector_atual"
        return e
    except Exception as e:  # noqa: BLE001
        return {"usar": "beat_this" if executavel() is not None else "detector_atual", "padrao": "detector_atual",
                "erro": f"{type(e).__name__}: {str(e)[:120]}"}


def medir(wav: pathlib.Path, dur: float | None = None, cfg=None) -> dict | None:
    """Roda o beat_this (processo separado, CPU) sobre o arquivo e devolve a `grade`, ou None (com o motivo no log).
    16/12 (onda 8): pergunta antes ao roteador e registra o uso (US$ 0, local) com o tempo medido."""
    t_ini = time.time()
    esc = ferramenta_da_batida(cfg)
    exe = executavel()
    if exe is None or esc.get("usar") != "beat_this":
        log.info("beat_this fora da vez (%s): batidas pelo detector de antes",
                 "ausente" if exe is None else (esc.get("erro") or "o roteador ficou com o detector de antes"))
        return None
    g = _medir_beat_this(exe, wav, dur)
    try:
        from motor import ferramentas_registro as R
        R.usou(_cfg_registro(cfg), "beat_this" if g is not None else "detector_atual", custo_usd=0.0,
               detalhe=(f"grade de {pathlib.Path(wav).name}: {g['bpm']} bpm, {len(g['batidas'])} batidas" if g is not None
                        else f"beat_this sem grade em {pathlib.Path(wav).name}: fica o detector de antes"),
               segundos=time.time() - t_ini)
    except Exception:  # noqa: BLE001, S110 - registrar nunca derruba a medida
        pass
    return g


def _medir_beat_this(exe: str, wav: pathlib.Path, dur: float | None = None) -> dict | None:
    wav = pathlib.Path(wav)
    if dur is None:
        try:
            import soundfile as sf
            dur = float(sf.info(str(wav)).duration)
        except Exception:  # noqa: BLE001
            dur = 300.0
    with tempfile.TemporaryDirectory() as d:
        saida = pathlib.Path(d) / "faixa.beats"
        cmd = [exe, str(wav), "-o", str(saida), "--gpu", "-1"]
        modelo = (os.environ.get("EDITOR_BEAT_THIS_MODELO") or "").strip() or _modelo_no_volume()
        if modelo:
            cmd += ["--model", modelo]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=max(TEMPO_MIN_S, FATOR_TEMPO * float(dur)))
        except (subprocess.TimeoutExpired, OSError) as e:
            log.warning("beat_this não terminou (%s): batidas pelo detector de antes", type(e).__name__)
            return None
        if r.returncode != 0 or not saida.is_file():
            log.warning("beat_this falhou (código %s): %s", r.returncode, (r.stderr or "")[-300:])
            return None
        g = grade(*ler_beats(saida.read_text(encoding="utf-8", errors="replace")))
    if g is None:
        log.info("beat_this não achou grade em %s", wav.name)
    return g


def escolher(medido_antes: tuple[float | None, float], g: dict | None, ficha_bpm: float | None = None) -> dict:
    """Junta a grade do beat_this ao que a biblioteca já sabia. Ordem de confiança:
    1. bpm declarado na ficha (compositor/pedido, já conferido no áudio) continua mandando no andamento; a fase vem do beat_this
       quando o andamento dele bate com o declarado (o 1º tempo forte é melhor que o pente de ataques);
    2. sem ficha, o beat_this (11 de 12 no garimpo);
    3. sem beat_this, o detector de antes (autocorrelação).
    Devolve os campos para o item: bpm, bpm_medido, fase e, havendo grade, batidas/tempos_fortes/compasso/grade_fonte."""
    bpm0, fase0 = medido_antes
    if g is None:
        return {"bpm": bpm0 or 120.0, "bpm_medido": bpm0 is not None, "fase": fase0}
    extra = {k: g[k] for k in ("batidas", "tempos_fortes", "compasso", "grade_fonte") if g.get(k) is not None}
    if ficha_bpm:
        bate = abs(float(g["bpm"]) / float(ficha_bpm) - 1) <= 0.04
        if not bate:
            # 16/12 (fechamento da onda 6, achado do revisor): meio tempo/dobro contra o declarado. A grade do beat_this NÃO vai
            # para o item (senão a montagem leria outro andamento que o resolvedor usou); fica o andamento da ficha, como antes.
            return {"bpm": float(ficha_bpm), "bpm_medido": True, "fase": fase0}
        return {**extra, "bpm": float(ficha_bpm), "bpm_medido": True, "fase": g["fase"]}
    return {**extra, "bpm": g["bpm"], "bpm_medido": True, "fase": g["fase"]}


# ------------------------------------------------------------------ bancada: preencher o acervo
def preencher_acervo(cfg, arm, *, refazer: bool = False) -> dict:
    """Grava a grade do beat_this nas trilhas que ainda não têm (ou em todas, com `refazer`). Não mexe no andamento declarado
    pela ficha (`escolher`). Devolve {"medidas": n, "sem_grade": [...], "puladas": n}."""
    from motor import biblioteca as B
    if executavel() is None:
        raise RuntimeError("beat_this ausente (EDITOR_BEAT_THIS, PATH ou /opt/beat-this/bin/beat_this)")
    rel = {"medidas": 0, "sem_grade": [], "puladas": 0}
    with B.trava(cfg):
        itens = B.ler(cfg, "trilha")
    for it in itens:
        if it.get("batidas") and not refazer:
            rel["puladas"] += 1
            continue
        try:
            g = medir(arm.caminho_local(it["chave"]), it.get("dur"))
        except Exception as e:  # noqa: BLE001
            log.warning("trilha %s: %s", it.get("id"), e)
            g = None
        if g is None:
            rel["sem_grade"].append(it.get("id"))
            continue
        ficha_bpm = it.get("bpm") if it.get("bpm_medido") and it.get("bpm_ouvido") else None
        antes = (it.get("bpm"), it.get("fase"))
        novo = escolher((it.get("bpm") if it.get("bpm_medido") else None, float(it.get("fase") or 0.0)), g, ficha_bpm)
        if not novo.get("grade_fonte"):
            rel["sem_grade"].append(it.get("id"))
            continue
        if (novo.get("bpm"), novo.get("fase")) != antes and (it.get("virada") is not None or it.get("secoes")):
            # 16/12 (fechamento da onda 6, achado do revisor): virada e seções foram encaixadas na grade antiga; com a grade
            # nova, o mapa da música é refeito. Sem conseguir refazer, a trilha fica como estava (nada de grade e mapa brigando).
            try:
                from motor import musica
                mp = musica.mapa(*B.ler_wav(pathlib.Path(arm.caminho_local(it["chave"]))), novo["bpm"], novo["fase"])
                novo.update({k: v for k, v in mp.items() if v})
            except Exception as e:  # noqa: BLE001
                log.warning("trilha %s: mapa não refeito (%s); grade não gravada", it.get("id"), e)
                rel["sem_grade"].append(it.get("id"))
                continue
        it.update(novo)
        rel["medidas"] += 1
    with B.trava(cfg):
        atuais = {i.get("id"): i for i in B.ler(cfg, "trilha")}
        for it in itens:                                  # só os campos da grade: o resto pode ter mudado enquanto media
            if it.get("id") in atuais and it.get("grade_fonte"):
                atuais[it["id"]].update({k: it[k] for k in ("batidas", "tempos_fortes", "compasso", "grade_fonte", "bpm",
                                                             "bpm_medido", "fase", "virada", "tom", "secoes") if k in it})
        B._gravar(cfg, "trilha", list(atuais.values()))
    return rel


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print(__doc__)
        return 2
    if args[0] == "--acervo":
        from motor import config
        from motor.provedores import armazenamento_de
        cfg = config.carregar()
        print(json.dumps(preencher_acervo(cfg, armazenamento_de(cfg), refazer="--refazer" in args), ensure_ascii=False, indent=1))
        return 0
    g = medir(pathlib.Path(args[0]))
    print(json.dumps(g if g is None else {**g, "batidas": len(g["batidas"]), "tempos_fortes": len(g["tempos_fortes"])},
                     ensure_ascii=False))
    return 0 if g else 1


if __name__ == "__main__":
    raise SystemExit(main())
