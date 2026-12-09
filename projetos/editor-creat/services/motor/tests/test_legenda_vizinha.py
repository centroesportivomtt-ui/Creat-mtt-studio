"""09/12: a legenda não troca nome legítimo pelo nome da casa quando a vizinha desmente ("Juan Carlos", "civilização suméria")."""
from motor.etapas import resolvedor as R

VOC = [{"de": "juan", "para": "Ruan"}]


def _legenda(palavras):
    fora = R.desmentidas(palavras)
    return [w if k in fora else R.ortografia_da_casa(R.aplicar_vocabulario(w, VOC)) for k, w in enumerate(palavras)]


def test_nome_da_casa_continua_corrigido():
    assert _legenda(["o", "Juan", "filmou", "tudo"]) == ["o", "Ruan", "filmou", "tudo"]
    assert _legenda(["equipamento", "da", "Sumeria"]) == ["equipamento", "da", "Cimerian"]


def test_vizinha_desmente_a_troca():
    assert _legenda(["o", "Juan", "Carlos", "chegou"]) == ["o", "Juan", "Carlos", "chegou"]
    assert _legenda(["em", "San", "Juan,"]) == ["em", "San", "Juan,"]
    assert _legenda(["a", "civilização", "suméria"]) == ["a", "civilização", "suméria"]
    assert _legenda(["a", "Suméria", "antiga"]) == ["a", "Suméria", "antiga"]
