"""Fecho da frente de ROTAS da onda 8 (16/12): os 8 achados do revisor que não chegaram a quem fechou a onda.

Regra do dono que manda aqui: "nenhuma versão com defeito pode aparecer, tocar, ser baixada ou entregue; tentativa interna é
invisível".

1. (alta) o XML do Premiere descrevia cada <file> no primeiro clipe NO TEMPO, mas o XML é escrito faixa por faixa: em 7 dos 9
   EDLs reais do Super Kal a referência vinha antes da descrição e TODA rota de download respondia 409. Prova com os 9 EDLs da
   onda 7 + v12, v22 e v23 (só leitura, em /tmp/claude-0; o teste pula o que não está na máquina);
2. /v1/arquivos não serve nada de saidas/<p>/<v>/ de tentativa interna (quadros do qa/, qa.json, edl.json, folha, portão);
3. projeto_editavel/* em /v1/arquivos usa a MESMA trava da rota /editavel (entregue, não interna, qa.json aprovado);
4. duas fontes com a mesma chave são uma mídia só (lista, FCPXML, Premiere e zip);
5. trilha do pacote só de biblioteca/trilhas/ com ficha e licença válida;
6. GET /projetos/{pid}: `laco` e `tentativas` saem de `dados` (ficam em tentativas_tecnicas) e todo texto de precisa_de_voce
   sai sem número de tentativa interna;
7. o painel das ferramentas mostra o que o fluxo escolheria (pagas, saldo guardado, teto), sem rede;
8. qa.json malformado responde 403 (não 500) e a frase de recusa separa tentativa interna de versão não aprovada.
"""
import io
import json
import pathlib
import re
import xml.etree.ElementTree as ET
import zipfile

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402
from test_onda8_api import TOKEN, _aprovada, _arm, _cfg, _edl, _ficha_trilha, _projeto, _qa  # noqa: E402


@pytest.fixture()
def cli(dados, monkeypatch):
    monkeypatch.setenv("MOTOR_TOKEN", TOKEN)
    monkeypatch.delenv("EDITOR_EDITAVEL_PACOTE_MAX_GB", raising=False)
    from motor.api.app import criar
    c = TestClient(criar())
    c.headers.update({"Authorization": f"Bearer {TOKEN}"})
    return c

ONDA7 = pathlib.Path("/tmp/claude-0/onda7")
SK = pathlib.Path("/tmp/claude-0/sk")
REAIS = [ONDA7 / f"edl_v{i}.json" for i in range(1, 10)] + [SK / v / "edl.json" for v in ("v12", "v22", "v23")]
IDS_REAIS = [f"v{i}" for i in range(1, 10)] + ["v12", "v22", "v23"]


def _edl_real(arq: pathlib.Path) -> dict:
    if not arq.is_file():
        pytest.skip(f"o EDL real {arq} não está nesta máquina")
    return json.loads(arq.read_text(encoding="utf-8"))


def _files_em_ordem(xm: str) -> list[ET.Element]:
    return list(ET.fromstring(xm.encode("utf-8")).iter("file"))


# ================================================================== 1. EDLs reais: Premiere e FCPXML válidos
@pytest.mark.parametrize("arq", REAIS, ids=IDS_REAIS)
def test_edl_real_gera_fcpxml_e_premiere_validos(arq, tmp_path):
    from motor import exportar_editavel as X
    edl = _edl_real(arq)
    r = X.exportar(edl, tmp_path, nome="Super Kal - Reel", raiz_midia=X.PASTA_MIDIA)
    assert r["problemas"] == [], r["problemas"][:4]
    nomes = {m["no_pacote"] for m in r["midias"]}
    # FCPXML: tempos racionais e caminhos relativos ao pacote, todos na lista
    fcp = pathlib.Path(r["arquivos"]["fcpxml"]).read_text(encoding="utf-8")
    raiz = ET.fromstring(fcp.encode())
    tempos = [el.get(a) for el in raiz.iter() for a in ("offset", "start", "duration", "frameDuration", "tcStart") if el.get(a)]
    assert tempos and all(re.fullmatch(r"\d+(/\d+)?s", t) for t in tempos)
    srcs = [m.get("src") for m in raiz.iter("media-rep")]
    assert len(srcs) == len(set(srcs)) and set(srcs) <= nomes and all(X.problema_caminho(s) is None for s in srcs)
    # Premiere: cada <file> descrito UMA vez, na primeira aparição na ordem do documento, e só referenciado depois
    xm = pathlib.Path(r["arquivos"]["premiere"]).read_text(encoding="utf-8")
    vistos: set = set()
    for f in _files_em_ordem(xm):
        fid = f.get("id")
        if fid not in vistos:
            vistos.add(fid)
            pu = f.findtext("pathurl")
            assert pu and X.problema_caminho(pu) is None and pu in nomes, (fid, pu)
        else:
            assert len(f) == 0, f"{fid} descrito de novo"
    assert sum(1 for f in _files_em_ordem(xm) if f.find("pathurl") is not None) == len(vistos)
    assert X.validar_xmeml(xm, relativo=True, arquivos=nomes) == []


def test_validador_do_premiere_acusa_referencia_antes_da_descricao_e_descricao_repetida():
    """O defeito exato dos EDLs v1 a v7: o validador continua pegando, para o gerador nunca mais deixar passar."""
    from motor import exportar_editavel as X
    xm = X.gerar_xmeml(_edl("p_demo"), nome="x", raiz_midia="Midia")
    assert X.validar_xmeml(xm, relativo=True) == []
    raiz = ET.fromstring(xm.encode())
    trilhas = raiz.findall("./sequence/media/video/track")
    primeiro = trilhas[0].find("clipitem/file")
    v = raiz.find("./sequence/media/video")
    tr = ET.Element("track")
    ci = ET.SubElement(tr, "clipitem", id="clipitem-99")
    for k, val in (("start", "0"), ("end", "1"), ("in", "0"), ("out", "1")):
        ET.SubElement(ci, k).text = val
    ci.append(ET.Element("file", id=primeiro.get("id")))
    v.insert(list(v).index(trilhas[0]), tr)                       # referência ANTES da faixa que descreve o arquivo
    assert any("usado antes de ser descrito" in p for p in X.validar_xmeml(ET.tostring(raiz, encoding="unicode")))
    raiz = ET.fromstring(xm.encode())
    f = next(x for x in raiz.iter("file") if x.find("pathurl") is not None)
    outro = next(x for x in raiz.iter("file") if x.get("id") == f.get("id") and x is not f)
    for filho in list(f):
        outro.append(ET.fromstring(ET.tostring(filho)))           # a mesma descrição duas vezes
    assert any("mais de uma vez" in p for p in X.validar_xmeml(ET.tostring(raiz, encoding="unicode")))
    absoluto = X.gerar_xmeml(_edl("p_demo"), nome="x")            # caminho absoluto: o validador do pacote recusa
    assert X.validar_xmeml(absoluto, relativo=False) == []
    assert any("não é relativa ao pacote" in p for p in X.validar_xmeml(absoluto, relativo=True))
    assert any("lista do pacote" in p for p in X.validar_xmeml(xm, relativo=True, arquivos={"Midia/a001.mov"}))


@pytest.mark.parametrize("arq", REAIS, ids=IDS_REAIS)
def test_rota_editavel_entrega_os_downloads_dos_edls_reais(cli, arq):
    """Antes: 409 em fcpxml, premiere, legenda, leia e pacote.zip para v1 a v7. Agora toda rota de download responde 200."""
    edl = _edl_real(arq)
    _pid, u = _aprovada(cli, edl=edl)
    m = cli.get(u)
    assert m.status_code == 200 and m.json()["pronto"] is True and m.json()["problemas"] == []
    for rota in ("/fcpxml", "/fcpxml?fcpxml=1.9", "/premiere", "/leia", "/pacote.zip"):
        r = cli.get(u + rota)
        assert r.status_code == 200, (rota, r.status_code, r.text[:300])
    leg = cli.get(u + "/legenda")
    assert leg.status_code == (200 if (edl.get("legendas") or {}).get("palavras") else 404)
    z = zipfile.ZipFile(io.BytesIO(cli.get(u + "/pacote.zip").content))
    assert z.testzip() is None and len(z.namelist()) == len(set(z.namelist()))


# ================================================================== 2. evidências de tentativa interna
def _evidencias(arm, pid: str, v: str) -> list[str]:
    chaves = [f"saidas/{pid}/{v}/{n}" for n in ("qa/q001.jpg", "qa.json", "edl.json", "folha.jpg", "portao.json", "juri_cego.json")]
    for ch in chaves:
        arm.gravar_bytes(ch, b"{}" if ch.endswith(".json") else b"\xff\xd8JPG")
    return chaves


def test_arquivos_de_tentativa_interna_nao_saem_por_endereco_direto(cli):
    from motor.api import versoes as V
    pid = _projeto(cli, versoes=[("v1", "entregue"), ("v2", "reprovada_qa"), ("v3", "montada"), ("v4", "tentativa_reprovada"),
                                 ("v5", "reprovada_qa")],
                   dados={"internas": ["v3", "v5"]})
    arm = _arm()
    ev = {v: _evidencias(arm, pid, v) for v in ("v1", "v2", "v3", "v4", "v5")}
    for v in ("v3", "v4", "v5"):                                  # interna pela lista, pelo estado, e reprovada_qa que é interna
        for ch in ev[v]:
            r = cli.get(f"/v1/arquivos/{ch}")
            assert r.status_code == 403 and r.json()["detail"] == V.NAO_MOSTRA, (v, ch, r.status_code)
            assert cli.head(f"/v1/arquivos/{ch}").status_code == 403
    # versão visível (entregue e reprovada_qa antiga, de antes da onda 7) continua servindo as evidências
    for v in ("v1", "v2"):
        for ch in ev[v]:
            assert cli.get(f"/v1/arquivos/{ch}").status_code == 200, (v, ch)
            assert cli.head(f"/v1/arquivos/{ch}").status_code == 200
    # o vídeo da reprovada antiga continua sem sair (regra de antes, intacta)
    arm.gravar_bytes(f"saidas/{pid}/v2/final.mp4", b"MP4")
    arm.gravar_bytes(f"saidas/{pid}/v1/final.mp4", b"MP4")
    assert cli.get(f"/v1/arquivos/saidas/{pid}/v2/final.mp4").status_code == 403
    assert cli.get(f"/v1/arquivos/saidas/{pid}/v1/final.mp4").status_code == 200


# ================================================================== 3. projeto_editavel/* com a mesma trava
def test_projeto_editavel_em_arquivos_usa_a_mesma_trava_da_rota_editavel(cli, monkeypatch):
    from motor.api import editavel as E
    from motor.api import versoes as V
    pid = _projeto(cli, versoes=[("v1", "entregue"), ("v2", "entregue"), ("v3", "entregue"), ("v4", "entregue")],
                   dados={"internas": ["v2"]})
    arm = _arm()
    qas = {"v1": _qa(), "v2": _qa(), "v3": _qa(aprovado=False), "v4": [{"aprovado": True}]}
    for v, qa in qas.items():
        arm.gravar_bytes(f"saidas/{pid}/{v}/projeto_editavel/filme.fcpxml", b"<fcpxml/>")
        arm.gravar_json(f"saidas/{pid}/{v}/qa.json", qa)
    url = f"/v1/arquivos/saidas/{pid}/{{v}}/projeto_editavel/filme.fcpxml"
    assert cli.get(url.format(v="v1")).status_code == 200
    r = cli.get(url.format(v="v2"))                                # entregue mas interna
    assert r.status_code == 403 and r.json()["detail"] == V.NAO_MOSTRA
    for v in ("v3", "v4"):                                         # conferência reprovada; qa.json malformado (lista)
        r = cli.get(url.format(v=v))
        assert r.status_code == 403 and r.json()["detail"] == E.NAO_APROVADA, v
        assert cli.head(url.format(v=v)).status_code == 403
    arm.apagar(f"saidas/{pid}/v1/qa.json")                         # entregue sem conferência no disco: na dúvida, não sai
    assert cli.get(url.format(v="v1")).status_code == 403
    # UMA função só: trocar a trava muda as duas rotas
    from fastapi import HTTPException

    def trava_de_teste(con, arm, p, v):
        raise HTTPException(418, "trava única")
    monkeypatch.setattr(E, "trava", trava_de_teste)
    assert cli.get(url.format(v="v1")).status_code == 418
    assert cli.get(f"/v1/projetos/{pid}/versoes/v1/editavel").status_code == 418


# ================================================================== 4. mesma chave, ids diferentes
def test_duas_fontes_com_a_mesma_chave_viram_uma_midia_so(cli, tmp_path):
    from motor import exportar_editavel as X
    pid, u = _aprovada(cli)
    edl = _edl(pid)
    edl["fontes"]["C03"] = {"chave": f"entrada/{pid}/a001.mov", "offset": 0.0}      # o mesmo arquivo da C01, outro id
    edl["planos"].append({"id": "P3", "t0": 7.0, "t1": 8.0, "fonte": "C03", "s0": 2.0})
    edl["planos"][1]["t1"] = 7.0
    mids = X.midias(edl)
    assert [m["no_pacote"] for m in mids].count("Midia/a001.mov") == 1
    assert len({m["no_pacote"] for m in mids}) == len(mids)
    r = X.exportar(edl, tmp_path, nome="x", raiz_midia=X.PASTA_MIDIA)
    assert r["problemas"] == []
    fcp = ET.parse(r["arquivos"]["fcpxml"]).getroot()
    assert [m.get("src") for m in fcp.iter("media-rep")].count("Midia/a001.mov") == 1
    xm = pathlib.Path(r["arquivos"]["premiere"]).read_text(encoding="utf-8")
    assert xm.count("<pathurl>Midia/a001.mov</pathurl>") == 1
    _arm().gravar_json(f"saidas/{pid}/v3/edl.json", edl)
    m = cli.get(u).json()
    assert [x["no_pacote"] for x in m["midias"]].count("Midia/a001.mov") == 1
    z = zipfile.ZipFile(io.BytesIO(cli.get(u + "/pacote.zip?midia=tudo").content))
    assert z.testzip() is None and len(z.namelist()) == len(set(z.namelist()))
    assert sum(1 for n in z.namelist() if n.endswith("/Midia/a001.mov")) == 1


# ================================================================== 5. trilha só da biblioteca de trilhas, com ficha
@pytest.mark.parametrize("caso", ["sem_ficha", "licenca_invalida", "outro_tipo_sfx", "lut", "stem", "com_ficha"])
def test_trilha_so_de_biblioteca_trilhas_com_ficha_conhecida(cli, caso):
    pid, u = _aprovada(cli)
    arm = _arm()
    chave = {"sem_ficha": "biblioteca/trilhas/sem_ficha.wav", "licenca_invalida": "biblioteca/trilhas/duvidosa.wav",
             "outro_tipo_sfx": "biblioteca/sfx/meu_plim.wav", "lut": "biblioteca/luts/quente.cube",
             "stem": "biblioteca/trilhas/../sfx/meu_plim.wav", "com_ficha": "biblioteca/trilhas/arrancada.wav"}[caso]
    if caso in ("sem_ficha", "licenca_invalida", "lut"):
        arm.gravar_bytes(chave, b"X" * 50)
    if caso == "licenca_invalida":
        _ficha_trilha("duvidosa", licenca={"tipo": "propria", "fonte": "", "uso_comercial": False})
    edl = _edl(pid)
    edl["trilha"]["chave"] = chave
    arm.gravar_json(f"saidas/{pid}/v3/edl.json", edl)
    m = cli.get(u).json()
    tr = next(x for x in m["midias"] if x["tipo"] == "trilha")
    if caso == "com_ficha":
        assert tr["incluido"] and cli.get(tr["url"]).status_code == 200
    else:
        assert not tr["incluido"] and tr["url"] is None and "fora deste projeto" in tr["motivo"], caso
        assert cli.get(f"{u}/midia/{tr['id']}").status_code == 403
        z = zipfile.ZipFile(io.BytesIO(cli.get(u + "/pacote.zip?midia=tudo").content))
        assert not any(n.endswith(pathlib.PurePosixPath(chave).name) and "/Midia/" in n and "sfx/" not in n for n in z.namelist())


# ================================================================== 6. GET /projetos/{pid}: nada técnico em texto para o dono
def test_projeto_tira_laco_e_tentativas_de_dados_e_limpa_todo_texto_do_precisa_de_voce(cli):
    pid = _projeto(cli, versoes=[("v1", "entregue"), ("v2", "reprovada_qa")], estado="reprovado_qa",
                   dados={"internas": ["v2"],
                          "laco": {"tentativas": [{"versao": "v2", "falhas": [{"id": "fala_cortada", "t": [25.5]}], "onde": "qa"}],
                                   "repetida": [], "falhas_do_conserto": 0, "falta": "a V2 corta a fala"},
                          "tentativas": [{"versao": "v2", "onde": "qa", "barrou": ["fala_cortada"], "repetiu": []}],
                          "precisa_de_voce": {"frase": "Parei antes de gastar mais (1 tentativa interna): a V2 corta a fala.",
                                              "falta": "a versão v2 corta a fala", "pergunta": "Refaço a V2 com outro corte?",
                                              "detalhe": {"onde": "V2 aos 25 s", "itens": ["v2 corta"]}, "versao_tecnica": "v2",
                                              "barram": ["fala_cortada"]}})
    p = cli.get(f"/v1/projetos/{pid}").json()
    assert "laco" not in p["dados"] and "tentativas" not in p["dados"]
    pv = dict(p["dados"]["precisa_de_voce"])
    assert pv.pop("versao_tecnica") == "v2"                       # estruturado, como nos jobs: a engenharia continua sabendo
    assert not re.search(r"\b[Vv]2\b", json.dumps(pv, ensure_ascii=False)), pv
    assert pv["falta"] and pv["pergunta"] and pv["barram"] == ["fala_cortada"]
    tec = {t["id"]: t for t in p["tentativas_tecnicas"]}
    assert tec["v2"]["barrou"] == ["fala_cortada"] and tec["v2"]["falhas"] == [{"id": "fala_cortada", "t": [25.5]}]
    assert p["dados"]["internas"] == ["v2"]                       # o site antigo ainda filtra por esta lista


# ================================================================== 7. painel = o que o fluxo escolheria
def test_painel_mostra_o_que_o_fluxo_escolheria_sem_rede(cli, monkeypatch):
    from motor import ferramentas_registro as R
    from motor.api import ferramentas as AF

    def sem_rede(*a, **k):
        raise AssertionError("o painel não pode conferir saldo pela rede")
    monkeypatch.setattr(R, "conferir_saldo", sem_rede)
    monkeypatch.setattr(R, "_http_json", sem_rede)
    cfg = _cfg()

    def comparar():
        AF._PAINEL.clear()
        d = cli.get("/v1/ferramentas").json()
        vai = {f["funcao"]: f["vai"] for f in d["funcoes"]}
        for fn in R.funcoes():
            fluxo = R.no_fluxo(cfg, fn, saldo_fn=AF.saldo_em_cache)            # o mesmo ponto do filme, sem projeto
            assert vai[fn] == fluxo.get("id"), (fn, vai[fn], fluxo.get("id"))
        return d
    monkeypatch.delenv("EDITOR_FERRAMENTAS_PAGAS", raising=False)
    comparar()
    # com o "pode" das pagas e o saldo já guardado pelo fluxo, a paga entra no painel como entraria no filme
    monkeypatch.setenv("EDITOR_FERRAMENTAS_PAGAS", "1")
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "chave-de-teste")
    monkeypatch.setitem(R._SALDOS, "vertex", (__import__("time").time(), {"saldo_usd": 5.0}))
    d = comparar()
    mus = next(f for f in d["funcoes"] if f["funcao"] == "musica")
    lyria = R.achar("lyria_3_pro")[1]
    if R.disponivel(lyria, cfg)[0]:
        assert mus["vai"] == "lyria_3_pro" and "saldo não conferido" not in (mus["porque"] or "")
        # teto da versão abaixo do preço: o painel tira a paga da vez, como o fluxo
        monkeypatch.setenv("EDITOR_FERRAMENTAS_TETO_USD", "0.01")
        d = comparar()
        assert next(f for f in d["funcoes"] if f["funcao"] == "musica")["vai"] != "lyria_3_pro"
    # saldo não guardado: nada de rede, a paga só fica fora da vez
    monkeypatch.delitem(R._SALDOS, "vertex")
    monkeypatch.delenv("EDITOR_FERRAMENTAS_TETO_USD", raising=False)
    comparar()
    monkeypatch.setenv("EDITOR_ROTEADOR", "0")
    AF._PAINEL.clear()
    d = cli.get("/v1/ferramentas").json()
    assert all(f["vai"] is None and "roteador desligado" in f["porque"] for f in d["funcoes"])
    AF._PAINEL.clear()


# ================================================================== 8. qa.json malformado e a frase de recusa
@pytest.mark.parametrize("qa", [[{"aprovado": True}], "aprovado", {"aprovado": True, "checagens": "nenhuma"}], ids=["lista", "texto", "checagens_texto"])
def test_qa_malformado_responde_403_e_nao_500(cli, qa):
    from motor.api import editavel as E
    pid, u = _aprovada(cli)
    _arm().gravar_json(f"saidas/{pid}/v3/qa.json", qa)
    for rota in ("", "/fcpxml", "/premiere", "/pacote.zip", "/midia/m1"):
        r = cli.get(u + rota)
        assert r.status_code == 403 and r.json()["detail"] == E.NAO_APROVADA, (rota, r.status_code)


@pytest.mark.parametrize("estado,interna,frase", [("reprovada", False, "aprovada"), ("montando", False, "aprovada"),
                                                  ("montada", True, "interna"), ("tentativa_reprovada", False, "interna")])
def test_frase_de_recusa_separa_tentativa_interna_de_versao_nao_aprovada(cli, estado, interna, frase):
    from motor.api import editavel as E
    from motor.api import versoes as V
    _pid, u = _aprovada(cli, versoes=(("v3", estado),), dados={"internas": ["v3"]} if interna else None)
    r = cli.get(u)
    assert r.status_code == 403 and r.json()["detail"] == (V.NAO_MOSTRA if frase == "interna" else E.NAO_APROVADA)
    assert E.NAO_APROVADA == "esta versão ainda não foi aprovada"
    assert TOKEN not in r.text
