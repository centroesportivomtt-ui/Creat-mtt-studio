"""Reserva da janela_tela (18/12): quando o detector de cor/borda não acha a janela no plano, o olho de IA (Claude ou Gemini,
os mesmos provedores da conferência) diz os 4 cantos UMA vez por fonte e tempo. Custo previsto antes, teto por pergunta
(EDITOR_JANELA_TETO_USD, padrão US$ 0,02), gasto registrado no livro, resposta guardada em `dados/cache/olho/janela_*.json`
(a próxima versão do mesmo plano não paga de novo; o "não tem janela" também fica guardado).

`completar_regioes(edl, planos_res, cfg)` roda na montagem, DEPOIS dos planos e ANTES da composição: para cada janela_tela
sem região, tira 3 quadros do clipe do plano anfitrião, tenta o detector estável e pergunta à visão (ela confirma o que o
detector achou ou diz os cantos). A região da visão entra no efeito (`quad`, `regiao_origem`), e a composição usa como se a
direção tivesse dado. Sem a confirmação dela a região lisa não vira tela: o vídeo abre no cartão.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import time

import cv2
import numpy as np

from motor.etapas.montagem import efeitos as EFE

VERSAO = "jv1"
LARGURA = 512

SISTEMA = ("Você localiza, num quadro de vídeo vertical, a JANELA, monitor, TV, quadro ou painel retangular que fica ATRÁS da "
           "pessoa (no fundo da cena), para trocar o que aparece nela por outra imagem. Responda com os 4 cantos da região "
           "visível do vidro/tela, em frações da largura e da altura do quadro (0 a 1, origem no canto superior esquerdo), "
           "na ordem: superior esquerdo, superior direito, inferior direito, inferior esquerdo. Se a pessoa cobre parte da "
           "janela, dê os cantos da janela inteira (por trás dela). Se não houver janela/tela retangular no fundo, achou=false.")

ESQUEMA = {"type": "object", "additionalProperties": False, "required": ["achou", "cantos", "confianca"],
           "properties": {"achou": {"type": "boolean"},
                          "cantos": {"type": "array", "maxItems": 4,
                                     "items": {"type": "array", "minItems": 2, "maxItems": 2, "items": {"type": "number"}}},
                          "confianca": {"type": "number"}}}


def _cache(cfg, chave: str) -> pathlib.Path:
    return pathlib.Path(cfg.dados) / "cache" / "olho" / f"janela_{chave}.{VERSAO}.json"


def chave_de(fonte: str | None, t_fonte: float, projeto: str | None = None) -> str:
    """Uma pergunta por projeto, fonte e tempo (décimo de segundo): o mesmo plano em outra versão reaproveita a resposta. 23/12: sem o
    projeto, a resposta do C01 de um cliente confirmava (ou negava) a tela no C01 de outro."""
    return hashlib.sha256(f"{projeto or ''}|{fonte}|{round(float(t_fonte), 1)}".encode()).hexdigest()[:24]


def _perguntar_anthropic(cfg, jpg: bytes, texto: str) -> tuple[dict, dict]:
    import base64

    from motor.cerebro.anthropic_api import CerebroAnthropic
    from motor.etapas.qa import olho_ia
    cer = CerebroAnthropic(cfg)
    cer.cli = cer.cli.with_options(timeout=90, max_retries=1)
    cer._sem_gramatica = False
    corpo = {"system": [{"type": "text", "text": SISTEMA}],
             "messages": [{"role": "user", "content": [
                 {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.standard_b64encode(jpg).decode()}},
                 {"type": "text", "text": texto}]}]}
    modelo = olho_ia.modelo_de(cfg, "anthropic")
    bruto, uso = cer._chamar(modelo, "low", corpo, ESQUEMA, 1500)
    return cer._conserta(modelo, "low", corpo, ESQUEMA, bruto, uso, tentativas=1)


def _perguntar_gemini(cfg, jpg: bytes, texto: str) -> tuple[dict, dict]:
    import base64

    import jsonschema

    from motor.cerebro import gemini_vertex as _G
    from motor.cerebro.anthropic_api import contrato_texto
    g = _G.CerebroGemini(cfg)
    partes = [{"inline_data": {"mime_type": "image/jpeg", "data": base64.standard_b64encode(jpg).decode()}}, texto,
              "Responda APENAS com um objeto JSON que cumpra este contrato:\n" + contrato_texto(ESQUEMA)]
    bruto, uso = g._gerar(SISTEMA, partes, max_saida=8000, prazo_s=_G.PRAZO_OPCIONAL_S)   # 21/12: o raciocínio conta no teto (1500 estourava)
    obj = json.loads(_G._json(bruto))
    jsonschema.validate(obj, ESQUEMA)
    return obj, uso


def perguntar(provedor: str, cfg, jpg: bytes, texto: str) -> tuple[dict, dict]:
    """A chamada de visão (o teste troca por um provedor falso)."""
    return (_perguntar_gemini if provedor == "gemini" else _perguntar_anthropic)(cfg, jpg, texto)


def cantos_janela(cfg, img: np.ndarray, chave: str, *, projeto: str | None = None) -> tuple[np.ndarray | None, dict]:
    """(quad px ou None, info). Uma pergunta por chave; resposta (inclusive "sem janela") guardada."""
    import cv2

    from motor.cerebro import gastos
    from motor.etapas.qa import olho_ia
    H, W = img.shape[:2]
    info: dict = {"chave": chave}
    arq = _cache(cfg, chave)
    resp = None
    if arq.exists():
        try:
            resp = json.loads(arq.read_text(encoding="utf-8"))
            info["reaproveitado"] = True
        except ValueError:
            resp = None
    if resp is None:
        if os.environ.get("EDITOR_JANELA_VISAO", "1").strip() == "0":
            info["motivo"] = "visão da janela desligada"
            return None, info
        revs = olho_ia.revisores(cfg)
        if not revs:
            info["motivo"] = "sem Claude e sem Gemini neste motor"
            return None, info
        peq = cv2.resize(img, (LARGURA, int(H * LARGURA / W)), interpolation=cv2.INTER_AREA) if W > LARGURA else img
        jpg = olho_ia._jpg(peq, 85)
        teto = float(os.environ.get("EDITOR_JANELA_TETO_USD", "0.02") or 0.02)
        from motor.cerebro import orcamento
        entrada = olho_ia.tokens_imagem(peq) + orcamento.estimar_tokens(SISTEMA) + 60
        falhas = []
        for prov in revs:
            modelo = olho_ia.modelo_de(cfg, prov)
            previsto = olho_ia.custo_previsto(prov, modelo, entrada, 300)
            if previsto > teto:
                falhas.append(f"{prov}: custo previsto US$ {previsto:.3f} acima do teto US$ {teto:.3f}")
                continue
            try:
                obj, uso = perguntar(prov, cfg, jpg, "Onde está a janela/tela atrás da pessoa neste quadro?")
            except Exception as e:  # noqa: BLE001 - visão fora: a janela fica sem região (o trecho sai como gravado)
                if olho_ia._foi_cobrado(e):
                    gastos.registrar(cfg, "janela_visao_falhou", {"modelo": modelo, "custo_usd": previsto, "estimado": True},
                                     projeto=projeto, servico=olho_ia.SERVICO[prov])
                    falhas.append(f"{prov}: falhou depois de cobrar ({type(e).__name__})")
                    break
                falhas.append(f"{prov}: falhou sem cobrar ({type(e).__name__})")
                continue
            uso = {k: (uso or {}).get(k) for k in ("modelo", "entrada", "saida", "custo_usd")}
            uso.update(provedor=prov, modelo=uso.get("modelo") or modelo)
            gastos.registrar(cfg, "janela_visao", uso, projeto=projeto, servico=olho_ia.SERVICO[prov])
            resp = {"resposta": obj, "uso": uso}
            break
        if resp is None:
            info["motivo"] = "; ".join(falhas)[:200] or "sem resposta da visão"
            return None, info
        try:
            arq.parent.mkdir(parents=True, exist_ok=True)
            arq.write_text(json.dumps(resp, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    info["uso"] = resp.get("uso")
    r = resp.get("resposta") or {}
    cantos = r.get("cantos") or []
    if not r.get("achou") or len(cantos) != 4:
        info["motivo"] = SEM_TELA
        return None, info
    q = EFE.quad_px(np.clip(np.asarray(cantos, np.float32), -0.2, 1.2), W, H)
    if not EFE.quad_valido(q, W, H):
        info["motivo"] = "os cantos da visão não formam um quadrilátero válido"
        return None, info
    info["confianca"] = r.get("confianca")
    return q, info


def _quadro(arq: str, t: float, W: int, H: int) -> np.ndarray | None:
    import cv2
    cap = cv2.VideoCapture(arq)
    try:
        cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t) * 1000.0)
        ok, fr = cap.read()
    finally:
        cap.release()
    if not ok or fr is None:
        return None
    if fr.shape[1] != W or fr.shape[0] != H:
        fr = cv2.resize(fr, (W, H), interpolation=cv2.INTER_AREA)
    return fr


PASSO_CAMADAS = 3            # quadros entre um PNG lido e o seguinte ao medir o que as camadas cobrem


def _pngs(pasta, de: float, ate: float, fps: float, fora: list | None = None):
    """Os PNG das camadas no trecho (quadro repetido é o mesmo arquivo: lido uma vez). `fora` = [(de, ate)] em segundos: quadro
    dentro de um desses trechos não é lido."""
    vistos = set()
    a, b = int(de * fps), int(ate * fps) + 1
    for k in sorted({*range(a, b + 1, PASSO_CAMADAS), b}):
        # o kit cola a camada a partir do quadro round(de x fps): com de = 39,976 s ela já está no quadro 1199 (39,967 s)
        if any(x <= k / fps < y or int(round(x * fps)) <= k < int(round(y * fps)) for x, y in fora or ()):
            continue
        arq = os.path.join(str(pasta), f"quadro_{k:05d}.png")
        try:
            ino = os.stat(arq).st_ino
        except FileNotFoundError:
            continue
        if ino not in vistos:
            vistos.add(ino)
            im = cv2.imread(arq, cv2.IMREAD_UNCHANGED)
            if im is not None:
                yield im[:, :, 3] if im.ndim == 3 and im.shape[2] == 4 else np.full(im.shape[:2], 255, np.uint8)


def ocupado_no_trecho(edl: dict, e: dict, camadas: dict | None, fps: float) -> tuple[np.ndarray | None, str]:
    """(máscara do que as camadas do filme DESENHAM durante o efeito, "") ou (None, o porquê de não haver cartão). Mede os PNG já
    prontos (título, tarja, legenda, elemento, de qualquer modelo e formato), não uma estimativa. O título ATRÁS da pessoa e as
    palavras que voam só ganham lugar na composição: com um deles no ar não há cartão."""
    de, ate = float(e["de"]) - 0.1, float(e["ate"]) + 0.1
    if any(o is not e and o.get("tipo") == "texto_objeto" and float(o["de"]) < ate and float(o["ate"]) > de for o in edl.get("efeitos") or []):
        return None, "há palavras em movimento no mesmo instante"
    if any(m.get("atras") and float(m.get("de", 0)) < ate and float(m.get("ate", 0)) > de for m in edl.get("motion") or []):
        return None, "há um título atrás da pessoa no mesmo instante"
    if any(p.get("cena") and float(p["t0"]) < ate and float(p["t1"]) > de for p in edl.get("planos") or []):
        return None, "quem fala está recortado em outra cena, e o rosto muda de lugar na composição"
    # 22/12 (p_484280532a v11 e v12: a janela ganhou tempo até o fim do bloco, encostou na transição de colagem, que cobre a tela
    # inteira, e a medida respondeu «não sobra canto livre»: o cartão sumiu e a ideia saiu do filme). A transição gráfica é pintada
    # POR CIMA do cartão (comp: o cartão entra antes das camadas da frente) e passa: não é lugar ocupado. Só não há cartão se ela
    # cobre a maior parte do tempo dele.
    trans = [(float(m["de"]), float(m["ate"])) for m in edl.get("motion") or [] if m.get("modelo") == "transicao"
             and isinstance(m.get("de"), (int, float)) and isinstance(m.get("ate"), (int, float))]
    a0, b0 = float(e["de"]), float(e["ate"])
    if sum(max(0.0, min(b0, y) - max(a0, x)) for x, y in trans) > 0.5 * (b0 - a0):
        return None, "uma transição cobre a tela na maior parte do tempo do cartão"
    pasta = (camadas or {}).get("dir")
    out = None
    for a in _pngs(pasta, max(0.0, de), ate, fps, trans) if pasta else ():
        m = a > 12
        out = m if out is None else out | m
    return (out if out is not None else np.zeros((16, 9), bool)), ""


# o motivo que o conserto lê (pedido_atendido corta em 160 caracteres: a frase é curta de propósito)
PEDE_LUGAR = "não sobra canto livre com as camadas; sem elas cabe em x {x:.3f} y {y:.3f} l {l:.3f}"


def _num_cartao(edl: dict, e: dict, rel: dict, amostras: list, W: int, H: int, camadas: dict | None) -> None:
    """Sem janela na cena: o vídeo abre num cartão na frente, num canto livre. Sem lugar, fica como antes (o trecho como gravado).
    `camadas` = {"dir": pasta dos PNG da frente} (None: quem chama não tem as camadas, não arrisca). EDITOR_JANELA_CARTAO=0 desliga."""
    if camadas is None or os.environ.get("EDITOR_JANELA_CARTAO", "1").strip() == "0":
        return
    try:
        ocupado, porque = ocupado_no_trecho(edl, e, camadas, float((edl.get("formato") or {}).get("fps") or 30))
        lugar = None
        if ocupado is not None:
            lugar, porque = EFE.lugar_do_cartao(amostras, ocupado, W, H)
    except Exception as ex:  # noqa: BLE001 - sem medir o que está na tela, não arrisca cobrir
        lugar, porque = None, f"não deu para medir a tela ({type(ex).__name__}: {str(ex)[:100]})"
    if lugar is None:
        # 22/12 (açougue v17 e v18: a legenda ocupava o único canto sem rosto, o cartão «não coube» e o conserto apagou o pedido do
        # dono): o cartão vale mais que a legenda e o texto de tela do trecho. Se ele cabe SEM as camadas (só os rostos decidem), a
        # montagem diz onde: o conserto reserva esse lugar no EDL e a legenda e o texto dão a vez (conserto_local.abrir_lugar_ao_cartao)
        try:
            pede, _ = EFE.lugar_do_cartao(amostras, None, W, H) if ocupado is not None and porque == EFE.SEM_CANTO else (None, "")
        except Exception:  # noqa: BLE001 - sem a segunda medida, o motivo de sempre
            pede = None
        if pede:
            rel["cartao_pede"] = pede
            porque = PEDE_LUGAR.format(x=pede[0][0], y=pede[0][1], l=pede[1][0] - pede[0][0]).replace(".", ",")
        e["sem_cartao"] = rel["sem_cartao"] = porque
        return
    e.update(quad=lugar, cartao=True, regiao_origem="cartão num canto livre (a cena não tem tela)")
    rel.update(cartao=lugar, decisao="a cena não tem tela: o vídeo abre num cartão no canto livre")


SEM_TELA = "a visão não viu janela/tela no fundo"
IA_FORA_S = 60.0             # resposta que falha depois disto: IA fora do ar, as outras janelas do filme não esperam o mesmo prazo


def _ver(cfg, img: np.ndarray, chave: str, projeto, calada: bool) -> tuple[np.ndarray | None, dict]:
    """A resposta da visão, ou (None, o porquê): sem configuração, fora do ar ou de prazo estourado nunca derruba a montagem."""
    if calada or cfg is None:
        return None, {"motivo": "a visão não respondeu na janela anterior" if calada else "sem a visão neste motor"}
    try:
        return cantos_janela(cfg, img, chave, projeto=projeto)
    except Exception as ex:  # noqa: BLE001
        return None, {"motivo": f"a visão não respondeu ({type(ex).__name__})"}


def _confirmar(cfg, img: np.ndarray, q: np.ndarray, chave: str, projeto, W: int, H: int, antiga: dict | None, calada: bool):
    """23/12, DEFEITO REAL (açougue v15, v16, v19 e v20): numa bancada sem tela nenhuma, a cor 10% mais viva bastava para o detector
    (região lisa de quatro lados) «achar» uma tela no mármore; o vídeo pedido pelo dono era colado ali e ninguém o via. A região do
    detector só vira tela se a visão a CONFIRMA (uma pergunta por fonte e tempo, guardada); sem resposta, o vídeo vai para o cartão.
    `antiga`: a decisão do filme aprovado, só no master 4K ({} = sem registro). -> (True | False | cantos em px, info)."""
    # (o master repete a DECISÃO do filme, não a pergunta)
    dec = str((antiga or {}).get("decisao") or "")
    if dec.startswith("o detector acha "):
        return True, {}
    if dec.startswith("o detector achou uma região lisa"):
        return False, {"motivo": SEM_TELA}
    qv, inf = _ver(cfg, img, chave, projeto, calada)
    if qv is None:
        # filme aprovado antes de haver registro: sem a visão ele saiu com a região do detector, e o master sai igual
        return antiga is not None and inf.get("motivo") != SEM_TELA, inf
    return (True if EFE.iou_quads(q, qv, W, H) >= 0.15 else qv), inf


def completar_regioes(edl: dict, planos_res: dict, cfg, *, quadro=None, camadas: dict | None = None, prontas: list | None = None) -> list[dict]:
    """Para cada janela_tela sem região: detector estável nos quadros do plano, que a visão confirma, ou os cantos que a visão
    diz (uma vez por fonte e tempo; a região dela entra no efeito). Sem a visão não há tela: o vídeo vai para o cartão.
    Devolve o relatório por efeito ([] sem janela_tela).
    22/12: sem tela na cena, o vídeo abre num cartão (`camadas`: os PNG já prontos, para não cobrir nada). `prontas` = o relatório
    do filme aprovado (montagem.json.regioes_janela): o master 4K põe o cartão no MESMO lugar."""
    if prontas is not None:                                  # o master nunca ganha um cartão que o filme aprovado não tem
        camadas = None
    lugares = {r.get("id"): r["cartao"] for r in prontas or [] if isinstance(r, dict) and isinstance(r.get("cartao"), list)}
    antigas = {r.get("id"): r for r in prontas or [] if isinstance(r, dict)}
    fmt = edl.get("formato") or {}
    W, H = int(fmt.get("w") or fmt.get("largura") or 1080), int(fmt.get("h") or fmt.get("altura") or 1920)
    ler = quadro or _quadro
    planos = sorted(edl.get("planos") or [], key=lambda p: p["t0"])
    out, desistiu = [], False
    for e in edl.get("efeitos") or []:
        if e.get("tipo") != "janela_tela" or e.get("quad"):
            continue
        rel = {"id": e.get("id")}
        out.append(rel)
        if prontas is None:                                  # até a visão confirmar, a cena não tem tela: a composição não procura sozinha
            e["sem_tela"] = True
        if e.get("id") in lugares:
            e.update(quad=lugares[e["id"]], cartao=True, regiao_origem="cartão no lugar do filme aprovado")
            rel.update(cartao=e["quad"], decisao="cartão no lugar do filme aprovado")
            continue
        if (antigas.get(e.get("id")) or {}).get("sem_tela"):  # o filme aprovado saiu sem tela: o master também, mesmo que a visão volte
            e["sem_tela"] = True
            rel["decisao"] = "sem tela, como no filme aprovado"
            continue
        p = next((x for x in planos if x.get("id") == e.get("plano") and x["t0"] - 1e-3 <= float(e["de"]) < x["t1"]), None) \
            or next((x for x in planos if x["t0"] - 1e-3 <= float(e["de"]) < x["t1"]), None)
        arq = (planos_res.get(p["id"]) or {}).get("arquivo") if p else None
        if not arq or not os.path.exists(arq):
            rel["decisao"] = "sem o clipe do plano"
            continue
        a, b = float(e["de"]) - p["t0"], min(float(e["ate"]), p["t1"]) - p["t0"]
        amostras = [q for q in (ler(arq, t, W, H) for t in (a + 0.02, (a + b) / 2, max(a, b - 0.1))) if q is not None]
        no_cartao = lambda: amostras + [q for q in (ler(arq, a + f * (b - a), W, H) for f in (0.25, 0.75)) if q is not None]   # noqa: E731, B023
        if not amostras:
            rel["decisao"] = "o clipe do plano não leu"
            continue
        q, det = EFE.detectar_janela_estavel(amostras)
        chave = chave_de(p.get("fonte"), float(p.get("s0") or 0) + a * float(p.get("vel") or 1.0), edl.get("projeto"))
        if prontas is not None:                              # o master lê a MESMA resposta do filme aprovado, com a chave que ele gravou
            chave = ((antigas.get(e.get("id")) or {}).get("visao") or {}).get("chave") or chave
        t_ia, achada = time.monotonic(), q is not None
        if achada:
            rel["deteccao"] = det
            aceito, inf = _confirmar(cfg, amostras[0], q, chave, edl.get("projeto"), W, H,
                                     (antigas.get(e.get("id")) or {}) if prontas is not None else None, desistiu)
            if aceito is True:
                e.pop("sem_tela", None)
                rel.update({"visao": inf} if inf else {}, decisao="o detector acha a janela (a composição refaz o mesmo)")
                continue
            q = None if aceito is False else aceito          # a visão vê a tela em OUTRO lugar: vale o dela
        else:
            q, inf = _ver(cfg, amostras[0], chave, edl.get("projeto"), desistiu)
        rel["visao"] = inf
        if q is not None:
            e["quad"] = [[round(float(x) / W, 4), round(float(y) / H, 4)] for x, y in q]
            e["regiao_origem"] = "cantos pela visão (IA)" + (": o detector tinha achado outra região" if achada else ", o detector não achou")
            rel["decisao"] = "região pela visão"
            continue
        desistiu = desistiu or time.monotonic() - t_ia > IA_FORA_S
        motivo = inf.get("motivo")
        rel["decisao"] = f"nem o detector nem a visão acharam a janela ({motivo})" if not achada else "o detector achou uma região lisa, mas " + (
            "a visão diz que a cena não tem janela/tela" if motivo == SEM_TELA else f"a visão não confirmou a tela ({motivo})")
        if prontas is None:
            rel["sem_tela"] = True
        elif achada:
            e["sem_tela"] = True
        _num_cartao(edl, e, rel, no_cartao(), W, H, camadas)
    return out
