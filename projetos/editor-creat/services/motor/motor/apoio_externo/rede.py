"""A rede do apoio de fora (22/12): só https, só os hosts dos bancos, tamanho com teto, e 429 respeitado.

- Banco que respondeu 429 (ou «ocupado») descansa pelo tempo que ele pediu e ninguém bate lá de novo nesse prazo, neste
  processo: o filme segue com os outros. Nunca insiste, nunca troca de identidade para contornar.
- O texto de erro leva o host e o código, nunca o endereço (a chave do Pixabay vai na URL)."""
from __future__ import annotations

import json
import pathlib
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "editor-de-video/1.0"
TEMPO_S = 12.0
JSON_MAX = 6 << 20
DESCANSO_PADRAO_S = 120.0
DESCANSO_MAX_S = 86400.0
# final do host -> vale ele e os subdomínios. O arquivo original do Openverse mora em outro site: só os três bancos conhecidos
HOSTS = ("pixabay.com", "pexels.com", "commons.wikimedia.org", "upload.wikimedia.org", "api.openverse.org", "staticflickr.com",
         "stocksnap.io",
         # 22/12: de onde a prateleira da casa baixa (prateleira.json). O endereço r2.dev inteiro é o depósito de fotos do Foodiesfeed
         "pub-aaa82e9851064d22b954c3ebbafc9ae6.r2.dev", "isorepublic.com", "negativespace.co", "freestocks.org")
UM_POR_VEZ = ("wikimedia.org", "openverse.org")         # etiqueta dos dois: uma requisição por vez
RECUSA_S = 6 * 3600.0                                   # 403 (identificação genérica recusada): o site descansa, ninguém insiste
# onde a página de um item pode morar (vai para o relatório de licenças e para a tela): fora daqui, o endereço fica vazio
PAGINAS = (*HOSTS, "flickr.com", "wikipedia.org", "foodiesfeed.com")


class ErroRede(RuntimeError):
    """Falha de rede já sem segredo no texto."""


class Recuo(ErroRede):
    """O banco pediu para esperar (429 ou ocupado)."""


def host_ok(url: str) -> bool:
    p = urllib.parse.urlsplit(str(url or ""))
    h = (p.hostname or "").lower()
    return p.scheme == "https" and p.port in (None, 443) and any(h == x or h.endswith("." + x) for x in HOSTS)


def pagina_ok(url) -> str | None:
    """O endereço da página do item, só https e só de site conhecido; senão None (o texto veio de terceiros)."""
    u = str(url or "").strip()
    try:
        p = urllib.parse.urlsplit(u)
        h, porta = (p.hostname or "").lower(), p.port
    except ValueError:
        return None
    limpo = p.scheme == "https" and porta in (None, 443) and not p.username and len(u) <= 500 and not any(c in u for c in " \"'<>\\\n\r\t")
    return u if limpo and any(h == x or h.endswith("." + x) for x in PAGINAS) else None


class _SoHostsConhecidos(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not host_ok(newurl):
            raise ErroRede(f"{urllib.parse.urlsplit(req.full_url).hostname} mandou para um endereço fora da lista")
        novo = super().redirect_request(req, fp, code, msg, headers, newurl)
        if novo is not None and urllib.parse.urlsplit(newurl).hostname != urllib.parse.urlsplit(req.full_url).hostname:
            novo.headers.pop("Authorization", None)     # a chave do Pexels não segue para outro host
        return novo


_abridor = urllib.request.build_opener(_SoHostsConhecidos)


def _aos_poucos(f, fim: float, demorou: str):
    """Os pedaços da resposta, sem passar de `fim`. `read` só volta com o bloco cheio: um servidor que manda um byte por segundo segurava a
    leitura muito além do teto. `read1` volta com o que chegou, e cada espera por mais só vai até o que resta do prazo."""
    ler = getattr(f, "read1", None) or f.read
    meia = getattr(getattr(getattr(f, "fp", None), "raw", None), "_sock", None)
    while True:
        resta = fim - time.monotonic()
        if resta <= 0:
            raise ErroRede(demorou)
        try:
            meia.settimeout(min(TEMPO_S, resta))
        except (AttributeError, OSError):                    # resposta de teste, ou conexão que já fechou
            pass
        try:
            bloco = ler(1 << 18)
        except TimeoutError:
            raise ErroRede(demorou) from None
        if not bloco:
            return
        yield bloco


class Rede:
    """`abrir(Request, timeout)` é injetável (testes)."""
    _descanso: dict = {}                                # host -> instante (monotonic) até quando ninguém bate nele
    _travas = {h: threading.Lock() for h in UM_POR_VEZ}

    def __init__(self, abrir=None):
        self._abrir = abrir or _abridor.open

    def descansando(self, host: str) -> bool:
        return self._descanso.get(host, 0.0) > time.monotonic()

    def recuar(self, host: str, espera_s: float | None = None) -> None:
        self._descanso[host] = time.monotonic() + min(DESCANSO_MAX_S, max(30.0, float(espera_s or DESCANSO_PADRAO_S)))

    def _pedir(self, url: str, cabecalhos: dict | None, ler, tempo_s: float):
        if not host_ok(url):
            raise ErroRede("endereço fora da lista de bancos")
        host = urllib.parse.urlsplit(url).hostname
        if self.descansando(host):
            raise Recuo(f"{host} pediu para esperar")
        rq = urllib.request.Request(url, headers={"User-Agent": UA, **(cabecalhos or {})})
        trava = next((t for h, t in self._travas.items() if host.endswith(h)), None)
        fim = time.monotonic() + tempo_s
        if trava and not trava.acquire(timeout=max(0.1, tempo_s)):
            raise ErroRede(f"{host}: a vez não chegou a tempo")
        try:
            if self.descansando(host):                       # quem estava na frente pode ter ouvido o «espere» enquanto este aguardava
                raise Recuo(f"{host} pediu para esperar")
            with self._abrir(rq, timeout=max(0.1, fim - time.monotonic()) if trava else tempo_s) as f:
                return ler(f)
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                h = e.headers or {}
                try:
                    espera = float(h.get("Retry-After") or h.get("X-RateLimit-Reset") or 0)
                except ValueError:
                    espera = 0.0
                # Pexels manda a hora da virada (epoch), não os segundos que faltam
                self.recuar(host, espera - time.time() if espera > 1e9 else espera or None)
                raise Recuo(f"{host} respondeu {e.code}: pediu para esperar") from None
            if e.code == 403:                                    # 23/12: era só dos abertos; no site dos vídeos cada ficha descansava 3 dias e a foto nem era tentada
                self.recuar(host, RECUSA_S)
                raise Recuo(f"{host} recusou o acesso (403): descansa") from None
            raise ErroRede(f"{host} respondeu {e.code}") from None
        except ErroRede:
            raise
        except Exception as e:  # noqa: BLE001 - conexão, TLS, tempo: só o tipo (a mensagem crua pode trazer a URL)
            raise ErroRede(f"{host} não respondeu ({type(e).__name__})") from None
        finally:
            if trava:
                trava.release()

    def json(self, url: str, params: dict | None = None, cabecalhos: dict | None = None, *, tempo_s: float = TEMPO_S) -> dict:
        if params:
            url = f"{url}?{urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})}"
        fim = time.monotonic() + tempo_s

        def ler(f):
            tudo = bytearray()
            for bloco in _aos_poucos(f, fim, "a resposta demorou demais"):
                tudo += bloco
                if len(tudo) > JSON_MAX:
                    break
            return bytes(tudo)
        bruto = self._pedir(url, cabecalhos, ler, tempo_s)
        host = urllib.parse.urlsplit(url).hostname
        if len(bruto) > JSON_MAX:
            raise ErroRede(f"{host}: resposta grande demais")
        try:
            d = json.loads(bruto)
        except ValueError:
            raise ErroRede(f"{host}: resposta que não é JSON") from None
        if not isinstance(d, dict):
            raise ErroRede(f"{host}: resposta em formato inesperado")
        return d

    def baixar(self, url: str, destino, *, teto_mb: float, tempo_s: float = 60.0) -> pathlib.Path:
        """Baixa para `destino` em blocos, sem passar do teto de tamanho nem do tempo total. Arquivo pela metade não fica."""
        destino = pathlib.Path(destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        teto, fim = int(teto_mb * (1 << 20)), time.monotonic() + tempo_s

        def ler(f):
            n = 0
            with open(destino, "wb") as g:
                for bloco in _aos_poucos(f, fim, "o arquivo demorou demais"):
                    n += len(bloco)
                    if n > teto:
                        raise ErroRede(f"arquivo maior que {teto_mb:.0f} MB")
                    g.write(bloco)
            if not n:
                raise ErroRede("arquivo vazio")
        try:
            self._pedir(url, None, ler, min(TEMPO_S, tempo_s))
        except BaseException:
            destino.unlink(missing_ok=True)
            raise
        return destino
