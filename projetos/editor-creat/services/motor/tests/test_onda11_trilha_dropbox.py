"""17/12 (onda 11, frente C+D): trilha repetida entre filmes entregues e Dropbox no padrão da casa.

C) «70 Abas» tocou em 4 de 5 filmes do mês: a trilha de filme ENTREGUE de outro projeto (qualquer cliente) nos últimos 30 dias
   é trocada sozinha por outra do mesmo clima e energia parecida, com o motivo em qa.riscos; sem alternativa, repete a mais
   antiga com aviso (nunca segura o filme).
D) Dropbox: `Empresa - nome do vídeo - V<n>`, sem acento (remetente incluído), o mesmo arquivo não sobe duas vezes e a versão
   anterior fica marcada para "9 - Versões antigas".
"""
import json
import pathlib
import time

import pytest

from motor import backup, banco, biblioteca as B, config
from motor.etapas import Contexto, obter

ACERVO = [
    {"id": "70-abas", "clima": "varejo", "energia": 4, "chave": "biblioteca/trilhas/70-abas.mp3"},
    {"id": "feira-alegre", "clima": "varejo", "energia": 4, "chave": "biblioteca/trilhas/feira-alegre.mp3"},
    {"id": "oferta-relampago", "clima": "varejo", "energia": 3, "chave": "biblioteca/trilhas/oferta-relampago.mp3"},
    {"id": "cafe-das-sete", "clima": "lofi", "energia": 2, "chave": "biblioteca/trilhas/cafe-das-sete.mp3"},
]
URL = "https://www.dropbox.com/request/abcdEFGH1234ijkl"


def _iso(dias_atras: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - dias_atras * 86400))


# ================================================================ C) trilha
def test_livro_so_conta_filme_entregue_e_dentro_de_30_dias(dados):
    cfg = config.carregar()
    B.anotar_uso(cfg, cliente="creat-mtt", projeto="p_a", versao="v1", trilha="70-abas", entregue=True, em=_iso(5))
    B.anotar_uso(cfg, cliente="super-kal", projeto="p_b", versao="v1", trilha="feira-alegre")              # só gravada
    B.anotar_uso(cfg, cliente="super-kal", projeto="p_c", versao="v2", trilha="cafe-das-sete", entregue=True, em=_iso(45))
    mes = B.usadas_em_entregas(cfg, fora_projeto="p_novo")
    assert list(mes) == ["70-abas"]
    assert B.usadas_em_entregas(cfg, fora_projeto="p_a") == {}                 # o próprio projeto fica de fora


def test_anotar_de_novo_sem_entregue_nao_apaga_a_marca(dados):
    cfg = config.carregar()
    B.anotar_uso(cfg, cliente="x", projeto="p_a", versao="v1", trilha="70-abas", entregue=True)
    B.anotar_uso(cfg, cliente="x", projeto="p_a", versao="v1", trilha="70-abas")        # a direção regrava o EDL
    assert "70-abas" in B.usadas_em_entregas(cfg)


def test_entregue_noutro_projeto_e_trocada_sozinha_com_motivo(dados):
    """Pedida pelo diretor (não pelo dono) e entregue há 3 dias noutro cliente: troca por outra do mesmo clima, com aviso."""
    cfg = config.carregar()
    B.anotar_uso(cfg, cliente="creat-mtt", projeto="p_casa", versao="v3", trilha="70-abas", entregue=True, em=_iso(3))
    t, av = B.escolher_da_direcao(ACERVO, {"id": "70-abas", "clima": "varejo", "curva": [4, 4]}, cliente="super-kal",
                                  projeto="p_novo", cfg=cfg)
    assert t["id"] == "feira-alegre"                                           # mesmo clima, energia mais perto
    assert len(av) == 1 and "70-abas" in av[0] and "troquei sozinho por feira-alegre" in av[0] and "30 dias" in av[0]


def test_escolha_automatica_registra_a_que_evitou(dados):
    mes = {"feira-alegre": _iso(2)}
    t, av = B.escolher(ACERVO, clima="varejo", energia=4, mes=mes, semente="p")
    assert t["id"] in ("70-abas", "oferta-relampago") and t["id"] != "feira-alegre"
    # sem o filtro do mês a escolha poderia ser feira-alegre (desempate por sorteio); se foi, a troca vira aviso
    sem, _ = B.escolher(ACERVO, clima="varejo", energia=4, semente="p")
    if sem["id"] == "feira-alegre":
        assert any("feira-alegre" in a and "troquei sozinho" in a for a in av)
    else:
        assert not av


def test_pedida_pelo_dono_fica_com_aviso(dados):
    t, av = B.escolher(ACERVO, pedida="70-abas", clima="varejo", mes={"70-abas": _iso(1)}, respeitar_pedida=True)
    assert t["id"] == "70-abas" and "pedida pelo nome" in av[0]


def test_sem_alternativa_repete_a_mais_antiga_so_com_aviso(dados):
    acervo = ACERVO[:2]
    mes = {"70-abas": _iso(2), "feira-alegre": _iso(20)}
    t, av = B.escolher(acervo, pedida="70-abas", clima="varejo", mes=mes)
    assert t["id"] == "feira-alegre"                                           # a entregue há mais tempo
    assert "repeti a usada há mais tempo" in av[0]


def test_trilha_do_proprio_projeto_continua(dados):
    """Ajuste pontual (v2 do mesmo filme): a trilha que o projeto já toca não é trocada pela regra do mês."""
    cfg = config.carregar()
    B.anotar_uso(cfg, cliente="x", projeto="p_outro", versao="v1", trilha="70-abas", entregue=True)
    B.anotar_uso(cfg, cliente="x", projeto="p_novo", versao="v1", trilha="70-abas")
    t, av = B.escolher_da_direcao(ACERVO, {"id": "70-abas", "clima": "varejo"}, cliente="x", projeto="p_novo", cfg=cfg)
    assert t["id"] == "70-abas" and not av


def test_chamada_de_bancada_com_recentes_nao_le_o_livro(dados):
    cfg = config.carregar()
    B.anotar_uso(cfg, cliente="x", projeto="p_outro", versao="v1", trilha="70-abas", entregue=True)
    t, av = B.escolher_da_direcao(ACERVO, {"id": "70-abas"}, projeto="p_novo", recentes=[], cfg=cfg)
    assert t["id"] == "70-abas" and not av


def test_etapa_de_entrega_marca_a_trilha(dados, tmp_path, monkeypatch):
    from motor.etapas import armazem_b, entrega
    cfg = config.carregar()
    raiz = tmp_path / "arm"
    base = raiz / "saidas" / "p1" / "v2"
    base.mkdir(parents=True)
    (base / "edl.json").write_text(json.dumps({"trilha": {"chave": "biblioteca/trilhas/feira-alegre.mp3"},
                                               "origem": {"marca": {"slug": "super-kal", "nome": "Super Kal"}}}))

    class Arm:
        def caminho_local(self, k):
            return raiz / k
    monkeypatch.setattr(armazem_b, "trilhas", lambda c: ACERVO)
    entrega._anotar_trilha_entregue(Contexto(con=None, cfg=cfg, job={}, armazenamento=Arm()), "p1", "v2")
    assert "feira-alegre" in B.usadas_em_entregas(cfg)
    itens = json.loads((pathlib.Path(cfg.dados) / "biblioteca" / "uso_trilhas.json").read_text())
    assert itens[-1]["cliente"] == "super-kal" and itens[-1]["entregue_em"]


def test_falha_ao_marcar_nao_segura_a_entrega(dados):
    from motor.etapas import entrega

    class Quebrado:
        def caminho_local(self, k):
            raise OSError("sem disco")
    entrega._anotar_trilha_entregue(Contexto(con=None, cfg=config.carregar(), job={}, armazenamento=Quebrado()), "p1", "v2")


def test_aviso_da_troca_chega_a_qa_riscos(dados, monkeypatch):
    """O resolvedor copia os avisos de `_trilha` para qa.riscos: a troca fica registrada no EDL."""
    from motor.etapas import resolvedor
    src = pathlib.Path(resolvedor.__file__).read_text(encoding="utf-8")
    assert '"riscos": list(d.get("riscos", [])) + self.avisos' in src
    assert "biblioteca.escolher_da_direcao(" in src and "self.avisos.append(a)" in src


# ================================================================ D) Dropbox
def test_nome_no_padrao_da_casa():
    from motor.etapas.dropbox import nomes
    assert nomes({}, "A linha que vira filme", "v29", 5) == ("creat.MTT - A linha que vira filme - filme final ajustado 4.mp4",
                                                              "creat.MTT - A linha que vira filme - filme final ajustado 4 capa.jpg")
    edl = {"origem": {"marca": {"slug": "super-kal", "nome": "Super Kal"}}}
    assert nomes({}, "Ofertas de Verão", "v3", 2, edl=edl)[0] == "Super Kal - Ofertas de Verao - filme final ajustado.mp4"
    # nome que já traz a empresa não a repete; "versao N" velho no nome sai
    assert nomes({"dropbox": {"nome": "creat.MTT - Na Linha"}}, "x", "v1", 1)[0] == "creat.MTT - Na Linha - filme final.mp4"
    assert nomes({"dropbox": {"nome": "Padaria São João - Pão de queijo versao 3", "empresa": "Padaria São João"}}, "x", "v9", 4)[0] \
        == "Padaria Sao Joao - Pao de queijo - filme final ajustado 3.mp4"
    assert all(ord(c) < 128 for c in nomes({"dropbox": {"nome": "Ação — Coração"}}, "x", "v1", 1)[0])


def test_remetente_sem_acento_inclusive_o_padrao(monkeypatch):
    assert backup.nome_ascii("Padaria São João") == "Padaria Sao Joao"
    monkeypatch.setenv("EDITOR_BACKUP_NOME", "Edição Ação")
    visto = {}

    def run(cmd, **k):
        visto.update(nome=k["env"]["DROPBOX_REMETENTE_NOME"])

        class R:
            returncode, stdout, stderr = 0, "ok", ""
        return R()
    monkeypatch.setattr(backup.subprocess, "run", run)
    backup.enviar(None, ["a.mp4"], URL)
    assert visto["nome"] == "Edicao Acao"
    backup.enviar(None, ["a.mp4"], URL, remetente="Super Kál")
    assert visto["nome"] == "Super Kal"


@pytest.fixture()
def con(dados):
    c = banco.conectar(config.carregar().banco)
    yield c
    c.close()


class _Arm:
    def __init__(self, raiz):
        self.raiz = raiz

    def existe(self, k):
        return (self.raiz / k).exists()

    def caminho_local(self, k):
        return self.raiz / k


def _versao(tmp_path, v, conteudo=b"video", edl=None, sha=None):
    base = tmp_path / "arm" / "saidas" / "p1" / v
    base.mkdir(parents=True, exist_ok=True)
    (base / "final.mp4").write_bytes(conteudo)
    (base / "capa.jpg").write_bytes(b"capa")
    if edl is not None:
        (base / "edl.json").write_text(json.dumps(edl))
    if sha:
        (base / "entrega.json").write_text(json.dumps({"sha256": sha}))


def _rodar(con, tmp_path, v, entrada=None):
    con.execute("DELETE FROM jobs")                       # a etapa anterior já terminou (o teste chama a etapa direto)
    banco.enfileirar(con, "dropbox", "p1", v, entrada=entrada)
    job = banco.pegar(con, "t", etapas=["dropbox"])
    return obter("dropbox")(Contexto(con=con, cfg=config.carregar(), job=job, armazenamento=_Arm(tmp_path / "arm")))


def _semear(con, dados_proj):
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, estado, tipo_video, criado, atualizado, dados) VALUES (?,?,?,?,?,?,?)",
                ("p1", "Ofertas de Verão", "entregue", None, t, t, json.dumps(dados_proj)))


def _dados(con):
    return json.loads(con.execute("SELECT dados FROM projetos WHERE id='p1'").fetchone()["dados"])


def test_peca_de_cliente_leva_o_nome_e_o_remetente_do_cliente(con, dados, tmp_path, monkeypatch):
    _semear(con, {"dropbox": {"pedido": URL}})
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v3','p1','entregue',?)", (banco.agora_iso(),))
    _versao(tmp_path, "v3", edl={"origem": {"marca": {"slug": "super-kal", "nome": "Super Kal"}}})
    env = {}
    monkeypatch.setattr(backup, "enviar", lambda cfg, arqs, url, **k: (env.update(arqs=[pathlib.Path(a).name for a in arqs],
                                                                                     rem=k.get("remetente")), (True, "ok"))[1])
    saida = _rodar(con, tmp_path, "v3")
    assert env["arqs"] == ["Ofertas de Verao - filme final.mp4", "Ofertas de Verao - filme final capa.jpg"]      # 31/12: o Dropbox põe «Super Kal - » na frente
    assert env["rem"] == "Super Kal"                                           # nunca "creat.MTT" na peça do cliente
    assert _dados(con)["dropbox"]["enviados"]["v3"]["sha256"] == saida["sha256"]


def test_mesmo_arquivo_nao_sobe_duas_vezes_nem_pelo_botao(con, dados, tmp_path, monkeypatch):
    _semear(con, {"dropbox": {"pedido": URL}})
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v3','p1','entregue',?)", (banco.agora_iso(),))
    _versao(tmp_path, "v3", sha="abc123")
    n = []
    monkeypatch.setattr(backup, "enviar", lambda *a, **k: (n.append(1), (True, "ok"))[1])
    _rodar(con, tmp_path, "v3")
    assert len(n) == 1
    out = _rodar(con, tmp_path, "v3", entrada={"de_novo": True})               # "mandar de novo": mesmo sha, não sobe
    assert "mesmo arquivo" in out["pulado"] and len(n) == 1
    _rodar(con, tmp_path, "v3", entrada={"de_novo": True, "forcar": True})     # só forçado
    assert len(n) == 2


def test_versao_nova_substitui_e_a_antiga_vai_para_a_fila_de_antigas(con, dados, tmp_path, monkeypatch):
    _semear(con, {"dropbox": {"pedido": URL}})
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v3','p1','entregue','2026-12-17T10:00:00Z')")
    _versao(tmp_path, "v3", b"um")
    monkeypatch.setattr(backup, "enviar", lambda *a, **k: (True, "ok"))
    _rodar(con, tmp_path, "v3")
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v5','p1','entregue','2026-12-17T11:00:00Z')")
    _versao(tmp_path, "v5", b"dois")
    saida = _rodar(con, tmp_path, "v5")
    assert saida["arquivos"][0].endswith(" - filme final ajustado.mp4")                          # nome novo: o Dropbox não cria "(1)"
    fila = _dados(con)["dropbox"]["mover_para_antigas"]
    assert [(i["versao"], i["rotulo"], i["para"]) for i in fila] == [("v3", "V1", "9 - Versoes antigas")]
    assert fila[0]["arquivos"][0].endswith(" - filme final.mp4")
    msg = con.execute("SELECT mensagem FROM eventos WHERE projeto='p1' AND tipo='aviso' ORDER BY rowid DESC").fetchone()["mensagem"]
    assert "V2 foi enviada" in msg and "V1 fica marcada" in msg and "v5" not in msg
    _versao(tmp_path, "v5", b"dois")
    _rodar(con, tmp_path, "v5", entrada={"de_novo": True, "forcar": True})    # reenvio não duplica a fila
    assert len(_dados(con)["dropbox"]["mover_para_antigas"]) == 1


def test_rota_tira_da_fila_o_que_foi_movido(dados):
    from fastapi.testclient import TestClient

    from motor.api.app import criar
    c = TestClient(criar())
    k = banco.conectar(config.carregar().banco)
    try:
        _semear(k, {"dropbox": {"pedido": URL, "mover_para_antigas": [{"versao": "v3", "arquivos": ["a.mp4"]},
                                                                       {"versao": "v4", "arquivos": ["b.mp4"]}]}})
    finally:
        k.close()
    h = {"Authorization": f"Bearer {config.carregar().token}"} if getattr(config.carregar(), "token", None) else {}
    r = c.post("/v1/projetos/p1/dropbox/antigas/feito?versao=v3", headers=h)
    assert r.status_code == 200 and [i["versao"] for i in r.json()["mover_para_antigas"]] == ["v4"]
    r = c.post("/v1/projetos/p1/dropbox/antigas/feito", headers=h)
    assert r.json()["mover_para_antigas"] == []
    r = c.put("/v1/projetos/p1/dropbox", json={"pedido": URL, "empresa": "Super Kal"}, headers=h)
    assert r.json()["empresa"] == "Super Kal"


# ================================================================ revisão adversarial da onda 11
def test_filme_do_mes_entregue_antes_da_onda_conta_pelo_banco(dados):
    """O livro antigo não tem `entregue_em`: o banco diz quais versões saíram, e elas contam pela data de gravação."""
    cfg = config.carregar()
    B.anotar_uso(cfg, cliente="creat-mtt", projeto="p_a", versao="v3", trilha="70-abas", em=_iso(4))
    B.anotar_uso(cfg, cliente="creat-mtt", projeto="p_b", versao="v1", trilha="feira-alegre", em=_iso(4))   # nunca entregue
    assert B.usadas_em_entregas(cfg, fora_projeto="p_novo") == {}
    mes = B.usadas_em_entregas(cfg, fora_projeto="p_novo", entregues={("p_a", "v3")})
    assert list(mes) == ["70-abas"]


def test_peca_de_cliente_nunca_leva_o_nome_da_casa_nem_no_remetente():
    from motor.etapas import dropbox as DB
    edl = {"origem": {"marca": {"dona": "cliente", "nome": "Super Kal", "slug": "super-kal"}}}
    dados = {"dropbox": {"remetente": "creat.MTT", "empresa": "creat.MTT", "nome": "creat.MTT - Ofertas de Verão"}}
    assert DB.empresa(dados, edl) == "Super Kal"
    assert DB.remetente_do_envio(dados, edl) == "Super Kal"
    video, capa = DB.nomes(dados, "x", "v4", 2, edl=edl)
    assert video == "Super Kal - Ofertas de Verao - filme final ajustado.mp4" and "creat" not in capa.lower()
    casa = {"origem": {"marca": {"dona": "creat", "nome": "creat.MTT"}}}
    assert DB.remetente_do_envio({"dropbox": {"remetente": "creat.MTT"}}, casa) == "creat.MTT"
