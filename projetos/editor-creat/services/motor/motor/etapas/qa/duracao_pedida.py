"""19/12 (prova 11): o filme longe da duração que o dono pediu avisa com o porquê (não segura; ver etapas/duracao_pedida.py)."""
from motor.etapas import duracao_pedida as DP

ID, BLOQUEIA = "duracao_pedida", False


def checar(c):
    return DP.checar(c)
