"""09/12 (teste do modo ULTRA no ar): plano de cobertura nunca passa do fim da gravação. Antes o "sem buraco" estendia o plano
além da fonte: imagem congelada e som direto num trecho que não existe (a conferência reprovava toda versão em voz_externa)."""
import pytest
from b_sintetico import TRILHAS, analise, direcao

from motor.etapas import catalogo, resolvedor
from motor.memoria.loja import Loja


@pytest.fixture()
def r():
    an = analise(dur=30.0)
    cat, _ = catalogo.montar([an], {}, "p_t")
    rv = resolvedor.Resolvedor(direcao(), cat, {an["arquivo"]["id"]: an}, Loja().modelo("evento-reel"), TRILHAS)
    rv.cid = cat["clipes"][0]["id"]
    return rv


def _cob(r, s0, dur, m0, som=-20):
    return {"_clipe": r.cid, "_cob": True, "_m0": m0, "t0": 10.0, "t1": 10.0 + dur, "s0": s0, "vel": 1.0, "som_direto_db": som,
            "estab": "nao", "desfocar": []}


def _fim(p):
    return p["s0"] + (p["t1"] - p["t0"]) * p["vel"]


def test_cobertura_que_passa_do_fim_comeca_mais_cedo_e_mantem_o_som(r):
    p = _cob(r, 27.0, 5.0, 25.0)
    r._cabe_na_fonte([p])
    assert _fim(p) <= 30.0 - resolvedor.MARGEM_FIM_FONTE + 1e-6
    assert p["s0"] < 27.0 and p["vel"] == 1.0 and p["som_direto_db"] == -20   # só recuou: velocidade e som intactos


def test_gravacao_curta_demais_fica_sem_som_direto_e_avisa(r):
    p = _cob(r, 28.0, 5.0, 28.0)
    antes = len(r.avisos)
    r._cabe_na_fonte([p])
    assert p["som_direto_db"] is None                      # o que a conferência não consegue ouvir não entra na mixagem
    assert p["s0"] >= 27.0 - 1e-6                         # recua no máximo 1 s para antes do momento escolhido
    assert any("segura o último quadro" in a for a in r.avisos[antes:])


def test_plano_que_cabe_nao_muda(r):
    p = _cob(r, 14.0, 3.0, 14.0)
    copia = dict(p)
    r._cabe_na_fonte([p])
    assert {k: p[k] for k in ("s0", "vel", "som_direto_db")} == {k: copia[k] for k in ("s0", "vel", "som_direto_db")}


def test_plano_de_fala_nao_muda_de_lugar(r):
    p = {"_clipe": r.cid, "t0": 0.0, "t1": 6.0, "s0": 26.0, "vel": 1.0, "som_direto_db": None}
    r._cabe_na_fonte([p])
    assert p["s0"] == 26.0 and p["vel"] == 1.0            # a imagem acompanha a voz: não sai do lugar


def test_fonte_partida_em_trechos_nao_recua_para_antes_do_trecho(r):
    """Revisão de 09/12: em fonte com trechos, o recuo não pode passar do início do trecho (o render leria antes do arquivo)."""
    an = r.an[r.clipe[r.cid]["arquivo"]]
    an.setdefault("derivados", {})["trechos"] = [{"ini": 0.0, "fim": 10.0}, {"ini": 10.0, "fim": 14.0}]
    p = _cob(r, 12.5, 3.0, 10.3)
    p["fonte"] = r.fonte_de(r.cid, 12.5)
    p["enquadre"] = [[0, 1.0, 0.5, 0.45], [1, 1.02, 0.5, 0.45]]
    r._cabe_na_fonte([p])
    assert p["s0"] >= 10.0 - 1e-6                         # dentro do segundo trecho
    assert p["fonte"] == r.fonte_de(r.cid, p["s0"]) and p["fonte"].endswith("_1")
    assert len(p["enquadre"]) == 2 and p["enquadre"][1][1] == 1.02   # zoom e push preservados; só o centro é refeito
