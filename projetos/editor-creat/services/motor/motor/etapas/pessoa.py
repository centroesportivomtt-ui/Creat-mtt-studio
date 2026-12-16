"""PESSOA: máscara de quem aparece no plano, quadro a quadro, para o texto ATRÁS da pessoa e o fundo desfocado (item 2 do mapa).

Modelo: Robust Video Matting, MobileNetV3 (ONNX fp32, 15 MB), escolhido em 20/11/2026 (pesquisa do Radar, medida nesta CPU):
- é TEMPORAL (estados r1..r4 passam de um quadro para o outro): a borda não treme, que é o defeito que entrega o truque;
- ~11 ms por quadro em 640x360 na CPU (MODNet, a reserva sem GPL, dava 80-140 ms e é quadro a quadro);
- alpha de verdade (cabelo com meio-tom), não máscara binária.
Licença: GPL-3.0 (código e pesos no repositório oficial). Usado SÓ no servidor, baixado na primeira vez de github.com e
conferido pelo sha256; não é distribuído a cliente nenhum. Se um dia o editor for entregue como programa a terceiros, trocar
pelo MODNet (Apache-2.0) ou rever a licença. Registro em docs/stack-ferramentas-2026.md.

Sem o modelo (sem rede, sha256 diferente, EDITOR_MODELOS_BAIXAR=0), `disponivel` é False e a composição entrega o filme como
antes: camada de trás por cima e fundo sem desfoque. Nunca some texto por falta de máscara.

16/12 (onda 6, frente visão), o download do RVM. O garimpo de 16/12 achou a pasta `dados/modelos` VAZIA e concluiu "o RVM não está
no disco do servidor". A pasta vazia era a desta máquina de desenvolvimento (a bateria roda com EDITOR_MODELOS_BAIXAR=0 e ninguém
roda `python -m motor.modelos` aqui); a saúde do ar (/api/saude, versão 4993fc2) diz `modelos.pessoa: true`. Mesmo assim o
download tinha quatro buracos reais, consertados aqui:
1. uma tentativa por PROCESSO, para sempre: uma queda de rede no boot deixava cada worker sem máscara até o próximo deploy.
   Agora tenta de novo a cada 10 min (como a limpeza de voz, dfn3) e, dentro da tentativa, repete 1 vez falha de REDE (sha256
   errado não repete: é determinístico);
2. arquivo no disco nunca era conferido: um arquivo truncado ou trocado ficava lá para sempre e o onnxruntime só falhava ao
   carregar. Agora o tamanho e o sha256 são conferidos uma vez por processo; arquivo ruim vai para `.ruim` e baixa de novo;
3. EDITOR_PESSOA apontando para um arquivo que não existe desligava a máscara em silêncio. Agora avisa e cai no caminho padrão;
4. o tamanho anunciado (Content-Length) diferente do esperado só era percebido depois de baixar tudo.
URL: github.com/PeterL1n/RobustVideoMatting, release v1.0.0 (redireciona para release-assets.githubusercontent.com).
Licença: GPL-3.0 (só no servidor). Conferido em 16/12 nesta máquina: 14.975.696 bytes, sha256 igual ao de 20/11.

16/12 (onda 6), MODO QUALIDADE do recorte: BiRefNet general-lite (MIT), só em QUADRO-CHAVE (congelamento, capa, título atrás
em quadro parado). O garimpo mediu 14 a 19 s e 6,4 GB de RAM por quadro (pelo rembg): por isso nunca em todo quadro, roda num
PROCESSO FILHO (a memória volta inteira quando ele sai), numa fila de UM por vez entre todos os workers (trava de arquivo) e só
com memória livre suficiente (senão não roda, avisa e cai no RVM). Resultado guardado em cache por quadro (remontar não recalcula).
"""
from __future__ import annotations

import hashlib
import logging
import os
import pathlib
import time
import urllib.request

import numpy as np

log = logging.getLogger(__name__)

MODELO_NOME = "rvm_mobilenetv3_fp32.onnx"
MODELO_URL = "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx"
MODELO_SHA256 = "88d4531297118f595bf2fd60f6f566aec2e559393802d1f436c380f0cbbd2828"   # conferido em 20/11/2026 (14.975.696 bytes)
MODELO_TAMANHO = 14_975_696                          # 16/12: conferido de novo (download nesta máquina, sha256 igual)
MODELO_LICENCA = "GPL-3.0 (só no servidor, nunca distribuir)"
LADO = 640                 # lado maior do quadro que entra no modelo (1080x1920 -> 360x640)
REDUCAO = 0.4              # downsample_ratio do RVM para esse tamanho (o miolo do modelo trabalha em ~144x256)

# 16/12 (onda 6): BiRefNet general-lite em ONNX, do onnx-community no Hugging Face, fixado no commit (o arquivo não muda por
# baixo). Tamanho e sha256 lidos do LFS do próprio Hugging Face em 16/12 (api/models/.../tree/main/onnx). Licença MIT
# (o modelo de origem é ZhengPeng7/BiRefNet_lite). O caminho é o que o registro de ferramentas confere.
BIREFNET_NOME = "BiRefNet-general-lite.onnx"
BIREFNET_PASTA = "birefnet"
BIREFNET_COMMIT = "de15b22ba131738a16dff04aab8bdf8dc32e3ac1"
BIREFNET_URL = f"https://huggingface.co/onnx-community/BiRefNet_lite-ONNX/resolve/{BIREFNET_COMMIT}/onnx/model.onnx"
BIREFNET_SHA256 = "5600024376f572a557870a5eb0afb1e5961636bef4e1e22132025467d0f03333"
BIREFNET_TAMANHO = 224_005_088
BIREFNET_LICENCA = "MIT"
BIREFNET_LADO = 1024                                 # entrada fixa do modelo (1024x1024)
BIREFNET_MEM_GB = 7.0                                # o garimpo mediu 6,4 GB por quadro: abaixo disto livre, não roda
BIREFNET_TIMEOUT_S = 120.0
BIREFNET_ESPERA_S = 300.0                            # quanto um pedido espera a vez na fila antes de cair no RVM
JANELA_S = 600.0                                     # sem rede: tenta baixar de novo daqui a 10 min, não a cada filme
TENTATIVAS_REDE = 2

_TENTOU = 0.0                                        # 16/12: era bool ("uma vez por processo"); agora a hora da última tentativa
_TENTOU_BIREFNET = 0.0
_CONFERIDOS: dict[str, tuple[int, int]] = {}         # arquivo -> (tamanho, mtime_ns) já conferido pelo sha256 neste processo


def _sha256(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _confere_no_disco(p: pathlib.Path, sha: str, tamanho: int) -> bool:
    """16/12: o arquivo que já está no disco é o conferido? Tamanho sempre (barato); sha256 uma vez por processo. Arquivo ruim
    vai para `<nome>.ruim` (fica para olhar, sai do caminho) e quem chamou baixa de novo."""
    try:
        st = p.stat()
    except OSError:
        return False
    marca = (st.st_size, st.st_mtime_ns)
    if _CONFERIDOS.get(str(p)) == marca:
        return True
    ok = st.st_size == tamanho and _sha256(p) == sha
    if ok:
        _CONFERIDOS[str(p)] = marca
        return True
    log.warning("modelo %s no disco não confere (tamanho %s, esperado %s): vai para .ruim e baixa de novo", p.name, st.st_size, tamanho)
    try:
        os.replace(p, p.with_name(p.name + ".ruim"))
    except OSError:
        pass
    return False


class _NaoRepete(OSError):
    """Falha que repetir não resolve (sha256 ou tamanho errado): não gasta a segunda tentativa."""


def _baixar_conferido(url: str, destino: pathlib.Path, sha: str, tamanho: int, *, timeout: float, teto: int) -> pathlib.Path:
    """16/12: baixa para um temporário, confere tamanho anunciado, teto, tamanho final e sha256, e só então põe no lugar
    (os.replace: nunca fica arquivo pela metade com o nome certo). Falha de rede repete TENTATIVAS_REDE vezes."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(f".{os.getpid()}.tmp")
    ultimo: Exception | None = None
    for n in range(TENTATIVAS_REDE):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "editor-motor/0.1"}), timeout=timeout) as r, \
                    open(tmp, "wb") as f:
                anunciado = (getattr(r, "headers", None) or {}).get("Content-Length")
                if anunciado and str(anunciado).isdigit() and int(anunciado) != tamanho:
                    raise _NaoRepete(f"tamanho anunciado {anunciado}, esperado {tamanho}")
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
                    if f.tell() > teto:
                        raise _NaoRepete("modelo maior que o esperado")
            if anunciado and str(anunciado).isdigit() and tmp.stat().st_size < int(anunciado):
                raise OSError("download cortado no meio")       # a conexão caiu: repetir resolve
            if _sha256(tmp) != sha:                         # arquivo de terceiros: só carrega o que foi conferido
                raise _NaoRepete("sha256 do modelo não confere")
            os.replace(tmp, destino)
            _CONFERIDOS[str(destino)] = (destino.stat().st_size, destino.stat().st_mtime_ns)
            return destino
        except _NaoRepete as e:
            tmp.unlink(missing_ok=True)
            raise e
        except Exception as e:  # noqa: BLE001 - rede: tenta mais uma vez
            ultimo = e
            tmp.unlink(missing_ok=True)
            if n + 1 < TENTATIVAS_REDE:
                time.sleep(float(os.environ.get("EDITOR_MODELOS_PAUSA_S", "2") or 2))
    raise OSError(str(ultimo) if ultimo else "download falhou")


def _caminho_env(var: str, padrao: pathlib.Path) -> pathlib.Path:
    """16/12: variável apontando para arquivo que não existe não desliga o modelo em silêncio: avisa e usa o caminho padrão."""
    env = os.environ.get(var, "").strip()
    if env:
        if pathlib.Path(env).is_file():
            return pathlib.Path(env)
        log.warning("%s aponta para %s, que não existe: usando %s", var, env, padrao)
    return padrao


def _modelo(cfg) -> pathlib.Path | None:
    env = os.environ.get("EDITOR_PESSOA", "").strip()
    padrao = pathlib.Path(cfg.dados) / "modelos" / MODELO_NOME
    p = _caminho_env("EDITOR_PESSOA", padrao)
    if env and p != padrao:
        return p                                          # arquivo do operador: confiança dele (como antes, sem conferir)
    if p.is_file() and _confere_no_disco(p, MODELO_SHA256, MODELO_TAMANHO):
        return p
    global _TENTOU
    if os.environ.get("EDITOR_MODELOS_BAIXAR", "1") != "1" or time.time() - float(_TENTOU or 0) < JANELA_S:
        return None                                       # sem rede: tenta de novo daqui a 10 min, não trava cada render
    _TENTOU = time.time()
    try:
        return _baixar_conferido(MODELO_URL, p, MODELO_SHA256, MODELO_TAMANHO, timeout=20, teto=40_000_000)
    except Exception as e:  # noqa: BLE001 - sem rede: segue sem máscara (o filme sai como antes)
        log.warning("modelo de pessoa indisponível (%s); nova tentativa em %d min", e, int(JANELA_S // 60))
        return None


def estado_modelos(cfg) -> dict:
    """16/12: o que a saúde e o relatório mostram, sem baixar nada: presente, de onde vem e a licença de cada modelo de recorte."""
    pasta = pathlib.Path(cfg.dados) / "modelos"
    rvm = _caminho_env("EDITOR_PESSOA", pasta / MODELO_NOME)
    bir = _caminho_birefnet(cfg)
    return {"rvm": {"presente": rvm.is_file(), "tamanho_ok": rvm.is_file() and rvm.stat().st_size == MODELO_TAMANHO,
                    "url": MODELO_URL, "licenca": MODELO_LICENCA},
            "birefnet": {"presente": bool(bir and bir.is_file()), "desligado": bir is None,
                         "tamanho_ok": bool(bir and bir.is_file() and bir.stat().st_size == BIREFNET_TAMANHO),
                         "url": BIREFNET_URL, "licenca": BIREFNET_LICENCA, "memoria_livre_gb": memoria_livre_gb(),
                         "memoria_pede_gb": _mem_pede_gb()}}


class Recortador:
    """alfa(bgr) -> máscara float32 (H, W) em 0..1 (1 = pessoa), do tamanho do quadro. `novo_plano()` zera a memória no corte."""

    def __init__(self, cfg):
        self.sessao = None
        self._estado = None
        self._dados = str(getattr(cfg, "dados", "") or "")
        self._arq_modelo = None
        m = _modelo(cfg)
        if m is None:
            return
        self._arq_modelo = str(m)
        try:
            import onnxruntime as ort
            op = ort.SessionOptions()
            op.intra_op_num_threads = int(os.environ.get("EDITOR_THREADS", "2") or 2)
            op.log_severity_level = 3
            self.sessao = ort.InferenceSession(str(m), sess_options=op, providers=["CPUExecutionProvider"])
        except Exception as e:  # noqa: BLE001
            log.warning("modelo de pessoa não carregou: %s", e)
        self.novo_plano()

    @property
    def disponivel(self) -> bool:
        return self.sessao is not None

    def __reduce__(self):
        """01/12 (composição em partes): vai para outro processo como "carregue o mesmo modelo de novo", com a memória zerada
        (a sessão do onnxruntime não se copia). O processo filho herda EDITOR_PESSOA e lê o arquivo já baixado pelo pai."""
        return (_recortador_de, (self._dados,))

    def assinatura(self) -> list | None:
        """02/12 (reuso de partes da composição): o que muda a máscara sem estar no EDL. O nome e o tamanho do arquivo do
        modelo e os parâmetros de entrada (LADO, REDUCAO). None sem modelo (a composição não usa máscara)."""
        if self.sessao is None or not self._arq_modelo:
            return None
        try:
            tam = os.stat(self._arq_modelo).st_size
        except OSError:
            tam = None
        return [os.path.basename(self._arq_modelo), tam, LADO, REDUCAO]

    def novo_plano(self) -> None:
        z = np.zeros((1, 1, 1, 1), np.float32)
        self._estado = [z, z, z, z]

    def alfa(self, bgr: np.ndarray) -> np.ndarray:
        h, w = bgr.shape[:2]
        if self.sessao is None:
            return np.zeros((h, w), np.float32)
        return ampliar(self.alfa_pequena(bgr), w, h)

    def alfa_pequena(self, bgr: np.ndarray) -> np.ndarray:
        """A máscara do tamanho que o modelo vê (lado maior 640), uint8 0..255: barata de guardar entre a passada prévia e a
        composição (90 quadros = ~20 MB; em 1080x1920 float seriam 750 MB)."""
        import cv2
        h, w = bgr.shape[:2]
        esc = LADO / max(h, w)
        pw, ph = max(32, int(round(w * esc / 4)) * 4), max(32, int(round(h * esc / 4)) * 4)
        peq = cv2.cvtColor(cv2.resize(bgr, (pw, ph), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        src = (peq.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
        r1, r2, r3, r4 = self._estado
        _fgr, pha, *rs = self.sessao.run(None, {"src": src, "r1i": r1, "r2i": r2, "r3i": r3, "r4i": r4,
                                                "downsample_ratio": np.array([REDUCAO], np.float32)})
        self._estado = rs
        return (np.clip(pha[0, 0], 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


def _recortador_de(dados: str) -> "Recortador":
    import types
    return Recortador(types.SimpleNamespace(dados=dados))


def ampliar(pequena: np.ndarray, w: int, h: int) -> np.ndarray:
    """Máscara pequena (uint8) -> float32 0..1 no tamanho do quadro (cúbica: borda de cabelo sem escada)."""
    import cv2
    a = cv2.resize(pequena.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_CUBIC)
    return np.clip(a, 0.0, 1.0).astype(np.float32)


def usa_mascara(p: dict) -> bool:
    """O plano pede a máscara? (fundo desfocado, pessoa em destaque, pele tratada ou pessoa dentro da cena de outro momento)"""
    f, s = p.get("fundo") or {}, p.get("pessoa") or {}
    return bool(f.get("desfoque") or f.get("destaque") or s.get("pele") or (p.get("cena") or {}).get("fundo"))


def precisa(edl: dict) -> bool:
    """O filme usa a máscara? (camada atrás da pessoa ou algum plano que pede)"""
    return any(m.get("atras") for m in edl.get("motion") or []) or any(usa_mascara(p) for p in edl.get("planos") or [])


PISO_RECORTE = 7.5           # 16/12 (onda 8): o RVM medido (7,5) é o piso do recorte em vídeo; o quadro-chave pede o BiRefNet


def ferramenta_do_recorte(cfg, *, uso: str | None = None, projeto: str | None = None, versao: str | None = None) -> dict:
    """16/12 (onda 8): o recorte de pessoa pergunta ao roteador (motor/ferramentas_registro.no_fluxo). Em vídeo o padrão é o
    RVM; no QUADRO-CHAVE (`uso="quadro_chave"`) o BiRefNet entra quando o modelo está no volume. Conector do dono (Photoshop,
    Picsart) nunca é chamado daqui: vira sugestão registrada. Nunca levanta; com o roteador desligado ou ilegível, `usar`
    é o de antes (RVM em vídeo; no quadro-chave, o BiRefNet se o modelo está no disco)."""
    padrao = "rvm"
    try:
        from motor import ferramentas_registro as R

        def dfn(f):
            if f.get("id") == "rvm":
                return (True, "disponível") if _modelo(cfg) is not None else (False, "falta o modelo do RVM")
            if f.get("id") == "birefnet_lite":
                pb = _caminho_birefnet(cfg)
                return (True, "disponível") if pb is not None and pb.is_file() else (False, "modelo BiRefNet fora do disco")
            return R.disponivel(f, cfg)
        e = R.no_fluxo(cfg, "recorte_pessoa", PISO_RECORTE, padrao=padrao, uso=uso, projeto=projeto, versao=versao, disponivel_fn=dfn)
        if e.get("erro") and uso == "quadro_chave":
            e["usar"] = "birefnet_lite"                  # a regra de antes: tenta o BiRefNet e cai no RVM sozinho
        return e
    except Exception as ex:  # noqa: BLE001
        return {"usar": "birefnet_lite" if uso == "quadro_chave" else padrao, "padrao": padrao, "erro": f"{type(ex).__name__}: {str(ex)[:120]}"}


def recortador_para(edl: dict, cfg) -> Recortador | None:
    """Só carrega o modelo quando o filme pede (sem custo nos filmes que não usam).
    16/12 (onda 8): pergunta ao roteador e registra o uso (US$ 0, local). O recortador devolvido é o RVM de sempre."""
    if not precisa(edl):
        return None
    try:
        from motor import ferramentas_registro as R
        proj, ver = edl.get("projeto"), (edl.get("origem") or {}).get("versao")
        esc = ferramenta_do_recorte(cfg, projeto=proj, versao=ver)
        n = sum(1 for p in edl.get("planos") or [] if usa_mascara(p)) + sum(1 for m in edl.get("motion") or [] if m.get("atras"))
        R.usou(cfg, "rvm", projeto=proj, versao=ver, custo_usd=0.0,
               detalhe=f"máscara de pessoa em {n} ponto(s) do filme" + (f"; {esc['porque']}" if esc.get("porque") else ""))
    except Exception:  # noqa: BLE001, S110 - o registro nunca derruba a montagem
        pass
    return Recortador(cfg)


# ================================================================ modo qualidade: BiRefNet só em quadro-chave (16/12, onda 6)
def _mem_pede_gb() -> float:
    try:
        return float(os.environ.get("EDITOR_BIREFNET_MEM_GB", "") or BIREFNET_MEM_GB)
    except ValueError:
        return BIREFNET_MEM_GB


def memoria_livre_gb() -> float | None:
    """Memória que um processo novo ainda pode usar: o menor entre o MemAvailable da máquina e a folga do limite do contêiner
    (cgroup v2 memory.max - memory.current, ou v1). None se não der para ler (aí quem chama decide)."""
    livres = []
    try:
        for linha in pathlib.Path("/proc/meminfo").read_text().splitlines():
            if linha.startswith("MemAvailable:"):
                livres.append(int(linha.split()[1]) * 1024)
                break
    except (OSError, ValueError, IndexError):
        pass
    for lim_arq, uso_arq, stat_arq, chave in (
            ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory.stat", "inactive_file"),
            ("/sys/fs/cgroup/memory/memory.limit_in_bytes", "/sys/fs/cgroup/memory/memory.usage_in_bytes",
             "/sys/fs/cgroup/memory/memory.stat", "total_inactive_file")):
        try:
            lim = pathlib.Path(lim_arq).read_text().strip()
            if lim == "max" or not lim.isdigit() or int(lim) >= 1 << 60:
                continue
            uso = int(pathlib.Path(uso_arq).read_text().strip())
            livres.append(max(0, int(lim) - max(0, uso - _cache_liberavel(stat_arq, chave))))
            break
        except (OSError, ValueError):
            continue
    return round(min(livres) / 1024 ** 3, 2) if livres else None


def _cache_liberavel(stat_arq: str, chave: str) -> int:
    """16/12 (fechamento da onda 6, achado do revisor): o uso do cgroup conta o cache de arquivo que o sistema pode soltar
    (vídeo 4K recém-lido); o inactive_file sai da conta, como no docker stats e no kubectl. Sem o arquivo: 0 (conta de antes)."""
    try:
        for linha in pathlib.Path(stat_arq).read_text().splitlines():
            k, _, v = linha.partition(" ")
            if k == chave:
                return int(v)
    except (OSError, ValueError):
        pass
    return 0


def _caminho_birefnet(cfg) -> pathlib.Path | None:
    """Onde o modelo fica (EDITOR_BIREFNET = outro caminho, ou "0" para desligar o modo qualidade)."""
    env = os.environ.get("EDITOR_BIREFNET", "").strip()
    if env == "0":
        return None
    return _caminho_env("EDITOR_BIREFNET", pathlib.Path(cfg.dados) / "modelos" / BIREFNET_PASTA / BIREFNET_NOME)


def modelo_qualidade(cfg, *, baixar: bool = True) -> pathlib.Path | None:
    """O BiRefNet conferido no disco; baixa (224 MB) se faltar e `baixar` (uma tentativa a cada 10 min por processo)."""
    p = _caminho_birefnet(cfg)
    if p is None:
        return None
    env = os.environ.get("EDITOR_BIREFNET", "").strip()
    if env and p == pathlib.Path(env):
        return p                                          # arquivo do operador
    if p.is_file() and _confere_no_disco(p, BIREFNET_SHA256, BIREFNET_TAMANHO):
        return p
    global _TENTOU_BIREFNET
    if (not baixar or os.environ.get("EDITOR_MODELOS_BAIXAR", "1") != "1"
            or time.time() - float(_TENTOU_BIREFNET or 0) < JANELA_S):
        return None
    _TENTOU_BIREFNET = time.time()
    try:
        return _baixar_conferido(BIREFNET_URL, p, BIREFNET_SHA256, BIREFNET_TAMANHO, timeout=60, teto=260_000_000)
    except Exception as e:  # noqa: BLE001
        log.warning("modelo de recorte de qualidade (BiRefNet) indisponível (%s)", e)
        return None


class _Fila:
    """Um BiRefNet por vez na máquina inteira (todos os workers): trava de arquivo exclusiva. Espera a vez até `espera_s`."""

    def __init__(self, arq: pathlib.Path, espera_s: float):
        self.arq, self.espera_s, self.fd = arq, espera_s, None

    def __enter__(self) -> bool:
        import fcntl
        self.arq.parent.mkdir(parents=True, exist_ok=True)
        self.fd = open(self.arq, "a+")
        fim = time.time() + max(0.0, self.espera_s)
        while True:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except OSError:
                if time.time() >= fim:
                    return False
                time.sleep(0.5)

    def __exit__(self, *a) -> None:
        if self.fd is not None:
            try:
                import fcntl
                fcntl.flock(self.fd, fcntl.LOCK_UN)
            except OSError:
                pass
            self.fd.close()


def _chave_cache(bgr: np.ndarray) -> str:
    h = hashlib.sha1(f"{bgr.shape}|{BIREFNET_SHA256[:12]}|{BIREFNET_LADO}".encode())
    h.update(np.ascontiguousarray(bgr).tobytes())
    return h.hexdigest()


def _alfa_rvm_quadro(bgr: np.ndarray, cfg, rvm=None) -> np.ndarray | None:
    """Reserva do modo qualidade: o RVM num quadro parado, 4 passadas para a memória do modelo assentar (como a transição
    pela pessoa faz). Zera a memória antes e depois: não contamina o plano de quem passou o recortador."""
    r = rvm if rvm is not None else Recortador(cfg)
    if not r.disponivel:
        return None
    h, w = bgr.shape[:2]
    r.novo_plano()
    try:
        peq = None
        for _ in range(4):
            peq = r.alfa_pequena(bgr)
        return ampliar(peq, w, h)
    finally:
        r.novo_plano()


def recorte_qualidade(bgr: np.ndarray, cfg, *, rvm=None, espera_s: float | None = None, baixar: bool = False) -> dict:
    """Máscara de QUALIDADE de um QUADRO-CHAVE (nunca chame por quadro de vídeo): BiRefNet num processo filho, um por vez.
    Devolve {"alfa": float32 (H, W) 0..1 ou None, "motor": "birefnet" | "rvm" | None, "aviso": texto ou None, "segundos",
    "cache": bool}. Sem modelo, sem memória livre, fila cheia, demora ou erro: cai no RVM e diz por quê no aviso."""
    t0 = time.time()
    h, w = bgr.shape[:2]
    out = {"alfa": None, "motor": None, "aviso": None, "segundos": 0.0, "cache": False}

    def reserva(motivo: str) -> dict:
        a = _alfa_rvm_quadro(bgr, cfg, rvm)
        out.update(alfa=a, motor="rvm" if a is not None else None,
                   aviso=f"recorte de qualidade não rodou ({motivo}); " + ("usei o RVM" if a is not None else "sem máscara nenhuma"),
                   segundos=round(time.time() - t0, 2))
        log.warning(out["aviso"])
        return out

    cache = pathlib.Path(cfg.dados) / "cache" / "birefnet" / f"{_chave_cache(bgr)}.png"
    if cache.is_file():
        import cv2
        a = cv2.imread(str(cache), cv2.IMREAD_GRAYSCALE)
        if a is not None and a.shape == (h, w):
            out.update(alfa=a.astype(np.float32) / 255.0, motor="birefnet", cache=True, segundos=round(time.time() - t0, 2))
            return out
    esc = ferramenta_do_recorte(cfg, uso="quadro_chave")      # 16/12 (onda 8): o roteador decide; fora da vez, o RVM de sempre
    _pb = _caminho_birefnet(cfg)
    if esc.get("usar") != "birefnet_lite" and not esc.get("erro") and _pb is not None and _pb.is_file():
        return reserva("o roteador ficou com o RVM: " + str((esc.get("avisos") or [esc.get("porque") or "BiRefNet indisponível"])[-1])[:160])
    modelo = modelo_qualidade(cfg, baixar=baixar)
    if modelo is None:
        return reserva("modelo BiRefNet fora do disco" if _caminho_birefnet(cfg) is not None else "modo qualidade desligado")
    pede = _mem_pede_gb()
    livre = memoria_livre_gb()
    if livre is not None and livre < pede:
        return reserva(f"memória livre {livre:.1f} GB, o BiRefNet pede {pede:.1f} GB")
    espera = BIREFNET_ESPERA_S if espera_s is None else float(espera_s)
    with _Fila(pathlib.Path(cfg.dados) / "modelos" / BIREFNET_PASTA / "fila.lock", espera) as vez:
        if not vez:
            return reserva(f"outro recorte de qualidade ocupou a fila por mais de {espera:.0f} s")
        livre = memoria_livre_gb()                       # a memória pode ter mudado enquanto esperava a vez
        if livre is not None and livre < pede:
            return reserva(f"memória livre {livre:.1f} GB, o BiRefNet pede {pede:.1f} GB")
        try:
            a = _rodar_filho(modelo, bgr)
        except Exception as e:  # noqa: BLE001 - filho morto, demora, sem memória: o filme segue com o RVM
            return reserva(f"{type(e).__name__}: {str(e)[:160]}")
    import cv2
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_name(cache.stem + f".{os.getpid()}.png")
        cv2.imwrite(str(tmp), (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8))
        os.replace(tmp, cache)
    except OSError:
        pass
    out.update(alfa=a, motor="birefnet", segundos=round(time.time() - t0, 2))
    try:
        from motor import ferramentas_registro
        ferramentas_registro.registrar_uso(cfg, "birefnet_lite", custo_usd=0.0, detalhe=f"quadro-chave {w}x{h} em {out['segundos']} s")
    except Exception:  # noqa: BLE001
        pass
    return out


def _rodar_filho(modelo: pathlib.Path, bgr: np.ndarray) -> np.ndarray:
    """O BiRefNet roda num processo à parte (a memória dele, ~6 GB, volta inteira quando ele sai)."""
    import subprocess
    import sys
    import tempfile
    import cv2
    h, w = bgr.shape[:2]
    with tempfile.TemporaryDirectory(prefix="birefnet_") as tmp:
        ent, sai = os.path.join(tmp, "quadro.png"), os.path.join(tmp, "alfa.png")
        cv2.imwrite(ent, bgr)
        env = dict(os.environ)
        t = str(int(os.environ.get("EDITOR_BIREFNET_THREADS", "") or os.environ.get("EDITOR_THREADS", "2") or 2))
        env.update(OMP_NUM_THREADS=t, OPENBLAS_NUM_THREADS=t, MKL_NUM_THREADS=t, EDITOR_BIREFNET_THREADS=t)
        r = subprocess.run([sys.executable, "-I", str(pathlib.Path(__file__).resolve()), "birefnet", str(modelo), ent, sai],
                           capture_output=True, text=True, env=env, cwd=tmp,
                           timeout=float(os.environ.get("EDITOR_BIREFNET_TIMEOUT_S", "") or BIREFNET_TIMEOUT_S))
        if r.returncode != 0 or not os.path.isfile(sai):
            raise RuntimeError(f"BiRefNet saiu com {r.returncode}: {(r.stderr or r.stdout).strip()[-200:]}")
        a = cv2.imread(sai, cv2.IMREAD_GRAYSCALE)
    if a is None or a.shape != (h, w):
        raise RuntimeError("BiRefNet devolveu máscara de tamanho errado")
    return a.astype(np.float32) / 255.0


def _filho_birefnet(modelo: str, entrada: str, saida: str) -> None:
    """(processo filho) quadro PNG -> máscara PNG do mesmo tamanho. ImageNet (média/desvio), 1024x1024, sigmoide se o modelo
    devolve logit (o export do onnx-community devolve logit)."""
    import cv2
    import onnxruntime as ort
    bgr = cv2.imread(entrada, cv2.IMREAD_COLOR)
    h, w = bgr.shape[:2]
    op = ort.SessionOptions()
    op.intra_op_num_threads = int(os.environ.get("EDITOR_BIREFNET_THREADS", "2") or 2)
    op.log_severity_level = 3
    s = ort.InferenceSession(modelo, sess_options=op, providers=["CPUExecutionProvider"])
    ent = s.get_inputs()[0]
    forma = [d if isinstance(d, int) and d > 0 else BIREFNET_LADO for d in (ent.shape or [1, 3, BIREFNET_LADO, BIREFNET_LADO])]
    ah, aw = int(forma[2]), int(forma[3])
    rgb = cv2.cvtColor(cv2.resize(bgr, (aw, ah), interpolation=cv2.INTER_AREA if max(h, w) > max(ah, aw) else cv2.INTER_CUBIC),
                       cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    x = ((rgb - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)).transpose(2, 0, 1)[None]
    y = np.asarray(s.run(None, {ent.name: x.astype(np.float32)})[-1], np.float32).reshape(ah, aw)
    if float(y.min()) < 0.0 or float(y.max()) > 1.0:
        y = 1.0 / (1.0 + np.exp(-y))
    a = cv2.resize(y, (w, h), interpolation=cv2.INTER_CUBIC)
    cv2.imwrite(saida, (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8))


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 5 and sys.argv[1] == "birefnet":
        _filho_birefnet(sys.argv[2], sys.argv[3], sys.argv[4])
        sys.exit(0)
    sys.exit(2)
