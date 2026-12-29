"""Peças comuns da montagem (frente C): ffmpeg/ffprobe, fontes do EDL, interpolação de quadros-chave, hash e gravação atômica.

Tudo aqui é sem estado e sem caminho fixo: os caminhos vêm do EDL (chave no armazenamento ou caminho absoluto) e da Config.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import pathlib
import subprocess
import time
from dataclasses import dataclass

W_PADRAO, H_PADRAO, FPS_PADRAO = 1080, 1920, 30
SR = 48000

# Áudio do filme (AAC 256 kb/s, 48 kHz). Um lugar só: a composição codifica com isto e a mixagem mede o pico DEPOIS deste mesmo
# codec (mix.limitar_no_codec). `-aac_pns 0` (01/12, Bastidor 27-11 V168/V172 +0,70 dBTP com o mix em -1,8): a substituição
# perceptual de ruído do AAC do ffmpeg troca a banda aguda ruidosa (embaralha, risco, chimbal) por ruído sintético de fase
# aleatória e o pico real sobe até +7 dB depois do limitador. Em 256 kb/s ela não economiza nada audível.
CODEC_AUDIO = ["-c:a", "aac", "-b:a", "256k", "-ar", str(SR), "-aac_pns", "0"]


def nice_prefixo(cfg=None) -> list[str]:
    n = getattr(cfg, "nice", 5) if cfg is not None else 5
    return ["nice", "-n", str(n)] if n else []


def threads(cfg=None) -> str:
    return str(getattr(cfg, "threads", 2) if cfg is not None else 2)


def filter_threads() -> str:
    """-filter_threads dos leitores e encoders de vídeo. 27/11: sem ele cada filtro (crop/scale do 4K) abre uma thread por
    núcleo VISÍVEL; se o contêiner mostra os núcleos do host, isso estoura o teto de 1000 processos/threads (EAGAIN). Nunca
    menos de 2: com 1 o leitor 4K ficou 70 a 85% mais lento (medição da contraprova)."""
    try:
        n = int(os.environ.get("EDITOR_FFMPEG_FILTER_THREADS") or 2)
    except ValueError:
        n = 2
    return str(max(2, n))


def ffmpeg(args: list[str], cfg=None, **kw) -> subprocess.CompletedProcess:
    cmd = nice_prefixo(cfg) + ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-y", *args]
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg falhou ({r.returncode}): {' '.join(args[:12])} …\n{r.stderr[-1500:]}")
    return r


def hash_obj(*obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


def sha256_arquivo(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def gravar_json(p: pathlib.Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


# ---------------------------------------------------------------- mídia
@dataclass(frozen=True)
class Meta:
    w: int              # largura EXIBIDA (já com rotação)
    h: int
    fps: float
    start: float
    nb: int
    dur: float
    rotacao: int
    faixa: str          # 'pc' (cheia, iPhone yuvj420p) ou 'tv'
    tem_video: bool
    tem_audio: bool


_META: dict = {}


def montagem_de_hoje(edl: dict | None) -> bool:
    """23/12 (noite): o jeito de montar desta entrega (transição, mix, efeito do que se vê) só vale para o EDL encaixado com ela. `cena_hoje` já existia
    desde a manhã: o filme feito com aquela marca monta de novo igual."""
    return bool(((edl or {}).get("origem") or {}).get("montagem_hoje"))


def meta(arq: pathlib.Path | str) -> Meta:
    arq = str(arq)
    st = os.stat(arq)
    k = (arq, st.st_size, st.st_mtime)
    if k in _META:
        return _META[k]
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_type,width,height,r_frame_rate,avg_frame_rate,start_time,nb_frames,pix_fmt,color_range:stream_side_data=rotation:format=duration",
                        "-of", "json", arq], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffprobe não leu {arq}: {r.stderr[-300:]}")
    j = json.loads(r.stdout)
    sts = j.get("streams", [])
    v = next((s for s in sts if s.get("codec_type") == "video"), None)
    a = next((s for s in sts if s.get("codec_type") == "audio"), None)
    dur = float(j.get("format", {}).get("duration", 0) or 0)
    if v is None:
        m = Meta(0, 0, 0.0, 0.0, 0, dur, 0, "tv", False, a is not None)
    else:
        rot = 0
        for sd in v.get("side_data_list", []) or []:
            if "rotation" in sd:
                rot = int(round(float(sd["rotation"])))
        num, den = (v.get("r_frame_rate") or "30/1").split("/")
        fps = float(num) / float(den or 1)
        w, h = int(v.get("width", 0)), int(v.get("height", 0))
        if abs(rot) % 180 == 90:
            w, h = h, w
        faixa = "pc" if (v.get("color_range") == "pc" or str(v.get("pix_fmt", "")).startswith("yuvj")) else "tv"
        nb = int(v.get("nb_frames", 0) or 0) or int(round(dur * fps))
        m = Meta(w, h, fps, float(v.get("start_time", 0) or 0), nb, dur, rot, faixa, True, a is not None)
    _META[k] = m
    return m


def _sem_recurso(stderr: bytes) -> bool:
    """O sistema negou thread/processo por um instante (teto de processos do contêiner): vale tentar de novo."""
    t = (stderr or b"").lower()
    return b"resource temporarily unavailable" in t or b"cannot allocate memory" in t


def ler_audio(arq: pathlib.Path | str, s0: float = 0.0, dur: float | None = None, *, sr: int = SR, canais: int = 1, cfg=None):
    """Decodifica um trecho de áudio para float32 (n,) ou (n, canais). Trecho fora do arquivo vira silêncio."""
    import numpy as np
    pre = max(0.0, -s0)
    s0 = max(0.0, s0)
    args = ["-ss", f"{s0:.4f}"] + (["-t", f"{max(0.01, dur - pre):.4f}"] if dur is not None else []) + ["-i", str(arq), "-vn",
            "-f", "f32le", "-ac", str(canais), "-ar", str(sr), "-"]
    # 27/11 (V4 dos Bastidores): o contêiner tem teto de 1000 processos/threads; com overlay (Chromium) e planos rodando
    # juntos, o ffmpeg com threads por núcleo recebia EAGAIN ("Resource temporarily unavailable"). Áudio não precisa de
    # mais de uma thread; e a falta momentânea de thread tenta de novo em vez de derrubar a montagem.
    cmd = nice_prefixo(cfg) + ["ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-filter_threads", "1", *args]
    for tentativa in range(4):
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode == 0 or not _sem_recurso(r.stderr) or tentativa == 3:
            break
        time.sleep(0.5 * (2 ** tentativa))
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg não leu o áudio de {arq}: {r.stderr[-400:]!r}")
    x = np.frombuffer(r.stdout, dtype=np.float32).copy()
    if canais > 1:
        x = x[: len(x) // canais * canais].reshape(-1, canais)
    if pre > 0:
        x = np.concatenate([np.zeros((int(round(pre * sr)),) + x.shape[1:], np.float32), x])
    if dur is not None:
        n = int(round(dur * sr))
        if len(x) < n:
            x = np.concatenate([x, np.zeros((n - len(x),) + x.shape[1:], np.float32)])
        x = x[:n]
    return x


# ---------------------------------------------------------------- recursos do contêiner (cgroup)
# 27/11 (velocidade A0/A1): os.cpu_count() mostra os núcleos do HOST num contêiner; a cota real está no cpu.max do cgroup.
# E o motivo de uma queda (OOM, teto de pids) era inferido pelo texto do erro; agora a montagem grava o fato.
CGROUP = "/sys/fs/cgroup"
PROC_CGROUP = "/proc/self/cgroup"


def _ler_txt(p: pathlib.Path) -> str | None:
    try:
        return p.read_text().strip()
    except (OSError, ValueError):
        return None


def _inteiro(s: str | None) -> int | None:
    try:
        return int(str(s).split()[0])
    except (TypeError, ValueError, IndexError):
        return None


def _chave(texto: str | None, nome: str) -> int | None:
    """Valor de 'nome N' num arquivo de pares (memory.stat, memory.events, memory.oom_control)."""
    for linha in (texto or "").splitlines():
        k, _, v = linha.partition(" ")
        if k == nome:
            return _inteiro(v)
    return None


def _caminhos(proc: str) -> dict:
    """{controlador: caminho} de /proc/self/cgroup; '' é a linha do cgroup v2 ('0::/caminho')."""
    out: dict = {}
    for linha in (_ler_txt(pathlib.Path(proc)) or "").splitlines():
        partes = linha.split(":", 2)
        if len(partes) == 3:
            for c in (partes[1].split(",") if partes[1] else [""]):
                out[c] = partes[2]
    return out


def _pasta(raiz: pathlib.Path, ctrl: str, rel: str | None, arquivo: str) -> pathlib.Path | None:
    base = raiz / ctrl if ctrl else raiz
    for d in ([base / rel.lstrip("/")] if rel and rel.strip("/") else []) + [base]:
        if (d / arquivo).exists():
            return d
    return None


def ler_cgroup(raiz: str | pathlib.Path = CGROUP, proc: str = PROC_CGROUP) -> dict | None:
    """Foto barata do cgroup (v2; sem ele, v1; sem nenhum, None): memória anônima (atual − inactive_file, o page cache não
    conta), teto de memória, oom_kill acumulado, pids atuais/teto/pico e a cota de CPU em núcleos."""
    raiz = pathlib.Path(raiz)
    cam = _caminhos(proc)
    f: dict = {}
    if (raiz / "cgroup.controllers").exists():
        d = _pasta(raiz, "", cam.get(""), "memory.current") or _pasta(raiz, "", cam.get(""), "pids.current") or raiz
        f["cgroup"] = "v2"
        atual = _inteiro(_ler_txt(d / "memory.current"))
        st2 = _ler_txt(d / "memory.stat")
        inativo = _chave(st2, "inactive_file")
        cache_total = _chave(st2, "file")
        f["mem_max"] = _inteiro(_ler_txt(d / "memory.max"))
        f["oom_kill"] = _chave(_ler_txt(d / "memory.events"), "oom_kill")
        f["pids"] = _inteiro(_ler_txt(d / "pids.current"))
        f["pids_max"] = _inteiro(_ler_txt(d / "pids.max"))
        f["pids_peak"] = _inteiro(_ler_txt(d / "pids.peak"))
        cpu = (_ler_txt(d / "cpu.max") or _ler_txt(raiz / "cpu.max") or "").split()
        quota, periodo = (_inteiro(cpu[0]) if cpu else None), (_inteiro(cpu[1]) if len(cpu) > 1 else None)
    else:
        dm = _pasta(raiz, "memory", cam.get("memory"), "memory.usage_in_bytes")
        dp = _pasta(raiz, "pids", cam.get("pids"), "pids.current")
        dc = (_pasta(raiz, "cpu", cam.get("cpu") or cam.get("cpu,cpuacct"), "cpu.cfs_quota_us")
              or _pasta(raiz, "cpu,cpuacct", cam.get("cpu,cpuacct") or cam.get("cpu"), "cpu.cfs_quota_us"))
        if dm is None and dp is None and dc is None:
            return None
        f["cgroup"] = "v1"
        atual = _inteiro(_ler_txt(dm / "memory.usage_in_bytes")) if dm else None
        st = _ler_txt(dm / "memory.stat") if dm else None
        inativo = _chave(st, "total_inactive_file")
        inativo = inativo if inativo is not None else _chave(st, "inactive_file")
        cache_total = _chave(st, "total_cache")
        cache_total = cache_total if cache_total is not None else _chave(st, "cache")
        lim = _inteiro(_ler_txt(dm / "memory.limit_in_bytes")) if dm else None
        f["mem_max"] = lim if lim is not None and lim < 1 << 60 else None          # sem teto, o v1 mostra ~2^63
        f["oom_kill"] = _chave(_ler_txt(dm / "memory.oom_control"), "oom_kill") if dm else None
        f["pids"] = _inteiro(_ler_txt(dp / "pids.current")) if dp else None
        f["pids_max"] = _inteiro(_ler_txt(dp / "pids.max")) if dp else None
        f["pids_peak"] = _inteiro(_ler_txt(dp / "pids.peak")) if dp else None
        quota = _inteiro(_ler_txt(dc / "cpu.cfs_quota_us")) if dc else None
        periodo = _inteiro(_ler_txt(dc / "cpu.cfs_period_us")) if dc else None
    f["mem_anon"] = max(0, atual - (inativo or 0)) if atual is not None else None
    # 02/12: sem NENHUM page cache (ativo ou não): o arquivo de vídeo lido várias vezes vira active_file e o mem_anon acima o
    # conta. Para decidir quantos processos ainda cabem (comp.decidir_partes), vale esta (o kernel devolve o cache antes do OOM).
    f["mem_sem_cache"] = max(0, atual - cache_total) if (atual is not None and cache_total is not None) else f["mem_anon"]
    f["mem_cache"] = cache_total                                  # 29/12: o cache de arquivo que o Railway também cobra
    f["cpu_cota"] = round(quota / periodo, 3) if quota and quota > 0 and periodo else None   # 'max' ou -1 = sem cota
    return f if any(v is not None for k, v in f.items() if k != "cgroup") else None


def nucleos(raiz: str | pathlib.Path = CGROUP, proc: str = PROC_CGROUP) -> int:
    """Núcleos que o processo pode usar de verdade: o menor entre os visíveis, a afinidade e a cota do cpu.max (arredondada
    para baixo, no mínimo 1). Serve para dimensionar planos em paralelo e as threads do ouvido fino."""
    n = os.cpu_count() or 1
    try:
        n = min(n, len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        pass
    try:
        cota = (ler_cgroup(raiz, proc) or {}).get("cpu_cota")
    except Exception:  # noqa: BLE001 - leitura do cgroup nunca derruba quem só quer um número
        cota = None
    if cota:
        n = min(n, max(1, int(cota)))
    return max(1, n)


class Vigia:
    """Amostra o cgroup numa thread (a cada `intervalo` s) enquanto a montagem roda: pico de memória anônima e de pids e o
    delta de oom_kill. Sem cgroup legível, relatorio() devolve None e nada mais acontece. Nunca derruba a montagem."""

    def __init__(self, intervalo: float = 0.5, raiz: str | pathlib.Path = CGROUP, proc: str = PROC_CGROUP):
        import threading
        self.intervalo, self.raiz, self.proc = intervalo, raiz, proc
        self.ini: dict | None = None
        self.fim: dict | None = None
        self.mem_pico = self.pids_pico = None
        self.amostras = 0
        self._parar = threading.Event()
        self._t = threading.Thread(target=self._laco, name="vigia-cgroup", daemon=True)

    def _foto(self) -> dict | None:
        try:
            return ler_cgroup(self.raiz, self.proc)
        except Exception:  # noqa: BLE001
            return None

    def _amostrar(self) -> dict | None:
        f = self._foto()
        if f:
            self.amostras += 1
            for campo, attr in (("mem_anon", "mem_pico"), ("pids", "pids_pico")):
                v = f.get(campo)
                if v is not None and (getattr(self, attr) is None or v > getattr(self, attr)):
                    setattr(self, attr, v)
        return f

    def _laco(self) -> None:
        while not self._parar.wait(self.intervalo):
            self._amostrar()

    def __enter__(self):
        self.ini = self._amostrar()
        if self.ini:
            self._t.start()
        return self

    def parar(self) -> None:
        """Para a amostragem e tira a foto final (só na primeira chamada)."""
        if self._parar.is_set():
            return
        self._parar.set()
        if self._t.is_alive():
            self._t.join(timeout=2)
        self.fim = self._amostrar() if self.ini else None

    def __exit__(self, *exc):
        self.parar()
        return False

    def relatorio(self) -> dict | None:
        if not self.ini:
            return None
        fim = self.fim or self.ini
        a, b = self.ini.get("oom_kill"), fim.get("oom_kill")
        mb = lambda v: round(v / 1e6) if v is not None else None   # noqa: E731
        return {"cgroup": self.ini.get("cgroup"), "oom_kill": (b - a) if a is not None and b is not None else None,
                "mem_anon_pico_mb": mb(self.mem_pico), "mem_max_mb": mb(fim.get("mem_max")),
                "pids_pico": self.pids_pico, "pids_max": fim.get("pids_max"),
                "pids_peak_cgroup": fim.get("pids_peak"),        # pico da vida do cgroup (não só desta montagem)
                "cpu_cota": fim.get("cpu_cota"), "amostras": self.amostras}


# ---------------------------------------------------------------- fontes do EDL
class Fontes:
    """Resolve o id de fonte do EDL para arquivo local. chave absoluta (fixture) ou chave do armazenamento."""

    def __init__(self, edl: dict, armazenamento=None, dados: pathlib.Path | None = None):
        self.f = edl.get("fontes", {})
        self.arm = armazenamento
        self.dados = pathlib.Path(dados) if dados else None

    def _local(self, chave: str) -> pathlib.Path:
        if chave.startswith("/"):
            return pathlib.Path(chave)
        if self.arm is not None:
            if chave.startswith("biblioteca/trilhas/bm-"):      # 22/12: música do banco que saiu do servidor por espaço volta aqui
                from motor import acervo_musicas
                acervo_musicas.de_volta(chave, self.arm)
            return pathlib.Path(self.arm.caminho_local(chave))
        if self.dados is not None:
            return self.dados / "armazenamento" / chave
        raise FileNotFoundError(f"sem armazenamento para resolver {chave}")

    def video(self, fid: str) -> pathlib.Path:
        if fid not in self.f:
            raise KeyError(f"fonte '{fid}' não está em edl.fontes")
        p = self._local(self.f[fid]["chave"])
        if not p.exists():
            raise FileNotFoundError(f"fonte '{fid}' não encontrada: {p}")
        return p

    def audio(self, fid: str) -> pathlib.Path:
        a = self.f.get(fid, {}).get("audio")
        if a:
            p = self._local(a)
            if p.exists():
                return p
        return self.video(fid)

    def offset(self, fid: str) -> float:
        return float(self.f.get(fid, {}).get("offset", 0) or 0)

    def giro(self, fid: str) -> int:
        """Giro EXTRA do conteúdo, em graus no sentido horário (0, 90, 180, 270), para arquivo gravado com a imagem de lado dentro
        do quadro (29/11, Bastidor: a007, as duas pessoas deitadas mesmo com a rotação do arquivo já aplicada). 0 = não gira."""
        try:
            g = int(self.f.get(fid, {}).get("rotacao", 0) or 0) % 360
        except (TypeError, ValueError):
            return 0
        return g if g in (90, 180, 270) else 0

    def assinatura(self, fid: str) -> list:
        p = self.video(fid)
        st = p.stat()
        return [str(p), st.st_size, int(st.st_mtime)]

    def arquivo_qualquer(self, chave: str) -> pathlib.Path:
        return self._local(chave)


# ---------------------------------------------------------------- tempo
def interp_kf(kf: list, u: float) -> list[float]:
    """kf: [[u, v1, v2, ...], ...] -> valores com smoothstep entre chaves (V1 shot.interp)."""
    if not kf:
        return []
    if u <= kf[0][0]:
        return list(kf[0][1:])
    for a, b in zip(kf, kf[1:]):
        if u <= b[0]:
            x = (u - a[0]) / max(1e-9, b[0] - a[0])
            x = x * x * (3 - 2 * x)
            return [p + (q - p) * x for p, q in zip(a[1:], b[1:])]
    return list(kf[-1][1:])


def quadro(t: float, fps: float) -> int:
    return int(round(t * fps + 1e-9))


def db(x: float) -> float:
    return 20 * math.log10(max(1e-12, x))


def de_db(d: float) -> float:
    return 10 ** (d / 20)
