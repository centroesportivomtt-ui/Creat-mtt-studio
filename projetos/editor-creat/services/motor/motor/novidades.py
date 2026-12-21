"""Aba Atualizações (pedido do dono, 03/12/2026): toda semana o próprio editor pesquisa o que há de novo para editar melhor
(ferramentas, modelos de IA, técnicas, formatos de criação) e mostra na aba Atualizações. Roda com o cérebro do editor
(Gemini com busca do Google), sem depender do Claude.

O que ela instala sozinha (seguro, desfazível):
- técnica de edição que vira REGRA da direção (entra em memoria/regras.json com id r_auto_*; "Desfazer" na aba tira);
- modelo Gemini mais novo que a conta já alcança: testado com uma pergunta de uma palavra; se responde, vai para a frente da
  fila do cérebro (<dados>/config/modelos_extra.json).
O que precisa de construção (ferramenta nova, integração paga) fica listado como "para construir", com custo e fonte.

Relatório em <dados>/novidades/ultima.json. EDITOR_NOVIDADES=0 desliga. Custo: uma chamada por semana (~US$ 0,05 a 0,20).
"""
from __future__ import annotations

import datetime
import fcntl
import json
import logging
import os
import pathlib
import re
import threading
import time

log = logging.getLogger("motor.novidades")
INTERVALO_S = 7 * 24 * 3600
CATEGORIAS = ("cerebro", "voz", "imagem", "geracao_ia", "edicao", "formato", "musica", "outro")
SISTEMA = """Você é o pesquisador de tecnologia do Editor creat.MTT, um editor automático de vídeos curtos verticais (Reels, TikTok,
anúncios) em português do Brasil, para negócios locais (supermercado, academia, estúdio criativo). Procure na web o que saiu de
NOVO nos últimos 30 dias que deixaria os vídeos melhores ou o editor mais esperto: modelos de IA (entendimento de vídeo, voz,
transcrição pt-BR, geração de vídeo e imagem, música com licença comercial), ferramentas e técnicas de edição usadas pelos
melhores creators agora, formatos de vídeo que estão retendo mais. Só o que tem fonte e data. Nada de modismo sem prova."""

PEDIDO = """O editor hoje usa: {pilha}.
Devolva SÓ um JSON (sem texto antes ou depois) no formato:
{{"novidades": [{{"titulo": "...", "categoria": "{cats}", "o_que_e": "uma frase", "ganho": "o que melhora no vídeo",
"custo": "preço ou grátis", "fonte": "https://...", "data": "AAAA-MM-DD",
"aplicacao": "regra" | "modelo" | "construir", "regra_texto": "se aplicacao=regra: a regra de direção, imperativa, em uma frase",
"modelo_id": "se aplicacao=modelo: id exato do modelo Gemini no Vertex"}}]}}
No máximo 8 itens, do mais valioso para o menos. Use "regra" só para técnica de edição que o diretor aplica com o que já existe
(corte, zoom, legenda, música, cor, ordem dos blocos). Use "modelo" só para modelo Gemini novo. O resto é "construir"."""

PILHA = ("Gemini 4 (Argon) que assiste ao vídeo com áudio e dirige os cortes; faster-whisper large-v3 + alinhamento wav2vec2 "
         "palavra por palavra; limpeza de voz DeepFilterNet3; master -14 LUFS com ducking; cor por cena estilo DaVinci; "
         "legendas e tipografia cinética próprias; transições gl-transitions; estabilização vidstab; render em CPU (Railway)")


def _pasta(cfg) -> pathlib.Path:
    p = pathlib.Path(cfg.dados) / "novidades"
    p.mkdir(parents=True, exist_ok=True)
    return p


def ultima(cfg) -> dict:
    try:
        rel = json.loads((_pasta(cfg) / "ultima.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    from motor.cerebro import gemini_vertex
    for x in rel.get("novidades") or []:      # 09/12: a aba dizia "instalado" para o gemini-3.5-transcribe, que a fila já recusa
        if x.get("aplicacao") == "modelo" and x.get("instalado") and not gemini_vertex.serve_de_cerebro(str(x.get("modelo_id") or "")):
            x["instalado"], x["aplicacao"] = None, "construir"
            x["ganho"] = "Modelo especializado: não dirige o filme. " + str(x.get("ganho") or "")
    return rel


def precisa_rodar(cfg, agora: float | None = None) -> bool:
    if os.environ.get("EDITOR_NOVIDADES", "1").strip() == "0":
        return False
    u = ultima(cfg)
    return (agora or time.time()) - float(u.get("quando_ts") or 0) >= INTERVALO_S


def _json_do_texto(t: str) -> dict:
    m = re.search(r"\{.*\}", t or "", re.S)
    d = json.loads(m.group(0)) if m else {}
    itens = [x for x in (d.get("novidades") or []) if isinstance(x, dict) and x.get("titulo")][:8]
    for x in itens:
        x["categoria"] = x.get("categoria") if x.get("categoria") in CATEGORIAS else "outro"
        if x.get("aplicacao") not in ("regra", "modelo", "construir"):
            x["aplicacao"] = "construir"
    return {"novidades": itens}


def _aplicar_regra(cfg, item: dict) -> str | None:
    """Põe a regra na memória da casa (id r_auto_<data>_<n>). Devolve o id ou None."""
    texto = " ".join(str(item.get("regra_texto") or "").split())[:400]
    if len(texto) < 20:
        return None
    from motor.memoria import loja
    raiz = loja.Loja().raiz
    raiz.mkdir(parents=True, exist_ok=True)
    with open(raiz / ".trava", "a+") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX)
        try:
            p = raiz / "regras.json"
            reg = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"versao": "1", "regras": [], "vocabulario": []}
            if any((r.get("texto") or "").strip().lower() == texto.lower() for r in reg.get("regras", [])):
                return None
            ident = f"r_auto_{datetime.date.today():%Y%m%d}_{len(reg.get('regras', []))}"
            reg.setdefault("regras", []).append({"id": ident, "texto": texto, "origem": f"atualização automática {datetime.date.today():%d/%m/%Y}: {item.get('fonte', '')}"[:300],
                                                 "data": f"{datetime.date.today():%Y-%m-%d}", "tipos": None})
            loja._grava(p, reg)
            return ident
        finally:
            fcntl.flock(trava, fcntl.LOCK_UN)


def desfazer_regra(ident: str) -> bool:
    if not re.fullmatch(r"r_auto_\d{8}_\d+", ident or ""):
        return False
    from motor.memoria import loja
    raiz = loja.Loja().raiz
    with open(raiz / ".trava", "a+") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX)
        try:
            p = raiz / "regras.json"
            reg = json.loads(p.read_text(encoding="utf-8"))
            antes = len(reg.get("regras", []))
            reg["regras"] = [r for r in reg.get("regras", []) if r.get("id") != ident]
            loja._grava(p, reg)
            return len(reg["regras"]) < antes
        finally:
            fcntl.flock(trava, fcntl.LOCK_UN)


TESTE_MODELO = {"type": "object", "required": ["ok", "tipo"], "additionalProperties": False,
                "properties": {"ok": {"const": True}, "tipo": {"enum": ["evento", "empresa", "anuncio"]}}}
SAIDA_TESTE_MODELO = 4096    # 21/12: com 200 tokens o modelo que pensa estourava e só o rápido sem raciocínio passava


def _arq_modelos(cfg) -> pathlib.Path:
    return pathlib.Path(cfg.dados) / "config" / "modelos_extra.json"


def _gravar_modelos(cfg, lista: list[str]) -> None:
    p = _arq_modelos(cfg)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(lista), encoding="utf-8")
    os.replace(tmp, p)                                   # 21/12: escrita atômica (nunca um arquivo pela metade)


def _ler_modelos(cfg) -> list[str]:
    try:
        d = json.loads(_arq_modelos(cfg).read_text(encoding="utf-8"))
        return [m for m in d if isinstance(m, str)]
    except (OSError, ValueError, TypeError):
        return []


def _aplicar_modelo(cfg, item: dict) -> bool:
    """Testa o modelo Gemini novo com um contrato pequeno, validado, e folga para o raciocínio; se cumpre, entra na fila do
    cérebro LOGO DEPOIS dos fortes conhecidos (gemini_vertex.ordenar_fila), nunca na frente: o teste prova que ele responde no
    formato, não que dirige melhor nem quanto custa."""
    mid = str(item.get("modelo_id") or "").strip()
    from motor.cerebro import gemini_vertex
    if not gemini_vertex.serve_de_cerebro(mid):
        return False
    if mid in gemini_vertex.modelos(cfg):
        return False
    try:
        import jsonschema

        from motor.cerebro.anthropic_api import contrato_texto
        g = gemini_vertex.CerebroGemini(cfg)
        g.modelo = mid
        t, _ = g._gerar(None, ["Classifique o pedido «vídeo da inauguração da loja com o dono falando» e responda em JSON.\n"
                               "Contrato:\n" + contrato_texto(TESTE_MODELO)], max_saida=SAIDA_TESTE_MODELO, json_saida=True,
                        pensar=True, modelo=mid)
        jsonschema.validate(json.loads(gemini_vertex._json(t)), TESTE_MODELO)
    except Exception:  # noqa: BLE001 - a conta não alcança ou não cumpre o contrato: fica listado, não instala
        return False
    _gravar_modelos(cfg, [mid] + [m for m in _ler_modelos(cfg) if m != mid])
    return True


def remover_modelo(cfg, mid: str) -> bool:
    """Tira da fila do cérebro um modelo que a aba Atualizações instalou (o desfazer do modelo, como o da regra)."""
    atuais = _ler_modelos(cfg)
    if mid not in atuais:
        return False
    _gravar_modelos(cfg, [m for m in atuais if m != mid])
    return True


def rodar(cfg) -> dict:
    from motor.cerebro import gastos, gemini_vertex
    g = gemini_vertex.CerebroGemini(cfg)
    texto, uso = g._gerar(SISTEMA, [PEDIDO.format(pilha=PILHA, cats="|".join(CATEGORIAS))], max_saida=12000, json_saida=False,
                          ferramentas=[{"googleSearch": {}}])
    try:
        gastos.registrar(cfg, "atualizações da semana (pesquisa)", uso, servico="google")
    except Exception:  # noqa: BLE001
        pass
    d = _json_do_texto(texto)
    for x in d["novidades"]:
        x["instalado"] = None
        if x["aplicacao"] == "regra":
            x["instalado"] = _aplicar_regra(cfg, x)
        elif x["aplicacao"] == "modelo":
            x["instalado"] = "modelo" if _aplicar_modelo(cfg, x) else None
    rel = {"quando": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "quando_ts": time.time(), "modelo": uso.get("modelo"),
           "custo_usd": uso.get("custo_usd"), **d}
    p = _pasta(cfg)
    (p / "ultima.json").write_text(json.dumps(rel, ensure_ascii=False, indent=1), encoding="utf-8")
    (p / f"{datetime.date.today():%Y-%m-%d}.json").write_text(json.dumps(rel, ensure_ascii=False), encoding="utf-8")
    return rel


def agendar(cfg, intervalo_s: int = 3600) -> threading.Thread | None:
    """Thread do motor: de hora em hora confere se já passou uma semana da última pesquisa."""
    if os.environ.get("EDITOR_NOVIDADES", "1").strip() == "0":
        return None
    from motor.cerebro import gemini_vertex
    if not gemini_vertex.disponivel():
        return None

    def laco():
        time.sleep(300)
        while True:
            try:
                if precisa_rodar(cfg):
                    rodar(cfg)
            except Exception as e:  # noqa: BLE001
                log.warning("atualizações da semana falharam: %s", e)
            time.sleep(intervalo_s)
    t = threading.Thread(target=laco, daemon=True, name="novidades")
    t.start()
    return t
