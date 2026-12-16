"""16/12 (fecho da onda 8): os achados dos revisores das quatro frentes, cada um com o teste que falha no código de antes do
fecho e passa no de agora. Ordens do dono que mandam: "é para usar tudo, é para dar um jeito, resolver" e "versão com defeito
não deve sair de forma nenhuma".

Direção
- o bloco HyperFrames que NÃO entrou sai da direção guardada (ela vale como o filme entregue);
- bloco de legenda HyperFrames sem o contraste próprio MEDIDO não é oferecido nem aceito;
- correção que traz o mesmo id de filtro da versão entregue não troca a cor;
- a reserva da transição HyperFrames volta no tempo original da transição do kit;
- o apoio por frase LIGADO no fluxo é o de etapas/broll_frase (nota mínima também no cache, nunca repete, nunca momento de fala);
- escolha do acervo sem id fora do caminho do diretor sai com aviso; o bloco do acervo nunca derruba a direção.
Fluxo
- a fila não pede música quando o dono tirou a música; uma rodada de tentativas deixa UM pedido de música; o que a versão nova
  não quer mais é cancelado;
- o júri compara com a versão que o dono recusou ao pedir mudança (o caminho mais comum);
- o teto por versão enxerga o gasto lançado sem versão; API paga sem preço não aparece como grátis;
- o índice de b-roll não prende a análise atrás da trava; o gancho registra o que fez.
Portão
- a ponta que saiu de cima de fala de outra pessoa fica firme: os cortes pelo som não a devolvem;
- estender a fala nunca anda por cima de fala alheia; a medida de novo usa a prova do relatório; o relatório fresco não é
  desmentido; o plano em sincronia acompanha o aparo; o ensaio do conserto no portão usa as guardas do caminho real;
- o conserto não tira sozinho a única fala de um bloco forte, nem a virada nem o clímax, e diz quando tira.
"""
from __future__ import annotations

import copy
import logging
import time
import types

import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import audio_vales as AV
from motor.etapas import broll_frase as BF
from motor.etapas import catalogo
from motor.etapas import conserto_local as CL
from motor.etapas import direcao as D
from motor.etapas import linguagens as LING
from motor.etapas import prevoo as PV
from motor.etapas.montagem import overlay as OV
from motor.etapas.montagem.comum import Fontes
from motor.memoria.loja import Loja
from tests.test_onda8_direcao import _HF_LER_REAL, _biblioteca, _edl_de_fala, _rodar
from tests.test_onda8_fluxo import _arm_local, _edl_base, _qa
from tests.test_onda8_portao import PAL, S0, TRECHOS, _cena, _edl_sintetico, _fontes_reais, _real_json

HF_OK = lambda: None  # noqa: E731
HF_FORA = lambda: "HyperFrames não está nesta máquina"  # noqa: E731


@pytest.fixture()
def nav(dados):
    return _biblioteca(dados, grande=True)


@pytest.fixture()
def hf_medido(monkeypatch):
    """Provas com o contraste próprio medido nos blocos de legenda (o que o `provar.py` novo grava no servidor)."""
    def ler():
        reg, prv = _HF_LER_REAL()
        return reg, {k: ({**v, "contraste_proprio": 9.0} if k.startswith("hf_leg_") and v.get("ok") else v) for k, v in prv.items()}
    monkeypatch.setattr(OV, "_hf_ler", ler)


# ================================================================== direção
def test_bloco_hf_que_nao_entrou_sai_da_direcao_guardada_e_a_reresolucao_fica_igual(nav, hf_medido):
    """Filme entregue com a legenda do kit porque o HyperFrames não estava na máquina: a troca de música (re-resolução sem
    diretor, `_resolver_uma`) com o HyperFrames JÁ instalado não muda a legenda nem ganha transição. Antes o pedido ficava na
    direção guardada e voltava sozinho. E a legenda que a conferência reprovou não volta num «troca a música»."""
    def ajuste(d):
        d["acervo"] = {"legenda": {"id": "hf_leg_destaque"}}
        d["blocos"][0]["saida_hf"] = "hf_tr_flash"
    ped = {"texto": "reel do evento", "tipo_video": "evento"}
    _c, r, cat, an = _rodar(ped, ajuste, acervo=nav, hf_estado=HF_FORA)
    entregue, guardada = r["edl"], r["direcao"]
    assert not str(entregue["legendas"]["modelo"]).startswith("hf_")
    assert "legenda" not in (guardada.get("acervo") or {}) and not any(b.get("saida_hf") for b in guardada["blocos"])
    assert validar.erros("direcao", guardada) == []
    de_novo, prob = D._resolver_uma(copy.deepcopy(guardada), catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido=ped,
                                    trilhas=TRILHAS, acervo_nav=nav, hf_estado=HF_OK)       # o HyperFrames agora está na máquina
    assert prob == [] and de_novo["legendas"]["modelo"] == entregue["legendas"]["modelo"]
    assert not [m for m in de_novo["motion"] if (m.get("props") or {}).get("hf")]
    # a conferência reprovou a legenda HyperFrames: a correção sai com a do kit, e a guardada dela não traz o bloco de volta
    d = {"linguagem": "bastidor_vivo", "acervo": {"legenda": {"id": "hf_leg_destaque"}, "lut": {"id": "cinema-quente"}}}
    e = _edl_de_fala()
    D.aplicar_no_edl(d, e, hf_estado=HF_OK, sem_hf=True)
    assert e["legendas"]["modelo"] == "legenda_cinetica" and d["acervo"] == {"lut": {"id": "cinema-quente"}}
    e2 = _edl_de_fala()
    assert D.aplicar_no_edl(d, e2, hf_estado=HF_OK) == [] and e2["legendas"]["modelo"] == "legenda_cinetica"
    # o que ENTROU continua na direção (a guardada re-resolve com o bloco)
    d3 = {"linguagem": "bastidor_vivo", "acervo": {"legenda": {"id": "hf_leg_destaque"}}, "blocos": [{"id": "B1", "saida_hf": "hf_tr_flash"}]}
    e3 = _edl_de_fala()
    D.aplicar_no_edl(d3, e3, hf_estado=HF_OK)
    assert e3["legendas"]["modelo"] == "hf_leg_destaque" and d3["acervo"]["legenda"]["id"] == "hf_leg_destaque" and d3["blocos"][0]["saida_hf"] == "hf_tr_flash"


def test_legenda_hf_sem_contraste_medido_nao_e_oferecida_nem_aceita(nav):
    """As provas de hoje (packages/kit/hyperframes/provas.json) não têm `contraste_proprio`: nenhum bloco de legenda é oferecido
    ao diretor nem entra em filme, até o `provar.py` novo rodar no servidor. As transições não dependem dessa medida."""
    _reg, prv = _HF_LER_REAL()
    sem_medida = [k for k, v in prv.items() if k.startswith("hf_leg_") and v.get("ok") and not isinstance(v.get("contraste_proprio"), (int, float))]
    if not sem_medida:
        pytest.skip("as provas desta máquina já têm o contraste próprio medido")
    por = LING.hyperframes_por_funcao()
    assert not {b["id"] for b in por.get("legenda", [])} & set(sem_medida) and por.get("transicao")
    assert not LING.hf_aceito(sem_medida[0], None, "legenda")
    def ajuste(d):
        d["acervo"] = {"legenda": {"id": "hf_leg_destaque"}}
    c, r, _cat, _an = _rodar({"texto": "reel do evento", "tipo_video": "evento"}, ajuste, acervo=nav, hf_estado=HF_OK)
    assert not str(r["edl"]["legendas"]["modelo"]).startswith("hf_") and "hf_leg_" not in c.catalogos[0] and "hf_tr_" in c.catalogos[0]
    assert any("hf_leg_destaque" in a and "sem prova em quadro" in a for a in r["edl"]["origem"]["avisos"])


def test_correcao_com_o_mesmo_id_de_filtro_da_versao_entregue_nao_troca_a_cor(nav):
    """Todo filme desde a onda 5b tem o padrão da linguagem gravado na direção com o id antigo («cinema-quente», Super Kal
    v8/v9). Numa correção que não é recriação, o id igual ao da versão anterior fica: antes virava a gêmea «-pele» (ou outra
    família) num ajuste que não pediu cor, e a troca de música mantinha o antigo (duas cores para o mesmo filme)."""
    fichas = {i["id"] for i in nav["lut"]}
    assert {"cinema-quente", "cinema-quente-pele"} <= fichas
    ant = {"acervo": {"lut": {"id": "cinema-quente", "intensidade": 0.4}}, "blocos": [{"id": "B1", "acervo": {"lut": {"id": "bleach-bypass"}}}]}
    d = copy.deepcopy(ant)
    assert D.escolher_acervo(d, nav=nav, pessoa=True, anterior=ant) == [] and d == ant
    # filme NOVO (sem versão anterior): o reprovado na prova de pele continua virando o protegido
    novo = {"acervo": {"lut": {"id": "cinema-quente"}}}
    rastro = D.escolher_acervo(novo, nav=nav, pessoa=True)
    assert novo["acervo"]["lut"]["id"] == "cinema-quente-pele" and rastro[0]["como"] != "id"
    # e o pedido de OUTRO id na correção é atendido como sempre
    outro = {"acervo": {"lut": {"id": "noturno"}}}
    D.escolher_acervo(outro, nav=nav, pessoa=True, anterior=ant)
    assert outro["acervo"]["lut"]["id"] == "noturno-pele"


def test_reserva_da_transicao_hf_volta_no_tempo_original_do_kit(monkeypatch, tmp_path):
    """Se o render do bloco falha, a transição do kit volta como era (0,30 s em volta do corte), não com a duração do bloco
    HyperFrames (1 a 2,2 s; começando no corte nos de entrada coberta), fora de sincronia com o efeito do vídeo."""
    for bloco in ("hf_tr_flash", "hf_tr_rabisco", "hf_tr_colagem"):
        kit = {"id": "trans_B1", "modelo": "transicao", "de": 3.85, "ate": 4.15, "props": {"tipo": "whip", "corte": 4.0}}
        edl = _edl_de_fala(motion=[copy.deepcopy(kit)])
        D.aplicar_no_edl({"linguagem": "bastidor_vivo", "blocos": [{"id": "B1", "saida_hf": bloco}]}, edl, hf_estado=HF_OK)
        cam = next(m for m in edl["motion"] if (m.get("props") or {}).get("hf") == bloco)
        assert (cam["de"], cam["ate"]) != (3.85, 4.15) and validar.erros("edl", edl) == []
        monkeypatch.setattr(OV, "_hf_disponivel", lambda: "tempo esgotado")
        cena, prontos, av = OV._hf_preparar(edl, OV.cena_do_edl(edl), tmp_path, 1.0, 2)
        volta = [c for c in cena["camadas"] if c["modelo"] == "transicao"]
        assert prontos == [] and len(volta) == 1 and (volta[0]["de"], volta[0]["ate"]) == (3.85, 4.15), bloco
        assert volta[0]["props"] == {"tipo": "whip", "corte": 4.0} and "ficou a de sempre" in av[0]


def test_apoio_por_frase_ligado_no_fluxo_e_o_seguro(dados, monkeypatch):
    """O que `_dirigir` liga (`_buscador_broll` e `apoio_por_frase` da direção) é o passo de etapas/broll_frase: o achado fraco
    que a etapa do catálogo guardou (nota 0,033: «sacola de compras» errada, medida de 16/12) NÃO entra, o plano que já é fundo do
    bloco NÃO se repete e um momento de FALA não vira imagem de apoio. Antes entrava M01.2 com nota 0,033 sobre o próprio fundo."""
    from motor.etapas import armazem_b
    from motor.etapas import broll_busca as BR
    cfg = types.SimpleNamespace(dados=str(dados))
    ctx = types.SimpleNamespace(cfg=cfg, projeto="p1", armazenamento=_arm_local(dados))
    arm = armazem_b.Armazem(ctx)
    cat = {"projeto": "p1", "clipes": [{"id": "C01", "arquivo": "a001", "dur": 30.0, "momentos": [
        {"id": "M01.1", "t0": 0.0, "t1": 6.0, "tipo": "fala_dono", "desc": "homem falando no carro"},
        {"id": "M01.2", "t0": 6.0, "t1": 12.0, "tipo": "broll", "desc": "rua pela janela"},
        {"id": "M01.3", "t0": 12.0, "t1": 18.0, "tipo": "ambiente", "desc": "fachada"}]}]}
    arm.gravar_json("projetos/p1/broll.json", {"achados": {
        "sacola de compras": [{"origem": "projeto", "clipe": "a001", "t0": 6.5, "t1": 9.0, "tq": [7.0], "nota": 0.033}],
        "rua pela janela": [{"origem": "projeto", "clipe": "a001", "t0": 6.5, "t1": 9.0, "tq": 7.0, "nota": 0.41}],
        "homem falando": [{"origem": "projeto", "clipe": "a001", "t0": 1.0, "t1": 4.0, "tq": 2.0, "nota": 0.94}]}})
    monkeypatch.setattr(BR, "disponivel", lambda _cfg: True)
    monkeypatch.setattr(BR, "buscar", lambda *a, **k: {})
    buscar = D._buscador_broll(arm, ctx)
    assert callable(buscar) and buscar(["sacola de compras"]) == {"sacola de compras": []}      # abaixo da nota mínima medida (0,10)

    def d_com(frase, fundo=None):
        return {"blocos": [{"id": "B1", **({"fundo_de": fundo} if fundo else {}), "cobertura": [{"busca": frase, "sobre": None, "dur": 1.5}]}]}
    d = d_com("sacola de compras", "M01.2")
    r = D.apoio_por_frase(d, cat, buscar)
    assert d["blocos"][0]["cobertura"] == [] and r[0]["m"] is None and "sacola de compras" in r[0]["motivo"]
    d = d_com("rua pela janela", "M01.2")                                        # a imagem boa já é o fundo do bloco: não repete
    r = D.apoio_por_frase(d, cat, buscar)
    assert d["blocos"][0]["cobertura"] == [] and "plano não se repete" in r[0]["motivo"]
    d = d_com("rua pela janela")
    assert D.apoio_por_frase(d, cat, buscar)[0]["m"] == "M01.2" and d["blocos"][0]["cobertura"][0]["m"] == "M01.2"
    d = d_com("homem falando")                                                   # nota 0,94, mas é momento de fala
    r = D.apoio_por_frase(d, cat, buscar)
    assert d["blocos"][0]["cobertura"] == [] and "momento de fala" in r[0]["motivo"]
    assert BF.momento_do_achado(cat, buscar(["homem falando"])["homem falando"], set())[0] is None
    # sem o modelo nesta máquina o fluxo nem oferece `busca` (None), e nada levanta
    monkeypatch.setattr(BR, "disponivel", lambda _cfg: False)
    assert D._buscador_broll(arm, ctx) is None
    monkeypatch.setattr(BR, "disponivel", lambda _cfg: (_ for _ in ()).throw(RuntimeError("x")))
    assert D._buscador_broll(arm, ctx) is None


def test_escolha_do_acervo_sem_id_fora_do_diretor_sai_com_aviso_e_o_filme_resolve():
    """Direção manual ou guardada editada com `lut {familia}` ou `lut {}` (o schema aceita): nada é sorteado fora do caminho do
    diretor quando o acervo não está à mão. Antes sumia em silêncio; agora sai com aviso e vale o padrão da linguagem."""
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    d = direcao()
    d["acervo"] = {"lut": {"familia": "pb"}, "textura": {}, "legenda": {"personalidade": "adesivo"}}
    d["blocos"][1]["acervo"] = {"lut": {"familia": "cinema-quente", "forca": "forte"}}
    assert validar.erros("direcao", d) == []
    edl, prob = D._resolver_uma(d, catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido={"texto": "reel"}, trilhas=TRILHAS)
    assert prob == [] and validar.erros("edl", edl) == [] and "acervo" not in d
    av = edl["origem"]["avisos"]
    assert any("acervo (filme)" in a and "familia «pb»" in a and "padrão da linguagem" in a for a in av)
    assert any("acervo (filme)" in a and "`textura` veio sem id" in a for a in av)
    assert any("acervo (bloco B2)" in a and "«cinema-quente»" in a for a in av)
    assert D._sem_familia_solta({"acervo": {"lut": {"id": "noturno"}}}) == []        # com id: nada sai, nada avisa


def test_bloco_do_acervo_com_ficha_torta_nao_derruba_a_direcao(nav, monkeypatch):
    """Uma ficha navegável sem `familia` quebrava `acervo_para_prompt` (KeyError) e a direção inteira caía. Agora a direção
    segue sem o bloco do acervo (o padrão da linguagem), e o aviso de exceção não leva caminho do servidor."""
    torto = {**nav, "lut": [{k: v for k, v in i.items() if k != "familia"} for i in nav["lut"]]}
    c, r, _cat, _an = _rodar({"texto": "reel do evento", "tipo_video": "evento"}, acervo=torto, hf_estado=HF_FORA)
    assert validar.erros("edl", r["edl"]) == [] and "ACERVO DO SERVIDOR" not in c.catalogos[0]
    monkeypatch.setattr(D, "aplicar_no_edl", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("/opt/hyperframes/registro.json")))
    def ajuste(d):
        d["blocos"][0]["saida_hf"] = "hf_tr_flash"
    _c, r2, _cat, _an = _rodar({"texto": "reel do evento", "tipo_video": "evento"}, ajuste, acervo=nav, hf_estado=HF_OK)
    aviso = next(a for a in r2["edl"]["origem"]["avisos"] if "não entraram" in a)
    assert "FileNotFoundError" in aviso and "/opt/" not in aviso


# ================================================================== fluxo
def test_fila_nao_pede_musica_que_o_dono_tirou_e_nao_empilha_pedido_por_tentativa(dados, monkeypatch):
    from motor import config
    from motor.ferramentas import fila_geracao as FG
    monkeypatch.delenv("EDITOR_FERRAMENTAS_PAGAS", raising=False)
    cfg, arm = config.carregar(), _arm_local(dados)
    base = {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 28.0, "trilha": None}
    # (1) o dono tirou a música por ajuste: restrição viva, ajuste herdado ou o texto do ajuste. Nada de pedido de música.
    for origem in ({"restricoes": ["sem_musica"]}, {"ajustes": {"sem_trilha": True}}, {"pedido": "Tira a música, só a voz"}):
        assert FG.pedidos_do_filme(cfg, arm, "p_sem", "v2", {**base, "origem": origem}) == [], origem
    assert FG.filme_sem_musica_a_pedido({"origem": {}}, {"texto": "quero sem trilha"}) and not FG.filme_sem_musica_a_pedido({"origem": {}}, {"texto": "música alegre"})
    # (2) três tentativas internas do mesmo filme (conceito e apoio mudam a cada direção): UM pedido de música, e o apoio da
    #     tentativa descartada é cancelado
    def edl(conceito, frase):
        return {**base, "origem": {"conceito": conceito, "avisos": [f"apoio por frase «{frase}» no bloco B2: nenhuma imagem do material serve; o item saiu e o bloco segue"]}}
    p1 = FG.pedidos_do_filme(cfg, arm, "p1", "v10", edl("feira animada", "mão pegando fruta"), interna=True)
    p2 = FG.pedidos_do_filme(cfg, arm, "p1", "v11", edl("domingo de promoção", "carrinho cheio"), interna=True)
    p3 = FG.pedidos_do_filme(cfg, arm, "p1", "v12", edl("o preço que vira festa", "carrinho cheio"), interna=True)
    assert sorted(x["funcao"] for x in p1) == ["broll", "musica"]
    musica = {x["id"] for p in (p1, p2, p3) for x in p if x["funcao"] == "musica"}
    assert len(musica) == 1
    abertos = FG.listar(arm, estado="aberto", projeto="p1")
    assert sorted((x["funcao"], x["prompt"]) for x in abertos) == [("broll", "carrinho cheio"), ("musica", "feira animada")]
    assert all(x["versao_tecnica"] == "v12" and x["versao"] is None for x in abertos)             # apontam para a tentativa viva
    cancelados = FG.listar(arm, estado="cancelado", projeto="p1")
    assert [x["prompt"] for x in cancelados] == ["mão pegando fruta"] and "substituída" in cancelados[0]["motivo"]
    # (3) a versão seguinte ganhou trilha: o pedido de música do fluxo fecha; pedido aberto POR COMANDO nunca é tocado
    manual = FG.gravar(arm, funcao="voz", ferramenta="elevenlabs_voz", prompt="locução do dono", formato=None, onde_entra=None, projeto="p1")
    FG.pedidos_do_filme(cfg, arm, "p1", "v13", {**base, "trilha": {"chave": "biblioteca/trilhas/a.wav"}, "origem": {}}, interna=False)
    assert [x["id"] for x in FG.listar(arm, estado="aberto", projeto="p1")] == [manual["id"]]
    assert FG.resumo(arm, "p1")["abertos"] == 1


def test_juri_compara_com_a_versao_que_o_dono_recusou_ao_pedir_mudanca(dados):
    """Quando o dono pede mudança, a versão que ele viu vira 'reprovada' no banco (api/direcao). O júri ficava mudo («primeira
    versão aprovada») no caminho mais comum de uma versão nova. Agora ela é a referência, se a conferência dela aprovou."""
    from motor import banco, config
    from motor.etapas.qa import juri_cego as J
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado) VALUES ('p1','t',?,?)", (t, t))
    for vid, est in (("v1", "reprovada"), ("v2", "reprovada_qa"), ("v3", "tentativa_reprovada"), ("v4", "montada")):
        con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (vid, "p1", est, t))
    arm = _arm_local(dados)
    for vid in ("v1", "v2", "v3", "v4"):
        arm.gravar_json(f"saidas/p1/{vid}/edl.json", _edl_base())
        arm.gravar_json(f"saidas/p1/{vid}/qa.json", _qa())
    assert J.anterior_aprovada(arm, "p1", "v4", con=con) == "v1"                   # recusada pelo dono, aprovada na conferência
    item = J.aviso_da_conferencia(arm, "p1", "v4", con=con, qa=_qa(primeiro=2.0, maior=6.0, buracos=2), gravar=False)
    assert item is not None and item["valor"]["contra"] == "v1" and item["bloqueia"] is False
    assert "antes de entregar" not in item["detalhe"]                              # a entrega já foi enfileirada: a frase não promete
    arm.gravar_json("saidas/p1/v1/qa.json", _qa(aprovado=False))                   # recusada E reprovada na conferência: não serve
    assert J.anterior_aprovada(arm, "p1", "v4", con=con) is None


def test_teto_por_versao_enxerga_o_gasto_sem_versao_e_api_sem_preco_nao_e_gratis(dados):
    from motor import config
    from motor import ferramentas_registro as R
    cfg = config.carregar()
    R.registrar_uso(cfg, "lyria_3_pro", projeto="p1", custo_usd=0.45, livro=False, detalhe="música gerada na direção")   # sem versão
    assert R.gasto_da_versao(cfg, "p1", "v2") == 0.45                              # antes: 0 (o teto dizia que cabia tudo de novo)
    assert R.gasto_da_versao(cfg, "p1", "v2", agora=time.time() + R.SEM_VERSAO_VALE_S + 60) == 0.0   # gasto velho não prende o projeto
    assert R.gasto_da_versao(cfg, "p2", "v2") == 0.0 and R.gasto_da_versao(cfg, "p1", None) == 0.45
    R.registrar_uso(cfg, "scribe_api", projeto="p1", custo_usd=None, detalhe="transcrição")
    scribe = next(u for u in R.ler_usos(cfg) if u["ferramenta"] == "scribe_api")
    assert scribe["custo_usd"] == 0.0 and scribe["estimado"] is True and scribe["preco_a_conferir"] is True
    R.registrar_uso(cfg, "faster-whisper", projeto="p1", custo_usd=0.0)
    assert not next(u for u in R.ler_usos(cfg) if u["ferramenta"] == "faster-whisper").get("preco_a_conferir")


def test_indice_de_broll_nao_prende_a_analise_e_o_gancho_registra(dados, monkeypatch, caplog):
    from motor import banco, config, pipeline
    from tests.test_onda8_fluxo import VetorizadorFalso
    cfg = config.carregar()
    arm = _arm_local(dados)
    # outro indexador segura a trava do projeto: a análise não espera 10 min; o índice é incremental e pega o clipe depois
    with BF._trava_do_projeto(cfg, "p1", 1.0):
        t0 = time.time()
        rel = BF.indexar_na_leitura(cfg, arm, "p1", analises=[{"arquivo": {"id": "a001"}}], vetorizador=VetorizadorFalso(), espera_s=0.3)
        assert rel["feito"] is False and "outro indexador" in rel["motivo"] and time.time() - t0 < 5
    assert BF.ESPERA_TRAVA_S <= 30
    # o worker joga o retorno do gancho fora: o registro da peça ausente fica no log do servidor
    monkeypatch.delenv("EDITOR_SIGLIP", raising=False)
    monkeypatch.delenv("EDITOR_VISAO_PY", raising=False)
    con = banco.conectar(cfg.banco)
    ctx = types.SimpleNamespace(con=con, cfg=cfg, armazenamento=arm, projeto="p1", job={"projeto": "p1", "etapa": "analise"})
    with caplog.at_level(logging.INFO, logger="motor.pipeline"):
        pipeline.apos_etapa(ctx, "analise", {})
    assert any("índice de b-roll não rodou" in m and "SigLIP" in m for m in caplog.messages)


# ================================================================== portão
def test_ponta_firme_nao_volta_para_cima_da_fala_alheia_depois_dos_cortes_pelo_som(tmp_path, monkeypatch):
    """O aparo tira a ponta de cima da fala de outra pessoa e a deixa FIRME (`origem.pontas_firmes`); a marca dos cortes pelo som
    acompanha a voz nova. Se os cortes da montagem ou do portão levarem a ponta de volta para fora («frase completa»),
    `preparar_som` os refaz a partir do EDL de antes com a ponta forçada no ponto firme."""
    from motor.etapas.montagem import audio as AU
    from motor.etapas.montagem import cortes as C
    wav = _cena(tmp_path / "c", TRECHOS, PAL)
    edl = _edl_sintetico(wav)
    edl["origem"]["cortes_audio"] = {"algo": C.ALGO, "voz": C.hash_voz(edl["voz"])}
    assert CL.aparar_ponta(edl, "V1", "s0", 1.8) > 0
    assert edl["origem"]["pontas_firmes"] == [{"id": "V1", "ponta": "s0", "s": 1.8}]
    assert C.ja_ajustado(edl)                                                     # a marca acompanhou: os cortes não rodam de novo
    assert CL.pontas_firmes(edl) == {"V1": {"s0": 1.8}} and CL.ponta_firme_andou(edl, {"V1": {"s0": 1.8}}) == []
    # os cortes pelo som «deixam a frase começar antes»: a ponta volta para 0,72 s (por cima de «deixa ver», de outra pessoa)
    chamadas = []

    def cortes_falsos(e, fontes, cfg=None, *, forcar_marca=False, forcar=None):
        chamadas.append(forcar)
        if not forcar:
            e["voz"][0]["s0"] = S0                                                # o que o ajuste de verdade fazia
        return {"estado": "ajustado", "mexidas": 1, "juntadas": 0, "notas": []}
    monkeypatch.setattr(AU.CORTES, "ajustar_edl", cortes_falsos)
    limpo = copy.deepcopy(edl)
    rel = AU.preparar_som(edl, Fontes(edl, None, None), None, sincronizar=lambda *a: None)
    assert chamadas == [None, {"V1": {"s0": 1.8}}]                                # refeito com a ponta forçada no ponto firme
    assert edl["voz"][0]["s0"] == 1.8 and edl["voz"] == limpo["voz"] and rel["cortes"]["refirmadas"] == ["V1: começo de 1.80 para 0.72 s"]
    # ponta firme que os cortes respeitam: uma chamada só, nada refeito
    chamadas.clear()
    monkeypatch.setattr(AU.CORTES, "ajustar_edl", lambda e, f, c=None, **k: chamadas.append(k.get("forcar")) or {"estado": "sem_mudanca"})
    AU.preparar_som(edl, Fontes(edl, None, None), None, sincronizar=lambda *a: None)
    assert chamadas == [None]
    # a peça virou outro trecho (o diretor trocou): a ponta firme não vale mais e sai da lista
    edl["voz"][0]["s0"], edl["voz"][0]["s1"] = 4.4, 5.9
    assert CL.pontas_firmes(edl) == {} and "pontas_firmes" not in edl["origem"]


def test_cortes_pelo_som_do_portao_nao_devolvem_a_ponta_aparada_no_caso_real(tmp_path):
    """Super Kal v9: o conserto apara o fim da B10.0.1 em 56,33 s (fora de «não foi, meu irmão, que»). No código de antes do
    fecho, `prevoo.preparar_edl` (os cortes pelo som) devolvia o fim a 57,13 s e o portão segurava a mesma ponta de novo. Vale
    com a marca dos cortes no EDL (filme já montado) e sem ela (tentativa que o portão segurou antes de montar), e as duas dão
    o MESMO filme."""
    e9 = _fontes_reais(tmp_path, _real_json("edl_v9.json"))
    e = copy.deepcopy(e9)
    assert CL.aparar_ponta(e, "B10.0.1", "s1", 56.33) > 0.7
    saidas = []
    for sem_marca in (False, True):
        x = copy.deepcopy(e)
        if sem_marca:
            x["origem"].pop("cortes_audio", None)
        prep, _notas = PV.preparar_edl(x, Fontes(x, None, None), None)
        b10 = next(v for v in prep["voz"] if v["id"] == "B10.0.1")
        assert abs(b10["s1"] - 56.33) < 0.02, (sem_marca, b10["s1"])
        assert [z["id"] for z in PV.conferir_linha_do_tempo(prep)] == [z["id"] for z in PV.conferir_linha_do_tempo(e9)]
        saidas.append(prep)
    for k in ("voz", "planos", "motion", "legendas", "duracao"):
        assert saidas[0][k] == saidas[1][k], k


def test_estender_nao_anda_por_cima_de_fala_de_outra_pessoa(tmp_path):
    """A saída «estender até o fim de frase limpo» comparava a continuação com a cauda da peça, que no defeito É a fala alheia:
    dava «a mesma pessoa continuando», as palavras alheias entravam no texto e na legenda e a régua ficava cega (Super Kal:
    «Deus abençoe Eu acho que não foi meu irmão que funcionou...»). Com a marca do resolvedor ou com fala alheia na ponta, recusa."""
    e9 = _fontes_reais(tmp_path, _real_json("edl_v9.json"))
    f9 = Fontes(e9, None, None)
    v = next(x for x in e9["voz"] if x["id"] == "B10.0.1")
    ouv = CL._Ouvido(e9, f9, None)
    assert CL.outra_pessoa_marcada(e9, v, "fim")                                   # a v9 real traz o aviso do resolvedor
    r = CL.estender_limpo(e9, v, ouv, f9)
    assert r and "recusa" in r and "outra pessoa" in r["recusa"]
    sem_marca = copy.deepcopy(e9)
    sem_marca["origem"]["avisos"] = [a for a in sem_marca["origem"]["avisos"] if "F04.15" not in str(a)]
    (sem_marca["origem"].get("cortes_vale") or {}).pop("outras", None)
    v2 = next(x for x in sem_marca["voz"] if x["id"] == "B10.0.1")
    r2 = CL.estender_limpo(sem_marca, v2, CL._Ouvido(sem_marca, Fontes(sem_marca, None, None), None), Fontes(sem_marca, None, None))
    assert r2 and "recusa" in r2 and "não é do texto dela" in r2["recusa"]           # a peça já termina em fala fora do texto
    # no conserto: o alvo com fala alheia que já tentou a pausa não é «consertado» estendendo
    falha = {"id": "fala_cortada", "ok": False, "bloqueia": True, "detalhe": "x", "valor": {"problemas": [
        {"id": "B10.0.1", "onde": "fim", "t": 43.3, "fonte": "C04", "s": 57.13, "palavra": "que", "motivo": "x", "reguas": ["borda_alheia"],
         "alheia": {"s": [56.4, 57.1], "palavras": "não foi, meu irmão, que", "n": 5, "limite": 56.36, "fala_s": 0.6, "outra": "altura da voz"}}]}}
    voltou = copy.deepcopy(e9)
    voltou["origem"][CL.MEMORIA] = {"alvos": [], "tentou": {"fala_cortada:C04@57:fim": ["pausa", "recuo_limpo", "trocar_trecho_diretor"]}}
    novo, feitos, _rest = CL.consertar(voltou, {"regua": AV.REGUA_AUDIO, "checagens": [falha]}, fontes=Fontes(voltou, None, None))
    assert not any("a fala segue até o fim de frase limpo" in f for f in feitos)
    assert "funcionou" not in str(next(x for x in novo["voz"] if x["id"] == "B10.0.1").get("texto"))


def test_medir_de_novo_nao_desmente_o_relatorio_fresco(tmp_path):
    """(1) A ponta que o portão segurou com PROVA de outra pessoa (assinatura de voz, que esta máquina não tem) continua
    confirmada quando as palavras alheias ainda estão lá: a prova do relatório vale. (2) Relatório carimbado com a régua de hoje
    não vira «conferência feita com régua antiga»: o conserto age nele. Só o relatório sem carimbo pode ser desmentido."""
    wav = _cena(tmp_path / "c", TRECHOS, PAL)
    edl = _edl_sintetico(wav)
    fontes = Fontes(edl, None, None)
    pr = {"id": "V1", "onde": "inicio", "t": 1.0, "fonte": "A", "s": S0, "palavra": "olha", "motivo": "começa levando «deixa ver»",
          "reguas": ["borda_alheia"], "alheia": {"s": [0.8, 1.6], "palavras": "deixa ver", "n": 2, "limite": 2.0, "fala_s": 0.8,
                                                 "outra": "assinatura 0.00 (outra pessoa abaixo de 0.42)"}}
    fc = {"id": "fala_cortada", "ok": False, "bloqueia": True, "detalhe": "x", "valor": {"problemas": [pr]}}
    # sem medida própria de outra pessoa aqui (o ouvido do teste não tem assinatura e a altura fica perto): vale a do relatório
    ouv = CL._Ouvido(edl, fontes, None)
    ouv.memo["assinador"] = None
    med = CL.remedir(edl, {"fala_cortada": fc}, fontes, None, ouv)
    assert med["fala_cortada"]["confirma"] is True and med["fala_cortada"]["problemas"][0]["alheia"]["outra"]
    # relatório fresco de tom de sala que a medida barata não reproduz: o conserto age (tira o tom), sem a nota de régua antiga
    from tests.test_onda8_portao import _edl_tom
    wav2 = _cena(tmp_path / "t", [(2.0, 0.5, 130, 0.25), (2.6, 0.7, 130, 0.25)], [[2.0, 2.5, "olha", 0.9], [2.6, 3.3, "aqui", 0.9]])
    et = _edl_tom(wav2)
    rel = {"checagens": [{"id": "tom_sala_sem_voz", "ok": False, "bloqueia": True, "valor": {"difuso": True, "modulacao_db": 6.84},
                          "detalhe": "tom de sala difuso: modulação do envelope 6.8 dB"}]}
    fresco, feitos, _ = CL.consertar(et, {**rel, "regua": AV.REGUA_AUDIO}, fontes=Fontes(et, None, None))
    assert fresco["tom_sala"] != et["tom_sala"] and not any(f.startswith("nada a consertar") for f in feitos)
    assert not any("régua antiga" in str(r) for r in (fresco.get("qa") or {}).get("riscos") or [])
    antigo, feitos_a, _ = CL.consertar(et, rel, fontes=Fontes(et, None, None))     # sem carimbo: mede de novo e não mexe (como antes)
    assert antigo["tom_sala"] == et["tom_sala"] and feitos_a[0].startswith("nada a consertar")
    # o portão e a conferência carimbam o relatório, e o contrato aceita
    rp = PV.relatorio_portao("p", "v1", {"aprovado": False, "checagens": [], "tempo_s": 1.0})
    assert rp["regua"] == AV.REGUA_AUDIO and validar.erros("qa", rp) == []


def test_plano_em_sincronia_acompanha_o_aparo_do_comeco_da_fala():
    """edl_v3 real: o plano que mostra a fala nasce em 21,7450 s e a voz em 21,7454 s (arredondamento). Aparar o começo da peça
    deixava um plano de 0,26 s mostrando o trecho retirado, com a boca 1 s fora da voz, e nenhuma checagem via."""
    e3 = _real_json("edl_v3.json")
    linha_antes = [x["id"] for x in PV.conferir_linha_do_tempo(e3)]               # o que o v3 real já trazia (nada a ver com o aparo)
    v = next(x for x in e3["voz"] if x["id"] == "B4.1.0")
    antes = CL._planos_em_sincronia(e3, v)
    assert "P09p0p1" in antes
    assert CL.aparar_ponta(e3, "B4.1.0", "s0", 41.21) > 0.8
    v = next(x for x in e3["voz"] if x["id"] == "B4.1.0")
    for p in e3["planos"]:
        a, b = max(float(p["t0"]), float(v["t0"])), min(float(p["t1"]), float(v["t1"]))
        if p["id"] in antes and b - a > 0.05:
            tm = (a + b) / 2
            assert abs(CL._fonte_no_tempo(p, tm) - CL._fonte_no_tempo(v, tm)) < 0.05, p["id"]
    assert [x["id"] for x in PV.conferir_linha_do_tempo(e3)] == linha_antes and validar.erros("edl", e3) == []


def test_ensaio_do_conserto_no_portao_so_conta_saida_de_verdade(tmp_path, monkeypatch):
    """`prevoo._conserto_tem_saida` decide se o portão para e pergunta ao dono. Antes qualquer «feito» contava. Agora só conta
    quando nenhuma checagem que barra fica sem conserto, o filme muda e o EDL é válido."""
    edl = _edl_base()                                                              # EDL válido no contrato (o exemplo do schema)
    assert validar.erros("edl", edl) == []
    fontes = object()                                                              # só precisa existir: o conserto é de mentira
    falhas = [{"id": "fala_cortada", "detalhe": "x", "valor": {"problemas": []}}, {"id": "voz_externa", "detalhe": "x", "valor": {}}]
    visto = {}

    def falso(resultado):
        def consertar(e, qa, **k):
            visto["regua"] = qa.get("regua")
            novo = copy.deepcopy(e)
            if resultado.get("muda"):
                novo["duracao"] = e["duracao"] - 0.5
            return novo, resultado["feitos"], resultado["restantes"]
        return consertar
    for resultado, esperado in (({"feitos": ["apoio P00 entra mudo"], "restantes": ["fala_cortada"], "muda": True}, False),   # parcial: o trecho esgotado continua
                                ({"feitos": ["nada a consertar: ..."], "restantes": [], "muda": False}, False),               # filme igual não vira versão
                                ({"feitos": [], "restantes": ["fala_cortada"], "muda": False}, False),
                                ({"feitos": ["V1: começo em 1,80 s"], "restantes": [], "muda": True}, True)):
        monkeypatch.setattr(CL, "consertar", falso(resultado))
        assert PV._conserto_tem_saida(edl, falhas, fontes, None) is esperado, resultado
    assert visto["regua"] == AV.REGUA_AUDIO                                       # o ensaio leva o carimbo: o relatório é o de agora
    # conserto que devolve EDL fora do contrato não é saída (o caminho real, direcao._conserto_local, recusaria)

    def quebra(e, qa, **k):
        novo = copy.deepcopy(e)
        novo["duracao"] = "trinta"
        return novo, ["V1: começo em 1,80 s"], []
    monkeypatch.setattr(CL, "consertar", quebra)
    assert PV._conserto_tem_saida(edl, falhas, fontes, None) is False


def test_conserto_nao_tira_sozinho_a_unica_fala_de_um_bloco_forte_nem_a_virada():
    def v(i, bloco, t0, t1):
        return {"id": i, "bloco": bloco, "fonte": "A", "s0": 10.0 + t0, "s1": 10.0 + t1, "t0": t0, "t1": t1, "vel": 1.0, "texto": f"fala {i}"}
    edl = {"duracao": 30.0, "fontes": {"A": {}}, "planos": [], "motion": [],
           "blocos": [{"id": "B1", "funcao": "gancho", "intensidade": 4, "t0": 0, "t1": 4}, {"id": "B2", "funcao": "prova", "intensidade": 4, "t0": 4, "t1": 8},
                      {"id": "B3", "funcao": "virada", "intensidade": 3, "t0": 8, "t1": 12}, {"id": "B4", "funcao": "contexto", "intensidade": 3, "t0": 12, "t1": 16},
                      {"id": "B5", "funcao": "prova", "intensidade": 5, "t0": 16, "t1": 22}, {"id": "B6", "funcao": "convite", "intensidade": 3, "t0": 22, "t1": 30}],
           "voz": [v("V1", "B1", 0.5, 3.5), v("V2", "B2", 4.2, 7.4), v("V3", "B3", 8.0, 11.5), v("V4", "B4", 12.0, 15.0),
                   v("V5", "B5", 16.0, 18.5), v("V6", "B5", 19.0, 21.5), v("V7", "B6", 22.5, 29.0)]}
    por = {x["id"]: x for x in edl["voz"]}
    assert CL.pode_tirar(edl, por["V2"]) == (False, "é a única fala de um bloco forte do roteiro (prova, intensidade 4)")
    assert CL.pode_tirar(edl, por["V3"])[1] == "é o bloco de virada do roteiro"
    assert CL.pode_tirar(edl, por["V4"]) == (True, "")                             # contexto, intensidade 3: o roteiro fecha sem ele
    assert CL.pode_tirar(edl, por["V5"]) == (True, "")                             # bloco forte que continua com outra fala
    assert "climax" in CL.NAO_TIRAR and "virada" in CL.NAO_TIRAR
