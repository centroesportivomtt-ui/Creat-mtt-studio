"""10/12 (pedido do dono): o filme entregue cai sozinho na pasta do Dropbox dele, por uma solicitação de arquivos."""
import json
import pathlib

import pytest

from motor import backup, banco, config, pipeline
from motor.etapas import Contexto, ErroDefinitivo, obter

URL = "https://www.dropbox.com/request/abcdEFGH1234ijkl"


@pytest.fixture()
def con(dados):
    c = banco.conectar(config.carregar().banco)
    yield c
    c.close()


def _projeto(con, dados_proj=None, nome="A Linha Que Vira Filme — versão ação"):
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, estado, tipo_video, criado, atualizado, dados) VALUES (?,?,?,?,?,?,?)",
                ("p1", nome, "entregue", None, t, t, json.dumps(dados_proj or {})))


class _Arm:
    def __init__(self, raiz: pathlib.Path):
        self.raiz = raiz

    def existe(self, k):
        return (self.raiz / k).exists()

    def caminho_local(self, k):
        return self.raiz / k


def _ctx(con, tmp_path, versao="v19", entrada=None):
    arm = _Arm(tmp_path / "arm")
    base = tmp_path / "arm" / "saidas" / "p1" / versao
    base.mkdir(parents=True)
    (base / "final.mp4").write_bytes(b"video")
    (base / "capa.jpg").write_bytes(b"capa")
    banco.enfileirar(con, "dropbox", "p1", versao, entrada=entrada)
    job = banco.pegar(con, "t", etapas=["dropbox"])
    return Contexto(con=con, cfg=config.carregar(), job=job, armazenamento=arm)


def test_sem_acento_tira_acento_e_caractere_proibido():
    from motor.etapas.dropbox import sem_acento
    assert sem_acento('Ação: "Linha"/Filme?  é ótimo') == "Acao Linha Filme e otimo"
    assert sem_acento("creat.MTT - Na Linha") == "creat.MTT - Na Linha"


def test_envia_filme_e_capa_sem_acento_e_registra(con, dados, tmp_path, monkeypatch):
    _projeto(con, {"dropbox": {"pedido": URL, "nome": "creat.MTT - Na Linha", "remetente": "creat.MTT"}})
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v19','p1','entregue',?)", (banco.agora_iso(),))
    enviados = {}

    def falso(cfg, arquivos, url, **k):
        enviados.update(arquivos=[pathlib.Path(a).name for a in arquivos], url=url, remetente=k.get("remetente"),
                        existiam=all(pathlib.Path(a).exists() for a in arquivos))
        return True, "ok"
    monkeypatch.setattr(backup, "enviar", falso)
    ctx = _ctx(con, tmp_path)
    saida = obter("dropbox")(ctx)
    # 17/12 (onda 10): o arquivo leva o número que o dono vê (a v19 é a única versão que ele viu: "versao 1"), nunca o técnico
    # 17/12 (onda 11): padrão da casa "Empresa - nome do vídeo - V<n>" (o nome que já traz a empresa não a repete)
    # 31/12: o Dropbox põe «creat.MTT - » na frente; o arquivo sobe sem a empresa para o nome não sair em dobro, e o registro leva o nome inteiro
    assert enviados["arquivos"] == ["Na Linha - filme final.mp4", "Na Linha - filme final capa.jpg"]
    assert saida["arquivos"] == ["creat.MTT - Na Linha - filme final.mp4", "creat.MTT - Na Linha - filme final capa.jpg"]
    assert enviados["url"] == URL and enviados["remetente"] == "creat.MTT" and enviados["existiam"]
    assert saida["versao"] == "v19"
    d = json.loads(con.execute("SELECT dados FROM projetos WHERE id='p1'").fetchone()["dados"])
    assert "v19" in d["dropbox"]["enviados"]
    assert not (tmp_path / "dados" / "tmp" / "dropbox" / "p1" / "v19").exists()   # cópia temporária apagada


def test_nome_padrao_e_o_do_projeto_sem_acento(con, dados, tmp_path, monkeypatch):
    _projeto(con, {"dropbox": {"pedido": URL}})
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v19','p1','entregue',?)", (banco.agora_iso(),))
    nomes = []
    monkeypatch.setattr(backup, "enviar", lambda cfg, arqs, url, **k: (nomes.extend(pathlib.Path(a).name for a in arqs), (True, "ok"))[1])
    obter("dropbox")(_ctx(con, tmp_path))
    assert nomes[0] == "A Linha Que Vira Filme versao acao - filme final.mp4"


def test_falha_do_envio_volta_a_fila_e_nao_registra(con, dados, tmp_path, monkeypatch):
    _projeto(con, {"dropbox": {"pedido": URL}})
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v19','p1','entregue',?)", (banco.agora_iso(),))
    monkeypatch.setattr(backup, "enviar", lambda *a, **k: (False, "tempo esgotado"))
    with pytest.raises(RuntimeError):
        obter("dropbox")(_ctx(con, tmp_path))
    d = json.loads(con.execute("SELECT dados FROM projetos WHERE id='p1'").fetchone()["dados"])
    assert not d["dropbox"].get("enviados")


def test_versao_nao_entregue_nao_vai(con, dados, tmp_path, monkeypatch):
    _projeto(con, {"dropbox": {"pedido": URL}})
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v19','p1','reprovada',?)", (banco.agora_iso(),))
    monkeypatch.setattr(backup, "enviar", lambda *a, **k: pytest.fail("não devia enviar"))
    with pytest.raises(ErroDefinitivo):
        obter("dropbox")(_ctx(con, tmp_path))


def test_ja_enviada_nao_repete_a_nao_ser_a_pedido(con, dados, tmp_path, monkeypatch):
    _projeto(con, {"dropbox": {"pedido": URL, "enviados": {"v19": {"em": "x"}}}})
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v19','p1','entregue',?)", (banco.agora_iso(),))
    monkeypatch.setattr(backup, "enviar", lambda *a, **k: pytest.fail("não devia enviar de novo"))
    assert obter("dropbox")(_ctx(con, tmp_path))["pulado"] == "já enviada"


def test_entrega_poe_o_dropbox_na_fila_so_com_endereco(con, dados):
    _projeto(con, {"dropbox": {"pedido": URL}})
    pipeline.depois(con, {"etapa": "entrega", "projeto": "p1", "alvo": "v19"}, {})
    assert con.execute("SELECT estado FROM jobs WHERE etapa='dropbox' AND alvo='v19'").fetchone()["estado"] == "pendente"
    con.execute("DELETE FROM jobs")
    con.execute("UPDATE projetos SET dados='{}'")
    pipeline.depois(con, {"etapa": "entrega", "projeto": "p1", "alvo": "v20"}, {})
    assert con.execute("SELECT 1 FROM jobs WHERE etapa='dropbox'").fetchone() is None


def test_falha_definitiva_do_dropbox_nao_poe_o_projeto_em_erro(con, dados):
    _projeto(con, {"dropbox": {"pedido": URL}})
    pipeline.falha_definitiva(con, {"etapa": "dropbox", "projeto": "p1", "alvo": "v19"}, "tempo esgotado")
    assert con.execute("SELECT estado FROM projetos WHERE id='p1'").fetchone()["estado"] == "entregue"
    msg = con.execute("SELECT mensagem FROM eventos WHERE projeto='p1' AND tipo='aviso'").fetchone()["mensagem"]
    assert "Dropbox" in msg and "V19" in msg


def test_rotas_validam_endereco_e_versao(dados):
    from fastapi.testclient import TestClient
    from motor.api.app import criar
    c = TestClient(criar())
    k = banco.conectar(config.carregar().banco)
    try:
        _projeto(k)
        k.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v19','p1','entregue',?)", (banco.agora_iso(),))
    finally:
        k.close()
    h = {"Authorization": f"Bearer {config.carregar().token}"} if getattr(config.carregar(), "token", None) else {}
    assert c.put("/v1/projetos/p1/dropbox", json={"pedido": "https://exemplo.com/x"}, headers=h).status_code == 422
    assert c.post("/v1/projetos/p1/versoes/v19/dropbox", headers=h).status_code == 409        # sem endereço ainda
    r = c.put("/v1/projetos/p1/dropbox", json={"pedido": URL, "nome": "creat.MTT - Na Linha"}, headers=h)
    assert r.status_code == 200 and r.json()["ligado"] is True and "pedido" not in r.json()
    assert c.post("/v1/projetos/p1/versoes/v19/dropbox", headers=h).status_code == 202


def test_falha_do_envio_avisa_em_portugues_simples_uma_vez(con, dados, tmp_path, monkeypatch):
    """21/12: o Dropbox do dono encheu e a entrega falhava sem ninguém entender. A tela diz o que houve, uma vez por versão."""
    from motor.etapas import dropbox as DB
    _projeto(con, {"dropbox": {"pedido": URL}})
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v19','p1','entregue',?)", (banco.agora_iso(),))
    monkeypatch.setattr(backup, "enviar", lambda *a, **k: (False, "Error: over_quota: the folder owner is out of space"))
    ctx = _ctx(con, tmp_path)
    for _ in range(2):                                                    # o job tenta de novo: o aviso não se repete
        with pytest.raises(RuntimeError):
            obter("dropbox")(ctx)
    avisos = [e for e in banco.eventos_desde(con, "p1") if e["tipo"] == "aviso"]
    assert len(avisos) == 1 and "está cheio" in avisos[0]["mensagem"] and "continua guardado aqui" in avisos[0]["mensagem"]
    assert "cheio" in DB.frase_da_falha("quota") and "Se o Dropbox estiver cheio" in DB.frase_da_falha("tempo esgotado")
    d = json.loads(con.execute("SELECT dados FROM projetos WHERE id='p1'").fetchone()["dados"])
    assert d["dropbox"]["falhas_avisadas"] == ["v19"] and not d["dropbox"].get("enviados")


CASA = "https://www.dropbox.com/request/casaCASA99887766"


def _entregue(con):
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v19','p1','entregue',?)", (banco.agora_iso(),))


def test_projeto_sem_endereco_vai_para_a_pasta_da_casa(con, dados, tmp_path, monkeypatch):
    monkeypatch.setenv("EDITOR_DROPBOX_PEDIDO", CASA)
    _projeto(con, {}), _entregue(con)
    urls = []
    monkeypatch.setattr(backup, "enviar", lambda cfg, a, url, **k: (urls.append(url), (True, "ok"))[1])
    assert obter("dropbox")(_ctx(con, tmp_path))["versao"] == "v19"
    assert urls == [CASA]


def test_endereco_da_casa_invalido_ou_entrega_desligada_nao_envia(con, dados, tmp_path, monkeypatch):
    from motor.etapas.dropbox import pedido_do
    monkeypatch.setenv("EDITOR_DROPBOX_PEDIDO", "https://exemplo.com/x")
    assert pedido_do({}) == ""
    monkeypatch.setenv("EDITOR_DROPBOX_PEDIDO", CASA)
    assert pedido_do({"desligado": True}) == "" and pedido_do({"pedido": URL}) == URL and pedido_do(None) == CASA


def test_pasta_do_projeto_cheia_usa_a_da_casa(con, dados, tmp_path, monkeypatch):
    monkeypatch.setenv("EDITOR_DROPBOX_PEDIDO", CASA)
    _projeto(con, {"dropbox": {"pedido": URL}}), _entregue(con)
    urls = []
    monkeypatch.setattr(backup, "enviar", lambda cfg, a, url, **k: (urls.append(url), (url == CASA, "over_quota"))[1])
    assert obter("dropbox")(_ctx(con, tmp_path))["versao"] == "v19"
    assert urls == [URL, CASA]


def test_falha_que_nao_e_espaco_nao_muda_de_pasta(con, dados, tmp_path, monkeypatch):
    monkeypatch.setenv("EDITOR_DROPBOX_PEDIDO", CASA)
    _projeto(con, {"dropbox": {"pedido": URL}}), _entregue(con)
    urls = []
    monkeypatch.setattr(backup, "enviar", lambda cfg, a, url, **k: (urls.append(url), (False, "tempo esgotado"))[1])
    with pytest.raises(RuntimeError):
        obter("dropbox")(_ctx(con, tmp_path))
    assert urls == [URL]


def test_quem_desligou_antes_da_pasta_da_casa_continua_desligado(monkeypatch):
    from motor.etapas.dropbox import pedido_do
    monkeypatch.setenv("EDITOR_DROPBOX_PEDIDO", CASA)
    assert pedido_do({"nome": "Super Kal - Reel", "remetente": "Super Kal"}) == ""
    assert pedido_do({"falhas_avisadas": ["v1"]}) == CASA


CAPAS = "https://www.dropbox.com/request/capasCAPAS11223344"


@pytest.mark.parametrize("capa_ok", [True, False])
def test_na_pasta_da_casa_a_capa_vai_para_a_pasta_das_capas(con, dados, tmp_path, monkeypatch, capa_ok):
    monkeypatch.setenv("EDITOR_DROPBOX_PEDIDO", CASA)
    monkeypatch.setenv("EDITOR_DROPBOX_PEDIDO_CAPAS", CAPAS)
    _projeto(con, {}), _entregue(con)
    idas = []
    monkeypatch.setattr(backup, "enviar", lambda cfg, a, url, **k: (idas.append((url, [pathlib.Path(x).suffix for x in a])), (url == CASA or capa_ok, "x"))[1])
    s = obter("dropbox")(_ctx(con, tmp_path))
    assert idas == [(CASA, [".mp4"]), (CAPAS, [".jpg"])]
    assert len(s["arquivos"]) == (2 if capa_ok else 1)          # a capa que falha não manda o filme de novo


def test_nome_da_empresa_nao_sai_em_dobro():
    from motor.etapas.dropbox import nome_no_envio
    assert nome_no_envio("Super Kal - Escola - filme final.mp4", "Super Kal") == "Escola - filme final.mp4"
    assert nome_no_envio("Super Kal - Escola - filme final.mp4", "creat.MTT") == "Super Kal - Escola - filme final.mp4"
