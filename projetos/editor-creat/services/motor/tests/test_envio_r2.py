"""Envio direto ao R2 (28/11): rotas com um S3 falso e download paralelo com servidor HTTP local que aceita Range e cai no meio."""
import http.server
import json
import os
import threading

import pytest
from conversa_util import app_conversa, con, novo_projeto  # noqa: F401
from motor import baixar_paralelo
from motor.api import envio_r2 as API
from motor.provedores import envio_r2 as R2


class S3Falso:
    def __init__(self):
        self.partes, self.fechado, self.abortado, self.tam = {}, None, False, 0

    def create_multipart_upload(self, **k):
        self.chave = k["Key"]
        return {"UploadId": "up1"}

    def generate_presigned_url(self, op, Params, ExpiresIn):
        return f"https://r2.exemplo/{op}/{Params['Key']}?n={Params.get('PartNumber', 0)}"

    def list_parts(self, **k):
        return {"Parts": [{"PartNumber": n, "ETag": e, "Size": 1} for n, e in sorted(self.partes.items())], "IsTruncated": False}

    def complete_multipart_upload(self, **k):
        self.fechado = k["MultipartUpload"]["Parts"]

    def abort_multipart_upload(self, **k):
        self.abortado = True

    def head_object(self, **k):
        return {"ContentLength": self.tam}

    cors = None
    cors_gravacoes = 0

    def get_bucket_cors(self, **k):
        if self.cors is None:
            raise _erro_boto("NoSuchCORSConfiguration")
        return {"CORSRules": self.cors}

    def put_bucket_cors(self, **k):
        self.cors_gravacoes += 1
        self.cors = k["CORSConfiguration"]["CORSRules"]


def _erro_boto(codigo):
    from botocore.exceptions import ClientError
    return ClientError({"Error": {"Code": codigo, "Message": codigo}}, "op")


@pytest.fixture(autouse=True)
def _cors_zerado(monkeypatch):
    monkeypatch.setattr(R2, "_CORS", {"feito": False, "negado": False})


@pytest.fixture()
def s3(monkeypatch):
    f = S3Falso()
    monkeypatch.setattr(R2, "ligado", lambda: True)
    monkeypatch.setattr(API, "_s3", lambda: R2.EnvioR2(cliente=f, bucket="bucket-teste"))
    return f


def test_parte_adaptativa_multiplo_de_1mib_e_no_maximo_9000():
    g = 1 << 30
    assert R2.tamanho_da_parte(5 * g) == 64 * (1 << 20)
    assert R2.tamanho_da_parte(10 * g) == 100 * (1 << 20)
    for total in (1, 5 * g, 10 * g, 59 * g):
        parte = R2.tamanho_da_parte(total)
        assert parte % (1 << 20) == 0 and -(-total // parte) <= R2.MAX_PARTES


def test_sem_r2_o_iniciar_responde_200_sem_erro(app_conversa, monkeypatch):
    monkeypatch.setattr(R2, "ligado", lambda: False)
    with app_conversa() as c:
        pid = novo_projeto(c)
        r = c.post(f"/v1/projetos/{pid}/envio/iniciar", json={"nome": "a.mov", "tamanho": 100})
        assert r.status_code == 200 and r.json()["ligado"] is False


def test_fluxo_completo_iniciar_retomar_reassinar_concluir(app_conversa, s3):
    with app_conversa() as c:
        pid = novo_projeto(c)
        total = 150 * (1 << 20)
        r = c.post(f"/v1/projetos/{pid}/envio/iniciar", json={"nome": "Vídeo 27-11.MOV", "tamanho": total})
        assert r.status_code == 201
        d = r.json()
        assert d["parte_bytes"] == 64 * (1 << 20) and [p["n"] for p in d["partes"]] == [1, 2, 3] and d["paralelas"] == R2.PARALELAS
        assert d["chave"].startswith(f"envio/{pid}/e_") and d["chave"].endswith(".mov")
        sessao = d["arquivo_id"]
        assert c.post(f"/v1/projetos/{pid}/envio/iniciar", json={"nome": "x.exe", "tamanho": 10}).status_code == 422
        s3.partes = {1: '"a1"', 2: '"a2"'}
        est = c.get(f"/v1/projetos/{pid}/envio/{sessao}").json()
        assert [p["n"] for p in est["enviadas"]] == [1, 2] and est["parte_bytes"] == d["parte_bytes"]
        assert [p["n"] for p in c.post(f"/v1/projetos/{pid}/envio/{sessao}/partes", json={"de": 3, "ate": 3}).json()["partes"]] == [3]
        assert c.post(f"/v1/projetos/{pid}/envio/{sessao}/partes", json={"de": 1, "ate": 9}).status_code == 422
        faltando = c.post(f"/v1/projetos/{pid}/envio/{sessao}/concluir", json={"partes": [{"n": 1, "etag": "a"}, {"n": 2, "etag": "b"}]})
        assert faltando.status_code == 422
        s3.tam = total - 1
        todas = {"partes": [{"n": 1, "etag": '"a1"'}, {"n": 2, "etag": '"a2"'}, {"n": 3, "etag": '"a3"'}]}
        assert c.post(f"/v1/projetos/{pid}/envio/{sessao}/concluir", json=todas).status_code == 409      # tamanho não bate: nada é registrado
        k = con()
        assert k.execute("SELECT COUNT(*) n FROM arquivos WHERE projeto=?", (pid,)).fetchone()["n"] == 0
        k.close()
        s3.tam = total
        ok = c.post(f"/v1/projetos/{pid}/envio/{sessao}/concluir", json=todas)
        assert ok.status_code == 202 and ok.json()["arquivo_id"] == "a001"
        assert [p["PartNumber"] for p in s3.fechado] == [1, 2, 3]
        k = con()
        j = k.execute("SELECT entrada FROM jobs WHERE projeto=? AND etapa='ingest'", (pid,)).fetchone()
        assert json.loads(j["entrada"]) == {"r2": {"chave": d["chave"]}}
        k.close()
        est = c.get(f"/v1/projetos/{pid}/envio/{sessao}").json()                                         # sessão marcada como concluída
        assert est["estado"] == "concluido" and est["arquivo_id"] == "a001"
        de_novo = c.post(f"/v1/projetos/{pid}/envio/{sessao}/concluir", json=todas)                     # resposta perdida: repete sem duplicar
        assert de_novo.status_code == 202 and de_novo.json()["arquivo_id"] == "a001"
        k = con()
        assert k.execute("SELECT COUNT(*) n FROM arquivos WHERE projeto=?", (pid,)).fetchone()["n"] == 1
        k.close()
        assert c.post(f"/v1/projetos/{pid}/envio/{sessao}/partes", json={"de": 1, "ate": 1}).status_code == 409
        assert c.delete(f"/v1/projetos/{pid}/envio/{sessao}").json()["abortado"] is False                 # não aborta o que já é arquivo
        assert c.get(f"/v1/projetos/{pid}/envio/{sessao}").status_code == 404


def test_abortar_limpa_a_sessao(app_conversa, s3):
    with app_conversa() as c:
        pid = novo_projeto(c)
        sessao = c.post(f"/v1/projetos/{pid}/envio/iniciar", json={"nome": "a.mp4", "tamanho": 10}).json()["arquivo_id"]
        assert c.delete(f"/v1/projetos/{pid}/envio/{sessao}").json() == {"abortado": True} and s3.abortado
        assert c.delete(f"/v1/projetos/{pid}/envio/{sessao}").status_code == 404


def test_celular_pede_parte_menor_e_menos_paralelas(app_conversa, s3):
    mib = 1 << 20
    assert R2.tamanho_da_parte(10 * (1 << 30), 16) == 16 * mib
    assert R2.tamanho_da_parte(100 * mib, 1) == R2.PARTE_PEDIDO_MIN >= 5 * mib        # nunca abaixo do mínimo do S3/R2
    assert R2.tamanho_da_parte(100 * mib, 500) == R2.PARTE_MAX
    assert R2.tamanho_da_parte(59 * (1 << 30), 8) * R2.MAX_PARTES >= 59 * (1 << 30)    # o teto de 9000 partes continua valendo
    with app_conversa() as c:
        pid = novo_projeto(c)
        d = c.post(f"/v1/projetos/{pid}/envio/iniciar", json={"nome": "a.mov", "tamanho": 40 * mib, "parte_mb": 16, "paralelas": 2}).json()
        assert d["parte_bytes"] == 16 * mib and d["paralelas"] == 2 and [p["n"] for p in d["partes"]] == [1, 2, 3]
        assert c.get(f"/v1/projetos/{pid}/envio/{d['arquivo_id']}").json()["parte_bytes"] == 16 * mib   # a retomada usa a mesma parte
        d = c.post(f"/v1/projetos/{pid}/envio/iniciar", json={"nome": "b.mov", "tamanho": 10, "paralelas": 50})
        assert d.status_code == 422                                                                    # paralelas fora do limite
        d = c.post(f"/v1/projetos/{pid}/envio/iniciar", json={"nome": "b.mov", "tamanho": 10}).json()
        assert d["paralelas"] == R2.PARALELAS and d["parte_bytes"] == R2.PARTE_MIN


@pytest.mark.parametrize("estado", ["dirigindo", "montando", "pronto"])
def test_projeto_que_nao_recebe_material_recusa_com_a_regra_do_tus(app_conversa, s3, estado):
    with app_conversa() as c:
        pid = novo_projeto(c, estado=estado)
        r = c.post(f"/v1/projetos/{pid}/envio/iniciar", json={"nome": "a.mov", "tamanho": 100})
        assert r.status_code == 409 and "nova versão" in r.json()["detail"]
        assert c.post("/v1/projetos/p_naoexiste1/envio/iniciar", json={"nome": "a.mov", "tamanho": 100}).status_code == 404


def test_edicao_comecou_no_meio_do_envio_o_concluir_recusa_e_aborta(app_conversa, s3):
    with app_conversa() as c:
        pid = novo_projeto(c, estado="lendo")
        d = c.post(f"/v1/projetos/{pid}/envio/iniciar", json={"nome": "a.mov", "tamanho": 10}).json()
        k = con()
        k.execute("UPDATE projetos SET estado='dirigindo' WHERE id=?", (pid,))
        k.close()
        r = c.post(f"/v1/projetos/{pid}/envio/{d['arquivo_id']}/concluir", json={"partes": [{"n": 1, "etag": '"x"'}]})
        assert r.status_code == 409 and "nova versão" in r.json()["detail"] and s3.abortado and s3.fechado is None
        assert c.get(f"/v1/projetos/{pid}/envio/{d['arquivo_id']}").status_code == 404


def test_imagem_pdf_e_svg_nao_entram_pelo_r2_porque_o_ingest_nao_le(app_conversa, s3):
    with app_conversa() as c:
        pid = novo_projeto(c)
        for nome in ("logo.svg", "logo.pdf", "foto.jpg", "foto.png", "foto.heic", "foto.webp"):
            assert c.post(f"/v1/projetos/{pid}/envio/iniciar", json={"nome": nome, "tamanho": 10}).status_code == 422


# ---------------- CORS do bucket (09/12: sem ele o PUT do navegador era bloqueado e a tela ficava em 0%) ----------------
def test_garantir_cors_grava_uma_vez_e_mantem_as_outras_regras(monkeypatch):
    monkeypatch.delenv("EDITOR_ORIGEM_SITE", raising=False)
    f = S3Falso()
    f.cors = [{"ID": "backup", "AllowedOrigins": ["https://outro"], "AllowedMethods": ["GET"]}]
    assert R2.garantir_cors(f, "b") is True and R2.garantir_cors(f, "b") is True
    assert f.cors_gravacoes == 1                                                            # uma vez por processo
    regra = next(r for r in f.cors if r["ID"] == "editor-envio-direto")
    assert regra["AllowedOrigins"] == [R2.ORIGEM_PADRAO, "http://localhost:3000"]
    assert sorted(regra["AllowedMethods"]) == ["GET", "HEAD", "PUT"] and regra["AllowedHeaders"] == ["*"]
    assert regra["ExposeHeaders"] == ["ETag"] and regra["MaxAgeSeconds"] == 3600
    assert any(r["ID"] == "backup" for r in f.cors)                                         # não apaga regra de outro uso
    monkeypatch.setattr(R2, "_CORS", {"feito": False, "negado": False})                     # processo novo: regra já está lá
    assert R2.garantir_cors(f, "b") is True and f.cors_gravacoes == 1


def test_garantir_cors_usa_a_origem_do_site_e_bucket_sem_regra(monkeypatch):
    monkeypatch.setenv("EDITOR_ORIGEM_SITE", "https://editor.creatmtt.com.br/, https://outra.app")
    f = S3Falso()
    assert R2.garantir_cors(f, "b") is True
    assert f.cors[0]["AllowedOrigins"] == ["https://editor.creatmtt.com.br", "https://outra.app", "http://localhost:3000"]


def test_garantir_cors_sem_permissao_avisa_e_nao_quebra_o_envio(app_conversa, s3, monkeypatch, caplog):
    def negado(**k):
        raise _erro_boto("AccessDenied")
    monkeypatch.setattr(s3, "get_bucket_cors", negado, raising=False)
    monkeypatch.setattr(s3, "put_bucket_cors", negado, raising=False)
    with app_conversa() as c:
        pid = novo_projeto(c)
        with caplog.at_level("WARNING", logger="motor.envio_r2"):
            r = c.post(f"/v1/projetos/{pid}/envio/iniciar", json={"nome": "a.mov", "tamanho": 10})
            assert r.status_code == 201 and r.json()["partes"]                              # o envio segue
        assert R2._CORS["negado"] is True and "sem permissão" in caplog.text
        chamadas = []
        monkeypatch.setattr(s3, "put_bucket_cors", lambda **k: chamadas.append(k), raising=False)
        assert c.post(f"/v1/projetos/{pid}/envio/iniciar", json={"nome": "b.mov", "tamanho": 10}).status_code == 201
        assert chamadas == []                                                               # guardou a recusa: não insiste


def test_iniciar_garante_o_cors_antes_de_devolver_as_urls(app_conversa, s3):
    with app_conversa() as c:
        pid = novo_projeto(c)
        assert c.post(f"/v1/projetos/{pid}/envio/iniciar", json={"nome": "a.mov", "tamanho": 10}).status_code == 201
        assert s3.cors_gravacoes == 1 and s3.cors[0]["ExposeHeaders"] == ["ETag"]
        assert c.post(f"/v1/projetos/{pid}/envio/iniciar", json={"nome": "b.mov", "tamanho": 10}).status_code == 201
        assert s3.cors_gravacoes == 1


def test_erro_passageiro_no_cors_tenta_de_novo_no_proximo_envio():
    f = S3Falso()
    def caiu(**k):
        raise _erro_boto("InternalError")
    f.put_bucket_cors = caiu
    assert R2.garantir_cors(f, "b") is False and not R2._CORS["negado"]
    del f.put_bucket_cors
    assert R2.garantir_cors(f, "b") is True


# ---------------- download paralelo ----------------
class _Servidor(http.server.BaseHTTPRequestHandler):
    dados = b""
    quedas = 0
    sem_range = False

    def log_message(self, *a):
        pass

    def do_GET(self):
        r = self.headers.get("Range")
        if not r or self.sem_range:
            self.send_response(200)
            self.send_header("Content-Length", str(len(self.dados)))
            self.end_headers()
            self.wfile.write(self.dados)
            return
        ini, fim = (int(x) for x in r.split("=")[1].split("-"))
        fim = min(fim, len(self.dados) - 1)
        if _Servidor.quedas > 0 and ini > 0:
            _Servidor.quedas -= 1
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {ini}-{fim}/{len(self.dados)}")
            self.send_header("Content-Length", str(fim - ini + 1))
            self.end_headers()
            self.wfile.write(self.dados[ini:ini + 10])            # cai no meio da parte
            self.connection.close()
            return
        self.send_response(206)
        self.send_header("Content-Range", f"bytes {ini}-{fim}/{len(self.dados)}")
        self.send_header("Content-Length", str(fim - ini + 1))
        self.end_headers()
        self.wfile.write(self.dados[ini:fim + 1])


@pytest.fixture()
def servidor():
    _Servidor.dados = os.urandom(3 * (1 << 20) + 12345)
    _Servidor.quedas, _Servidor.sem_range = 0, False
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Servidor)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_address[1]}/f"
    s.shutdown()


def test_baixar_paralelo_igual_ao_original_mesmo_com_queda_no_meio(tmp_path, servidor):
    _Servidor.quedas = 2
    feitos = []
    n = baixar_paralelo.baixar(servidor, tmp_path / "x" / "orig", conexoes=4, parte=1 << 20, progresso=lambda f, t: feitos.append((f, t)))
    assert n == len(_Servidor.dados) and (tmp_path / "x" / "orig").read_bytes() == _Servidor.dados
    assert feitos[-1] == (n, n) and not (tmp_path / "x" / "orig.partes").exists()


def test_baixar_sem_range_cai_no_download_simples(tmp_path, servidor):
    _Servidor.sem_range = True
    assert baixar_paralelo.baixar(servidor, tmp_path / "orig") == len(_Servidor.dados)
    assert (tmp_path / "orig").read_bytes() == _Servidor.dados


def test_ingest_traz_o_original_do_r2_em_varias_conexoes_e_le(dados, monkeypatch, tmp_path, servidor):
    """Ponta a ponta: arquivo registrado com entrada r2 -> o ingest baixa do 'R2' (servidor local com Range), grava no volume e lê."""
    import subprocess
    from motor import banco, config, importar, worker
    from motor.provedores import armazenamento_de
    monkeypatch.setenv("EDITOR_MODELOS_BAIXAR", "0")
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado) VALUES ('p1','t',?,?)", (banco.agora_iso(), banco.agora_iso()))
    video = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=320x240:r=30:d=3", "-f", "lavfi", "-i", "sine=f=440:d=3",
                    "-c:v", "libx264", "-g", "30", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(video)], check=True)
    _Servidor.dados = video.read_bytes()

    class R2Falso:
        def __init__(self, *a, **k):
            pass

        def url_leitura(self, chave):
            assert chave == "envio/p1/e_abc.mp4"
            return servidor
    monkeypatch.setattr("motor.provedores.envio_r2.EnvioR2", R2Falso)
    importar.registrar_arquivo(con, "p1", "c.mp4", None, len(_Servidor.dados), entrada={"r2": {"chave": "envio/p1/e_abc.mp4"}}, ext=".mp4")
    worker.main(["--ate-ocioso", "--etapas", "ingest"])
    arm = armazenamento_de(cfg)
    assert arm.existe("entrada/p1/a001.mp4") and arm.tamanho("entrada/p1/a001.mp4") == len(_Servidor.dados)
    ing = arm.ler_json("derivados/p1/a001/ingest.json")
    assert ing["derivados"]["quadros_chave"], "o ingest leu o vídeo que veio do R2"
