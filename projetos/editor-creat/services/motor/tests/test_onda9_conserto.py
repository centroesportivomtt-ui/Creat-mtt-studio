"""16/12 (onda 9): conserto local sem redirigir e cota justa (Super Kal p_89aa45e10e, "filme do Léo").

O ajuste do dono levou 11 tentativas internas (v13 a v21). O que este arquivo trava, com os relatórios e o áudio reais:
- boca fora de sincronia (v16: P24, P31, P38) consertada sem o diretor: P38 ressincronizado; P24 partido na emenda da voz
  (B4.1.0|B4.1.1 em 43,127 s), cada parte na sincronia da sua peça; P31 troca de trecho na mesma câmera (C03 12,65 -> 17,25 s, onde
  ninguém fala, medido com a régua da conferência). A checagem de hoje (cruzamentos + fala_na_tela + decidir) passa nos três;
- conserto parcial não vira versão (v16 -> v17: o P38 consertado virou versão com P24 e P31 ainda barrando);
- voz de fora no apoio (v19: P29, C04 33,01 s): regra fixa do dono, o apoio entra mudo na 1a volta, mesmo sem medir de novo; no
  diálogo, o resolvedor já cala o apoio com conversa que nenhuma fala acompanha; e a frase ao dono nunca vira pergunta;
- cota por custo: barrada no portão (sem render) não gasta a cota das montagens (até 3 montagens e 6 tentativas por pedido).
"""
from __future__ import annotations

import copy
import json
import pathlib

import pytest
from test_onda7_portao import (
    FALA_B6,
    Esteira,
    _estado,
    _portao_falha,
    _projeto,
    _versoes,
)

from motor import banco, config, pipeline
from motor.api import motivos_qa
from motor.etapas import conserto_local as CL
from motor.etapas.qa import cobertura_sintonia as CS

SK = pathlib.Path("/tmp/claude-0/sk")
REAL = pathlib.Path("/tmp/claude-0/onda7")


def _json(arq: pathlib.Path) -> dict:
    if not arq.exists():
        pytest.skip(f"sem {arq}: dado real do Super Kal fora desta máquina")
    return json.loads(arq.read_text(encoding="utf-8"))


def _fontes_reais(tmp_path: pathlib.Path, edl: dict) -> dict:
    """O EDL real apontando para o áudio real das fontes, com a análise ao lado (onde Fontes e cortes.palavras procuram)."""
    edl = copy.deepcopy(edl)
    for fid, f in edl["fontes"].items():
        n = fid[1:].zfill(3)
        wav, ana = REAL / "fontes" / f"a{n}.wav", REAL / "analises" / f"a{n}_analise.json"
        if not wav.exists() or not ana.exists():
            pytest.skip(f"sem o áudio ou a análise real de {fid}")
        d = tmp_path / "fontes" / fid
        d.mkdir(parents=True, exist_ok=True)
        (d / "audio.wav").symlink_to(wav)
        (d / "analise.json").write_bytes(ana.read_bytes())
        f["audio"] = f["chave"] = str(d / "audio.wav")
    return edl


def _plano(edl: dict, pid: str) -> dict:
    return next(p for p in edl["planos"] if p["id"] == pid)


# ------------------------------------------------------------------ (1) boca fora de sincronia: v16 real
def test_v16_partir_na_emenda_numeros_reais():
    """P24 (C03, s0 41,7889, vel 0,95) atravessa a emenda B4.1.0|B4.1.1 em 43,127 s. Ressincronizar com a 1a peça tirava a 2a de
    sincronia (-0,39 s): o código antigo mandava ao diretor. Partido na emenda: P24p0 com s0 41,3999 (B4.1.0) e P24p1 com 44,769
    (B4.1.1), as duas a 1,0x; nada sai do filme."""
    edl = _json(SK / "v16" / "edl.json")
    notas, sem = CL.ressincronizar_cobertura(copy.deepcopy(edl), ["P24"])
    assert notas == [] and sem == ["P24"]                                        # a saída antiga não existe
    novo = copy.deepcopy(edl)
    notas = CL.partir_na_emenda(novo, "P24")
    assert len(notas) == 1 and "partido" in notas[0]
    p0, p1 = _plano(novo, "P24p0"), _plano(novo, "P24p1")
    assert (p0["t0"], p0["t1"], p0["s0"], p0["vel"]) == (40.147, 43.1271, 41.3999, 1.0)
    assert (p1["t0"], p1["t1"], p1["s0"], p1["vel"]) == (43.1271, 43.647, 44.769, 1.0)
    assert p0["fonte"] == p1["fonte"] == "C03" and len(novo["planos"]) == len(edl["planos"]) + 1
    assert all(x["sincronizado"] for x in CS.cruzamentos([p0, p1], novo["voz"]))
    assert sum(float(p["t1"]) - float(p["t0"]) for p in novo["planos"]) == pytest.approx(
        sum(float(p["t1"]) - float(p["t0"]) for p in edl["planos"]), abs=1e-6)


def test_v16_boca_fora_de_sincronia_conserto_local_sem_diretor(tmp_path):
    """O relatório REAL da v16 (cobertura_sintonia: P24, P31, P38) com o áudio real: os três consertados nesta volta, nada sobra
    para o diretor. A checagem de hoje passa: P24 e P38 em sincronia (nem são cobertura), e o P31 novo cai no trecho C03 17,25 s
    em que `fala_na_tela` (a função da conferência) mede «ninguém fala»; `decidir` não reprova nenhum plano do filme.
    Código antigo: só o P38 (P24 e P31 em `restantes`, e a versão parcial barrava de novo: v17)."""
    from motor.etapas.montagem.comum import Fontes
    cfg = config.carregar()
    edl = _fontes_reais(tmp_path, _json(SK / "v16" / "edl.json"))
    qa = _json(SK / "v16" / "qa.json")
    cob = next(c for c in qa["checagens"] if c["id"] == "cobertura_sintonia")["valor"]
    assert cob["reprovados"] == ["P24", "P31", "P38"]
    # a mesma régua reproduz o relatório no EDL de antes
    fracao = {k: v["fracao_rosto"] for k, v in cob["coberturas"].items()}
    seguidas = {k: v["seguidas"] for k, v in cob["coberturas"].items()}
    antes = CS.decidir(edl["planos"], edl["voz"], fracao, seguidas, fala_tela=cob["fala_na_tela"])
    assert sorted(r["id"] for r in antes) == ["P24", "P31", "P38"]

    novo, feitos, rest = CL.consertar(edl, qa, fontes=Fontes(edl, None, None), cfg=cfg)
    # 17/12 (onda 12): os avisos de imagem e som de fundo do mesmo relatório entram na mesma volta (nota_de_imagem)
    assert rest == [] and len([f for f in feitos if not CL.nota_de_imagem(f)]) == 3, (feitos, rest, CL.DIAGNOSTICO)
    assert "cede_ao_diretor" not in CL.DIAGNOSTICO
    p38, p31 = _plano(novo, "P38"), _plano(novo, "P31")
    assert (p38["fonte"], p38["s0"]) == ("C04", 41.8742)                         # -0,62 s -> a boca na voz B6.0.0
    assert (p31["fonte"], p31["s0"], p31["t0"], p31["t1"]) == ("C03", 17.25, 55.547, 57.0464)
    assert p31["janela"] == _plano(edl, "P31")["janela"]                         # o apoio fica (a janela EMOCAO também)
    assert [p["id"] for p in novo["planos"] if p["id"].startswith("P24")] == ["P24p0", "P24p1"]
    sinc = {x["plano"]: x["sincronizado"] for x in CS.cruzamentos(novo["planos"], novo["voz"]) if x["plano"] in ("P24p0", "P24p1", "P38")}
    assert sinc == {"P24p0": True, "P24p1": True, "P38": True}
    # a checagem de hoje no P31 novo: o take mostrado não tem ninguém falando
    ouvido = CL._Ouvido(novo, Fontes(novo, None, None), cfg)
    cruz = [(next(v for v in novo["voz"] if v["id"] == x["voz"]), x["a"], x["b"])
            for x in CS.cruzamentos([p31], novo["voz"]) if not x["sincronizado"]]
    ft = CS.fala_na_tela(ouvido, p31, cruz)
    assert ft == {"fala": False, "motivo": "ninguém fala no take mostrado"}
    fala_tela = {**cob["fala_na_tela"], "P31": ft}
    fracao_novo = {**fracao, "P31": 1.0}                                          # pior caso: rosto em todos os quadros
    assert CS.decidir(novo["planos"], novo["voz"], fracao_novo, seguidas, fala_tela=fala_tela) == []
    import validar
    assert validar.erros("edl", novo) == []
    sem_lz = lambda vs: [{k: x for k, x in v.items() if k != "limpeza"} for v in vs]   # noqa: E731
    # a fala e a duração não mudam (17/12, onda 12: a limpeza da voz numa emenda com salto de fundo pode subir: voz_natural)
    assert novo["duracao"] == edl["duracao"] and sem_lz(novo["voz"]) == sem_lz(edl["voz"])


def test_tirar_plano_e_a_ultima_saida_e_quem_fala_volta_a_tela():
    """Sem trecho da mesma câmera sem fala (aqui: a câmera B não tem outro trecho livre), o plano sai e quem fala volta à tela no
    mesmo relógio da voz (`consertar_cobertura`); a janela do apoio sai junto."""
    voz = [{"id": "V1", "fonte": "A", "s0": 10.0, "s1": 14.0, "t0": 0.0, "t1": 4.0, "vel": 1.0}]
    edl = {"planos": [{"id": "PA", "fonte": "A", "s0": 10.0, "t0": 0.0, "t1": 1.0, "vel": 1.0},
                      {"id": "PB", "fonte": "B", "s0": 3.0, "t0": 1.0, "t1": 4.0, "vel": 1.0, "janela": {"x": 0.1, "titulo": "X"}}],
           "voz": voz}
    notas = CL.tirar_plano(edl, "PB")
    assert notas and all(p["fonte"] == "A" for p in edl["planos"])
    assert all(x["sincronizado"] for x in CS.cruzamentos(edl["planos"], voz))
    assert not any(p.get("janela") for p in edl["planos"])


# ------------------------------------------------------------------ o buraco principal: conserto parcial não vira versão
def test_conserto_parcial_nao_vira_versao_e_cede_ao_diretor_com_o_porque():
    """v16 -> v17: o P38 tinha conserto e o resto não; a versão parcial barrou de novo na mesma checagem. Agora, sobrando o que
    barra depois de tentadas todas as saídas locais (aqui, sem as fontes, o P31 não tem como ser ouvido), o EDL volta como entrou e
    a volta vai ao diretor com o porquê. Código antigo: feitos com o P38 e restantes ['cobertura_sintonia'] (virava versão)."""
    edl = _json(SK / "v16" / "edl.json")
    qa = {"checagens": [{"id": "cobertura_sintonia", "ok": False, "bloqueia": True, "valor": {"reprovados": ["P31", "P38"]}}]}
    novo, feitos, rest = CL.consertar(edl, qa)
    assert feitos == [] and rest == ["cobertura_sintonia"]
    assert novo["planos"] == edl["planos"]
    assert "P31" in CL.DIAGNOSTICO["cede_ao_diretor"] and "P38" in CL.DIAGNOSTICO["cede_ao_diretor"]   # o que tinha conserto fica dito
    assert "sem as fontes" in CL.DIAGNOSTICO["cobertura_sintonia"]


# ------------------------------------------------------------------ (2)+(3) voz de fora no apoio: v19 real
def _edl_v19(tmp_path=None) -> tuple[dict, dict]:
    """O EDL da v19 não foi guardado (tentativa interna: a rota responde 403). O apoio P29 é recomposto com a fonte e o trecho que o
    relatório REAL grava (C04, s0 33,01 s, filme 62,07 s, vel 1,0, 1,5 s); o resto é o EDL da v16."""
    rel = _json(SK / "v19qa.json")
    edl = _json(SK / "v16" / "edl.json")
    if tmp_path is not None:
        edl = _fontes_reais(tmp_path, edl)
    p = _plano(edl, "P29")
    p.update({"fonte": "C04", "s0": 33.01, "t0": 62.07, "t1": 63.57, "vel": 1.0, "som_direto_db": -20})
    return edl, rel


def test_v19_regua_1b_reproduz_o_relatorio_no_trecho_real():
    """A régua 1b da conferência (`audio_vales.conversa_no_som_direto`) no áudio real da C04, a partir de 33,01 s: os mesmos dois
    trechos de voz do relatório da v19 (33,01-33,51 e 33,57-34,05 s), com o plano de 1,5 s (de 1,1 a 1,9 s dá o mesmo; com 2 s
    apareceria um 3o trecho, 34,51 s, que o relatório não tem: é por isso que o P29 recomposto tem 1,5 s)."""
    from motor.etapas import audio_vales as AV
    from motor.etapas.montagem.comum import ler_audio
    rel = _json(SK / "v19qa.json")
    ach = next(c for c in rel["checagens"] if c["id"] == "voz_externa")["valor"]["achados"]
    if not (REAL / "fontes" / "a004.wav").exists():
        pytest.skip("sem o áudio real da C04")
    x = ler_audio(REAL / "fontes" / "a004.wav", sr=AV.SR)
    voz = AV.conversa_no_som_direto(x, AV.piso_f0(x), 33.01, 1.5)
    assert [(round(33.01 + a, 2), round(33.01 + b, 2)) for a, b in voz] == [tuple(a["s"]) for a in ach] == [(33.01, 33.51), (33.57, 34.05)]


def test_v19_apoio_com_conversa_entra_mudo_na_1a_volta_mesmo_sem_medir():
    """Regra fixa do dono: o relatório real da v19 (som direto do P29 com conversa) faz o apoio entrar mudo NESTA volta, sem o
    diretor, mesmo sem as fontes para medir de novo e mesmo no corte escrito à mão. Código antigo: sem medir, a 1a vez ia ao
    diretor (feitos [], restantes ['voz_externa']), e o diretor renumerava os planos e a memória perdia o alvo (v19 -> v21)."""
    edl, rel = _edl_v19()
    novo, feitos, rest = CL.consertar(edl, rel)
    assert rest == [] and _plano(novo, "P29")["som_direto_db"] is None
    assert len(feitos) == 1 and "regra do dono" in feitos[0]
    assert novo["origem"][CL.MEMORIA]["tentou"]["voz_externa:P29"] == ["mutar_apoio"]
    manual = copy.deepcopy(edl)
    manual["origem"]["manual"] = True
    novo_m, feitos_m, rest_m = CL.consertar(manual, rel)
    assert rest_m == [] and _plano(novo_m, "P29")["som_direto_db"] is None


def test_v19_com_as_fontes_reais_o_apoio_entra_mudo(tmp_path):
    """Com o áudio real (a régua de hoje confirma a conversa no P29): mudo na 1a volta, nada para o diretor."""
    from motor.etapas.montagem.comum import Fontes
    edl, rel = _edl_v19(tmp_path)
    novo, feitos, rest = CL.consertar(edl, rel, fontes=Fontes(edl, None, None), cfg=config.carregar())
    assert rest == [] and _plano(novo, "P29")["som_direto_db"] is None and "cede_ao_diretor" not in CL.DIAGNOSTICO


def _resolvedor_com_c04():
    from motor.etapas import audio_vales as AV
    from motor.etapas import resolvedor
    from motor.etapas.montagem.comum import ler_audio
    if not (REAL / "fontes" / "a004.wav").exists():
        pytest.skip("sem o áudio real da C04")
    x = ler_audio(REAL / "fontes" / "a004.wav", sr=AV.SR)

    class _Ouv:
        def audio(self, chave):
            return x if chave == "C04.wav" else None
    r = object.__new__(resolvedor.Resolvedor)
    r.ouvido, r.d, r.avisos, r.vozes = _Ouv(), {}, [], "varias"
    r._fontes = lambda usadas: {f: {"chave": f"{f}.mov", "audio": f"{f}.wav", "offset": 0.0} for f in usadas}
    return r


def test_dialogo_apoio_que_nenhuma_fala_acompanha_entra_mudo_no_resolvedor():
    """v19: «não é o diálogo: nenhuma fala toca junto com este plano» (P29, C04 33,01 s). A conferência decide isso só pelo EDL;
    o resolvedor agora decide igual, antes de montar, e o portão não barra. Código antigo: no diálogo nada era calado aqui.
    Apoio com fala de OUTRA câmera tocando junto (a cena depende da sincronia medida) continua com a conferência."""
    from motor.etapas import resolvedor
    voz = [{"id": "B5.1.1", "fonte": "C04", "s0": 24.6, "s1": 32.4, "t0": 54.27, "t1": 62.07, "vel": 1.0},
           {"id": "B6.0.0", "fonte": "C04", "s0": 40.99, "s1": 43.45, "t0": 63.57, "t1": 66.03, "vel": 1.0}]
    r = _resolvedor_com_c04()
    p29 = {"id": "P29", "fonte": "C04", "s0": 33.01, "t0": 62.07, "t1": 63.57, "vel": 1.0, "som_direto_db": -20}
    assert resolvedor.apoio_fora_da_cena(p29, voz) is True
    resolvedor.Resolvedor._som_direto_sem_conversa(r, [p29], voz)
    assert p29["som_direto_db"] is None and r._som_mudo[0]["s0"] == 33.01
    # a mesma conversa com uma fala da C03 tocando junto: a cena só a conferência decide (com a sincronia medida)
    outra = [{"id": "X", "fonte": "C03", "s0": 5.0, "s1": 6.5, "t0": 62.0, "t1": 63.5, "vel": 1.0}]
    p = dict(p29, som_direto_db=-20)
    assert resolvedor.apoio_fora_da_cena(p, outra) is False
    r2 = _resolvedor_com_c04()
    resolvedor.Resolvedor._som_direto_sem_conversa(r2, [p], outra)
    assert p["som_direto_db"] == -20
    # fala da MESMA câmera tocando junto, mas a mais de 2 s do trecho do som direto: outra cena (a conferência reprova) -> mudo
    longe = [{"id": "Y", "fonte": "C04", "s0": 60.0, "s1": 62.0, "t0": 62.0, "t1": 64.0, "vel": 1.0}]
    assert resolvedor.apoio_fora_da_cena(p, longe) is True


def test_frase_ao_dono_nunca_pergunta_o_que_ja_e_regra_fixa():
    """v19 parou perguntando «deixo esse apoio mudo?» (e isso já era regra do dono). A frase agora diz o que o editor faz sozinho;
    com outro ponto que pede decisão, a pergunta é sobre ele."""
    rel = _json(SK / "v19qa.json")
    ve = next(c for c in rel["checagens"] if c["id"] == "voz_externa")
    assert CL.so_regra_fixa(ve)
    f = motivos_qa.frase_do_que_falta([ve])
    assert "?" not in f and "pela sua regra" in f and "P29" in f and "62 s" in f
    f2 = motivos_qa.frase_do_que_falta([ve, FALA_B6])
    assert f2.startswith("o trecho C03 44 s não tem pausa") and f2.endswith("(e mais 1 ponto)?")


# ------------------------------------------------------------------ (4) cota por custo
def test_barrada_no_portao_nao_gasta_a_cota_das_montagens(dados, monkeypatch):
    """O caso real da rodada v14-v16: duas barradas no portão e a 1a montagem já era a última. Agora: 2 barradas no portão (sem
    render), e ainda cabem as 3 montagens: a 3a tentativa passa no portão, monta e entrega. Código antigo: 3 portões barrados
    paravam a rodada sem nenhuma montagem."""
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con)
    e = Esteira([_portao_falha(FALA_B6), _portao_falha(FALA_B6), _portao_falha(FALA_B6)])
    e.rodar(monkeypatch, cfg, con)
    est, d = _estado(con)
    assert len(e.direcoes) == 4 and e.montagens == ["v4"] and est == "entregue"
    assert d.get("correcoes_auto", 0) == 0 and pipeline.PORTAO_AUTO not in d      # a aprovação fechou a rodada


def test_teto_total_de_6_tentativas_e_de_3_montagens(dados, monkeypatch):
    """2 barradas no portão + 3 montagens reprovadas = 5 tentativas, e para no teto de montagens (pergunta numa frase). 6 barradas
    seguidas no portão param no teto total, sem nenhuma montagem."""
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con)
    e = Esteira([_portao_falha(FALA_B6), _portao_falha(FALA_B6)], qa_aprova=False)
    e.rodar(monkeypatch, cfg, con)
    est, d = _estado(con)
    assert len(e.direcoes) == 5 and e.montagens == ["v3", "v4", "v5"] and est == "reprovado_qa"
    assert d["precisa_de_voce"]["frase"].startswith("Parei antes de gastar mais: ")     # 17/12 (onda 10): sem contar tentativas
    assert pipeline.PORTAO_AUTO not in d                                          # a rodada parou: a próxima tem a cota inteira
    assert set(_versoes(con).values()) == {"tentativa_reprovada", "reprovada_qa"}
    assert pipeline.cota_da_volta(0, 4) is True and pipeline.cota_da_volta(0, 5) is False      # a 7a tentativa não existe
    assert pipeline.cota_da_volta(2, 0) is False and pipeline.cota_da_volta(1, 3) is True
    # fecho da onda 9: a barrada no portão não gasta a vaga de montagem (a 3a montagem ainda acontece), só o teto total
    assert pipeline.cota_da_volta(2, 0, onde="portao") is True and pipeline.cota_da_volta(2, 2, onde="portao") is True
    assert pipeline.cota_da_volta(2, 3, onde="portao") is False


def test_seis_barradas_no_portao_param_no_teto_total(dados, monkeypatch):
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con)
    e = Esteira([_portao_falha(FALA_B6) for _ in range(8)])
    e.rodar(monkeypatch, cfg, con)
    est, d = _estado(con)
    assert len(e.direcoes) == pipeline.MAX_TENTATIVAS_TOTAL == 6 and e.montagens == [] and est == "reprovado_qa"
    assert d["precisa_de_voce"]["frase"].startswith("Parei antes de gastar mais: ")   # 17/12 (onda 10): sem contar tentativas


def _reprovar(con, alvo: str, checagens: list[dict], onde: str):
    con.execute("INSERT OR REPLACE INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (alvo, "p1", "montada", banco.agora_iso()))
    pipeline.reprovou(con, {"projeto": "p1", "alvo": alvo}, {"aprovado": False, "checagens": checagens}, onde=onde)


def test_refazer_continua_parando_na_1a_reprovacao_e_regra_fixa_nao_para(dados):
    """refazer.py (`_sem_correcao_auto`) para na 1a reprovação (D23): continua parando, também no portão (fecho da onda 9: ele
    esgota também o teto total, porque a barrada no portão não gasta mais a vaga de montagem). Numa rodada normal, o que só é
    regra fixa do dono (apoio com conversa entra mudo) não para para perguntar depois de 2 montagens: ganha UMA montagem a mais
    (dentro do teto total)."""
    from motor import refazer
    rel = _json(SK / "v19qa.json")
    ve = next(c for c in rel["checagens"] if c["id"] == "voz_externa")
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con, internas=["v7"])
    refazer._gravar_dados(con, "p1", refazer._sem_correcao_auto)
    _reprovar(con, "v7", [FALA_B6], "portao")
    est, d = _estado(con)
    assert est == "reprovado_qa" and "precisa_de_voce" in d
    _projeto(con, pid="p2", correcoes_auto=2, internas=["v8"])
    con.execute("INSERT OR REPLACE INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", ("v8", "p2", "montada", banco.agora_iso()))
    pipeline.reprovou(con, {"projeto": "p2", "alvo": "v8"}, {"aprovado": False, "checagens": [ve]}, onde="qa")
    est, d = _estado(con, "p2")
    assert est == "dirigindo" and d["correcoes_auto"] == 3 and d["laco"]["regra_fixa"] == ["voz_externa"]
    job = con.execute("SELECT entrada FROM jobs WHERE projeto='p2' AND etapa='direcao' AND estado='pendente'").fetchone()
    assert json.loads(job["entrada"])["versao_anterior"] == "v8"
