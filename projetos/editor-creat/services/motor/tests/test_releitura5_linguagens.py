"""Releitura do editor, onda 5 (16/12/2026), frente «linguagens de verdade e contrato aberto».

Especificação: docs/releitura-editor-2026-12-15.md, "Onda 5. Cada filme com a sua cara". Os modelos de vídeo viram linguagens
(motor/etapas/linguagens.py + linguagens.json), cada uma com tipografia, paleta, cor, grafismos, transições curadas, curva de
câmera, densidade, mixagem e fecho próprios. O contrato da direção abre (cor por bloco, grafismo, transição da lista, legenda,
volume da música, fecho, câmera por momento e velocidade por trecho), validado contra a linguagem: fora da lista é aviso e o
padrão dela. Sai a alternância automática de zoom e a aproximação padrão de 1,02 no contrato novo; punch só no AUGE marcado;
fecho de até 2 s com movimento; nenhuma transição, grafismo ou som igual duas vezes seguidas.

Cada teste de mudança falha no código de antes (o módulo, os campos e o comportamento não existiam) e passa no novo. Os de
compatibilidade guardam o que não pode mudar: direção guardada sem `linguagem` re-resolve como foi entregue. Sem rede e sem API.
"""
import copy
import itertools
import json
from pathlib import Path

import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import catalogo, resolvedor
from motor.memoria.loja import Loja

KIT_MODELOS = Path(__file__).resolve().parents[3] / "packages" / "kit" / "kit" / "modelos"


@pytest.fixture()
def base():
    an = analise()
    cat, _ = catalogo.montar([an], {"texto": "reel"}, "p_t")
    return an, cat, Loja()


def _resolver(base, d, modelo="evento-reel", **kw):
    an, cat, loja = base
    return resolvedor.resolver(d, cat, [an], loja.modelo(modelo), TRILHAS, vocabulario=kw.pop("vocabulario", loja.vocabulario()), **kw)


def _nova(linguagem="bastidor_vivo"):
    d = direcao()
    d["linguagem"] = linguagem
    d["vel_fala"] = 1.0
    d["blocos"][1]["texto_tela"] = [{"texto": "AUTOMAÇÃO", "na_palavra": "automação"}]
    d["blocos"][1]["cobertura"][0]["na_palavra"] = "inteligência"
    return d


def _movs(edl):
    from motor.etapas import linguagens as LING
    return [LING.movimento(p["enquadre"]) for p in edl["planos"]]


def _fecho(edl):
    return next((m for m in edl["motion"] if m["id"] == "fecho"), None)


# ---------------------------------------------------------------- (a) registro das linguagens
def test_registro_tem_6_a_8_linguagens_completas_e_so_com_o_que_existe():
    from motor.etapas import cor as COR
    from motor.etapas import linguagens as LING
    from motor.etapas.montagem import gl as GL
    todas = LING.todas()
    assert 6 <= len(todas) <= 8
    trans_modelo = set(Loja().modelo("evento-reel")["transicoes"])
    kit = {p.stem for p in KIT_MODELOS.glob("*.js")}
    for lid, lg in todas.items():
        for campo in ("tipografia", "paleta", "cor", "grafismos", "texto_tela", "transicoes", "camera", "densidade", "mix", "fecho",
                      "legenda", "gancho", "quando_usar", "quando_nao_usar"):
            assert lg.get(campo), (lid, campo)
        assert set(lg["grafismos"]) <= kit and set(lg["texto_tela"]) <= kit, lid          # grafismo do kit de verdade
        for t in lg["transicoes"]:                                                         # transição que o motor tem
            assert t in trans_modelo or GL.existe(t), (lid, t)
        assert lg["cor"]["padrao"] in COR.LOOKS and set(lg["cor"]["permitidos"]) <= set(COR.LOOKS), lid
        assert lg["fecho"]["dur"] <= 2.0 and lg["fecho"]["tipo"] in LING.FECHOS
        curva = lg["camera"]["curva"]
        assert sum(c in ("parado", "afastar") for c in curva) / len(curva) >= 0.4, lid      # a curva já nasce com planos parados
    # transições e cores diferentes entre as linguagens (não são o mesmo filme com outro nome)
    assert len({tuple(lg["transicoes"]) for lg in todas.values()}) == len(todas)
    assert len({lg["cor"]["padrao"] for lg in todas.values()}) >= 6
    txt = LING.texto_para_prompt()
    assert all(f"### {lid}" in txt for lid in todas) and "punch" in txt and "fecho.tipo" in txt
    assert LING.texto_para_prompt("oferta_varejo").startswith("### oferta_varejo")


def test_cor_dos_looks_novos_esta_na_memoria_e_no_pacote():
    from motor import config
    from motor.etapas import cor as COR
    pacote = json.loads((Path(COR.__file__).with_name("cor_looks.json")).read_text())
    memoria = json.loads((config.MEMORIA / "cor" / "looks.json").read_text())
    for look in ("bastidor_quente", "institucional_limpo", "comercial_vivo", "treino_contraste", "cinema_ambar", "tech_frio", "vlog_suave"):
        assert look in pacote["looks"] and memoria["looks"][look] == pacote["looks"][look]
        assert not pacote["looks"][look].get("dessatura")                              # cor viva: nenhum look novo lava a cor


# ---------------------------------------------------------------- (b) contrato aberto
def test_schema_aceita_o_contrato_aberto_e_o_antigo():
    assert validar.erros("direcao", direcao()) == []
    d = _nova("cinema_documental")
    d["legenda_estilo"] = {"familia": "inter_serifa", "cor": "ambar", "peso": "regular"}
    d["trilha"]["volume_db"] = -18
    d["trilha"]["ducking_db"] = 12
    d["fecho"]["tipo"] = "texto"
    d["blocos"][0].update(cor="cinema_ambar", grafismo="rotulo", camera="afastar", saida="Dreamy")
    d["blocos"][0]["falas"][0].update(camera="deriva", vel=1.1)
    assert validar.erros("direcao", d) == []
    d["blocos"][0]["camera"] = "zoom_alternado"                                         # câmera que não existe
    assert validar.erros("direcao", d)


def test_edl_antigo_e_o_novo_passam_no_contrato(base):
    velho = _resolver(base, direcao())
    assert validar.erros("edl", velho) == [] and "estilo" not in velho["legendas"]
    novo = _resolver(base, _nova("treino_energia"))
    assert validar.erros("edl", novo) == []
    assert novo["legendas"]["estilo"]["familia"] == "inter_cinetica" and novo["origem"]["linguagem"]["id"] == "treino_energia"


# ---------------------------------------------------------------- compatibilidade: direção guardada re-resolve como entregue
def test_direcao_guardada_sem_linguagem_continua_igual(base):
    edl = _resolver(base, direcao())
    assert "linguagem" not in edl["origem"]
    kfs = [p["enquadre"] for p in edl["planos"]]
    assert any(k[-1][1] / k[0][1] == pytest.approx(1.02, abs=1e-3) for k in kfs)       # o push de sempre
    assert _fecho(edl)["modelo"] == "fecho" and edl["duracao"] - _fecho(edl)["de"] == pytest.approx(3.6, abs=0.01)
    assert edl["trilha"]["ganho_db"] == -14 and edl["legendas"]["modelo"] == "legenda"
    assert any(f["tipo"] == "aba71" for f in edl["fx"])                                # a transição pedida, sem banco


# ---------------------------------------------------------------- (c) câmera: sem alternância, sem aproximação padrão
def test_sem_alternancia_nem_push_padrao_e_com_planos_parados_ou_afastando(base):
    edl = _resolver(base, _nova("bastidor_vivo"))
    for p in edl["planos"]:
        k = p["enquadre"]
        assert not (len(k) == 2 and k[0][1] > 0 and k[-1][1] / k[0][1] == pytest.approx(1.02, abs=1e-3)), p["id"]
    movs = _movs(edl)
    assert sum(m in ("parado", "afastar") for m in movs) / len(movs) >= 0.2
    # punch só no AUGE marcado (B2 é o drop_em)
    assert all(p["bloco"] == "B2" for p, m in zip(edl["planos"], movs) if m == "punch")


def test_contrato_forcado_por_quem_chama_usa_a_linguagem_do_modelo(base):
    edl = _resolver(base, direcao(), contrato_linguagem=True)
    assert edl["origem"]["linguagem"]["id"] == "bastidor_vivo"                          # evento-reel -> bastidor_vivo
    assert all(not (len(p["enquadre"]) == 2 and p["enquadre"][-1][1] / p["enquadre"][0][1] == pytest.approx(1.02, abs=1e-3))
               for p in edl["planos"])


def test_punch_fora_do_auge_vira_aviso_e_camera_por_momento_vale(base):
    d = _nova("oferta_varejo")
    d["blocos"][0]["camera"] = "punch_auge"                                             # B1 não é o AUGE
    d["blocos"][2]["falas"][0]["camera"] = "afastar"
    edl = _resolver(base, d)
    assert any("punch só no AUGE" in a for a in edl["origem"]["avisos"])
    por_bloco = {}
    for p, m in zip(edl["planos"], _movs(edl)):
        por_bloco.setdefault(p["bloco"], []).append(m)
    assert "punch" not in por_bloco["B1"]
    assert por_bloco["B3"][0] == "afastar"
    # linguagem sóbria (sem punch) tira até o zoom de impacto do apoio, com aviso
    sobria = _resolver(base, _nova("comunicado_claro"))
    assert "punch" not in _movs(sobria) and any("zoom de impacto" in a for a in sobria["origem"]["avisos"])


def test_troca_de_eixo_parte_o_plano_em_dois_angulos(base):
    d = _nova("treino_energia")
    d["blocos"][0]["camera"] = "troca_eixo"
    edl = _resolver(base, d)
    b1 = [p for p in edl["planos"] if p["bloco"] == "B1"]
    assert len(b1) >= 2
    a, b = b1[0]["enquadre"], b1[1]["enquadre"]
    assert a[0][1] == 1.0 and b[0][1] > 1.1 and abs(b[0][2] - a[0][2]) > 0.02          # fechado e do outro lado


# ---------------------------------------------------------------- (d) fecho até 2 s, com movimento
@pytest.mark.parametrize("lid", ["bastidor_vivo", "oferta_varejo", "institucional_premium"])
def test_fecho_com_logo_ate_2s_com_movimento_e_logo_conferida_dentro(base, lid):
    from motor.etapas import linguagens as LING
    edl = _resolver(base, _nova(lid))
    fe = _fecho(edl)
    assert fe["modelo"] == "fecho_logo" and edl["duracao"] - fe["de"] <= 2.0 + 1e-6
    assert LING.movimento(edl["planos"][-1]["enquadre"]) != "parado"                    # o plano sob o fecho mexe
    assert edl["qa"]["logos"] and all(fe["de"] < lo["t"] < edl["duracao"] for lo in edl["qa"]["logos"])


def test_fecho_so_texto_e_nenhum(base):
    d = _nova("bastidor_vivo")
    d["fecho"]["tipo"] = "texto"
    edl = _resolver(base, d)
    fe = _fecho(edl)
    assert fe["modelo"] == "cartao_tipo" and fe["props"]["cta"] and "logo" not in fe["props"]
    assert edl["qa"]["logos"] == [] and edl["duracao"] - fe["de"] <= 2.0 + 1e-6
    from motor.etapas.qa import retencao as R
    so_fecho = copy.deepcopy(edl)                                                       # sem bloco de convite e sem fala: só o fecho
    for b in so_fecho["blocos"]:
        b["funcao"] = "prova"
    so_fecho["legendas"]["palavras"] = []
    for v in so_fecho["voz"]:
        v["texto"] = None
    assert R.convite(so_fecho)["ok"] and "fecho" in R.convite(so_fecho)["como"]           # a conferência acha o convite
    d["fecho"]["tipo"] = "nenhum"
    sem = _resolver(base, d)
    assert _fecho(sem) is None and sem["qa"]["logos"] == [] and not any(s["som"] == "cta" for s in sem["sfx"])
    assert sem["duracao"] < edl["duracao"] and any("fecho: nenhum" in a for a in sem["origem"]["avisos"])


def test_fecho_de_cliente_sem_vetor_continua_so_texto_e_sem_a_casa(base):
    d = _nova("oferta_varejo")
    perfil = {"dona": "cliente", "slug": "mercado-x", "nome": "Mercado X", "logo": None, "cor": "vermelho"}
    edl = _resolver(base, d, perfil=perfil)
    fe = _fecho(edl)
    assert fe["modelo"] == "cartao_tipo" and edl["duracao"] - fe["de"] <= 2.0 + 1e-6
    assert "creat" not in json.dumps(fe, ensure_ascii=False).lower()
    assert not any(f["tipo"] == "aba71" for f in edl["fx"])                            # transição da marca da casa fica de fora


def test_peca_de_cliente_com_logo_em_vetor_nunca_fecha_sem_a_logo(base):
    """22/12 (batida de loja do Super Kal, filme 1): a direção escolheu `fecho.tipo: nenhum` e o filme do cliente saiu sem a logo
    dele. Com a logo em vetor cadastrada, o fecho é o da logo animada (e o aviso diz que a direção tinha pedido nenhum)."""
    d = _nova("bastidor_vivo")
    d["fecho"]["tipo"] = "nenhum"
    perfil = {"dona": "cliente", "slug": "super-kal", "nome": "Super Kal", "logo": "marcas/super-kal/logo.svg", "cor": "vermelho"}
    edl = _resolver(base, d, perfil=perfil)
    fe = _fecho(edl)
    assert fe is not None and fe["props"]["logo"] == "marcas/super-kal/logo.svg" and edl["duracao"] - fe["de"] <= 2.0 + 1e-6
    assert edl["qa"]["logos"] and edl["origem"]["linguagem"]["fecho"] == "logo"
    assert any("peça de cliente com logo cadastrada fecha com a logo" in a for a in edl["origem"]["avisos"])
    assert not any("fecho: nenhum (decisão da direção)" in a for a in edl["origem"]["avisos"])
    sem_vetor = _resolver(base, d, perfil={**perfil, "logo": None})                     # sem vetor: a decisão da direção vale
    assert _fecho(sem_vetor) is None


# ---------------------------------------------------------------- (b)/(e) transição, grafismo e som
def test_transicao_fora_da_linguagem_cai_no_padrao_e_nunca_repete(base):
    d = _nova("comunicado_claro")
    d["blocos"][0]["saida"] = "glitch"                                                  # fora do banco do comunicado
    edl = _resolver(base, d)
    assert any("«glitch» fora da linguagem" in a for a in edl["origem"]["avisos"])
    assert not any(f.get("nome") == "glitch" or f["tipo"] == "glitch" for f in edl["fx"])
    d = _nova("bastidor_vivo")
    d["blocos"][0]["saida"] = d["blocos"][1]["saida"] = "chicote"
    edl = _resolver(base, d)
    nomes = [f.get("nome") or f["tipo"] for f in edl["fx"] if f["tipo"] in ("gl", "whip", "mascara", "match", "fade", "impacto", "flash")]
    assert nomes[:2] == ["chicote", "whip"] or (nomes[0] == "chicote" and nomes[1] != "chicote")
    assert any("repetiria a do bloco anterior" in a for a in edl["origem"]["avisos"])


def test_shader_curado_do_gl_transitions_entra_como_fx_gl(base):
    d = _nova("cinema_documental")
    d["blocos"][0]["saida"] = "Dreamy"
    edl = _resolver(base, d)
    assert any(f["tipo"] == "gl" and f.get("nome") == "Dreamy" for f in edl["fx"])


def test_grafismo_do_texto_de_tela_e_som_nunca_repetem_seguidos(base):
    d = _nova("oferta_varejo")
    d["blocos"][1]["grafismo"] = "carimbo"
    d["blocos"][1]["texto_tela"] = [{"texto": "AUTOMAÇÃO", "na_palavra": "automação"}, {"texto": "INTELIGÊNCIA", "na_palavra": "inteligência"}]
    d["blocos"][2]["texto_tela"] = [{"texto": "SIGAM", "na_palavra": "então sigam"}]
    d["blocos"][2]["grafismo"] = "rotulo"
    edl = _resolver(base, d)
    textos = [m for m in sorted(edl["motion"], key=lambda m: m["de"]) if m["id"].startswith("texto_")]
    modelos = [m["modelo"] for m in textos]
    assert modelos[0] == "carimbo" and all(a != b for a, b in zip(modelos, modelos[1:]))
    assert textos[0]["props"]["texto"] == "AUTOMAÇÃO"                                   # props do modelo escolhido
    sons = [s["som"] for s in sorted(edl["sfx"], key=lambda s: s["t"])]
    assert all(a != b for a, b in zip(sons, sons[1:]))


def test_cor_por_bloco_validada_contra_a_linguagem(base):
    d = _nova("cinema_documental")
    d["blocos"][0]["cor"] = "matriz_memoria"                                            # permitida no cinema
    d["blocos"][2]["cor"] = "comercial_vivo"                                            # de outra linguagem
    edl = _resolver(base, d)
    cores = {p["bloco"]: p["cor"] for p in edl["planos"]}
    assert cores["B1"] == "matriz_memoria" and cores["B3"] == "cinema_ambar"
    assert any("cor «comercial_vivo» fora da linguagem" in a for a in edl["origem"]["avisos"])


def test_legenda_e_musica_da_linguagem_e_da_direcao(base):
    d = _nova("bastidor_vivo")
    d["legenda_estilo"] = {"familia": "inter_cinetica", "cor": "ambar"}
    d["trilha"]["volume_db"] = -20
    edl = _resolver(base, d)
    assert edl["legendas"]["modelo"] == "legenda_cinetica" and edl["legendas"]["corChave"] == "ambar"
    assert edl["legendas"]["estilo"]["cor_de"] == "direcao" and edl["trilha"]["ganho_db"] == -20
    d["legenda_estilo"] = {"familia": "inter_serifa"}                                    # fora do bastidor
    d["trilha"]["volume_db"] = -40                                                       # fora da faixa (o schema também recusa)
    edl = _resolver(base, d)
    # 16/12 (fechamento): fora da faixa do motor vale o valor mais próximo (-26), com aviso; antes caía no da linguagem
    assert edl["legendas"]["modelo"] == "legenda" and edl["trilha"]["ganho_db"] == -26
    av = " ".join(edl["origem"]["avisos"])
    assert "família «inter_serifa» fora da linguagem" in av and "volume -40" in av


def test_velocidade_por_trecho(base):
    d = _nova("bastidor_vivo")
    d["blocos"][1]["falas"][0]["vel"] = 1.2
    d["blocos"][2]["falas"][0]["vel"] = 1.6                                             # fora da faixa: 1,25 com aviso
    edl = _resolver(base, d)
    vel = {v["fala"]: v["vel"] for v in edl["voz"]}
    assert vel["F01.1"] == 1.0 and vel["F01.2"] == 1.2 and vel["F01.4"] == 1.25
    assert edl["origem"]["vel_trechos"] == {"F01.2": 1.2, "F01.4": 1.25}
    assert any("velocidade 1.6 fora" in a for a in edl["origem"]["avisos"])
    p = next(v for v in edl["voz"] if v["fala"] == "F01.2")
    assert p["t1"] - p["t0"] == pytest.approx((p["s1"] - p["s0"]) / 1.2, abs=1e-3)


# ---------------------------------------------------------------- prova: 5 nichos, cada um com a sua cara
NICHOS = {
    "comunicado": ("comunicado_claro", "empresa-institucional", [
        (1.0, "a partir de segunda o horário da loja muda para todos"), (6.0, "o atendimento passa a abrir às oito da manhã"),
        (11.0, "isso vale para todas as unidades da rede"), (22.0, "fique atento e compartilhe com a equipe")]),
    "supermercado": ("oferta_varejo", "anuncio-produto", [
        (1.0, "olha só a oferta que chegou no mercado hoje"), (6.0, "picanha com preço de promoção só nesse fim de semana"),
        (11.0, "corre que o estoque é limitado de verdade"), (22.0, "então vem para o mercado aproveitar")]),
    "academia": ("treino_energia", "evento-reel", [
        (1.0, "ninguém falou que o treino ia ser fácil aqui"), (6.0, "são quarenta minutos de força e resistência total"),
        (11.0, "cada série você vai mais longe que ontem"), (22.0, "então vem treinar com a gente amanhã")]),
    "bastidor": ("bastidor_vivo", "evento-reel", [
        (1.0, "o pessoal da produção está montando tudo agora"), (6.0, "a gente trabalha com câmera e luz desde cedo"),
        (11.0, "hoje foi um dia incrível de gravação"), (22.0, "então acompanha os bastidores com a gente")]),
    "informatica": ("tech_preciso", "anuncio-produto", [
        (1.0, "seu computador está lento e travando toda hora"), (6.0, "a gente troca o disco por um ssd em uma hora"),
        (11.0, "teste de memória e limpeza completa inclusos"), (22.0, "então traz a sua máquina para a loja")]),
}


def _direcao_nicho(nome):
    lid, modelo, falas = NICHOS[nome]
    pal = falas[1][1].split()
    return lid, modelo, falas, {
        "versao": "1", "tipo_video": "anuncio", "modelo": modelo, "duracao_alvo": 14, "linguagem": lid, "vel_fala": 1.0,
        "conceito": f"prova da onda 5: {nome}", "alem_do_pedido": [], "gancho": {"texto_tela": [falas[0][1].split()[0].upper(), "AGORA."]},
        "blocos": [
            {"id": "B1", "funcao": "gancho", "intensidade": 3, "falas": [{"id": "F01.1", "de": None, "ate": None, "imagem": "falante"}],
             "cobertura": [], "texto_tela": [], "chips": [], "saida": "whip"},
            {"id": "B2", "funcao": "prova", "intensidade": 5, "falas": [{"id": "F01.2", "de": None, "ate": None, "imagem": "misto"}],
             "cobertura": [{"m": "M01.1", "sobre": "F01.2", "dur": 1.0, "efeito": "punch", "na_palavra": pal[3]}],
             "texto_tela": [{"texto": pal[2].upper(), "na_palavra": pal[2]}], "chips": [], "saida": "glitch"},
            {"id": "B3", "funcao": "prova", "intensidade": 4, "falas": [{"id": "F01.3", "de": None, "ate": None, "imagem": "falante"}],
             "cobertura": [], "texto_tela": [], "chips": [], "saida": "corte_batida"},
            {"id": "B4", "funcao": "convite", "intensidade": 4, "falas": [{"id": "F01.4", "de": None, "ate": None, "imagem": "falante"}],
             "cobertura": [], "texto_tela": [], "chips": [], "saida": "corte_batida"},
        ],
        "trilha": {"id": "t_teste", "clima": "energia", "curva": [3, 5, 4, 4], "drop_em": "B2"},
        "fecho": {"cta": falas[3][1].split()[1].upper() + " AGORA", "apoio": None, "arroba": None, "logo_cliente": None},
        "riscos": [],
    }


def _assinatura(edl):
    """A assinatura visual do filme (régua da prova): gancho, fecho, legenda, trilha e cor."""
    g = next(m for m in edl["motion"] if m["id"] == "gancho")
    fe = _fecho(edl)
    from collections import Counter
    return {
        "gancho": (g["modelo"], g["props"].get("modo"), round(g["props"]["y"], 2), g["props"].get("cantos")),
        "fecho": (fe["modelo"] if fe else None, round(edl["duracao"] - fe["de"], 2) if fe else 0),
        "legenda": (edl["legendas"]["modelo"], edl["legendas"].get("corChave"), (edl["legendas"].get("estilo") or {}).get("peso")),
        "trilha": (edl["trilha"]["ganho_db"], edl["trilha"]["ducking"].get("db")),
        "cor": Counter(p["cor"] for p in edl["planos"]).most_common(1)[0][0],
    }


def test_prova_cinco_nichos_cada_filme_com_a_sua_cara():
    loja = Loja()
    assin, transicoes = {}, {}
    for nome in NICHOS:
        lid, modelo, falas, d = _direcao_nicho(nome)
        assert validar.erros("direcao", d) == [], nome
        an = analise(aid=f"a_{nome}", falas=falas)
        cat, _ = catalogo.montar([an], {"texto": nome}, f"p_{nome}")
        edl = resolvedor.resolver(d, cat, [an], loja.modelo(modelo), TRILHAS, vocabulario=[])
        assert validar.erros("edl", edl) == [], nome
        movs = _movs(edl)
        assert sum(m in ("parado", "afastar") for m in movs) / len(movs) >= 0.2, (nome, movs)
        assert all(p["bloco"] == "B2" for p, m in zip(edl["planos"], movs) if m == "punch"), nome   # punch só no AUGE
        fe = _fecho(edl)
        assert fe is None or edl["duracao"] - fe["de"] <= 2.0 + 1e-6
        nomes_fx = [f.get("nome") or f["tipo"] for f in edl["fx"] if f["tipo"] not in ("bloom", "impacto")]
        assert all(a != b for a, b in zip(nomes_fx, nomes_fx[1:])), nome
        sons = [s["som"] for s in sorted(edl["sfx"], key=lambda s: s["t"])]
        assert all(a != b for a, b in zip(sons, sons[1:])), nome
        assin[nome] = _assinatura(edl)
        transicoes[nome] = tuple(nomes_fx)
    campos = ("gancho", "fecho", "legenda", "trilha", "cor")
    for a, b in itertools.combinations(NICHOS, 2):
        iguais = sum(assin[a][c] == assin[b][c] for c in campos)
        assert iguais / len(campos) <= 0.3, (a, b, assin[a], assin[b])                 # meta da onda 5: no máximo 30%
    assert len(set(transicoes.values())) == len(NICHOS)                               # nenhum par com as mesmas transições


# ---------------------------------------------------------------- fechamento da onda 5 (16/12): achados do revisor
def test_fecho_da_casa_com_parceiro_desenha_a_logo_do_parceiro(base):
    """Com linguagem, o fecho virava fecho_logo, que não desenha logo_cliente: a logo do parceiro sumia e qa.logos pedia."""
    d = _nova("bastidor_vivo")
    d["fecho"]["logo_cliente"] = "super-kal"
    edl = _resolver(base, d)
    fe = _fecho(edl)
    assert fe["modelo"] == "fecho" and fe["props"].get("logo_cliente")          # o `fecho` do kit desenha as duas marcas
    assert edl["duracao"] - fe["de"] <= 2.0 + 1e-6
    assert (KIT_MODELOS / "fecho.js").read_text(encoding="utf-8").count("logo_cliente") >= 2


def test_fecho_so_texto_de_cliente_passa_pela_guarda_e_nao_fica_pela_metade(base):
    d = _nova("comunicado_claro")                                                       # fecho de texto é o padrão dela
    d["fecho"].update(cta="SEGUE A creat.MTT", apoio="feito pela creat.MTT", arroba="@creat.mtt")
    perfil = {"dona": "cliente", "slug": "mercado-x", "nome": "Mercado X", "logo": None, "cor": "vermelho", "arroba": "@mercadox"}
    edl = _resolver(base, d, perfil=perfil)
    fe = _fecho(edl)
    assert fe["modelo"] == "cartao_tipo"
    txt = json.dumps(fe["props"], ensure_ascii=False)
    assert "creat" not in txt.lower() and "MERCADO X" in txt                             # o convite é o nome do cliente
    assert "@mercadox" in fe["props"]["partes"]                                         # o @ do cliente é linha desenhada
    assert len(fe["props"]["tempos"]) == len(fe["props"]["partes"])
    assert edl["qa"]["logos"] == []


def test_logo_conferida_depois_do_pouso_real_da_coreografia(base):
    from motor.etapas import linguagens as LING
    edl = _resolver(base, _nova("oferta_varejo"))                                       # fecho de 1,5 s
    fe = _fecho(edl)
    dur = edl["duracao"] - fe["de"]
    import re
    js = (KIT_MODELOS / "fecho_logo.js").read_text(encoding="utf-8")
    piso = float(re.search(r"Math\.max\(([\d.]+), c\.ate - c\.de\)", js).group(1))   # a coreografia do kit encolhe até aqui
    assert piso <= 1.5                                                                  # cabe no fecho curto (antes: 2,8 s)
    pouso = fe["de"] + 1.99 * min(1.0, max(piso, dur) / 4.3)                            # STUDIO assenta (fecho_logo.js)
    assert all(pouso <= lo["t"] < edl["duracao"] for lo in edl["qa"]["logos"]) and edl["qa"]["logos"]
    assert LING.FECHO_MAX_S >= dur


def test_volume_fora_da_faixa_do_motor_vira_o_mais_proximo():
    from motor.etapas import linguagens as LING
    lg = LING.obter("bastidor_vivo")
    g, _d, av = LING.musica(lg, {"volume_db": -28})                                     # válido no schema (-30 a -6)
    assert g == -26 and av
    g, _d, av = LING.musica(lg, {"volume_db": -7})
    assert g == -8 and av
