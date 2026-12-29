"""Worker do motor: pega jobs da fila, roda a etapa, encadeia a próxima.

uso:  python -m motor.worker                 (todas as etapas, roda para sempre)
      python -m motor.worker --ate-ocioso    (sai quando a fila esvazia: testes de aceitação)
      python -m motor.worker --etapas ingest,analise
      python -m motor.worker --sem espelho         (todas menos o espelho: o worker da edição quando há um só para o espelho)
Rode com nice -n 5 (a máquina é dividida). Vários workers podem rodar ao mesmo tempo (a fila é atômica).
"""
from __future__ import annotations

import argparse
import os
import socket
import threading
import time
import traceback

from motor import banco, config, disco, faxina, isolado, pipeline, soltar_cache, vigia
from motor.etapas import Contexto, ErroDefinitivo, carregar_todas, obter, passos
from motor.etapas import prevoo as _prevoo  # noqa: F401  16/12 (onda 7): registra a etapa "portao" (fora de etapas.ORDEM)
from motor.provedores import armazenamento_de


class _Batimento:
    """Renova o aluguel do job numa thread (conexão própria) enquanto a etapa roda. Assim o aluguel pode ser curto
    (banco.ALUGUEL_S) e um job de worker morto (kill -9, reinício) volta à fila em ~2 min, não em 10."""

    def __init__(self, cfg, job_id: str, intervalo: float | None = None, dono: str | None = None):
        self.cfg, self.job_id, self.dono = cfg, job_id, dono
        self.intervalo = intervalo or max(5.0, banco.ALUGUEL_S / 4)
        self._parar = threading.Event()
        self._t = threading.Thread(target=self._rodar, daemon=True)

    def _rodar(self):
        con = None
        try:
            con = banco.conectar(self.cfg.banco)
            while not self._parar.wait(self.intervalo):
                try:
                    banco.renovar(con, self.job_id, dono=self.dono)
                except Exception:  # noqa: BLE001 - banco ocupado: tenta no próximo batimento
                    pass
        except Exception:  # noqa: BLE001
            pass
        finally:
            if con is not None:
                con.close()

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._parar.set()
        self._t.join(timeout=5)


def _transacao(con, fn):
    con.execute("BEGIN IMMEDIATE")
    try:
        r = fn()
        con.execute("COMMIT")
        return r
    except BaseException:
        con.execute("ROLLBACK")
        raise


def recolher_mortos(con) -> int:
    """Jobs cujo worker morreu em todas as tentativas: 'falhou' + projeto no estado certo, numa transação só."""
    def fazer():
        mortos = banco.recolher_mortos(con)
        for j in mortos:
            if j["etapa"] in FUNDO:      # etapa de fundo não tem etapa_* na mesa: falha_definitiva só avisa, numa frase clara
                pipeline.falha_definitiva(con, j, j["erro"])
                continue
            alvo = None if j.get("alvo") == "-" else j.get("alvo")
            nums = passos.numeros_do_job(con, j)
            banco.emitir(con, j["projeto"], "etapa_erro", etapa=j["etapa"], alvo=alvo,
                         mensagem=passos.frase_erro(j["etapa"], n=nums.get("n"), versao=nums.get("versao"), e=j["erro"] or "", vai_tentar=False),
                         dados={"detalhe": (j["erro"] or "")[:300] + " (desistiu)", "vai_tentar": False})
            passos.fechar_abertos(con, j["projeto"], etapa=j["etapa"], alvo=alvo, so_sem_job_rodando=False)
            pipeline.falha_definitiva(con, j, j["erro"])
        return len(mortos)
    return _transacao(con, fazer)


FUNDO = ("entregas", "espelho", "dropbox")     # etapas de fundo: sem eventos etapa_* (o site não mostra na linha do tempo do filme)
PERIODO_S = 15 * 60
_ULTIMA_VOLTA = {"t": 0.0}


def periodicas(con, agora: float | None = None) -> dict:
    """A cada 15 min: entregas pendentes voltam para a fila na hora marcada; o espelho rearma e recupera arquivos antigos.
    Nunca derruba o worker."""
    out = {}
    for nome, fn in (("entregas", "motor.entregas_r2:reenfileirar_pendentes"), ("espelho", "motor.etapas.espelho:volta")):
        try:
            import importlib
            mod, f = fn.split(":")
            out[nome] = getattr(importlib.import_module(mod), f)(con, agora)     # cada escrita é atômica por conta própria
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            _sair_de_transacao(con)
    return out


def limpezas(con, agora: float | None = None) -> dict:
    """Onda 3, a cada 15 min junto das periódicas: o prazo de guarda das conversas (conversa/retencao.py) e a varredura
    dos projetos apagados (apagar.py). Cada uma no seu try: nunca derruba o worker e a conexão sai sem transação."""
    out = {}
    for nome, fn in (("retencao", "motor.conversa.retencao:volta"), ("apagar", "motor.apagar:varrer"), ("serie", "motor.serie:varrer"),
                     ("iguais", "motor.disco:unir_iguais_parado")):
        try:
            import importlib
            mod, f = fn.split(":")
            out[nome] = getattr(importlib.import_module(mod), f)(con, agora)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            _sair_de_transacao(con)
            out[nome] = {"erro": True}
    return out


def _talvez_periodicas(con) -> None:
    if time.time() - _ULTIMA_VOLTA["t"] >= PERIODO_S:
        _ULTIMA_VOLTA["t"] = time.time()
        periodicas(con)
        limpezas(con)


AQUECE_PAUSA_S = 45.0
AQUECE_LIVRE_GB = 2.0            # o banco de efeitos nunca disputa o disco com a montagem (mínimo dela: 1,5 GB)


def _aquecer_efeitos(cfg, parar: threading.Event | None = None, *, pausa_s: float = AQUECE_PAUSA_S) -> None:
    """22/12: traz para o servidor, aos poucos, as gravações do banco de efeitos (motor/sfx_gravados.py), para o filme não
    esperar download. Um processo só (trava de arquivo), só com a fila vazia e disco folgado; termina quando a lista acaba.
    Rede fora do ar: espera cada vez mais (até 30 min), nunca desiste de vez."""
    import fcntl
    import pathlib
    import shutil
    try:
        raiz = pathlib.Path(cfg.dados) / "cache" / "efeitos"
        raiz.mkdir(parents=True, exist_ok=True)
        with open(raiz / ".aquecendo.lock", "w") as trava:
            try:
                fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return                                           # outro worker já faz
            from motor import sfx_gravados as SFXG               # só quem pegou a trava carrega o numpy
            con = banco.conectar(cfg.banco)
            try:
                falhas = 0
                parar = parar or threading.Event()
                while not parar.wait(min(1800.0, pausa_s * 2 ** min(falhas, 6))):
                    ativo = con.execute("SELECT 1 FROM jobs WHERE estado IN ('pendente','rodando') LIMIT 1").fetchone()
                    if ativo or shutil.disk_usage(raiz).free < AQUECE_LIVRE_GB * 1e9:
                        continue
                    r = SFXG.aquecer(cfg, n=6)
                    if not r.get("faltam"):
                        return
                    falhas = 0 if r.get("baixados") else falhas + 1
            finally:
                con.close()
    except Exception:  # noqa: BLE001 - aquecer é ajuda, nunca derruba o worker
        traceback.print_exc()


def teto_tarefas() -> int | None:
    """Teto de processos + threads do contêiner (pids.max). Sem cgroup legível, None: a fila não limita."""
    try:
        from motor.etapas.montagem.comum import ler_cgroup
        return (ler_cgroup() or {}).get("pids_max") or None
    except Exception:  # noqa: BLE001
        return None


def rodar_um(con, cfg, arm, dono: str, etapas=None, sem=None) -> bool:
    recolher_mortos(con)
    if not isolado.ligado():
        job = banco.pegar(con, dono, etapas, sem=sem)
        return executar(con, cfg, arm, job) if job else False
    job = banco.pegar(con, dono, etapas, sem=sem, teto_tarefas=teto_tarefas())
    if not job:
        return False
    try:
        morte = isolado.rodar(con, job)
    except (OSError, MemoryError) as e:   # o servidor recusou abrir o processo (teto, memória): o worker nunca cai por isso
        traceback.print_exc()
        _devolver(con, job, e)
        time.sleep(ESPERA_RECUSA_S)
        return True
    except Exception as e:  # noqa: BLE001 - defeito do próprio vigia: conta a tentativa, senão repetiria para sempre
        traceback.print_exc()
        morte = f"{type(e).__name__}: {str(e)[:300]}"
    _fechar_morto(con, job, morte)
    return True


ESPERA_RECUSA_S = 5.0


def _devolver(con, job: dict, e: Exception) -> None:
    """O job nem começou: volta à fila sem gastar a tentativa."""
    _sair_de_transacao(con)
    try:
        con.execute("UPDATE jobs SET estado='pendente', dono=NULL, aluguel_ate=NULL, tentativas=MAX(0, tentativas-1), erro=?, atualizado=? "
                    "WHERE id=? AND dono=? AND estado='rodando'", (f"{type(e).__name__}: {str(e)[:300]}", time.time(), job["id"], job["dono"]))
        banco.soltar(con, job)
    except Exception:  # noqa: BLE001 - banco ocupado: o aluguel vence sozinho em 2 min
        traceback.print_exc()


def _fechar_morto(con, job: dict, morte: str | None) -> None:
    """21/12: o filho do job acabou. Se ele fechou a própria linha (o normal), nada a fazer. Se morreu no meio (vigia, falta de
    memória), a linha ainda é dele: volta à fila na hora, contando a tentativa, ou vai a 'falhou' com o projeto no estado certo."""
    et, proj = job["etapa"], job["projeto"]
    alvo_ev = None if job.get("alvo") == "-" else job.get("alvo")
    motivo = morte or "o processo saiu sem fechar o job"

    def fazer():
        if not banco.ainda_meu(con, job):
            r = con.execute("SELECT estado FROM jobs WHERE id=? AND dono=?", (job["id"], job["dono"])).fetchone()
            banco.soltar(con, job)
            if morte and r is not None and r["estado"] in ("cancelado", "pendente") and et not in FUNDO:   # parado a pedido e morto antes de se despedir
                passos.fechar_abertos(con, proj, etapa=et, alvo=alvo_ev, so_sem_job_rodando=False)
                banco.emitir(con, proj, "etapa_fim", etapa=et, alvo=alvo_ev, mensagem="Parado a pedido: o resultado desta etapa foi descartado.",
                             dados={"cancelado": True})
            return
        estado = banco.falhar(con, job["id"], motivo)
        if et not in FUNDO:
            nums = passos.numeros_do_job(con, job)
            if nums.get("versao") and _tentativa_interna(con, proj, nums["versao"]):
                nums.pop("versao")
            passos.fechar_abertos(con, proj, etapa=et, alvo=alvo_ev, so_sem_job_rodando=False)
            banco.emitir(con, proj, "etapa_erro", etapa=et, alvo=alvo_ev,
                         mensagem=passos.frase_erro(et, n=nums.get("n"), versao=nums.get("versao"), e=motivo, vai_tentar=estado == "pendente"),
                         dados={"detalhe": motivo[:300], "vai_tentar": estado == "pendente"})
        if estado == "falhou":
            pipeline.falha_definitiva(con, job, motivo)
    _sair_de_transacao(con)
    _transacao(con, fazer)


def executar(con, cfg, arm, job: dict) -> bool:
    """Roda um job já pego, neste processo, e fecha a linha dele (feito, de volta à fila ou falhou)."""
    proj, et, alvo = job["projeto"], job["etapa"], job.get("alvo")
    alvo_ev = None if alvo == "-" else alvo
    if et in FUNDO:
        return _rodar_fundo(con, cfg, arm, job)
    # mesa ao vivo (onda 2): o início diz quem começou (vídeo pelo número do envio, nunca pelo nome do arquivo), e um passo
    # raiz por job leva o tempo e o custo somado; os erros saem numa frase em pt-BR com o detalhe técnico em dados.detalhe
    nums = passos.numeros_do_job(con, job)
    if nums.get("versao") and _tentativa_interna(con, proj, nums["versao"]):
        nums.pop("versao")           # 16/12 (onda 7): tentativa interna não leva número de versão para a mesa do dono
    banco.emitir(con, proj, "etapa_inicio", etapa=et, alvo=alvo_ev, mensagem=passos.mensagem_inicio(et, nums.get("n"), nums.get("versao")))
    t0 = time.time()
    try:
        passos.abrir_raiz(con, job, nums)
        if et in disco.ETAPAS_DO_WORKER:      # 09/12: sem o mínimo livre (nem depois da limpeza), para ANTES de escrever
            disco.garantir(cfg, et, con, atual=(proj, alvo_ev) if alvo_ev else None)
        with _Batimento(cfg, job["id"], dono=job.get("dono")):
            ctx_job = Contexto(con=con, cfg=cfg, job=job, armazenamento=arm)
            saida = obter(et)(ctx_job) or {}
            # 16/12 (onda 8): as ferramentas da onda 6 rodando sozinhas (índice de b-roll na leitura, fila de geração e
            # roteador depois da direção). Fora da transação, dentro do batimento; nunca levanta e não muda o encadeamento.
            pipeline.apos_etapa(ctx_job, et, saida)

        def fechar():   # concluir + evento + próxima etapa: tudo ou nada (reinício no meio não perde o encadeamento)
            # 01/12: job cancelado enquanto rodava (/parar, reprovação do dono) NÃO volta à vida. Antes o worker terminava a montagem
            # "cancelada", marcava feito e encadeava conferência e conserto: nascia uma linhagem fantasma que disputava a fila e a
            # pasta com a versão seguinte (v81 a v93 do Bastidor: conferência com arquivo faltando).
            # 10/12: e a posse é da EXECUÇÃO: depois do /parar o dono pode pedir de novo (reprovar, consertar, direção manual) e a
            # mesma linha volta a 'pendente' com o pedido novo. Quem perdeu a posse descarta, sem concluir o pedido novo.
            if _foi_cancelado(con, job, et, alvo_ev, t0):
                return
            banco.concluir(con, job["id"], saida)
            passos.fechar_raiz("fim")
            banco.emitir(con, proj, "etapa_fim", etapa=et, alvo=alvo_ev, dados={"s": round(time.time() - t0, 2)})
            pipeline.depois(con, job, saida)
        _transacao(con, fechar)
    except ErroDefinitivo as e:
        def desistir():
            if _foi_cancelado(con, job, et, alvo_ev, t0):
                return                      # 10/12: parado a pedido não vira "erro" no projeto nem aviso de erro no celular
            if isinstance(e, disco.DiscoCheio) and _esperar_espaco(con, job, e, nums):
                return                      # o espaço que falta é de outro job rodando agora: volta à fila com atraso
            con.execute("UPDATE jobs SET max_tentativas=tentativas WHERE id=?", (job["id"],))
            banco.falhar(con, job["id"], str(e))
            frase = passos.frase_erro(et, n=nums.get("n"), versao=nums.get("versao"), definitivo=True)
            if isinstance(e, disco.DiscoCheio):
                frase = f"{frase[:-1]}: {e}."
            passos.fechar_raiz("erro", frase)
            banco.emitir(con, proj, "etapa_erro", etapa=et, alvo=alvo_ev, mensagem=frase,
                         dados={"detalhe": str(e)[:300], "vai_tentar": False})
            pipeline.falha_definitiva(con, job, str(e))
        _sair_de_transacao(con)
        _transacao(con, desistir)
    except Exception as e:  # noqa: BLE001 - qualquer falha volta para a fila
        def registrar():
            if _foi_cancelado(con, job, et, alvo_ev, t0):
                return                      # 10/12: o /parar matou o ffmpeg no meio; a falha é consequência, não defeito
            estado = banco.falhar(con, job["id"], traceback.format_exc())
            frase = passos.frase_erro(et, n=nums.get("n"), versao=nums.get("versao"), e=e, vai_tentar=estado == "pendente")
            passos.fechar_raiz("erro", frase)
            banco.emitir(con, proj, "etapa_erro", etapa=et, alvo=alvo_ev, mensagem=frase,
                         dados={"detalhe": f"{type(e).__name__}: {str(e)[:200]}", "vai_tentar": estado == "pendente"})
            if estado == "falhou":
                pipeline.falha_definitiva(con, job, f"{type(e).__name__}: {str(e)[:200]}")
        _sair_de_transacao(con)
        _transacao(con, registrar)
    finally:
        passos.soltar()
    return True


def _tentativa_interna(con, projeto: str, versao: str) -> bool:
    """16/12 (onda 7): a versão ainda é tentativa interna (projetos.dados["internas"]): a mesa diz "a versão", sem o número."""
    try:
        import json
        r = con.execute("SELECT dados FROM projetos WHERE id=?", (projeto,)).fetchone()
        return pipeline.versao_interna(json.loads((r["dados"] if r else None) or "{}"), versao)
    except Exception:  # noqa: BLE001 - na dúvida, a mensagem sai como sempre
        return False


def _foi_cancelado(con, job: dict, et: str, alvo_ev, t0: float) -> bool:
    """10/12 (p_03f1398673): esta execução perdeu a posse do job (/parar, reprovação do dono, pedido novo na mesma linha,
    outro worker). Antes: terminava em erro ("a montagem da V10 parou (faltou um arquivo de trabalho)"), o erro definitivo
    punha o projeto em 'erro' e avisava o celular, e a execução velha concluía o pedido novo com o resultado velho. Agora
    fecha como descartada, sem concluir, sem falhar, sem encadear e sem mexer no estado do projeto. Dentro da transação."""
    if banco.ainda_meu(con, job):
        return False
    r = con.execute("SELECT estado FROM jobs WHERE id=?", (job["id"],)).fetchone()
    cancelado = r is not None and r["estado"] == "cancelado"
    banco.soltar(con, job)
    passos.fechar_raiz("fim")
    msg = ("Parado a pedido: o resultado desta etapa foi descartado." if cancelado
           else "Um pedido mais novo tomou o lugar desta etapa: o resultado antigo foi descartado.")
    banco.emitir(con, job["projeto"], "etapa_fim", etapa=et, alvo=alvo_ev, mensagem=msg,
                 dados={"s": round(time.time() - t0, 2), "cancelado": True})
    return True


PESADAS = ("montagem", "master", "qa")      # etapas que enchem o disco de trabalho
ESPERA_DISCO_S = float(os.environ.get("EDITOR_DISCO_ESPERA_S") or 90)
DONO_ESPERANDO = "esperando-espaco"         # marca do job adiado: não conta como "outro rodando" para quem também espera


def _esperar_espaco(con, job: dict, e, nums: dict) -> bool:
    """DiscoCheio com outro job pesado rodando agora (outro projeto ou versão): o espaço que falta pode ser dele e volta
    quando ele terminar. O job volta à fila como erro comum, com atraso: fica 'rodando' com o aluguel no futuro (como o
    job de um worker morto, que `banco.pegar` só retoma quando o aluguel vence) e a tentativa é devolvida, senão o
    `banco.falhar` esgotaria as 3 tentativas em segundos. Sem nada rodando, devolve False e o erro é definitivo.
    Roda dentro da transação de quem chama."""
    t = time.time()
    outro = con.execute(
        f"SELECT 1 FROM jobs WHERE etapa IN ({','.join('?' * len(PESADAS))}) AND id<>? AND estado='rodando' "
        "AND aluguel_ate>=? AND COALESCE(dono,'')<>? LIMIT 1", (*PESADAS, job["id"], t, DONO_ESPERANDO)).fetchone()
    if outro is None:
        return False
    cur = con.execute("UPDATE jobs SET dono=?, aluguel_ate=?, tentativas=MAX(0, tentativas-1), erro=?, atualizado=? "
                      "WHERE id=? AND estado='rodando' AND (? IS NULL OR dono=?)",
                      (DONO_ESPERANDO, t + ESPERA_DISCO_S, str(e)[-4000:], t, job["id"], job.get("dono"), job.get("dono")))
    if cur.rowcount == 0:
        return False                        # cancelado no meio: segue o caminho de sempre (falhar respeita o cancelado)
    et, alvo = job["etapa"], (None if job.get("alvo") == "-" else job.get("alvo"))
    base = passos.frase_erro(et, n=nums.get("n"), versao=nums.get("versao"), definitivo=True)
    frase = f"{base[:-1]}: esperando espaço: outro filme está montando. Tento de novo sozinho em {max(1, round(ESPERA_DISCO_S / 60))} min."
    passos.fechar_raiz("erro", frase)
    banco.emitir(con, job["projeto"], "etapa_erro", etapa=et, alvo=alvo, mensagem=frase,
                 dados={"detalhe": str(e)[:300], "vai_tentar": True, "esperando_espaco": True})
    return True


def _rodar_fundo(con, cfg, arm, job) -> bool:
    """Etapa de fundo: roda, conclui e pronto. Exceção (não deveria: a etapa trata a rede) volta à fila como as outras; na
    última tentativa pipeline.falha_definitiva só avisa (o projeto não vai a "erro")."""
    try:
        with _Batimento(cfg, job["id"], dono=job.get("dono")):
            saida = obter(job["etapa"])(Contexto(con=con, cfg=cfg, job=job, armazenamento=arm)) or {}
        _sair_de_transacao(con)
        _transacao(con, lambda: banco.concluir(con, job["id"], saida))
    except Exception as e:  # noqa: BLE001
        _sair_de_transacao(con)

        def registrar():
            from motor.backup import sem_segredo
            if banco.falhar(con, job["id"], sem_segredo(traceback.format_exc())) == "falhou":
                pipeline.falha_definitiva(con, job, f"{type(e).__name__}: {str(e)[:200]}")
        _transacao(con, registrar)
    return True


def _sair_de_transacao(con) -> None:
    """Uma etapa que quebrou no meio de uma transação própria não pode deixar a conexão presa nela."""
    if con.in_transaction:
        try:
            con.execute("ROLLBACK")
        except Exception:  # noqa: BLE001
            pass


def _filho() -> int:
    """O processo de UM job (isolado.py): lê a linha pega pelo pai na entrada padrão, roda e sai."""
    import json
    import sys
    job = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    isolado.preparar_filho(job["etapa"])
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    carregar_todas()
    executar(con, cfg, armazenamento_de(cfg), job)
    from motor import avisos_push
    if job["etapa"] == "direcao":
        from motor.etapas import direcao
        direcao.esperar_abandonados()
    avisos_push.esvaziar()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)          # thread presa numa biblioteca não segura a saída: o job já está fechado no banco


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", action="store_true", help="processo filho de um job só (uso do próprio worker)")
    ap.add_argument("--ate-ocioso", action="store_true")
    ap.add_argument("--etapas", default="")
    ap.add_argument("--sem", default="")
    ap.add_argument("--espera", type=float, default=1.0)
    a = ap.parse_args(argv)
    if a.job:
        return _filho()
    cfg = config.carregar()
    if cfg.nice:
        try:
            os.nice(cfg.nice)
        except OSError:
            pass
    con = banco.conectar(cfg.banco)
    arm = armazenamento_de(cfg)
    carregar_todas()
    try:
        n = pipeline.reconciliar(con)
        if n:
            print(f"[worker] reconciliou {n} projeto(s) parado(s) depois de reinício", flush=True)
    except Exception:  # noqa: BLE001 - reconciliar é ajuda, nunca impede o worker de subir
        traceback.print_exc()
    try:
        n = passos.fechar_abertos(con)           # passo que ficou aberto num worker morto não pulsa para sempre (A2.6)
        if n:
            print(f"[worker] fechou {n} passo(s) da mesa interrompido(s) pelo reinício", flush=True)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    dono = f"{socket.gethostname()}:{os.getpid()}"
    etapas = [e for e in a.etapas.split(",") if e] or None
    sem = [e for e in a.sem.split(",") if e] or None
    if not a.ate_ocioso:
        threading.Thread(target=_aquecer_efeitos, args=(cfg,), daemon=True, name="efeitos").start()
    while True:
        if not a.ate_ocioso:
            _talvez_periodicas(con)
        if not rodar_um(con, cfg, arm, dono, etapas, sem):
            if a.ate_ocioso:
                return 0
            try:
                soltar_cache.talvez(con, cfg)    # 29/12: parado, não paga memória de vídeo que já foi feito
            except Exception:  # noqa: BLE001 - economia nunca derruba o worker
                traceback.print_exc()
            try:
                faxina.talvez(con, cfg)          # 29/12: só com EDITOR_FAXINA ligada
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            try:
                vigia.talvez(con, cfg)           # 29/12: avisa o dono antes de o disco acabar ou a memória parada virar fatura
            except Exception:  # noqa: BLE001 - alarme nunca derruba o worker
                traceback.print_exc()
            time.sleep(a.espera)


if __name__ == "__main__":
    raise SystemExit(main())
