"""Fechamento da onda 2 (15/12): os achados da revisão das frentes de marca, formato e música, e a ligação na direção.

Cada teste daqui falha no código das frentes como foi entregue (antes desta rodada) e passa no novo:
- marca: «leve pra casa», «pão da casa» e «produto da casa» viravam peça da casa; título com a creat na tela virava peça de
  cliente; cliente sem logo vetorial seguia para aprovar; a direção não passava o pedido nem o nome do projeto ao resolvedor;
- formato: «Manter 4:5» barrava a versão inteira (o resolvedor montava em 9:16); a troca de música voltava para 9:16 um
  filme em 4:5; «um quadrado vermelho», «deitada no sofá» e «texto na horizontal» reformatavam o filme; o reenquadre vertical
  mudava filmes 9:16 com fonte de tela alta;
- música: o resolvedor ainda escolhia a primeira trilha da lista; ajuste pontual trocava a trilha do próprio projeto; a
  70-abas (sem ficha) vencia a escolha automática; o livro de uso nascia vazio; o catálogo em cache não via o acervo novo.
"""
import copy
import json

import pytest
from b_sintetico import TRILHAS, analise, direcao
from conversa_util import app_conversa, con, eventos  # noqa: F401
from test_onda1_pedido import _sql, projeto  # noqa: F401

from motor import marca as MARCA
from motor import pedido as PED
from motor.etapas import catalogo
from motor.memoria.loja import Loja


def _existe(cadastradas):
    def existe(s):
        return s in cadastradas
    existe.chave_logo = lambda s: cadastradas.get(s)
    return existe


def _resolver_uma(pedido, *, nome_projeto=None, existe=None, d=None):
    from motor.etapas import direcao as DIR
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    edl, prob = DIR._resolver_uma(d or direcao(), catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido=pedido,
                                  trilhas=TRILHAS, marca_existe=existe, nome_projeto=nome_projeto)
    assert edl is not None, prob
    return edl


# ================================================================== marca
def test_frases_de_supermercado_com_casa_continuam_peca_do_cliente():
    for t in ("Reel do Super Kal: leve pra casa o frango por R$ 9,99", "anúncio do Super Kal com o pão da casa",
              "Super Kal, produto da casa em oferta", "Reel do Super Kal, feito pela creat"):
        assert MARCA.dona_pelo_pedido(pedido={"texto": t})[:2] == ("cliente", "super-kal"), t
    for t in ("bastidor da creat no Super Kal", "Reel da casa", "vídeo pra creat.MTT", "Insta pessoal do Marcos"):
        assert MARCA.dona_pelo_pedido(pedido={"texto": t})[0] == "creat", t
    assert MARCA.dona_pelo_pedido(pedido={"texto": "um post pra creat sobre o evento"})[0] == "creat"


def test_titulo_com_a_creat_segura_a_peca_como_da_casa():
    d = direcao()
    d["gancho"]["texto_tela"] = ["BASTIDOR DA CREAT NO SUPER KAL"]
    assert MARCA.dona_pelo_pedido(direcao=d)[0] == "creat"
    d["gancho"]["texto_tela"] = ["GENTE DO SUPER KAL"]                          # o fecho da direção de teste diz «SEGUE A creat.MTT»
    assert MARCA.dona_pelo_pedido(direcao=d)[0] == "cliente"
    edl = {"motion": [{"id": "gancho", "modelo": "gancho", "props": {"linhas": ["BASTIDOR NA *CREAT*", "NO SUPER KAL"]}},
                      {"id": "fecho", "modelo": "fecho", "props": {"cta": ["VEM PRO", "*SUPER KAL*"], "apoio": "@creat.mtt"}}]}
    assert MARCA.dona_do_edl(edl) == "creat"
    edl["motion"][0]["props"]["linhas"] = ["GENTE DO SUPER KAL"]
    assert MARCA.dona_do_edl(edl) == "cliente"                                  # o @ da casa no apoio não decide (era de todo filme)


def test_a_direcao_passa_o_pedido_e_o_nome_do_projeto_ao_resolvedor():
    vetor = _existe({"super-kal": "marcas/super-kal/logo.svg"})
    edl = _resolver_uma({"texto": "Reel do Super Kal com as gravações de hoje"}, existe=vetor)
    assert edl["origem"]["marca"]["dona"] == "cliente" and MARCA.ocorrencias_da_casa(edl)["tela"] == []
    edl = _resolver_uma({"texto": "reel"}, nome_projeto="Super Kal 15-12 (ultra)", existe=vetor)
    assert edl["origem"]["marca"]["slug"] == "super-kal"
    assert _resolver_uma({"texto": "reel"}, existe=vetor)["origem"]["marca"]["dona"] == "creat"


def test_marca_existe_da_direcao_lista_as_marcas_e_le_a_ficha(dados):
    from test_logo_vetor import _arm, _logo_antiga

    from motor.etapas import armazem_b
    from motor.etapas import direcao as DIR
    arm = _arm()
    _logo_antiga(arm)
    existe = DIR.marca_existe(armazem_b.Armazem(dados=dados, provedor=arm))
    assert [m["slug"] for m in existe.listar()] == ["super-kal"]
    assert existe.ficha("super-kal")["nome"] == "Super Kal"


def test_cliente_sem_logo_vetorial_segura_na_conferencia():
    from motor.etapas.qa import regra_memoria
    edl = _resolver_uma({"texto": "reel", "cliente": "super-kal"}, existe=_existe({}))

    class C:
        pass
    C.edl = edl
    r = regra_memoria.checar(C())
    assert not r["ok"] and "c_marca_da_peca" in r["valor"]["falhas"] and r["aviso"].startswith(MARCA.AVISO_SEM_LOGO)


def test_cliente_sem_logo_vetorial_para_antes_do_diretor_e_pede_o_arquivo(projeto):  # noqa: F811
    from motor.etapas import ErroDefinitivo
    from motor.etapas import direcao as DIR
    with pytest.raises(ErroDefinitivo, match="SVG ou PDF"):
        DIR.parar_sem_logo({"texto": "reel", "cliente": "super-kal"}, None, _existe({}))
    DIR.parar_sem_logo({"texto": "reel", "cliente": "super-kal"}, None, _existe({"super-kal": "marcas/super-kal/logo.svg"}))
    DIR.parar_sem_logo({"texto": "reel"}, None, _existe({}))                 # peça da casa: segue
    c, pid, arm, cer, rodar = projeto
    arm.gravar_json(f"projetos/{pid}/pedido.json", {"versao": "1", "projeto": pid, "texto": "reel", "cliente": "super-kal"})
    assert c.post(f"/v1/projetos/{pid}/versoes/v1/reprovar", json={"motivo": "troca o gancho"}).status_code == 200
    rodar()
    assert not arm.existe(f"saidas/{pid}/v2/edl.json") and cer.pedidos == []          # parou antes do diretor (custo zero)
    assert any("SVG ou PDF" in str((e.get("dados") or {}).get("detalhe")) for e in eventos(pid, "etapa_erro"))


# ================================================================== formato
def test_formato_so_com_contexto_de_formato():
    neg = ("faz um quadrado vermelho atrás do preço", "a cena dela deitada no sofá ficou escura, troca a música",
           "tira aquele texto na horizontal", "muda o texto pra horizontal", "às 9:16 o texto some", "a promoção vale até dia 16/9")
    for t in neg:
        assert not any(i["id"] == "formato" for i in PED.ler(t)["itens"]), t
    pos = {"Manter 4:5": "4:5", "agora em 1:1": "1:1", "formato quadrado": "1:1", "vídeo na horizontal": "16:9",
           "feed quadrado": "1:1", "volta pro vertical": "9:16", "volta para 9:16": "9:16", "quero o filme quadrado": "1:1"}
    for t, f in pos.items():
        it = [i for i in PED.ler(t)["itens"] if i["id"] == "formato"]
        assert it and it[0]["valor"] == f and it[0]["possivel"], t
    # «volta pro vertical» revoga o 4:5 anterior e o filme volta a sair em 9:16
    dados = {}
    PED.registrar(dados, "Manter 4:5", PED.ler("Manter 4:5"), de="v1", antes=None)
    assert PED.formato_da_peca({}, PED.vivos(dados)) == "4:5"
    PED.registrar(dados, "volta pro vertical", PED.ler("volta pro vertical"), de="v2", antes=None)
    assert PED.formato_da_peca({}, PED.vivos(dados)) == "9:16"


def test_pedido_para_resolver_decide_o_formato_num_ponto_so():
    from motor.etapas.direcao import pedido_para_resolver
    dados = {}
    PED.registrar(dados, "Manter 4:5", PED.ler("Manter 4:5"), de="v1", antes=None)
    assert pedido_para_resolver({"texto": "reel"}, PED.vivos(dados))["formato"] == "4:5"
    assert "formato" not in pedido_para_resolver({"texto": "reel"}, [])                 # vertical de sempre: o pedido fica igual
    assert pedido_para_resolver({"texto": "reel", "formato": "1:1"}, [])["formato"] == "1:1"


def test_manter_4_5_sai_em_1080x1350_e_a_troca_de_musica_continua_em_4_5(projeto, tmp_path):  # noqa: F811
    from motor import banco, biblioteca, config
    c, pid, arm, _, rodar = projeto
    assert c.post(f"/v1/projetos/{pid}/versoes/v1/reprovar", json={"motivo": "Manter 4:5"}).status_code == 200
    rodar()
    assert arm.existe(f"saidas/{pid}/v2/edl.json"), [e["mensagem"] for e in eventos(pid, "estado")]
    v2 = arm.ler_json(f"saidas/{pid}/v2/edl.json")
    assert (v2["formato"]["w"], v2["formato"]["h"]) == (1080, 1350) and v2["origem"]["formato_pedido"] == "4:5"
    assert not any("Nada montado" in (e["mensagem"] or "") for e in eventos(pid, "estado"))
    assert biblioteca.trilha_do_projeto(config.carregar(), pid) == "t_teste"           # a versão foi ao livro de uso
    # a troca de música (sem cérebro) parte do pedido vivo: continua 4:5
    outra = dict(TRILHAS[0], id="t_outra", clima="emocional", chave="/tmp/nao_existe_2.wav")
    (tmp_path / "trilhas.json").write_text(json.dumps(TRILHAS + [outra]))
    k = con()
    try:
        k.execute("UPDATE jobs SET estado='cancelado' WHERE projeto=? AND estado='pendente'", (pid,))
        banco.enfileirar(k, "direcao", pid, entrada={"trocar_trilha": {"de": "v2", "trilha": "t_outra"}})
    finally:
        k.close()
    rodar()
    v3 = arm.ler_json(f"saidas/{pid}/v3/edl.json")
    assert (v3["formato"]["w"], v3["formato"]["h"]) == (1080, 1350) and v3["trilha"]["chave"] == "/tmp/nao_existe_2.wav"


def test_reenquadre_vertical_nunca_num_filme_9_16():
    from motor.etapas.montagem import reframe as RF
    from motor.etapas.montagem import rostos
    nove = {"w": 1080, "h": 1920}
    for w, h in ((1080, 2340), (1170, 2532), (720, 1600)):
        assert RF.eixo(w, h, nove) is None and not RF.alta(w, h, nove)
    assert RF.eixo(1080, 1920, {"w": 1080, "h": 1350}) == "y"                       # 4:5 continua seguindo o rosto
    assert RF.eixo(1920, 1080, nove) == "x"
    p = {"t0": 0, "t1": 2, "s0": 0, "seguir": "rosto", "enquadre": [[0, 1.0, 0.5, 0.5], [1, 1.0, 0.5, 0.5]]}
    sem = rostos.janela_plano(p, 0.5, 1080, 2340, 1080, 1920)
    com = rostos.janela_plano(p, 0.5, 1080, 2340, 1080, 1920, rosto_cx=0.5, rosto_cy=0.2)
    assert com == sem                                                               # a previsão do texto também não muda


# ================================================================== música
def test_resolvedor_escolhe_pelo_acervo_e_avisa_a_trilha_pedida_que_nao_existe():
    d = direcao()
    d["trilha"] = {"id": "nao_existe", "clima": "energia"}
    edl = _resolver_uma({"texto": "reel"}, d=d)
    assert any("trilha nao_existe não está no acervo" in a for a in edl["origem"]["avisos"])


def test_ajuste_pontual_mantem_a_trilha_do_proprio_projeto(dados):
    from motor import biblioteca as B
    from motor import config
    cfg = config.carregar()
    acervo = [{"id": "x", "clima": "varejo", "energia": 4}, {"id": "y", "clima": "varejo", "energia": 4}]
    B.anotar_uso(cfg, cliente="super-kal", projeto="p_d", versao="v1", trilha="x")
    B.anotar_uso(cfg, cliente="super-kal", projeto="p_e", versao="v1", trilha="x")
    t, av = B.escolher_da_direcao(acervo, {"id": "x"}, cliente="super-kal", projeto="p_d", cfg=cfg)
    assert t["id"] == "x" and av == []
    t, av = B.escolher_da_direcao(acervo, {"id": "x"}, cliente="super-kal", projeto="p_f", cfg=cfg)
    assert t["id"] == "y" and av                                                    # outro filme do cliente: não repete


def test_trilha_sem_ficha_so_toca_quando_pedida():
    from motor import biblioteca as B
    acervo = [{"id": "70-abas"}, {"id": "carrinho-cheio", "clima": "varejo", "energia": 4}]
    assert B.escolher(acervo, clima="varejo")[0]["id"] == "carrinho-cheio"
    assert B.escolher(acervo, clima="energia")[0]["id"] == "carrinho-cheio"
    assert B.escolher(acervo, pedida="70-abas")[0]["id"] == "70-abas"
    assert B.escolher([{"id": "so"}], clima="varejo")[0]["id"] == "so"              # acervo todo sem ficha: como antes


def test_livro_de_uso_preenchido_com_os_edls_ja_gravados(dados):
    from motor import biblioteca as B
    from motor import config
    from motor.etapas import armazem_b
    cfg = config.carregar()
    arm = armazem_b.Armazem(dados=dados)
    kal = {"trilha": {"chave": "biblioteca/trilhas/carrinho-cheio.wav"},
           "motion": [{"id": "gancho", "modelo": "gancho", "props": {"linhas": ["GENTE DO SUPER KAL"]}}]}
    casa = {"trilha": {"chave": "biblioteca/trilhas/70-abas.wav"}, "motion": []}
    for p, v, e in (("p_a", "v1", kal), ("p_a", "v2", kal), ("p_b", "v1", casa), ("p_c", "v1", {"motion": []})):
        arm.gravar_json(f"saidas/{p}/{v}/edl.json", e)
    seco = B.preencher_uso_dos_edls(cfg, arm, valer=False)
    assert seco["anotados"] == 3 and not seco["gravado"] and B.recentes_do_cliente(cfg, "super-kal") == []
    r = B.preencher_uso_dos_edls(cfg, arm)
    assert (r["lidos"], r["anotados"], r["sem_trilha"]) == (4, 3, 1)
    assert B.recentes_do_cliente(cfg, "super-kal") == ["carrinho-cheio"]
    assert B.recentes_do_cliente(cfg, "creat-mtt") == ["70-abas"]
    assert B.preencher_uso_dos_edls(cfg, arm)["anotados"] == 0                       # idempotente


def test_catalogo_em_cache_refaz_quando_o_acervo_muda():
    an = [analise()]
    a = catalogo.chave_entrada(an, {"texto": "reel"}, [{"id": "70-abas"}], "v1 False")
    b = catalogo.chave_entrada(an, {"texto": "reel"}, [{"id": "70-abas"}, {"id": "carrinho-cheio"}], "v1 False")
    assert a != b and a == catalogo.chave_entrada(copy.deepcopy(an), {"texto": "reel"}, [{"id": "70-abas"}], "v1 False")
