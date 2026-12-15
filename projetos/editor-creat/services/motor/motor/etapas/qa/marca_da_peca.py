"""marca_da_peca (15/12, onda 2 da releitura; decisão do dono): em peça de CLIENTE, 0 aparição da creat.MTT dentro do filme.

Por que existe: nos 108 EDLs do ar a logo do fecho era a da creat em 108, o @ era @creat.mtt em 101 e o gancho trazia
"// creat.MTT" em 90 de 95, inclusive no comunicado da loja de motos e no Reel do Super Kal (v7: sobrelinha da casa, chip
«Marcos · creat.MTT», transição aba71 e fecho com a logo e o @ da creat). A conferência não via isso: a única regra de marca
(c_arroba_fecho) mandava o contrário, pôr o @ da casa no fecho.

O que conta (motor/marca.py, `ocorrencias_da_casa`): texto, @ e logo da creat nas camadas do kit, nas logos conferidas e na
transição aba71 (a etiqueta Aba 71), E o que o kit desenharia sozinho por padrão (fecho sem `logo` vira a logo da creat, chip
sem `aba: false` leva o monograma "c.", fecho2 sem @ escreve @creat.mtt). A legenda (palavra dita) não segura: vira aviso para
a direção trocar a fala, porque a legenda nunca apaga o que foi dito.

Peça de cliente sem logo vetorial também segura (revisão de 15/12, decisão do dono: o editor para e pede o arquivo).

Dona do EDL: `origem.marca.dona` (gravada pelo resolvedor desde 15/12); EDL antigo pelos textos de tela (cliente conhecido).
Peça da casa: passa sem conferir (a creat é a dona). Roda também dentro de `regra_memoria` pela checagem c_marca_da_peca da
memória (executor 'edl'); este módulo é a mesma régua como checagem própria do QA.
"""
from motor import marca as MARCA

ID, BLOQUEIA = "marca_da_peca", True


def aviso_sem_logo(edl: dict) -> str | None:
    """A frase do resolvedor quando a peça é de cliente e a marca dele não tem vetor (o editor não inventa logo)."""
    for r in ((edl.get("qa") or {}).get("riscos") or []) + ((edl.get("origem") or {}).get("avisos") or []):
        if isinstance(r, str) and MARCA.AVISO_SEM_LOGO in r:
            return r
    return None


def conferir_edl(edl: dict) -> dict:
    """A régua no EDL, sem vídeo (a montagem e a prova usam direto)."""
    dona = MARCA.dona_do_edl(edl)
    if dona != MARCA.CLIENTE:
        return {"ok": True, "valor": {"dona": dona, "tela": 0, "fala": 0}, "detalhe": "peça da creat.MTT: a marca da casa é a do filme"}
    oc = MARCA.ocorrencias_da_casa(edl)
    nome = ((edl.get("origem") or {}).get("marca") or {}).get("nome") or "cliente"
    ok = not oc["tela"]
    det = (f"peça de {nome}: nenhuma aparição da creat.MTT na tela" if ok else
           f"peça de {nome} com a creat.MTT dentro ({len(oc['tela'])}): " + "; ".join(f"{x['onde']}: {x['o_que']}" for x in oc["tela"][:6]))
    if oc["fala"]:
        det += f"; aviso: a fala cita a creat.MTT {len(oc['fala'])} vez(es) (a direção deve trocar a fala)"
    out = {"ok": ok, "valor": {"dona": dona, "tela": len(oc["tela"]), "fala": len(oc["fala"]),
                               "onde": [x["onde"] for x in oc["tela"][:20]]}, "detalhe": det}
    aviso = aviso_sem_logo(edl)
    if aviso:
        # 15/12 (revisão da onda 2; decisão do dono: «sem logo vetorial do cliente, o editor para e pede o arquivo»): segura.
        # A direção já para antes de montar (direcao.rodar); isto pega o EDL que chegou por outro caminho.
        out["ok"] = False
        out["aviso"] = aviso
        out["detalhe"] += f". Segurado: {aviso}"
    return out


def checar(c):
    return conferir_edl(c.edl)
