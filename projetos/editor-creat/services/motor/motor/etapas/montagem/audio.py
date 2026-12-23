"""O ÁUDIO do filme, numa função só (16/12, onda 8): quem monta o som é `montar_audio`, e quem deixa o EDL pronto para o som é
`preparar_som`. A MONTAGEM (`montagem._montar` e `montagem.etapa_montagem`) e o PORTÃO (`etapas/prevoo.py`) chamam estas mesmas
funções: não existe mais a sequência espelhada.

Por que existe: o portão da onda 7 monta só o áudio antes do render para julgar as checagens de áudio da conferência. Ele repetia
a sequência de `_montar.audio()` (uma função interna, que não dava para chamar de fora) e a de `etapa_montagem` (cortes, voz
sobreposta, sincronia), e não preparava os sons reais (só lia o cache): na 1a tentativa de um filme com som real, o áudio que o
portão julgava não era o do filme. Risco declarado no fecho da onda 7. Agora:

- `preparar_som(edl, fontes, cfg)`: os passos da etapa de montagem que mexem na VOZ e no som direto, na mesma ordem (cortes pelo
  som, voz sobreposta separada, sincronia das câmeras). A montagem passa `passo_cortes` (o passo da mesa ao vivo); o portão, não.
- `preparar_sons_reais(edl, cfg)`: a busca dos sons reais do banco (a rede só é usada aqui, e é grátis: archive.org). Falhou: o
  filme segue sem eles, com o motivo no relatório (como a montagem sempre fez).
- `montar_audio(edl, fontes, cfg, pasta)`: voz, trilha e faixas, efeitos, sons reais do cache e o mix (mix.wav + stems).

Nada aqui chama serviço pago. A revisão de fatos (paga, com cache por conteúdo) continua na montagem; o portão só reaproveita a
resposta que já está no cache (`prevoo.fatos_do_cache`): ela não muda o som, só o texto da legenda e dos cartões."""
from __future__ import annotations

import contextlib
import copy
import os
import pathlib
import shutil

import numpy as np

from motor.etapas import ErroDefinitivo
from motor.etapas.montagem import cortes as CORTES
from motor.etapas.montagem import mix as MIX
from motor.etapas.montagem import reais as REAIS
from motor.etapas.montagem import trilha as TR
from motor.etapas.montagem import voz as VZ
from motor.etapas.montagem.comum import SR

FERRAMENTA_CORTES = "régua de fala do editor (envelope do áudio da fonte, sem modelo)"


def preparar_som(edl: dict, fontes, cfg=None, *, passo_cortes=None, sincronizar=None) -> dict:
    """O EDL como a montagem vai usá-lo no ÁUDIO, ajustado NO LUGAR: corte de fala pelo som (`cortes.ajustar_edl`: só a ponta que a
    conferência reprovaria muda; a marca em origem.cortes_audio faz a segunda passada não mexer em nada), nenhuma peça de voz por
    cima de outra (`cortes.separar_sobrepostas`) e a sincronia das câmeras no diálogo (`sincronizar`, por padrão a da montagem).
    `passo_cortes`: função sem argumentos que devolve o passo da mesa ao vivo (a montagem passa `passos.passo("montagem.cortes",
    ...)`); sem ela, nada é emitido. -> {"cortes": relatório do ajuste, "sobrepostas": relatório, "sincronia": relatório ou None}."""
    with (passo_cortes() if passo_cortes is not None else contextlib.nullcontext()) as ps:
        # 16/12 (fecho da onda 8, achado do revisor): a ponta que o resolvedor ou o conserto tirou de cima de fala de OUTRA
        # pessoa (origem.pontas_firmes) não volta para lá. O ajuste pelo som não sabe de quem é a fala seguinte e «deixava a
        # frase terminar» por cima dela (Super Kal, B10.0.1: 56,33 -> 57,13 s, e o portão segurava a mesma ponta de novo). Se
        # ele levar uma ponta firme para fora, os cortes são refeitos a partir do EDL de antes com ela FORÇADA no ponto firme
        # (as outras pontas são ajustadas como sempre). Vale igual na montagem e no portão: a função é a mesma.
        firmes, antes = {}, None
        try:
            from motor.etapas import conserto_local as _CL
            firmes = _CL.pontas_firmes(edl)
            antes = copy.deepcopy(edl) if firmes else None
        except Exception:  # noqa: BLE001 - a guarda nunca derruba a montagem: o portão mede a fala alheia de novo
            firmes, antes = {}, None
        rel_ct = CORTES.ajustar_edl(edl, fontes, cfg)
        if firmes and antes is not None:
            try:
                andou = _CL.ponta_firme_andou(edl, firmes)
                if andou:
                    edl.clear()
                    edl.update(antes)
                    rel_ct = CORTES.ajustar_edl(edl, fontes, cfg, forcar=firmes)
                    rel_ct["refirmadas"] = andou
            except Exception:  # noqa: BLE001
                pass
        # 01/12: nenhuma peça de voz por cima de outra no filme (somaria a voz em dobro); a que nasceu sobreposta é empurrada
        rel_sb = CORTES.separar_sobrepostas(edl)
        CORTES.tirar_repetidos(edl)
        CORTES.acertar_transicoes(edl)
        if ps is not None:
            ps.anotar(mexidas=rel_ct.get("mexidas"), juntadas=rel_ct.get("juntadas"),
                      sobrepostas=len(rel_sb["sobrepostas"]) or None).achou(CORTES.achado(rel_ct) + (
                          f"; {len(rel_sb['sobrepostas'])} peça(s) de voz sobreposta(s) separada(s)" if rel_sb["sobrepostas"] else ""))
    if sincronizar is None:
        from motor.etapas import montagem as M
        sincronizar = M._sincronizar
    return {"cortes": rel_ct, "sobrepostas": rel_sb, "sincronia": sincronizar(edl, fontes, cfg)}


def sons_reais_que_faltaram(edl: dict, e: Exception) -> dict:
    """O relatório de `sons_reais.preparar` quando a preparação quebra: tudo pendente, nada entra (o filme sai sem os sons reais)."""
    from motor import sons_reais as SONS
    return {"itens": [], "faltaram": [{"id": it["id"], "desc": it["desc"], "motivo": f"preparação quebrou ({type(e).__name__})", "pendente": True}
                                      for it in edl["sons_reais"]], "pendentes": len(edl["sons_reais"]), "avisos": [], "licenca": SONS.LICENCA}


def preparar_sons_reais(edl: dict, cfg) -> dict | None:
    """Som real (M6): a rede só é usada AQUI, antes de montar o áudio; depois, `montar_audio` lê só o cache. Sem `sons_reais` no
    EDL: None. Nada dos sons reais derruba quem chama: preparação que quebra devolve o relatório com tudo pendente."""
    if not edl.get("sons_reais"):
        return None
    from motor import sons_reais as SONS
    try:
        return SONS.preparar(edl, cfg)
    except Exception as e:  # noqa: BLE001 - nada dos sons reais derruba a montagem nem o portão
        return sons_reais_que_faltaram(edl, e)


def preparar_efeitos(edl: dict, cfg) -> dict | None:
    """22/12: as gravações dos efeitos (`sfx[].real`, motor/sfx_gravados.py) vão para o cache antes do áudio. A rede só é usada
    aqui (archive.org, grátis). Nunca levanta: o que não veio toca a reserva (o som do kit) e fica escrito no relatório."""
    from motor import sfx_gravados as SFXG
    if not any(c.get("real") for c in edl.get("sfx") or []) and not any(p.get("origem") == "apoio" for p in edl.get("planos") or []):
        return None
    try:
        return SFXG.preparar(edl, cfg)
    except Exception as e:  # noqa: BLE001
        return {"pedidos": 0, "baixados": 0, "faltaram": [], "erro": f"{type(e).__name__}: {str(e)[:120]}"}


def montar_audio(edl: dict, fontes, cfg, pasta, *, cronometro=None) -> dict:
    """A ÚNICA função que monta o áudio do filme: voz (`voz.montar_voz`), trilha e faixas (`trilha.montar_trilha`), efeitos
    (`trilha.montar_sfx`), sons reais só do cache (`sons_reais.carregar` + `reais.pista`) e o mix (`mix.mixar`, que grava
    <pasta>/audio/mix.wav e os stems). `cronometro(nome, fn, *a, **k)`: o cronômetro da montagem (tempos por parte no
    relatório); sem ele, só roda. -> o relatório do áudio ({"voz", "trilha", "sfx"[, "reais"], "mix", "stems", "lufs", ...})."""
    pasta = pathlib.Path(pasta)
    if cronometro is None:
        def cronometro(_nome, fn, *a, **k):
            return fn(*a, **k)
    voz, rel_voz = cronometro("voz", VZ.montar_voz, edl, fontes, pasta / "tmp_audio", cfg)
    chave_tr = (edl.get("trilha") or {}).get("chave")
    arq_tr = fontes.arquivo_qualquer(chave_tr) if chave_tr else None
    if arq_tr is not None and not pathlib.Path(arq_tr).exists():
        raise ErroDefinitivo(f"trilha não encontrada: {chave_tr}")
    arquivos = {}
    for f in (edl.get("trilha") or {}).get("faixas") or []:   # filme com 2 ou 3 músicas (M4): cada uma pela sua chave
        a = fontes.arquivo_qualquer(f["chave"])
        if not pathlib.Path(a).exists():
            raise ErroDefinitivo(f"trilha não encontrada: {f['chave']}")
        arquivos[f["chave"]] = a
    trilha, rel_tr = cronometro("trilha", TR.montar_trilha, edl, arq_tr, arquivos)
    from motor import biblioteca as BIB
    apoio = np.zeros((int(round(edl["duracao"] * SR)), 2), np.float32) if any((c.get("real") or {}).get("agudo") for c in edl.get("sfx") or []) else None
    sfx, rel_sfx = TR.montar_sfx(edl, getattr(cfg, "som", "") or os.environ.get("MK_SOM") or str(BIB.pasta_sfx(cfg)), cfg, apoio)
    pista, rel_reais = None, None
    if edl.get("sons_reais"):                           # som real (M6): só o que já está no cache, nunca a rede
        from motor import sons_reais as SONS
        try:
            carregados = SONS.carregar(edl, cfg)
        except Exception as e:  # noqa: BLE001 - cache ilegível não derruba o filme: sai sem os sons reais
            carregados, rel_reais = [], {"sons": [], "erro": f"{type(e).__name__}: {str(e)[:120]}"}
        if carregados:
            try:
                pista, rel_reais = REAIS.pista(edl, carregados, int(round(edl["duracao"] * SR)))
            except Exception as e:  # noqa: BLE001 - conta que quebra na pista não derruba o áudio: sai sem os sons reais
                pista, rel_reais = None, {"sons": [], "erro": f"{type(e).__name__}: {str(e)[:120]}"}
        rel_reais = rel_reais or {"sons": []}
    rel_mix = cronometro("mix", MIX.mixar, edl, voz, trilha, sfx, fontes, pasta / "audio", cfg, reais=pista, apoio=apoio,
                        limpeza={r["id"]: r.get("limpeza_abaixa_db", 0.0) for r in rel_voz})
    shutil.rmtree(pasta / "tmp_audio", ignore_errors=True)
    return {"voz": rel_voz, "trilha": rel_tr, "sfx": rel_sfx, **({"reais": rel_reais} if rel_reais is not None else {}), **rel_mix}

