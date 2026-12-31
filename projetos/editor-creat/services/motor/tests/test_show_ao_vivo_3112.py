"""31/12/2026 (prova do cantor na formatura): o filme de um show toca o show. A voz do cantor saía trocada por música do banco."""
from __future__ import annotations

import copy
import pathlib
import subprocess
import types

import numpy as np
import pytest

from motor.etapas import resolvedor, show as SHOW
from motor.memoria.loja import Loja
from test_sem_fala import DIRECAO, _analise

SR = 48000


def _m(mid, t0, t1, desc, nota=4, energia=4, **k):
    return {"id": mid, "t0": t0, "t1": t1, "tipo": "fala_evento", "nota": nota, "desc": desc, "emocao": f"alegria·energia {energia}", **k}


def _cat(momentos, dur=40.0, extra=()):
    c = lambda cid, d, ms: {"id": cid, "arquivo": f"a_{cid}", "nome": f"{cid}.mp4", "dur": d, "ambientes": ["neutro"], "falas": [], "momentos": ms}      # noqa: E731
    return {"versao": "1", "projeto": "p_sh", "orcamento": {"tokens_estimados": 1, "limite": 15000}, "clipes": [c("C01", dur, momentos), *(c(*x) for x in extra)]}


SHOW_CAT = [_m("M01.1", 0, 10, "Cantora canta de costas", 3, 2, fala_de="cantora"), _m("M01.2", 10, 26, "Cantor canta o refrão com o braço erguido", 5, 5, fala_de="cantor"),
            _m("M01.3", 26, 34, "Cantor canta e dança", 4, 4, fala_de="cantor"), _m("M01.4", 34, 40, "Cantor fala com a plateia e agradece", 4, 4, fala_de="cantor")]


@pytest.mark.parametrize("momentos,pedido,e_show", [
    (SHOW_CAT, "", True),
    (SHOW_CAT, "coloca uma música animada por cima", False),
    (SHOW_CAT, "faz um reels do show", True),
    ([_m("M1", 0, 20, "Apresentador fala da oferta de carne"), _m("M2", 20, 24, "Cliente canta parabéns")], "", False),
    ([_m("M1", 0, 20, "Galo cantando ao vivo no sítio")], "", False),
    ([_m("M1", 0, 20, "Palestrante discursa ao vivo no palco")], "", False),
])
def test_so_e_show_quando_quase_tudo_e_alguem_cantando(momentos, pedido, e_show):
    assert bool(SHOW.achar(_cat(momentos), {"texto": pedido})) is e_show


def _direcao(alvo=12.0, falas=False):
    d = copy.deepcopy(DIRECAO)
    d.update(duracao_alvo=alvo, trilha={"id": "t_virada", "clima": "viagem", "curva": [2, 5, 4], "drop_em": "B2"})
    if falas:
        d.pop("sem_fala")
        d["blocos"][0]["falas"] = [{"id": "F01.1"}]
    return d


def _resolver(cat, d=None, chaves=None, **kw):
    an = []
    for c in cat["clipes"]:
        a = _analise("C01", (chaves or {}).get(c["id"], f"/x/{c['id']}.mp4"), c["dur"])
        a["arquivo"]["id"] = c["arquivo"]
        an.append(a)
    return resolvedor.resolver(d or _direcao(), cat, an, Loja().modelo("evento-reel"), [{"id": "t_virada", "bpm": 120.0, "fase": 0.0, "dur": 60.0, "chave": "biblioteca/trilhas/x.wav"}],
                               **{"cena_hoje": True, "pedido": {"texto": ""}, **kw})


def test_o_som_e_a_imagem_andam_juntos_e_a_musica_do_banco_nao_entra():
    e = _resolver(_cat(SHOW_CAT))
    ini = e["trilha"]["show"]["ini"]
    assert e["trilha"]["chave"] == "/x/C01.mp4" and e["trilha"]["emendas"] == [[0.0, ini, ini + e["duracao"], 0.05]]
    assert e["planos"] and all(p["vel"] == 1.0 and p["s0"] == pytest.approx(ini + p["t0"], abs=1e-3) for p in e["planos"])
    assert not e["sfx"] and not e["fx"] and all(p["som_direto_db"] is None for p in e["planos"])
    assert 9.9 <= ini <= 22.1                                       # o cantor no refrão: nem a cantora de costas nem o agradecimento
    assert e["planos"][0]["t0"] == 0 and e["planos"][-1]["t1"] == e["duracao"]


def test_letra_de_musica_nao_vira_fala_do_filme():
    cat = _cat(SHOW_CAT)
    cat["clipes"][0]["falas"] = [{"id": "F01.1", "t0": 12.0, "t1": 16.0, "texto": "foi o beijo que a morena me deu", "energia": 0.9, "falante": None}]
    e = _resolver(cat, _direcao(falas=True))
    assert not e["voz"] and not e["legendas"]["palavras"] and e["origem"]["modo"] == "show"


def test_o_dono_que_escolhe_a_musica_e_o_filme_antigo_ficam_como_eram():
    assert "show" not in _resolver(_cat(SHOW_CAT), trilha_do_dono=True)["trilha"]
    assert "show" not in _resolver(_cat(SHOW_CAT), cena_hoje=False)["trilha"]


def test_o_apoio_nao_mostra_boca_fechada_de_quem_esta_cantando():
    outro = ("C02", 12.0, [_m("M02.1", 0, 4, "Cantor dança calado"), _m("M02.2", 4, 9, "Tecladista toca o solo", 4, 3)])
    e = _resolver(_cat(SHOW_CAT, extra=[outro]), _direcao(24.0))
    fora = [p for p in e["planos"] if p["fonte"].startswith("C02")]
    assert len(fora) == 1 and 4.0 <= fora[0]["s0"] and fora[0]["s0"] + fora[0]["t1"] - fora[0]["t0"] <= 9.0
    ini = e["trilha"]["show"]["ini"]
    assert all(p["s0"] == pytest.approx(ini + p["t0"], abs=1e-3) for p in e["planos"] if p not in fora)      # depois do apoio a boca volta casada
    assert fora[0]["t0"] >= SHOW.APOIO_A_CADA_S


def test_os_cortes_caem_no_ataque_e_nao_sobra_retalho():
    ats = [(k * 0.5, 9.0 if k % 2 == 0 else 1.0) for k in range(60)]
    ts = SHOW.cortes([_m("M", 0, 60, "canta", 5, 5)], 0.0, 20.0, ats)
    assert ts and all(t % 1.0 == 0 for t in ts) and all(b - a >= 1.4 for a, b in zip([0, *ts], [*ts, 20.0]))


def test_a_montagem_toca_o_som_da_gravacao_no_lugar_certo(tmp_path):
    """O som do filme é o do vídeo, do instante escolhido, sem deslizar nem mudar de volume no meio."""
    from motor.etapas.montagem import trilha as TR
    v = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=64x64:r=30:d=6", "-f", "lavfi", "-i",
                    "aevalsrc='if(between(t,3,3.2),0.8*sin(2*PI*440*t),0.02*sin(2*PI*440*t))':d=6:s=48000", "-shortest", "-c:v", "libx264", "-c:a", "aac", str(v)], check=True)
    edl = {"duracao": 4.0, "origem": {"ritmo_onda4": True}, "blocos": [{"id": "B1", "t0": 0, "t1": 2, "intensidade": 1, "funcao": "gancho"}, {"id": "B2", "t0": 2, "t1": 4, "intensidade": 5, "funcao": "climax"}],
           "trilha": {"chave": "x", "emendas": [[0.0, 1.5, 5.5, 0.05]], "show": {"clipe": "C01", "ini": 1.5}}}
    x, rel = TR.montar_trilha(edl, pathlib.Path(v))
    alto = np.flatnonzero(np.abs(x[:, 0]) > 0.4)
    assert abs(alto[0] / SR - 1.5) < 0.03 and "emendas_novas" not in rel


def test_a_edicao_externa_leva_o_som_do_show():
    from motor.api import editavel
    assert editavel._chave_ok("p_abcd1234", "trilha", "entrada/p_abcd1234/a001.mov", set()) == "entrada/p_abcd1234/a001.mov"
    assert editavel._chave_ok("p_abcd1234", "trilha", "entrada/p_outro123/a001.mov", set()) is None


# ---------------------------------------------------------------- revisão de 31/12: o modo show errava para os dois lados
@pytest.mark.parametrize("texto,outra", [
    ("não coloca música por cima da voz dele", False), ("usa a música do show", False), ("não troca a música", False), ("quero a música original", False),
    ("sem música de fundo", False), ("tira a música de fundo", False), ("deixa o som dele, sem trilha", False), ("quero a música que ele canta", False),
    ("edita o vídeo do cantor", False), ("coloca uma música animada por cima", True), ("troca a música", True), ("quero outra música", True),
    ("não gostei. troca a música", True), ("coloca uma trilha sonora épica", True), ("troca a música. não, volta a música do show", False),
    ("usa essa música", False), ("quero a música inteira", False), ("usa a música toda", False), ("coloca a música do começo", False),
    ("quero a música que está tocando", False), ("não troca a música do show por outra", False),
    ("troca a música do show por outra", True), ("tira o som original e põe uma música animada", True), ("substitui a voz dele por uma música", True),
])
def test_pedir_para_manter_o_som_nao_e_pedir_outra_musica(texto, outra):
    assert SHOW.quer_outra_musica(texto) is outra
    assert bool(SHOW.achar(_cat(SHOW_CAT), {"texto": "edita", "_ajustes_do_dono": [texto]})) is not outra


@pytest.mark.parametrize("momentos", [
    [_m("M1", 0, 20, "Cantor explica para a câmera como foi o show")],
    [_m("M1", 0, 20, "Cantora dá depoimento sentada no camarim")],
    [_m("M1", 0, 20, "Dono do bar fala da promoção com banda ao fundo")],
    [_m("M1", 0, 12, "Cantor convida o público para o show ao vivo"), _m("M2", 12, 20, "Cantor canta um trecho no violão")],
    [_m("M1", 0, 40, "Alunos cantam no palco"), _m("M2", 40, 60, "Diretora fala com os pais no microfone")],
    [_m("M1", 0, 20, "Cantor explica como canta o refrão")],
    [_m("M1", 0, 20, "Dono do bar fala que sábado a banda canta")],
    [_m("M1", 0, 20, "Locutor anuncia que a cantora canta")],
    [_m("M1", 0, 20, "Mulher relata que o cantor cantou")],
    [_m("M1", 0, 20, "Noiva comenta como a banda cantou")],
    [_m("M1", 0, 20, "Homem no bar, a banda canta sábado", som="fala do homem")],
    [_m("M1", 0, 20, "Apresentadora fala no palco enquanto a banda canta ao fundo")],
    [_m("M1", 0, 20, "Vendedor atende o cliente, cantora canta ao fundo na loja")],
    [_m("M1", 0, 20, "Dono empolgado: sábado a banda canta", som="homem falando")],
    [_m("M1", 0, 20, "Homem interpreta um cliente indeciso")],
])
def test_video_falado_nunca_vira_show(momentos):
    assert SHOW.achar(_cat(momentos, 60.0), {}) is None


def test_clipes_curtos_seguem_o_caminho_de_sempre_em_vez_de_falhar():
    outros = [(f"C0{k}", 6.5, [_m(f"M0{k}.1", 0, 6.5, "Cantor canta o refrão", 5, 5)]) for k in range(2, 6)]
    e = _resolver(_cat([_m("M01.1", 0, 6.5, "Cantor canta o refrão", 5, 5)], 6.5, outros), _direcao(20.0))
    assert not e["trilha"].get("show") and any("passagem contínua" in a for a in e["origem"]["avisos"])


def test_conserto_mantem_o_som_que_o_filme_ja_tinha():
    com_musica = {"chave": "biblioteca/trilhas/x.wav"}
    assert "show" not in _resolver(_cat(SHOW_CAT), musica_anterior=com_musica)["trilha"]
    assert _resolver(_cat(SHOW_CAT), musica_anterior={"chave": "/x/C01.mp4", "show": {"ini": 1}})["trilha"]["show"]


def test_sem_musica_num_show_esta_atendido_e_nao_deixa_o_filme_mudo():
    from motor import pedido as PED
    from motor.etapas import ajuste_direto as AD
    e = _resolver(_cat(SHOW_CAT))
    assert PED.assinatura(e)["show"]
    assert PED.atende({"id": "sem_musica"}, e) is True
    chave = e["trilha"]["chave"]
    AD.aplicar_no_edl(e, {"sem_trilha": True})
    assert e["trilha"]["chave"] == chave
    with pytest.raises(AD.NaoDireto):
        AD.aplicar(_direcao(), [{"op": "tirar_trilha"}], edl_ant=e, catalogo=_cat(SHOW_CAT), pedido="tira a música")


def test_audio_que_comeca_depois_do_video_fica_no_relogio_da_imagem(tmp_path):
    from motor.etapas.montagem import trilha as TR
    v, w = tmp_path / "v.mp4", tmp_path / "atraso.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=64x64:r=30:d=6", "-c:v", "libx264", str(v)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(v), "-itsoffset", "0.48", "-f", "lavfi", "-i",
                    "aevalsrc='if(between(t,2,2.2),0.8*sin(2*PI*440*t),0)':d=5:s=48000", "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", str(w)], check=True)
    x = TR.ler_trilha(w)
    assert abs(np.flatnonzero(np.abs(x[:, 0]) > 0.4)[0] / SR - 2.48) < 0.03
    assert len(TR.ler_trilha(w, 3.0)) == pytest.approx(3.0 * SR, abs=2000)


@pytest.mark.parametrize("momentos", [
    [_m("M1", 0, 20, "Cantor canta no palco"), _m("M2", 20, 30, "Solo de teclado ao vivo", som="teclado, conversas ao fundo")],
    [_m("M1", 0, 20, "Vocalista se apresenta no palco"), _m("M2", 20, 30, "Cantora interpreta a canção")],
    [_m("M1", 0, 20, "Cantor canta no microfone com a banda ao fundo")],
    [_m("M1", 0, 20, "Cantor canta com o show de luzes ao fundo")],
    [_m("M1", 0, 20, "Cantor canta no palco", som="banda e gente falando")],
    [_m("M1", 0, 20, "Público conversando enquanto o cantor canta")],
    [_m("M1", 0, 20, "Cantor interpreta um clássico no palco")],
])
def test_show_com_plateia_conversando_ou_sem_o_verbo_cantar_continua_show(momentos):
    assert SHOW.achar(_cat(momentos), {})


def test_o_apoio_nunca_deixa_um_clarao_de_quem_canta():
    for e in [x / 20 for x in range(10, 120)]:
        for tem in (1.7, 2.0, 2.4, 5.0):
            d = SHOW._dur_do_apoio(e, tem)
            assert d is None or (1.6 - 1e-9 <= d <= min(2.6, tem) + 1e-9 and (abs(e - d) < 1e-9 or e - d >= 1.0 - 1e-9))


def test_ajuste_de_show_entregue_antes_nao_muda_os_cortes():
    novo = _resolver(_cat(SHOW_CAT))
    assert novo["trilha"]["show"]["ritmo"] == 2
    antigo = _resolver(_cat(SHOW_CAT), musica_anterior={"chave": "/x/C01.mp4", "show": {"clipe": "C01", "ini": 10.0}})
    assert "ritmo" not in antigo["trilha"]["show"] and len(antigo["planos"]) < len(novo["planos"])
    de_novo = _resolver(_cat(SHOW_CAT), musica_anterior=novo["trilha"])
    assert [(p["t0"], p["t1"]) for p in de_novo["planos"]] == [(p["t0"], p["t1"]) for p in novo["planos"]]
