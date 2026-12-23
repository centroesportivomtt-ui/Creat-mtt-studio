"""23/12: o que quem assiste percebe no filme novo de venda: a câmera fecha na palavra que vende e nada fica parado, o título entra em batidas, o som
da comida é ouvido no nível certo, o efeito de texto combina com o assunto e a música sai do material. Material inventado; nenhum teste faz rede."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from motor import acervo_musicas as AM
from motor import sfx_gravados as SG
from motor.etapas import leitura_fala as LF
from motor.etapas import linguagens as LING
from motor.etapas.montagem import mix as MIX
from motor.etapas.montagem import texto_caixas as TC
from motor.etapas.montagem import trilha as TR
from motor.etapas.resolvedor import Resolvedor

SR = 48000


def _r(rosto=(0.42, 0.2, 0.1, 0.15), tipo="fala_dono", viva=True, d=None):
    """O mínimo do resolvedor que a câmera lê: um clipe 4K em pé com o rosto parado."""
    r = Resolvedor.__new__(Resolvedor)
    r.cena_hoje, r.contrato5, r.avisos, r.mov = True, True, [], {}
    r.ling = {"id": "bastidor_vivo", "camera": {"viva": viva}}
    r.perfil = {"dona": "cliente"}
    r.formato = {"w": 1080, "h": 1920, "fps": 30}
    r.d = d or {"tipo_video": "anuncio", "blocos": [{"id": "B1", "falas": [{"id": "F1"}]}]}
    r.clipe = {"C01": {"id": "C01", "arquivo": "a1", "momentos": [{"t0": 0.0, "t1": 99.0, "tipo": tipo}], "falas": []},
               "Aban": {"id": "Aban", "arquivo": "Aban", "momentos": [], "falas": [], "_apoio": {"id": "ban"}}}
    r.an = {"a1": {"midia": {"w": 2160, "h": 3840, "fps": 30.0, "duracao": 99.0}, "derivados": {},
                   "sinais": {"rostos": [{"t": t / 2, "caixas": [list(rosto) + [0.9]]} for t in range(0, 120)] if rosto else []}}}
    return r


def _edl(cortes, palavras=(), fonte="C01", **k):
    planos = [{"id": f"P{i:02d}", "bloco": "B1", "t0": a, "t1": b, "fonte": fonte, "s0": a, "vel": 1.0, "estab": "auto", "seguir": "rosto",
               "enquadre": [[0, 1.0, 0.5, 0.5], [1, 1.0, 0.5, 0.5]]} for i, (a, b) in enumerate(zip(cortes, cortes[1:]))]
    return {"duracao": cortes[-1], "planos": planos, "voz": [{"fala": "F1", "t0": cortes[0], "t1": cortes[-1]}], "origem": {"cena_hoje": True, "montagem_hoje": True}, "motion": [],
            "legendas": {"palavras": [[t, t + 0.3, w, m] for t, w, m in palavras]}, **k}


def _altura(p, u, rosto=0.15):
    z = np.interp(u, [k[0] for k in p["enquadre"]], [k[1] for k in p["enquadre"]])
    return rosto * z


def test_a_camera_fecha_na_palavra_que_vende_e_nada_fica_parado():
    r, e = _r(), _edl([0.0, 3.0, 5.5, 8.0, 11.0], [(1.5, "costela", 1), (2.0, "costela", 1), (9.0, "linguiça", 1)])
    r._camera_viva(e)
    assert e["origem"]["camera"]["fechou_na_palavra"] == [1.5, 9.0] and e["origem"]["camera"]["parados_s"] == 0
    p = e["planos"][0]
    assert _altura(p, 1.2 / 3) < 0.17 and _altura(p, 1.75 / 3) > 0.27                                   # aberto antes, o rosto grande na palavra
    zs = [(q["enquadre"][0][1], q["enquadre"][-1][1]) for q in e["planos"]]
    assert all(max(b[0], a[1]) / min(b[0], a[1]) >= 1.14 for a, b in zip(zs, zs[1:]))                      # corte na mesma gravação lê como corte
    assert all(0.5 / k[1] - 1e-3 <= k[2] <= 1 - 0.5 / k[1] + 1e-3 for q in e["planos"] for k in q["enquadre"])
    f = e["planos"][0]["enquadre"][-1]
    assert abs((0.2 + 0.075 - f[3]) * f[1] + 0.5 - 0.36) < 0.03                                              # o rosto no terço de cima


def test_a_direcao_o_efeito_o_apoio_e_a_linguagem_sem_camera_viva_ficam_como_estavam():
    e = _edl([0.0, 3.0, 6.0], [(1.5, "costela", 1)])
    for r in (_r(viva=False), _r(d={"blocos": [{"id": "B1", "falas": [{"id": "F1", "camera": "parado"}]}]}), _r(d={"blocos": [{"id": "B1", "push": 1.1, "falas": []}]})):
        x = copy.deepcopy(e)
        r._camera_viva(x)
        assert [p["enquadre"] for p in x["planos"]] == [p["enquadre"] for p in e["planos"]]
    x = _edl([0.0, 3.0, 6.0], efeitos=[{"de": 1.0, "ate": 2.0}])
    _r()._camera_viva(x)
    assert x["planos"][0]["enquadre"] == e["planos"][0]["enquadre"] and x["planos"][1]["enquadre"] != e["planos"][1]["enquadre"]
    x = _edl([0.0, 3.0], fonte="Aban")
    _r()._camera_viva(x)
    assert x["planos"][0]["enquadre"] == e["planos"][0]["enquadre"]


def test_o_produto_de_perto_ganha_aproximacao_sem_virar_rosto_e_1080p_quase_nao_fecha():
    e = _edl([0.0, 2.0])
    _r(tipo="produto")._camera_viva(e)
    assert LING.movimento(e["planos"][0]["enquadre"]) == "aproximar" and e["planos"][0]["enquadre"][-1][1] < 1.2
    r = _r()
    r.an["a1"]["midia"].update(w=1080, h=1920)
    e = _edl([0.0, 3.0], [(1.5, "costela", 1)])
    r._camera_viva(e)
    assert max(k[1] for k in e["planos"][0]["enquadre"]) <= 1.15 + 1e-6


def test_quem_entra_em_cena_nao_vira_parede_de_perto():
    r = _r()
    a = r.an["a1"]
    a["derivados"]["quadros_chave"] = [{"t": t / 2} for t in range(0, 120)]
    a["sinais"]["rostos"] = [x for x in a["sinais"]["rostos"] if x["t"] >= 0.8]
    e = _edl([0.0, 2.0, 4.0], [(1.0, "costela", 1)])
    r._camera_viva(e)
    assert max(k[1] for k in e["planos"][0]["enquadre"]) < 1.2 and e["origem"]["camera"]["parados_s"] == 0


def _titulo(frases, cortes, cena_hoje=True, **g):
    r = _r()
    r.cena_hoje, r.m = cena_hoje, {"sfx": {"gancho": "abre"}}
    r.d = {"gancho": {"texto_tela": frases}}
    m = [{"id": "gancho", "modelo": "gancho", "de": 0.0, "ate": 2.3, "props": {"linhas": ["TUDO", "JUNTO"], "y": 0.42, **g}}]
    s: list = []
    r._titulo_em_batidas([{"t0": t} for t in cortes], m, s)
    return m[0]["props"], s


def test_titulo_de_duas_frases_entra_em_batidas_no_corte_com_som():
    p, s = _titulo(["FEIJÃO OU LENTILHA?", "A FEIRA RESOLVE"], [0.0, 0.4, 1.2, 2.5])
    assert [b["n"] for b in p["batidas"]] == [2, 2] and p["batidas"][0]["ate"] == 1.2 and s[0]["t"] == 1.2
    gr = TC.batidas_do_titulo(p)
    assert [x for g in gr for x in g] == p["linhas"] and all(any("*" in x for x in g) for g in gr)
    um = TC.caixa_gancho({**p, "batidas": None, "linhas": gr[0]})
    cx = TC.caixa_gancho(p)
    assert cx[1] <= um[1] and cx[3] >= um[3]
    assert TC.batidas_do_titulo({**p, "linhas": p["linhas"][:3]}) == []                                   # alguém tirou uma linha: o título fica inteiro


@pytest.mark.parametrize("frases,cortes,hoje,g", [(["UMA SÓ"], [0, 1.2], True, {}), (["A FEIRA", "RESOLVE"], [0, 2.1], True, {}),
                                                  (["A FEIRA", "RESOLVE"], [0, 1.2], False, {}), (["A FEIRA", "RESOLVE"], [0, 1.2], True, {"troca": {"de": "A"}})])
def test_titulo_fica_inteiro_quando_nao_cabe_batida(frases, cortes, hoje, g):
    p, s = _titulo(frases, cortes, hoje, **g)
    assert "batidas" not in p and s == [] and p["linhas"] == ["TUDO", "JUNTO"]


def test_efeito_de_texto_combina_com_o_assunto():
    assert SG.assunto("hoje tem carne e tempero para a ceia") == "comida"
    assert SG.assunto("traga o caderno e o livro da escola") == "papel" and SG.assunto("vem treinar com a gente") == ""
    sfx = [{"t": 2.0 * i, "som": "embaralha", "g": -12} for i in range(14)]
    novo, antes = copy.deepcopy(sfx), copy.deepcopy(sfx)
    SG.vestir(novo, [], semente="p", sobre="comida")
    SG.vestir(antes, [], semente="p")
    fam = [c["real"]["familia"] for c in novo]
    assert "papel" not in fam and fam.count("foley") == 2 and "papel" in {c["real"]["familia"] for c in antes}
    casa = [c for c in novo if c["real"]["familia"] == "foley"]
    assert casa[1]["t"] - casa[0]["t"] >= SG.DA_CASA_CADA_S and casa[0]["real"]["id"] != casa[1]["real"]["id"]
    assert all(SG.por_id()[c["real"]["id"]]["c"] == "afiar_faca" for c in casa)
    papel = copy.deepcopy(sfx)
    SG.vestir(papel, [], semente="p", sobre="papel")
    assert "papel" in {c["real"]["familia"] for c in papel}


def test_o_som_do_apoio_e_o_do_que_a_imagem_mostra(monkeypatch):
    from motor.apoio_externo import prateleira
    monkeypatch.setattr(prateleira, "item", lambda i: {"x1": {"pt": "faca picando alho na tábua"}}.get(i))
    e = {"projeto": "p", "origem": {"cena_hoje": True, "montagem_hoje": True}, "fontes": {"A1": {"licenca": {"id": "x1"}}}, "sfx": [],
         "planos": [{"id": "P1", "origem": "apoio", "fonte": "A1", "t0": 1.0, "t1": 2.6, "etiqueta": {"pt": "tempero", "en": "spice"}}]}
    antes = copy.deepcopy(e)
    antes["origem"] = {}
    SG.vestir_apoios(e)
    SG.vestir_apoios(antes)
    c = lambda x: SG.por_id()[x["sfx"][0]["real"]["id"]]["c"]      # noqa: E731
    assert c(e) == "faca" and e["sfx"][0]["real"]["agudo"] == SG.AGUDO_DB
    assert c(antes) == "sal" and "agudo" not in antes["sfx"][0]["real"]


def _agudo_db(x):
    from scipy.signal import butter, sosfilt
    h = sosfilt(butter(4, 5000, "hp", fs=SR, output="sos"), x.mean(1))
    return 20 * np.log10(np.sqrt(np.mean(h ** 2)) + 1e-9)


def test_chiado_sai_no_nivel_ouvido_e_nao_abaixa_sob_a_fala(tmp_path):
    rng = np.random.default_rng(3)
    for g in (0.002, 0.2):                                                                              # gravação baixa ou alta: o mesmo nível na tela
        y = TR.no_agudo((g * rng.standard_normal((SR * 2, 2))).astype(np.float32), -29.0)
        assert abs(_agudo_db(y) - (-29.0)) < 1.0 and np.abs(y).max() <= 0.41
    N = SR * 4
    t = np.arange(N) / SR
    voz = (0.2 * np.sin(2 * np.pi * 220 * t) * (1 + np.sin(2 * np.pi * 4 * t)) / 2).astype(np.float32)
    e = {"duracao": 4.0, "voz": [], "planos": [], "trilha": {}, "sfx": []}
    apoio = np.zeros((N, 2), np.float32)
    apoio[SR:3 * SR] = TR.no_agudo((0.05 * rng.standard_normal((2 * SR, 2))).astype(np.float32), -29.0)
    z = np.zeros((N, 2), np.float32)
    r = MIX.mixar(e, voz, z, z, None, tmp_path / "a", codec=lambda a: a, apoio=apoio)
    import soundfile as sf
    fx = sf.read(r["stems"]["sfx"], dtype="float32")[0]
    dentro, k = fx[int(1.2 * SR):int(2.8 * SR)], 10 ** (r["ganho_total_db"] / 20)
    assert np.allclose(dentro, apoio[int(1.2 * SR):int(2.8 * SR)] * k, atol=2e-3)                          # nem ducking nem folga: o ganho do master e só


def test_a_musica_sai_da_emocao_e_do_assunto_quando_a_direcao_so_diz_a_forca():
    cat = {"clipes": [{"id": "C1", "falas": [{"id": "F1", "texto": "hoje tem churrasco no quintal"}],
                       "momentos": [{"t0": 0, "t1": 5, "nota": 4, "emocao": "humor·energia 4·ri"}, {"t0": 5, "t1": 6, "nota": 3, "emocao": "neutro·energia 2·olha"}]}]}
    d = {"tipo_video": "anuncio", "blocos": [{"falas": [{"id": "F1"}]}]}
    s = LF.musica_do_filme(d, cat)
    assert s["clima"] == "tropical" and "samba" in s["genero"] and s["estado"] == "humor"
    p = AM.ler_pedido({"clima": "energia", "curva": [4, 3, 5]}, s)
    assert p["clima"] == "tropical" and p["genero"] == "latino" and p["energia"] == 4
    assert AM.ler_pedido({"clima": "energia"})["clima"] == AM.ler_pedido({"clima": "energia"}, {"clima": "tropical", "genero": "samba"})["clima"] == "energetico"
    assert AM.ler_pedido({"clima": "piano calmo e emocional"}, s)["clima"] != "tropical"                    # a direção que escolheu a música manda
    d["blocos"] = [{"falas": []}]
    assert LF.musica_do_filme(d, cat)["clima"] == "varejo"
    cat["clipes"][0]["momentos"] = [{"t0": 0, "t1": 5, "nota": 4, "emocao": "tensão·energia 3·sério"}]
    d["blocos"] = [{"falas": [{"id": "F1"}]}]
    assert LF.musica_do_filme(d, cat)["genero"] == "suspense"


def test_entre_musicas_iguais_ganha_a_que_segura_a_fala_e_tem_batida():
    t = {"clima": "tropical", "genero": "latino", "energia": 4, "bpm": 108.0, "origem": "banco"}
    p = AM.ler_pedido({"clima": "energia"}, {"clima": "tropical", "genero": "samba", "bpm": 108, "estado": "humor"})
    custo = lambda **k: AM.custo_do_pedido({**t, **k}, p)      # noqa: E731
    assert custo(cama=-4.0) < custo(cama=-9.0) < custo(cama=-40.0) and custo(cama=-4.0) < custo(cama=-4.0, bpm_medido=False)
    antes = {k: v for k, v in p.items() if k != "sob_fala"}
    assert AM.custo_do_pedido({**t, "cama": -40.0}, antes) == AM.custo_do_pedido(t, antes)
    assert all(m.get("cama") is not None for m in AM.catalogo()["musicas"].values())


def test_musica_volta_mais_depressa_so_no_filme_novo():
    lg = LING.obter("bastidor_vivo")
    assert LING.musica(lg, {})[1] == {"db": 10, "desce": 0.4, "sobe": 0.55} and LING.musica(lg, {}, True)[1]["db"] == 6 and LING.musica(lg, {}, True)[0] > LING.musica(lg, {})[0]
    assert LING.musica(lg, {"ducking_db": 12}, True)[1]["db"] == 12.0 and LING.musica(LING.obter("comunicado_claro"), {}, True) == LING.musica(LING.obter("comunicado_claro"), {})


def test_transicao_troca_no_quadro_do_corte_sem_lampejo_do_plano_seguinte(monkeypatch, tmp_path):
    """Corte em 0,448 s a 30 qps: o plano novo começa no quadro 13 (0,433 s). Nesse quadro a transição já tem de ler o plano ANTERIOR do outro lado."""
    import subprocess

    from motor.etapas.montagem import comp as COMP
    from motor.etapas.montagem import fx as FX
    res = {}
    for i, cor in enumerate(("red", "green", "blue")):
        f = tmp_path / f"{i}.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={cor}:s=108x192:r=30:d=0.6", "-c:v", "libx264", str(f)], check=True)
        res[f"P{i}"] = {"arquivo": str(f)}
    visto = {}
    real = FX.aplicar

    def espia(img, tt, efeitos, hist, viz=None):
        for e in efeitos:
            if e["tipo"] == "gl" and viz:
                q = viz["seguinte" if tt < e["t"] else "anterior"]
                q = q() if callable(q) else q
                visto[round(tt * 30)] = None if q is None else "bgr"[int(np.argmax(q[96, 54]))]
        return real(img, tt, [], hist, viz)
    monkeypatch.setattr(COMP.FX, "aplicar", espia)
    planos = [{"id": f"P{i}", "t0": a, "t1": b} for i, (a, b) in enumerate(((0.0, 0.448), (0.448, 0.9), (0.9, 1.3)))]
    e = {"duracao": 1.3, "formato": {"w": 108, "h": 192, "fps": 30}, "planos": planos, "motion": [], "origem": {"cena_hoje": True, "montagem_hoje": True},
         "fx": [{"tipo": "gl", "t": 0.448, "dur": 0.3, "forca": 1.0, "nome": "chicote"}]}
    COMP.compor(e, res, None, None, tmp_path / "s.mp4", so_video=True, partes=1, nice=0)
    assert visto[13] == "r" and visto[12] == "g", visto



@pytest.mark.parametrize("bloco_ate,fim", [(20.0, 12.6), (12.0, 12.0)])
def test_piada_repetida_e_emendada_fica_o_tempo_de_ler_sem_sair_do_bloco(monkeypatch, bloco_ate, fim):
    """«segura sogra. segura sogra!» e a fala que emenda 0,1 s depois: a letra ficava 0,7 s. Fica 2,6 s, e nunca passa do bloco."""
    r = Resolvedor.__new__(Resolvedor)
    r._pal_filme_memo = None
    pal = [[10.0, 10.3, "segura", "B2"], [10.32, 10.6, "sogra.", "B2"], [10.7, 11.0, "segura", "B2"], [11.02, 11.3, "sogra!", "B2"], [11.35, 11.6, "então", "B2"]]
    monkeypatch.setattr(r, "_palavras_filme", lambda L: pal)
    L = {"duracao": 30.0, "blocos": [{"id": "B2", "t0": 5.0, "t1": bloco_ate}]}
    dita, ate = r._fim_da_resposta(L, 10.0, "SEGURA SOGRA")
    assert dita == 10.32 and ate == pytest.approx(fim)
