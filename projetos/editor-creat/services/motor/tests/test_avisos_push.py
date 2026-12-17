"""Aviso no celular (Web Push/VAPID): cifra RFC 8291 de ida e volta, JWT VAPID, rotas, lista fechada de endpoints,
remoção por 410, falha de rede sem exceção, `avisar` sem bloquear, chave privada fora de resposta e de log, e o motor sem
`cryptography` devolvendo ligado: false. Rede sempre simulada (httpx.MockTransport)."""
import base64
import json
import logging
import os
import stat
import time

import httpx
import pytest

pytest.importorskip("cryptography")

from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402
from cryptography.hazmat.primitives.kdf.hkdf import HKDF  # noqa: E402

from motor import avisos_push as A  # noqa: E402
from motor import banco, config  # noqa: E402

FCM = "https://fcm.googleapis.com/fcm/send/abc123-segredo-do-aparelho"
APPLE = "https://web.push.apple.com/QGx-segredo-apple"


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _ub64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _navegador():
    """O papel do navegador: par P-256 do aparelho + segredo auth de 16 bytes."""
    priv = ec.generate_private_key(ec.SECP256R1())
    pub = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return priv, pub, os.urandom(16)


def _decifrar(ua_priv, ua_pub: bytes, auth: bytes, corpo: bytes) -> bytes:
    """Decifra como o navegador (RFC 8291 + RFC 8188), independente do código do motor."""
    salt, rs, idlen = corpo[:16], int.from_bytes(corpo[16:20], "big"), corpo[20]
    as_pub = corpo[21:21 + idlen]
    registro = corpo[21 + idlen:]
    assert rs == 4096 and idlen == 65 and len(registro) <= rs
    seg = ua_priv.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))
    ikm = HKDF(algorithm=hashes.SHA256(), length=32, salt=auth, info=b"WebPush: info\x00" + ua_pub + as_pub).derive(seg)
    cek = HKDF(algorithm=hashes.SHA256(), length=16, salt=salt, info=b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(algorithm=hashes.SHA256(), length=12, salt=salt, info=b"Content-Encoding: nonce\x00").derive(ikm)
    claro = AESGCM(cek).decrypt(nonce, registro, None).rstrip(b"\x00")
    assert claro.endswith(b"\x02")
    return claro[:-1]


@pytest.fixture()
def cfg(dados, monkeypatch):
    for n in ("EDITOR_AVISOS", "EDITOR_VAPID_PRIVADA", "EDITOR_VAPID_PUBLICA", "EDITOR_URL_PUBLICA", "MOTOR_TOKEN"):
        monkeypatch.delenv(n, raising=False)
    A._RECENTES.clear()
    return config.carregar()


@pytest.fixture()
def rede(monkeypatch):
    """Serviço de push falso: guarda cada pedido; `rede.status` decide a resposta (ou uma exceção)."""
    class Rede:
        status = 201
        pedidos: list = []

        def __call__(self, req: httpx.Request):
            self.pedidos.append(req)
            if isinstance(self.status, Exception):
                raise self.status
            return httpx.Response(self.status)
    r = Rede()
    r.pedidos = []
    monkeypatch.setattr(A, "_TRANSPORTE", httpx.MockTransport(r))
    return r


@pytest.fixture()
def cli(cfg):
    from fastapi.testclient import TestClient
    from motor.api.app import criar
    return TestClient(criar())


def _assinar(cli, endpoint=FCM, headers=None, **extra):
    _, pub, auth = _navegador()
    return cli.post("/v1/avisos/assinatura", headers=headers,
                    json={"endpoint": endpoint, "chaves": {"p256dh": _b64(pub), "auth": _b64(auth)}, **extra})


# ---------------- cifra e VAPID ----------------
def test_cifra_ida_e_volta_como_o_navegador(cfg):
    ua_priv, ua_pub, auth = _navegador()
    conteudo = {"titulo": "Vídeo pronto para você ver", "corpo": "Super Kal · V2", "url": "/projetos/p1", "tag": "p1"}
    corpo = A.cifrar(ua_pub, auth, json.dumps(conteudo, ensure_ascii=False).encode())
    assert json.loads(_decifrar(ua_priv, ua_pub, auth, corpo)) == conteudo
    # chave efêmera e salt novos a cada aviso: o mesmo texto nunca sai igual
    assert A.cifrar(ua_pub, auth, b"x") != A.cifrar(ua_pub, auth, b"x")


def test_jwt_vapid_verificavel_com_a_chave_publica(cfg, monkeypatch):
    monkeypatch.setenv("EDITOR_URL_PUBLICA", "https://editor.exemplo.com.br/qualquer/caminho")
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), _ub64(A.chave_publica(cfg)))
    agora = time.time()
    tok = A.jwt_vapid(cfg, FCM, agora=agora)
    cab, corpo, sig = tok.split(".")
    assert json.loads(_ub64(cab)) == {"typ": "JWT", "alg": "ES256"}
    claims = json.loads(_ub64(corpo))
    assert claims["aud"] == "https://fcm.googleapis.com"
    assert 0 < claims["exp"] - agora <= 12 * 3600
    assert claims["sub"] == "https://editor.exemplo.com.br" and "@" not in claims["sub"]
    raw = _ub64(sig)
    assert len(raw) == 64
    pub.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
               f"{cab}.{corpo}".encode(), ec.ECDSA(hashes.SHA256()))
    monkeypatch.setenv("EDITOR_URL_PUBLICA", "mailto:alguem@exemplo.com")       # nunca e-mail: cai no padrão
    assert json.loads(_ub64(A.jwt_vapid(cfg, APPLE).split(".")[1]))["sub"] == A.URL_PUBLICA_PADRAO


def test_par_vapid_guardado_no_volume_com_0600_e_estavel(cfg):
    pub1 = A.chave_publica(cfg)
    arq = cfg.dados / "segredos" / "vapid.json"
    assert arq.is_file() and stat.S_IMODE(arq.stat().st_mode) == 0o600
    assert stat.S_IMODE((cfg.dados / "segredos").stat().st_mode) == 0o700
    assert len(_ub64(pub1)) == 65 and _ub64(pub1)[0] == 4 and "=" not in pub1
    A._CHAVES.clear()
    assert A.chave_publica(cfg) == pub1                   # relido do disco, não gerado de novo


def test_par_das_variaveis_sobrepoe_e_par_que_nao_bate_desliga(cfg, monkeypatch):
    priv = ec.generate_private_key(ec.SECP256R1())
    d = priv.private_numbers().private_value.to_bytes(32, "big")
    pub = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    monkeypatch.setenv("EDITOR_VAPID_PRIVADA", _b64(d))
    monkeypatch.setenv("EDITOR_VAPID_PUBLICA", _b64(pub))
    assert A.chave_publica(cfg) == _b64(pub)
    assert not (cfg.dados / "segredos" / "vapid.json").exists()
    outro = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    monkeypatch.setenv("EDITOR_VAPID_PUBLICA", _b64(outro))
    assert A.chave_publica(cfg) is None


# ---------------- rotas ----------------
def test_rotas_assinar_repetir_listar_apagar(cli, cfg):
    r = cli.get("/v1/avisos/chave")
    assert r.status_code == 200 and r.json()["ligado"] is True and len(_ub64(r.json()["chave_publica"])) == 65

    r1 = _assinar(cli, aparelho="iPhone do Marcos\n<script>", usuario="marcos")
    assert r1.status_code == 201
    aid = r1.json()["id"]
    r2 = _assinar(cli, aparelho=None)                    # mesmo endpoint, chaves novas: atualiza, mesmo id
    assert r2.status_code == 201 and r2.json() == {"id": aid}
    assert _assinar(cli, endpoint=APPLE).status_code == 201

    lista = cli.get("/v1/avisos/assinaturas")
    assert lista.status_code == 200
    itens = lista.json()["assinaturas"]
    assert len(itens) == 2
    assert set(itens[0]) == {"id", "aparelho", "usuario", "criada_em", "ultimo_ok", "falhas"}
    um = next(i for i in itens if i["id"] == aid)
    assert um["aparelho"] == "iPhone do Marcos <script>" and um["usuario"] == "marcos" and um["falhas"] == 0
    assert "segredo" not in lista.text and "fcm.googleapis" not in lista.text and "p256dh" not in lista.text

    assert cli.request("DELETE", "/v1/avisos/assinatura", json={"endpoint": FCM}).status_code == 204
    assert cli.request("DELETE", "/v1/avisos/assinatura", json={"endpoint": FCM}).status_code == 204   # idempotente
    assert [i["id"] for i in cli.get("/v1/avisos/assinaturas").json()["assinaturas"]] != [aid]
    assert stat.S_IMODE((cfg.dados / "segredos" / "avisos.db").stat().st_mode) == 0o600


@pytest.mark.parametrize("endpoint", [
    "http://fcm.googleapis.com/fcm/send/x",                 # sem https
    "https://exemplo.com/push",                             # fora da lista
    "https://fcm.googleapis.com.ataque.com/x",              # sufixo falso
    "https://ataquefcm.googleapis.com.br/x",
    "https://evilfcm.googleapis.com@169.254.169.254/x",     # usuário na URL
    "https://fcm.googleapis.com:8443/x",                    # porta diferente
    "https://127.0.0.1/x",
    "file:///etc/passwd",
])
def test_endpoint_fora_da_lista_recusado_com_422(cli, endpoint):
    r = _assinar(cli, endpoint=endpoint)
    assert r.status_code == 422, r.text
    assert cli.get("/v1/avisos/assinaturas").json()["assinaturas"] == []


def test_chaves_do_aparelho_invalidas_recusadas_com_422(cli):
    _, pub, auth = _navegador()
    for chaves in ({"p256dh": _b64(pub), "auth": _b64(auth[:8])},
                   {"p256dh": _b64(b"\x04" + b"\x01" * 64), "auth": _b64(auth)},       # fora da curva
                   {"p256dh": "não é base64!", "auth": _b64(auth)}):
        assert cli.post("/v1/avisos/assinatura", json={"endpoint": FCM, "chaves": chaves}).status_code == 422
    assert cli.post("/v1/avisos/assinatura", json={"endpoint": FCM}).status_code == 422


def test_teste_envia_com_cabecalhos_certos_e_conteudo_decifravel(cli, cfg, rede):
    ua_priv, ua_pub, auth = _navegador()
    assert cli.post("/v1/avisos/assinatura", json={"endpoint": APPLE, "chaves": {"p256dh": _b64(ua_pub), "auth": _b64(auth)}}).status_code == 201
    r = cli.post("/v1/avisos/teste")
    assert r.status_code == 200 and r.json() == {"enviados": 1, "falhas": 0}
    (req,) = rede.pedidos
    assert str(req.url) == APPLE and req.method == "POST"
    h = req.headers
    assert h["TTL"] == "86400" and h["Urgency"] == "normal" and h["Content-Encoding"] == "aes128gcm"
    assert len(h["Topic"]) <= 32 and h["Topic"].replace("-", "").replace("_", "").isalnum()
    assert h["Authorization"].startswith("vapid t=") and f"k={A.chave_publica(cfg)}" in h["Authorization"]
    msg = json.loads(_decifrar(ua_priv, ua_pub, auth, req.content))
    assert set(msg) == {"titulo", "corpo", "url", "tag"}
    assert cli.get("/v1/avisos/assinaturas").json()["assinaturas"][0]["ultimo_ok"]


def test_410_remove_a_assinatura_e_falhas_seguidas_tambem(cli, cfg, rede):
    _assinar(cli)
    rede.status = 410
    assert cli.post("/v1/avisos/teste").json() == {"enviados": 0, "falhas": 1}
    assert cli.get("/v1/avisos/assinaturas").json()["assinaturas"] == []

    _assinar(cli)
    rede.status = 503
    for i in range(A.MAX_FALHAS - 1):
        cli.post("/v1/avisos/teste")
    assert cli.get("/v1/avisos/assinaturas").json()["assinaturas"][0]["falhas"] == A.MAX_FALHAS - 1
    cli.post("/v1/avisos/teste")
    assert cli.get("/v1/avisos/assinaturas").json()["assinaturas"] == []


def test_falha_de_rede_nao_levanta_e_conta_falha(cli, cfg, rede):
    _assinar(cli)
    rede.status = httpx.ConnectError("sem rede")
    r = cli.post("/v1/avisos/teste")
    assert r.status_code == 200 and r.json() == {"enviados": 0, "falhas": 1}
    assert cli.get("/v1/avisos/assinaturas").json()["assinaturas"][0]["falhas"] == 1
    rede.status = httpx.ReadTimeout("devagar")
    assert A.enviar_todos(cfg, A.montar("pronta", "p1", "X", "v1"), "t") == {"enviados": 0, "falhas": 1}


def test_limite_de_assinaturas(cfg, monkeypatch):
    monkeypatch.setattr(A, "MAX_ASSINATURAS", 3)
    for i in range(5):
        _, pub, auth = _navegador()
        A.salvar(cfg, f"https://fcm.googleapis.com/fcm/send/a{i}", _b64(pub), _b64(auth))
    assert A.contar(cfg) == 3


def test_chave_privada_nunca_em_resposta_nem_em_log(cli, cfg, rede, caplog):
    caplog.set_level(logging.DEBUG)
    textos = [cli.get("/v1/avisos/chave").text, _assinar(cli).text, cli.get("/v1/avisos/assinaturas").text,
              cli.post("/v1/avisos/teste").text]
    rede.status = 500
    textos.append(cli.post("/v1/avisos/teste").text)
    rede.status = httpx.ConnectError("x")
    textos.append(cli.post("/v1/avisos/teste").text)
    textos.append(cli.get("/v1/saude").text)
    privada = json.loads((cfg.dados / "segredos" / "vapid.json").read_text())["privada"]
    tudo = "\n".join(textos) + "\n" + caplog.text
    assert privada not in tudo
    assert "abc123-segredo" not in caplog.text            # o log leva só o host do serviço de push


# ---------------- avisar (pipeline) ----------------
def _projeto(cfg, pid="p1", estado="entregue", nome="Super Kal Natal", dono=None):
    con = banco.conectar(cfg.banco)
    con.execute("INSERT INTO projetos (id, nome, estado, criado, atualizado, dados) VALUES (?,?,?,?,?,?)",
                (pid, nome, estado, banco.agora_iso(), banco.agora_iso(), json.dumps({"usuario": dono} if dono else {})))
    return con


def _aparelhos(cfg):
    """Três aparelhos: do Ruan, do Marcos (rótulo antigo com maiúscula) e um sem usuário (assinou antes do login)."""
    for i, u in enumerate(("ruan", "Marcos", None)):
        _, pub, auth = _navegador()
        A.salvar(cfg, f"https://fcm.googleapis.com/fcm/send/aparelho{i}", _b64(pub), _b64(auth), usuario=u)


def test_aviso_do_projeto_vai_so_para_o_dono_e_os_sem_usuario(cfg, rede):
    """09/12 (revisão): o aviso ia para todos os aparelhos; o Ruan recebia na tela bloqueada o projeto do Marcos."""
    _projeto(cfg, "p_ruan", dono="ruan")
    _projeto(cfg, "p_marcos", nome="Filme do Marcos", dono="marcos")
    _aparelhos(cfg)
    A._processar({"cfg": cfg, "pid": "p_marcos", "tipo": "pronta", "versao": "v1"})
    assert sorted(str(r.url)[-9:] for r in rede.pedidos) == ["aparelho1", "aparelho2"]     # Marcos + sem usuário; Ruan não
    rede.pedidos.clear()
    A._processar({"cfg": cfg, "pid": "p_ruan", "tipo": "pronta", "versao": "v1"})
    assert sorted(str(r.url)[-9:] for r in rede.pedidos) == ["aparelho0", "aparelho1", "aparelho2"]   # Ruan + Marcos (dono da casa)


def test_projeto_sem_dono_continua_avisando_todos(cfg, rede):
    _projeto(cfg, "p_antigo")
    _aparelhos(cfg)
    A._processar({"cfg": cfg, "pid": "p_antigo", "tipo": "pronta", "versao": "v1"})
    assert len(rede.pedidos) == 3


def test_assinatura_guarda_o_usuario_da_sessao_e_teste_so_no_proprio(cli, cfg, rede):
    """O usuário vem do cabeçalho do site (sessão), não do corpo; o teste não toca no celular dos outros."""
    assert _assinar(cli, usuario="Marcos", headers=None).status_code == 201
    _, pub, auth = _navegador()
    r = cli.post("/v1/avisos/assinatura", headers={"x-editor-usuario": "ruan"},
                 json={"endpoint": APPLE, "chaves": {"p256dh": _b64(pub), "auth": _b64(auth)}, "usuario": "Marcos"})
    assert r.status_code == 201
    us = {i["usuario"] for i in cli.get("/v1/avisos/assinaturas").json()["assinaturas"]}
    assert us == {"marcos", "ruan"}, us
    assert cli.post("/v1/avisos/teste", headers={"x-editor-usuario": "ruan"}).json() == {"enviados": 1, "falhas": 0}
    assert [str(r.url) for r in rede.pedidos] == [APPLE]


def _esperar(cond, seg=5.0):
    fim = time.time() + seg
    while time.time() < fim:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_avisar_nao_bloqueia_e_manda_o_texto_certo(cfg, monkeypatch):
    con = _projeto(cfg)
    for v in ("v1", "v2"):                     # 17/12 (onda 10): o aviso leva o número que o dono vê; a versão existe e aparece
        con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (v, "p1", "entregue", f"2026-12-17T10:0{v[1]}:00Z"))
    _, pub, auth = _navegador()
    A.salvar(cfg, FCM, _b64(pub), _b64(auth))
    enviados = []

    def devagar(c, conteudo, topico, **k):
        time.sleep(1.5)
        enviados.append((conteudo, topico))
        return {"enviados": 1, "falhas": 0}
    monkeypatch.setattr(A, "enviar_todos", devagar)
    t0 = time.monotonic()
    assert A.avisar(cfg, "p1", "pronta", versao="v2", estado="entregue") is True
    assert time.monotonic() - t0 < 0.2
    assert A.avisar(cfg, "p1", "pronta", versao="v2", estado="entregue") is False     # repetido em 90 s: sai uma vez
    assert _esperar(lambda: enviados)
    conteudo, topico = enviados[0]
    assert conteudo == {"titulo": "Vídeo pronto para você ver", "corpo": "Super Kal Natal · V2", "url": "/projetos/p1", "tag": "p1"}
    assert len(topico) <= 32


def test_avisar_so_sai_com_o_estado_gravado(cfg, monkeypatch):
    _projeto(cfg, estado="conferindo")
    _, pub, auth = _navegador()
    A.salvar(cfg, FCM, _b64(pub), _b64(auth))
    enviados = []
    monkeypatch.setattr(A, "enviar_todos", lambda c, conteudo, t, **k: enviados.append(conteudo) or {"enviados": 1, "falhas": 0})
    monkeypatch.setattr(A, "ESPERA_ESTADO_S", 1.0)
    A.avisar(cfg, "p1", "erro", motivo="A montagem da V1 parou.", estado="erro")
    time.sleep(1.8)
    assert enviados == []                                  # a transação voltou atrás (estado nunca virou "erro"): nada sai


def test_avisar_sem_assinatura_nem_tipo_conhecido_nao_faz_nada(cfg):
    assert A.avisar(cfg, "p1", "pronta") is False         # ninguém assinou: nem thread, nem arquivo
    assert not (cfg.dados / "segredos").exists()
    _, pub, auth = _navegador()
    A.salvar(cfg, FCM, _b64(pub), _b64(auth))
    assert A.avisar(cfg, "p1", "montando") is False       # estado intermediário não vira aviso
    assert A.avisar(cfg, "p1", "pronta", versao="v1") is True


def test_avisar_engole_qualquer_erro(cfg, monkeypatch):
    monkeypatch.setattr(A, "_arq_banco", lambda c: (_ for _ in ()).throw(RuntimeError("boom")))
    assert A.avisar(cfg, "p1", "erro") is False


def test_textos_curtos_sem_jargao():
    assert A.montar("precisa", "p9", "Reel do evento", "v3") == {
        "titulo": "O editor precisa de você", "corpo": "Reel do evento: a V3 ficou segurada na conferência",
        "url": "/projetos/p9", "tag": "p9"}
    e = A.montar("erro", "p9", "Reel do evento", motivo="A montagem da V1 parou e não vai tentar de novo.")
    assert e["titulo"] == "O editor parou" and e["corpo"] == "Reel do evento: a montagem da V1 parou e não vai tentar de novo."
    longo = A.montar("erro", "p9", "X", motivo="palavra " * 60)["corpo"]
    assert len(longo) < 130 and longo.endswith("…")


def test_pipeline_chama_o_aviso_nos_estados_finais(cfg, monkeypatch):
    from motor import pipeline
    chamadas = []
    monkeypatch.setattr(A, "avisar", lambda c, pid, tipo, **k: chamadas.append((pid, tipo, k)) or True)
    con = _projeto(cfg, estado="conferindo")
    pipeline.depois(con, {"etapa": "entrega", "projeto": "p1", "alvo": "v2"}, {})
    assert chamadas == [("p1", "pronta", {"versao": "v2", "estado": "entregue"})]
    chamadas.clear()
    pipeline.depois(con, {"etapa": "montagem", "projeto": "p1", "alvo": "v3"}, {})   # intermediário: nada
    assert chamadas == []


# ---------------- desligado ----------------
def test_sem_cryptography_ligado_false(cli, cfg, monkeypatch):
    import builtins
    original = builtins.__import__

    def sem_cripto(nome, *a, **k):                         # como numa imagem sem o extra [avisos]
        if nome == "cryptography" or nome.startswith("cryptography."):
            raise ModuleNotFoundError(f"No module named {nome!r}")
        return original(nome, *a, **k)
    monkeypatch.setattr(builtins, "__import__", sem_cripto)
    assert A._cripto() is None
    r = cli.get("/v1/avisos/chave")
    assert r.status_code == 200 and r.json() == {"ligado": False, "chave_publica": None}
    assert _assinar(cli).status_code == 503                 # sem cripto a rota recusa antes de gravar
    av = cli.get("/v1/saude").json()["avisos"]
    assert av["ligado"] is False and av["assinaturas"] == 0 and "criptografia" in av["motivo"]


def test_editor_avisos_0_desliga(cli, cfg, monkeypatch):
    monkeypatch.setenv("EDITOR_AVISOS", "0")
    assert cli.get("/v1/avisos/chave").json() == {"ligado": False, "chave_publica": None}
    assert _assinar(cli).status_code == 503
    assert cli.get("/v1/saude").json()["avisos"]["ligado"] is False


def test_saude_mostra_avisos(cli, cfg):
    assert cli.get("/v1/saude").json()["avisos"] == {"ligado": True, "assinaturas": 0}
    _assinar(cli)
    assert cli.get("/v1/saude").json()["avisos"] == {"ligado": True, "assinaturas": 1}


def test_dono_da_casa_recebe_aviso_de_todo_projeto():
    """09/12: o Marcos (dono da creat.MTT) recebe o aviso dos projetos do Ruan e do Xande; o Ruan não recebe o do Xande."""
    import inspect
    from motor import avisos_push as A
    assert A.DONO_DA_CASA == "marcos" and "DONO_DA_CASA" in inspect.getsource(A._todas)
    assert "casa=True" in inspect.getsource(A._processar) and "casa=True" not in inspect.getsource(A.enviar_teste)


def test_saude_diz_por_que_os_avisos_estao_desligados(monkeypatch):
    """09/12 (no ar): /saude dizia só ligado=false; a causa agora aparece, e falha do binário não derruba o motor."""
    import builtins
    from motor import avisos_push as A
    orig = builtins.__import__

    def quebra(nome, *a, **k):
        if nome.startswith("cryptography"):
            raise OSError("libssl ausente")
        return orig(nome, *a, **k)
    monkeypatch.setattr(builtins, "__import__", quebra)
    assert A._cripto() is None and "OSError: libssl ausente" in A.motivo_desligado()
    monkeypatch.setattr(builtins, "__import__", orig)
    monkeypatch.setenv("EDITOR_AVISOS", "0")
    assert "EDITOR_AVISOS=0" in A.motivo_desligado()
