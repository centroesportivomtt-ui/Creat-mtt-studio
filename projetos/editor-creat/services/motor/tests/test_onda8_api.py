"""Onda 8 (16/12), frente das rotas da tela e da exportação editável.

Ordens do dono que mandam aqui: "é para você usar tudo" (o exportador, o roteador e a fila ganham rota) e "versão com defeito não
deve sair de forma nenhuma" (nenhuma rota devolve tentativa interna nem exporta versão que não passou em tudo).

(a) GET /v1/projetos/{pid}: `versoes` filtrado no servidor, internas em `tentativas_tecnicas`, texto sem número de tentativa;
(b) exportação editável: só versão aprovada, FCPXML 1.9/1.10 com caminhos relativos ao pacote, mídia só deste projeto;
(c) leitura para a tela: painel das ferramentas, fila de geração e acervo por família;
(d) nada de caminho do servidor nem chave em resposta; toda rota nova atrás do token.
"""
import copy
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
import validar  # noqa: E402  (packages/schemas/py, no caminho pelo conftest)
from fastapi.testclient import TestClient  # noqa: E402

TOKEN = "tok-onda8-nao-pode-sair"
EDL_REAL = pathlib.Path("/tmp/claude-0/onda7/edl_v9.json")          # Super Kal v9 (caso real, só leitura)
QA_REAL = pathlib.Path("/tmp/claude-0/onda7/qa_v9.json")


@pytest.fixture()
def cli(dados, monkeypatch):
    monkeypatch.setenv("MOTOR_TOKEN", TOKEN)
    monkeypatch.delenv("EDITOR_EDITAVEL_PACOTE_MAX_GB", raising=False)
    from motor.api.app import criar
    c = TestClient(criar())
    c.headers.update({"Authorization": f"Bearer {TOKEN}"})
    return c


def _cfg():
    from motor import config
    return config.carregar()


def _arm():
    from motor.provedores.armazenamento_local import ArmazenamentoLocal
    return ArmazenamentoLocal(_cfg())


def _con():
    from motor import banco
    return banco.conectar(_cfg().banco)


def _projeto(cli, *, nome="Super Kal - Reel 15-12", versoes=(), dados=None, estado=None) -> str:
    from motor import banco
    pid = cli.post("/v1/projetos", json={"nome": nome}).json()["id"]
    k = _con()
    try:
        for i, (v, est) in enumerate(versoes):
            k.execute("INSERT INTO versoes (id, projeto, estado, video, criado) VALUES (?,?,?,?,?)",
                      (v, pid, est, f"saidas/{pid}/{v}/final.mp4", f"2026-12-16T10:00:{i:02d}Z"))
        if dados is not None:
            k.execute("UPDATE projetos SET dados=? WHERE id=?", (json.dumps({"usuario": "marcos", **dados}), pid))
        if estado:
            k.execute("UPDATE projetos SET estado=? WHERE id=?", (estado, pid))
    finally:
        k.close()
    assert banco is not None
    return pid


def _edl(pid: str) -> dict:
    return {"versao": "1", "projeto": pid, "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 8.0,
            "fontes": {"C01": {"chave": f"entrada/{pid}/a001.mov", "offset": 0.0}, "C02": {"chave": f"entrada/{pid}/a002.mov", "offset": 0.0}},
            "voz": [{"id": "F1", "fonte": "C01", "s0": 1.0, "s1": 4.0, "t0": 0.0, "t1": 3.0, "texto": "olha a oferta"},
                    {"id": "F2", "fonte": "C02", "s0": 0.5, "s1": 4.5, "t0": 3.0, "t1": 7.0, "ganho_db": -2.0}],
            "planos": [{"id": "P1", "t0": 0.0, "t1": 3.0, "fonte": "C01", "s0": 1.0},
                       {"id": "P2", "t0": 3.0, "t1": 8.0, "fonte": "C02", "s0": 0.5, "vel": 0.95}],
            "motion": [{"id": "g1", "modelo": "gancho", "de": 0.0, "ate": 2.0,
                        "props": {"linhas": ["O QUE VAI NA SACOLA?"], "logo": "/dados/armazenamento/marcas/superkal/logo.svg"}}],
            "legendas": {"palavras": [[0.2, 0.6, "olha"], [0.6, 0.9, "a"], [0.9, 1.6, "oferta."]]},
            "fx": [{"t": 3.0, "tipo": "whip", "dur": 0.3}],
            "blocos": [{"id": "B1", "t0": 0.0, "funcao": "gancho"}, {"id": "B2", "t0": 3.0, "funcao": "prova"}],
            "trilha": {"chave": "biblioteca/trilhas/arrancada.wav", "emendas": [[0.0, 0.0, 8.0, 0.0]], "ganho_db": -14.0},
            "sfx": [{"t": 0.0, "som": "abre", "g": -6}, {"t": 3.0, "som": "swish_ar", "g": -5}, {"t": 5.0, "som": "meu_plim", "g": -8}],
            "master": {}}


def _qa(aprovado=True, bloqueio=False) -> dict:
    return {"aprovado": aprovado, "checagens": [{"id": "lufs", "ok": True, "bloqueia": True},
                                                {"id": "fala_cortada", "ok": not bloqueio, "bloqueia": True}]}


def _ficha_trilha(ident: str, licenca: dict | None = None) -> None:
    """A ficha da trilha na biblioteca (<dados>/biblioteca/trilhas.json), como `biblioteca.registrar` grava."""
    from motor import biblioteca as B
    cfg = _cfg()
    itens = [t for t in B.ler(cfg, "trilha") if t.get("id") != ident]
    itens.append({"id": ident, "titulo": ident, "chave": f"biblioteca/trilhas/{ident}.wav", "ativo": True,
                  "licenca": licenca if licenca is not None else {"tipo": "propria", "fonte": "creat.MTT", "uso_comercial": True}})
    arq = pathlib.Path(cfg.dados) / "biblioteca" / "trilhas.json"
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(itens), encoding="utf-8")


def _aprovada(cli, *, edl=None, qa=None, versoes=(("v3", "entregue"),), dados=None, nome="Super Kal - Reel 15-12") -> tuple[str, str]:
    """Projeto com a versão v3 entregue e aprovada na conferência, com a mídia no armazenamento."""
    pid = _projeto(cli, nome=nome, versoes=versoes, dados=dados, estado="entregue")
    arm = _arm()
    arm.gravar_json(f"saidas/{pid}/v3/edl.json", edl if edl is not None else _edl(pid))
    if qa is not False:
        arm.gravar_json(f"saidas/{pid}/v3/qa.json", qa or _qa())
    arm.gravar_bytes(f"entrada/{pid}/a001.mov", b"A" * 3000)
    arm.gravar_bytes(f"entrada/{pid}/a002.mov", b"B" * 5000)
    arm.gravar_bytes("biblioteca/trilhas/arrancada.wav", b"T" * 700)
    _ficha_trilha("arrancada")                                            # trilha da biblioteca com ficha e licença (fecho da onda 8)
    arm.gravar_bytes("biblioteca/sfx/meu_plim.wav", b"P" * 90)            # efeito que o dono registrou
    arm.gravar_bytes(f"saidas/{pid}/v3/stems/sfx.flac", b"S" * 40)
    arm.gravar_bytes(f"saidas/{pid}/v3/stems/reais.flac", b"R" * 40)      # som do banco isolado: nunca sai
    k = _con()
    try:
        for i, nome_orig in ((1, "Video 15-12-2026 11 55 25.mov"), (2, "Video 15-12-2026 11 57 52.mov")):
            k.execute("INSERT INTO arquivos (id, projeto, nome, chave, bytes, estado, criado) VALUES (?,?,?,?,?,?,?)",
                      (f"a00{i}", pid, nome_orig, f"entrada/{pid}/a00{i}.mov", 1000, "pronto", "2026-12-16T09:00:00Z"))
    finally:
        k.close()
    return pid, f"/v1/projetos/{pid}/versoes/v3/editavel"


def _sem_segredo(texto: str) -> None:
    """Nenhuma resposta leva o token, o caminho da pasta de dados nem campo interno."""
    assert TOKEN not in texto
    assert str(_cfg().dados) not in texto
    assert '"_chave"' not in texto and "/tmp/" not in texto


# ================================================================== (a) GET /v1/projetos/{pid}
def test_projeto_nao_devolve_tentativa_interna_em_versoes(cli):
    """Antes: `versoes` era a tabela crua (v1, v2, v3) e só o site filtrava. Agora o servidor filtra com a regra de versoes.py."""
    pid = _projeto(cli, versoes=[("v1", "entregue"), ("v2", "montada"), ("v3", "tentativa_reprovada")],
                   dados={"internas": ["v2"], "tentativas": [{"versao": "v3", "onde": "portao", "barrou": ["fala_cortada"], "repetiu": []}]})
    p = cli.get(f"/v1/projetos/{pid}").json()
    assert [v["id"] for v in p["versoes"]] == ["v1"]
    tec = {t["id"]: t for t in p["tentativas_tecnicas"]}
    assert set(tec) == {"v2", "v3"}                                     # a engenharia continua lendo, em campo separado
    assert tec["v3"]["estado"] == "tentativa_reprovada" and tec["v3"]["onde"] == "portao" and tec["v3"]["barrou"] == ["fala_cortada"]
    assert all("video" not in t and "link" not in t for t in tec.values())      # tentativa nunca toca nem baixa
    # a mesma função da lista de versões: as duas rotas mostram exatamente as mesmas versões
    assert [v["id"] for v in cli.get(f"/v1/projetos/{pid}/versoes").json()["versoes"]] == [v["id"] for v in p["versoes"]]


def test_projeto_sem_numero_de_tentativa_em_texto_para_o_dono(cli):
    from motor import banco
    pid = _projeto(cli, versoes=[("v1", "entregue"), ("v2", "montada")],
                   dados={"internas": ["v2"], "precisa_de_voce": {"frase": "Parei antes de gastar mais: a V2 corta a fala.",
                                                                   "falta": "a versão v2 corta a fala", "versao_tecnica": "v2"}})
    k = _con()
    try:
        j2 = banco.enfileirar(k, "montagem", pid, "v2")
        banco.enfileirar(k, "entrega", pid, "v1")
        k.execute("UPDATE jobs SET erro=? WHERE id=?", ("Traceback...\nRuntimeError: a V2 parou no render; a V1 segue no ar", j2))
    finally:
        k.close()
    p = cli.get(f"/v1/projetos/{pid}").json()
    jobs = {j["etapa"]: j for j in p["jobs"]}
    assert jobs["montagem"]["alvo"] is None and jobs["montagem"]["versao_tecnica"] == "v2"
    assert "V2" not in jobs["montagem"]["erro"] and "V1" in jobs["montagem"]["erro"]     # a versão que o dono vê continua com número
    assert jobs["entrega"]["alvo"] == "v1" and "versao_tecnica" not in jobs["entrega"]
    pv = p["dados"]["precisa_de_voce"]
    assert not re.search(r"\b[Vv]2\b", pv["frase"] + " " + pv["falta"]) and pv["versao_tecnica"] == "v2"


def test_projeto_antigo_sem_internas_fica_igual(cli):
    pid = _projeto(cli, versoes=[("v1", "reprovada_qa"), ("v2", "entregue")])
    k = _con()
    try:
        from motor import banco
        banco.enfileirar(k, "montagem", pid, "v2")
    finally:
        k.close()
    p = cli.get(f"/v1/projetos/{pid}").json()
    assert [(v["id"], v["estado"]) for v in p["versoes"]] == [("v1", "reprovada_qa"), ("v2", "entregue")]   # reprovada antiga segue visível
    assert set(p["versoes"][0]) == {"id", "estado", "video", "qa", "link", "reprovacao", "criado",
                                    "numero_mostrado", "rotulo",                  # 17/12 (onda 10): o número que o dono vê
                                    "medida"}                                     # 17/12 (onda 11): tempo e custo da versão
    assert p["tentativas_tecnicas"] == [] and p["jobs"][0]["alvo"] == "v2" and "versao_tecnica" not in p["jobs"][0]


# ================================================================== (b) exportação editável: o exportador
def test_pacote_tem_caminhos_relativos_e_o_antigo_continua_absoluto(tmp_path):
    from motor import exportar_editavel as X
    edl = _edl("p_demo")
    r = X.exportar(edl, tmp_path / "pacote", nome="Super Kal - teste", raiz_midia=X.PASTA_MIDIA)
    assert r["problemas"] == [] and r["relativo"] is True
    raiz = ET.parse(r["arquivos"]["fcpxml"]).getroot()
    srcs = [m.get("src") for m in raiz.iter("media-rep")]
    assert srcs and all(X.problema_caminho(s) is None for s in srcs)
    assert "Midia/a001.mov" in srcs and "Midia/arrancada.wav" in srcs and "Midia/sfx/abre.wav" in srcs
    assert set(srcs) == {m["no_pacote"] for m in r["midias"]}            # a lista da mídia e o XML dizem os mesmos nomes
    xm = pathlib.Path(r["arquivos"]["premiere"]).read_text(encoding="utf-8")
    assert "<pathurl>Midia/a001.mov</pathurl>" in xm and "file://" not in xm
    assert 'pasta "Midia" AO LADO' in pathlib.Path(r["arquivos"]["leia"]).read_text(encoding="utf-8")
    # compatível: sem pedir pacote, sai como antes (file:///Midia/...) e continua válido
    ant = X.exportar(edl, tmp_path / "abs", nome="Super Kal - teste")
    txt = pathlib.Path(ant["arquivos"]["fcpxml"]).read_text(encoding="utf-8")
    assert ant["problemas"] == [] and ant["relativo"] is False and 'src="file:///Midia/a001.mov"' in txt
    assert X.validar_fcpxml(txt, relativo=False) == []
    assert any("não é relativa ao pacote" in p for p in X.validar_fcpxml(txt, relativo=True))


def test_validador_do_pacote_acusa_caminho_que_sai_da_pasta():
    from motor import exportar_editavel as X
    txt, _ = X.gerar_fcpxml(_edl("p_demo"), nome="x", raiz_midia="Midia")
    nomes = {m["no_pacote"] for m in X.midias(_edl("p_demo"))}
    assert X.validar_fcpxml(txt, relativo=True, arquivos=nomes) == []
    assert any(".." in p for p in X.validar_fcpxml(txt.replace('src="Midia/a001.mov"', 'src="Midia/../../etc/passwd"'), relativo=True))
    assert any("lista do pacote" in p for p in X.validar_fcpxml(txt, relativo=True, arquivos=nomes - {"Midia/a002.mov"}))
    assert any("raiz do disco" in p for p in X.validar_fcpxml(txt.replace('src="Midia/a001.mov"', 'src="/dados/a001.mov"'), relativo=True))
    for ruim in ("file:///Midia/a.mov", "/Midia/a.mov", "C:\\Midia\\a.mov", "Midia\\a.mov", "../a.mov", ""):
        assert X.problema_caminho(ruim)
    assert X.problema_caminho("Midia/sfx/abre.wav") is None and X.problema_caminho("Midia/Video%2015.mov") is None


def test_fcpxml_sai_em_1_9_e_1_10_com_tempos_racionais():
    from motor import exportar_editavel as X
    for ver in ("1.9", "1.10"):
        txt, _ = X.gerar_fcpxml(_edl("p_demo"), nome="x", raiz_midia="Midia", versao=ver)
        raiz = ET.fromstring(txt.encode())
        assert raiz.get("version") == ver and X.validar_fcpxml(txt, relativo=True) == []
        tempos = [el.get(a) for el in raiz.iter() for a in ("offset", "start", "duration", "frameDuration", "tcStart") if el.get(a)]
        assert tempos and all(re.fullmatch(r"\d+(/\d+)?s", t) for t in tempos)        # "67/30s" ou "2s": nunca decimal
    with pytest.raises(ValueError):
        X.gerar_fcpxml(_edl("p_demo"), nome="x", versao="1.6")
    assert any("versão" in p for p in X.validar_fcpxml(txt.replace('version="1.10"', 'version="1.6"')))


def test_validador_acusa_ordem_que_o_dtd_recusa_e_clipe_alem_da_midia():
    from motor import exportar_editavel as X
    txt, _ = X.gerar_fcpxml(_edl("p_demo"), nome="x", raiz_midia="Midia")
    raiz = ET.fromstring(txt.encode())
    gap = raiz.find("./library/event/project/sequence/spine/gap")
    marc = gap.find("marker")
    gap.remove(marc)
    gap.insert(0, marc)                                               # marcador antes dos clipes
    assert any("clipes antes" in p for p in X.validar_fcpxml(ET.tostring(raiz, encoding="unicode")))
    raiz = ET.fromstring(txt.encode())
    vel = next(c for c in raiz.iter("asset-clip") if c.find("timeMap") is not None and c.find("adjust-volume") is None)
    ET.SubElement(vel, "adjust-volume", amount="-3dB")
    tm = vel.find("timeMap")
    vel.remove(tm)
    vel.append(tm)                                                    # timeMap depois do volume
    assert any("timeMap depois do volume" in p for p in X.validar_fcpxml(ET.tostring(raiz, encoding="unicode")))
    raiz = ET.fromstring(txt.encode())
    for a in raiz.iter("asset"):
        a.set("duration", "1s")                                       # mídia de 1 s: os clipes passam do fim
    assert any("além do fim da mídia" in p for p in X.validar_fcpxml(ET.tostring(raiz, encoding="unicode")))


def test_fontes_com_o_mesmo_nome_de_arquivo_nao_apontam_para_um_arquivo_so():
    from motor import exportar_editavel as X
    edl = _edl("p_demo")
    edl["fontes"] = {"C01": {"chave": "derivados/p_demo/a001/trecho.mp4"}, "C02": {"chave": "derivados/p_demo/a002/trecho.mp4"}}
    nomes = X.nomes_fontes(edl)
    assert nomes == {"C01": "C01_trecho.mp4", "C02": "C02_trecho.mp4"}
    mids = X.midias(edl)
    assert [m["tipo"] for m in mids[:2]] == ["trecho", "trecho"] and len({m["no_pacote"] for m in mids}) == len(mids)
    txt, _ = X.gerar_fcpxml(edl, nome="x", raiz_midia="Midia")
    assert 'src="Midia/C01_trecho.mp4"' in txt and 'src="Midia/C02_trecho.mp4"' in txt
    assert X.nomes_fontes(_edl("p_demo")) == {"C01": "a001.mov", "C02": "a002.mov"}      # sem repetição, o nome não muda


def test_nota_do_marcador_nao_leva_caminho_do_servidor():
    from motor import exportar_editavel as X
    txt, _ = X.gerar_fcpxml(_edl("p_demo"), nome="x", raiz_midia="Midia")
    assert "logo.svg" in txt and "/dados/armazenamento" not in txt and "marcas/superkal" not in txt
    assert X._sem_caminho({"a": ["entrada/p_x/a001.mov", "3/4 do preço", "/ sem caminho"]}) == {"a": ["a001.mov", "3/4 do preço", "/ sem caminho"]}


def test_edl_real_do_super_kal_v9_vira_pacote_valido(tmp_path):
    """O caso real (Super Kal v9, 17 planos, 10 falas, 19 efeitos): estrutura, tempos racionais, caminhos relativos e, quando a
    máquina tem o xmllint e os DTDs oficiais da Apple (EDITOR_FCPXML_DTD_DIR), a validação pelo DTD nas duas versões."""
    if not EDL_REAL.is_file():
        pytest.skip("o EDL real da v9 não está nesta máquina")
    from motor import exportar_editavel as X
    edl = json.loads(EDL_REAL.read_text(encoding="utf-8"))
    dtd_dir = pathlib.Path(os.environ.get("EDITOR_FCPXML_DTD_DIR", "/nao-existe"))
    for ver in X.VERSOES_FCPXML:
        r = X.exportar(edl, tmp_path / ver, nome="Super Kal - Reel 15-12", raiz_midia=X.PASTA_MIDIA, versao_fcpxml=ver)
        assert r["problemas"] == []
        assert r["contagem"] == {"planos": 17, "voz": 10, "trilha": 1, "sfx": 19, "marcadores": 21, "capitulos": 10}
        raiz = ET.parse(r["arquivos"]["fcpxml"]).getroot()
        assert raiz.get("version") == ver
        srcs = [m.get("src") for m in raiz.iter("media-rep")]
        assert len(srcs) == 14 and all(s.startswith("Midia/") and X.problema_caminho(s) is None for s in srcs)
        clipes = raiz.findall("./library/event/project/sequence/spine/gap/asset-clip")
        assert len(clipes) == 17 + 10 + 1 + 19
        txt = pathlib.Path(r["arquivos"]["fcpxml"]).read_text(encoding="utf-8")
        assert "p_89aa45e10e" not in txt and "entrada/" not in txt and "biblioteca/" not in txt and "/dados/" not in txt
        dtd = dtd_dir / f"FCPXMLv{ver.replace('.', '_')}.dtd"
        if shutil.which("xmllint") and dtd.is_file():
            p = subprocess.run(["xmllint", "--noout", "--dtdvalid", str(dtd), r["arquivos"]["fcpxml"]], capture_output=True, text=True, check=False)
            assert p.returncode == 0, p.stderr[-800:]


# ================================================================== (b) exportação editável: as rotas
def test_editavel_de_versao_aprovada_devolve_fcpxml_e_lista_da_midia(cli):
    pid, u = _aprovada(cli)
    r = cli.get(u)
    assert r.status_code == 200
    m = r.json()
    assert validar.erros("editavel", m) == []
    assert m["pronto"] is True and m["problemas"] == [] and m["nome"] == "Super Kal - Reel 15-12" and m["pasta_midia"] == "Midia"
    assert [a["qual"] for a in m["arquivos"]] == ["fcpxml", "premiere", "legenda", "leia"]
    mid = {x["no_pacote"]: x for x in m["midias"]}
    assert mid["Midia/a001.mov"]["incluido"] and mid["Midia/a001.mov"]["bytes"] == 3000
    assert mid["Midia/a001.mov"]["nome_original"] == "Video 15-12-2026 11 55 25.mov"
    assert mid["Midia/arrancada.wav"]["tipo"] == "trilha" and mid["Midia/arrancada.wav"]["incluido"]
    assert mid["Midia/sfx/meu_plim.wav"]["incluido"] and mid["Midia/sfx/meu_plim.wav"]["origem"] == "biblioteca"
    # efeito da casa (gravação licenciada só dentro do filme) e efeito gerado na montagem não saem soltos
    assert not mid["Midia/sfx/abre.wav"]["incluido"] and mid["Midia/sfx/abre.wav"]["url"] is None and "licença" in mid["Midia/sfx/abre.wav"]["motivo"]
    assert not mid["Midia/sfx/swish_ar.wav"]["incluido"] and mid["Midia/sfx/swish_ar.wav"]["origem"] == "gerado"
    assert [s["nome"] for s in m["stems"]] == ["sfx.flac"]              # o stem `reais` nunca aparece
    _sem_segredo(r.text)
    # o FCPXML da rota: 1.10, caminhos relativos, os mesmos nomes da lista
    f = cli.get(m["arquivos"][0]["url"])
    assert f.status_code == 200 and f.headers["content-disposition"] == 'attachment; filename="Super Kal - Reel 15-12.fcpxml"'
    assert f.headers["cache-control"] == "no-store, private"
    from motor import exportar_editavel as X
    assert X.validar_fcpxml(f.text, relativo=True, arquivos=set(mid)) == []
    raiz = ET.fromstring(f.text.encode())
    assert raiz.get("version") == "1.10" and {x.get("src") for x in raiz.iter("media-rep")} == set(mid)
    _sem_segredo(f.text)
    assert pid not in f.text and "entrada/" not in f.text               # nem o código do projeto nem chave do armazenamento
    f9 = cli.get(u + "/fcpxml?fcpxml=1.9")
    assert f9.status_code == 200 and '<fcpxml version="1.9">' in f9.text
    assert cli.get(u + "/fcpxml?fcpxml=1.6").status_code == 422
    assert "<xmeml" in cli.get(u + "/premiere").text and "olha a oferta." in cli.get(u + "/legenda").text
    leia = cli.get(u + "/leia").text
    assert "Midia/a001.mov  = Video 15-12-2026 11 55 25.mov" in leia and "Midia/sfx/abre.wav (nao vem no pacote)" in leia
    # a mídia sai pelo id da lista, com Range
    g = cli.get(mid["Midia/a001.mov"]["url"])
    assert g.status_code == 200 and g.content == b"A" * 3000 and g.headers["content-disposition"] == 'attachment; filename="a001.mov"'
    p = cli.get(mid["Midia/a002.mov"]["url"], headers={"Range": "bytes=10-19"})
    assert p.status_code == 206 and p.content == b"B" * 10 and p.headers["content-range"] == "bytes 10-19/5000"
    h = cli.head(mid["Midia/arrancada.wav"]["url"])
    assert h.status_code == 200 and h.headers["content-length"] == "700"
    casa = next(x for x in m["midias"] if x["no_pacote"] == "Midia/sfx/abre.wav")
    assert cli.get(f"{u}/midia/{casa['id']}").status_code == 403
    assert cli.get(f"{u}/midia/m99").status_code == 404 and cli.get(f"{u}/midia/..%2Fx").status_code in (404, 422)
    assert cli.get(f"{u}/midia/abc").status_code == 422


ROTAS_EDITAVEL = ("", "/fcpxml", "/premiere", "/legenda", "/leia", "/midia/m1", "/pacote.zip", "/pacote.zip?midia=tudo")


@pytest.mark.parametrize("caso", ["interna_montada", "interna_entregue", "tentativa_reprovada", "reprovada_qa", "reprovada_pelo_dono",
                                  "montando", "erro", "qa_reprovado", "qa_com_bloqueio", "sem_qa"])
def test_editavel_de_versao_que_nao_passou_responde_403_em_toda_rota(cli, caso):
    """Ordem do dono: "versão com defeito não deve sair de forma nenhuma". Nem a versão, nem o projeto editável dela.
    Fecho da onda 8: a frase da tentativa interna só para a interna; o resto diz "esta versão ainda não foi aprovada"."""
    from motor.api import editavel as E
    from motor.api import versoes as V
    estado = {"interna_montada": "montada", "interna_entregue": "entregue", "tentativa_reprovada": "tentativa_reprovada",
              "reprovada_qa": "reprovada_qa", "reprovada_pelo_dono": "reprovada", "montando": "montando", "erro": "erro"}.get(caso, "entregue")
    dados = {"internas": ["v3"]} if caso.startswith("interna") else None
    qa = {"qa_reprovado": _qa(aprovado=False), "qa_com_bloqueio": _qa(aprovado=True, bloqueio=True), "sem_qa": False}.get(caso)
    _pid, u = _aprovada(cli, versoes=(("v3", estado),), dados=dados, qa=qa)
    frase = V.NAO_MOSTRA if caso.startswith("interna") or caso == "tentativa_reprovada" else E.NAO_APROVADA
    for rota in ROTAS_EDITAVEL:
        r = cli.get(u + rota)
        assert r.status_code == 403 and r.json()["detail"] == frase, (caso, rota, r.status_code, r.json().get("detail"))
    assert cli.head(u + "/midia/m1").status_code == 403


def test_editavel_com_o_qa_real_da_v9_que_foi_reprovada(cli):
    """O caso real: a v9 do Super Kal tinha 3 bloqueios de áudio. Mesmo se o estado dissesse 'entregue', o projeto dela não sai."""
    if not (EDL_REAL.is_file() and QA_REAL.is_file()):
        pytest.skip("o caso real da v9 não está nesta máquina")
    from motor.api import editavel as E
    qa = json.loads(QA_REAL.read_text(encoding="utf-8"))
    assert qa["aprovado"] is False
    _pid, u = _aprovada(cli, edl=json.loads(EDL_REAL.read_text(encoding="utf-8")), qa=qa)
    r = cli.get(u + "/fcpxml")
    assert r.status_code == 403 and r.json()["detail"] == E.NAO_APROVADA


def test_editavel_erros_de_endereco(cli):
    pid, u = _aprovada(cli)
    assert cli.get("/v1/projetos/p_naoexiste/versoes/v3/editavel").status_code == 404
    assert cli.get(f"/v1/projetos/{pid}/versoes/v77/editavel").status_code == 404
    assert cli.get(f"/v1/projetos/{pid}/versoes/v3;x/editavel").status_code == 422
    assert cli.get(u + "/pacote.zip?midia=outra").status_code == 422
    _arm().apagar(f"saidas/{pid}/v3/edl.json")
    assert cli.get(u).status_code == 410                                # versão entregue cujos arquivos já foram limpos


def test_editavel_so_entrega_midia_deste_projeto(cli):
    """O EDL não faz o servidor entregar arquivo de outro projeto nem de fora do armazenamento (chave conferida no servidor)."""
    pid, u = _aprovada(cli)
    arm = _arm()
    arm.gravar_bytes("entrada/p_outro/segredo.mov", b"X" * 10)
    edl = _edl(pid)
    edl["fontes"]["C01"]["chave"] = "entrada/p_outro/segredo.mov"
    edl["fontes"]["C02"]["chave"] = "/etc/passwd"
    edl["trilha"]["chave"] = f"saidas/{pid}/v3/stems/reais.flac"
    arm.gravar_json(f"saidas/{pid}/v3/edl.json", edl)
    m = cli.get(u).json()
    fora = [x for x in m["midias"] if x["tipo"] in ("gravacao", "trilha")]
    assert len(fora) == 3 and all(not x["incluido"] and x["url"] is None and "fora deste projeto" in x["motivo"] for x in fora)
    for x in fora:
        assert cli.get(f"{u}/midia/{x['id']}").status_code == 403
    z = zipfile.ZipFile(io.BytesIO(cli.get(u + "/pacote.zip?midia=tudo").content))
    nomes = z.namelist()
    assert not any(n.endswith(("segredo.mov", "passwd", "reais.flac")) for n in nomes)


def test_pacote_zip_abre_com_os_mesmos_caminhos_do_fcpxml(cli):
    _pid, u = _aprovada(cli)
    m = cli.get(u).json()
    so = cli.get(m["pacote"]["url"])
    assert so.status_code == 200 and so.headers["content-type"] == "application/zip"
    assert so.headers["content-disposition"] == 'attachment; filename="Super Kal - Reel 15-12 - projeto editavel.zip"'
    z = zipfile.ZipFile(io.BytesIO(so.content))
    raiz = "Super Kal - Reel 15-12/"
    assert z.testzip() is None and sorted(z.namelist()) == sorted(raiz + n for n in (
        "Super Kal - Reel 15-12.fcpxml", "Super Kal - Reel 15-12 - premiere.xml", "Super Kal - Reel 15-12 - legenda.srt", "LEIA - projeto editavel.txt"))
    assert m["pacote"]["com_midia"]["disponivel"] is True
    tudo = cli.get(m["pacote"]["com_midia"]["url"])
    z = zipfile.ZipFile(io.BytesIO(tudo.content))
    assert z.testzip() is None
    fcp = ET.fromstring(z.read(raiz + "Super Kal - Reel 15-12.fcpxml"))
    incluidas = {x["no_pacote"] for x in m["midias"] if x["incluido"]}
    for src in (x.get("src") for x in fcp.iter("media-rep")):
        assert (raiz + src in z.namelist()) == (src in incluidas)       # todo caminho do XML que vem no pacote existe NA pasta certa
    assert z.read(raiz + "Midia/a001.mov") == b"A" * 3000 and z.read(raiz + "Midia/sfx/meu_plim.wav") == b"P" * 90
    assert z.read(raiz + "Stems/sfx.flac") == b"S" * 40 and not any("reais" in n for n in z.namelist())
    assert not any(n.startswith("/") or ".." in n for n in z.namelist())


def test_pacote_com_midia_respeita_o_teto(cli, monkeypatch):
    _pid, u = _aprovada(cli)
    monkeypatch.setenv("EDITOR_EDITAVEL_PACOTE_MAX_GB", "0.000001")       # ~1 KiB
    m = cli.get(u).json()
    assert m["pacote"]["com_midia"]["disponivel"] is False and "baixe pela lista" in m["pacote"]["com_midia"]["motivo"]
    assert cli.get(u + "/pacote.zip?midia=tudo").status_code == 413
    assert cli.get(u + "/pacote.zip").status_code == 200                # o projeto sozinho sempre sai


def test_projeto_editavel_guardado_de_versao_nao_entregue_nao_baixa(cli):
    """O comando da engenharia guarda o projeto em saidas/<p>/<v>/projeto_editavel/: a rota de arquivos só o serve de versão
    entregue (antes servia de qualquer versão, inclusive tentativa interna)."""
    pid = _projeto(cli, versoes=[("v1", "entregue"), ("v2", "tentativa_reprovada")])
    arm = _arm()
    for v in ("v1", "v2"):
        arm.gravar_bytes(f"saidas/{pid}/{v}/projeto_editavel/filme.fcpxml", b"<fcpxml/>")
        arm.gravar_json(f"saidas/{pid}/{v}/qa.json", _qa())                # fecho da onda 8: a trava confere a conferência
    assert cli.get(f"/v1/arquivos/saidas/{pid}/v1/projeto_editavel/filme.fcpxml").status_code == 200
    assert cli.get(f"/v1/arquivos/saidas/{pid}/v2/projeto_editavel/filme.fcpxml").status_code == 403
    assert cli.head(f"/v1/arquivos/saidas/{pid}/v2/projeto_editavel/filme.fcpxml").status_code == 403


# ================================================================== (c) painel das ferramentas
def test_painel_das_ferramentas_diz_o_que_vai_em_cada_funcao_e_o_gasto_do_mes(cli):
    from motor import ferramentas_registro as R
    from motor.api import ferramentas as AF
    AF._PAINEL.clear()
    pid = _projeto(cli, nome="Super Kal", versoes=[("v1", "entregue"), ("v2", "montada")], dados={"internas": ["v2"]})
    cfg = _cfg()
    assert R.registrar_uso(cfg, "faster_whisper", projeto=pid, versao="v1", detalhe="12.0 s")
    assert R.registrar_uso(cfg, {"funcao": "upscale", "id": "topaz_fal", "tipo": "api", "porque": "a V2 pediu 4K", "ferramenta": {"id": "topaz_fal", "tipo": "api"}},
                           projeto=pid, versao="v2", custo_usd=0.12)
    r = cli.get("/v1/ferramentas")
    assert r.status_code == 200
    d = r.json()
    assert validar.erros("ferramentas", d) == []
    assert [f["funcao"] for f in d["funcoes"]] == R.funcoes()             # uma linha por função do registro
    tr = next(f for f in d["funcoes"] if f["funcao"] == "transcricao")
    assert tr["vai"] and tr["vai_nome"] and tr["porque"] and tr["tipo"] == "local" and tr["usos_mes"] == 1
    assert tr["ultimo_uso"]["versao"] == "v1" and tr["ultimo_uso"]["projeto_nome"] == "Super Kal"
    up = next(f for f in d["funcoes"] if f["funcao"] == "upscale")
    assert up["gasto_mes_usd"] == 0.12
    # uso de tentativa interna: sem número de versão para a tela (nem no texto); a engenharia lê em versao_tecnica
    assert up["ultimo_uso"]["versao"] is None and up["ultimo_uso"]["versao_tecnica"] == "v2" and "V2" not in up["ultimo_uso"]["porque"]
    assert d["gasto_mes"]["total_usd"] == 0.12 and d["gasto_mes"]["usos"] == 2
    assert d["gasto_mes"]["por_ferramenta"][0] == {"id": "topaz_fal", "nome": d["gasto_mes"]["por_ferramenta"][0]["nome"], "funcao": "upscale", "usos": 1, "custo_usd": 0.12}
    assert d["teto"]["pagas_ligadas"] is False                           # padrão do motor: nada pago roda sozinho
    _sem_segredo(r.text)
    assert cli.get("/v1/ferramentas?mes=2020-01").json()["gasto_mes"]["usos"] == 0
    assert cli.get("/v1/ferramentas?mes=dezembro").status_code == 422


def test_painel_nao_vaza_caminho_do_servidor_e_nao_cai_com_registro_quebrado(cli, monkeypatch):
    from motor.api import ferramentas as AF
    AF._PAINEL.clear()
    monkeypatch.setattr(AF, "linhas_do_fluxo", lambda cfg=None, **k: [{"funcao": "grafismo", "nome": "Grafismo", "vai": "kit_remotion", "fila": False,
                                                             "porque": "kit: a melhor que roda agora; fora da vez: HyperFrames: falta /opt/hyperframes/node_modules/.bin/hyperframes",
                                                             "avisos": ["pulada: HyperFrames: falta /opt/hyperframes/node_modules/.bin/hyperframes"]}])
    d = cli.get("/v1/ferramentas").json()
    f = d["funcoes"][0]
    assert "/opt/" not in json.dumps(d) and f["porque"].endswith("falta hyperframes") and f["avisos"] == ["pulada: HyperFrames: falta hyperframes"]
    AF._PAINEL.clear()

    def quebrado(cfg=None, **k):
        raise ValueError("registro ilegível")
    monkeypatch.setattr(AF, "linhas_do_fluxo", quebrado)
    r = cli.get("/v1/ferramentas")
    assert r.status_code == 200 and r.json()["funcoes"] == [] and "não respondeu" in r.json()["erro"]
    AF._PAINEL.clear()


# ================================================================== (c) fila de geração
def _pedido(arm, pid_hex: str, **campos) -> str:
    """Um pedido como a fila grava (um JSON por pedido em fila_geracao/<id>.json)."""
    ident = "g_" + pid_hex
    p = {"id": ident, "estado": "aberto", "criado_em": "2026-12-16T10:00:00Z", "prazo": "2099-01-01T00:00:00Z", "funcao": "broll",
         "ferramenta": "higgsfield_app", "ferramenta_nome": "Higgsfield (conector)", "plataforma": "Higgsfield", "tipo": "conector",
         "projeto": None, "versao": None, "prompt": "sacola cheia na esteira", "formato": {"w": 1080, "h": 1920}, "onde_entra": {"bloco": "B2"},
         "seguiu_com": "sem o plano", "porque": "Higgsfield faria melhor", "custo_estimado_usd": 0.28, "teto_usd": 0.5, "dentro_do_teto": True,
         "preco_a_conferir": False, **campos}
    arm.gravar(f"fila_geracao/{ident}.json", io.BytesIO(json.dumps(p).encode()))
    return ident


def test_fila_de_geracao_mostra_estado_custo_e_teto(cli):
    pid = _projeto(cli, nome="Super Kal", versoes=[("v1", "entregue"), ("v2", "montada")], dados={"internas": ["v2"]})
    arm = _arm()
    a = _pedido(arm, "0" * 11 + "1", projeto=pid, versao="v1", prazo="2020-01-01T00:00:00Z")
    b = _pedido(arm, "0" * 11 + "2", projeto=pid, versao=None, versao_tecnica="v2", porque="a V2 ficou sem imagem no B2",
                custo_estimado_usd=None, dentro_do_teto=None, preco_a_conferir=True)
    c = _pedido(arm, "0" * 11 + "3", projeto=pid, versao="v2", custo_estimado_usd=0.9, dentro_do_teto=False)   # pedido antigo, versão interna
    d = _pedido(arm, "0" * 11 + "4", projeto="p_outro", estado="concluido", concluido_em="2026-12-16T11:00:00Z", custo_usd=0.3,
                arquivo="acervo_gerado/p_outro/g_000000000004/plano.mp4", acervo_id=None)
    _pedido(arm, "0" * 11 + "5", estado="cancelado", cancelado_em="2026-12-16T12:00:00Z", motivo="trocado")
    r = cli.get("/v1/geracao/fila")
    assert r.status_code == 200
    f = r.json()
    assert validar.erros("fila-geracao", f) == []
    assert f["estado"] == "aberto" and [p["id"] for p in f["pedidos"]] == [a, b, c] and f["total"] == 3     # o que vence primeiro em cima
    assert f["contagem"] == {"aberto": 3, "concluido": 1, "cancelado": 1}
    assert f["custo"] == {"estimado_abertos_usd": 1.18, "gasto_concluidos_usd": 0.3, "preco_a_conferir": 1, "fora_do_teto": 1}
    assert f["teto"]["por_versao_usd"] == 0.5 and f["teto"]["pagas_ligadas"] is False
    pa, pb, pc = f["pedidos"]
    assert pa["versao"] == "v1" and pa["projeto_nome"] == "Super Kal" and pa["vencido"] is True and "versao_tecnica" not in pa
    # tentativa interna: a tela não recebe o número (nem no campo, nem na frase)
    assert pb["versao"] is None and pb["versao_tecnica"] == "v2" and "V2" not in pb["porque"] and pb["custo_estimado_usd"] is None
    assert pc["versao"] is None and pc["versao_tecnica"] == "v2" and pc["dentro_do_teto"] is False
    _sem_segredo(r.text)
    feitos = cli.get("/v1/geracao/fila?estado=concluido").json()["pedidos"]
    assert [p["id"] for p in feitos] == [d] and feitos[0]["tem_arquivo"] is True and "arquivo" not in feitos[0]
    assert "acervo_gerado" not in json.dumps(feitos)                   # onde o arquivo mora no servidor nunca sai
    assert feitos[0]["projeto"] is None and feitos[0]["projeto_nome"] is None       # projeto que não existe mais: sem código solto
    assert len(cli.get("/v1/geracao/fila?estado=todos").json()["pedidos"]) == 5
    assert len(cli.get("/v1/geracao/fila?estado=todos&limite=2").json()["pedidos"]) == 2
    assert len(cli.get("/v1/geracao/fila?estado=todos&limite=99999").json()["pedidos"]) == 5      # limite preso em 200, sem erro
    do_p = cli.get(f"/v1/projetos/{pid}/geracao").json()
    assert do_p["projeto"] == pid and [p["id"] for p in do_p["pedidos"]] == [a, b, c] and do_p["contagem"]["concluido"] == 0
    assert cli.get(f"/v1/geracao/fila?projeto={pid}").json()["total"] == 3
    assert cli.get("/v1/geracao/fila?estado=feito").status_code == 422
    assert cli.get("/v1/geracao/fila?projeto=../x").status_code == 422
    assert cli.get("/v1/projetos/p_naoexiste/geracao").status_code == 404


def test_fila_vazia_e_fila_ilegivel_nao_derrubam_a_tela(cli, monkeypatch):
    f = cli.get("/v1/geracao/fila").json()
    assert f["pedidos"] == [] and f["contagem"] == {"aberto": 0, "concluido": 0, "cancelado": 0} and validar.erros("fila-geracao", f) == []
    from motor.ferramentas import fila_geracao as FG

    def quebrada(arm, **k):
        raise OSError("disco")
    monkeypatch.setattr(FG, "listar", quebrada)
    r = cli.get("/v1/geracao/fila")
    assert r.status_code == 200 and r.json()["pedidos"] == [] and "não respondeu" in r.json()["erro"]


# ================================================================== (c) acervo por família
FICHAS = {
    "lut": [{"id": "quente-suave", "titulo": "Quente suave", "etiquetas": ["pele"], "familia": "cinema-quente", "forca": "suave",
             "usos": ["institucional", "evento"], "clima": "cinematografico", "pele": True, "intensidade": 1.0},
            {"id": "quente-forte", "titulo": "Quente forte", "etiquetas": [], "familia": "cinema-quente", "forca": "forte",
             "usos": ["evento"], "clima": "cinematografico", "pele": True, "intensidade": 0.8},
            {"id": "cinema-quente", "titulo": "Cinema quente", "etiquetas": [], "familia": "cinema-quente", "forca": "media",
             "usos": ["bastidor"], "clima": None, "pele": False, "intensidade": 0.9},
            {"id": "pb-contrastado", "titulo": "PB", "etiquetas": [], "familia": "pb", "forca": "forte", "usos": [], "clima": None,
             "pele": None, "intensidade": None}],
    "textura": [{"id": "grao-fino", "titulo": "Grão fino", "etiquetas": ["grao"], "categoria": "grao", "mistura": "overlay", "midia": "imagem"},
                {"id": "grao-fino-loop", "titulo": "Grão fino (vídeo)", "etiquetas": [], "categoria": "grao", "mistura": "overlay", "midia": "video"}],
    "legenda": [{"id": "adesivo-oferta", "titulo": "Adesivo oferta", "etiquetas": [], "modelo": "legenda_adesivo", "personalidade": "adesivo",
                 "clima": "varejo", "fundo": "qualquer", "contraste": 7.2, "props": {"tamanho": 128}, "no_filme": True, "provado": True}],
    "trilha": [{"id": "arrancada", "titulo": "Arrancada", "etiquetas": [], "clima": "varejo", "bpm": 138.0, "energia": 4},
               {"id": "feira", "titulo": "Feira", "etiquetas": [], "clima": "varejo", "bpm": 110.0, "energia": 3}],
}


def test_acervo_vem_por_familia_com_a_ficha_que_decide_a_escolha(cli, monkeypatch):
    from motor import biblioteca as BIB
    from motor.api import acervo as AC
    monkeypatch.setattr(AC, "_fichas", lambda cfg, arm, tipo: copy.deepcopy(FICHAS[tipo]))
    crus = {"lut": [{"id": i["id"], "chave": f"biblioteca/luts/{i['id']}.cube", "sha256_origem": "abc", "descricao": "calor leve"} for i in FICHAS["lut"]]
            + [{"id": "sem-licenca"}],
            "trilha": [{"id": "arrancada", "chave": "biblioteca/trilhas/arrancada.wav", "dur": 61.5}]}
    monkeypatch.setattr(BIB, "ler", lambda cfg, tipo: crus.get(tipo, []))
    r = cli.get("/v1/acervo")
    assert r.status_code == 200
    d = r.json()
    assert validar.erros("acervo", d) == []
    assert d["totais"] == {"lut": 4, "textura": 2, "legenda": 1, "trilha": 2}
    lut = next(t for t in d["tipos"] if t["tipo"] == "lut")
    assert lut["agrupa_por"] == "familia" and lut["fora_de_uso"] == 1 and [f["id"] for f in lut["familias"]] == ["cinema-quente", "pb"]
    cq = lut["familias"][0]
    assert cq["total"] == 3 and cq["resumo"]["forcas"] == {"suave": 1, "media": 1, "forte": 1}
    assert cq["resumo"]["usos"] == ["bastidor", "evento", "institucional"]
    assert cq["resumo"]["prova_de_pele"] == {"passou": 2, "reprovou": 1, "sem_prova": 0}
    assert [i["id"] for i in cq["itens"]] == ["quente-suave", "cinema-quente", "quente-forte"]      # suave, média, forte
    assert cq["itens"][0]["descricao"] == "calor leve" and cq["itens"][0]["pele"] is True
    assert "chave" not in json.dumps(d) and "sha256" not in json.dumps(d) and ".cube" not in json.dumps(d)
    leg = next(t for t in d["tipos"] if t["tipo"] == "legenda")["familias"][0]
    assert leg["id"] == "adesivo" and leg["resumo"] == {"climas": ["varejo"], "contraste_medido": 1, "entram_no_filme": 1}
    assert "props" not in leg["itens"][0]                                 # lista fechada de campos
    tri = next(t for t in d["tipos"] if t["tipo"] == "trilha")["familias"][0]
    assert tri["resumo"] == {"bpm_min": 110.0, "bpm_max": 138.0} and tri["itens"][0]["dur"] == 61.5
    so = cli.get("/v1/acervo?tipo=lut&familia=pb&itens=0").json()
    assert [t["tipo"] for t in so["tipos"]] == ["lut"] and so["tipos"][0]["total"] == 4
    fam = so["tipos"][0]["familias"]
    assert len(fam) == 1 and fam[0]["id"] == "pb" and fam[0]["total"] == 1 and "itens" not in fam[0]      # só a contagem
    assert fam[0]["nome"] in ("preto e branco", "pb")                    # o nome de tela vem do pacote do acervo, quando ele sabe
    assert len(cli.get("/v1/acervo?tipo=lut&limite=1").json()["tipos"][0]["familias"][0]["itens"]) == 1
    assert cli.get("/v1/acervo?tipo=broll").status_code == 422 and cli.get("/v1/acervo?familia=..%2Fx").status_code == 422


def test_acervo_vazio_ficha_quebrada_e_biblioteca_antiga_respondem(cli, monkeypatch):
    from motor import biblioteca as BIB
    from motor.api import acervo as AC
    fichas_de_verdade = AC._fichas
    d = cli.get("/v1/acervo").json()                                    # acervo vazio de verdade (sem monkeypatch)
    assert d["totais"] == {"lut": 0, "textura": 0, "legenda": 0, "trilha": 0} and validar.erros("acervo", d) == []

    def quebra(cfg, arm, tipo):
        if tipo == "textura":
            raise KeyError("ficha quebrada")
        return copy.deepcopy(FICHAS[tipo])
    monkeypatch.setattr(AC, "_fichas", quebra)
    monkeypatch.setattr(BIB, "ler", lambda cfg, tipo: [])
    r = cli.get("/v1/acervo")
    tex = next(t for t in r.json()["tipos"] if t["tipo"] == "textura")
    assert r.status_code == 200 and tex["familias"] == [] and "não pôde ser lido" in tex["erro"] and r.json()["totais"]["lut"] == 4
    # biblioteca de antes da navegação por família: agrupa pelo campo mais próximo, sem 500
    monkeypatch.setattr(AC, "_fichas", fichas_de_verdade)
    monkeypatch.delattr(BIB, "acervo_navegavel", raising=False)
    monkeypatch.setattr(BIB, "catalogo_por_tipo", lambda cfg, arm=None, tipos=None: {tipos[0]: [
        {"id": "a", "titulo": "A", "etiquetas": [], "clima": "varejo", "categoria": "grao", "modelo": "legenda_adesivo"}]})
    monkeypatch.setattr(BIB, "ler", lambda cfg, tipo: [])
    ant = cli.get("/v1/acervo").json()
    assert {t["tipo"]: t["familias"][0]["id"] for t in ant["tipos"]} == {"lut": "varejo", "textura": "grao", "legenda": "legenda_adesivo", "trilha": "varejo"}


# ================================================================== (d) permissão
ROTAS_NOVAS = ("/v1/ferramentas", "/v1/geracao/fila", "/v1/acervo", "/v1/projetos/{pid}/geracao", "/v1/projetos/{pid}/versoes/v3/editavel",
               "/v1/projetos/{pid}/versoes/v3/editavel/fcpxml", "/v1/projetos/{pid}/versoes/v3/editavel/premiere",
               "/v1/projetos/{pid}/versoes/v3/editavel/legenda", "/v1/projetos/{pid}/versoes/v3/editavel/leia",
               "/v1/projetos/{pid}/versoes/v3/editavel/midia/m1", "/v1/projetos/{pid}/versoes/v3/editavel/pacote.zip")


def test_rotas_novas_so_respondem_com_o_token_do_motor(cli):
    pid, _u = _aprovada(cli)
    sem = TestClient(cli.app)                                           # o mesmo motor, sem o cabeçalho
    for rota in ROTAS_NOVAS:
        url = rota.format(pid=pid)
        assert cli.get(url).status_code == 200, url                     # com o token, responde
        assert sem.get(url).status_code == 401, url
        assert sem.get(url, headers={"Authorization": "Bearer errado"}).status_code == 401, url
        assert sem.get(url, headers={"Authorization": TOKEN}).status_code == 401, url          # sem "Bearer": não passa
    assert sem.head(f"/v1/projetos/{pid}/versoes/v3/editavel/midia/m1").status_code == 401
    registradas = {r.path for r in cli.app.routes}
    for rota in ROTAS_NOVAS:                                            # nenhuma rota nova ficou de fora desta lista
        assert rota.replace("v3", "{v}").replace("m1", "{mid}") in registradas, rota
    novas = {p for p in registradas if "/editavel" in p or p in ("/v1/ferramentas", "/v1/geracao/fila", "/v1/acervo", "/v1/projetos/{pid}/geracao")}
    assert novas == {r.replace("v3", "{v}").replace("m1", "{mid}") for r in ROTAS_NOVAS}
