"""Itens obrigatórios do pedido (17/12, onda 11, frente A2): o conceito da direção vira uma lista que a conferência COBRA.

Por que existe: o "pulo do gato" do diretor (`conceito`, `alem_do_pedido`) era só texto no EDL. «A janela atrás do Marcos vira
tela com a loja; as palavras ouvidas entram pela concha do fone; as ditas saem do microfone e viram título» podia sair num filme
sem nada disso, e nenhuma checagem barrava. Agora a direção declara `itens_pedido` (o que o pedido exige que apareça) e cada
efeito-assinatura prometido (`blocos[].efeitos`) vira item sozinho. O resolvedor grava a lista em `origem.itens_pedido`, com o
tempo em que o item tem de aparecer (`quando`), o efeito que o realiza (`ref`, o id no EDL) e como verificar no quadro.

A conferência (`qa/pedido_atendido.py`) confere cada item primeiro no EDL (o efeito existe naquele tempo e a montagem o fez) e
depois com o olho de IA (quadros do filme final, sim/não por item). O conserto local (`conserto_local.consertar_itens_pedido`)
tenta pôr o efeito que falta antes de voltar ao diretor.

Função pura, sem dependência do resto do motor (o resolvedor e a conferência importam daqui).
"""
from __future__ import annotations

import re

TIPOS_EFEITO = ("janela_tela", "texto_objeto", "texto_atras")
MAX_ITENS = 10

VERIFICAR_PADRAO = {
    "janela_tela": "a janela, monitor ou parede clara atrás de quem fala mostra OUTRA cena passando (como uma tela), e a pessoa "
                   "continua na frente",
    "texto_objeto": "palavras animadas saindo da boca/microfone (viram título) ou entrando na orelha/concha do fone de quem fala",
    "texto_atras": "título grande ATRÁS de quem fala: a pessoa passa na frente das letras",
}
DESCRICAO_PADRAO = {
    "janela_tela": "a janela atrás de quem fala vira tela",
    "texto_objeto": "palavras que saem do microfone ou entram no fone",
    "texto_atras": "título atrás da pessoa",
}


def _slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9_]+", "_", str(s or "").lower()).strip("_")
    return s[:40] or "item"


def _descricao_efeito(reg: dict) -> str:
    spec = reg.get("spec") or {}
    base = DESCRICAO_PADRAO.get(reg.get("tipo"), str(reg.get("tipo")))
    if reg.get("tipo") == "texto_objeto":
        base = ("palavras entram na concha do fone" if spec.get("sentido") == "entra" else "palavras saem do microfone e viram título")
    txt = spec.get("texto") or reg.get("texto")
    if txt:
        base += f": «{str(txt)[:60]}»"
    if spec.get("momento"):
        base += f" (passa o momento {spec['momento']})"
    return f"{base} (bloco {reg.get('bloco')})"[:200]


def _item_de(reg: dict | None, ident: str, descricao: str, verificar: str | None, efeito: str | None, bloco) -> dict:
    it = {"id": ident, "descricao": descricao[:200], "efeito": efeito, "bloco": bloco,
          "verificar": (verificar or VERIFICAR_PADRAO.get(efeito or "", descricao))[:240]}
    if reg is None:
        it.update(ref=None, quando=None, entrou=None)
        return it
    it["bloco"] = bloco or reg.get("bloco")
    if reg.get("entrou"):
        it.update(ref=reg.get("id"), quando=[reg.get("de"), reg.get("ate")], entrou=True)
        if reg.get("plano"):
            it["plano"] = reg["plano"]
    else:
        it.update(ref=None, quando=None, entrou=False, motivo=str(reg.get("motivo") or "o efeito ficou de fora")[:200])
        if reg.get("de_proposito"):                           # 23/12: o editor trocou a ideia por outra melhor para o filme (a peça de perto)
            it.update(desistido=it["motivo"], de_proposito=True)
    if reg.get("spec"):
        it["spec"] = {k: v for k, v in reg["spec"].items() if v is not None}
    return it


def itens_do_pedido(direcao: dict, rastro: list[dict] | None) -> list[dict]:
    """A lista viva para `origem.itens_pedido`: os itens que a direção declarou (`itens_pedido`) ligados ao efeito que os
    realiza (mesmo tipo e, se dado, mesmo bloco) e, depois, todo efeito-assinatura prometido que nenhum item citou."""
    rastro = [r for r in rastro or [] if isinstance(r, dict) and r.get("tipo") in TIPOS_EFEITO]
    usados: set[int] = set()
    out: list[dict] = []
    vistos: set[str] = set()

    def novo_id(base: str) -> str:
        ident, k = _slug(base), 2
        while ident in vistos:
            ident = f"{_slug(base)[:36]}_{k}"
            k += 1
        vistos.add(ident)
        return ident
    for d in (direcao or {}).get("itens_pedido") or []:
        if not isinstance(d, dict) or not str(d.get("descricao") or "").strip():
            continue
        ef, bloco = d.get("efeito"), d.get("bloco")
        reg = None
        if ef in TIPOS_EFEITO:
            # 18/12: o efeito que o resolvedor COMPLETOU a partir deste item liga a ele primeiro (o bloco do item pode não
            # existir e o efeito ter caído no primeiro bloco com fala)
            marca = {d.get("id"), str(d.get("descricao") or "")[:40]} - {None, ""}
            for i, r in enumerate(rastro):
                if i not in usados and r.get("completado_do_item") in marca and r.get("tipo") == ef:
                    reg = r
                    usados.add(i)
                    break
        if ef in TIPOS_EFEITO and reg is None:
            for i, r in enumerate(rastro):
                if i in usados or r.get("tipo") != ef or (bloco and r.get("bloco") != bloco):
                    continue
                reg = r
                usados.add(i)
                break
        it = _item_de(reg, novo_id(d.get("id") or d.get("descricao")), str(d["descricao"]).strip(), d.get("verificar"),
                      ef if ef in TIPOS_EFEITO else None, bloco)
        if ef in TIPOS_EFEITO and reg is None:
            it.update(entrou=False, motivo="a direção pediu este efeito mas não o pôs em nenhum bloco (blocos[].efeitos)")
        out.append(it)
    for i, r in enumerate(rastro):
        if i in usados:
            continue
        out.append(_item_de(r, novo_id(f"efeito_{r.get('bloco')}_{r.get('tipo')}"), _descricao_efeito(r), None, r.get("tipo"),
                            r.get("bloco")))
    return out[:MAX_ITENS]
