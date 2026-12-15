"""Onda 1 da releitura de 15/12: "o seu pedido manda" (docs/releitura-editor-2026-12-15.md, itens críticos 1, 2, 3 e 16).

Cada teste aqui falha no código de antes de 15/12 e passa no novo:
- leitor do pedido (motor/pedido.py): classe, itens conferíveis e avisos antes de rodar;
- recriação sem cópia da direção anterior e prompt sem «mantenha IGUAL»/«mude só o necessário»;
- lista viva dos pedidos do projeto, e a correção automática não desfaz item atendido (o @ que o dono tirou não volta);
- versão igual à anterior não monta;
- teto real do laço (o conserto rápido conta; mesma checagem no mesmo ponto para o laço; a melhor versão fica marcada);
- memória: "Pedir ajuste" não vira regra sem a marca, projeto "auto" só com regra sem tipo, migração das regras de reprovação.
"""
import copy
import json
import pathlib
import re

import pytest
from b_sintetico import TRILHAS, analise, direcao
from conversa_util import app_conversa, con, eventos, novo_projeto  # noqa: F401
from motor import pedido as PED
from motor.cerebro import orcamento


# ---------------- (a) o leitor do pedido ----------------
def test_leitor_classifica_recriacao_revisao_e_pontual():
    assert PED.ler("Quero um criativo do zero, com tudo diferente, algo mais viral")["classe"] == "recriacao"
    assert PED.ler("nada mudou, refaz tudo")["classe"] == "recriacao"
    assert PED.ler("muda a música e o gancho")["classe"] == "revisao"
    assert PED.ler("tira a parte do corredor")["classe"] == "pontual"
    assert PED.ler("deixa mais curto", t_player=12.0)["classe"] == "pontual"


def test_leitor_quebra_itens_conferiveis_e_avisa_o_que_o_motor_nao_faz():
    lr = PED.ler("Insta pessoal, documentário cru: tirar logo e @. Manter 4:5")
    ids = {i["id"] for i in lr["itens"]}
    assert {"sem_logo", "sem_arroba", "formato"} <= ids
    assert any("9:16" in a for a in lr["avisos"]) and any("logo" in a for a in lr["avisos"])
    assert {i["id"]: i["possivel"] for i in lr["itens"]}["sem_arroba"] is True
    l3 = PED.ler("coloca um cartão 3D da máquina")
    assert any(i["id"] == "tres_d" and not i["possivel"] for i in l3["itens"]) and any("3D" in a for a in l3["avisos"])
    # "não muda a música" protege a música e não é pedido de música nova
    l4 = PED.ler("não muda a música, só troca o gancho")
    assert l4["manter"] == ["trilha"] and [i["id"] for i in l4["itens"]] == ["gancho_novo"]
    assert [i["id"] for i in PED.ler("Vídeo todo acelerado, fora de tempo")["itens"]] == ["fala_natural"]
    assert [i["id"] for i in PED.ler("abaixa a música uns 4 dB")["itens"]] == ["volume_musica_baixo"]
    um = PED.ler("mude a música também", n_trilhas=1)
    assert not um["itens"][0]["possivel"] and any("só uma música" in a for a in um["avisos"])
    assert PED.ler("Vídeo errado")["vago"] is True and PED.ler("coloca o Ruan antes do Marcos")["vago"] is False


# ---------------- (b) fim da cópia e o prompt da recriação ----------------
ANT = {"conceito": "bastidor calmo", "estilo": "cinetico", "letras": True,
       "gancho": {"texto_tela": ["BASTIDOR CALMO"], "troca": {"risca": "CALMO", "para": "NO TALO"}},
       "trilha": {"id": "t_velha", "clima": "energia"}, "fecho": {"cta": "SIGA A creat.MTT", "arroba": "@creat.mtt"},
       "blocos": [{"id": "B1", "saida": "aba71"}, {"id": "B2", "saida": "corte_batida"}]}


def test_prompt_de_recriacao_nao_manda_manter_e_lista_o_que_nao_repetir():
    from motor.etapas.direcao import montar_prompt
    from motor.memoria.loja import Loja
    corr = {"reprovacao": "quero um criativo do zero, com tudo diferente, algo mais viral", "versao_anterior": "v9", "direcao_anterior": ANT}
    _, _, txt = montar_prompt(Loja(), "", {"texto": "reel"}, correcao=corr)
    assert "mantenha IGUAL" not in txt and "mude só o necessário" not in txt
    assert "DIREÇÃO ANTERIOR" not in txt and "bastidor calmo" in txt          # o conceito vai só no "não repita"
    assert "RECRIAÇÃO" in txt and "NÃO REPITA" in txt
    for pedaco in ("BASTIDOR CALMO", "t_velha", "cinetico", "aba71", "SIGA A creat.MTT"):
        assert pedaco in txt
    assert "corte_batida" not in txt.split("NÃO REPITA")[1]


def test_prompt_de_revisao_diz_que_o_pedido_manda():
    from motor.etapas.direcao import montar_prompt
    from motor.memoria.loja import Loja
    corr = {"reprovacao": "muda a música e o gancho", "versao_anterior": "v4", "direcao_anterior": ANT}
    _, _, txt = montar_prompt(Loja(), "", {"texto": "reel"}, correcao=corr)
    assert "mantenha IGUAL" not in txt and "mude só o necessário" not in txt
    assert "O pedido manda" in txt and "REVISÃO" in txt and "Trocar a música por outra" in txt and "Gancho novo" in txt


class _Cerebro:
    """Diretor de teste: devolve a direção sintética com um gancho e um fecho novos (o que um diretor faria numa recriação)."""
    nome = "gemini"

    def __init__(self, ajustar=None):
        self.pedidos, self.ajustar = [], ajustar

    def dirigir(self, *, pedido_txt, **_):
        self.pedidos.append(pedido_txt)
        d = direcao()
        d["gancho"] = {"texto_tela": ["NOVO GANCHO"]}
        d["fecho"] = dict(d["fecho"], cta="BORA PRO DIRECT")
        if self.ajustar:
            self.ajustar(d)
        return d, orcamento.uso("gemini-4-carbon", entrada=100, saida=100, cerebro="gemini")

    def criticar(self, *, direcao, **_):
        return copy.deepcopy(direcao), orcamento.uso("gemini-4-carbon", entrada=50, saida=50, cerebro="gemini")


def _dirigir(correcao, pedido=None, cerebro=None):
    from motor.etapas import catalogo
    from motor.etapas.direcao import dirigir_e_resolver
    from motor.memoria.loja import Loja
    an = analise()
    pedido = pedido or {"texto": "reel"}
    cat, txt = catalogo.montar([an], pedido, "p_t")
    cer = cerebro or _Cerebro()
    r = dirigir_e_resolver(cerebro=cer, loja=Loja(), catalogo=cat, catalogo_txt=txt, pedido=pedido,
                           analises={an["arquivo"]["id"]: an}, trilhas=TRILHAS, correcao=correcao)
    return cer, r


def test_recriacao_nao_copia_nada_da_direcao_anterior(dados):
    """Antes: «do zero, tudo diferente» não citava gancho nem fecho, e os dois voltavam da versão anterior (set, v9 -> v10)."""
    ant = direcao()
    ant["gancho"] = {"texto_tela": ["BASTIDOR CALMO"]}
    ant["fecho"] = dict(ant["fecho"], cta="SIGA A creat.MTT")
    _, r = _dirigir({"reprovacao": "quero um criativo do zero, com tudo diferente", "versao_anterior": "v9", "direcao_anterior": ant})
    assert r["direcao"]["gancho"]["texto_tela"] == ["NOVO GANCHO"] and r["direcao"]["fecho"]["cta"] == "BORA PRO DIRECT"


def test_recriacao_em_projeto_ultra_chama_os_tres_diretores(dados):
    cer, _ = _dirigir({"reprovacao": "refaz do zero, outro criativo", "versao_anterior": "v2", "direcao_anterior": direcao()},
                      pedido={"texto": "reel", "modo": "ultra"})
    assert len(cer.pedidos) == 3


# ---------------- lista viva (c) ----------------
def test_lista_viva_registra_marca_e_revoga():
    edl_com = {"motion": [{"id": "fecho", "modelo": "fecho", "props": {"cta": ["SIGA"], "apoio": "@creat.mtt", "arroba": "@creat.mtt", "logo": "x"}}],
               "trilha": {"chave": "a.wav", "ganho_db": -14}, "voz": [{"vel": 1.1}], "formato": {"w": 1080, "h": 1920}}
    edl_sem = copy.deepcopy(edl_com)
    PED.reaplicar(edl_sem, [{"id": "sem_arroba"}])
    assert PED.assinatura(edl_sem)["arroba"] is False and edl_sem["motion"][0]["props"]["apoio"] is None
    d = {}
    p1 = PED.registrar(d, "tira o @ do final", PED.ler("tira o @ do final"), de="v8", antes=PED.assinatura(edl_com))
    PED.marcar(d, edl_sem, "v9")
    assert p1["estado"] == "atendido" and p1["itens"][0]["estado"] == "atendido"
    assert [i["id"] for i in PED.desfeitos(PED.vivos(d), edl_com)] == ["sem_arroba"]       # o @ de volta desfaz o pedido
    assert PED.restricoes(PED.vivos(d)) == ["sem_arroba"]
    PED.registrar(d, "volta o @ no final", PED.ler("volta o @ no final"), de="v9", antes=PED.assinatura(edl_sem))
    assert d["pedidos"][0]["estado"] == "revogado" and PED.desfeitos(PED.vivos(d), edl_com) == []


@pytest.fixture()
def projeto(app_conversa, monkeypatch, tmp_path):
    """Projeto com a V1 montada (direção sintética com @creat.mtt no fecho). Devolve (c, pid, arm, cerebro, rodar)."""
    from motor import config
    from motor.api.direcao import _armazem
    from motor.etapas import catalogo
    from motor.etapas import direcao as DIR
    from motor.memoria.loja import Loja
    trilhas = tmp_path / "trilhas.json"
    trilhas.write_text(json.dumps(TRILHAS))
    monkeypatch.setenv("EDITOR_TRILHAS", str(trilhas))
    monkeypatch.delenv("EDITOR_VERTEX_KEY", raising=False)          # sem ajuste direto: o pedido vai ao diretor
    cer = _Cerebro()
    real = DIR._dirigir
    monkeypatch.setattr(DIR, "_dirigir", lambda cerebro, *a, **k: real(cer, *a, **k))
    c = app_conversa().__enter__()
    pid = novo_projeto(c, estado="entregue", versoes=[("v1", "entregue")])
    arm = _armazem(config.carregar())
    an = analise()
    an["arquivo"]["projeto"] = pid
    cat, txt = catalogo.montar([an], {"texto": "reel"}, pid)
    arm.gravar_json(f"projetos/{pid}/catalogo.json", cat)
    arm.gravar_texto(f"projetos/{pid}/catalogo.txt", txt)
    arm.gravar_json(f"derivados/{pid}/{an['arquivo']['id']}/analise.json", an)
    arm.gravar_json(f"projetos/{pid}/pedido.json", {"versao": "1", "projeto": pid, "texto": "reel"})
    d = direcao()
    edl, prob = DIR._resolver_uma(d, catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido={"texto": "reel"}, trilhas=TRILHAS)
    assert edl is not None, prob
    edl["projeto"] = pid
    edl["origem"].update({"versao": "v1", "cerebro": "gemini"})
    arm.gravar_json(f"projetos/{pid}/direcao_1.json", d)
    arm.gravar_json(f"projetos/{pid}/direcoes.json", {"por_entrada": {}, "ultima": 1})
    arm.gravar_json(f"saidas/{pid}/v1/edl.json", edl)

    def rodar():
        from motor import worker
        assert worker.main(["--ate-ocioso", "--etapas", "direcao"]) == 0
    yield c, pid, arm, cer, rodar
    c.__exit__(None, None, None)


def _sql(q, *a):
    k = con()
    try:
        return [dict(r) for r in k.execute(q, a)]
    finally:
        k.close()


def _dados(pid):
    return json.loads(_sql("SELECT dados FROM projetos WHERE id=?", pid)[0]["dados"] or "{}")


def test_reprovar_le_o_pedido_avisa_antes_de_rodar_e_entra_na_lista_viva(projeto):
    c, pid, _, _, _ = projeto
    r = c.post(f"/v1/projetos/{pid}/versoes/v1/reprovar", json={"motivo": "Insta pessoal: tirar logo e @. Manter 4:5"})
    assert r.status_code == 200 and r.json()["leitura"]["classe"] in PED.CLASSES
    avisos = [e["mensagem"] for e in eventos(pid, "aviso")]
    assert any("9:16" in a for a in avisos) and any("logo" in a for a in avisos)          # antes de qualquer direção rodar
    assert any(e["mensagem"].startswith("Li o seu pedido") for e in eventos(pid, "etapa_progresso"))
    lista = _dados(pid)["pedidos"]
    assert lista[0]["de"] == "v1" and {"sem_logo", "sem_arroba", "formato"} <= {i["id"] for i in lista[0]["itens"]}
    job = _sql("SELECT entrada FROM jobs WHERE projeto=? AND etapa='direcao'", pid)[0]
    assert json.loads(job["entrada"])["pedido_id"] == lista[0]["id"]


def test_pedido_sem_arroba_e_atendido_e_a_correcao_automatica_nao_devolve(projeto):
    """"marcos 71": a v8 tirou o @ a pedido do dono; a conferência barrou e a v9, dirigida sozinha, devolveu o @."""
    c, pid, arm, cer, rodar = projeto
    assert c.post(f"/v1/projetos/{pid}/versoes/v1/reprovar", json={"motivo": "tira o @ do final"}).status_code == 200
    rodar()
    v2 = arm.ler_json(f"saidas/{pid}/v2/edl.json")
    assert PED.assinatura(v2)["arroba"] is False and v2["origem"]["restricoes"] == ["sem_arroba"]
    assert _dados(pid)["pedidos"][-1]["estado"] == "atendido"
    # a conferência reprova a V2; o diretor da correção automática escreve o @ de novo no fecho
    cer.ajustar = lambda d: (d["fecho"].update(arroba="@creat.mtt", apoio="siga @creat.mtt"), d.update(gancho={"texto_tela": ["CORRIGIDO"]}))
    k = con()
    try:
        k.execute("UPDATE versoes SET estado='reprovada_qa' WHERE projeto=? AND id='v2'", (pid,))
        k.execute("UPDATE jobs SET estado='cancelado' WHERE projeto=? AND estado='pendente'", (pid,))
        from motor import banco
        banco.enfileirar(k, "direcao", pid, entrada={"corrigir_qa": {"checagens": [{"id": "lufs", "ok": False}]}, "versao_anterior": "v2"})
    finally:
        k.close()
    rodar()
    v3 = arm.ler_json(f"saidas/{pid}/v3/edl.json")
    assert PED.assinatura(v3)["arroba"] is False and v3["origem"]["cerebro"] != "conserto_local"     # veio do diretor
    assert not arm.ler_json(f"projetos/{pid}/direcao_3.json")["fecho"].get("arroba")       # a direção guardada também fica sem @
    # e a regra da casa que exige o @ não vale contra o pedido do dono
    from motor.memoria.loja import Loja
    arroba = [x for x in Loja().avaliar_edl(v3) if x["id"] == "c_arroba_fecho"]
    assert arroba and arroba[0]["ok"] is True


# ---------------- (d) versão igual à anterior ----------------
def test_versao_igual_a_anterior_nao_monta_e_volta_ao_dono(projeto):
    """Comunicado da loja de motos: «Vídeo errado» gerou a v5 idêntica à v4, montada e conferida de novo."""
    c, pid, arm, cer, rodar = projeto
    cer.ajustar = lambda d: d.update(gancho=direcao()["gancho"], fecho=direcao()["fecho"])   # o diretor devolve a V1
    assert c.post(f"/v1/projetos/{pid}/versoes/v1/reprovar", json={"motivo": "Vídeo errado"}).status_code == 200
    rodar()
    assert not arm.existe(f"saidas/{pid}/v2/edl.json")
    assert [j["etapa"] for j in _sql("SELECT etapa FROM jobs WHERE projeto=? AND estado='pendente'", pid)] == []
    assert _sql("SELECT estado FROM versoes WHERE projeto=? AND id='v1'", pid)[0]["estado"] == "entregue"
    proj = _sql("SELECT estado FROM projetos WHERE id=?", pid)[0]
    assert proj["estado"] == "entregue"
    assert any("Nada montado" in (e["mensagem"] or "") and "igual à V1" in e["mensagem"] for e in eventos(pid, "estado"))


# ---------------- (e) teto real do laço ----------------
def _qa(pid, alvo, falhas):
    from motor import pipeline
    k = con()
    try:
        k.execute("BEGIN IMMEDIATE")
        pipeline.depois(k, {"etapa": "qa", "projeto": pid, "alvo": alvo},
                        {"aprovado": False, "checagens": [{"id": i, "ok": False, "valor": v} for i, v in falhas]})
        k.execute("COMMIT")
    finally:
        k.close()


def test_mesma_checagem_no_mesmo_ponto_para_o_laco_e_marca_a_melhor_versao(app_conversa):
    with app_conversa() as c:
        pid = novo_projeto(c, estado="conferindo", versoes=[("v1", "reprovada_qa"), ("v2", "reprovada_qa")], dados={"correcoes_auto": 0})
        _qa(pid, "v1", [("fala_cortada", {"itens": [{"t": 12.3}]}), ("lufs", None)])
        assert _dados(pid)["correcoes_auto"] == 1                                     # 1a volta automática
        _qa(pid, "v2", [("fala_cortada", {"itens": [{"t": 12.9}]})])                   # mesmo id, a 0,6 s: o mesmo ponto
        d = _dados(pid)
        assert d["correcoes_auto"] == 1 and d["melhor_versao"] == {"versao": "v2", "barram": ["fala_cortada"]}
        assert _sql("SELECT estado FROM projetos WHERE id=?", pid)[0]["estado"] == "reprovado_qa"
        assert len(eventos(pid, "qa_reprovado")) == 1                                    # só a 1a volta foi pedida
        assert "V2" in eventos(pid, "estado")[-1]["mensagem"]


def test_ponto_diferente_continua_ate_o_teto_de_duas_voltas(app_conversa):
    from motor import pipeline
    assert pipeline.mesmo_ponto([{"id": "a", "t": [5.0]}], [{"id": "a", "t": [9.0]}]) == []
    assert pipeline.mesmo_ponto([{"id": "a", "t": []}], [{"id": "a", "t": []}]) == ["a"]
    with app_conversa() as c:
        pid = novo_projeto(c, estado="conferindo", versoes=[("v1", "reprovada_qa"), ("v2", "reprovada_qa"), ("v3", "reprovada_qa")],
                           dados={"correcoes_auto": 0})
        _qa(pid, "v1", [("x", {"t": 1.0})])
        _qa(pid, "v2", [("x", {"t": 8.0})])
        assert _dados(pid)["correcoes_auto"] == 2
        _qa(pid, "v3", [("x", {"t": 20.0}), ("y", None)])
        assert _dados(pid)["melhor_versao"]["versao"] == "v2"                     # menos checagens que barram (empate: a mais nova)
        assert len(eventos(pid, "qa_reprovado")) == 2 and _sql("SELECT estado FROM projetos WHERE id=?", pid)[0]["estado"] == "reprovado_qa"


def test_conserto_rapido_conta_nas_duas_voltas(projeto, monkeypatch):
    """O conserto rápido devolvia o contador (direcao.py:757 antes de 15/12): o laço do filme das 3 lojas chegou a 32 versões."""
    from motor.etapas import conserto_local
    c, pid, arm, _, rodar = projeto

    def consertar(edl, qa, **_):
        novo = copy.deepcopy(edl)
        novo["trilha"]["ganho_db"] = float(novo["trilha"].get("ganho_db", -14)) - 1
        return novo, ["música 1 dB mais baixa"], []
    monkeypatch.setattr(conserto_local, "consertar", consertar)
    k = con()
    try:
        k.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps({"correcoes_auto": 1}), pid))
        k.execute("UPDATE versoes SET estado='reprovada_qa' WHERE projeto=? AND id='v1'", (pid,))
        from motor import banco
        banco.enfileirar(k, "direcao", pid, entrada={"corrigir_qa": {"checagens": [{"id": "lufs", "ok": False}]}, "versao_anterior": "v1"})
    finally:
        k.close()
    rodar()
    assert arm.ler_json(f"saidas/{pid}/v2/edl.json")["origem"]["cerebro"] == "conserto_local"
    assert _dados(pid)["correcoes_auto"] == 1


# ---------------- (f) memória ----------------
def test_pedir_ajuste_nao_vira_regra_sem_a_marca(projeto):
    c, pid, _, _, _ = projeto
    antes = {r["id"] for r in c.get("/v1/memoria").json()["regras"]}
    r = c.post(f"/v1/projetos/{pid}/versoes/v1/reprovar", json={"motivo": "sem o motivo escrito, pedi-lo antes de alterar qualquer coisa"})
    assert r.status_code == 200 and r.json()["regra"] is None
    assert {x["id"] for x in c.get("/v1/memoria").json()["regras"]} == antes


def test_projeto_auto_recebe_so_regra_sem_tipo(tmp_path, monkeypatch):
    from motor.memoria.loja import Loja
    (tmp_path / "regras.json").write_text(json.dumps({"regras": [
        {"id": "r_geral", "texto": "geral", "tipos": None}, {"id": "r_bastidor", "texto": "aba71", "tipos": ["bastidor"]}]}))
    loja = Loja(tmp_path)
    assert [r["id"] for r in loja.regras("auto")] == ["r_geral"]
    assert [r["id"] for r in loja.regras("bastidor")] == ["r_geral", "r_bastidor"]
    assert len(loja.regras()) == 2                                                        # o Caderno vê todas


def test_migracao_tira_as_regras_de_reprovacao_e_mantem_o_vocabulario(tmp_path, monkeypatch):
    import shutil
    from motor import config
    from motor.memoria import semear
    from motor.memoria.loja import Loja
    mem = tmp_path / "memoria"
    shutil.copytree(config.MEMORIA, mem)
    monkeypatch.setenv("EDITOR_MEMORIA", str(mem))
    loja = Loja()
    r1 = loja.registrar_reprovacao("p_x", "v1", "não é 'voando', é 'Ruan'")
    r2 = loja.registrar_reprovacao("p_x", "v2", "Motivo da reprovação não foi informado")
    casa = {r["id"] for r in loja.regras() if not r["id"].startswith("r_dono_")}
    git = tmp_path / "git"                       # um repositório que ainda tem as regras (o semear do deploy não pode trazê-las)
    shutil.copytree(mem, git)
    sim = loja.limpar_regras_de_reprovacao(simular=True)
    assert {x["id"] for x in sim["regras"]} == {r1["regra"]["id"], r2["regra"]["id"]} and sim["simulado"] is True
    assert {r["id"] for r in Loja().regras()} >= {r1["regra"]["id"]}                    # simular não mexe
    feito = loja.limpar_regras_de_reprovacao()
    assert set(feito["checagens"]) == {r1["checagem"]["id"], r2["checagem"]["id"]}
    assert {r["id"] for r in Loja().regras()} == casa
    assert not {c["id"] for c in Loja().checagens()} & {r1["checagem"]["id"], r2["checagem"]["id"]}
    assert any(v["de"] == "voando" and v["para"] == "Ruan" for v in Loja().vocabulario())     # vocabulário confirmado fica
    assert Loja().limpar_regras_de_reprovacao() == {"regras": [], "checagens": [], "vocabulario_mantido": feito["vocabulario_mantido"],
                                                     "simulado": False}                     # idempotente
    semear.semear(git, mem)                      # a lápide segura: o deploy não traz de volta
    assert {r["id"] for r in Loja().regras()} == casa


def test_site_abre_o_pedir_ajuste_sem_virar_regra():
    tsx = (pathlib.Path(__file__).resolve().parents[3] / "apps" / "web" / "componentes" / "Projeto.tsx").read_text(encoding="utf-8")
    assert re.search(r"const \[regra, setRegra\] = useState\(false\)", tsx)
    assert "setRegra(true); }" not in tsx                                                 # fechar a gaveta não religa a regra


# ---------------- fechamento da onda (achados da revisão de 15/12) ----------------
def test_rev_deixa_x_mais_y_e_pedido_de_mudanca_nao_de_manter():
    """«deixa a música mais baixa» virava manter=['trilha'] e o item de volume sumia: o pedido era desfeito em silêncio."""
    for txt in ("deixa a música mais baixa", "deixa a legenda maior", "deixa a cor mais quente", "deixa o final mais curto",
                "deixe a trilha mais animada"):
        assert PED.ler(txt)["manter"] == [], txt
    assert [i["id"] for i in PED.ler("deixa a música mais baixa")["itens"]] == ["volume_musica_baixo"]
    # o "deixa" com complemento de permanência continua protegendo
    assert PED.ler("deixa a música como está e troca o gancho")["manter"] == ["trilha"]
    assert PED.ler("segura o final assim")["manter"] == ["fecho"]
    # "não muda a música, só abaixa o volume": a música fica e o volume mais baixo continua pedido
    lr = PED.ler("não muda a música, só abaixa o volume")
    assert lr["manter"] == ["trilha"] and [i["id"] for i in lr["itens"]] == ["volume_musica_baixo"]


def test_rev_ajuste_fino_nao_vira_recriacao():
    """«mesmo vídeo», «igualzinho», «igual ao anterior», «outra ideia», «mais viral», «recomeça» davam recriação (outro filme e,
    no ULTRA, 3 diretores)."""
    for txt in ("mantém o mesmo video mas tira o @", "deixa o mesmo vídeo, só abaixa a música",
                "deixa igualzinho, só troca a palavra 'rota' por 'vizinho'", "quero a música mais baixa e o resto igual ao anterior",
                "tive outra ideia: coloca o Ruan antes do Marcos", "deixa o gancho mais viral", "recomeça a música no refrão"):
        assert PED.ler(txt)["classe"] != "recriacao", txt
    # a queixa e o filme inteiro continuam recriação
    for txt in ("saiu o mesmo vídeo", "ficou igual ao anterior", "quero o vídeo mais viral", "recomeça tudo",
                "Quero um criativo do zero, com tudo diferente, algo mais viral", "do zero, mas mantém a música"):
        assert PED.ler(txt)["classe"] == "recriacao", txt
    assert PED.ler("do zero, mas mantém a música")["manter"] == ["trilha"]


def test_rev_pro_instagram_e_destino_nao_tira_o_arroba():
    for txt in ("Vídeo sem cortes bruscos pro Instagram", "Reel sem palavrão para o Instagram da loja", "não precisa legenda pro insta"):
        assert "sem_arroba" not in {i["id"] for i in PED.ler(txt)["itens"]}, txt
    for txt in ("tira o @", "sem arroba no final", "tira o insta do final", "sem o perfil do instagram"):
        assert "sem_arroba" in {i["id"] for i in PED.ler(txt)["itens"]}, txt


def test_rev_ajuste_pontual_protege_o_que_o_pedido_nao_toca():
    lr = PED.ler("tira a parte do corredor")
    assert lr["classe"] == "pontual" and {"trilha", "estilo", "fecho"} <= set(lr["manter"]) and "gancho" not in lr["manter"]
    assert lr["manter_auto"] == lr["manter"]
    lr = PED.ler("mantém o mesmo video mas tira o @")
    assert lr["classe"] == "pontual" and "fecho" not in lr["manter"] and "trilha" in lr["manter"]     # o @ mexe no fecho
    # pelo caminho do diretor (sempre, com o Claude): a música, a legenda e o fecho voltam iguais
    ant = copy.deepcopy(ANT)
    _, r = _dirigir({"reprovacao": "tira a parte do corredor", "versao_anterior": "v9", "direcao_anterior": ant})
    assert r["direcao"]["trilha"] == ant["trilha"] and r["direcao"]["fecho"] == ant["fecho"] and r["direcao"]["estilo"] == ant["estilo"]


def test_rev_item_pedido_que_o_diretor_nao_fez_nao_monta(projeto):
    """O dono pede gancho novo; o diretor devolve outro fecho com o MESMO gancho. A EDL não é igual, então montava e só depois
    a mesa dizia "0 de 1 atendido"."""
    c, pid, arm, cer, rodar = projeto
    assert PED.assinatura(arm.ler_json(f"saidas/{pid}/v1/edl.json"))["gancho"]
    cer.ajustar = lambda d: d.update(gancho=direcao()["gancho"])          # o fecho muda (BORA PRO DIRECT), o gancho não
    assert c.post(f"/v1/projetos/{pid}/versoes/v1/reprovar", json={"motivo": "troca o gancho"}).status_code == 200
    rodar()
    assert not arm.existe(f"saidas/{pid}/v2/edl.json")
    assert _sql("SELECT estado FROM versoes WHERE projeto=? AND id='v1'", pid)[0]["estado"] == "entregue"
    assert any("Nada montado" in (e["mensagem"] or "") and "Gancho novo" in e["mensagem"] for e in eventos(pid, "estado"))


def test_rev_musica_mais_baixa_que_o_diretor_esqueceu_e_aplicada_sem_diretor(projeto):
    c, pid, arm, cer, rodar = projeto
    g1 = PED.assinatura(arm.ler_json(f"saidas/{pid}/v1/edl.json"))["ganho_db"]
    assert c.post(f"/v1/projetos/{pid}/versoes/v1/reprovar", json={"motivo": "abaixa a música"}).status_code == 200
    rodar()
    v2 = arm.ler_json(f"saidas/{pid}/v2/edl.json")
    assert PED.assinatura(v2)["ganho_db"] < g1 - 0.5 and v2["origem"]["ajustes"]["trilha_db"] < 0


def test_rev_vozes_trocadas_com_a_direcao_igual_monta(projeto):
    """Na conversa, o cartão troca as vozes (pedido.json) e o diretor devolve a mesma direção: a montagem muda o diálogo, então
    não é "Nada montado"."""
    c, pid, arm, cer, rodar = projeto
    arm.gravar_json(f"projetos/{pid}/pedido.json", {"versao": "1", "projeto": pid, "texto": "reel", "vozes": "varias"})
    cer.ajustar = lambda d: d.update(gancho=direcao()["gancho"], fecho=direcao()["fecho"])   # a mesma direção da V1
    assert c.post(f"/v1/projetos/{pid}/versoes/v1/reprovar", json={"motivo": "Vídeo errado"}).status_code == 200
    rodar()
    v2 = arm.ler_json(f"saidas/{pid}/v2/edl.json")
    assert v2["origem"].get("vozes") and v2["origem"].get("entradas")


def test_rev_marca_das_entradas_conta_quando_as_duas_versoes_tem():
    from motor.etapas.direcao import igual_ao_anterior
    edl = {"trilha": {"chave": "t"}, "voz": [1], "origem": {"entradas": "a"}}
    ant = {"trilha": {"chave": "t"}, "voz": [2], "origem": {"entradas": "b"}}
    d = {"gancho": 1}
    assert igual_ao_anterior(edl, ant, d, dict(d)) is False                   # vocabulário ou pedido mudou
    assert igual_ao_anterior(edl, dict(ant, origem={}), d, dict(d)) is True   # versão antiga sem a marca: como antes


def test_rev_nada_montado_reabre_o_link_do_cliente(projeto):
    """V1 entregue com link do cliente; «Vídeo errado» e o diretor devolve a mesma direção: o projeto voltava a "entregue" com o
    link revogado."""
    from motor import cliente
    c, pid, arm, cer, rodar = projeto
    k = con()
    try:
        link = cliente.gerar(k, pid, "v1")
    finally:
        k.close()
    cer.ajustar = lambda d: d.update(gancho=direcao()["gancho"], fecho=direcao()["fecho"])
    assert c.post(f"/v1/projetos/{pid}/versoes/v1/reprovar", json={"motivo": "Vídeo errado"}).status_code == 200
    assert _sql("SELECT revogado FROM links_cliente WHERE id=?", link["id"])[0]["revogado"]      # a reprovação fecha
    rodar()
    assert not arm.existe(f"saidas/{pid}/v2/edl.json")
    assert _sql("SELECT revogado FROM links_cliente WHERE id=?", link["id"])[0]["revogado"] is None   # nada montado: reabre


def test_rev_nada_montado_devolve_a_entrega_a_pagina(app_conversa):
    from motor import banco
    from motor.etapas.direcao import desfazer_reprovacao
    with app_conversa() as c:
        pid = novo_projeto(c, estado="entregue", versoes=[("v1", "entregue")],
                           dados={"entregas": {"v1": {"estado": "retirando", "acao": "retirar", "pasta": "kal/x/"}}})
        k = con()
        try:
            banco.enfileirar(k, "entregas", pid, "v1", entrada={"acao": "retirar"}, prioridade=6)
            desfazer_reprovacao(k, pid, "v1", {"links": [], "entrega": {"estado": "no_ar", "pasta": "kal/x/", "video_k": "kal/x/v1.mp4"}})
        finally:
            k.close()
        assert _dados(pid)["entregas"]["v1"] == {"estado": "no_ar", "pasta": "kal/x/", "video_k": "kal/x/v1.mp4"}
        assert _sql("SELECT estado FROM jobs WHERE projeto=? AND etapa='entregas'", pid)[0]["estado"] == "cancelado"
