"""Aviso no celular quando a versão fica pronta (Web Push padrão, VAPID, sem serviço pago).

O dono larga o celular enquanto o editor trabalha. Quando a versão fica pronta, quando a conferência segura a versão
depois das tentativas, ou quando o editor para com erro, o motor manda um aviso para cada aparelho assinado.

Padrões seguidos (sem biblioteca de terceiros além de `cryptography` e `httpx`):
  - RFC 8291 (cifra da mensagem do Web Push) sobre RFC 8188 (`aes128gcm`, um registro só);
  - RFC 8292 (VAPID: JWT ES256 com `aud` = origem do endpoint, `exp` de 12 h, `sub` = URL pública do site).

Onde mora cada coisa (no volume de dados, NUNCA no repositório; fora do backup diário, que só leva o motor.db e pastas
listadas em motor/backup.py):
  <dados>/segredos/vapid.json    par de chaves P-256 (0600), gerado no primeiro uso
  <dados>/segredos/avisos.db     assinaturas dos aparelhos (0600); separado do motor.db para o endpoint e as chaves do
                                 aparelho não irem no backup e para o envio nunca disputar a trava do banco da fila

Variáveis (nomes em deploy/.env.example):
  EDITOR_AVISOS=0               desliga tudo (padrão: ligado)
  EDITOR_URL_PUBLICA            `sub` do VAPID (padrão: o endereço de produção no Railway). Nunca um e-mail de pessoa.
  EDITOR_VAPID_PRIVADA          opcional: chave privada em base64url (32 bytes crus); sobrepõe o arquivo
  EDITOR_VAPID_PUBLICA          opcional: chave pública em base64url (65 bytes); se vier, tem de bater com a privada

Defesa contra o servidor chamar endereço qualquer (SSRF): só aceita endpoint https de serviço de push conhecido
(lista fechada por sufixo de host), sem usuário, sem porta diferente de 443, e o envio não segue redirecionamento.

Uso no pipeline: `avisar(cfg, pid, "pronta"|"precisa"|"erro", versao=..., motivo=..., estado=...)`. Nunca bloqueia nem
levanta exceção: enfileira para uma thread de fundo; sem nenhuma assinatura gravada, não faz nada.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import pathlib
import queue
import re
import secrets
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlsplit

log = logging.getLogger("motor.avisos")

URL_PUBLICA_PADRAO = "https://creat-mtt-studio-production.up.railway.app"
HOSTS_PUSH = ("fcm.googleapis.com", "push.services.mozilla.com", "web.push.apple.com", "notify.windows.com", "push.apple.com")
MAX_ASSINATURAS = 30
MAX_FALHAS = 8                   # falhas seguidas (rede, 5xx, 403...) antes de a assinatura sair
MAX_ENDPOINT = 2048
MAX_TEXTO_CURTO = 60             # aparelho, usuario
TTL_S = 24 * 3600                # o serviço de push guarda o aviso por até um dia se o celular estiver sem rede
JWT_VALIDADE_S = 12 * 3600
TEMPO_REDE_S = 10.0
ESPERA_ESTADO_S = 30.0           # o aviso só sai depois que a mudança de estado foi gravada (a transação do worker fechou)
REPETIDO_S = 90.0                # o mesmo aviso (projeto, tipo, versão) duas vezes em 90 s sai uma vez só
TAMANHO_REGISTRO = 4096

TIPOS = {
    "pronta": "Vídeo pronto para você ver",
    "precisa": "O editor precisa de você",
    "erro": "O editor parou",
}

_TRANSPORTE = None               # testes trocam por httpx.MockTransport; produção usa a rede de verdade
_CHAVES: dict = {}
_TRAVA_CHAVES = threading.Lock()
_FILA: "queue.Queue[dict]" = queue.Queue(maxsize=64)
_THREAD: threading.Thread | None = None
_TRAVA_THREAD = threading.Lock()
_RECENTES: dict = {}


class ErroAssinatura(ValueError):
    """Entrada recusada: a frase é a resposta 422 da rota."""


# ---------------- utilidades ----------------
def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def de_b64(s: str) -> bytes:
    s = (s or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-+/]*={0,2}", s):
        raise ValueError("base64url inválido")
    s = s.rstrip("=").replace("+", "-").replace("/", "_")
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _agora_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def desligado_por_variavel() -> bool:
    return (os.environ.get("EDITOR_AVISOS") or "1").strip() == "0"


_MOTIVO_SEM_CRIPTO: str | None = None    # 09/12 (no ar): por que a criptografia não carregou (vai na /saude)


def motivo_desligado() -> str | None:
    """Frase curta do porquê de os avisos estarem desligados (None quando estão ligados)."""
    if desligado_por_variavel():
        return "desligado pela variável EDITOR_AVISOS=0"
    if _cripto() is None:
        return "biblioteca de criptografia indisponível (" + (_MOTIVO_SEM_CRIPTO or "?") + ")"
    return None


def _cripto():
    """Import tardio: sem `cryptography` (ou sem `httpx`) o motor sobe igual e os avisos ficam desligados."""
    try:
        import httpx  # noqa: F401
        from cryptography.exceptions import InvalidSignature  # noqa: F401
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    except Exception as e:  # noqa: BLE001 - ImportError ou falha do binário (OpenSSL/Rust): avisos desligados, motor segue
        global _MOTIVO_SEM_CRIPTO
        _MOTIVO_SEM_CRIPTO = f"{type(e).__name__}: {str(e)[:160]}"
        return None
    return {"hashes": hashes, "serialization": serialization, "ec": ec, "dss": decode_dss_signature, "AESGCM": AESGCM, "HKDF": HKDF}


def disponivel() -> bool:
    """Ligado pela variável e com as bibliotecas presentes (não cria nada no disco: é o que a /saude mostra)."""
    return not desligado_por_variavel() and _cripto() is not None


def url_publica() -> str:
    u = (os.environ.get("EDITOR_URL_PUBLICA") or "").strip().rstrip("/")
    p = urlsplit(u) if u else None
    if p is None or p.scheme != "https" or not p.hostname or p.username or p.password:
        return URL_PUBLICA_PADRAO
    return f"https://{p.netloc}"


def pasta_segredos(cfg) -> pathlib.Path:
    return pathlib.Path(cfg.dados) / "segredos"


def _garantir_pasta(cfg) -> pathlib.Path:
    p = pasta_segredos(cfg)
    p.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(p, 0o700)
    except OSError:
        pass
    return p


# ---------------- chaves VAPID ----------------
def _par_de_privada(c, d: bytes):
    ec = c["ec"]
    priv = ec.derive_private_key(int.from_bytes(d, "big"), ec.SECP256R1())
    pub = priv.public_key().public_bytes(c["serialization"].Encoding.X962, c["serialization"].PublicFormat.UncompressedPoint)
    return priv, pub


def _gravar_exclusivo(destino: pathlib.Path, conteudo: bytes) -> bool:
    """Grava com 0600 sem nunca sobrescrever: API e workers podem gerar ao mesmo tempo; quem chegar primeiro vence."""
    tmp = destino.with_name(f".{destino.name}.{secrets.token_hex(6)}.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, conteudo)
        os.fsync(fd)
    finally:
        os.close(fd)
    try:
        os.link(tmp, destino)
        return True
    except FileExistsError:
        return False
    finally:
        tmp.unlink(missing_ok=True)


def chaves(cfg):
    """(chave_privada, publica_65_bytes) ou None. Variáveis sobrepõem o arquivo; sem nada, gera e guarda no volume."""
    c = _cripto()
    if c is None or desligado_por_variavel():
        return None
    env_priv = (os.environ.get("EDITOR_VAPID_PRIVADA") or "").strip()
    env_pub = (os.environ.get("EDITOR_VAPID_PUBLICA") or "").strip()
    arq = pasta_segredos(cfg) / "vapid.json"
    chave_cache = (str(arq), hashlib.sha256(f"{env_priv}|{env_pub}".encode()).hexdigest())
    with _TRAVA_CHAVES:
        if chave_cache in _CHAVES:
            return _CHAVES[chave_cache]
        par = None
        try:
            if env_priv:
                d = de_b64(env_priv)
                if len(d) != 32:
                    raise ValueError("EDITOR_VAPID_PRIVADA precisa ter 32 bytes em base64url")
                priv, pub = _par_de_privada(c, d)
                if env_pub and de_b64(env_pub) != pub:
                    raise ValueError("EDITOR_VAPID_PUBLICA não corresponde a EDITOR_VAPID_PRIVADA")
                par = (priv, pub)
            else:
                _garantir_pasta(cfg)
                if not arq.is_file():
                    ec = c["ec"]
                    novo = ec.generate_private_key(ec.SECP256R1())
                    d = novo.private_numbers().private_value.to_bytes(32, "big")
                    _, pub = _par_de_privada(c, d)
                    corpo = json.dumps({"privada": b64(d), "publica": b64(pub), "criada_em": _agora_iso()}).encode()
                    if _gravar_exclusivo(arq, corpo):
                        log.info("avisos: par VAPID novo gerado no volume de dados")
                try:
                    os.chmod(arq, 0o600)
                except OSError:
                    pass
                dados = json.loads(arq.read_text())
                priv, pub = _par_de_privada(c, de_b64(dados["privada"]))
                if de_b64(dados.get("publica") or "") != pub:
                    raise ValueError("arquivo de chaves VAPID inconsistente")
                par = (priv, pub)
        except (OSError, ValueError, KeyError, TypeError) as e:
            # nunca o conteúdo da chave no log: só o tipo do problema
            proprio = isinstance(e, ValueError) and str(e).startswith(("EDITOR_VAPID", "arquivo de chaves"))
            log.warning("avisos: chave VAPID indisponível (%s)", str(e) if proprio else type(e).__name__)
            return None
        _CHAVES[chave_cache] = par
        return par


def chave_publica(cfg) -> str | None:
    par = chaves(cfg)
    return b64(par[1]) if par else None


def jwt_vapid(cfg, endpoint: str, agora: float | None = None) -> str:
    c = _cripto()
    par = chaves(cfg)
    if c is None or par is None:
        raise RuntimeError("avisos desligados")
    p = urlsplit(endpoint)
    aud = f"{p.scheme}://{p.netloc}"
    agora = time.time() if agora is None else agora
    cab = b64(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    corpo = b64(json.dumps({"aud": aud, "exp": int(agora) + JWT_VALIDADE_S, "sub": url_publica()}, separators=(",", ":")).encode())
    assinar = f"{cab}.{corpo}".encode("ascii")
    der = par[0].sign(assinar, c["ec"].ECDSA(c["hashes"].SHA256()))
    r, s = c["dss"](der)
    return f"{cab}.{corpo}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


# ---------------- cifra (RFC 8291 + RFC 8188) ----------------
def _hkdf(c, salt: bytes, ikm: bytes, info: bytes, n: int) -> bytes:
    return c["HKDF"](algorithm=c["hashes"].SHA256(), length=n, salt=salt, info=info).derive(ikm)


def cifrar(ua_publica: bytes, auth: bytes, texto: bytes, *, _efemera=None, _salt: bytes | None = None) -> bytes:
    """Corpo `aes128gcm` pronto para o POST: salt(16) | rs(4) | idlen(1) | chave efêmera(65) | registro cifrado."""
    c = _cripto()
    if c is None:
        raise RuntimeError("cryptography indisponível")
    ec = c["ec"]
    if len(texto) + 1 + 16 > TAMANHO_REGISTRO:
        raise ValueError("aviso grande demais")
    ua = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_publica)
    efemera = _efemera or ec.generate_private_key(ec.SECP256R1())
    as_publica = efemera.public_key().public_bytes(c["serialization"].Encoding.X962, c["serialization"].PublicFormat.UncompressedPoint)
    segredo = efemera.exchange(ec.ECDH(), ua)
    ikm = _hkdf(c, auth, segredo, b"WebPush: info\x00" + ua_publica + as_publica, 32)
    salt = _salt or os.urandom(16)
    cek = _hkdf(c, salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(c, salt, ikm, b"Content-Encoding: nonce\x00", 12)
    registro = c["AESGCM"](cek).encrypt(nonce, texto + b"\x02", None)     # \x02 = último registro, sem enchimento
    return salt + TAMANHO_REGISTRO.to_bytes(4, "big") + bytes([len(as_publica)]) + as_publica + registro


# ---------------- validação da assinatura ----------------
def _texto_curto(v) -> str | None:
    if v is None:
        return None
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", str(v))
    s = re.sub(r"\s+", " ", s).strip()[:MAX_TEXTO_CURTO]
    return s or None


def validar_endpoint(endpoint: str) -> str:
    e = (endpoint or "").strip()
    if not e or len(e) > MAX_ENDPOINT:
        raise ErroAssinatura("endpoint ausente ou longo demais")
    try:
        p = urlsplit(e)
        porta = p.port
    except ValueError as err:
        raise ErroAssinatura("endpoint inválido") from err
    host = (p.hostname or "").lower().rstrip(".")
    if p.scheme != "https" or not host or p.username or p.password or porta not in (None, 443) or p.fragment:
        raise ErroAssinatura("endpoint precisa ser https de um serviço de push conhecido")
    if not _host_de_push(host):
        raise ErroAssinatura("endpoint fora dos serviços de push aceitos (Google, Mozilla, Apple, Microsoft)")
    return e


def validar_chaves(p256dh: str, auth: str) -> tuple[bytes, bytes]:
    try:
        ua = de_b64(p256dh)
        a = de_b64(auth)
    except (ValueError, TypeError) as err:
        raise ErroAssinatura("chaves do aparelho em base64url inválido") from err
    if len(a) != 16:
        raise ErroAssinatura("chave auth precisa ter 16 bytes")
    if len(ua) != 65 or ua[0] != 4:
        raise ErroAssinatura("chave p256dh precisa ser um ponto P-256 não comprimido (65 bytes)")
    c = _cripto()
    if c is not None:
        try:
            c["ec"].EllipticCurvePublicKey.from_encoded_point(c["ec"].SECP256R1(), ua)
        except ValueError as err:
            raise ErroAssinatura("chave p256dh não é um ponto válido da curva P-256") from err
    return ua, a


def id_de(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:12]


# ---------------- banco das assinaturas ----------------
ESQUEMA = """
CREATE TABLE IF NOT EXISTS assinaturas (
  id TEXT PRIMARY KEY, endpoint TEXT NOT NULL UNIQUE, p256dh TEXT NOT NULL, auth TEXT NOT NULL,
  aparelho TEXT, usuario TEXT, criada_em TEXT NOT NULL, ultimo_ok TEXT, falhas INTEGER NOT NULL DEFAULT 0
);
"""


def _arq_banco(cfg) -> pathlib.Path:
    return pasta_segredos(cfg) / "avisos.db"


def _con(cfg) -> sqlite3.Connection:
    _garantir_pasta(cfg)
    arq = _arq_banco(cfg)
    if not arq.exists():
        try:
            os.close(os.open(str(arq), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        except FileExistsError:
            pass
    con = sqlite3.connect(str(arq), timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=10000")
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(ESQUEMA)
    return con


def salvar(cfg, endpoint: str, p256dh: str, auth: str, aparelho=None, usuario=None) -> str:
    """Idempotente pelo endpoint: repetir atualiza as chaves e zera as falhas. Acima do limite, sai a mais velha."""
    e = validar_endpoint(endpoint)
    ua, a = validar_chaves(p256dh, auth)
    aid = id_de(e)
    con = _con(cfg)
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            existe = con.execute("SELECT 1 FROM assinaturas WHERE endpoint=?", (e,)).fetchone()
            if existe is None:
                n = con.execute("SELECT COUNT(*) FROM assinaturas").fetchone()[0]
                if n >= MAX_ASSINATURAS:
                    con.execute("DELETE FROM assinaturas WHERE id IN (SELECT id FROM assinaturas ORDER BY falhas DESC, "
                                "COALESCE(ultimo_ok, criada_em) ASC LIMIT ?)", (n - MAX_ASSINATURAS + 1,))
                    log.info("avisos: limite de %d aparelhos; o mais antigo saiu", MAX_ASSINATURAS)
            con.execute(
                """INSERT INTO assinaturas (id, endpoint, p256dh, auth, aparelho, usuario, criada_em, falhas)
                   VALUES (?,?,?,?,?,?,?,0)
                   ON CONFLICT (endpoint) DO UPDATE SET p256dh=excluded.p256dh, auth=excluded.auth,
                     aparelho=COALESCE(excluded.aparelho, assinaturas.aparelho),
                     usuario=COALESCE(excluded.usuario, assinaturas.usuario), falhas=0""",
                (aid, e, b64(ua), b64(a), _texto_curto(aparelho), _texto_curto(usuario), _agora_iso()))
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
    finally:
        con.close()
    return aid


def apagar(cfg, endpoint: str) -> bool:
    if not _arq_banco(cfg).exists():
        return False
    con = _con(cfg)
    try:
        return con.execute("DELETE FROM assinaturas WHERE endpoint=?", ((endpoint or "").strip(),)).rowcount > 0
    finally:
        con.close()


def listar(cfg) -> list[dict]:
    """Só o que a tela precisa: nunca o endpoint inteiro nem as chaves do aparelho."""
    if not _arq_banco(cfg).exists():
        return []
    con = _con(cfg)
    try:
        return [dict(r) for r in con.execute(
            "SELECT id, aparelho, usuario, criada_em, ultimo_ok, falhas FROM assinaturas ORDER BY criada_em")]
    finally:
        con.close()


def contar(cfg) -> int:
    arq = _arq_banco(cfg)
    if not arq.exists():
        return 0
    con = None
    try:
        con = sqlite3.connect(f"{arq.resolve().as_uri()}?mode=ro", uri=True, timeout=1.0)
        return int(con.execute("SELECT COUNT(*) FROM assinaturas").fetchone()[0])
    except sqlite3.Error:
        return 0
    finally:
        if con is not None:
            con.close()


DONO_DA_CASA = "marcos"           # o dono da creat.MTT recebe o aviso de todo projeto da equipe


def _todas(cfg, dono: str | None = None, *, casa: bool = False) -> list[dict]:
    """Assinaturas que recebem. `dono` (09/12, revisão): só as desse usuário e as sem usuário (quem assinou antes de o
    aparelho guardar o login continua recebendo tudo). Sem `dono`: todas."""
    if not _arq_banco(cfg).exists():
        return []
    con = _con(cfg)
    try:
        if dono:
            return [dict(r) for r in con.execute(
                "SELECT id, endpoint, p256dh, auth FROM assinaturas WHERE COALESCE(TRIM(usuario), '') = '' "
                "OR LOWER(TRIM(usuario)) IN (?, ?)", (str(dono).strip().lower(), DONO_DA_CASA if casa else str(dono).strip().lower()))]
        return [dict(r) for r in con.execute("SELECT id, endpoint, p256dh, auth FROM assinaturas")]
    finally:
        con.close()


def _registrar(cfg, resultados: list[tuple[str, str]]) -> None:
    if not resultados:
        return
    con = _con(cfg)
    try:
        agora = _agora_iso()
        for aid, r in resultados:
            if r == "ok":
                con.execute("UPDATE assinaturas SET ultimo_ok=?, falhas=0 WHERE id=?", (agora, aid))
            elif r == "removida":
                con.execute("DELETE FROM assinaturas WHERE id=?", (aid,))
            else:
                con.execute("UPDATE assinaturas SET falhas=falhas+1 WHERE id=?", (aid,))
                con.execute("DELETE FROM assinaturas WHERE id=? AND falhas>=?", (aid, MAX_FALHAS))
    finally:
        con.close()


# ---------------- envio ----------------
def _topico(chave: str) -> str:
    """Topic (RFC 8030): até 32 caracteres do alfabeto base64url; o aviso novo do mesmo projeto substitui o anterior."""
    return b64(hashlib.sha256(f"creat-editor:{chave}".encode()).digest())[:32]


def _host_de_push(h: str) -> bool:
    h = (h or "").lower().rstrip(".")
    return any(h == s or h.endswith("." + s) for s in HOSTS_PUSH)


class _SemEndpointNoLog(logging.Filter):
    """O httpx registra a URL inteira de cada pedido ("HTTP Request: POST https://fcm.../<token do aparelho>"). O caminho do
    endpoint é o endereço do aparelho: no log fica só o host do serviço de push."""

    def filter(self, rec: logging.LogRecord) -> bool:
        try:
            if isinstance(rec.args, tuple) and rec.args:
                novos = []
                for a in rec.args:
                    t = str(a) if a is not None else ""
                    if t.startswith("https://") and _host_de_push(urlsplit(t).hostname or ""):
                        a = f"https://{urlsplit(t).hostname}/…"
                    novos.append(a)
                rec.args = tuple(novos)
        except Exception:  # noqa: BLE001 - filtro de log nunca derruba nada
            pass
        return True


_FILTRO_LOG = _SemEndpointNoLog()


def _cliente():
    import httpx
    lg = logging.getLogger("httpx")
    if _FILTRO_LOG not in lg.filters:
        lg.addFilter(_FILTRO_LOG)
    return httpx.Client(timeout=httpx.Timeout(TEMPO_REDE_S, connect=5.0), follow_redirects=False, transport=_TRANSPORTE)


def enviar_um(cfg, ass: dict, corpo: bytes, topico: str, cliente) -> str:
    """'ok' | 'removida' (404/410: o aparelho cancelou) | 'falha'. Nunca levanta; o log leva só o host e o status."""
    host = urlsplit(ass.get("endpoint") or "").hostname or "?"
    try:
        endpoint = validar_endpoint(ass["endpoint"])        # a lista fechada vale também no envio (banco mexido à mão)
        cifrado = cifrar(de_b64(ass["p256dh"]), de_b64(ass["auth"]), corpo)
        par = chaves(cfg)
        if par is None:
            return "falha"
        cab = {"TTL": str(TTL_S), "Urgency": "normal", "Topic": topico, "Content-Encoding": "aes128gcm",
               "Content-Type": "application/octet-stream",
               "Authorization": f"vapid t={jwt_vapid(cfg, endpoint)}, k={b64(par[1])}"}
        r = cliente.post(endpoint, content=cifrado, headers=cab)
    except Exception as e:  # noqa: BLE001 - rede, cifra, chave: conta como falha, nunca derruba
        log.warning("avisos: envio para %s falhou (%s)", host, type(e).__name__)
        return "falha"
    if 200 <= r.status_code < 300:
        return "ok"
    if r.status_code in (404, 410):
        log.info("avisos: assinatura cancelada pelo aparelho (%s, %d): removida", host, r.status_code)
        return "removida"
    log.warning("avisos: %s respondeu %d", host, r.status_code)
    return "falha"


def enviar_todos(cfg, conteudo: dict, topico: str, dono: str | None = None, casa: bool = False) -> dict:
    """Manda `conteudo` (titulo, corpo, url, tag) às assinaturas (só as do `dono` e as sem usuário, quando ele vem).
    Devolve {"enviados", "falhas"}."""
    lista = _todas(cfg, dono, casa=casa)
    if not lista or _cripto() is None or chaves(cfg) is None:
        return {"enviados": 0, "falhas": len(lista)}
    corpo = json.dumps(conteudo, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with _cliente() as cli, ThreadPoolExecutor(max_workers=min(6, len(lista))) as ex:
        res = list(ex.map(lambda a: (a["id"], enviar_um(cfg, a, corpo, topico, cli)), lista))
    _registrar(cfg, res)
    ok = sum(1 for _, r in res if r == "ok")
    return {"enviados": ok, "falhas": len(res) - ok}


def enviar_teste(cfg, usuario: str | None = None) -> dict:
    """`usuario`: quem apertou o teste; o aviso vai só aos aparelhos dele (e aos sem usuário), nunca ao celular dos outros."""
    return enviar_todos(cfg, {"titulo": "Avisos ligados", "corpo": "É assim que o editor vai te chamar quando a versão ficar pronta.",
                              "url": "/", "tag": "teste"}, _topico("teste"), dono=usuario)


# ---------------- aviso do pipeline (em segundo plano) ----------------
def _curto(s: str, n: int = 110) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if len(s) <= n:
        return s
    corte = s[:n].rsplit(" ", 1)[0].rstrip(",;:.")
    return (corte or s[:n]) + "…"


def montar(tipo: str, pid: str, nome: str | None, versao: str | None = None, motivo: str | None = None) -> dict:
    titulo = TIPOS[tipo]
    nome = _curto(nome or "Seu projeto", 60)
    v = str(versao).upper() if versao and str(versao) not in ("-",) else None
    if tipo == "pronta":
        corpo = f"{nome} · {v}" if v else nome
    else:
        padrao = (f"a {v} ficou segurada na conferência" if v else "a versão ficou segurada na conferência") if tipo == "precisa" \
            else "algo deu errado"
        m = _curto(motivo or padrao)
        if len(m) > 1 and m[0].isupper() and not m[1].isupper():     # "A montagem da V1 parou" -> "a montagem da V1 parou"
            m = m[0].lower() + m[1:]
        corpo = f"{nome}: {m}"
    return {"titulo": titulo, "corpo": corpo, "url": f"/projetos/{pid}", "tag": str(pid)[:64]}


def _estado_gravado(cfg, pid: str) -> tuple[str | None, str | None]:
    caminho = pathlib.Path(cfg.banco)
    if not caminho.is_file():
        return None, None
    con = sqlite3.connect(f"{caminho.resolve().as_uri()}?mode=ro", uri=True, timeout=2.0)
    try:
        r = con.execute("SELECT estado, nome FROM projetos WHERE id=?", (pid,)).fetchone()
        return (r[0], r[1]) if r else (None, None)
    finally:
        con.close()


def _rotulo(cfg, pid: str, versao) -> str | None:
    """17/12 (onda 10): o número que o dono vê ("V20") da versão técnica (v29); None se a tela não a mostra (tentativa interna)."""
    caminho = pathlib.Path(cfg.banco)
    if not versao or str(versao) == "-" or not caminho.is_file():
        return None
    from motor import banco
    con = sqlite3.connect(f"{caminho.resolve().as_uri()}?mode=ro", uri=True, timeout=2.0)
    con.row_factory = sqlite3.Row
    try:
        return banco.rotulo_do_projeto(con, pid, versao)
    finally:
        con.close()


def _dono(cfg, pid: str) -> str | None:
    """Quem criou o projeto (projetos.dados.usuario, gravado pelo cabeçalho x-editor-usuario do site). None = sem dono."""
    caminho = pathlib.Path(cfg.banco)
    if not caminho.is_file():
        return None
    con = sqlite3.connect(f"{caminho.resolve().as_uri()}?mode=ro", uri=True, timeout=2.0)
    try:
        r = con.execute("SELECT json_extract(dados, '$.usuario') FROM projetos WHERE id=?", (pid,)).fetchone()
        return (str(r[0]).strip().lower() or None) if r and r[0] else None
    finally:
        con.close()


def _processar(item: dict) -> None:
    cfg, pid = item["cfg"], item["pid"]
    nome = item.get("nome")
    if item.get("estado"):
        # só avisa o que ficou gravado: se a transação do worker voltou atrás, o estado nunca chega e nada sai
        fim = time.monotonic() + ESPERA_ESTADO_S
        while True:
            try:
                atual, nome_banco = _estado_gravado(cfg, pid)
            except sqlite3.Error:
                atual, nome_banco = None, None
            if atual == item["estado"]:
                nome = nome or nome_banco
                break
            if time.monotonic() >= fim:
                log.info("avisos: estado %s não foi gravado em %ds; aviso descartado", item["estado"], int(ESPERA_ESTADO_S))
                return
            time.sleep(0.5)
    elif not nome:
        try:
            nome = _estado_gravado(cfg, pid)[1]
        except sqlite3.Error:
            nome = None
    # 09/12 (revisão): o aviso do projeto vai só aos aparelhos do dono dele (a lista do site já separa projetos por usuário);
    # projeto sem dono registrado continua indo para todos
    try:
        dono = _dono(cfg, pid)
    except sqlite3.Error:
        dono = None
    try:                                           # 17/12 (onda 10): o aviso leva o número que o dono vê, nunca o técnico
        versao = _rotulo(cfg, pid, item.get("versao"))
    except sqlite3.Error:
        versao = None
    r = enviar_todos(cfg, montar(item["tipo"], pid, nome, versao, item.get("motivo")), _topico(f"projeto:{pid}"),
                     dono=dono, casa=True)         # o dono da creat.MTT também recebe o aviso dos projetos da equipe
    log.info("avisos: %s enviado(s), %s falha(s) (%s)", r["enviados"], r["falhas"], item["tipo"])


def _consumir() -> None:
    while True:
        item = _FILA.get()
        try:
            _processar(item)
        except Exception as e:  # noqa: BLE001
            log.warning("avisos: aviso não saiu (%s)", type(e).__name__)
        finally:
            _FILA.task_done()


def _garantir_thread() -> None:
    global _THREAD
    with _TRAVA_THREAD:
        if _THREAD is None or not _THREAD.is_alive():
            _THREAD = threading.Thread(target=_consumir, name="avisos-push", daemon=True)
            _THREAD.start()


def esvaziar(prazo_s: float = 45.0) -> bool:
    """21/12: o processo de um job espera os avisos dele saírem antes de encerrar (a thread de fundo morre com o processo)."""
    fim = time.monotonic() + prazo_s
    while _FILA.unfinished_tasks and time.monotonic() < fim:
        time.sleep(0.05)
    return not _FILA.unfinished_tasks


def avisar(cfg, pid: str, tipo: str, *, versao=None, nome=None, motivo=None, estado: str | None = None) -> bool:
    """Enfileira um aviso e volta na hora. `tipo`: 'pronta', 'precisa' ou 'erro' (qualquer outro é ignorado: estados
    intermediários não viram aviso). `estado`: se vier, o aviso só sai quando o projeto estiver gravado nesse estado.
    Devolve True se enfileirou. Nunca levanta exceção."""
    try:
        if tipo not in TIPOS or desligado_por_variavel():
            return False
        if cfg is None:
            from motor import config
            cfg = config.carregar()
        if not _arq_banco(cfg).exists():                 # ninguém nunca assinou: nada a fazer, nenhuma thread
            return False
        chave = (str(pid), tipo, str(versao or ""), str(motivo or ""))
        agora = time.monotonic()
        for k, t in list(_RECENTES.items()):
            if agora - t > REPETIDO_S:
                _RECENTES.pop(k, None)
        if chave in _RECENTES:
            return False
        _RECENTES[chave] = agora
        _garantir_thread()
        _FILA.put_nowait({"cfg": cfg, "pid": str(pid), "tipo": tipo, "versao": versao, "nome": nome, "motivo": motivo,
                          "estado": estado})
        return True
    except queue.Full:
        log.warning("avisos: fila cheia; aviso descartado")
        return False
    except Exception as e:  # noqa: BLE001 - o pipeline nunca para por causa de aviso
        log.warning("avisos: não enfileirou (%s)", type(e).__name__)
        return False
