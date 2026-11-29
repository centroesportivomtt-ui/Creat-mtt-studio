"""Cérebro reserva 'gemini' (Google Vertex AI, chave EDITOR_VERTEX_KEY): dirige quando o crédito da API do Claude acaba.

Pedido do Marcos (29/11): ele tem crédito do Google parado e o editor só sabia usar o Claude. A direção é a mesma de sempre:
sistema + catálogo + pedido entram, sai o JSON da direção, validado contra o direcao.schema.json COMPLETO (o Vertex não aceita
pattern/maxLength no responseSchema; então o contrato vai no texto e o erro de validação volta ao modelo em até 2 remendos).
Mesma interface do CerebroAnthropic: dirigir/criticar/leve devolvem (resultado, uso). O custo é estimado pela tabela abaixo
(US$ por milhão de tokens; conferir no console do Google, é só para o livro de gastos)."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

from motor.cerebro import orcamento

MODELO_PADRAO = "gemini-3.1-pro-preview"
BASE = "https://aiplatform.googleapis.com/v1/publishers/google/models/"
PRECOS_GEMINI = {"gemini-3.1-pro-preview": (2.00, 12.00), "gemini-3.5-flash": (0.30, 2.50), "gemini-3.1-flash-lite": (0.10, 0.40)}
REMENDOS = 2

COBERTURA = ("COBERTURA DA DURAÇÃO (o Gemini tende a ficar curto): some o tempo das falas que você cita (fim menos início de cada F do "
             "catálogo, dividido por vel_fala) e feche entre 90% e 110% de duracao_alvo; se faltar, entre com mais falas e mais blocos "
             "(um filme de 3 minutos costuma ter de 8 a 12 blocos). Quando o pedido diz que várias pessoas falam, use as falas de vozB e "
             "de terceiros que tenham graça, informação ou reação (resposta rápida a uma pergunta funciona muito bem), não só a vozA. "
             "Varie a saída de cada bloco e não repita a mesma em blocos seguidos.")

LIMITES = ("LIMITES DO CONTRATO (a validação reprova o que passar): texto_tela e cta com no máximo 40 caracteres cada; de/ate com no "
           "máximo 60 caracteres; no máximo 14 blocos, 4 textos de tela, 3 chips e 3 sons por bloco; dur da cobertura entre 0.3 e 8; "
           "ids exatamente como no catálogo, em maiúscula (B1, F03.2, M12.1).")


def disponivel() -> bool:
    return bool(os.environ.get("EDITOR_VERTEX_KEY", "").strip())


def _json(t: str) -> str:
    t = (t or "").strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else t
        t = t.rsplit("```", 1)[0]
    a, b = t.find("{"), t.rfind("}")
    return t[a:b + 1] if a >= 0 and b > a else t


class CerebroGemini:
    nome = "gemini"

    def __init__(self, cfg=None):
        self.chave = os.environ.get("EDITOR_VERTEX_KEY", "").strip()
        if not self.chave:
            raise RuntimeError("Gemini desligado: falta EDITOR_VERTEX_KEY")
        self.modelo = os.environ.get("EDITOR_VERTEX_MODELO", MODELO_PADRAO).strip() or MODELO_PADRAO

    # --- chamada crua (stdlib, com tentativas para 429/5xx)
    def _gerar(self, sistema: str | None, partes: list[str], *, max_saida: int = 32000, json_saida: bool = True) -> tuple[str, dict]:
        corpo = {"contents": [{"role": "user", "parts": [{"text": t} for t in partes]}],
                 "generationConfig": {"maxOutputTokens": max_saida, **({"responseMimeType": "application/json"} if json_saida else {})}}
        if sistema:
            corpo["systemInstruction"] = {"parts": [{"text": sistema}]}
        url = f"{BASE}{self.modelo}:generateContent?key={self.chave}"
        ultimo: Exception | None = None
        for tentativa in range(4):
            t0 = time.monotonic()
            try:
                rq = urllib.request.Request(url, data=json.dumps(corpo).encode(), headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(rq, timeout=900) as f:
                    d = json.loads(f.read())
                break
            except urllib.error.HTTPError as e:
                ultimo = RuntimeError(f"Gemini HTTP {e.code}: {e.read().decode()[:300]}")
                if e.code not in (429, 500, 502, 503, 504):
                    raise ultimo from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                ultimo = e
            time.sleep(2 * (2 ** tentativa))
        else:
            raise RuntimeError(f"Gemini não respondeu: {ultimo}")
        c = (d.get("candidates") or [{}])[0]
        texto = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []) if not p.get("thought"))
        if c.get("finishReason") == "MAX_TOKENS":
            raise RuntimeError("o Gemini estourou o limite de saída")
        m = d.get("usageMetadata") or {}
        entrada, saida = int(m.get("promptTokenCount", 0) or 0), int((m.get("candidatesTokenCount", 0) or 0) + (m.get("thoughtsTokenCount", 0) or 0))
        pe, ps = PRECOS_GEMINI.get(self.modelo, (2.0, 12.0))
        uso = {"modelo": self.modelo, "entrada": entrada, "entrada_cache": 0, "cache_escrito": 0, "saida": saida,
               "custo_usd": round((entrada * pe + saida * ps) / 1e6, 5), "estimado": True, "cerebro": "gemini", "s": round(time.monotonic() - t0, 1)}
        return texto, uso

    def _direcao(self, sistema: str, catalogo_txt: str, cauda: list[str], esquema: dict) -> tuple[dict, dict]:
        from motor.cerebro.anthropic_api import contrato_texto
        import jsonschema
        partes = ["CATÁLOGO DO MATERIAL\n" + catalogo_txt, *cauda, LIMITES, COBERTURA,
                  "Responda APENAS com um objeto JSON da direção que cumpra este contrato:\n" + contrato_texto(esquema)]
        usos = []
        texto, u = self._gerar(sistema, partes)
        usos.append(u)
        for volta in range(REMENDOS + 1):
            try:
                obj = json.loads(_json(texto))
                erros = [f"{'/'.join(map(str, e.absolute_path))}: {e.message[:140]}" for e in list(jsonschema.Draft202012Validator(esquema).iter_errors(obj))[:8]]
            except json.JSONDecodeError as e:
                obj, erros = None, [f"JSON inválido: {e}"]
            if not erros:
                tot = orcamento.somar(usos)
                return obj, dict(usos[0], custo_usd=tot["custo_usd"], entrada=tot["entrada"], saida=tot["saida"], correcoes=len(usos) - 1)
            if volta == REMENDOS:
                break
            texto, u = self._gerar(sistema, [*partes, "SUA RESPOSTA ANTERIOR:\n" + texto[:12000],
                                             "A validação reprovou:\n- " + "\n- ".join(erros) + "\nDevolva o JSON COMPLETO corrigido."])
            usos.append(u)
        return obj if isinstance(obj, dict) else {}, dict(usos[0], correcoes=len(usos) - 1, erros_finais=erros)

    # --- interface do cérebro
    def dirigir(self, *, sistema: str, catalogo_txt: str, pedido_txt: str, esquema: dict, maximo_saida: int = 4000) -> tuple[dict, dict]:
        return self._direcao(sistema, catalogo_txt, [pedido_txt], esquema)

    def criticar(self, *, sistema: str, catalogo_txt: str, direcao: dict, pedido_txt: str, esquema: dict, problemas: list[str] | None = None) -> tuple[dict, dict]:
        from motor.cerebro import prompts_texto
        cauda = [pedido_txt, "DIREÇÃO PROPOSTA\n" + json.dumps(direcao, ensure_ascii=False) + "\n\nPROBLEMAS DO RESOLVEDOR\n"
                 + ("\n".join(f"- {p}" for p in problemas) if problemas else "- nenhum") + "\n\n" + prompts_texto("critico")]
        return self._direcao(sistema, catalogo_txt, cauda, esquema)

    def leve(self, *, tarefa: str, texto: str, esquema: dict | None = None) -> tuple[dict | str, dict]:
        instr = {"reprovacao": "O dono da creat.MTT reprovou uma versão com o motivo abaixo. Transforme em UMA regra de direção curta e UMA checagem verificável.",
                 "tipo_video": "Classifique o pedido em um tipo: evento, empresa, daily_vlog, anuncio, depoimento, bastidor. Responda só o tipo.",
                 "legenda_post": "Escreva a legenda do post do Instagram em português do Brasil, até 300 caracteres, terminando com @creat.mtt."}.get(tarefa, tarefa)
        t, u = self._gerar(None, [f"{instr}\n\n{texto}"], max_saida=4000, json_saida=bool(esquema))
        return (json.loads(_json(t)) if esquema else t.strip()), u
