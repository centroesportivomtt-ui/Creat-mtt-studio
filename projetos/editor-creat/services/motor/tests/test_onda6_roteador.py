"""Onda 6 (16/12): roteador de ferramentas, fila de pedidos de geração, júri cego e exportação editável (FCPXML 1.10 / xmeml).

Todos os módulos são novos: no código antigo cada teste falha na importação. Nenhum teste faz rede, carrega modelo ou gasta.
O teste contra o DTD oficial da Apple só roda com xmllint e o DTD no disco (EDITOR_FCPXML_DTD); o do auto-editor, só com o
binário no PATH (ou em EDITOR_AUTO_EDITOR)."""
from __future__ import annotations

import copy
import json
import os
import pathlib
import shutil
import subprocess
import xml.etree.ElementTree as ET

import pytest

AQUI = pathlib.Path(__file__).resolve().parent
EXEMPLO_EDL = AQUI.parents[2] / "packages" / "schemas" / "exemplos" / "edl.json"


# ================================================================== (a) registro e escolha
def _reg(*ferramentas, atual=None):
    return {"funcoes": {"f": {"nome": "F", "atual": atual, "ferramentas": list(ferramentas)}}}


def _f(fid, tipo="local", q=8.0, medida=True, custo=0.0, **kw):
    return {"id": fid, "nome": fid, "tipo": tipo, "qualidade": q, "medida": medida, "custo_usd": custo, "fonte_qualidade": "teste", **kw}


def _todas(f):
    return True, "ok"


def test_registro_cobre_as_funcoes_do_editor_com_fonte_e_tipo():
    from motor import ferramentas_registro as R
    reg = R.carregar()
    for fn in R.FUNCOES_DO_EDITOR:
        fs = R.ferramentas(fn, reg)
        assert fs, fn
        assert reg["funcoes"][fn].get("atual") is None or any(f["id"] == reg["funcoes"][fn]["atual"] for f in fs), fn
        for f in fs:
            assert f["tipo"] in R.TIPOS, f
            assert 0 <= float(f["qualidade"]) <= 10 and str(f.get("fonte_qualidade") or "").strip(), f
            assert "custo_usd" in f and "checar" in f, f
    ids = [f["id"] for fn in R.funcoes(reg) for f in R.ferramentas(fn, reg)]
    assert len(ids) == len(set(ids)), "id repetido no registro"
    # os números do garimpo estão lá, com a fonte
    _, bt = R.achar("beat_this")
    assert bt["qualidade"] > R.achar("detector_atual")[1]["qualidade"] and "11 de 12" in bt["fonte_qualidade"]
    assert "8 de 8" in R.achar("siglip2")[1]["fonte_qualidade"]
    # plataformas do dono e app do PC estão como opções vivas
    tipos = {f["tipo"] for fn in R.funcoes(reg) for f in R.ferramentas(fn, reg)}
    assert {"local", "api", "conector", "app_pc"} <= tipos


def test_melhor_qualidade_ganha_mesmo_paga():
    from motor import ferramentas_registro as R
    reg = _reg(_f("barata", q=7.0), _f("paga", tipo="api", q=9.0, custo=0.05, saldo={"servico": "fal"}))
    e = R.escolher("f", reg=reg, disponivel_fn=_todas, saldo_fn=lambda s: {"saldo_usd": 10.0})   # saldo conferido
    assert e["id"] == "paga" and not e["fila"]
    assert "a melhor nota" in e["porque"]


def test_mesmo_nivel_fica_a_mais_barata_aberta_antes_da_paga():
    from motor import ferramentas_registro as R
    reg = _reg(_f("paga", tipo="api", q=8.2, custo=0.05), _f("aberta", q=8.0))
    e = R.escolher("f", reg=reg, disponivel_fn=_todas)
    assert e["id"] == "aberta"
    assert "mais barata" in e["porque"]
    # conector (crédito do dono) vem antes da paga por uso, no mesmo nível
    assert R.ranking("f", reg=_reg(_f("api", tipo="api", q=8.0, custo=0.01), _f("con", tipo="conector", q=8.0, custo=None))) [0]["id"] == "con"


def test_nota_sem_medicao_nao_tira_do_lugar_a_provada():
    from motor import ferramentas_registro as R
    reg = _reg(_f("provada", q=8.0), _f("estimada", tipo="local", q=8.5, medida=False))
    assert R.escolher("f", reg=reg, disponivel_fn=_todas)["id"] == "provada"


def test_conector_melhor_vai_para_a_fila_e_o_filme_segue_com_a_proxima():
    from motor import ferramentas_registro as R
    reg = _reg(_f("eleven", tipo="conector", q=9.5, custo=None, plataforma="ElevenLabs"), _f("local", q=7.0), atual="local")
    e = R.escolher("f", reg=reg, disponivel_fn=lambda f: R.disponivel(f))
    assert e["fila"] and e["pedido_para"]["id"] == "eleven"
    assert e["id"] == "local"
    assert "fila" in e["porque"]


def test_ferramenta_ausente_cai_para_a_proxima_com_aviso():
    from motor import ferramentas_registro as R
    reg = _reg(_f("nova", q=9.0, checar={"nao_instalado": "teste"}), _f("atual", q=7.0), atual="atual")
    e = R.escolher("f", reg=reg)
    assert e["id"] == "atual"
    assert any("nova" in a and "imagem" in a for a in e["avisos"])


def test_piso_acima_de_tudo_fica_a_atual_e_nunca_quebra():
    from motor import ferramentas_registro as R
    reg = _reg(_f("atual", q=6.0), atual="atual")
    e = R.escolher("f", 9.0, reg=reg, disponivel_fn=_todas)
    assert e["id"] == "atual" and e["abaixo_do_piso"]
    vazio = R.escolher("f", 9.0, reg=_reg(_f("x", q=5.0, checar={"nao_instalado": "t"})), )
    assert vazio["id"] is None and vazio["avisos"]


def test_saldo_insuficiente_tira_a_api_paga_da_vez():
    from motor import ferramentas_registro as R
    api = _f("fal_x", tipo="api", q=9.0, custo=0.02, saldo={"servico": "fal"})
    reg = _reg(api, _f("local", q=7.0), atual="local")
    e = R.escolher("f", reg=reg, disponivel_fn=_todas, saldo_fn=lambda s: {"saldo_usd": -3.07})
    assert e["id"] == "local" and any("saldo" in a for a in e["avisos"])
    ok = R.escolher("f", reg=reg, disponivel_fn=_todas, saldo_fn=lambda s: {"saldo_usd": 5.0})
    assert ok["id"] == "fal_x" and ok["saldo_conferido"] is True
    # 16/12 (fechamento, achado do revisor): sem conferir o saldo, a API paga NÃO é escolhida (desce para a próxima)
    sem = R.escolher("f", reg=reg, disponivel_fn=_todas)
    assert sem["id"] == "local" and any("saldo não conferido" in a for a in sem["avisos"])


def test_uso_restringe_e_muda_a_nota():
    from motor import ferramentas_registro as R
    reg = R.carregar()
    tudo = lambda f: (f["tipo"] not in R.FORA_DO_SERVIDOR, "")
    assert R.escolher("transcricao", reg=reg, disponivel_fn=tudo)["id"] == "faster_whisper"
    assert R.escolher("transcricao", uso="trecho_com_musica", reg=reg, disponivel_fn=tudo)["id"] == "parakeet_tdt"
    # BiRefNet só concorre em quadro-chave; no vídeo vai o RVM
    assert "birefnet_lite" not in R.ranking("recorte_pessoa", reg=reg)
    assert R.escolher("recorte_pessoa", uso="quadro_chave", reg=reg, disponivel_fn=tudo)["id"] == "birefnet_lite"
    # referência nunca é escolhida
    assert "pycaps" not in R.ranking("legenda", reg=reg)


def test_registro_real_sem_nada_instalado_fica_com_o_que_ja_roda(monkeypatch, tmp_path):
    from motor import ferramentas_registro as R
    monkeypatch.setenv("EDITOR_DADOS", str(tmp_path))
    so_motor = {"faster_whisper", "silero_vad", "kit_casa", "kit_legenda", "acervo_biblioteca", "looks_casa", "detector_atual", "corte_por_volume"}
    e = R.escolher("grafismo", disponivel_fn=lambda f: (f["id"] in so_motor, "ausente"))
    assert e["id"] == "kit_casa"
    assert R.escolher("deteccao_voz", disponivel_fn=lambda f: (f["id"] in so_motor, ""))["id"] == "silero_vad"
    # desligar à mão tira da vez
    monkeypatch.setenv("EDITOR_FERRAMENTAS_DESLIGADAS", "silero_vad")
    assert R.escolher("deteccao_voz", disponivel_fn=lambda f: (f["id"] in so_motor, ""))["id"] == "corte_por_volume"


def test_conferir_saldo_fal_le_o_billing_sem_rede():
    from motor import ferramentas_registro as R
    vistos = []

    def http(url, cabecalhos, corpo=None):
        vistos.append((url, cabecalhos))
        return {"credits": {"current_balance": 12.5}}
    s = R.conferir_saldo("fal", http=http)
    assert s["ok"] and s["saldo_usd"] == 12.5
    assert vistos[0][0] == "https://api.fal.ai/v1/account/billing?expand=credits" and vistos[0][1]["Authorization"].startswith("Key ")
    falha = R.conferir_saldo("fal", http=lambda *a, **k: (_ for _ in ()).throw(OSError("sem rede")))
    assert not falha["ok"] and falha["saldo_usd"] is None
    assert R.conferir_saldo("higgsfield", http=http)["ok"] is False           # estimate precisa do modelo
    h = R.conferir_saldo("higgsfield", modelo="kling", http=lambda url, cabecalhos, corpo=None: {"cost": 0.35})
    assert h["custo_estimado_usd"] == 0.35 and h["saldo_usd"] is None
    assert R.conferir_saldo("picsart")["fora_do_servidor"]


def test_registrar_uso_grava_linha_e_custo_vai_para_o_livro(dados):
    from motor import config
    from motor import ferramentas_registro as R
    from motor.cerebro import gastos
    cfg = config.carregar()
    assert R.registrar_uso(cfg, "silero_vad", projeto="p1", versao="v1")
    assert R.registrar_uso(cfg, "ace_step_fal", projeto="p1", versao="v2")
    usos = R.ler_usos(cfg)
    assert [u["ferramenta"] for u in usos] == ["silero_vad", "ace_step_fal"] and usos[1]["custo_usd"] == 0.018
    livro = gastos.ler(cfg)
    assert len(livro) == 1 and livro[0]["o_que"] == "ferramenta:ace_step_fal" and livro[0]["servico"] == "fal"


# ================================================================== (b) fila de geração
def test_fila_grava_lista_e_conclui_devolvendo_ao_acervo(dados, tmp_path, capsys):
    from motor import config
    from motor.ferramentas import fila_geracao as FG
    from motor.provedores.armazenamento_local import ArmazenamentoLocal
    cfg = config.carregar()
    arm = ArmazenamentoLocal(cfg)
    p = FG.gravar(arm, funcao="grafismo", ferramenta="after_effects_filmit", prompt="título 3D 'OFERTA' com luz dourada",
                  formato={"w": 1080, "h": 1920, "fps": 30, "dur_s": 2.5, "alfa": True}, onde_entra={"t0": 0.0, "t1": 2.5, "camada": "gancho"},
                  projeto="p_kal", versao="v3", seguiu_com="kit_casa", porque="teste")
    assert p["estado"] == "aberto" and p["plataforma"] == "Filmit (After Effects)" and p["prazo"]
    # o mesmo pedido de novo (remontagem) não duplica
    assert FG.gravar(arm, funcao="grafismo", ferramenta="after_effects_filmit", prompt="título 3D 'OFERTA' com luz dourada",
                     formato={}, onde_entra={"t0": 0.0, "t1": 2.5, "camada": "gancho"}, projeto="p_kal")["id"] == p["id"]
    assert [x["id"] for x in FG.listar(arm)] == [p["id"]]
    arq = tmp_path / "titulo.mov"
    arq.write_bytes(b"\x00" * 64)
    feito = FG.concluir(cfg, arm, p["id"], arq, nota="feito no AE")
    assert feito["estado"] == "concluido" and arm.existe(feito["arquivo"]) and feito["arquivo"].startswith("acervo_gerado/p_kal/")
    assert FG.listar(arm) == [] and len(FG.listar(arm, estado=None)) == 1
    # a sessão do Claude usa o comando
    FG._main(["listar", "--todos"])
    assert p["id"] in capsys.readouterr().out
    from motor import ferramentas_registro as R
    assert R.ler_usos(cfg)[-1]["ferramenta"] == "after_effects_filmit"


def test_fila_musica_entra_na_biblioteca_com_licenca_gerada(dados, tmp_path):
    from motor import biblioteca as B
    from motor import config
    from motor.ferramentas import fila_geracao as FG
    from motor.provedores.armazenamento_local import ArmazenamentoLocal
    cfg = config.carregar()
    arm = ArmazenamentoLocal(cfg)
    wav = tmp_path / "trilha.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=3", "-ar", "48000", "-y", str(wav)], check=True)
    p = FG.gravar(arm, funcao="musica", ferramenta="elevenlabs_musica", prompt="pop animado 120 bpm", formato={"dur_s": 3},
                  onde_entra={"t0": 0, "t1": 3}, projeto="p1")
    feito = FG.concluir(cfg, arm, p["id"], wav, custo_usd=0.0)
    assert feito.get("acervo_id"), feito
    item = next(i for i in B.ler(cfg, "trilha") if i["id"] == feito["acervo_id"])
    assert item["licenca"]["tipo"] == "gerada_ia" and item["geracao"]["rota"] == "fila_geracao"


def test_escolher_e_enfileirar_grava_so_quando_a_melhor_e_conector(dados):
    from motor import config
    from motor.ferramentas import fila_geracao as FG
    from motor.provedores.armazenamento_local import ArmazenamentoLocal
    cfg = config.carregar()
    arm = ArmazenamentoLocal(cfg)
    so_kit = lambda f: (f["id"] in ("kit_casa", "faster_whisper"), "ausente")
    e = FG.escolher_e_enfileirar(cfg, arm, "grafismo", pedido={"prompt": "gancho", "formato": {}, "onde_entra": {"t0": 0}},
                                 projeto="p1", disponivel_fn=so_kit)
    assert e["id"] == "kit_casa" and e["pedido_fila"] and FG.ler(arm, e["pedido_fila"])["seguiu_com"] == "kit_casa"
    e2 = FG.escolher_e_enfileirar(cfg, arm, "transcricao", pedido={"prompt": "-", "formato": {}, "onde_entra": None},
                                  projeto="p1", disponivel_fn=so_kit)
    assert e2["id"] == "faster_whisper" and "pedido_fila" not in e2


# ================================================================== (c) júri cego
def _edl_base():
    return json.loads(EXEMPLO_EDL.read_text(encoding="utf-8"))


def _qa(primeiro=0.3, maior=2.0, buracos=0, atendidos=1, faltam=0, repetidos=0, falhas_verdade=()):
    ch = [{"id": "retencao", "ok": True, "bloqueia": False,
           "valor": {"primeiro_estimulo_s": primeiro, "maior_trecho": {"t0": 0, "t1": maior, "dur": maior}, "convite": {"ok": True},
                     "trechos_longos": [], "energia": {"buracos": [{"dur": 1.2}] * buracos}, "fecho": {"longo": False}}},
          {"id": "pedido_atendido", "ok": not faltam, "bloqueia": bool(faltam),
           "valor": {"itens": [{"estado": "atendido"}] * atendidos + [{"estado": "nao_atendido"}] * faltam}},
          {"id": "variedade", "ok": not repetidos, "bloqueia": False,
           "valor": {"comparados": 5, "repetidos": {f"c{i}": ["x"] for i in range(repetidos)}}}]
    for cid in ("fatos", "legenda_x_fala", "voz_externa"):
        ch.append({"id": cid, "ok": cid not in falhas_verdade, "bloqueia": True})
    return {"aprovado": True, "checagens": ch}


def test_juri_e_cego_a_ordem_nao_muda_o_vencedor():
    from motor.etapas.qa import juri_cego as J
    boa, ruim = _edl_base(), _edl_base()
    ruim["duracao"] = 10.5                                      # conteúdo diferente: outra impressão
    a = {"edl": boa, "qa": _qa(), "rotulo": "v2"}
    b = {"edl": ruim, "qa": _qa(primeiro=1.8, maior=5.0, buracos=2, faltam=1, repetidos=3, falhas_verdade=("fatos",)), "rotulo": "v1"}
    r1, r2 = J.julgar(a, b), J.julgar(b, a)
    assert r1["vencedor_rotulo"] == r2["vencedor_rotulo"] == "v2"
    assert r1["cegos"]["X"]["rotulo"] == r2["cegos"]["X"]["rotulo"]          # o sorteio é pelo conteúdo, não pela ordem
    assert all(w == "v2" for w in r1["por_criterio"].values())


def test_juri_sem_qa_mede_pelo_edl_e_nao_quebra_com_lixo():
    from motor.etapas.qa import juri_cego as J
    n = J.notas(_edl_base(), None)
    assert set(J.CRITERIOS) <= set(n["notas"]) and n["por"]["retencao"] == "pelo EDL"
    assert J.notas({}, {"checagens": "lixo"})["notas"]["total"] >= 0
    assert J.notas(None, None)["notas"]["total"] >= 0


def test_julgar_versao_grava_e_avisa_quando_a_nova_perde(dados):
    from motor import config
    from motor.etapas.qa import juri_cego as J
    from motor.provedores.armazenamento_local import ArmazenamentoLocal
    cfg = config.carregar()
    arm = ArmazenamentoLocal(cfg)
    boa, ruim = _edl_base(), _edl_base()
    ruim["duracao"] = 10.5
    arm.gravar_json("saidas/p1/v1/edl.json", boa)
    arm.gravar_json("saidas/p1/v1/qa.json", _qa())
    arm.gravar_json("saidas/p1/v3/edl.json", ruim)                      # a v2 sumiu: compara com a v1
    arm.gravar_json("saidas/p1/v3/qa.json", _qa(primeiro=2.0, maior=6.0, faltam=1))
    r = J.julgar_versao(arm, "p1", "v3")
    assert r["anterior"] == "v1" and r["vencedor"] == "v1" and not r["nova_ganhou"] and r["bloqueia"] is False
    assert "PERDEU" in r["aviso"]
    assert arm.ler_json("saidas/p1/v3/juri_cego.json")["vencedor"] == "v1"
    assert J.julgar_versao(arm, "p1", "v1") is None                     # sem anterior
    assert J.julgar_versao(arm, "p_nao_existe", "v9") is None


# ================================================================== (d) exportação editável
def _edl_completo():
    e = _edl_base()
    e["trilha"] = {**e["trilha"], "chave": "biblioteca/trilhas/feira.wav",
                   "faixas": [{"chave": "biblioteca/trilhas/feira.wav", "entra_em": 0, "s_de": 2.0},
                              {"chave": "biblioteca/trilhas/b.wav", "entra_em": 5, "s_de": 0, "xf": 0.5, "razao": 1.05}]}
    return e


def test_fcpxml_110_valido_com_cortes_faixas_e_marcadores(tmp_path):
    from motor import exportar_editavel as X
    edl = _edl_completo()
    r = X.exportar(edl, tmp_path, nome="Super Kal - teste - editável")
    assert r["problemas"] == []
    fcp = pathlib.Path(r["arquivos"]["fcpxml"])
    assert fcp.name == "Super Kal - teste - editavel.fcpxml"           # sem acento (o envio ao Dropbox descarta)
    raiz = ET.parse(fcp).getroot()
    assert raiz.tag == "fcpxml" and raiz.get("version") == "1.10"
    gap = raiz.find("./library/event/project/sequence/spine/gap")
    clipes = gap.findall("asset-clip")
    video = [c for c in clipes if c.get("srcEnable") == "video"]
    voz = [c for c in clipes if c.get("audioRole") == "dialogue"]
    musica = [c for c in clipes if c.get("audioRole") == "music"]
    sfx = [c for c in clipes if c.get("audioRole") == "effects"]
    assert len(video) == len(edl["planos"]) and len(voz) == len(edl["voz"]) and len(musica) == 2 and len(sfx) == len(edl["sfx"])
    assert {int(c.get("lane")) for c in video} == {1} and all(int(c.get("lane")) < 0 for c in voz + musica + sfx)
    # corte: P2 começa aos 3 s do filme e lê a fonte aos 6,5 s
    p2 = next(c for c in video if c.get("name") == "P2")
    assert X.segundos(p2.get("offset")) == 3 and X.segundos(p2.get("start")) == X.Fraction(13, 2)
    # velocidade vira timeMap; o cruzamento das faixas de música fica em faixas diferentes
    assert next(c for c in video if c.get("name") == "P1").find("timeMap") is not None
    assert len({c.get("lane") for c in musica}) == 2
    marc = [m.get("value") for m in gap.findall("marker")]
    assert sum(1 for m in marc if m.startswith("GRAFISMO")) == len(edl["motion"])
    assert any(m.startswith("TRANSIÇÃO whip") for m in marc)
    assert len(gap.findall("chapter-marker")) == len(edl["blocos"])
    assert pathlib.Path(r["arquivos"]["srt"]).read_text(encoding="utf-8").startswith("1\n00:00:00,200 --> 00:00:02,650")
    assert X.validar_xmeml(pathlib.Path(r["arquivos"]["premiere"])) == []


def test_validador_acusa_fcpxml_quebrado(tmp_path):
    from motor import exportar_editavel as X
    txt, _ = X.gerar_fcpxml(_edl_completo(), nome="x")
    assert X.validar_fcpxml(txt) == []
    assert any("não existe" in p for p in X.validar_fcpxml(txt.replace('ref="r2"', 'ref="r99"', 1)))
    assert any("grade" in p for p in X.validar_fcpxml(txt.replace('offset="3s"', 'offset="3001/1000s"', 1)))
    assert any("versão" in p for p in X.validar_fcpxml(txt.replace('version="1.10"', 'version="1.6"')))
    assert X.validar_fcpxml("<nao") and X.validar_fcpxml("<a/>")


def test_edl_antigo_sem_partes_opcionais_exporta(tmp_path):
    from motor import exportar_editavel as X
    antigo = copy.deepcopy(_edl_base())
    for k in ("blocos", "fx", "vel_fala", "origem", "tom_sala", "qa"):
        antigo.pop(k, None)
    antigo["legendas"] = {"palavras": []}
    antigo["trilha"] = {"chave": None}
    r = X.exportar(antigo, tmp_path / "a", nome="antigo")
    assert r["problemas"] == [] and "srt" not in r["arquivos"] and r["contagem"]["trilha"] == 0
    # 29,97 qps: grade 1001/30000
    ntsc = copy.deepcopy(antigo)
    ntsc["formato"]["fps"] = 29.97
    txt, _ = X.gerar_fcpxml(ntsc, nome="ntsc")
    assert 'frameDuration="1001/30000s"' in txt and X.validar_fcpxml(txt) == []


def test_exportar_versao_guarda_no_armazenamento(dados):
    from motor import config
    from motor import exportar_editavel as X
    from motor.provedores.armazenamento_local import ArmazenamentoLocal
    cfg = config.carregar()
    arm = ArmazenamentoLocal(cfg)
    arm.gravar_json("saidas/p_demo/v2/edl.json", _edl_completo())
    r = X.exportar_versao(cfg, arm, "p_demo", "v2", nome="creat.MTT - demo - projeto editavel")
    assert r["problemas"] == [] and r["pasta_dropbox"] == "7 - Projeto editável"
    assert all(arm.existe(k) and k.startswith("saidas/p_demo/v2/projeto_editavel/") for k in r["chaves"])
    assert any(k.endswith(".fcpxml") for k in r["chaves"]) and any(k.endswith("premiere.xml") for k in r["chaves"])


def test_fcpxml_passa_no_dtd_oficial_da_apple(tmp_path):
    dtd = os.environ.get("EDITOR_FCPXML_DTD", "/tmp/claude-0/onda6-roteador/dtd/FCPXMLv1_10.dtd")
    if not (shutil.which("xmllint") and pathlib.Path(dtd).is_file()):
        pytest.skip("sem xmllint ou sem o FCPXMLv1_10.dtd no disco")
    from motor import exportar_editavel as X
    r = X.exportar(_edl_completo(), tmp_path, nome="dtd")
    p = subprocess.run(["xmllint", "--noout", "--dtdvalid", dtd, r["arquivos"]["fcpxml"]], capture_output=True, text=True, check=False)
    assert p.returncode == 0, p.stderr[-800:]


def test_auto_editor_le_o_fcpxml_com_os_mesmos_cortes(tmp_path):
    ae = os.environ.get("EDITOR_AUTO_EDITOR") or shutil.which("auto-editor")
    if not ae or not pathlib.Path(ae).exists():
        pytest.skip("auto-editor não está nesta máquina (só referência de formato)")
    from motor import exportar_editavel as X
    midia = tmp_path / "midia"
    midia.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=6", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "-y",
                    str(midia / "a001.mp4")], check=True)
    edl = {"versao": "1", "projeto": "p_ref", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 4.0,
           "fontes": {"a001": {"chave": "entrada/p_ref/a001.mp4", "offset": 0}},
           "voz": [{"id": "V1", "fonte": "a001", "s0": 0.5, "s1": 2.0, "t0": 0.0, "t1": 1.5}],
           "planos": [{"id": "P1", "t0": 0, "t1": 2.0, "fonte": "a001", "s0": 0.5}, {"id": "P2", "t0": 2.0, "t1": 4.0, "fonte": "a001", "s0": 3.6}],
           "motion": [], "legendas": {"palavras": []}, "trilha": {"chave": None}, "sfx": [], "master": {}}
    r = X.exportar(edl, tmp_path / "out", nome="ref", raiz_midia=str(midia), duracao_de=lambda t, c: 6.0)
    saida = tmp_path / "out" / "lido.xml"
    subprocess.run([ae, r["arquivos"]["fcpxml"], "--export", "premiere", "-o", str(saida)], check=True, capture_output=True, timeout=120)
    raiz = ET.parse(saida).getroot()
    cortes = sorted((int(c.findtext("start")), int(c.findtext("end")), int(c.findtext("in"))) for c in raiz.iter("clipitem"))
    assert (0, 60, 15) in cortes and (60, 120, 108) in cortes and (0, 45, 15) in cortes
