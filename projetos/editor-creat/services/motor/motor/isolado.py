"""Um processo por job, com vigia (21/12, provas 16 e 19 e o Super Kal do dia).

O defeito de fundo: o contêiner aceita no máximo 1000 tarefas (processos + threads). O worker era um processo eterno: cada
job deixava nele os pools de threads do que usou (Whisper, onnxruntime, OpenBLAS, OpenCV) e cada ffmpeg abria uma thread por
núcleo do HOST. No teto, um pthread_create recusado deixa a biblioteca esperando uma thread que não existe: o job parava
para sempre com o aluguel em dia (a limpeza de voz da v49 e da v60, a transcrição do vídeo 6 do Super Kal) e a tentativa
seguinte herdava o processo doente e parava no mesmo ponto.

Três garantias, para QUALQUER etapa e biblioteca:
1. cada job roda num processo filho próprio, que sai no fim e devolve tudo (threads, memória, trava presa);
2. o pai vigia a árvore do filho: sem gasto de CPU nem evento novo por PARADO_S, mata a árvore inteira e o job volta à fila na
   hora, num processo limpo (conta como tentativa); filho morto por sinal (falta de memória) também volta na hora;
3. a fila só entrega um job se a reserva de tarefas dele cabe com as dos que já rodam (banco.pegar, RESERVA_TAREFAS), e o filho
   só enxerga os núcleos que pode usar (afinidade): o "uma thread por núcleo" do ffmpeg, x264 e OpenCV fica do tamanho certo.

Liga com EDITOR_JOB_ISOLADO=1 (deploy/iniciar.sh). Sem ela, o worker roda o job no próprio processo (testes, ferramentas)."""
from __future__ import annotations

import json
import os
import pathlib
import signal
import sqlite3
import subprocess
import sys
import time
import uuid

from motor import banco

_TIQUES = os.sysconf("SC_CLK_TCK")

PASSO_S = float(os.environ.get("EDITOR_VIGIA_PASSO_S") or 5.0)
# quanto tempo sem CPU e sem evento é travamento. As etapas que esperam resposta de IA pela rede têm folga maior.
# Tem de passar do pior prazo somado das chamadas de cada etapa (a visão do Gemini pendurada: 600 s no vídeo + 600 s nos quadros),
# senão o vigia matava a etapa logo antes da queda segura dela.
PARADO_S = {"ingest": 420.0, "analise": 1500.0, "montagem": 600.0, "master": 420.0, "portao": 600.0, "qa": 1500.0}
PARADO_PADRAO_S = 2400.0
CPU_VIVO = 0.01                     # menos de 1% de um núcleo na janela inteira é parado (batimento e espera de trava dão ~0,02%)
TETO_S = 4 * 3600.0                 # laço que gasta CPU sem nunca acabar também tem fim
NUCLEOS_LEITURA = 8                 # ingest e análise: até 6 vídeos ao mesmo tempo, cada um com no máximo 8 núcleos visíveis


def ligado() -> bool:
    return (os.environ.get("EDITOR_JOB_ISOLADO") or "0").strip() == "1"


def parado_s(etapa: str) -> float:
    v = (os.environ.get("EDITOR_VIGIA_PARADO_S") or "").strip()
    return float(v) if v else PARADO_S.get(etapa, PARADO_PADRAO_S)


def comando() -> list[str]:
    return [sys.executable, "-m", "motor.worker", "--job"]


# ------------------------------------------------------------------ a árvore do filho
def _processos() -> dict[int, tuple[int, int]]:
    """{pid: (pai, tiques de CPU, contando os filhos já encerrados)} de tudo o que se vê no /proc."""
    out = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            txt = pathlib.Path(f"/proc/{d}/stat").read_text()
        except OSError:
            continue
        c = txt[txt.rindex(")") + 2:].split()
        out[int(d)] = (int(c[1]), sum(int(x) for x in c[11:15]))
    return out


def arvore(pid: int, procs: dict | None = None) -> list[int]:
    procs = _processos() if procs is None else procs
    filhos: dict[int, list[int]] = {}
    for p, (pai, _t) in procs.items():
        filhos.setdefault(pai, []).append(p)
    out, fila = [], [pid]
    while fila:
        p = fila.pop()
        if p in procs:
            out.append(p)
        fila += filhos.get(p, [])
    return out


def _nasceu(pid: int) -> str | None:
    """Hora de nascimento do processo (tiques desde o boot): o mesmo pid com outra hora é outro processo."""
    try:
        return pathlib.Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def _com_marca(marca: str) -> list[int]:
    """Processos que herdaram o ambiente deste job (EDITOR_JOB_MARCA), mesmo órfãos ou em outra sessão."""
    alvo, out = f"EDITOR_JOB_MARCA={marca}".encode(), []
    for d in os.listdir("/proc"):
        if d.isdigit() and int(d) != os.getpid():
            try:
                if alvo in pathlib.Path(f"/proc/{d}/environ").read_bytes().split(b"\0"):
                    out.append(int(d))
            except OSError:
                continue
    return out


def varrer(marca: str, vistos: dict[int, str | None]) -> int:
    """Encerra o que sobrou de um job que acabou: os que levam a marca no ambiente e os vistos na árvore (o ouvido fino abre
    com ambiente próprio). Sem isto, a tentativa seguinte começava com o navegador ou o Whisper da anterior ainda vivos."""
    n = 0
    for p in {*_com_marca(marca), *(p for p, t in vistos.items() if t and _nasceu(p) == t)}:
        try:
            os.kill(p, signal.SIGKILL)
            n += 1
        except (ProcessLookupError, PermissionError):
            pass
    return n


def matar(proc) -> None:
    """A árvore inteira, também o que abriu sessão própria (ouvido fino, navegador). Duas passadas: filho nascido no meio."""
    for _ in range(2):
        for p in arvore(proc.pid):
            try:
                os.kill(p, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        time.sleep(0.05)
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass


class Parado:
    """Função pura do tempo: (agora, CPU acumulada, marca do último evento) -> há quantos segundos não há sinal de trabalho."""

    def __init__(self, agora: float, cpu: float, marca):
        self.t, self.cpu, self.marca = agora, cpu, marca

    def ver(self, agora: float, cpu: float, marca, janela: float) -> float:
        # a CPU de um neto morto e não recolhido pode sair da conta (cpu cai): qualquer mudança grande é vida
        if marca != self.marca or abs(cpu - self.cpu) > CPU_VIVO * janela:
            self.t, self.cpu, self.marca = agora, cpu, marca
        return agora - self.t


# ------------------------------------------------------------------ do lado do pai
def _marca_eventos(con, job: dict):
    # versão interna sai com alvo nulo na mesa (banco.emitir): conta também, senão o progresso dela não era sinal de vida
    alvo = None if job.get("alvo") == "-" else job.get("alvo")
    r = con.execute("SELECT MAX(id) m FROM eventos WHERE projeto=? AND etapa=? AND (alvo IS ? OR alvo IS NULL)", (job["projeto"], job["etapa"], alvo)).fetchone()
    return r["m"] if r else None


def _ultimo(con, job: dict, antes):
    try:
        return _marca_eventos(con, job)
    except sqlite3.OperationalError:                       # banco ocupado: vale o que se sabia
        return antes


def _segurar_aluguel(con, job: dict) -> None:
    """Quem sabe se o processo existe é o pai: o aluguel vale enquanto ele existir, mesmo com o filho travado por inteiro."""
    try:
        banco.renovar(con, job["id"], dono=job.get("dono"))
    except sqlite3.OperationalError:
        pass


def rodar(con, job: dict, *, cmd: list[str] | None = None, janela: float | None = None) -> str | None:
    """Roda o job num filho e espera. None = o filho encerrou por conta própria; senão, o motivo da morte."""
    janela = janela or parado_s(job["etapa"])
    marca = uuid.uuid4().hex
    vistos: dict[int, str | None] = {}
    proc = subprocess.Popen(cmd or comando(), stdin=subprocess.PIPE, start_new_session=True,
                            cwd=str(pathlib.Path(__file__).resolve().parents[1]), env={**os.environ, "EDITOR_JOB_MARCA": marca})
    try:
        try:
            proc.stdin.write(json.dumps(job, ensure_ascii=False).encode("utf-8"))
            proc.stdin.close()
        except BrokenPipeError:
            pass
        t0 = time.monotonic()
        vig = Parado(t0, 0.0, _ultimo(con, job, None))
        while True:
            try:
                cod = proc.wait(timeout=PASSO_S)
                break
            except subprocess.TimeoutExpired:
                pass
            agora = time.monotonic()
            procs = _processos()
            for p in arvore(proc.pid, procs):
                if p not in vistos:
                    vistos[p] = _nasceu(p)
            _segurar_aluguel(con, job)
            quieto = vig.ver(agora, sum(procs[p][1] for p in arvore(proc.pid, procs)) / _TIQUES, _ultimo(con, job, vig.marca), janela)
            if quieto >= janela or agora - t0 >= TETO_S:
                motivo = (f"parado há {quieto:.0f} s sem trabalhar" if quieto >= janela else f"passou de {TETO_S / 3600:.0f} h")
                print(f"[vigia] {job['etapa']} {job['projeto']} {job.get('alvo')}: {motivo}; encerrado (timeout)", flush=True)
                matar(proc)
                return f"{motivo}: processo encerrado pelo vigia (timed out)"
        if cod == 0:
            return None
        print(f"[vigia] {job['etapa']} {job['projeto']} {job.get('alvo')}: o processo saiu com {cod}", flush=True)
        if cod == -signal.SIGKILL:
            return "o processo foi morto pelo sistema (out of memory)"
        return f"o processo saiu com código {cod}"
    finally:
        if proc.poll() is None:
            matar(proc)
        varrer(marca, vistos)                              # o que o job deixou aberto para trás sai com ele


# ------------------------------------------------------------------ do lado do filho
def threads_da_leitura(pedido: int, nucleos: int, workers: int) -> int:
    """Threads de cada leitura quando todos os workers leem juntos. Medido em 21/12 (Whisper small, 3 processos em 4 núcleos):
    4 threads cada, 8,3 s; 1 cada, 5,2 s. Mais threads que núcleos só faz umas esperarem pelas outras (no Super Kal, 124 s de
    áudio levaram 330 s com 6 leituras de 8 threads em 24 núcleos)."""
    return max(1, min(pedido, max(2, nucleos // max(1, workers))))


def preparar_filho(etapa: str) -> None:
    """Morre junto com o pai e só enxerga os núcleos que vai usar. Nada aqui impede o job de rodar."""
    try:
        import ctypes
        ctypes.CDLL(None).prctl(1, signal.SIGKILL)         # PR_SET_PDEATHSIG
    except Exception:  # noqa: BLE001
        pass
    if (os.environ.get("EDITOR_AFINIDADE") or "1").strip() == "0":
        return
    try:
        import random

        from motor.etapas.montagem.comum import nucleos
        n = nucleos()
        if etapa in ("ingest", "analise"):
            os.environ["EDITOR_THREADS"] = os.environ["MKL_NUM_THREADS"] = str(threads_da_leitura(int(os.environ.get("EDITOR_THREADS") or 2), n,
                                                                  int(os.environ.get("EDITOR_WORKERS") or 2)))
            n = min(n, NUCLEOS_LEITURA)
        tem = sorted(os.sched_getaffinity(0))
        if n < len(tem):
            os.sched_setaffinity(0, set(random.sample(tem, n)))
    except Exception:  # noqa: BLE001 - sem permissão: segue como antes, com a reserva da fila
        pass
