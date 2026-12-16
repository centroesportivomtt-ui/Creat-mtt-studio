"""Onda 3 da releitura (15/12): as checagens que a conferência não tinha. pedido_atendido, retencao, variedade e taxa_fala.

Cada teste falha no código anterior (os módulos e o registro não existiam) e passa no novo. EDL sintético; os números dos casos
"reais" vêm dos EDLs do ar medidos na releitura (marcos 71 v8 a v12, A LINHA v11, comunicado da loja de motos v5).
"""
import copy
import json
import sqlite3
import subprocess
import types

import numpy as np
import pytest

from motor import pedido as PED


# ------------------------------------------------------------------ apoio
def _edl(**kw):
    e = {"versao": "1", "projeto": "p_teste", "formato": {"w": 108, "h": 192, "fps": 30}, "duracao": 10.0, "vel_fala": 1.0,
         "blocos": [], "fontes": {}, "voz": [], "planos": [], "motion": [], "legendas": {"modelo": "legenda", "palavras": []},
         "fx": [], "trilha": {"chave": "biblioteca/trilhas/70-abas.wav", "ganho_db": -14}, "sfx": [], "master": {"lufs": -14, "tp": -1.0},
         "origem": {}, "qa": {}}
    e.update(kw)
    return e


def _fecho(de=7.0, ate=10.0, **props):
    return {"id": "fecho", "modelo": "fecho", "de": de, "ate": ate,
            "props": {"cta": ["SIGA"], "apoio": None, "arroba": None, "logo": None, **props}}


def _gancho(linhas=("BASTIDOR",), **props):
    return {"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3, "props": {"linhas": list(linhas), "sobrelinha": "// creat.MTT", "y": 0.3, **props}}


def _conf(tmp_path, edl, contexto=None, final=None, **kw):
    from motor.etapas import qa
    return qa.Conferencia(final or tmp_path / "nao_existe.mp4", edl, types.SimpleNamespace(dados=str(tmp_path), threads=2),
                          evidencias=tmp_path / "ev", contexto=contexto, **kw)


def _pedido(texto, antes_edl, dados=None, de="v1"):
    dados = {} if dados is None else dados
    PED.registrar(dados, texto, PED.ler(texto), de=de, antes=PED.assinatura(antes_edl))
    return dados


@pytest.fixture()
def schema_com_novas(monkeypatch):
    """O qa.schema.json com os 4 ids novos no enum (a linha que o dono do contrato acrescenta) e o registro refeito."""
    import validar

    from motor.etapas import qa
    sch = copy.deepcopy(validar.esquema("qa"))
    enum = sch["properties"]["checagens"]["items"]["properties"]["id"]["enum"]
    enum += [n for n in qa.NOVAS_ONDA3 if n not in enum]
    monkeypatch.setitem(validar._cache, "qa", sch)
    monkeypatch.setattr(qa, "CHECAGENS", qa.registradas(qa._BASE, qa.NOVAS_ONDA3, qa.ids_do_schema()))
    return qa


# ------------------------------------------------------------------ registro
def test_registro_entra_so_quando_o_schema_aceita_e_olho_ia_fica_por_ultimo():
    from motor.etapas import qa
    novas = qa.NOVAS_ONDA3
    assert set(novas) == {"pedido_atendido", "retencao", "variedade", "taxa_fala"}
    com = qa.registradas(qa._BASE, novas, set(qa._BASE) | set(novas) | {"olho_ia"})
    assert com[-1] == "olho_ia" and all(n in com for n in novas)
    assert com.index("pedido_atendido") < com.index("olho_ia")
    sem = qa.registradas(qa._BASE, novas, set(qa._BASE) | {"olho_ia"})       # schema sem os ids: nada novo (não derruba a conferência)
    assert sem[-1] == "olho_ia" and not any(n in sem for n in novas)
    assert qa.registradas(qa._BASE, novas, None) == tuple(qa._BASE) + ("olho_ia",)
    # o que está no ar agora: as novas entram exatamente quando o schema as tem
    aceitos = qa.ids_do_schema() or set()
    assert [n for n in novas if n in qa.CHECAGENS] == [n for n in novas if n in aceitos]
    for n in novas:                                        # cada módulo segue o contrato das checagens
        mod = __import__(f"motor.etapas.qa.{n}", fromlist=["ID"])
        assert mod.ID == n and isinstance(mod.BLOQUEIA, bool) and callable(mod.checar)
    from motor.etapas.qa import pedido_atendido, retencao, taxa_fala, variedade
    # 15/12 (fechamento da onda 3): retencao fica em observação (BLOQUEIO_LIGADO False) até o gabarito medir a precisão
    assert pedido_atendido.BLOQUEIA and not retencao.BLOQUEIA and not variedade.BLOQUEIA and not taxa_fala.BLOQUEIA


def test_conferir_leva_o_contexto_e_o_relatorio_fica_no_schema(tmp_path, dados, schema_com_novas):
    from motor import config
    qa = schema_com_novas
    antes = _edl(motion=[_fecho(arroba="@creat.mtt", apoio="@creat.mtt")])
    ped = PED.vivos(_pedido("tira o @ do final", antes))
    novo = _edl(motion=[_fecho()], voz=[{"id": "v0", "t0": 0.2, "t1": 9.8, "vel": 1.0}],
                blocos=[{"id": "B1", "funcao": "convite", "t0": 0.2, "t1": 9.8, "intensidade": 3}])
    rel = qa.conferir(tmp_path / "nao_existe.mp4", novo, config.carregar(), evidencias=tmp_path / "ev",
                      so=["pedido_atendido", "retencao", "variedade", "taxa_fala"], contexto={"pedidos": ped, "historico": []})
    c = {x["id"]: x for x in rel["checagens"]}
    assert set(c) == {"pedido_atendido", "retencao", "variedade", "taxa_fala"}
    assert c["pedido_atendido"]["ok"] and "Tirar o @ do fecho" in c["pedido_atendido"]["detalhe"]
    assert c["pedido_atendido"]["valor"]["fonte"] == "lista viva do projeto"
    assert rel["aprovado"], [x["detalhe"] for x in rel["checagens"]]


# ------------------------------------------------------------------ (a) pedido_atendido
def test_pedido_atendido_aparece_no_relatorio_e_o_nao_atendido_segura(tmp_path):
    from motor.etapas.qa import _rodar
    from motor.etapas.qa import pedido_atendido as PA
    antes = _edl(motion=[_fecho(arroba="@creat.mtt")])
    dados = _pedido("tira o @ do final", antes)
    sem_arroba = _edl(motion=[_fecho()])
    r = PA.checar(_conf(tmp_path, sem_arroba, {"pedidos": PED.vivos(dados)}))
    assert r["ok"] and r["valor"]["atendidos"] == 1 and "atendido: «Tirar o @ do fecho» (pd1)" in r["detalhe"]
    # a correção automática devolveu o @ ("marcos 71", v8 -> v9): segura a entrega
    item = _rodar("pedido_atendido", _conf(tmp_path, antes, {"pedidos": PED.vivos(dados)}))
    assert item["ok"] is False and item["bloqueia"] is True and "NÃO atendido: «Tirar o @ do fecho»" in item["detalhe"]


def test_pedido_atendido_confere_trilha_volume_formato_velocidade_e_gancho(tmp_path):
    from motor.etapas.qa import pedido_atendido as PA
    antes = _edl(motion=[_gancho(("BASTIDOR CALMO",))], voz=[{"id": "v0", "t0": 0, "t1": 5, "vel": 1.2}])
    dados = _pedido("troca a música, abaixa o volume da música, fala sem acelerar, gancho novo, formato 4:5", antes)
    ids = {i["id"] for i in PED.vivos(dados)[0]["itens"]}
    assert {"trilha_diferente", "fala_natural", "gancho_novo", "formato"} <= ids
    igual = PA.conferir(antes, PED.vivos(dados))
    assert not igual["ok"] and igual["bloqueia"] and igual["valor"]["atendidos"] == 0
    feito = _edl(formato={"w": 1080, "h": 1350, "fps": 30}, motion=[_gancho(("NO TALO",))], trilha={"chave": "biblioteca/trilhas/outra.wav", "ganho_db": -20},
                 voz=[{"id": "v0", "t0": 0, "t1": 5, "vel": 1.0}])
    r = PA.conferir(feito, PED.vivos(dados))
    assert r["ok"], r["detalhe"]
    assert {x["item"] for x in r["valor"]["itens"] if x["estado"] == "atendido"} >= {"trilha_diferente", "fala_natural", "gancho_novo", "formato"}


def test_pedido_atendido_nao_confere_o_que_nao_da_e_ignora_revogado(tmp_path):
    from motor.etapas.qa import pedido_atendido as PA
    sem_gancho = _edl()
    dados = _pedido("gancho novo", sem_gancho)                 # a versão de antes não tinha gancho: nada a comparar
    r = PA.conferir(_edl(), PED.vivos(dados))
    assert r["ok"] and r["valor"]["itens"][0]["estado"] == "nao_conferivel" and "sem como conferir" in r["detalhe"]
    com_arroba = _edl(motion=[_fecho(arroba="@creat.mtt")])
    dados = _pedido("tira o @ do fecho", com_arroba)
    _pedido("volta o @ no fecho", com_arroba, dados, de="v2")  # o dono pediu o contrário depois: o "sem @" fica revogado
    r = PA.conferir(com_arroba, PED.vivos(dados))
    assert r["ok"] and [x["item"] for x in r["valor"]["itens"]] == ["com_arroba"]


def test_pedido_que_o_editor_avisou_que_nao_faz_aparece_sem_segurar(tmp_path):
    from motor.etapas.qa import pedido_atendido as PA
    com_logo = _edl(motion=[_fecho(logo="assets/marca/logo.svg")])
    dados = _pedido("tirar a logo", com_logo)
    assert PED.vivos(dados)[0]["itens"][0]["possivel"] is False
    r = PA.conferir(com_logo, PED.vivos(dados))
    assert r["ok"] is False and r["bloqueia"] is False and "o editor avisou antes que não faz: «Tirar a logo»" in r["detalhe"]


def test_pedido_sem_a_lista_usa_as_restricoes_gravadas_no_edl(tmp_path):
    from motor.etapas.qa import pedido_atendido as PA
    edl = _edl(motion=[_fecho(arroba="@creat.mtt")], origem={"restricoes": ["formato", "sem_arroba"], "formato_pedido": "4:5",
                                                              "pedido": "Manter 4:5, sem o @"})
    r = PA.checar(_conf(tmp_path, edl))                          # sem contexto (conferência chamada direto)
    assert r["valor"]["fonte"] == "restrições gravadas no EDL"
    assert not r["ok"] and r["bloqueia"] and r["valor"]["nao_atendidos"] == 2
    ok = PA.checar(_conf(tmp_path, dict(edl, formato={"w": 1080, "h": 1350, "fps": 30}, motion=[_fecho()])))
    assert ok["ok"] and ok["valor"]["atendidos"] == 2
    assert PA.checar(_conf(tmp_path, _edl()))["ok"]              # sem pedido nenhum: passa e diz que não havia o que conferir


def test_pedido_real_marcos71_manter_4x5_e_mude_a_musica(tmp_path):
    """Os pedidos reais de "marcos 71" (p_8a22b50f89): v8 «...Manter 4:5» e v11 «mude a musica também». Nas v8 a v12 do ar o
    filme ficou em 1080x1920 e a trilha foi sempre a mesma: a checagem segura as duas (no ar, as duas passaram)."""
    from motor.etapas.qa import pedido_atendido as PA
    vertical = _edl(formato={"w": 1080, "h": 1920, "fps": 30}, trilha={"chave": "biblioteca/trilhas/70-abas-trilha-original-creat-.wav", "ganho_db": -13},
                    motion=[_fecho(arroba="@creat.mtt", apoio="@creat.mtt", logo="assets/marca/logo_creatMTT_studio_claro.svg")])
    dados = _pedido("Insta pessoal, documentário cru: tirar logo, abas e cartões de título. Manter 4:5", vertical, de="v7")
    _pedido("Nao mudou nada que pedi, mude a musica também", vertical, dados, de="v10")
    r = PA.conferir(vertical, PED.vivos(dados))
    assert not r["ok"] and r["bloqueia"]
    assert {x["item"] for x in r["valor"]["itens"] if x["estado"] == "nao_atendido"} == {"formato", "trilha_diferente"}


# ------------------------------------------------------------------ (b) retencao
def _falado(dur=14.0, falas=((0.2, 5.0), (9.0, 12.0)), **kw):
    voz = [{"id": f"v{k}", "t0": a, "t1": b, "vel": 1.0} for k, (a, b) in enumerate(falas)]
    planos = [{"id": "P0", "t0": 0.0, "t1": dur, "enquadre": [[0, 1.0, 0.5, 0.5], [1, 1.02, 0.5, 0.5]]}]
    base = {"duracao": dur, "voz": voz, "planos": planos, "blocos": [{"id": "B1", "funcao": "convite", "t0": 0.2, "t1": dur, "intensidade": 3}]}
    base.update(kw)
    return _edl(**base)


def test_retencao_mede_primeiro_estimulo_maior_trecho_e_convite_no_edl():
    from motor.etapas.qa import retencao as R
    m = R.medir_edl(_falado())
    assert m["primeiro_estimulo"]["t"] == 0.2 and m["primeiro_estimulo"]["tipo"] == "fala"
    assert [(g["t0"], g["t1"]) for g in m["trechos_longos"]] == [(5.0, 9.0)]       # a fala vai até o fim da peça
    assert m["convite"]["ok"]
    # o 1,02 de todo plano não é novidade; uma aproximação de verdade, um corte, um texto ou um som desenhado são
    cheio = _falado(sfx=[{"t": 6.0, "som": "risco"}], motion=[{"id": "t", "modelo": "rotulo", "de": 7.5, "ate": 9.0, "props": {}}])
    assert R.medir_edl(cheio)["trechos_longos"] == []
    # pausa declarada pelo diretor não conta
    pausa = _falado(blocos=[{"id": "B1", "funcao": "pausa", "t0": 5.0, "t1": 9.0, "intensidade": 1},
                            {"id": "B2", "funcao": "convite", "t0": 9.0, "t1": 14.0, "intensidade": 3}])
    assert R.medir_edl(pausa)["trechos_longos"] == []
    assert R.medir_edl(_falado(qa={"pausas": [[4.5, 9.0]]}))["trechos_longos"] == []
    # abertura sem nada até 1,6 s e filme sem convite
    tarde = _falado(falas=((1.6, 5.0),), dur=5.4, blocos=[{"id": "B1", "funcao": "prova", "t0": 1.6, "t1": 5.4, "intensidade": 3}])
    mt = R.medir_edl(tarde)
    assert mt["primeiro_estimulo"]["t"] == 1.6 and not mt["convite"]["ok"]
    assert R.convite(_edl(legendas={"palavras": [[8.0, 8.4, "segue"], [8.4, 8.8, "a"], [8.8, 9.2, "gente"]]}))["ok"]


def test_retencao_so_avisa_sem_prova_e_cita_o_que_falta(tmp_path):
    from motor.etapas.qa import _rodar
    item = _rodar("retencao", _conf(tmp_path, _falado()))        # sem o filme montado: buraco de 4 s só avisa
    assert item["ok"] is False and item["bloqueia"] is False and "4.0 s sem novidade" in item["detalhe"]
    tarde = _falado(falas=((1.6, 5.0),), dur=5.4, blocos=[])
    item = _rodar("retencao", _conf(tmp_path, tarde))
    assert not item["bloqueia"] and "primeiro estímulo só aos 1.60 s" in item["detalhe"] and "sem convite no fim" in item["detalhe"]
    assert _rodar("retencao", _conf(tmp_path, _falado(sfx=[{"t": 6.0, "som": "x"}, {"t": 7.5, "som": "y"}])))["ok"]


def test_retencao_prova_pura():
    from motor.etapas.qa import retencao as R
    parado, mexe = np.full(15, 0.003), np.r_[np.full(10, 0.003), 0.08, np.full(4, 0.003)]
    calado, falando = np.full(16, -90.0), np.r_[np.full(8, -90.0), np.full(8, -20.0)]
    assert R.provar(parado, calado, None)["morto"] is True
    assert R.provar(mexe, calado, None)["prova"] == "a imagem muda"
    assert R.provar(parado, falando, None)["prova"] == "tem voz no trecho"
    assert R.provar(parado, None, np.full(16, -18.0))["morto"] is False          # música tocando sem stem de voz: sem prova
    assert R.provar(parado, None, np.full(16, -70.0))["morto"] is True           # mix inteiro em silêncio: prova
    assert R.provar(None, calado, None)["morto"] is False
    assert R.primeiro_no_filme(np.r_[np.full(5, 0.001), 0.2], np.full(10, -90.0)) == 1.5
    assert R.abertura_baixa(np.r_[np.full(12, -40.0), np.full(40, -16.0)]) == 24.0


def _filme(tmp_path, dur, parado_de, nome="final.mp4"):
    """Vídeo 108x192: imagem que mexe (testsrc2) até `parado_de` e cinza parado depois."""
    out = tmp_path / nome
    partes = ["-f", "lavfi", "-i", f"testsrc2=s=108x192:r=30:d={parado_de}", "-f", "lavfi", "-i", f"color=c=gray:s=108x192:r=30:d={dur - parado_de}"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", *partes, "-filter_complex", "[0][1]concat=n=2:v=1:a=0", "-c:v", "libx264",
                    "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


def _wav(tmp_path, nome, dur, trechos, db=-14.0, ruido_db=None):
    import soundfile as sf
    sr = 48000
    t = np.arange(int(dur * sr)) / sr
    x = np.zeros_like(t)
    for a, b in trechos:
        m = (t >= a) & (t < b)
        x[m] = 10 ** (db / 20) * np.sqrt(2) * np.sin(2 * np.pi * 220 * t[m])
    if ruido_db is not None:
        x = x + np.random.default_rng(1).normal(0, 10 ** (ruido_db / 20), len(x))
    p = tmp_path / nome
    sf.write(str(p), x.astype(np.float32), sr)
    return p


def test_retencao_segura_o_ar_morto_com_prova_no_filme_montado(tmp_path, monkeypatch):
    from motor.etapas.qa import _rodar
    from motor.etapas.qa import retencao as RT
    monkeypatch.setattr(RT, "BLOQUEIO_LIGADO", True)            # 15/12 (fechamento): o bloqueio liga depois do gabarito
    edl = _falado(dur=8.0, falas=((0.2, 2.0),), blocos=[{"id": "B1", "funcao": "convite", "t0": 0.2, "t1": 8.0, "intensidade": 3}])
    final = _filme(tmp_path, 8.0, 2.0)
    voz = _wav(tmp_path, "voz.wav", 8.0, [(0.2, 2.0)])
    mix = _wav(tmp_path, "mix.wav", 8.0, [(0.2, 2.0)], ruido_db=-24.0)          # a música segue tocando: não é novidade
    item = _rodar("retencao", _conf(tmp_path, edl, final=final, mix=mix, stems={"voz": str(voz)}))
    assert item["ok"] is False and item["bloqueia"] is True, item["detalhe"]
    assert "ar morto com prova" in item["detalhe"] and item["evidencia"] == ["qa/ar_morto_1.jpg"]
    tr = item["valor"]["trechos_longos"][0]
    assert tr["morto"] and tr["imagem_max"] < 0.012 and tr["voz_max_db"] < -45
    # a mesma lacuna no EDL com a imagem mexendo no filme (apoio com movimento): só avisa
    mexe = _filme(tmp_path, 8.0, 7.9, nome="mexe.mp4")
    item = _rodar("retencao", _conf(tmp_path, edl, final=mexe, mix=mix, stems={"voz": str(voz)}))
    assert item["bloqueia"] is False and "a imagem muda" in item["detalhe"]
    # sem o stem de voz e com música no mix: não há como provar que ninguém fala, só avisa
    item = _rodar("retencao", _conf(tmp_path, edl, final=final, mix=mix))
    assert item["bloqueia"] is False and "sem como ouvir a voz" in item["detalhe"]


def test_retencao_real_a_linha_v11_climax_mudo():
    """A LINHA (p_03f1398673) v11: o bloco "clímax" de 30,24 a 33,74 s sem fala (números do EDL do ar). Só o bloom no começo do
    clímax e nenhuma fala, corte, texto ou som até 33,74 s: 3,5 s sem novidade."""
    from motor.etapas.qa import retencao as R
    edl = _edl(duracao=63.1, voz=[{"id": "a", "t0": 26.0, "t1": 30.2, "vel": 1.2}, {"id": "b", "t0": 33.74, "t1": 40.0, "vel": 1.2}],
               planos=[{"id": "P9", "t0": 25.0, "t1": 40.0, "enquadre": [[0, 1.0, 0.5, 0.5], [1, 1.02, 0.5, 0.5]]}],
               fx=[{"tipo": "bloom", "t": 30.24, "dur": 0.5, "forca": 0.7}],
               blocos=[{"id": "B7", "funcao": "climax", "intensidade": 5, "t0": 30.24, "t1": 33.74},
                       {"id": "B12", "funcao": "convite", "intensidade": 4, "t0": 55.0, "t1": 63.1}])
    m = R.medir_edl(edl)
    longos = [(g["t0"], g["t1"]) for g in m["trechos_longos"] if 26 <= g["t0"] < 40]
    assert longos == [(30.24, 33.74)]


# ------------------------------------------------------------------ (c) variedade
def _filme_casa(trilha="70-abas", gancho_sobre="// creat.MTT", legenda="legenda_cinetica", cor="loja", trans=("whip", "aba71")):
    return _edl(trilha={"chave": f"biblioteca/trilhas/{trilha}.wav", "ganho_db": -13},
                motion=[_gancho(sobrelinha=gancho_sobre), _fecho(de=6.4, ate=10.0, logo="logo.svg", arroba="@creat.mtt")],
                legendas={"modelo": legenda, "palavras": []}, planos=[{"id": "P0", "t0": 0, "t1": 10, "cor": cor}],
                fx=[{"tipo": t, "t": 3.0} for t in trans] + [{"tipo": "bloom", "t": 5.0}])


def test_variedade_assinatura_e_repeticao_contra_os_ultimos():
    from motor.etapas.qa import variedade as V
    a = V.assinatura(_filme_casa())
    assert a == {"gancho": "gancho+sobre:// creat.mtt", "fecho": "fecho+logo+@+3.6s", "legenda": "legenda_cinetica", "trilha": "70-abas",
                 "cor": "loja", "transicoes": ["aba71", "whip"]}
    hist = [{"projeto": f"p{k}", "versao": "v1", "cliente": "super-kal" if k < 4 else "creat-mtt", "assinatura": V.assinatura(_filme_casa())}
            for k in range(8)]
    r = V.conferir(_filme_casa(), hist)
    assert r["ok"] is False and set(r["valor"]["repetidos"]) == set(V.CAMPOS)
    assert r["valor"]["comparados"] == 7                    # filme da casa: 3 da casa (p4, p5, p6) e os 5 últimos no geral (p0..p4)
    novo = _filme_casa(trilha="outra", gancho_sobre=None, legenda="legenda_cinema", cor="rua_dia", trans=("gl",))
    assert V.conferir(novo, hist)["valor"]["repetidos"].get("trilha") is None
    diferente = dict(novo, motion=[_fecho(de=8.5, ate=10.0)])
    r = V.conferir(diferente, hist)
    assert r["ok"] and "nenhum campo repete" in r["detalhe"]
    assert V.conferir(_filme_casa(), [])["ok"]              # sem filmes guardados: não compara


def test_variedade_janela_3_do_cliente_5_no_geral_e_o_que_o_dono_mandou_manter():
    from motor.etapas.qa import variedade as V
    hist = [{"projeto": f"g{k}", "versao": "v1", "cliente": "outro", "assinatura": {}} for k in range(5)]
    hist += [{"projeto": f"c{k}", "versao": "v2", "cliente": "super-kal", "assinatura": {"trilha": "70-abas"}} for k in range(5)]
    jan = V.janela("super-kal", hist)
    assert [h["projeto"] for h in jan] == ["c0", "c1", "c2", "g0", "g1", "g2", "g3", "g4"]
    edl = _filme_casa(trilha="70-abas")
    edl["origem"] = {"marca": {"slug": "super-kal", "dona": "cliente"}}
    r = V.conferir(edl, hist)
    assert r["valor"]["repetidos"]["trilha"] == ["c0/v2", "c1/v2", "c2/v2"]
    r = V.conferir(edl, hist, manter=["trilha"])            # «mantém a música»: a trilha repetida é escolha do dono
    assert "trilha" not in r["valor"]["repetidos"] and r["valor"]["pulados"] == ["trilha"]
    assert V.repete("transicoes", ["whip", "aba71", "match", "gl:luma"], ["whip", "aba71", "match"]) is True
    assert V.repete("transicoes", ["whip"], ["gl:luma"]) is False and V.repete("transicoes", [], []) is False


class _Arm:
    def __init__(self, arquivos):
        self.arquivos = arquivos

    def ler_json(self, k):
        if k not in self.arquivos:
            raise FileNotFoundError(k)
        return copy.deepcopy(self.arquivos[k])


def _banco(pedidos_dados=None):
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE projetos (id TEXT, dados TEXT, criado TEXT, atualizado TEXT)")
    con.execute("CREATE TABLE versoes (id TEXT, projeto TEXT, estado TEXT, criado TEXT)")
    for pid, cri in (("p_atual", "2026-12-15T10"), ("p_velho", "2026-12-01T10"), ("p_novo", "2026-12-14T10"), ("p_sem", "2026-12-13T10")):
        con.execute("INSERT INTO projetos VALUES (?,?,?,?)", (pid, json.dumps(pedidos_dados or {}) if pid == "p_atual" else "{}", cri, cri))
    for v, p, e in (("v1", "p_novo", "entregue"), ("v3", "p_novo", "reprovada_qa"), ("v2", "p_velho", "montada"), ("v1", "p_atual", "montada"),
                    ("v1", "p_sem", "montada")):
        con.execute("INSERT INTO versoes VALUES (?,?,?,?)", (v, p, e, "x"))
    return con


def test_variedade_historico_dos_edls_guardados_entregue_primeiro_sem_o_proprio_projeto():
    from motor.etapas.qa import variedade as V
    arm = _Arm({"saidas/p_novo/v1/edl.json": _filme_casa(trilha="entregue"), "saidas/p_novo/v3/edl.json": _filme_casa(trilha="rascunho"),
                "saidas/p_velho/v2/edl.json": _filme_casa(trilha="velho"), "saidas/p_atual/v1/edl.json": _filme_casa(trilha="eu")})
    h = V.carregar_historico(arm, _banco(), "p_atual")
    assert [(x["projeto"], x["versao"], x["assinatura"]["trilha"]) for x in h] == [("p_novo", "v1", "entregue"), ("p_velho", "v2", "velho")]
    assert V.carregar_historico(arm, None, "p_atual") == []          # sem banco: sem histórico, sem quebrar


# ------------------------------------------------------------------ (d) taxa_fala
def _vel(v, n=3, blocos=None, **kw):
    voz = [{"id": f"v{k}", "bloco": (blocos or ["B1"] * n)[k], "t0": k * 2.0, "t1": k * 2.0 + 1.8, "vel": v} for k in range(n)]
    return _edl(voz=voz, vel_fala=v, **kw)


def test_taxa_fala_avisa_acima_de_1_1_sem_decisao_do_diretor(tmp_path):
    from motor.etapas.qa import _rodar
    from motor.etapas.qa import taxa_fala as T
    item = _rodar("taxa_fala", _conf(tmp_path, _vel(1.2)))
    # 16/12 (releitura, onda 4): a régua desceu para 1,0x (fala a 1,0 por padrão; acima só por decisão do diretor). O 1,1 sem
    # decisão, que antes passava, agora avisa
    assert item["ok"] is False and item["bloqueia"] is False and "3 de 3 peça(s) acima de 1.0x" in item["detalhe"]
    assert not T.conferir_edl(_vel(1.1))["ok"] and T.conferir_edl(_vel(1.0))["ok"]
    assert T.conferir_edl(_vel(1.2), direcao={"vel_fala": 1.2})["ok"]                       # o diretor decidiu 1,2x
    assert _rodar("taxa_fala", _conf(tmp_path, _vel(1.2), {"direcao": {"vel_fala": 1.2}}))["ok"]
    caber = _vel(1.2, origem={"avisos": ["fala acelerada de 1.10x para 1.20x para caber no alvo de 30 s"]})
    r = T.conferir_edl(caber, direcao={"vel_fala": 1.1})                                     # passou do decidido para caber
    assert not r["ok"] and "para caber no tempo" in r["detalhe"] and r["valor"]["acelerou_para_caber"] == {"de": 1.1, "para": 1.2}
    por_bloco = _vel(1.2, blocos=["B1", "B1", "B2"])
    r = T.conferir_edl(por_bloco, direcao={"blocos": [{"id": "B1", "vel_fala": 1.2}]})     # decisão trecho a trecho
    assert not r["ok"] and r["valor"]["sem_decisao"] == 1
    dono = [{"itens": [{"id": "fala_mais_rapida", "estado": "atendido"}]}]
    assert T.conferir_edl(_vel(1.25), pedidos=dono)["ok"]                                    # o dono pediu fala mais rápida
    assert T.conferir_edl(_vel(1.2, qa={"vel_confirmada": True}))["ok"]


def test_taxa_fala_real_comunicado_v5_todo_a_1_2x():
    """Comunicado da loja de motos (p_374baca961) v5: as 7 peças de voz a 1,2x, e o dono escreveu «Vídeo todo acelerado, fora de
    tempo». Sem decisão do diretor no EDL: avisa as 7. A palavra por segundo vai no valor (3,61 no EDL do ar)."""
    from motor.etapas.qa import taxa_fala as T
    edl = _vel(1.2, n=7)
    edl["legendas"]["palavras"] = [[0, 0.1, "x"]] * 45
    r = T.conferir_edl(edl)
    assert not r["ok"] and "7 de 7" in r["detalhe"] and r["valor"]["palavras_por_s"] == round(45 / (7 * 1.8), 2)


# ------------------------------------------------------------------ contexto da etapa
def test_contexto_da_etapa_le_pedidos_direcao_de_origem_e_historico():
    from motor.etapas.qa import contexto_da_etapa
    antes = _edl(motion=[_fecho(arroba="@creat.mtt")])
    dados = _pedido("tira o @ do final", antes)
    edl_v2 = _edl(origem={"de": "v1", "cerebro": "conserto_local"})          # conserto rápido: sem direção própria
    arm = _Arm({"projetos/p_atual/direcao_1.json": {"vel_fala": 1.15}, "saidas/p_novo/v1/edl.json": _filme_casa()})
    ctx = contexto_da_etapa(_banco(dados), arm, "p_atual", "v2", edl_v2)
    assert [i["id"] for i in ctx["pedidos"][0]["itens"]] == ["sem_arroba"]
    assert ctx["direcao"] == {"vel_fala": 1.15}
    assert [h["projeto"] for h in ctx["historico"]] == ["p_novo"]
    quebrado = contexto_da_etapa(None, _Arm({}), "p_atual", "v2", edl_v2)    # nada se lê: contexto vazio, sem quebrar
    assert "pedidos" not in quebrado and "direcao" not in quebrado
