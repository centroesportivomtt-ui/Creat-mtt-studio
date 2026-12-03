"""02/12: `legendas.y_trechos` muda a altura só das páginas que caem no trecho."""
from motor.etapas.montagem.overlay import _y_trecho


def test_y_trecho_troca_so_dentro_do_trecho():
    lg = {"y": 0.78, "y_trechos": [[21.9, 24.4, 0.3]]}
    assert _y_trecho(lg, 22.0, 23.0, 0.78) == 0.3
    assert _y_trecho(lg, 24.2, 25.4, 0.78) == 0.78          # só 0,2 s de 1,2 s dentro: fica no padrão
    assert _y_trecho({"y": 0.78}, 22.0, 23.0, 0.78) == 0.78
