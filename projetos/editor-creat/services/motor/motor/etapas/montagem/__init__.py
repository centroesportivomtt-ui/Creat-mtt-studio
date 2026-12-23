"""Etapa MONTAGEM (frente C): EDL -> final.mp4 + mix + stems + overlay, sem LLM e sem código por vídeo.

    montar(edl, trabalho, fontes, cfg) -> relatório (caminhos + tempos por sub-etapa)

Ordem e paralelismo (4 CPUs, ARQUITETURA §8):
  planos (N processos, só os trechos usados do 4K)  ┐
  overlay do kit (beginFrame, N workers)            ├ ao mesmo tempo
  voz + trilha + SFX + mix (numpy)                  ┘
  -> composição + encode com o áudio numa passada.
Idempotente: planos e overlay ficam em cache por hash; o final só é refeito se o EDL ou o código do kit mudou.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import pathlib
import shutil
import sys
import time

from motor import config
from motor.etapas import ErroDefinitivo, ainda_e_minha, etapa, passos
from motor.etapas import cor as CR
from motor.etapas import fatos
from motor.etapas import pessoa as PESSOA
from motor.etapas.montagem import audio as AUDIO
from motor.etapas.montagem import comp as COMP
from motor.etapas.montagem import cortes as CORTES  # noqa: F401 - 16/12 (onda 8): o uso foi para montagem/audio.py; o nome fica (quem importa daqui)
from motor.etapas.montagem import dfn3 as DFN3
from motor.etapas.montagem import fx as FX
from motor.etapas.montagem import mix as MIX
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem import planos as PL
from motor.etapas.montagem import reais as REAIS  # noqa: F401 - idem
from motor.etapas.montagem import reframe as RF
from motor.etapas.montagem import rostos as ROSTOS
from motor.etapas.montagem import trilha as TR  # noqa: F401 - idem
from motor.etapas.montagem import voz as VZ  # noqa: F401 - idem
from motor.etapas.montagem.comum import SR, Fontes, Vigia, gravar_json, hash_obj, nucleos  # noqa: F401 - SR: idem

_PY_SCHEMAS = str(config.SCHEMAS / "py")
if _PY_SCHEMAS not in sys.path:
    sys.path.insert(0, _PY_SCHEMAS)

VERSAO = "m3"   # m3 (03/12): uma só codificação do vídeo (planos sem perda, GOP 2 s); filme m2 (2 codificações) não é reaproveitado
STEMS_PRIVADOS = ("reais",)          # nunca vão para o armazenamento (licença dos sons do banco)


class _Pool(cf.ThreadPoolExecutor):
    """O pool da montagem: com uma parte travada (`travou`), a saída do `with` não espera por ela (senão o job seguia preso)."""
    travou = False

    def __exit__(self, *a):
        self.shutdown(wait=not self.travou, cancel_futures=self.travou)
        return False


ESPERA_VOZ_S = 900             # 21/12 (prova 16): a voz de um filme de 90 s fica pronta em 1 a 3 min; 15 min é travamento
PLANO_MINIMO_S = 1.5 / 30.0     # 21/12 (prova 15, v46: P50 de 0,029 s -> "plano P50 sem quadros" nas 3 tentativas da montagem)


def engolir_planos_minimos(edl: dict) -> list[str]:
    """Plano mais curto que um quadro e meio sai e o vizinho cobre o tempo dele: o anterior estica até o fim dele (a fonte segue
    sem salto); sendo o primeiro, o seguinte começa mais cedo na fonte. -> notas."""
    pl = sorted(edl.get("planos") or [], key=lambda p: float(p["t0"]))
    notas, fica = [], []
    for i, p in enumerate(pl):
        d = float(p["t1"]) - float(p["t0"])
        if d >= PLANO_MINIMO_S or len(pl) == 1:
            fica.append(p)
            continue
        if fica:
            fica[-1]["t1"] = p["t1"]
        elif i + 1 < len(pl):
            nx = pl[i + 1]
            nx["s0"] = round(max(0.0, float(nx.get("s0") or 0) - d * float(nx.get("vel", 1.0) or 1.0)), 4)
            nx["t0"] = p["t0"]
        notas.append(f"{p['id']} ({d * 1000:.0f} ms, menos de um quadro) saiu; o vizinho cobre o tempo dele")
    if notas:
        edl["planos"] = fica
        edl.setdefault("origem", {})["planos_minimos"] = notas[:10]
    return notas


def validar_edl(edl: dict) -> None:
    from validar import erros
    e = erros("edl", edl)
    if e:
        raise ErroDefinitivo("EDL inválido: " + "; ".join(e[:5]))
    ids = [p["id"] for p in edl["planos"]]
    if len(ids) != len(set(ids)):
        raise ErroDefinitivo("EDL inválido: id de plano repetido")
    for p in edl["planos"]:
        if p["fonte"] not in edl["fontes"]:
            raise ErroDefinitivo(f"EDL inválido: plano {p['id']} usa fonte '{p['fonte']}' que não está em fontes")
    for v in edl["voz"]:
        if v["fonte"] not in edl["fontes"]:
            raise ErroDefinitivo(f"EDL inválido: voz {v['id']} usa fonte '{v['fonte']}' que não está em fontes")
    from motor.etapas.montagem import efeitos as EFE
    EFE.caber_no_filme(edl)                                  # 17/12 (prova 5): efeito que o conserto deixou além do fim cabe ou sai
    from motor.etapas import credito_selo
    credito_selo.aplicar(edl)                                # 19/12 (prova 11): etiqueta de crédito nunca vira título gigante
    from motor.etapas.montagem import invariantes as _INV
    _INV.consertar(edl)                                      # 21/12: as invariantes do render (o mesmo conserto da etapa)
    pr = FX.problemas(edl)                                   # revela/salto: o que quebraria calado no render
    pr = pr + EFE.problemas(edl)                             # 17/12 (onda 11): efeitos-assinatura
    if pr:
        raise ErroDefinitivo("EDL inválido: " + "; ".join(pr[:5]))


def modo_seguro(job: dict | None) -> bool:
    """27/11: a 2a tentativa do job (a 1a caiu: OOM, teto de processos) roda com menos paralelismo. A morte do worker pelo
    OOM não deixa texto de erro, então a regra é só o número da tentativa (o banco conta a 1a como 1)."""
    try:
        return int((job or {}).get("tentativas") or 1) >= 2
    except (TypeError, ValueError):
        return False


def memoria_gb() -> float | None:
    """Teto de memória do contêiner (memory.max do cgroup), em GB; None sem teto legível."""
    from motor.etapas.montagem.comum import ler_cgroup
    try:
        m = (ler_cgroup() or {}).get("mem_max")
    except Exception:  # noqa: BLE001 - leitura do cgroup nunca derruba quem só quer um número
        m = None
    return m / 1e9 if m else None


TETO_PLANOS, TETO_OVERLAY = 6, 6


def paralelismo(cfg, seguro: bool = False) -> tuple[int, int]:
    """(planos, navegadores do overlay). Planos: EDITOR_PLANOS_WORKERS manda (com mais memória no servidor, sobe junto);
    sem ela, pelos núcleos da cota do contêiner (cpu.max), não pelos do host (27/11). Modo seguro: 1 plano por vez e
    um navegador a menos, sem baixar a RAM do buffer (JPEG a mais iria para o cache e degradaria as versões seguintes).

    01/12 (contêiner de 24 vCPU e 24 GB usava 9 vCPU no pico): sem a variável, planos = o de antes (até 3, núcleos/2) ou
    núcleos/4 até 6, o maior, limitado a 1 por 3 GB do teto de memória (buffer de plano de até 1,5 GB + leitor 4K);
    overlay = EDITOR_RENDER_WORKERS se existe, senão o de antes (3) ou núcleos/4 até 6, limitado a 1 por 2 GB (um
    Chromium por navegador). Com 8 vCPU / 8 GB fica (3, 3) como antes; com 24 / 24, (6, 6)."""
    mem = memoria_gb()
    workers_ov = max(1, int(getattr(cfg, "render_workers", 3) or 3))
    if seguro:                                              # a nova tentativa depois de um OOM não sobe nada
        return 1, max(1, workers_ov - 1)
    if not os.environ.get("EDITOR_RENDER_WORKERS"):
        mais = min(TETO_OVERLAY, nucleos() // 4, int(mem // 2) if mem else TETO_OVERLAY)
        workers_ov = max(workers_ov, mais)
    if os.environ.get("EDITOR_PLANOS_WORKERS"):
        workers_pl = max(1, int(os.environ["EDITOR_PLANOS_WORKERS"]))
    else:
        antes = min(3, nucleos() // 2)
        mais = min(TETO_PLANOS, nucleos() // 4, int(mem // 3) if mem else TETO_PLANOS)
        workers_pl = max(1, antes, mais)
    return workers_pl, workers_ov


# 02/12 (pids_max 1000 do contêiner, pico de 1000 no v238): o que cada mão abre de tarefas (processos + threads), medido
# nesta máquina com o kit e o ffmpeg da imagem. Um navegador do overlay = node + Chromium headless (processo do browser ~27,
# GPU com SwiftShader 17, renderer 12, utility 10, zygotes) = ~68; 90 com folga, porque o Chromium abre mais threads em máquina
# com mais núcleos. Um plano = Python do pool + leitor 4K (-threads 2) + estabilização + encoder (~35); 45 com folga.
PIDS_NAVEGADOR = 90
PIDS_PLANO = 45
PIDS_FOLGA_MONTAGEM = 200          # API, site, o outro worker e o Python da própria montagem


def teto_pids(workers_pl: int, workers_ov: int, pendentes: int | None, pids_livres: int | None) -> tuple[int, int, dict | None]:
    """Função pura: (planos, navegadores, conta) dentro do orçamento de pids livres. Só os planos que vão MESMO renderizar
    contam (na reedição com tudo no cache, 0: o overlay fica com o orçamento inteiro). Se o overlay ficaria com menos de 2
    navegadores, os planos cedem primeiro. Sem pids legíveis: nada muda."""
    if pids_livres is None:
        return workers_pl, workers_ov, None
    orc = int(pids_livres) - PIDS_FOLGA_MONTAGEM
    ativos = min(workers_pl, pendentes) if pendentes is not None else workers_pl
    pl = workers_pl
    ov = max(1, min(workers_ov, (orc - ativos * PIDS_PLANO) // PIDS_NAVEGADOR))
    if ov < min(2, workers_ov) and ativos > 1:
        pl = max(1, min(workers_pl, (orc - 2 * PIDS_NAVEGADOR) // PIDS_PLANO))
        ov = max(1, min(workers_ov, (orc - min(pl, ativos) * PIDS_PLANO) // PIDS_NAVEGADOR))
    return pl, ov, {"pids_livres": int(pids_livres), "planos_a_renderizar": pendentes, "planos": pl, "overlay": ov}


def _pids_livres() -> int | None:
    from motor.etapas.montagem.comum import ler_cgroup
    try:
        cg = ler_cgroup() or {}
    except Exception:  # noqa: BLE001
        return None
    if cg.get("pids_max") and cg.get("pids") is not None:
        from motor.banco import RESERVA_TAREFAS         # 21/12: nunca mais que a reserva dela: outro job pode entrar depois
        return min(max(0, int(cg["pids_max"]) - int(cg["pids"])), RESERVA_TAREFAS["montagem"] + PIDS_FOLGA_MONTAGEM)
    return None


def _recursos_inicio(trabalho: pathlib.Path, vigia: Vigia) -> dict:
    """Base do oom_kill gravada no começo; se a tentativa anterior morreu sem relatório, o arquivo dela ainda está lá e dá o
    delta desde então (o OOM que matou o worker aparece na tentativa seguinte, como fato)."""
    arq = trabalho / "recursos_inicio.json"
    extra: dict = {}
    try:
        ant = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else None
    except (OSError, ValueError):
        ant = None
    agora = (vigia.ini or {}).get("oom_kill")
    if ant and ant.get("oom_kill") is not None and agora is not None:
        extra["oom_kill_desde_tentativa_anterior"] = agora - int(ant["oom_kill"])
    if agora is not None:
        try:
            gravar_json(arq, {"oom_kill": agora, "ts": time.time()})
        except OSError:
            pass
    return extra


def montar(edl: dict, trabalho: pathlib.Path, fontes: Fontes, cfg, *, janela: tuple[float, float] | None = None,
           progresso=None, cache_planos: pathlib.Path | None = None, sons_reais: dict | None = None,
           seguro: bool = False, cache_partes: pathlib.Path | None = None) -> dict:
    """`sons_reais` = relatório de `motor.sons_reais.preparar` (a etapa chama antes; aqui não há rede).
    `seguro` = modo seguro da nova tentativa (ver `paralelismo`). `cache_partes` (padrão: dados/cache/partes): onde as partes
    da composição ficam guardadas para a reedição seguinte recodificar só o trecho que mudou."""
    validar_edl(edl)
    trabalho = pathlib.Path(trabalho)
    trabalho.mkdir(parents=True, exist_ok=True)
    with Vigia() as vigia:                                  # 27/11: pico de memória e de pids e oom_kill, gravados no relatório
        return _montar(edl, trabalho, fontes, cfg, janela=janela, progresso=progresso, cache_planos=cache_planos,
                       sons_reais=sons_reais, seguro=seguro, vigia=vigia, cache_partes=cache_partes)


def _montar(edl: dict, trabalho: pathlib.Path, fontes: Fontes, cfg, *, janela, progresso, cache_planos, sons_reais,
            seguro: bool, vigia: Vigia, cache_partes: pathlib.Path | None = None) -> dict:
    nice = int(getattr(cfg, "nice", 5) or 0)
    workers_pl, workers_ov = paralelismo(cfg, seguro)
    extra_rec = _recursos_inicio(trabalho, vigia)
    cache_planos = cache_planos or PL.pasta_cache(cfg.dados)
    rostos = RF.modelo_rostos(cfg)                          # 03/12 (bloco 6): reframe 9:16 seguindo o rosto (None = fixo)
    try:
        pend = PL.pendentes(edl, fontes, cache_planos, janela=janela, rostos=rostos)
    except Exception:  # noqa: BLE001 - a conta é só para o orçamento de pids: na dúvida, todos os planos contam
        pend = None
    workers_pl, workers_ov, conta_pids = teto_pids(workers_pl, workers_ov, pend, _pids_livres())
    if cache_partes is None and os.environ.get("EDITOR_CACHE_PARTES", "1") != "0":
        cache_partes = pathlib.Path(cfg.dados) / "cache" / "partes"
    tempos: dict = {}
    est_pl: dict = {}
    prog = progresso or (lambda p, m=None: None)

    def cronometro(nome, fn, *a, **k):
        t = time.time()
        r = fn(*a, **k)
        tempos[nome] = round(time.time() - t, 2)
        return r

    def audio():
        # 16/12 (onda 8): o áudio do filme tem UMA função (montagem/audio.py); o portão (etapas/prevoo.py) chama a mesma
        return AUDIO.montar_audio(edl, fontes, cfg, trabalho, cronometro=cronometro)

    t_ini = time.time()
    prog(0.02, "Montagem: planos, motion e áudio em paralelo")
    # mesa ao vivo: as quatro mãos trabalham ao mesmo tempo; os passos abrem e fecham daqui (a thread do job), com o tempo
    # medido de cada parte pelo cronômetro. Fora de job (testes), nada é emitido.
    n_voz, n_pl, n_mo = len(edl.get("voz") or []), len(edl.get("planos") or []), len(edl.get("motion") or [])
    with _Pool(max_workers=2) as ex:
        tem_atras = any(m.get("atras") for m in edl.get("motion", []))
        w_at = max(1, workers_ov // 3) if tem_atras else 0     # a camada de trás é curta (o gancho): poucos navegadores para ela
        ps_ov = passos.inicio("montagem.overlay", ferramenta="Chromium + kit de motion da casa, quadro a quadro", n=n_mo)
        f_ov = ex.submit(cronometro, "overlay", OV.renderizar, edl, fontes, trabalho / "overlay", workers=max(1, workers_ov - w_at),
                         janela=janela, nice=nice, atras=False if tem_atras else None)
        f_at = ex.submit(cronometro, "overlay_atras", OV.renderizar, edl, fontes, trabalho / "overlay", workers=w_at,
                         janela=janela, nice=nice, atras=True) if tem_atras else None
        # bloco 2 (03/12): o rótulo diz o que vai rodar de verdade (o modelo pode não ter baixado); o fim corrige pelo resultado
        ps_au = passos.inicio("montagem.voz", ferramenta=FERRAMENTA_VOZ if (not n_voz or _dfn3_no_disco(cfg)) else FERRAMENTA_VOZ_SEM_IA,
                              n=n_voz)
        f_au = ex.submit(audio)
        ps_pl = passos.inicio("montagem.planos", ferramenta="ffmpeg: cor por ambiente, estabilização e enquadre", n=n_pl)
        if seguro:
            ps_pl.anotar(modo="seguro", workers=workers_pl)
        res_pl = cronometro("planos", PL.renderizar, edl, fontes, cache_planos, workers=workers_pl, nice=nice, janela=janela,
                            progresso=lambda p, m=None: prog(0.05 + 0.55 * p, m), estatisticas=est_pl, rostos=rostos)
        if est_pl.get("quedas_pool"):
            ps_pl.anotar(quedas_pool=est_pl["quedas_pool"])
        im = intermediario_planos(est_pl, res_pl)              # 03/12 (bloco 5): sem perda, ou o motivo da queda
        ps_pl.anotar(intermediario=im["codec"], codificacoes_com_perda=im["codificacoes_com_perda"])
        rfm = resumo_reframe(res_pl)                       # 03/12 (bloco 6): quantos planos horizontais seguem o rosto
        if rfm["horizontais"]:
            ps_pl.anotar(reframe=rfm["seguindo"], reframe_fixo=(rfm["horizontais"] - rfm["seguindo"]) or None)
        do_cache = sum(1 for v in res_pl.values() if v.get("cache"))
        n_lz = sum(1 for v in res_pl.values() if v.get("limpeza"))      # 09/12: planos escuros com limpeza de imagem
        if n_lz:
            ps_pl.anotar(limpeza=n_lz)
        ps_pl.achou(f"{len(res_pl)} planos com cor e enquadre" + (f" ({do_cache} já estavam prontos)" if do_cache else "")
                    + (f"; {n_lz} escuro(s) com limpeza de imagem" if n_lz else "")
                    + (f"; {im['aviso']}" if im.get("aviso") else ", sem perda até a codificação final"))
        passos.fim(ps_pl, s=tempos.get("planos"))
        res_ov = f_ov.result()
        res_at = f_at.result() if f_at else {}
        st_ov = res_ov.get("stats") or {}
        enc = ((edl.get("origem") or {}).get("texto_rosto") or {})          # 09/12: o que o passo `rostos` mudou
        ps_ov.anotar(quadros=st_ov.get("quadros"), texto_fora_do_rosto=len(enc.get("mudou") or []) or None).achou(
            f"{n_mo} camadas de legenda e motion" + (f" em {st_ov['quadros']} quadros" if st_ov.get("quadros") else "")
            + (f". {enc['resumo']}" if enc.get("mudou") and enc.get("resumo") else ""))
        passos.fim(ps_ov, s=round(tempos.get("overlay", 0) + tempos.get("overlay_atras", 0), 2) or None)
        try:
            res_au = f_au.result(timeout=ESPERA_VOZ_S)
        except cf.TimeoutError:
            ex.travou = True
            # 21/12 (prova 16): a voz travada não segura o job para sempre (o aluguel é renovado enquanto ele roda); o erro é
            # transitório e o worker tenta de novo
            raise RuntimeError(f"a montagem da voz passou de {ESPERA_VOZ_S} s sem terminar (timeout): tento de novo") from None
        lz = resumo_limpeza(res_au.get("voz"))
        res_au["limpeza_ia"] = lz
        if lz["total"]:
            ps_au.anotar(limpeza_ia=lz["limpas"], sem_limpeza=(lz["total"] - lz["limpas"]) or None)
            ps_au.ferramenta = (FERRAMENTA_VOZ if lz["limpas"] == lz["total"] else FERRAMENTA_VOZ_SEM_IA if not lz["limpas"]
                                else f"DeepFilterNet3 em {lz['limpas']}/{lz['total']} trechos + nivelamento")
        ps_au.achou(_achado_voz(n_voz, lz))
        passos.fim(ps_au, s=tempos.get("voz"))
        ps_mx = passos.inicio("montagem.mix", ferramenta="mixagem do editor (ducking da música sob a fala, -14 LUFS)")
        ps_mx.anotar(lufs=res_au.get("lufs"), margem_db=res_au.get("voz_sobre_cama_db")).achou(_achado_mix(edl, res_au))
        passos.fim(ps_mx, s=round(tempos.get("trilha", 0) + tempos.get("mix", 0), 2))
    # 02/12 (item 4): o áudio já está pronto; as transcrições que a conferência vai pedir do mix e dos stems correm por baixo
    # da composição (mesmo transcritor e parâmetros; a conferência só usa a que bate pelo sha256). Medido (4 vCPU, 120 s): a
    # conferência cai de 72 para 59 s com o MESMO relatório, mas a composição divide a CPU com a escuta. Por isso só liga com
    # 8+ núcleos na cota (24 vCPU: ~90 s de CPU da escuta espalhados em 24 núcleos). EDITOR_QA_ADIANTADO=0 desliga, =1 força.
    escuta: dict = {}
    th_escuta = None
    from motor.etapas.montagem.comum import nucleos as _nucleos
    adiantar = os.environ.get("EDITOR_QA_ADIANTADO", "")
    if not janela and res_au.get("mix") and (adiantar == "1" or (adiantar != "0" and _nucleos() >= 8)):
        import threading
        from motor.etapas import qa as QA

        def _escutar():
            escuta.update(QA.adiantar_escuta(edl, cfg, mix=res_au["mix"], stems=res_au.get("stems"), pasta=trabalho / "qa_previo",
                                             fontes=fontes))
        th_escuta = threading.Thread(target=_escutar, name="escuta-adiantada", daemon=True)
        th_escuta.start()
    regioes_janela = []
    h_edl = hash_obj(edl)                                    # o hash do EDL como veio (a região achada abaixo não o muda)
    if any(e.get("tipo") == "janela_tela" and not e.get("quad") for e in edl.get("efeitos") or []):
        # 18/12: janela_tela sem região: o detector estável nos quadros do plano; se falhar, a visão diz os cantos (uma vez
        # por fonte e tempo, com custo registrado). Nunca derruba a montagem: sem região, o trecho sai como gravado.
        try:
            from motor.etapas.montagem import janela_visao as JV
            regioes_janela = JV.completar_regioes(edl, res_pl, cfg, camadas={"dir": res_ov.get("dir")})
        except Exception as ex:  # noqa: BLE001
            regioes_janela = [{"decisao": f"busca da região falhou ({type(ex).__name__})"}]
    prog(0.65, "Composição e encode (vídeo + áudio numa passada)")
    nome = "final.mp4" if not janela else f"trecho_{janela[0]:g}_{janela[1]:g}.mp4"
    Q = round(float(edl.get("duracao") or 0) * float((edl.get("formato") or {}).get("fps") or 30)) if isinstance(edl.get("formato"), dict) else None
    with passos.passo("montagem.comp", ferramenta="ffmpeg (libx264), a única codificação do vídeo; áudio na mesma passada",
                      Q=Q) as ps_cp:
        res_comp = cronometro("composicao", COMP.compor, edl, res_pl, res_ov.get("dir"), res_au["mix"], trabalho / nome, janela=janela,
                              threads=max(2, int(getattr(cfg, "threads", 2) or 2) + 1), nice=nice,
                              progresso=lambda p, m=None: prog(0.65 + 0.33 * p, m), dir_overlay_atras=res_at.get("dir"),
                              recortador=PESSOA.recortador_para(edl, cfg), cache_partes=cache_partes)
        ps_cp.anotar(Q=res_comp.get("quadros"))
        if res_comp.get("partes"):                          # 01/12: composição em partes; 02/12: número pela regra e reuso
            tempos["partes"] = len(res_comp["partes"])
            tempos["composicao_partes"] = [x["s"] for x in res_comp["partes"]]
            tempos["composicao_juncao"] = res_comp.get("s_juncao")
            tempos["partes_reaproveitadas"] = res_comp.get("partes_reaproveitadas", 0)
            ps_cp.anotar(partes=len(res_comp["partes"]), reaproveitadas=res_comp.get("partes_reaproveitadas") or None)
        ps_cp.achou(f"{res_comp.get('quadros')} quadros compostos" + (f", {res_comp['quadros_sem_plano']} sem plano" if res_comp.get("quadros_sem_plano") else ""))
    if not janela and res_au.get("mix"):                   # 01/12: o pico real conferido no áudio DENTRO do filme, como a conferência
        try:
            res_au.update(cronometro("pico_final", MIX.conferir_final, res_comp["final"], res_au["mix"], edl, trabalho / "audio"))
        except Exception as e:  # noqa: BLE001 - a trava nunca derruba a montagem: a conferência mede de novo e segura
            res_au["pico_final_erro"] = f"{type(e).__name__}: {str(e)[:160]}"
    if th_escuta is not None:
        t_espera = time.time()
        th_escuta.join()
        tempos["escuta_adiantada"] = escuta.get("s")
        tempos["escuta_adiantada_espera"] = round(time.time() - t_espera, 2)    # o que a montagem esperou depois da composição
    tempos["total"] = round(time.time() - t_ini, 2)
    cor = revisao_cor(edl, res_pl, trabalho / "cor")
    vigia.parar()
    recursos = {**(vigia.relatorio() or {}), **extra_rec} or None
    st = res_ov.get("stats") or {}
    rel = {
        "versao": VERSAO, "edl_hash": h_edl, "kit": OV._versao_kit(), "janela": list(janela) if janela else None,
        "final": res_comp["final"], "mix": res_au["mix"], "stems": res_au["stems"], "overlay_dir": res_ov.get("dir"),
        "overlay": {"quadros": st.get("quadros"), "ms_quadro_worker": st.get("ms_quadro"), "ms_quadro_efetivo": st.get("ms_efetivo"),
                    "workers": st.get("workers"), "repetidos": st.get("repetidos"), "captura": st.get("captura"), "cache": res_ov.get("cache")},
        "planos": {k: {"arquivo": v["arquivo"], "cache": v["cache"], **({k2: v["info"][k2] for k2 in ("ms_quadro", "estab", "jit_antes", "jit_depois", "zoom_x", "estab_metodo", "jit_vidstab", "aviso_estab", "hdr", "estab_guarda", "pele") if k2 in v["info"]} if v.get("info") else {}),
                       **({k2: v["info"][k2] for k2 in ("aviso", "congelado_q", "buffer", "aviso_buffer", "intermediario", "reframe") if k2 in v["info"]} if v.get("info") else {}),
                       **({"reframe_estado": v["reframe"]} if v.get("reframe") else {}),
                       **({"limpeza": v["limpeza"]} if v.get("limpeza") else {}),          # 09/12: limpeza no escuro
                       **({"subida": v["info"]["subida"]} if (v.get("info") or {}).get("subida") else {})}
                   for k, v in res_pl.items()},
        "limpeza_imagem": sorted(k for k, v in res_pl.items() if v.get("limpeza")),
        # 27/11: fonte que acabou antes do plano (quadro segurado) aparece aqui, não só no info do plano
        "avisos_planos": [f"{k}: {v['info']['aviso']}" for k, v in res_pl.items() if (v.get("info") or {}).get("aviso")],
        # 03/12 (bloco 5): export master. Quantas codificações com perda o vídeo do filme passou (1 = só a final) e por quê
        "intermediario": im,
        "audio": {k: v for k, v in res_au.items() if k not in ("stems",)},
        "cor": cor, "avisos_cor": [f"{c['plano']}: {c['saturacao']['aviso']}" for c in cor if (c.get("saturacao") or {}).get("aviso")],
        "avisos_trilha": list((res_au.get("trilha") or {}).get("avisos") or []),   # música que acabou antes do filme (M4)
        "avisos_voz": aviso_limpeza(res_au.get("limpeza_ia")),                # bloco 2: voz sem a limpeza por IA aparece aqui
        "reframe": rfm,                                       # bloco 6: planos horizontais seguindo o rosto, ou por que não
        "avisos_reframe": rfm["avisos"],
        "composicao": res_comp, "tempos": tempos,
        # 27/11 (estabilidade): paralelismo usado, quedas do pool de planos e o que o cgroup viu (OOM, pids, memória)
        "paralelismo": {"planos": workers_pl, "overlay": workers_ov, "seguro": seguro,
                        **{k: v for k, v in est_pl.items() if k != "intermediario"},
                        **({"pids": conta_pids} if conta_pids else {})},
        "recursos": recursos,
        "qa_previo": escuta or None,                          # 02/12: transcrições adiantadas para a conferência (escuta.json)
    }
    if edl.get("sons_reais"):
        rel["sons_reais"] = _sons_no_relatorio(edl, sons_reais, res_au.get("reais"))
    if regioes_janela:
        rel["regioes_janela"] = regioes_janela               # 18/12: detector ou visão (com custo) por janela_tela
    gravar_json(trabalho / "montagem.json", rel)
    (trabalho / "recursos_inicio.json").unlink(missing_ok=True)   # terminou: a próxima tentativa não herda esta base
    prog(1.0, "Montagem pronta")
    return rel


def pode_reaproveitar(ant: dict, edl: dict, cfg=None) -> bool:
    """montagem.json antigo vale se o EDL, a versão e o kit são os mesmos E nenhum som real ficou pendente por rede (com
    pendência, a próxima montagem tenta baixar de novo; senão o filme sem som seria reaproveitado para sempre).
    Bloco 2 (03/12): o mesmo para a limpeza de voz. Filme montado com voz SEM a IA (o DFN3 ainda não tinha baixado no boot) não
    é reaproveitado quando o modelo já está no disco; sem o modelo, reaproveita (refazer daria o mesmo filme)."""
    if not (ant.get("edl_hash") == hash_obj(edl) and ant.get("versao") == VERSAO and ant.get("kit") == OV._versao_kit()
            and int((ant.get("sons_reais") or {}).get("pendentes") or 0) == 0):
        return False
    # bloco 6 (03/12): filme com plano horizontal que ficou de enquadre fixo por falta do YuNet é refeito quando o modelo chega
    if int((ant.get("reframe") or {}).get("sem_detector") or 0) and RF.ativo() and RF.modelo_rostos(cfg):
        return False
    # 22/12: efeito que tocou na reserva (a gravação não tinha chegado) e hoje está no servidor: monta de novo, com ela
    na_reserva = ((ant.get("audio") or {}).get("sfx") or {}).get("na_reserva") or []
    if na_reserva:
        from motor import sfx_gravados
        if any(sfx_gravados.no_cache(int(i), cfg) is not None for i in na_reserva):
            return False
    lz = resumo_limpeza((ant.get("audio") or {}).get("voz"))
    return lz["limpas"] == lz["total"] or not _dfn3_no_disco(cfg)


def resumo_reframe(res_pl: dict) -> dict:
    """Bloco 6: {algo, horizontais, seguindo, sem_detector, desligado, falhas, avisos} a partir do resultado dos planos.
    `seguindo` conta os planos com a trajetória (do cache ou recém-feita); falha do reframe no render vira aviso."""
    est = [v.get("reframe") for v in res_pl.values() if v.get("reframe")]
    falhas = [f"{k}: {(v['info']['reframe'] or {}).get('erro')}" for k, v in res_pl.items()
              if ((v.get("info") or {}).get("reframe") or {}).get("erro")]
    out = {"algo": RF.ALGO, "horizontais": len(est), "seguindo": sum(1 for e in est if e == "seguindo") - len(falhas),
           "sem_detector": sum(1 for e in est if e == "sem_detector"), "desligado": sum(1 for e in est if e == "desligado"),
           "falhas": len(falhas), "avisos": []}
    if out["sem_detector"]:
        # 15/12 (revisão da onda 2): desde o formato no pedido o reenquadre também anda na vertical (9:16 -> 4:5, 1:1, 16:9);
        # o aviso não diz mais "9:16 ... fonte horizontal" para um plano vertical
        out["avisos"].append(f"reframe sem detector de rosto (YuNet indisponível): {out['sem_detector']} plano(s) de fonte em "
                             "outra proporção ficaram com o enquadre fixo de antes")
    if out["desligado"]:
        out["avisos"].append(f"reframe desligado (EDITOR_REFRAME=0): {out['desligado']} plano(s) de fonte em outra proporção com "
                             "o enquadre fixo de antes")
    out["avisos"] += [f"reframe falhou, ficou o enquadre fixo: {f}" for f in falhas[:5]]
    return out


def _dfn3_no_disco(cfg) -> bool:
    """No disco e sem marca de que não carregou (revisão 03/12: senão o filme seria refeito a cada pedido)."""
    try:
        return DFN3.utilizavel(cfg)
    except Exception:  # noqa: BLE001 - sem como olhar o disco (cfg sem pasta de dados): como se não houvesse
        return False


FERRAMENTA_VOZ = "DeepFilterNet3 (limpeza com IA, local) + nivelamento"
FERRAMENTA_VOZ_SEM_IA = "nivelamento (sem limpeza por IA: modelo DFN3 indisponível)"


def resumo_limpeza(rel_voz) -> dict:
    """{"limpas", "total"}: quantas peças de voz passaram pela limpeza por IA (rel de montar_voz, campo `limpeza_ia`)."""
    pecas = [r for r in (rel_voz or []) if isinstance(r, dict)]
    return {"limpas": sum(1 for r in pecas if r.get("limpeza_ia")), "total": len(pecas)}


def aviso_limpeza(lz: dict | None) -> list[str]:
    lz = lz or {}
    falta = int(lz.get("total") or 0) - int(lz.get("limpas") or 0)
    if falta <= 0:
        return []
    return [f"sem limpeza por IA (modelo indisponível): {falta} de {lz['total']} trecho(s) de fala só com a cadeia de nível"]


def _achado_voz(n_voz: int, lz: dict) -> str:
    if not n_voz:
        return "Filme sem fala: só a trilha"
    s = "s" if n_voz != 1 else ""
    if lz["total"] and lz["limpas"] == lz["total"]:
        return f"{n_voz} trecho{s} de fala limpo{s} e nivelado{s}"
    if not lz["limpas"]:
        return f"{n_voz} trecho{s} de fala nivelado{s}, sem limpeza por IA (modelo indisponível)"
    return f"{n_voz} trecho{s} de fala nivelado{s}; limpeza por IA em {lz['limpas']} de {lz['total']} (modelo indisponível no resto)"


def _sons_no_relatorio(edl: dict, preparo: dict | None, mixados: dict | None) -> dict:
    """montagem.json.sons_reais: o que entrou (metadado, nunca áudio), o que faltou e por quê, pendências e a licença.

    Item que a preparação deixou pronto e que NÃO entrou na mixagem (o cache perdeu o arquivo no meio, a pista quebrou) fica
    pendente: senão a montagem seria reaproveitada para sempre sem o som. O descartado por nível (quase mudo) não é pendente."""
    from motor import sons_reais as SONS
    prep = preparo or {}
    mix = {m["id"]: m for m in (mixados or {}).get("sons") or []}
    por_id = {x["id"]: x for x in prep.get("itens") or []}
    itens = []
    for it in edl.get("sons_reais") or []:
        if it["id"] not in mix:
            continue
        x = por_id.get(it["id"], {})
        itens.append({"id": it["id"], "papel": it["papel"], "desc": it["desc"], "id_banco": mix[it["id"]]["id_banco"],
                      "item": x.get("item", it["item"]), "pacote": x.get("pacote", it["pacote"]), "biblioteca": x.get("biblioteca", it["biblioteca"]),
                      "nome": x.get("nome", it["nome"]), "url": x.get("url", it["url"]), "t0": it["t0"], "t1": it["t1"],
                      "origem": x.get("origem", "cache"), "verificacao": x.get("verificacao"), "voz": x.get("voz"),
                      "ganho_db": mix[it["id"]].get("ganho_db")})
    entrou = {x["id"] for x in itens}
    faltaram = list(prep.get("faltaram") or [])
    descartados = {d["id"]: d for d in (mixados or {}).get("descartados") or []}
    erro_pista = (mixados or {}).get("erro")
    for it in edl.get("sons_reais") or []:
        if it["id"] in entrou or any(f["id"] == it["id"] for f in faltaram):
            continue
        if it["id"] in descartados:
            faltaram.append({"id": it["id"], "desc": it["desc"], "motivo": descartados[it["id"]]["motivo"], "pendente": False})
        elif preparo is None:
            faltaram.append({"id": it["id"], "desc": it["desc"], "motivo": "não está no cache (a preparação não rodou)", "pendente": True})
        else:
            motivo = f"a pista quebrou ({erro_pista})" if erro_pista else "estava pronto e sumiu do cache antes da mixagem"
            faltaram.append({"id": it["id"], "desc": it["desc"], "motivo": motivo, "pendente": True})
    return {"itens": itens, "faltaram": faltaram, "pendentes": sum(1 for f in faltaram if f.get("pendente")),
            "sem_som_na_direcao": ((edl.get("origem") or {}).get("sons_reais") or {}).get("sem_som") or [],
            "pedidos_http": prep.get("pedidos_http", 0), "bytes": prep.get("bytes", 0), "avisos": list(prep.get("avisos") or []),
            "licenca": dict(prep.get("licenca") or SONS.LICENCA)}
def _mmss(t: float) -> str:
    return f"{int(t) // 60}:{int(t) % 60:02d}"


def _achado_sons(ps, sons: dict, pedidos: int) -> None:
    """'3 de 4 sons reais prontos (8,5 MB); 1 ficou de fora.' Só números da preparação; o motivo de cada um fica no relatório."""
    prontos, fora = len(sons.get("itens") or []), len(sons.get("faltaram") or [])
    mb = round((sons.get("bytes") or 0) / 1e6, 1)
    ps.anotar(prontos=prontos, fora=fora, mb=mb)
    txt = f"{prontos} de {pedidos} sons reais prontos" + (f" ({str(mb).replace('.', ',')} MB baixados)" if mb else "")
    if fora:
        txt += f"; {fora} ficou de fora" if fora == 1 else f"; {fora} ficaram de fora"
    ps.achou(txt + ".")


def _achado_mix(edl: dict, res_au: dict) -> str:
    """'Música 9 dB abaixo da fala, -14,1 LUFS; a 2ª música entra aos 0:42.' Números da mixagem, nunca do modelo."""
    partes = []
    if isinstance(res_au.get("voz_sobre_cama_db"), (int, float)):
        partes.append(f"Fala {res_au['voz_sobre_cama_db']:.0f} dB acima da música")
    if isinstance(res_au.get("lufs"), (int, float)):
        partes.append(f"{res_au['lufs']:.1f} LUFS".replace(".", ","))
    tr = edl.get("trilha") or {}
    faixas = tr.get("faixas") or []
    for i, f in enumerate(faixas[1:], 2):
        t = f.get("troca_em", f.get("entra_em"))
        if isinstance(t, (int, float)):
            partes.append(f"a {i}ª música entra aos {_mmss(t)}")
    if isinstance(tr.get("acorde_final"), (int, float)):
        partes.append(f"o acorde final cai aos {_mmss(tr['acorde_final'])}")
    if not tr.get("chave") and not faixas:
        partes.append("sem música")
    if edl.get("voz") and not edl.get("tom_sala") and ((edl.get("origem") or {}).get("tom_sala") or {}).get("motivo"):
        partes.append("sem tom de sala: " + str(edl["origem"]["tom_sala"]["motivo"]))      # onda 4, D45: dito, nunca calado
    return "; ".join(partes) or "Mix pronto"


def revisao_cor(edl: dict, res_pl: dict, pasta: pathlib.Path) -> list[dict]:
    """Antes/depois da cor por plano (quadro do meio + medição), na ordem do filme, para a revisão do dono e o QA."""
    shutil.rmtree(pasta, ignore_errors=True)
    out = []
    for p in edl["planos"]:
        r = res_pl.get(p["id"])
        info = PL.ler_antes_depois(r["arquivo"]) if r else None
        if not info:
            continue
        pasta.mkdir(parents=True, exist_ok=True)
        item = {"plano": p["id"], "t0": p["t0"], "t1": p["t1"], "look": info["look"], "look_nome": info["look_nome"],
                "balanco": info.get("balanco"), "antes": info["antes"], "depois": info["depois"],
                "saturacao": CR.checar_saturacao(info["antes"], info["depois"], info["look"])}   # cor viva: antes/depois e aviso
        # 15/12 (onda 3, pele): onde a pele foi medida (rosto ou quadro inteiro), se o look é escolha da direção e o giro feito
        for k in ("pele_ancora", "look_de_escolha", "pele_giro"):
            if k in info:
                item[k] = info[k]
        for lado in ("antes", "depois"):
            destino = pasta / f"{p['id']}_{lado}.jpg"
            shutil.copyfile(info[f"{lado}_jpg"], destino)
            item[f"{lado}_jpg"] = str(destino)
        out.append(item)
    if out:
        gravar_json(pasta / "cor.json", out)
    return out


def _gravar(arm, chave: str, origem: pathlib.Path) -> str:
    try:
        return arm.gravar(chave, origem, mover=True)
    except TypeError:
        return arm.gravar(chave, origem)


def limpar_versoes_antigas(dados, p: str, v: str) -> int:
    """Pastas de trabalho (montagem e conferência) das OUTRAS versões do projeto saem quando uma versão nova começa a montar.
    Antes só a entrega apagava: versão reprovada nunca é entregue e ficava no disco (27/11, Bastidores do Super Kal: V1 a V3
    comeram ~2,8 GB do volume de 5 GB). O filme, a mixagem e os stems públicos de cada versão continuam no armazenamento."""
    apagado = 0
    for etapa_dir in ("montagem", "qa"):
        base = pathlib.Path(dados) / "tmp" / etapa_dir / p
        if not base.is_dir():
            continue
        for d in base.iterdir():
            if d.is_dir() and d.name != v:
                apagado += sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
                shutil.rmtree(d, ignore_errors=True)
    return apagado


PESADOS_DA_VERSAO = ("mix.wav", "stems/")   # o filme, a direção, a conferência e a cor de cada versão ficam


def limpar_saidas_substituidas(con, arm, p: str, v: str) -> int:
    """Versão substituída (nem entregue, nem aprovada, nem a que vai montar agora) perde a mixagem e os stems no
    armazenamento: só a conferência DESSA versão os ouvia. O filme fica para o dono assistir à segurada."""
    if arm is None or not hasattr(arm, "listar"):
        return 0
    r = con.execute("SELECT dados FROM projetos WHERE id=?", (p,)).fetchone()
    aprovadas = set((json.loads(r["dados"] or "{}").get("aprovadas") or {}) if r else ())
    apagado = 0
    for linha in con.execute("SELECT id, estado FROM versoes WHERE projeto=?", (p,)).fetchall():
        if linha["id"] == v or linha["estado"] == "entregue" or linha["id"] in aprovadas:
            continue
        base = f"saidas/{p}/{linha['id']}/"
        for chave in list(arm.listar(base)):
            if any(chave[len(base):].startswith(x) for x in PESADOS_DA_VERSAO):
                try:
                    apagado += arm.tamanho(chave)
                    arm.apagar(chave)
                except Exception:  # noqa: BLE001 - limpeza nunca derruba a montagem
                    pass
    return apagado


def limite_cache_planos_mb(dados, pasta=None) -> int:
    """Teto do cache de planos. No volume de dados: o da variável (1200 MB) e no máximo 15% do disco (volume de 5 GB -> 750
    MB). 03/12 (bloco 5): em outro disco (EDITOR_CACHE_PLANOS_DIR, o efêmero do contêiner): a variável ou 20000 MB, no
    máximo 40% do disco (o intermediário sem perda tem ~2,3 GB por minuto de filme)."""
    pasta = pathlib.Path(pasta) if pasta is not None else PL.pasta_cache(dados)
    if _mesmo_disco(pasta, dados):
        teto, fracao = int(os.environ.get("EDITOR_CACHE_PLANOS_MB") or "1200"), 0.15
        alvo = dados
    else:
        teto, fracao = int(os.environ.get("EDITOR_CACHE_PLANOS_MB") or "20000"), 0.40
        alvo = pasta if pasta.exists() else pasta.parent
    try:
        total_mb = shutil.disk_usage(alvo).total / 1e6
    except OSError:
        return teto
    return max(200, min(teto, int(total_mb * fracao)))


def limpar_cache_planos(cfg, edl: dict | None = None, fontes: Fontes | None = None) -> dict:
    """09/12 (revisão 03/12, item 6). Nesta ordem: (1) o <dados>/cache/planos órfão sai inteiro, uma vez, quando
    EDITOR_CACHE_PLANOS_DIR aponta para outro lugar; (2) com o EDL, os clipes deste filme ganham mtime de agora (os.utime ANTES
    da expulsão: nunca saem primeiro); (3) a expulsão por uso até o teto. Nunca derruba a montagem."""
    import logging
    log = logging.getLogger("motor.montagem")
    out = {"orfao": 0, "tocados": 0, "apagado": 0}
    try:
        out["orfao"] = PL.limpar_cache_orfao(cfg.dados)
        if out["orfao"]:
            log.info("cache de planos antigo no volume apagado: %.1f MB", out["orfao"] / 1e6)
    except Exception:  # noqa: BLE001
        log.exception("limpeza do cache de planos antigo falhou")
    pasta = PL.pasta_cache(cfg.dados)
    if edl is not None and fontes is not None:
        try:
            out["tocados"] = PL.tocar_cache(edl, fontes, pasta, rostos=RF.modelo_rostos(cfg))
        except Exception:  # noqa: BLE001 - sem o toque, a expulsão segue (no pior caso, refaz planos deste filme)
            log.exception("toque dos planos do filme no cache falhou")
    try:
        out["apagado"] = PL.limpar_cache(pasta, limite_cache_planos_mb(cfg.dados))
    except Exception:  # noqa: BLE001
        log.exception("limpeza do cache de planos falhou")
    return out


def _mesmo_disco(pasta: pathlib.Path, dados) -> bool:
    """A pasta (ou o primeiro pai que existe) está no mesmo dispositivo que os dados? Sem como saber: sim (regra do volume)."""
    p = pathlib.Path(pasta)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        return os.stat(p).st_dev == os.stat(dados).st_dev
    except OSError:
        return True


def intermediario_planos(est_pl: dict, res_pl: dict) -> dict:
    """Bloco 5: o que os planos usados no filme são (pelo clipe de cada um, inclusive os que vieram do cache) e quantas
    codificações com perda o vídeo passa até a entrega: 1 (só a final) com todos sem perda e buffer sem JPEG; 2 senão."""
    esc = dict(est_pl.get("intermediario") or {})
    modos = [PL.modo_intermediario(v.get("arquivo", "")) for v in res_pl.values()]
    h264 = sorted(k for k, v in res_pl.items() if PL.modo_intermediario(v.get("arquivo", "")) == PL.H264)
    jpeg = sorted(k for k, v in res_pl.items() if (v.get("info") or {}).get("buffer") == "jpeg")
    r = {"codec": "utvideo" if not h264 else ("h264" if len(h264) == len(modos) else "misto"),
         "codificacoes_com_perda": 1 if not h264 and not jpeg else 2, "escolha": esc}
    avisos = []
    if h264:
        avisos.append(f"{len(h264)}/{len(modos)} planos em H.264 crf 14 (" + (esc.get("motivo") or "do cache antigo") + ")")
    if jpeg:
        avisos.append(f"{len(jpeg)} planos com buffer JPEG (sem disco para o buffer sem perda): {', '.join(jpeg[:5])}")
    if avisos:
        r["aviso"] = "export com 2 codificações: " + "; ".join(avisos)
    return r


def limite_cache_partes_mb(dados) -> int:
    """02/12: teto do cache de partes da composição: EDITOR_CACHE_PARTES_MB (1500 MB, ~4 filmes de 2-3 min em crf 17) e no
    máximo 10% do disco. O mais antigo por uso sai primeiro; o filme que está sendo reeditado é sempre o mais recente."""
    teto = int(os.environ.get("EDITOR_CACHE_PARTES_MB", "1500"))
    try:
        total_mb = shutil.disk_usage(dados).total / 1e6
    except OSError:
        return teto
    return max(200, min(teto, int(total_mb * 0.10)))


@etapa("montagem")
def etapa_montagem(ctx) -> dict:
    p, v = ctx.projeto, ctx.alvo or "v1"
    arm = ctx.armazenamento
    if arm is None:
        raise ErroDefinitivo("armazenamento indisponível")
    limpar_versoes_antigas(ctx.cfg.dados, p, v)
    try:
        limpar_saidas_substituidas(ctx.con, arm, p, v)
    except Exception:  # noqa: BLE001 - a limpeza nunca derruba a montagem (banco antigo, armazenamento sem listagem)
        pass
    # 09/12 (revisão 03/12, item 6): o cache de planos é limpo depois de o EDL ficar pronto, com os planos DESTE filme tocados
    # antes da expulsão por uso (antes a limpeza rodava aqui, antes dos acertos, e levava os planos do próprio filme)
    COMP.limpar_cache_partes(pathlib.Path(ctx.cfg.dados) / "cache" / "partes", limite_cache_partes_mb(ctx.cfg.dados))
    chave_edl = f"saidas/{p}/{v}/edl.json"
    if not arm.existe(chave_edl):
        raise ErroDefinitivo(f"sem EDL em {chave_edl}")
    edl = json.loads(pathlib.Path(arm.caminho_local(chave_edl)).read_text(encoding="utf-8"))
    trabalho = pathlib.Path(ctx.cfg.dados) / "tmp" / "montagem" / p / v
    # verificação de fatos (regra do dono): número errado na fala sai CERTO na tela; relatório em edl.qa.fatos
    antes = hash_obj(edl)
    try:                                                    # 22/12: apoio de fora (motor/apoio_externo): o que só versão substituída usava
        from motor.etapas import broll_frase                 # sai do disco; o que este filme usa e não está mais lá baixa de novo
        broll_frase.garantir_apoio(arm, ctx, edl)
        broll_frase.limpar_apoio_substituido(ctx.con, arm, p, v)
    except Exception as e:  # noqa: BLE001 - arrumação de apoio nunca derruba a montagem
        print(f"[montagem] arrumação do apoio de fora falhou: {type(e).__name__}: {str(e)[:160]}", flush=True)
    try:                                                    # 23/12: o título saiu? a legenda que esperava por ele volta
        ROSTOS.devolver_palavras_do_titulo(edl)
        OV.arrumar_palavras(edl)
    except Exception as e:  # noqa: BLE001 - melhoria: sem ela o filme sai como estava
        print(f"[montagem] as palavras da legenda não foram arrumadas: {type(e).__name__}: {str(e)[:160]}", flush=True)
    # 21/12 (prova 14): número na tela que nem a fala nem o pedido dizem sai antes da verificação de fatos (de graça)
    from motor.etapas import numero_sem_fonte
    numero_sem_fonte.aplicar(edl, pedido=_contexto(ctx, arm, p))
    try:        # 22/12: só o dito com certeza vai para a tela, em toda montagem (pega o EDL que não passou pelo resolvedor)
        texto_so_dito(edl, Fontes(edl, arm, ctx.cfg.dados), _contexto(ctx, arm, p) + " | " + _ajustes_do_dono(ctx, p))
    except Exception as e:  # noqa: BLE001 - a régua nunca derruba a montagem: a conferência mede de novo
        print(f"[montagem] a régua do texto dito não rodou: {type(e).__name__}: {str(e)[:160]}", flush=True)
    try:                                                    # 22/12: «proibido: qualquer preço na tela» vale para a legenda também
        from motor.etapas import preco_proibido
        preco_proibido.aplicar(edl, arm.ler_json(f"projetos/{p}/pedido.json") if arm.existe(f"projetos/{p}/pedido.json") else None)
    except (ValueError, OSError) as e:
        print(f"[montagem] não li o pedido para conferir preço proibido: {type(e).__name__}", flush=True)
    from motor.etapas import camadas as CAM                 # 22/12: etiqueta fora da palavra dela vai para o lugar em toda montagem
    if CAM.textos_fora_da_hora(edl):
        edl.setdefault("origem", {}).setdefault("avisos", []).extend(CAM.arrumar(edl))
    from motor.etapas.montagem import invariantes as INV    # 21/12 (varredura de 206 EDLs): as invariantes do render, gravadas
    notas_inv, probs_inv = INV.consertar(edl)                # no EDL que a conferência lê (plano mínimo, pisca preto, camadas fora)
    if notas_inv:
        edl.setdefault("origem", {})["invariantes"] = notas_inv[:20]
    if probs_inv:
        raise ErroDefinitivo("EDL inválido para o render: " + "; ".join(probs_inv[:5]))
    with passos.passo("montagem.fatos", ferramenta=fatos.rotulo(ctx.cfg)) as ps_ft:
        rel_ft = fatos.revisar(edl, ctx.cfg, Fontes(edl, arm, ctx.cfg.dados), contexto=_contexto(ctx, arm, p), projeto=p, trabalho=trabalho / "fatos")
        _achado_fatos(ps_ft, rel_ft or {})
    # corte de fala pelo som (onda 4, D44): só a ponta que a conferência reprovaria muda; a marca em origem.cortes_audio faz a
    # segunda montagem do mesmo EDL não mexer em nada (e o render reaproveitado continua valendo)
    fontes_edl = Fontes(edl, arm, ctx.cfg.dados)
    # 16/12 (onda 8): cortes pelo som, voz sobreposta e sincronia das câmeras pela MESMA função do portão (montagem/audio.py)
    AUDIO.preparar_som(edl, fontes_edl, ctx.cfg, sincronizar=_sincronizar,
                       passo_cortes=lambda: passos.passo("montagem.cortes", ferramenta=AUDIO.FERRAMENTA_CORTES, n=len(edl.get("voz") or [])))
    # 09/12: plano de gravação escura ou noturna ganha limpeza de imagem; a decisão (luz, força, de onde veio a medida) fica
    # em edl.origem.limpeza_imagem, gravada junto com o EDL (o master 4K remonta com a mesma decisão)
    # (o número de planos limpos aparece no passo montagem.planos; sem passo novo, que pediria linha nova no equipe.json)
    try:
        PL.registrar_limpeza(edl, fontes_edl, nice=int(getattr(ctx.cfg, "nice", 5) or 0))
    except Exception:  # noqa: BLE001 - a limpeza é melhoria: falha aqui nunca derruba a montagem
        pass
    # 22/12: a exposição do plano com gente é decidida também pelo rosto; a decisão fica em edl.origem.rosto_luz (como a limpeza)
    try:
        PL.registrar_luz_rosto(edl, fontes_edl, RF.modelo_rostos(ctx.cfg), cache=pathlib.Path(ctx.cfg.dados) / "tmp" / "montagem" / p,   # a medida do rosto mora na pasta do projeto: sai com ele (apagar.pastas_locais)
                               nice=int(getattr(ctx.cfg, "nice", 5) or 0))
    except Exception as e:  # noqa: BLE001 - idem: sem a medida, a exposição é a do quadro, como sempre
        print(f"[montagem] luz do rosto ficou de fora: {type(e).__name__}: {str(e)[:160]}", flush=True)
    # 09/12: texto fora do rosto ANTES do render (título do gancho e legenda); a decisão fica em edl.origem.texto_rosto e o
    # resumo aparece no passo do overlay (montagem.overlay). Sem rosto, sem detector ou com erro: nada muda.
    encaixar_texto(edl, fontes_edl, ctx.cfg)
    try:                                                    # 22/12: a imagem de apoio leva o som gravado do que mostra
        from motor import sfx_gravados
        sfx_gravados.vestir_apoios(edl)
    except Exception as e:  # noqa: BLE001 - som de apoio é enriquecimento, nunca derruba a montagem
        print(f"[montagem] som do apoio ficou de fora: {type(e).__name__}: {str(e)[:160]}", flush=True)
    if hash_obj(edl) != antes:
        arm.gravar(chave_edl, _bytes_json(edl))
    limpar_cache_planos(ctx.cfg, edl, fontes_edl)
    chave_rel = f"saidas/{p}/{v}/montagem.json"
    if arm.existe(chave_rel) and arm.existe(f"saidas/{p}/{v}/final.mp4"):
        ant = json.loads(pathlib.Path(arm.caminho_local(chave_rel)).read_text(encoding="utf-8"))
        if pode_reaproveitar(ant, edl, ctx.cfg):
            return {"versao": v, "reaproveitada": True, "final": f"saidas/{p}/{v}/final.mp4"}
    sons = None
    if edl.get("sons_reais"):                               # a rede só é usada AQUI, antes do render (M6); falha = aviso
        ctx.progresso(0.01, f"Montagem: buscando {len(edl['sons_reais'])} som(ns) real(is) do banco")
        # mesa ao vivo: o dono vê a busca dos sons reais como um passo (quantos entraram, quantos ficaram de fora e o tamanho)
        with passos.passo("montagem.sons", ferramenta="banco de sons reais da casa (gravações livres do archive.org), baixados e conferidos",
                          n=len(edl["sons_reais"])) as ps_sr:
            # 16/12 (onda 8): a mesma função do portão (montagem/audio.py); nada dos sons reais derruba a montagem
            sons = AUDIO.preparar_sons_reais(edl, ctx.cfg)
            _achado_sons(ps_sr, sons, len(edl["sons_reais"]))
    AUDIO.preparar_efeitos(edl, ctx.cfg)                    # 22/12: as gravações dos efeitos no cache, antes do render (a rede só aqui)
    rel = montar(edl, trabalho, Fontes(edl, arm, ctx.cfg.dados), ctx.cfg, progresso=ctx.progresso, sons_reais=sons,
                 seguro=modo_seguro(ctx.job))
    base = f"saidas/{p}/{v}"
    _gravar(arm, f"{base}/final.mp4", pathlib.Path(rel["final"]))
    _gravar(arm, f"{base}/mix.wav", pathlib.Path(rel["mix"]))
    publicos = {n: a for n, a in rel["stems"].items() if n not in STEMS_PRIVADOS}
    for nome, arq in publicos.items():
        _gravar(arm, f"{base}/stems/{nome}.flac", pathlib.Path(arq))
    rel["chaves"] = {"final": f"{base}/final.mp4", "mix": f"{base}/mix.wav", "stems": {n: f"{base}/stems/{n}.flac" for n in publicos}}
    # o stem `reais` é o som do banco ISOLADO: a licença proíbe redistribuir som solto. Fica só no disco de trabalho (o QA
    # ouve dali; a entrega apaga a pasta), nunca no armazenamento, que é servido e vai para o R2
    privados = {n: a for n, a in rel["stems"].items() if n in STEMS_PRIVADOS}
    if privados:
        rel["stems_locais"] = privados
    for item in rel.get("cor") or []:                       # revisão da cor: imagens e medição ao lado do vídeo
        for lado in ("antes", "depois"):
            chave = f"{base}/cor/{item['plano']}_{lado}.jpg"
            _gravar(arm, chave, pathlib.Path(item.pop(f"{lado}_jpg")))
            item[lado + "_chave"] = chave
    if rel.get("cor"):
        arm.gravar(f"{base}/cor.json", _bytes_json(rel["cor"]))
        rel["chaves"]["cor"] = f"{base}/cor.json"
    arm.gravar(chave_rel, _bytes_json(rel))
    ainda_e_minha(ctx)                                      # 10/12: montagem parada não reabre versão reprovada
    ctx.con.execute("UPDATE versoes SET estado='montada', video=? WHERE projeto=? AND id=?", (f"{base}/final.mp4", p, v))
    limpar_cache_planos(ctx.cfg)                            # os deste filme acabaram de ser tocados pelo render
    COMP.limpar_cache_partes(pathlib.Path(ctx.cfg.dados) / "cache" / "partes", limite_cache_partes_mb(ctx.cfg.dados))
    return {"versao": v, "final": f"{base}/final.mp4", "tempos": rel["tempos"], "overlay_ms_quadro": rel["overlay"]["ms_quadro_efetivo"]}


def encaixar_texto(edl: dict, fontes: Fontes, cfg) -> dict:
    """09/12: passo `rostos` (texto fora do rosto). Nunca derruba a montagem: erro vira aviso em origem.texto_rosto."""
    try:
        return ROSTOS.encaixar(edl, fontes, cfg)
    except Exception as e:  # noqa: BLE001 - o encaixe é melhoria: o filme sai com o texto onde a direção pôs
        rel = {"algo": ROSTOS.ALGO, "erro": f"{type(e).__name__}: {str(e)[:160]}", "mudou": []}
        edl.setdefault("origem", {})["texto_rosto"] = rel
        return rel


def _sincronizar(edl: dict, fontes: Fontes, cfg) -> dict | None:
    """Passo `montagem.sincronia` (onda 4, D47): no diálogo (`vozes = varias`), o plano da segunda câmera passa para o ponto
    em sincronia com a voz, medido pelo áudio (`etapas/sincronia_cameras.py`, frente MOTOR-B). Sem o módulo, fora do diálogo
    ou com falha: nada muda (a conferência mede a sincronia de novo e não confia no EDL)."""
    if (edl.get("origem") or {}).get("vozes") != "varias" or not edl.get("planos") or not edl.get("voz"):
        return None
    try:
        from motor.etapas import sincronia_cameras as SINC
    except ImportError:
        return None
    from motor.etapas.montagem.comum import ler_audio
    memo: dict = {}

    def audio_de(fid: str):
        if fid not in memo:
            try:
                memo[fid] = (ler_audio(fontes.audio(fid), sr=16000, cfg=cfg), float(fontes.offset(fid)))
            except Exception:  # noqa: BLE001 - fonte sem áudio: esse plano não é alinhado
                memo[fid] = None
        return memo[fid]
    with passos.passo("montagem.sincronia", ferramenta="correlação do áudio entre as câmeras (envelope + GCC-PHAT, local)") as ps:
        try:
            rel = SINC.alinhar(edl, audio_de, "varias")
        except Exception as e:  # noqa: BLE001 - sincronia que quebra não derruba a montagem: os planos ficam como vieram
            ps.achou(f"Sincronia não rodou ({type(e).__name__}); os planos ficam como o diretor pôs")
            return None
        if isinstance(rel, dict):
            edl.setdefault("origem", {})["sincronia"] = rel
            alinhados = sum(1 for p in (rel.get("planos") or {}).values() if abs(float(p.get("s0_depois", 0)) - float(p.get("s0_antes", 0))) >= 0.02)
            ps.anotar(alinhados=alinhados, pares=len(rel.get("pares") or {}))
            ps.achou(f"{alinhados} plano{'s' if alinhados != 1 else ''} em sincronia com a voz" if alinhados else "Nenhum plano precisou de sincronia")
        return rel


def _achado_fatos(ps, rel: dict) -> None:
    """'275 ml confere; 1 número corrigido na tela' com os números do relatório (edl.qa.fatos)."""
    est = rel.get("estado")
    itens = rel.get("itens") or []
    trecho = {a.get("id"): a.get("trecho") for a in rel.get("alegacoes") or []}
    conta = {k: sum(1 for i in itens if i.get("status") == k) for k in ("confirmado", "corrigido", "sem_fonte")}
    ps.anotar(n=len(rel.get("alegacoes") or itens), confere=conta["confirmado"], corrigidos=conta["corrigido"], sem_fonte=conta["sem_fonte"])
    if est in (None, "sem_numeros"):
        ps.achou("Nenhum número na tela para conferir")
    elif est == "desligado":
        ps.achou("Conferência de números desligada neste motor")
    elif est == "nao_conferido":
        ps.achou("Números não conferidos: o motor está sem a chave do cérebro")
    else:
        ex = next((trecho.get(i.get("id")) for i in itens if i.get("status") == "confirmado" and trecho.get(i.get("id"))), None)
        partes = [f"{ex} confere" if ex else f"{conta['confirmado']} confere{'m' if conta['confirmado'] != 1 else ''}"]
        if conta["corrigido"]:
            partes.append(f"{conta['corrigido']} corrigido{'s' if conta['corrigido'] != 1 else ''} na tela")
        if conta["sem_fonte"]:
            partes.append(f"{conta['sem_fonte']} sem fonte (segura a entrega)")
        ps.achou("; ".join(partes))


def _contexto(ctx, arm, p: str) -> str:
    """Nome do projeto + pedido do cliente: o preço e a oferta da loja se confirmam por ele."""
    try:
        nome = (ctx.con.execute("SELECT nome FROM projetos WHERE id=?", (p,)).fetchone() or {"nome": ""})["nome"]
    except Exception:  # noqa: BLE001
        nome = ""
    pedido = ""
    try:
        if arm.existe(f"projetos/{p}/pedido.json"):
            ped = arm.ler_json(f"projetos/{p}/pedido.json")
            pedido = " | ".join(str(ped.get(k) or "") for k in ("texto", "cliente", "obrigatorio") if ped.get(k))
    except Exception:  # noqa: BLE001 - sem pedido legível: confere só pelo produto
        pass
    return f"Projeto: {nome}. Pedido do cliente: {pedido[:1500] or '(sem pedido)'}"


def texto_so_dito(edl: dict, fontes, dono: str) -> list[str]:
    """22/12 (batida: «OFERTAS IMBATÍVEIS HOJE» no fecho; açougue: «CHÃ DE FORA · LOMBO»): antes de montar, o texto de tela que afirma
    o que ninguém disse ou usa palavra em que os dois ouvidos discordam sai (`etapas/texto_dito.py`, a régua do resolvedor). Aqui
    ela pega também o EDL que não passou pelo resolvedor (conserto local, ajuste direto, EDL mandado de fora) e lê a disputa das
    análises ao lado do áudio. Nada a tirar: o EDL fica intocado (o filme já montado continua valendo). `dono`: pedido e ajustes."""
    from motor.etapas import texto_dito
    an_de, ent_de = texto_dito.analises_ao_lado(fontes)
    return texto_dito.aplicar(edl, dono, disputadas=texto_dito.disputadas_no_filme(edl, an_de, ent_de), registrar=False)


def _ajustes_do_dono(ctx, p: str) -> str:
    """22/12: o que o dono escreveu depois do pedido (os pedidos vivos do projeto): também é fonte do texto de tela."""
    try:
        from motor import pedido as PED
        r = ctx.con.execute("SELECT dados FROM projetos WHERE id=?", (p,)).fetchone()
        return " | ".join(str(x.get("texto")) for x in PED.vivos(json.loads((r["dados"] if r else None) or "{}")) if x.get("texto"))[:3000]
    except Exception:  # noqa: BLE001 - sem a lista, vale o pedido do começo
        return ""


def _bytes_json(obj):
    import io
    return io.BytesIO(json.dumps(obj, ensure_ascii=False, indent=1).encode("utf-8"))


# 09/12: master 4K vertical depois da aprovação (registra a etapa "master" na fila; ver master.py)
from motor.etapas.montagem import master as _master  # noqa: E402,F401
