"""Cérebro reserva 'gemini' (Google Vertex AI, chave EDITOR_VERTEX_KEY): dirige quando o crédito da API do Claude acaba.

Pedido do Marcos (29/11): ele tem crédito do Google parado e o editor só sabia usar o Claude. A direção é a mesma de sempre:
sistema + catálogo + pedido entram, sai o JSON da direção, validado contra o direcao.schema.json COMPLETO (o Vertex não aceita
pattern/maxLength no responseSchema; então o contrato vai no texto e o erro de validação volta ao modelo em até 2 remendos).
Mesma interface do CerebroAnthropic: dirigir/criticar/leve devolvem (resultado, uso). O custo é estimado pela tabela abaixo
(US$ por milhão de tokens; conferir no console do Google, é só para o livro de gastos)."""
from __future__ import annotations

import datetime
import json
import re
import os
import time
import urllib.error
import urllib.request

from motor.cerebro import orcamento

MODELO_PADRAO = "gemini-3.1-pro-preview"
# Do mais potente para o menos (pedido do dono, 29/11: sempre o mais forte, o crédito é do Google). O que a conta ainda não libera dá 404 e
# passa para o próximo; o primeiro que responde fica guardado. Em 29/11 a conta do dono alcançava 3.1 Pro, 3.8 Flash e 3.5 Flash.
# 01/12/2026: saíram gemini-4-pro, gemini-3.8-pro e gemini-3.5-pro, que NÃO existem na lista oficial de modelos do Vertex
# (https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/models, lida em 01/12/2026: GA = 4 Argon, 4 Carbon, 4 Neon,
# 4 Hydrogen, 3.8/3.7/3.6/3.5 Flash...; Preview = 3.1 Pro). Ids conferidos em https://aistudio.google.com/docs/pricing (mesma
# data). gemini-4-argon segue no topo como estava (existe e é GA); o express mode (chave na URL) não alcança o Gemini 4 e
# devolve 404, que a cascata pula numa chamada só por processo. Trocar a ordem (Neon/Hydrogen) é decisão à parte, não
# desta correção. Para fixar um modelo: EDITOR_VERTEX_MODELO.
# 03/12/2026, plano pago do dono: a chave alcança gemini-4-argon, gemini-4-hydrogen, gemini-3.1-pro-preview e gemini-3.8-flash
# (teste de 1 palavra em cada, HTTP 200); gemini-4-carbon e gemini-4-neon dão 404 nesta conta. Escolha fixa: tela Sistema
# (motor/cerebro/escolha.py) ou EDITOR_VERTEX_MODELO.
# Carbon e Neon (os topo do Gemini 4) ficam na frente: hoje dão 404 nesta conta (liberação só para "enterprise verificado",
# pedido feito pelo dono ao Google); no dia em que liberarem, o editor passa a usar sozinho. O 404 custa uma chamada por processo.
MODELOS = ("gemini-4-carbon", "gemini-4-argon", "gemini-4-neon", "gemini-4-hydrogen", "gemini-3.1-pro-preview", "gemini-3.8-flash",
           "gemini-3.5-flash")
BASE = "https://aiplatform.googleapis.com/v1/publishers/google/models/"
# US$ por milhão de tokens (entrada, saída com o pensamento), tabela paga padrão de https://aistudio.google.com/docs/pricing,
# lida em 01/12/2026. O gemini-3.8-flash muda de preço na virada do ano: até 31/12/2026 0,75/3,75; de 01/01/2027 1,50/7,50
# (PRECOS_DATADOS, lido pela data de hoje). 3.1 Pro Preview: preço até 200 mil tokens de prompt (acima, 4/18).
# gemini-3.5-flash: não está na página de preços lida (só o 3.5 Flash-Lite, 0,30/2,50); fica o valor antigo, NÃO conferido.
PRECOS_GEMINI = {"gemini-4-argon": (4.00, 20.00), "gemini-4-carbon": (4.00, 20.00), "gemini-4-neon": (3.00, 15.00),
                 "gemini-4-hydrogen": (1.50, 7.50), "gemini-3.8-flash": (0.75, 3.75), "gemini-3.1-pro-preview": (2.00, 12.00),
                 "gemini-3.5-flash": (0.30, 2.50), "gemini-3.5-flash-lite": (0.30, 2.50), "gemini-3.1-flash-lite": (0.25, 1.50)}
PRECOS_DATADOS = {"gemini-3.8-flash": ((datetime.date(2027, 1, 1), (1.50, 7.50)),)}   # (a partir de, preço)
PRECO_DESCONHECIDO = (4.00, 20.00)      # modelo fora da tabela: o maior preço da tabela (o livro erra para cima, nunca para baixo)
REMENDOS = 2


def _hoje() -> datetime.date:
    return datetime.date.today()


def precos(modelo: str, hoje: datetime.date | None = None) -> tuple[float, float]:
    """(entrada, saída) em US$ por milhão de tokens para o modelo na data `hoje` (padrão: hoje)."""
    hoje = hoje or _hoje()
    p = PRECOS_GEMINI.get(modelo, PRECO_DESCONHECIDO)
    for desde, novo in PRECOS_DATADOS.get(modelo, ()):
        if hoje >= desde:
            p = novo
    return p

COBERTURA = ("COBERTURA DA DURAÇÃO (o Gemini tende a ficar curto): some o tempo das falas que você cita (fim menos início de cada F do "
             "catálogo, dividido por vel_fala) e feche entre 90% e 110% de duracao_alvo; se faltar, entre com mais falas e mais blocos "
             "(um filme de 3 minutos costuma ter de 8 a 12 blocos). Quando o pedido diz que várias pessoas falam, use as falas de vozB e "
             "de terceiros que tenham graça, informação ou reação (resposta rápida a uma pergunta funciona muito bem), não só a vozA. "
             "Varie a saída de cada bloco e não repita a mesma em blocos seguidos. COERÊNCIA (regra do dono, 30/11): cada trecho começa no "
             "começo de uma frase e se entende sozinho; NUNCA use fala cuja transcrição esteja confusa, sem sentido ou tangente "
             "(palavras soltas, nomes errados, assunto que o filme não apresentou); a ordem das falas segue a lógica de quem assiste: "
             "quem pergunta antes de quem responde, o setup antes da piada, o que explica antes do que mostra; nunca ponha a fala de uma "
             "pessoa sobre a imagem de outra; prefira 2 a 4 trechos fortes e completos por bloco a muitos pedaços. IMAGEM QUE ENTENDE A FALA "
             "(pedido do dono, 30/11): leia a descrição dos momentos M.. do catálogo e, quando a fala cita um produto, comida, máquina, lugar "
             "ou ação (shake, proteína, sachê, máquina, supermercado, carro, academia), cubra aquele trecho com o M.. cuja descrição MOSTRA o "
             "que foi dito (em `cobertura`, com `sobre` = id da fala e `dur` de 1 a 3 s), voltando para o rosto de quem fala depois; use "
             "texto_tela curto com o nome do produto ou do lugar na hora em que ele é dito; nunca deixe mais de 6 s seguidos só no rosto "
             "(alterne enquadre, cobertura e reação); closes do rosto só de quem está falando naquele momento.")

LIMITES = ("LIMITES DO CONTRATO (a validação reprova o que passar): texto_tela e cta com no máximo 40 caracteres cada; de/ate com no "
           "máximo 60 caracteres; no máximo 14 blocos, 4 textos de tela, 3 chips e 3 sons por bloco; dur da cobertura entre 0.3 e 8; "
           "ids exatamente como no catálogo, em maiúscula (B1, F03.2, M12.1).")


# 09/12: a aba Atualizações pôs "gemini-3.5-transcribe" na frente da fila; ele recusa JSON e a direção caía no Claude sem crédito.
_NAO_CEREBRO = re.compile(r"(transcri|tts|speech|audio|image|imagen|veo|embed|live|lite|nano|robotics|computer-use|aqa)")


def serve_de_cerebro(mid: str) -> bool:
    """Só modelo de uso geral entra na fila do diretor (nunca os especializados: transcrição, voz, imagem, embedding, lite)."""
    return bool(re.fullmatch(r"gemini-[a-z0-9.\-]{2,40}", mid or "")) and not _NAO_CEREBRO.search(mid)


# 09/12 (teste do modo ULTRA no ar: o crítico ficou mais de 7 min numa chamada só): cada chamada espera no máximo 6 min, a rede
# falha no máximo 2 vezes e a espera entre tentativas nunca passa de 30 s. O que era "até 15 min por tentativa, 11 tentativas,
# espera dobrando sem teto" deixava o projeto parado sem ninguém saber.
TEMPO_CHAMADA_S = 360
MAX_FALHAS_REDE = 2          # chamadas penduradas (estourou o tempo): na 1a o próximo modelo assume; na 2a desiste
MAX_QUEDAS_REDE = 4          # quedas rápidas de rede (DNS, conexão): 4 tentativas com espera de 2, 4 e 8 s
ESPERA_MAX_S = 30
COOLDOWN_429_S = 90          # modelo que respondeu 429 (sem cota) descansa isto: as próximas chamadas já começam no seguinte
COOLDOWN_FORA_S = 3600       # modelo fora do ar (404) ou que recusa o pedido (400 unsupported) sai da fila por 1 h e depois é tentado de novo
RODADAS_429 = 3              # voltas na fila inteira com todo mundo em 429 antes de desistir
PRAZO_PADRAO_S = 600         # teto de uma chamada inteira (tentativas + esperas); precisa ser >= TEMPO_CHAMADA_S
PRAZO_OPCIONAL_S = 150       # crítico e olho de IA: se não vier nisso, o filme segue sem eles
LEVE_SAIDA = 24000           # saída da chamada leve (pauta, tipo, regra): o raciocínio do modelo conta dentro deste teto
PRAZO_LEVE_S = 240


def modelos(cfg=None) -> tuple:
    """A fila do cérebro: os modelos novos que a aba Atualizações testou e instalou na frente, depois a lista fixa."""
    try:
        import pathlib
        if cfg is None:
            from motor import config
            cfg = config.carregar()
        extra = json.loads((pathlib.Path(cfg.dados) / "config" / "modelos_extra.json").read_text())
        extra = [m for m in extra if isinstance(m, str) and m not in MODELOS and serve_de_cerebro(m)]
    except (OSError, ValueError, AttributeError):
        extra = []
    return ordenar_fila(extra)


_LEVE = re.compile(r"flash|omni|(?<!ge)mini|fast|turbo")     # «gemini» tem «mini» dentro: não conta


def ordenar_fila(extra) -> tuple:
    """21/12 (Super Kal do açougue: o «gemini-omni-1.2-flash», instalado pela aba Atualizações, ficou NA FRENTE do Carbon e do 3.1 Pro
    e dirigiu o filme): modelo novo só entra na frente quando não é da linha rápida. O rápido entra junto dos rápidos, antes do
    primeiro flash da lista fixa: a direção é sempre do mais forte que responde."""
    fortes = [m for m in extra if not _LEVE.search(m)]
    leves = [m for m in extra if _LEVE.search(m)]
    k = next((i for i, m in enumerate(MODELOS) if _LEVE.search(m)), len(MODELOS))
    return tuple(fortes) + MODELOS[:k] + tuple(leves) + MODELOS[k:]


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
    paralelo = True          # 17/12: chamadas HTTP independentes; no ULTRA pensa junto com os outros diretores

    def __init__(self, cfg=None):
        self.chave = os.environ.get("EDITOR_VERTEX_KEY", "").strip()
        if not self.chave:
            raise RuntimeError("Gemini desligado: falta EDITOR_VERTEX_KEY")
        from motor.cerebro import escolha
        fixo = escolha.modelo_gemini(cfg)                    # variável do servidor ou a escolha da tela Sistema
        self.fixo = bool(fixo)
        self._fila = modelos(cfg)
        self.modelo = fixo or type(self)._melhor or self._fila[0]

    # 09/12 (revisão): `_melhor` é só informativo (o último que respondeu, mostrado na tela Sistema). A ORDEM é sempre a da fila,
    # do mais forte ao mais fraco; quem deu 429 ou está fora do ar sai da frente por tempo e volta sozinho quando o prazo acaba.
    # Antes o `_melhor` ia na frente da fila e, depois de um único 429 no mais forte, o mais fraco ficava em primeiro para sempre.
    _melhor: str | None = None              # último modelo que respondeu (vale para o processo todo)
    _descanso: dict = {}                    # modelo -> instante (monotonic) até quando descansa por 429 (vale para o processo todo)
    _fora_do_ar: dict = {}                  # modelo -> instante (monotonic) até quando fica fora da fila por 404/400 unsupported

    # --- chamada crua (stdlib, com tentativas para 429/5xx)
    def _gerar(self, sistema: str | None, partes: list[str], *, max_saida: int = 32000, json_saida: bool = True,
               ferramentas: list | None = None, prazo_s: float | None = None) -> tuple[str, dict]:
        """`prazo_s`: teto da chamada inteira, com todas as tentativas e esperas (padrão PRAZO_PADRAO_S). Quem é opcional
        (crítico, olho de IA, teste da tela Sistema) passa um teto curto para não segurar o filme."""
        corpo = {"contents": [{"role": "user", "parts": [({"text": t} if isinstance(t, str) else t) for t in partes]}],
                 "generationConfig": {"maxOutputTokens": max_saida, **({"responseMimeType": "application/json"} if json_saida else {})}}
        if ferramentas:                                  # ex.: [{"googleSearch": {}}] (busca na web; não combina com JSON forçado)
            corpo["tools"] = ferramentas
        if sistema:
            corpo["systemInstruction"] = {"parts": [{"text": sistema}]}
        ultimo: Exception | None = None
        cls = type(self)
        fixo = self.fixo                 # 21/12: vira False quando o modelo escolhido fica sem cota e a fila assume (ver o 429)
        fila = list(getattr(self, "_fila", MODELOS))
        prazo = float(prazo_s or PRAZO_PADRAO_S)
        fim = time.monotonic() + prazo

        def ordem(fora=()) -> list:
            """Quem tentar agora: a fila manda (do mais forte ao mais fraco). Modelo fora do ar (404/400) fica de fora enquanto
            durar o prazo (a não ser que não sobre ninguém); modelo em descanso por cota (429) vai para o fim."""
            if fixo:
                return [self.modelo]
            agora = time.monotonic()
            base = [m for m in fila if m not in fora] or [self.modelo]
            base = [m for m in base if cls._fora_do_ar.get(m, 0.0) <= agora] or base
            vivos = [m for m in base if cls._descanso.get(m, 0.0) <= agora]
            return vivos + sorted((m for m in base if m not in vivos), key=lambda m: cls._descanso.get(m, 0.0))
        if fixo:
            # o escolhido na tela vale a cada chamada (a anterior pode ter passado a vez); descansando por cota, a fila começa já
            self.modelo = getattr(self, "_escolhido", None) or self.modelo
            if cls._descanso.get(self.modelo, 0.0) > time.monotonic() and any(m != self.modelo for m in fila):
                fixo = False
        candidatos = ordem()
        tentados: set = set()
        falhas_rede = sobrecarga = quedas = voltas_cota = 0
        for tentativa in range(6 + 3 * len(fila)):
            if not candidatos:
                raise RuntimeError(f"Gemini não respondeu: {ultimo}")
            resta = fim - time.monotonic()
            if resta <= 1 and ultimo is not None:               # o teto da chamada inteira (tentativas + esperas) acabou
                raise RuntimeError(f"Gemini não respondeu em {int(prazo)} s: {ultimo}")
            self.modelo = candidatos[0]
            url = f"{BASE}{self.modelo}:generateContent?key={self.chave}"
            t0 = time.monotonic()
            try:
                rq = urllib.request.Request(url, data=json.dumps(corpo).encode(), headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(rq, timeout=max(5, min(TEMPO_CHAMADA_S, resta))) as f:
                    d = json.loads(f.read())
                if not fixo:
                    cls._melhor = self.modelo                     # informativo (tela Sistema); a ordem continua sendo a da fila
                    cls._descanso.pop(self.modelo, None)
                    cls._fora_do_ar.pop(self.modelo, None)
                break
            except urllib.error.HTTPError as e:
                ultimo = RuntimeError(f"Gemini HTTP {e.code} ({self.modelo}): {e.read().decode()[:300]}")
                corpo_erro = str(ultimo).lower()
                recusou = e.code == 400 and ("unsupported" in corpo_erro or "not supported" in corpo_erro) and not fixo
                if e.code == 404 or recusou:                    # fora do ar, não liberado ou não faz este tipo de pedido: o próximo
                    cls._melhor = None                          # 04/12: o guardado saiu do ar e o editor travava nele
                    if not fixo:                           # 09/12: sai da fila por tempo (antes só saía se o _melhor fosse zerado)
                        cls._fora_do_ar[self.modelo] = time.monotonic() + COOLDOWN_FORA_S
                    feito = candidatos.pop(0)
                    if not candidatos:
                        candidatos = [m for m in fila if m != feito and m not in tentados]
                    tentados.add(feito)
                    if candidatos:
                        continue
                if e.code not in (429, 500, 502, 503, 504):
                    raise ultimo from None
                if e.code == 429 and not fixo:
                    # 09/12 (teste no ar): 429 é cota do modelo, não soluço. Insistir 3 vezes em cada um gastava 3 min e a fila
                    # nunca chegava nos modelos com cota (crítico e olho de IA ficaram sem resposta). Agora o modelo descansa
                    # COOLDOWN_429_S (as chamadas seguintes já pulam ele) e o próximo da fila assume na hora.
                    cls._descanso[self.modelo] = time.monotonic() + COOLDOWN_429_S
                    if cls._melhor == self.modelo:
                        cls._melhor = None
                    tentados.add(candidatos.pop(0))
                    if candidatos:
                        time.sleep(1)
                        continue
                    voltas_cota += 1                             # a fila inteira respondeu 429 nesta volta
                    espera = min(ESPERA_MAX_S, 10 * voltas_cota)
                    if voltas_cota >= RODADAS_429 or time.monotonic() + espera >= fim:
                        raise RuntimeError(f"Gemini sem cota agora em nenhum modelo da fila: {ultimo}") from None
                    tentados.clear()
                    time.sleep(espera)
                    candidatos = ordem()
                    continue
                if e.code == 429:
                    # 09/12 (revisão): modelo FIXO (tela Sistema) sem cota não espera o prazo inteiro (eram ~10 min parados):
                    # RODADAS_429 tentativas com espera curta e depois erro claro, para o outro cérebro assumir.
                    voltas_cota += 1
                    espera = min(ESPERA_MAX_S, 10 * voltas_cota)
                    if voltas_cota >= RODADAS_429 or time.monotonic() + espera >= fim:
                        # 21/12 (pedido do dono: "sem dar erro"): o modelo escolhido na tela sem cota não derruba o filme. A fila
                        # assume, do mais forte ao mais fraco, e a próxima chamada tenta o escolhido de novo
                        escolhido = self.modelo
                        self._escolhido = escolhido
                        cls._descanso[escolhido] = time.monotonic() + COOLDOWN_429_S
                        fixo = False
                        tentados.add(escolhido)
                        candidatos = [m for m in ordem() if m != escolhido]
                        if not candidatos or time.monotonic() >= fim - 1:
                            raise RuntimeError(f"Gemini sem cota agora no modelo escolhido ({escolhido}): {ultimo}") from None
                        voltas_cota = 0
                        continue
                    time.sleep(espera)
                    continue
                # 09/12: 5xx três vezes seguidas: o próximo da fila assume em vez de o projeto ficar minutos parado no mesmo modelo
                sobrecarga += 1
                if sobrecarga >= 3 and not fixo:
                    sobrecarga = 0
                    cls._melhor = None
                    feito = candidatos.pop(0)
                    tentados.add(feito)
                    if not candidatos:
                        candidatos = [m for m in fila if m not in tentados]
                    if candidatos:
                        continue
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                ultimo = e
                pendurou = isinstance(getattr(e, "reason", e), TimeoutError) or time.monotonic() - t0 > ESPERA_MAX_S
                if pendurou:                                    # 09/12: a chamada pendurada não segura o projeto por horas
                    falhas_rede += 1
                    if falhas_rede >= MAX_FALHAS_REDE:
                        raise RuntimeError(f"Gemini não respondeu ({self.modelo}, {falhas_rede} tentativas): {e}") from None
                    outros = [m for m in fila if m != self.modelo and m not in tentados]
                    if outros and not fixo:                # modelo lento: o próximo da fila assume, como na sobrecarga
                        cls._melhor = None
                        tentados.add(self.modelo)
                        candidatos = outros
                        continue
                else:                                           # queda rápida (DNS, conexão recusada): mais fôlego, espera curta
                    quedas += 1
                    if quedas >= MAX_QUEDAS_REDE:
                        raise RuntimeError(f"Gemini fora de alcance ({self.modelo}, {quedas} tentativas): {e}") from None
                    time.sleep(min(ESPERA_MAX_S, 2 * (2 ** (quedas - 1))))
                    continue
            time.sleep(max(0.0, min(ESPERA_MAX_S, 2 * (2 ** min(tentativa, 5)), fim - time.monotonic())))
        else:
            raise RuntimeError(f"Gemini não respondeu: {ultimo}")
        c = (d.get("candidates") or [{}])[0]
        texto = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []) if not p.get("thought"))
        if c.get("finishReason") == "MAX_TOKENS":
            raise RuntimeError("o Gemini estourou o limite de saída")
        m = d.get("usageMetadata") or {}
        entrada, saida = int(m.get("promptTokenCount", 0) or 0), int((m.get("candidatesTokenCount", 0) or 0) + (m.get("thoughtsTokenCount", 0) or 0))
        pe, ps = precos(self.modelo)
        uso = {"modelo": self.modelo, "entrada": entrada, "entrada_cache": 0, "cache_escrito": 0, "saida": saida,
               "custo_usd": round((entrada * pe + saida * ps) / 1e6, 5), "estimado": True, "cerebro": "gemini", "s": round(time.monotonic() - t0, 1)}
        return texto, uso

    def _direcao(self, sistema: str, catalogo_txt: str, cauda: list[str], esquema: dict, prazo_s: float | None = None) -> tuple[dict, dict]:
        from motor.cerebro.anthropic_api import contrato_texto
        import jsonschema
        partes = ["CATÁLOGO DO MATERIAL\n" + catalogo_txt, *cauda, LIMITES, COBERTURA,
                  "Responda APENAS com um objeto JSON da direção que cumpra este contrato:\n" + contrato_texto(esquema)]
        usos = []
        texto, u = self._gerar(sistema, partes, prazo_s=prazo_s)
        usos.append(u)

        def total(**extra) -> dict:
            tot = orcamento.somar(usos)
            return dict(usos[0], custo_usd=tot["custo_usd"], entrada=tot["entrada"], saida=tot["saida"], correcoes=len(usos) - 1, **extra)
        for volta in range(REMENDOS + 1):
            try:
                obj = json.loads(_json(texto))
                erros = [f"{'/'.join(map(str, e.absolute_path))}: {e.message[:140]}" for e in list(jsonschema.Draft202012Validator(esquema).iter_errors(obj))[:8]]
            except json.JSONDecodeError as e:
                obj, erros = None, [f"JSON inválido: {e}"]
            if not erros:
                return obj, total()
            if volta == REMENDOS:
                break
            try:
                texto, u = self._gerar(sistema, [*partes, "SUA RESPOSTA ANTERIOR:\n" + texto[:12000],
                                                 "A validação reprovou:\n- " + "\n- ".join(erros) + "\nDevolva o JSON COMPLETO corrigido."],
                                       prazo_s=prazo_s)
            except Exception as e:  # noqa: BLE001 - 09/12 (revisão): as chamadas anteriores já foram cobradas; o custo viaja na exceção
                e.uso_pago = total(falhou=True)
                raise
            usos.append(u)
        return obj if isinstance(obj, dict) else {}, total(erros_finais=erros)

    # --- interface do cérebro
    def dirigir(self, *, sistema: str, catalogo_txt: str, pedido_txt: str, esquema: dict, maximo_saida: int = 4000) -> tuple[dict, dict]:
        return self._direcao(sistema, catalogo_txt, [pedido_txt], esquema)

    # 16/12 (releitura, onda 5): o crítico adversarial vê os quadros-chave do filme proposto (miniaturas da análise)
    ve_imagens = True

    def criticar(self, *, sistema: str, catalogo_txt: str, direcao: dict, pedido_txt: str, esquema: dict, problemas: list[str] | None = None,
                 imagens: list[dict] | None = None) -> tuple[dict, dict]:
        from motor.cerebro import prompts_texto
        import base64
        olhos: list = []
        for im in (imagens or [])[:6]:
            olhos += [f"QUADRO-CHAVE ({im.get('papel', '')}, {im.get('t_filme', 0) or 0:.1f} s do filme)",
                      {"inlineData": {"mimeType": im.get("mime") or "image/jpeg", "data": base64.b64encode(im["dados"]).decode("ascii")}}]
        cauda = [*olhos, pedido_txt, "DIREÇÃO PROPOSTA\n" + json.dumps(direcao, ensure_ascii=False) + "\n\nPROBLEMAS DO RESOLVEDOR\n"
                 + ("\n".join(f"- {p}" for p in problemas) if problemas else "- nenhum") + "\n\n" + prompts_texto("critico")]
        return self._direcao(sistema, catalogo_txt, cauda, esquema, prazo_s=PRAZO_OPCIONAL_S)   # opcional: não segura o filme

    def leve(self, *, tarefa: str, texto: str, esquema: dict | None = None) -> tuple[dict | str, dict]:
        instr = {"reprovacao": "O dono da creat.MTT reprovou uma versão com o motivo abaixo. Transforme em UMA regra de direção curta e UMA checagem verificável.",
                 "tipo_video": "Classifique o pedido em um tipo: evento, empresa, daily_vlog, anuncio, depoimento, bastidor. Responda só o tipo.",
                 "legenda_post": "Escreva a legenda do post do Instagram em português do Brasil, até 300 caracteres, terminando com @creat.mtt."}.get(tarefa, tarefa)
        # 21/12 (série da batida de loja: a pauta caiu na divisão por palavras): o modelo que pensa gasta a saída com o raciocínio
        # e 4000 não cabia (o Gemini «estourava o limite» e a reserva era o Claude sem crédito). Folga de sobra, e o contrato vai
        # escrito no pedido: o Gemini não recebe o esquema por fora como o Claude
        partes = [f"{instr}\n\n{texto}"]
        if esquema:
            from motor.cerebro.anthropic_api import contrato_texto
            partes.append("Responda APENAS com um objeto JSON que cumpra este contrato:\n" + contrato_texto(esquema))
        t, u = self._gerar(None, partes, max_saida=LEVE_SAIDA, json_saida=bool(esquema), prazo_s=PRAZO_LEVE_S)
        return (json.loads(_json(t)) if esquema else t.strip()), u
