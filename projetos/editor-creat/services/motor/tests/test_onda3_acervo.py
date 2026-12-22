"""Onda 3 (15/12), frente do acervo grande: o pacote chega ao servidor e o acervo cresce além das trilhas.

Antes: só entrava trilha ou efeito, um link por vez; o zip das 34 trilhas estava no Dropbox do dono com link privado (o servidor
não baixa) e não havia lugar para filtro de cor, textura, estilo de legenda nem b-roll. Estes testes provam: licença por tipo
(tipos novos só com Pexels, Pixabay, CC0 ou própria), ficha mínima conferida no arquivo, pacote que registra todos os tipos e
não duplica ao rodar de novo, rota em partes pelo R2 com a mesma autenticação e os mesmos limites do envio do material, e o
script local que sobe o zip pelo site com o cookie lido do arquivo e nunca mostrado. Sem rede: S3 falso e urlopen falso."""
from __future__ import annotations

import hashlib
import io
import json
import pathlib
import re
import subprocess
import urllib.error
import zipfile

import numpy as np
import pytest
from conversa_util import app_conversa, esperar  # noqa: F401
from motor import biblioteca as B
from motor import config
from motor.api import envio_r2 as ENV
from motor.provedores import envio_r2 as R2

LIC = {
    "propria": {"tipo": "propria", "fonte": "creat.MTT", "uso_comercial": True},
    "pexels": {"tipo": "livre", "fonte": "Pexels", "termos_url": "https://www.pexels.com/license/", "uso_comercial": True},
    "pixabay": {"tipo": "livre", "fonte": "Pixabay", "autor": "fulano", "uso_comercial": True},
    "cc0": {"tipo": "livre", "fonte": "Poly Haven", "atribuicao": "CC0 1.0", "uso_comercial": True},
}
COOKIE_SECRETO = "s3gr3d0-da-s3ss4o-que-nunca-aparece"


# ---------------------------------------------------------------- material sintético
def _sha(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _ff(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], check=True)


def _cube(p: pathlib.Path, n: int = 2, faltando: int = 0) -> pathlib.Path:
    linhas = [f"{r / (n - 1):.4f} {g / (n - 1):.4f} {b / (n - 1):.4f}" for b in range(n) for g in range(n) for r in range(n)]
    p.write_text("TITLE \"quente\"\n# comentario\nLUT_3D_SIZE %d\n" % n + "\n".join(linhas[: len(linhas) - faltando]) + "\n")
    return p


def _trilha(p: pathlib.Path, bpm: float = 120.0, dur: float = 12.0) -> pathlib.Path:
    import soundfile as sf
    sr = 48000
    x = np.zeros(int(dur * sr), np.float32)
    t = np.arange(int(0.05 * sr)) / sr
    clique = (np.sin(2 * np.pi * 120 * t) * np.exp(-t * 60)).astype(np.float32)
    k = 0.2
    while k + 0.05 < dur:
        x[int(k * sr):int(k * sr) + len(clique)] += clique
        k += 60.0 / bpm
    x += np.random.default_rng(1).normal(0, 0.003, len(x)).astype(np.float32)
    sf.write(p, np.stack([x, x], 1), sr)
    return p


@pytest.fixture(scope="module")
def midia(tmp_path_factory):
    d = tmp_path_factory.mktemp("midia")
    _ff("-f", "lavfi", "-i", "color=c=gray:s=720x1280", "-frames:v", "1", str(d / "grao.png"))
    _ff("-f", "lavfi", "-i", "color=c=gray:s=320x240", "-frames:v", "1", str(d / "pequena.png"))
    _ff("-f", "lavfi", "-i", "testsrc=size=720x1280:rate=24", "-t", "1.5", "-pix_fmt", "yuv420p", "-c:v", "mpeg4", str(d / "feira.mp4"))
    _trilha(d / "batida.wav")
    return d


def _pacote(pasta: pathlib.Path, midia: pathlib.Path, *, extra: list[dict] | None = None) -> pathlib.Path:
    """Pasta com indice.json e um item de cada tipo (trilha, lut, textura, legenda, broll), como o catalogador deixa."""
    import shutil
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "texturas").mkdir(exist_ok=True)
    shutil.copy(midia / "batida.wav", pasta / "batida.wav")
    shutil.copy(midia / "grao.png", pasta / "texturas" / "grao-fino.png")
    shutil.copy(midia / "feira.mp4", pasta / "feira.mp4")
    _cube(pasta / "quente.cube")
    (pasta / "cinetica-ambar.json").write_text(json.dumps({"modelo": "legenda_cinetica",
                                                           "props": {"tamanho": 96, "y": 0.74, "corChave": "#FFB000"}}))
    ind = {
        "versao": 3,
        "trilhas": [{"id": "batida-teste", "titulo": "Batida", "clima": "varejo", "energia": 4, "aceita": True, "arquivo": "batida.wav",
                     "sha256": _sha(pasta / "batida.wav"), "licenca": LIC["propria"]}],
        "luts": [{"id": "quente", "titulo": "Quente de fim de tarde", "clima": "acolhedor", "arquivo": "quente.cube",
                  "sha256": _sha(pasta / "quente.cube"), "licenca": LIC["propria"]}],
        "texturas": [{"id": "grao-fino", "titulo": "Grão fino", "categoria": "grao", "arquivo": "texturas/grao-fino.png",
                      "sha256": _sha(pasta / "texturas" / "grao-fino.png"), "licenca": LIC["cc0"]}],
        "legendas": [{"id": "cinetica-ambar", "titulo": "Cinética âmbar", "arquivo": "cinetica-ambar.json",
                      "sha256": _sha(pasta / "cinetica-ambar.json"), "licenca": LIC["propria"]}],
        "brolls": [{"id": "feira-livre", "titulo": "Feira livre", "tema": "frutas na banca", "lugar": "feira", "orientacao": "vertical",
                    "tags": ["fruta", "mercado"], "arquivo": "feira.mp4", "sha256": _sha(pasta / "feira.mp4"), "licenca": LIC["pexels"]}],
        "itens": extra or [],
    }
    (pasta / "indice.json").write_text(json.dumps(ind, ensure_ascii=False))
    return pasta


def _zipar(pasta: pathlib.Path, destino: pathlib.Path) -> pathlib.Path:
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_STORED) as z:
        for p in sorted(pasta.rglob("*")):
            if p.is_file():
                z.write(p, f"acervo/{p.relative_to(pasta).as_posix()}")
    return destino


def _arm(cfg):
    from motor.provedores import armazenamento_de
    return armazenamento_de(cfg)


# ---------------------------------------------------------------- licença por tipo
def test_licenca_dos_tipos_novos_so_pexels_pixabay_cc0_ou_propria():
    for nome, lic in LIC.items():
        assert B.origem_licenca(lic) == nome
        for tipo in B.TIPOS_ACERVO:
            assert B.problema_licenca_item(tipo, lic) is None, (tipo, nome)
    artlist = {"tipo": "comprada", "fonte": "Artlist", "uso_comercial": True}
    ia = {"tipo": "gerada_ia", "fonte": "fal", "uso_comercial": True}
    youtube = {"tipo": "livre", "fonte": "achei no YouTube", "uso_comercial": True}
    for lic in (artlist, ia, youtube):
        assert "Pexels, Pixabay, CC0 ou própria" in B.problema_licenca_item("broll", lic)
    assert B.problema_licenca_item("textura", None) == "sem licença registrada"
    assert "comercial" in B.problema_licenca_item("lut", {**LIC["pexels"], "uso_comercial": False})
    # trilha segue a regra de sempre (comprada e gerada por IA continuam valendo, como o Lyria com autorização do dono)
    assert B.problema_licenca_item("trilha", artlist) is None and B.problema_licenca_item("trilha", ia) is None


# ---------------------------------------------------------------- ficha mínima
def test_ficha_minima_de_cada_tipo_e_conferida_no_arquivo(tmp_path, midia):
    assert B.conferir_ficha("lut", _cube(tmp_path / "ok.cube", n=3), {}) == {"lut_dim": 3, "lut_tamanho": 3, "intensidade": 1.0}
    with pytest.raises(ValueError, match="incompleto"):
        B.conferir_ficha("lut", _cube(tmp_path / "meio.cube", n=3, faltando=2), {})
    with pytest.raises(ValueError, match=r"\.cube"):
        B.conferir_ficha("lut", midia / "grao.png", {})

    def leg(d):
        p = tmp_path / "leg.json"
        p.write_text(json.dumps(d))
        return p
    assert B.conferir_ficha("legenda", leg({"modelo": "legenda_cinema", "props": {"saida": "corte", "espaco": "0.2em", "veu": True}}),
                            {})["modelo"] == "legenda_cinema"
    with pytest.raises(ValueError, match="não existe no kit"):
        B.conferir_ficha("legenda", leg({"modelo": "legenda_neon", "props": {"y": 0.5}}), {})
    with pytest.raises(ValueError, match="não está no kit"):          # 22/12: `fonte` passou a existir, só com corte do kit
        B.conferir_ficha("legenda", leg({"modelo": "legenda", "props": {"fonte": "Inter"}}), {})
    with pytest.raises(ValueError, match="#rrggbb"):
        B.conferir_ficha("legenda", leg({"modelo": "legenda_letra", "props": {"cor": "amarelo"}}), {})
    with pytest.raises(ValueError, match="entre"):
        B.conferir_ficha("legenda", leg({"modelo": "legenda", "props": {"y": 1.7}}), {})

    tex = B.conferir_ficha("textura", midia / "grao.png", {"categoria": "vazamento_luz"})
    assert tex["mistura"] == "screen" and tex["midia"] == "imagem" and (tex["largura"], tex["altura"]) == (720, 1280)
    with pytest.raises(ValueError, match="categoria"):
        B.conferir_ficha("textura", midia / "grao.png", {"categoria": "glitter"})
    with pytest.raises(ValueError, match="pequena demais"):
        B.conferir_ficha("textura", midia / "pequena.png", {"categoria": "grao"})

    br = B.conferir_ficha("broll", midia / "feira.mp4", {"tema": "frutas", "lugar": "feira", "orientacao": "vertical"})
    assert br["orientacao"] == "vertical" and br["dur"] == pytest.approx(1.5, abs=0.1)
    with pytest.raises(ValueError, match="a ficha diz horizontal, mas o vídeo é vertical"):
        B.conferir_ficha("broll", midia / "feira.mp4", {"tema": "frutas", "lugar": "feira", "orientacao": "horizontal"})
    with pytest.raises(ValueError, match="falta tema"):
        B.conferir_ficha("broll", midia / "feira.mp4", {"lugar": "feira", "orientacao": "vertical"})


def test_tipo_desconhecido_nao_cai_mais_no_arquivo_de_efeitos(dados):
    cfg = config.carregar()
    with pytest.raises(ValueError, match="desconhecido"):
        B._gravar(cfg, "filtro", [{"id": "x"}])
    assert B.ler(cfg, "sfx") == []


# ---------------------------------------------------------------- pacote: registra todos os tipos e não duplica
def test_pacote_registra_todos_os_tipos_e_rodar_de_novo_nao_duplica(tmp_path, dados, midia):
    cfg = config.carregar()
    arm = _arm(cfg)
    ruim = tmp_path / "ruim"
    ruim.mkdir()
    import shutil
    shutil.copy(midia / "feira.mp4", ruim / "x.mp4")
    pasta = _pacote(tmp_path / "pac", midia, extra=[
        {"tipo": "broll", "id": "sem-licenca-boa", "tema": "rua", "lugar": "centro", "orientacao": "vertical", "arquivo": "feira.mp4",
         "sha256": _sha(midia / "feira.mp4"), "licenca": {"tipo": "comprada", "fonte": "Artlist", "uso_comercial": True}},
        {"tipo": "lut", "id": "sha-errado", "arquivo": "quente.cube", "sha256": "0" * 64, "licenca": LIC["propria"]},
        {"tipo": "textura", "id": "fora-do-pacote", "categoria": "grao", "arquivo": "../ruim/x.mp4", "sha256": "1" * 64,
         "licenca": LIC["cc0"]},
        {"tipo": "broll", "id": "deitado", "tema": "rua", "lugar": "centro", "orientacao": "horizontal", "arquivo": "feira.mp4",
         "sha256": _sha(midia / "feira.mp4"), "licenca": LIC["pixabay"]},
    ])
    r1 = B.registrar_pacote(cfg, arm, pasta)
    assert sorted(r1["novos"]) == ["broll feira-livre", "legenda cinetica-ambar", "lut quente", "textura grao-fino", "trilha batida-teste"]
    fora = "\n".join(r1["fora"])
    assert "sem-licenca-boa: licença de broll só entra se for Pexels" in fora and "sha-errado: o arquivo não é o da ficha" in fora
    assert "fora-do-pacote: nome de arquivo inválido" in fora and "deitado: a ficha diz horizontal" in fora
    assert r1["por_tipo"] == {"trilha": 1, "lut": 1, "textura": 1, "legenda": 1, "broll": 1}

    lst = B.listar(cfg, arm)
    assert [i["id"] for i in lst["luts"]] == ["quente"] and lst["luts"][0]["pode_usar"] is True
    assert lst["texturas"][0]["categoria"] == "grao" and lst["texturas"][0]["licenca"]["origem"] == "cc0"
    assert lst["legendas"][0]["props"] == {"tamanho": 96, "y": 0.74, "corChave": "#FFB000"}
    assert lst["brolls"][0]["lugar"] == "feira" and lst["brolls"][0]["licenca"]["origem"] == "pexels"
    assert [t["id"] for t in lst["trilhas"]] == ["batida-teste"]
    assert arm.existe("biblioteca/texturas/grao-fino.png") and arm.existe("biblioteca/brolls/feira-livre.mp4")
    assert [i["id"] for i in B.acervo_valido(cfg, "broll", arm)[0]] == ["feira-livre"]

    r2 = B.registrar_pacote(cfg, arm, pasta)                       # o mesmo pacote de novo: nada duplica, nada é refeito
    assert r2["novos"] == [] and r2["atualizados"] == [] and len(r2["iguais"]) == 5
    for tipo in B.TIPOS_PACOTE:
        assert len(B.ler(cfg, tipo)) == 1, tipo

    _cube(pasta / "quente.cube", n=3)                              # o filtro mudou: substitui, não duplica
    ind = json.loads((pasta / "indice.json").read_text())
    ind["luts"][0]["sha256"] = _sha(pasta / "quente.cube")
    (pasta / "indice.json").write_text(json.dumps(ind))
    r3 = B.registrar_pacote(cfg, arm, pasta)
    assert r3["atualizados"] == ["lut quente"] and len(r3["iguais"]) == 4
    assert [i["lut_tamanho"] for i in B.ler(cfg, "lut")] == [3]


def test_zip_suspeito_ou_sem_indice_e_recusado(tmp_path):
    ruim = tmp_path / "ruim.zip"
    with zipfile.ZipFile(ruim, "w") as z:
        z.writestr("../fora.txt", "x")
    with pytest.raises(ValueError, match="caminho suspeito"):
        B.extrair_pacote(ruim, tmp_path / "a")
    vazio = tmp_path / "vazio.zip"
    with zipfile.ZipFile(vazio, "w") as z:
        z.writestr("leia.txt", "x")
    with pytest.raises(ValueError, match="indice.json"):
        B.extrair_pacote(vazio, tmp_path / "b")
    (tmp_path / "naozip.zip").write_bytes(b"isto nao e zip")
    with pytest.raises(ValueError, match="não é um zip"):
        B.extrair_pacote(tmp_path / "naozip.zip", tmp_path / "c")


# ---------------------------------------------------------------- rota em partes pelo R2
class S3Multipart:
    """O mínimo do S3 com multipart de verdade: as partes chegam por PUT na URL pré-assinada e o fechamento junta os bytes."""

    def __init__(self):
        self.obj, self.envios, self.apagados = {}, {}, []

    def create_multipart_upload(self, Bucket, Key, ContentType=None):
        uid = f"up{len(self.envios) + 1}"
        self.envios[uid] = {"chave": Key, "partes": {}}
        return {"UploadId": uid}

    def generate_presigned_url(self, op, Params, ExpiresIn):
        return f"https://r2.teste/{Params['Key']}?uploadId={Params['UploadId']}&partNumber={Params['PartNumber']}"

    def receber_put(self, url: str, dados: bytes) -> str:
        uid = re.search(r"uploadId=([^&]+)", url).group(1)
        n = int(re.search(r"partNumber=(\d+)", url).group(1))
        etag = '"' + hashlib.md5(dados).hexdigest() + '"'
        self.envios[uid]["partes"][n] = (etag, dados)
        return etag

    def list_parts(self, Bucket, Key, UploadId, PartNumberMarker=0, MaxParts=1000):
        ps = self.envios[UploadId]["partes"]
        return {"Parts": [{"PartNumber": n, "ETag": e, "Size": len(b)} for n, (e, b) in sorted(ps.items())], "IsTruncated": False}

    def complete_multipart_upload(self, Bucket, Key, UploadId, MultipartUpload):
        ps = self.envios[UploadId]["partes"]
        corpo = b""
        for p in MultipartUpload["Parts"]:
            etag, dados = ps[p["PartNumber"]]
            assert etag == p["ETag"]
            corpo += dados
        self.obj[Key] = corpo

    def abort_multipart_upload(self, **k):
        self.envios.pop(k["UploadId"], None)

    def head_object(self, Bucket, Key):
        return {"ContentLength": len(self.obj[Key])}

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.obj[Key])}

    def delete_object(self, Bucket, Key):
        self.obj.pop(Key, None)
        self.apagados.append(Key)

    def get_bucket_cors(self, **k):
        return {"CORSRules": []}

    def put_bucket_cors(self, **k):
        pass


@pytest.fixture()
def s3m(monkeypatch):
    f = S3Multipart()
    monkeypatch.setattr(R2, "_CORS", {"feito": False, "negado": False})
    monkeypatch.setattr(R2, "ligado", lambda: True)
    monkeypatch.setattr(ENV, "_s3", lambda: R2.EnvioR2(cliente=f, bucket="bucket-teste"))
    monkeypatch.setattr(R2, "tamanho_da_parte", lambda total, pedido=None: 256 * 1024)   # zip pequeno em várias partes
    return f


def _subir_zip(c, s3m, zip_arq: pathlib.Path) -> str:
    tam = zip_arq.stat().st_size
    r = c.post("/v1/biblioteca/acervo/envio/iniciar", json={"nome": zip_arq.name, "tamanho": tam})
    assert r.status_code == 201, r.text
    d = r.json()
    dados = zip_arq.read_bytes()
    pb = d["parte_bytes"]
    assert len(d["partes"]) == -(-tam // pb) >= 2
    partes = [{"n": p["n"], "etag": s3m.receber_put(p["url"], dados[(p["n"] - 1) * pb:p["n"] * pb])} for p in d["partes"]]
    sessao = d["sessao"]
    assert c.post(f"/v1/biblioteca/acervo/envio/{sessao}/concluir", json={"partes": partes[:-1]}).status_code == 422
    r = c.post(f"/v1/biblioteca/acervo/envio/{sessao}/concluir", json={"partes": partes})
    assert r.status_code == 202 and r.json()["estado"] in ("registrando", "pronto")
    return sessao


def _esperar_pronto(c, sessao):
    return esperar(lambda: (lambda d: d if d["estado"] in ("pronto", "erro") else None)(
        c.get(f"/v1/biblioteca/acervo/envio/{sessao}").json()), timeout=60)


def test_rota_recebe_o_pacote_em_partes_registra_e_repetir_nao_duplica(app_conversa, s3m, tmp_path, midia):
    zip_arq = _zipar(_pacote(tmp_path / "pac", midia), tmp_path / "acervo-teste.zip")
    with app_conversa() as c:
        assert c.post("/v1/biblioteca/acervo/envio/iniciar", json={"nome": "acervo.mp4", "tamanho": 10}).status_code == 422
        assert c.post("/v1/biblioteca/acervo/envio/iniciar",
                      json={"nome": "acervo.zip", "tamanho": R2.MAX_BYTES + 1}).status_code == 422     # mesmo limite do material
        sessao = _subir_zip(c, s3m, zip_arq)
        d = _esperar_pronto(c, sessao)
        assert d["estado"] == "pronto", d
        assert len(d["resultado"]["novos"]) == 5 and d["resultado"]["fora"] == []
        # o zip não fica ocupando o R2; a limpeza vem logo DEPOIS do «pronto», na mesma thread (22/12: com a máquina cheia, o teste
        # olhava entre os dois)
        assert esperar(lambda: f"envio/acervo/{sessao}.zip" in s3m.apagados, timeout=20)
        again = c.post(f"/v1/biblioteca/acervo/envio/{sessao}/concluir", json={"partes": [{"n": 1, "etag": "x"}]})
        assert again.status_code == 202 and again.json()["estado"] == "pronto"   # resposta perdida: repete sem refazer
        lst = c.get("/v1/biblioteca").json()
        assert {k: len(lst[k]) for k in ("trilhas", "luts", "texturas", "legendas", "brolls")} == \
            {"trilhas": 1, "luts": 1, "texturas": 1, "legendas": 1, "brolls": 1}

        d2 = _esperar_pronto(c, _subir_zip(c, s3m, zip_arq))                      # o mesmo zip outra vez
        assert d2["resultado"]["novos"] == [] and len(d2["resultado"]["iguais"]) == 5
        lst = c.get("/v1/biblioteca").json()
        assert sum(len(lst[k]) for k in ("trilhas", "luts", "texturas", "legendas", "brolls")) == 5
        assert c.post("/v1/biblioteca/broll/feira-livre/retirar").json() == {"retirado": "feira-livre"}
        assert c.get("/v1/biblioteca/acervo/envio/a_0000000000000000").status_code == 404


def test_rota_sem_r2_nao_quebra_e_tem_a_mesma_autenticacao_do_motor(app_conversa, monkeypatch):
    monkeypatch.setattr(R2, "ligado", lambda: False)
    with app_conversa() as c:
        r = c.post("/v1/biblioteca/acervo/envio/iniciar", json={"nome": "a.zip", "tamanho": 100})
        assert r.status_code == 200 and r.json()["ligado"] is False
    monkeypatch.setenv("MOTOR_TOKEN", "token-de-teste")
    with app_conversa() as c:
        assert c.post("/v1/biblioteca/acervo/envio/iniciar", json={"nome": "a.zip", "tamanho": 100}).status_code == 401
        assert c.post("/v1/biblioteca/acervo/envio/iniciar", json={"nome": "a.zip", "tamanho": 100},
                      headers={"Authorization": "Bearer token-de-teste"}).status_code == 200


# ---------------------------------------------------------------- script local: sobe pelo site com o cookie do arquivo
def _jar(p: pathlib.Path) -> pathlib.Path:
    p.write_text("# Netscape HTTP Cookie File\n# by teste\n\n"
                 f"#HttpOnly_site.teste\tFALSE\t/\tTRUE\t0\tec_sessao\t{COOKIE_SECRETO}\n"
                 "outro.site\tFALSE\t/\tTRUE\t0\tec_sessao\tnao-e-deste-site\n"
                 "site.teste\tFALSE\t/\tTRUE\t1000\tvelho\tvencido\n")
    return p


def test_cookie_lido_do_arquivo_so_do_site_e_nunca_no_erro(tmp_path):
    from motor.ferramentas import acervo_enviar as AE
    assert AE.ler_cookie(_jar(tmp_path / "cj.txt"), "site.teste", agora=5000) == f"ec_sessao={COOKIE_SECRETO}"
    with pytest.raises(AE.ErroEnvio) as e:
        AE.ler_cookie(tmp_path / "cj.txt", "outro.lugar", agora=5000)
    assert COOKIE_SECRETO not in str(e.value) and "nao-e-deste-site" not in str(e.value)
    t = AE.Transporte("https://site.teste", f"ec_sessao={COOKIE_SECRETO}")
    assert COOKIE_SECRETO not in repr(t)


class _Resp:
    def __init__(self, status, corpo=b"", headers=None):
        self.status, self._corpo, self.headers = status, corpo, headers or {}

    def read(self):
        return self._corpo

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_script_sobe_o_zip_pelo_site_em_partes_e_nao_mostra_o_cookie(app_conversa, s3m, tmp_path, midia, monkeypatch, capsys):
    from motor.ferramentas import acervo_enviar as AE
    zip_arq = _zipar(_pacote(tmp_path / "pac", midia), tmp_path / "acervo-teste.zip")
    jar = _jar(tmp_path / "cj.txt")
    chamadas = {"site": 0, "r2": 0}
    with app_conversa() as c:
        def urlopen_falso(req, timeout=None):
            url = req.full_url
            if url.startswith("https://r2.teste/"):                   # parte direto no R2, sem cookie
                assert req.get_header("Cookie") is None
                chamadas["r2"] += 1
                return _Resp(200, b"", {"ETag": s3m.receber_put(url, req.data)})
            assert url.startswith("https://site.teste/api/motor/v1/"), url
            if req.get_header("Cookie") != f"ec_sessao={COOKIE_SECRETO}":   # o proxy do site barra sem a sessão
                raise urllib.error.HTTPError(url, 401, "x", {}, io.BytesIO(b'{"detail": "entre com a senha de novo"}'))
            chamadas["site"] += 1
            caminho = url.split("/api/motor", 1)[1]
            corpo = json.loads(req.data) if req.data else None
            r = c.request(req.get_method(), caminho, json=corpo)
            if r.status_code >= 400:
                raise urllib.error.HTTPError(url, r.status_code, "x", {}, io.BytesIO(r.content))
            return _Resp(r.status_code, r.content)

        monkeypatch.setattr(AE.urllib.request, "urlopen", urlopen_falso)
        monkeypatch.setattr(AE.time, "sleep", lambda s: None)
        linhas: list[str] = []
        assert AE.main([str(zip_arq), "--seco"], saida=linhas.append) == 0          # a seco: confere aqui, não toca a rede
        assert chamadas == {"site": 0, "r2": 0} and '"broll": 1' in linhas[-2]

        rc = AE.main([str(zip_arq), "--site", "https://site.teste", "--cookies", str(jar)], saida=linhas.append)
        assert rc == 0, linhas
        fim = json.loads(linhas[-1])
        assert fim["estado"] == "pronto" and fim["novos"] == 5 and fim["fora"] == []
        assert chamadas["r2"] >= 2 and chamadas["site"] >= 3
        assert not zip_arq.with_name(zip_arq.name + ".envio.json").exists()       # andamento apagado no fim

        rc = AE.main([str(zip_arq), "--site", "https://site.teste", "--cookies", str(jar)], saida=linhas.append)
        assert rc == 0 and json.loads(linhas[-1])["iguais"] == 5 and json.loads(linhas[-1])["novos"] == 0

        ruim = tmp_path / "ruim.txt"
        ruim.write_text("site.teste\tFALSE\t/\tTRUE\t0\tec_sessao\toutro-valor\n")
        assert AE.main([str(zip_arq), "--site", "https://site.teste", "--cookies", str(ruim)], saida=linhas.append) == 2
        assert "entre com a senha de novo" in linhas[-1]
    tudo = "\n".join(linhas) + capsys.readouterr().out
    assert COOKIE_SECRETO not in tudo and "outro-valor" not in tudo
