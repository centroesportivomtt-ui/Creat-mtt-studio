"""Cérebro reserva 'gemini' (Google Vertex AI, chave EDITOR_VERTEX_KEY): dirige quando o crédito da API do Claude acaba.

Pedido do Marcos (29/11): ele tem crédito do Google parado e o editor só sabia usar o Claude. A direção é a mesma de sempre:
sistema + catálogo + pedido entram, sai o JSON da direção, validado contra o direcao.schema.json COMPLETO (o Vertex não aceita
pattern/maxLength no responseSchema; então o contrato vai no texto). Erro de contrato (23/12, motor/cerebro/conserto.py): primeiro
o conserto no código, de graça; o que sobrar vira um remendo curto, só com os campos errados; a direção inteira só volta ao modelo
se nem isso resolver.
Mesma interface do CerebroAnthropic: dirigir/criticar/leve devolvem (resultado, uso). O custo é estimado pela tabela abaixo
(US$ por milhão de tokens; conferir no console do Google, é só para o livro de gastos)."""
from __future__ import annotations

import datetime
import json
import logging
import re
import os
import time
import urllib.error
import urllib.request

from motor.cerebro import conserto, orcamento
from motor.cerebro.conserto import LIMITES_DIRECAO, json_do_texto as _json

log = logging.getLogger("motor.cerebro.gemini")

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
REMENDOS = 2                 # chamadas a mais, no máximo, para acertar o contrato: um remendo curto e a direção inteira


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
PRAZO_OPCIONAL_S = 150       # olho de IA e checagens pequenas: se não vier nisso, o filme segue sem eles
LEVE_SAIDA = 24000           # saída da chamada leve (pauta, tipo, regra): o raciocínio do modelo conta dentro deste teto
PRAZO_LEVE_S = 300

# 21/12 (pedido do dono: o editor roda só com o Gemini, no nível MÁXIMO de inteligência, sem dar erro). O raciocínio é pedido
# por modelo, no máximo que cada um aceita (https://docs.cloud.google.com/vertex-ai/generative-ai/docs/thinking, lida em
# 21/12/2026: 3.1 Pro, Carbon e Argon vão até HIGH; Neon e Hydrogen até XHIGH). Modelo fora da tabela (os extras da aba
# Atualizações, os flash) vai sem o campo: vale o padrão dele. EDITOR_GEMINI_PENSAR baixa o nível sem deploy:
# max (padrão) | alto | medio | padrao (não envia o campo).
NIVEIS = ("LOW", "MEDIUM", "HIGH", "XHIGH")
PENSAR_MAX = {"gemini-3.1-pro-preview": "HIGH", "gemini-4-carbon": "HIGH", "gemini-4-argon": "HIGH",
              "gemini-4-neon": "XHIGH", "gemini-4-hydrogen": "XHIGH"}
# O raciocínio conta dentro de maxOutputTokens: a direção e o crítico pensam no máximo e ainda escrevem o JSON inteiro.
SAIDA_DIRECAO = 64000
SAIDA_RESERVA = 32000        # modelo que recusa 64000 (400 citando maxOutputTokens) refaz com este teto
TEMPO_CHAMADA_PENSANDO_S = 540   # chamada que pensa no máximo e escreve uma direção inteira leva mais que uma comum
PRAZO_DIRECAO_S = 900        # direção: o teto da chamada inteira cabe uma chamada pensando e uma troca de modelo
REMENDO_MIN_S = 240          # refazer a direção inteira leva 3 a 6 min: com menos que isto ele só estouraria o prazo
RESTO_MIN_S = 90             # sobra mínima do prazo para ainda valer outra chamada (refazer um nível abaixo, o remendo curto)
# 21/12: o crítico reescreve a direção inteira (3 a 6 min); com 150 s ele quase nunca chegava.
# 22/12 (p_484280532a, Gemini 4): o 1º modelo pendurou 540 s dos 600 e o seguinte ficou com 60 s: 10 min parados e crítica nenhuma.
# Agora cabem as duas chamadas: a 1ª desiste em TEMPO_CRITICO_S e a 2ª (outro modelo, um nível de raciocínio abaixo) tem tempo.
PRAZO_CRITICO_S = 900
TEMPO_CRITICO_S = 480


def nivel_pensar(modelo: str, rebaixar: int = 0) -> str | None:
    """O thinkingLevel que vai para este modelo (None = não enviar o campo). `rebaixar` desce n níveis (refazer depois de
    estourar a saída)."""
    teto = PENSAR_MAX.get(modelo or "")
    if not teto or modelo in CerebroGemini._sem_pensar:
        return None
    pedido = (os.environ.get("EDITOR_GEMINI_PENSAR") or "max").strip().lower()
    if pedido in ("padrao", "padrão", "0", "nao", "não", "off"):
        return None
    i = NIVEIS.index(teto)
    if pedido == "alto":
        i = min(i, NIVEIS.index("HIGH"))
    elif pedido in ("medio", "médio"):
        i = min(i, NIVEIS.index("MEDIUM"))
    return NIVEIS[max(0, i - max(0, int(rebaixar or 0)))]


def limitar_nivel(modelo: str, pedido: str | None) -> str | None:
    """Para a conversa: o nível que ela pediu, sem passar do que o modelo aceita (fora da tabela ou que recusou: None)."""
    teto = nivel_pensar(modelo)
    if not teto or str(pedido or "").upper() not in NIVEIS:
        return None
    return NIVEIS[min(NIVEIS.index(str(pedido).upper()), NIVEIS.index(teto))]


class EstouroGemini(RuntimeError):
    """O modelo parou em MAX_TOKENS (o raciocínio comeu a saída). A chamada foi cobrada: o custo viaja em `uso_pago` e o pedaço de
    resposta que chegou, em `texto` (22/12: a visão aproveita os itens que vieram inteiros em vez de pagar o bloco de novo).
    `definitivo`: repetir o mesmo pedido estoura de novo (quem roda o job não paga outra vez à toa)."""
    definitivo = True

    def __init__(self, msg: str, *, uso: dict, nivel: str | None, texto: str = ""):
        super().__init__(msg)
        self.texto = texto
        self.uso_pago = uso
        self.nivel = nivel
        self.modelo = uso.get("modelo")


def juntar_usos(usos: list[dict], **extra) -> dict:
    """Várias chamadas pagas numa linha só do livro (o modelo e os campos da última, as somas de todas)."""
    usos = [u for u in usos if isinstance(u, dict)]
    if not usos:
        return dict(extra)
    tot = orcamento.somar(usos)
    return dict(usos[-1], entrada=tot["entrada"], saida=tot["saida"], custo_usd=tot["custo_usd"], **extra)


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
    e dirigiu o filme): modelo novo nunca passa na frente dos fortes conhecidos. O teste da aba só prova que ele responde, não
    que dirige melhor nem quanto custa: ele entra logo depois dos fortes da lista fixa (o que não é da linha rápida antes do que
    é) e antes do primeiro flash. Para pô-lo na frente, alguém escolhe de propósito (EDITOR_VERTEX_MODELO)."""
    fortes = [m for m in extra if not _LEVE.search(m)]
    leves = [m for m in extra if _LEVE.search(m)]
    k = next((i for i, m in enumerate(MODELOS) if _LEVE.search(m)), len(MODELOS))
    return MODELOS[:k] + tuple(fortes) + tuple(leves) + MODELOS[k:]


def disponivel() -> bool:
    return bool(os.environ.get("EDITOR_VERTEX_KEY", "").strip())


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
        self._escolhido = fixo or None                       # nunca muda depois daqui (a instância é dividida entre threads)
        self._fila = modelos(cfg)
        self.modelo = fixo or type(self)._melhor or self._fila[0]

    # 09/12 (revisão): `_melhor` é só informativo (o último que respondeu, mostrado na tela Sistema). A ORDEM é sempre a da fila,
    # do mais forte ao mais fraco; quem deu 429 ou está fora do ar sai da frente por tempo e volta sozinho quando o prazo acaba.
    # Antes o `_melhor` ia na frente da fila e, depois de um único 429 no mais forte, o mais fraco ficava em primeiro para sempre.
    _melhor: str | None = None              # último modelo que respondeu (vale para o processo todo)
    _descanso: dict = {}                    # modelo -> instante (monotonic) até quando descansa por 429 (vale para o processo todo)
    _fora_do_ar: dict = {}                  # modelo -> instante (monotonic) até quando fica fora da fila por 404/400 unsupported
    _sem_pensar: set = set()                # 21/12: modelo que respondeu 400 ao thinkingLevel: vai sem o campo (processo todo)

    # --- chamada crua (stdlib, com tentativas para 429/5xx)
    def _gerar(self, sistema: str | None, partes: list[str], *, max_saida: int = 32000, json_saida: bool = True,
               ferramentas: list | None = None, prazo_s: float | None = None, pensar: bool = False, rebaixar: int = 0,
               modelo: str | None = None, tempo_s: float | None = None) -> tuple[str, dict]:
        """`prazo_s`: teto da chamada inteira, com todas as tentativas e esperas (padrão PRAZO_PADRAO_S). Quem é opcional
        (olho de IA, teste da tela Sistema) passa um teto curto para não segurar o filme.
        `pensar`: pede o raciocínio no máximo que cada modelo aceita (nivel_pensar), `rebaixar` níveis abaixo.
        `modelo`: só este modelo, sem fila (o teste de modelo novo da aba Atualizações).
        `tempo_s`: teto de CADA chamada; menor que o prazo, sobra tempo para o modelo seguinte assumir quando um pendura.

        21/12 (ULTRA com só Gemini: os 3 diretores dividem esta instância em threads): o modelo da vez é uma variável LOCAL.
        `self.modelo` só espelha, depois da resposta, o último que respondeu (para a tela); nada aqui decide por ele."""
        base = {"contents": [{"role": "user", "parts": [({"text": t} if isinstance(t, str) else t) for t in partes]}]}
        if ferramentas:                                  # ex.: [{"googleSearch": {}}] (busca na web; não combina com JSON forçado)
            base["tools"] = ferramentas
        if sistema:
            base["systemInstruction"] = {"parts": [{"text": sistema}]}
        saida_max = int(max_saida)

        def corpo_de(m: str) -> tuple[dict, str | None]:
            gc: dict = {"maxOutputTokens": saida_max, **({"responseMimeType": "application/json"} if json_saida else {})}
            nv = nivel_pensar(m, rebaixar) if pensar else None
            if nv:
                gc["thinkingConfig"] = {"thinkingLevel": nv}
            return {**base, "generationConfig": gc}, nv
        ultimo: Exception | None = None
        cls = type(self)
        fila = list(getattr(self, "_fila", MODELOS))
        if modelo:
            fixo, escolhido = True, modelo
        elif self.fixo:
            if getattr(self, "_escolhido", None) is None:     # instância montada à mão (testes): o modelo dela é o escolhido
                self._escolhido = self.modelo
            fixo, escolhido = True, self._escolhido
        else:
            fixo, escolhido = False, None
        prazo = float(prazo_s or PRAZO_PADRAO_S)
        fim = time.monotonic() + prazo
        tempo_chamada = float(tempo_s or (TEMPO_CHAMADA_PENSANDO_S if pensar else TEMPO_CHAMADA_S))

        def ordem(fora=()) -> list:
            """Quem tentar agora: a fila manda (do mais forte ao mais fraco). Modelo fora do ar (404/400) fica de fora enquanto
            durar o prazo (a não ser que não sobre ninguém); modelo em descanso por cota (429) vai para o fim."""
            if fixo:
                return [escolhido]
            agora = time.monotonic()
            base_f = [m for m in fila if m not in fora] or [fila[0] if fila else MODELO_PADRAO]
            base_f = [m for m in base_f if cls._fora_do_ar.get(m, 0.0) <= agora] or base_f
            vivos = [m for m in base_f if cls._descanso.get(m, 0.0) <= agora]
            return vivos + sorted((m for m in base_f if m not in vivos), key=lambda m: cls._descanso.get(m, 0.0))
        if fixo and not modelo:
            # o escolhido na tela vale a cada chamada; descansando por cota, a fila começa já (e ele volta quando o descanso acabar)
            if cls._descanso.get(escolhido, 0.0) > time.monotonic() and any(m != escolhido for m in fila):
                fixo = False
        candidatos = ordem()
        tentados: set = set()
        falhas_rede = sobrecarga = quedas = voltas_cota = 0
        atual = candidatos[0] if candidatos else MODELO_PADRAO
        nivel = None
        t0 = time.monotonic()
        for tentativa in range(8 + 3 * len(fila)):
            if not candidatos:
                raise RuntimeError(f"Gemini não respondeu: {ultimo}")
            resta = fim - time.monotonic()
            if resta <= 1 and ultimo is not None:               # o teto da chamada inteira (tentativas + esperas) acabou
                raise RuntimeError(f"Gemini não respondeu em {int(prazo)} s: {ultimo}")
            atual = candidatos[0]
            corpo, nivel = corpo_de(atual)
            # a chave vai só no cabeçalho (nunca na URL, que pode aparecer em log de erro)
            url = f"{BASE}{atual}:generateContent"
            t0 = time.monotonic()
            try:
                rq = urllib.request.Request(url, data=json.dumps(corpo).encode(),
                                            headers={"Content-Type": "application/json", "x-goog-api-key": self.chave})
                with urllib.request.urlopen(rq, timeout=max(5, min(tempo_chamada, resta))) as f:
                    d = json.loads(f.read())
                if not fixo:
                    cls._melhor = atual                           # informativo (tela Sistema); a ordem continua sendo a da fila
                    cls._descanso.pop(atual, None)
                    cls._fora_do_ar.pop(atual, None)
                break
            except urllib.error.HTTPError as e:
                bruto = e.read().decode(errors="replace")
                if self.chave:
                    bruto = bruto.replace(self.chave, "***")
                ultimo = RuntimeError(f"Gemini HTTP {e.code} ({atual}): {bruto[:300]}")
                corpo_erro = bruto.lower()
                if e.code == 400 and nivel and "thinking" in corpo_erro:
                    # 21/12: o modelo não aceita este nível de raciocínio: a MESMA chamada vai sem o campo, e o processo lembra
                    cls._sem_pensar.add(atual)
                    log.warning("Gemini: %s recusou o nível de raciocínio %s; segue sem o campo", atual, nivel)
                    continue
                if e.code == 400 and saida_max > SAIDA_RESERVA and ("maxoutputtokens" in corpo_erro or "max_output_tokens" in corpo_erro):
                    saida_max = SAIDA_RESERVA                    # o modelo não aceita o teto grande: o mesmo pedido com o menor
                    continue
                recusou = e.code == 400 and ("unsupported" in corpo_erro or "not supported" in corpo_erro) and not fixo
                if e.code == 404 or recusou:                    # fora do ar, não liberado ou não faz este tipo de pedido: o próximo
                    cls._melhor = None                          # 04/12: o guardado saiu do ar e o editor travava nele
                    if not fixo:                           # 09/12: sai da fila por tempo (antes só saía se o _melhor fosse zerado)
                        cls._fora_do_ar[atual] = time.monotonic() + COOLDOWN_FORA_S
                    feito = candidatos.pop(0)
                    tentados.add(feito)
                    if not candidatos and not modelo:          # o escolhido na tela saiu do ar: a fila assume (sem dar erro)
                        fixo = False
                        candidatos = [m for m in ordem() if m not in tentados]
                    if candidatos:
                        continue
                if e.code not in (429, 500, 502, 503, 504):
                    raise ultimo from None
                if e.code == 429 and not fixo:
                    # 09/12 (teste no ar): 429 é cota do modelo, não soluço. Insistir 3 vezes em cada um gastava 3 min e a fila
                    # nunca chegava nos modelos com cota (crítico e olho de IA ficaram sem resposta). Agora o modelo descansa
                    # COOLDOWN_429_S (as chamadas seguintes já pulam ele) e o próximo da fila assume na hora.
                    cls._descanso[atual] = time.monotonic() + COOLDOWN_429_S
                    if cls._melhor == atual:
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
                        if modelo:                               # teste de um modelo só: sem cota é a resposta
                            raise RuntimeError(f"Gemini sem cota agora no modelo testado ({atual}): {ultimo}") from None
                        # 21/12 (pedido do dono: "sem dar erro"): o modelo escolhido na tela sem cota não derruba o filme. A fila
                        # assume, do mais forte ao mais fraco, e a próxima chamada tenta o escolhido de novo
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
                        raise RuntimeError(f"Gemini não respondeu ({atual}, {falhas_rede} tentativas): {e}") from None
                    outros = [m for m in fila if m != atual and m not in tentados]
                    if outros and not fixo:                # modelo lento: o próximo da fila assume, como na sobrecarga
                        cls._melhor = None
                        tentados.add(atual)
                        candidatos = outros
                        if pensar:
                            rebaixar += 1                      # 22/12: quem assume tem menos prazo: pensa um nível abaixo e chega
                        continue
                else:                                           # queda rápida (DNS, conexão recusada): mais fôlego, espera curta
                    quedas += 1
                    if quedas >= MAX_QUEDAS_REDE:
                        raise RuntimeError(f"Gemini fora de alcance ({atual}, {quedas} tentativas): {e}") from None
                    time.sleep(min(ESPERA_MAX_S, 2 * (2 ** (quedas - 1))))
                    continue
            time.sleep(max(0.0, min(ESPERA_MAX_S, 2 * (2 ** min(tentativa, 5)), fim - time.monotonic())))
        else:
            raise RuntimeError(f"Gemini não respondeu: {ultimo}")
        self.modelo = atual                                   # só para a tela (o último que respondeu nesta instância)
        c = (d.get("candidates") or [{}])[0]
        texto = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []) if not p.get("thought"))
        m = d.get("usageMetadata") or {}
        entrada, saida = int(m.get("promptTokenCount", 0) or 0), int((m.get("candidatesTokenCount", 0) or 0) + (m.get("thoughtsTokenCount", 0) or 0))
        pe, ps = precos(atual)
        uso = {"modelo": atual, "entrada": entrada, "entrada_cache": 0, "cache_escrito": 0, "saida": saida,
               "custo_usd": round((entrada * pe + saida * ps) / 1e6, 5), "estimado": True, "cerebro": "gemini", "s": round(time.monotonic() - t0, 1)}
        if nivel:
            uso["pensar"] = nivel
        buscas = (c.get("groundingMetadata") or {}).get("webSearchQueries") or []
        if buscas:
            uso["buscas"] = len(buscas)
        if c.get("finishReason") == "MAX_TOKENS":
            # 21/12: a chamada foi cobrada; o custo viaja na exceção (antes sumia do livro)
            raise EstouroGemini(f"o Gemini estourou o limite de saída ({atual}, raciocínio {nivel or 'padrão'})", uso=uso, nivel=nivel, texto=texto)
        return texto, uso

    def _gerar_pensando(self, sistema: str | None, partes: list, **kw) -> tuple[str, dict]:
        """O raciocínio no máximo; se o modelo parar em MAX_TOKENS, refaz UMA vez um nível abaixo e soma as duas chamadas no uso.
        Se a segunda também falhar, a exceção dela leva `uso_pago` com o gasto das duas (nada some do livro)."""
        # 21/12 (batida de loja: a direção de correção passou de 12 minutos sem resposta): `prazo_s` é o teto da OPERAÇÃO. A
        # segunda chamada só ganha o que sobrou do prazo (antes ela ganhava o prazo inteiro de novo)
        fim = time.monotonic() + float(kw.get("prazo_s") or PRAZO_PADRAO_S)
        try:
            return self._gerar(sistema, partes, pensar=True, **kw)
        except EstouroGemini as e1:
            if not e1.nivel or e1.nivel == NIVEIS[0]:
                raise
            resta = fim - time.monotonic()
            if resta < RESTO_MIN_S:
                log.warning("Gemini: %s estourou a saída pensando em %s e não sobra prazo para refazer", e1.modelo, e1.nivel)
                raise
            log.warning("Gemini: %s estourou a saída pensando em %s; refaz um nível abaixo", e1.modelo, e1.nivel)
            try:
                t, u2 = self._gerar(sistema, partes, pensar=True, rebaixar=1, **{**kw, "prazo_s": resta})
            except Exception as e2:  # noqa: BLE001 - o custo das duas chamadas viaja na exceção
                e2.uso_pago = juntar_usos([e1.uso_pago, getattr(e2, "uso_pago", None)], falhou=True)
                raise
            return t, juntar_usos([e1.uso_pago, u2], refeito_por_limite=True)

    def _direcao(self, sistema: str, catalogo_txt: str, cauda: list[str], esquema: dict, prazo_s: float | None = None,
                 tempo_s: float | None = None) -> tuple[dict, dict]:
        partes = ["CATÁLOGO DO MATERIAL\n" + catalogo_txt, *cauda, LIMITES_DIRECAO, COBERTURA,
                  "Responda APENAS com um objeto JSON da direção que cumpra este contrato:\n" + conserto.contrato_texto(esquema)]
        usos = []
        # 21/12: o prazo é da direção INTEIRA (1ª resposta + remendos). Antes cada remendo ganhava o prazo todo de novo: no pior
        # caso a direção levava 3 x 900 s e o crítico 3 x 600 s, e o filme ficava parado em «o diretor está lendo o catálogo»
        fim = time.monotonic() + float(prazo_s or PRAZO_PADRAO_S)
        texto, u = self._gerar_pensando(sistema, partes, max_saida=SAIDA_DIRECAO, prazo_s=prazo_s, **({"tempo_s": tempo_s} if tempo_s else {}))
        usos.append(u)
        feitos: list[str] = []          # o que o código consertou de graça: vai no uso, para medir com que frequência acontece

        def total(**extra) -> dict:
            tot = orcamento.somar(usos)
            return dict(usos[0], custo_usd=tot["custo_usd"], entrada=tot["entrada"], saida=tot["saida"], correcoes=len(usos) - 1,
                        **({"consertos": feitos[:25]} if feitos else {}), **extra)

        def validar(o) -> tuple[list, list[str]]:
            feitos.extend(conserto.consertar_local(o, esquema, conserto.ids_conhecidos(catalogo_txt, o), amplo=True))
            b = conserto.erros_brutos(o, esquema)
            return b, conserto.frases(b)
        remendou = False
        while True:
            try:
                obj = json.loads(_json(texto))
                brutos, erros = validar(obj)
            except json.JSONDecodeError as e:
                obj, brutos, erros = None, [], [f"JSON inválido: {e}"]
            if brutos and not remendou and fim - time.monotonic() >= RESTO_MIN_S:
                remendou = True
                novo = self._remendo(obj, texto, brutos, catalogo_txt, usos, fim - time.monotonic())
                if novo is not None:
                    b2, e2 = validar(novo)
                    if len(b2) < len(brutos):
                        obj, brutos, erros = novo, b2, e2
            if not erros:
                return obj, total()
            if len(usos) > REMENDOS:
                break
            resta = fim - time.monotonic()
            if resta < REMENDO_MIN_S:                   # sem prazo para outra direção inteira: vale o que veio, com os erros ditos
                log.warning("Gemini: a direção gastou o prazo (%s erro(s) de contrato sem conserto)", len(erros))
                break
            anterior = texto if obj is None else json.dumps(obj, ensure_ascii=False)
            try:
                texto, u = self._gerar_pensando(sistema, [*partes, "SUA RESPOSTA ANTERIOR:\n" + anterior,
                                                          "A validação reprovou:\n- " + "\n- ".join(erros) + "\nDevolva o JSON COMPLETO corrigido."],
                                                max_saida=SAIDA_DIRECAO, prazo_s=resta, **({"tempo_s": tempo_s} if tempo_s else {}))
            except Exception as e:  # noqa: BLE001 - 09/12 (revisão): as chamadas anteriores já foram cobradas; o custo viaja na exceção
                if isinstance(getattr(e, "uso_pago", None), dict):      # 21/12: e o remendo que estourou também foi cobrado
                    usos.append(e.uso_pago)
                e.uso_pago = total(falhou=True)
                raise
            usos.append(u)
        return obj if isinstance(obj, dict) else {}, total(erros_finais=erros)

    def _remendo(self, obj, texto: str, erros: list, catalogo_txt: str, usos: list[dict], resta: float) -> dict | None:
        """23/12: só os campos com erro voltam ao modelo, com a resposta dele para contexto (centavos, no lugar da direção inteira):
        a resposta como veio, porque o valor certo pode estar numa chave de nome trocado que o conserto local apagou. O catálogo só vai
        junto quando o campo pede id de fala ou de momento: sem ele o modelo chutaria. O gasto entra em `usos`."""
        pedido, caminhos = conserto.pedido_de_remendo(erros)
        if not conserto.cabe_em_remendo(caminhos):
            return None
        com_id = "^F[" in pedido or "^M[" in pedido
        partes = [*(["CATÁLOGO DO MATERIAL\n" + catalogo_txt] if com_id else []), "SUA RESPOSTA ANTERIOR:\n" + _json(texto),
                  pedido + "\nde, ate e na_palavra são palavras DITAS na fala: use só palavras que já estão no valor, na mesma ordem. "
                  "id de fala (F) e de momento (M): só os que estão no catálogo."]
        try:
            resposta, u = self._gerar(None, partes, max_saida=LEVE_SAIDA, prazo_s=min(resta, PRAZO_LEVE_S), tempo_s=PRAZO_OPCIONAL_S,
                                       pensar=True, rebaixar=1)            # um nível abaixo, como o remendo do outro cérebro
        except Exception as e:  # noqa: BLE001 - o remendo é o caminho barato: se falhar, a direção inteira ainda pode ser refeita
            log.warning("Gemini: o remendo curto não veio (%s: %s)", type(e).__name__, str(e)[:200])
            if isinstance(getattr(e, "uso_pago", None), dict):
                usos.append(e.uso_pago)
            return None
        usos.append(u)
        return conserto.aplicar_remendo(obj, resposta, caminhos, conserto.ids_conhecidos(catalogo_txt, obj))

    # --- interface do cérebro
    def dirigir(self, *, sistema: str, catalogo_txt: str, pedido_txt: str, esquema: dict, maximo_saida: int = 4000) -> tuple[dict, dict]:
        return self._direcao(sistema, catalogo_txt, [pedido_txt], esquema, prazo_s=PRAZO_DIRECAO_S)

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
        # 21/12: o crítico reescreve a direção inteira pensando no máximo; o prazo é o dele (com 150 s ele quase nunca chegava)
        return self._direcao(sistema, catalogo_txt, cauda, esquema, prazo_s=PRAZO_CRITICO_S, tempo_s=TEMPO_CRITICO_S)

    def leve(self, *, tarefa: str, texto: str, esquema: dict | None = None) -> tuple[dict | str, dict]:
        instr = {"reprovacao": "O dono da creat.MTT reprovou uma versão com o motivo abaixo. Transforme em UMA regra de direção curta e UMA checagem verificável.",
                 "tipo_video": "Classifique o pedido em um tipo: evento, empresa, daily_vlog, anuncio, depoimento, bastidor. Responda só o tipo.",
                 "legenda_post": "Escreva a legenda do post do Instagram em português do Brasil, até 300 caracteres, terminando com @creat.mtt."}.get(tarefa, tarefa)
        # 21/12 (série da batida de loja: a pauta caiu na divisão por palavras): o modelo que pensa gasta a saída com o raciocínio
        # e 4000 não cabia (o Gemini «estourava o limite» e a reserva era o Claude sem crédito). Folga de sobra, o raciocínio no
        # máximo, e o contrato vai escrito no pedido: o Gemini não recebe o esquema por fora como o Claude
        partes = [f"{instr}\n\n{texto}"]
        if esquema:
            partes.append("Responda APENAS com um objeto JSON que cumpra este contrato:\n" + conserto.contrato_texto(esquema))
        t, u = self._gerar_pensando(None, partes, max_saida=LEVE_SAIDA, json_saida=bool(esquema), prazo_s=PRAZO_LEVE_S)
        return (json.loads(_json(t)) if esquema else t.strip()), u
