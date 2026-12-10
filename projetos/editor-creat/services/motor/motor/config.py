"""Configuração do motor, lida do ambiente (nomes em .env.example). Nada de segredo em código.

Regra: todo provedor pago fica DESLIGADO quando a chave não existe; o motor cai no provedor local.
"""
from __future__ import annotations

import os
import pathlib
from dataclasses import dataclass, field

RAIZ_REPO = pathlib.Path(__file__).resolve().parents[3]          # projetos/editor-creat
SCHEMAS = RAIZ_REPO / "packages" / "schemas"
KIT = RAIZ_REPO / "packages" / "kit"
MEMORIA = RAIZ_REPO / "memoria"


def _env(nome: str, padrao: str = "") -> str:
    return os.environ.get(nome, padrao).strip()


def _num_env(nome: str, padrao: float) -> float:
    """Número do ambiente; valor vazio, inválido ou <= 0 cai no padrão (nunca derruba o motor na partida)."""
    try:
        v = float(_env(nome) or padrao)
    except ValueError:
        return padrao
    return v if v > 0 else padrao


def _tem(nome: str) -> bool:
    if nome == "ANTHROPIC_API_KEY":
        return bool(chave_anthropic())
    return bool(_env(nome))


def chave_anthropic() -> str:
    """Chave da API da Anthropic do EDITOR. Nas sessões do Claude Code o nome ANTHROPIC_API_KEY é reservado (a plataforma não o
    repassa), por isso o editor lê primeiro EDITOR_ANTHROPIC_KEY; no servidor próprio qualquer um dos dois serve."""
    return (os.environ.get("EDITOR_ANTHROPIC_KEY") or os.environ.get("ANTHROPIC_API_KEY") or "").strip()


def cliente_anthropic():
    """Cliente oficial sempre apontado para api.anthropic.com com a chave do editor (ignora ANTHROPIC_BASE_URL do ambiente,
    que dentro do Claude Code aponta para o proxy da própria sessão)."""
    import anthropic
    return anthropic.Anthropic(api_key=chave_anthropic(), base_url=os.environ.get("EDITOR_ANTHROPIC_URL") or "https://api.anthropic.com")


def cliente_anthropic_async(cfg=None):
    """Cliente assíncrono da conversa com o editor (sempre o SDK oficial AsyncAnthropic; o laço não muda).
    - EDITOR_CONVERSA_CEREBRO=falso: o cérebro roteirizado (motor/conversa/falso.py), sem rede e sem chave;
    - cérebro da conversa "gemini" (motor/cerebro/escolha.cerebro_conversa): o tradutor para o Vertex (motor/conversa/gemini.py);
    - Claude: api.anthropic.com com a chave do editor; com EDITOR_VERTEX_KEY, um "sem crédito" do Claude passa a chamada
      para o Gemini sozinho (09/12/2026: o crédito acabou e a conversa parava em todo turno)."""
    cfg = cfg or carregar()
    from motor.cerebro import escolha
    modo = escolha.cerebro_conversa(cfg)
    if modo == "falso":
        from motor.conversa import falso
        return falso.cliente()
    if modo == "gemini":
        from motor.conversa import gemini
        return gemini.cliente(cfg)
    import anthropic
    url = os.environ.get("EDITOR_ANTHROPIC_URL") or "https://api.anthropic.com"
    if escolha.tem_chave("gemini"):
        from motor.conversa import gemini
        return anthropic.AsyncAnthropic(api_key=chave_anthropic(), base_url=url, http_client=gemini.ClienteClaudeComReserva(cfg))
    return anthropic.AsyncAnthropic(api_key=chave_anthropic(), base_url=url)


TETO_CONVERSA_MAX_USD = 3.00     # decisão do dono (25/11): teto travado no código; o ambiente só baixa


def _teto_conversa() -> float:
    try:
        v = float(_env("EDITOR_CONVERSA_TETO_USD_DIA", "3.00").replace(",", "."))
    except ValueError:
        v = TETO_CONVERSA_MAX_USD
    if v != v or v < 0:          # NaN ou negativo: vale o teto
        v = TETO_CONVERSA_MAX_USD
    return round(min(v, TETO_CONVERSA_MAX_USD), 2)


def _conversa_cerebro() -> str:
    """anthropic | gemini | falso. Em produção (EDITOR_AMBIENTE=producao, definido em deploy/iniciar.sh) o cérebro falso é
    ignorado: o dono nunca conversa com respostas roteirizadas por engano de configuração."""
    v = _env("EDITOR_CONVERSA_CEREBRO", "anthropic").lower()
    if v == "falso" and _env("EDITOR_AMBIENTE").lower() == "producao":
        import logging
        logging.getLogger("motor.config").error("EDITOR_CONVERSA_CEREBRO=falso ignorado em produção; a conversa usa o Claude")
        return "anthropic"
    return v


RETENCAO_CONVERSA_PADRAO = 90


def _retencao_conversa() -> int:
    """Dias que um capítulo fechado da conversa fica guardado (onda 3, seção 9). 0 = para sempre. Inválido ou negativo: 90,
    com aviso no log (nunca derruba o motor na partida)."""
    bruto = _env("EDITOR_CONVERSA_RETENCAO_DIAS", str(RETENCAO_CONVERSA_PADRAO))
    try:
        v = int(bruto)
    except ValueError:
        v = -1
    if v < 0:
        import logging
        logging.getLogger("motor.config").warning("EDITOR_CONVERSA_RETENCAO_DIAS=%r inválido; vale %d dias", bruto[:20], RETENCAO_CONVERSA_PADRAO)
        return RETENCAO_CONVERSA_PADRAO
    return v


# esforços que a API aceita no Opus 5.5 (skill claude-api, 27/11); a ordem importa: correção nunca passa do da direção
ESFORCOS = ("low", "medium", "high", "xhigh", "max")


def _esforco(nome: str, padrao: str) -> str:
    """Esforço do ambiente, validado (27/11): erro de digitação cai no padrão com aviso, em vez de virar 400 na API."""
    v = _env(nome, padrao).lower()
    if v not in ESFORCOS:
        import logging
        logging.getLogger("motor.config").warning("%s=%r inválido (use %s); vale %s", nome, v[:20], "/".join(ESFORCOS), padrao)
        return padrao
    return v


def _esforco_conversa() -> str:
    v = _env("EDITOR_CONVERSA_ESFORCO", "medium").lower()
    return v if v in ("low", "medium", "high") else "medium"


@dataclass(frozen=True)
class Config:
    dados: pathlib.Path = field(default_factory=lambda: pathlib.Path(_env("EDITOR_DADOS", str(RAIZ_REPO / "dados"))))
    armazenamento: str = field(default_factory=lambda: _env("EDITOR_ARMAZENAMENTO", "local"))       # local | r2
    transcricao: str = field(default_factory=lambda: _env("EDITOR_TRANSCRICAO", "faster-whisper"))  # faster-whisper | parakeet | scribe
    whisper_modelo: str = field(default_factory=lambda: _env("EDITOR_WHISPER_MODELO", "small"))
    # ouvido fino (onda 4, D40): o Whisper grande ouve de novo as falas no começo do catálogo; "0" ou vazio desliga.
    # Padrão turbo pela medição 1.11 (26/11, 4 núcleos, 60 s de fala): large-v3 com pico de 4.322 MB e 81 s; turbo 2.131 MB e 25 s
    whisper_modelo_fino: str = field(default_factory=lambda: _env("EDITOR_WHISPER_MODELO_FINO", "turbo"))
    # bloco 3 (03/12): o filtro de bastidor (a visão com Gemini que dá nota 1-5 a cada momento) roda no caminho padrão.
    # auto = vertex quando há EDITOR_VERTEX_KEY, senão local (heurística, custo zero). local | auto | vertex | gemini | claude-leve
    visao: str = field(default_factory=lambda: (_env("EDITOR_VISAO", "auto") or "auto").strip().lower())
    cerebro: str = field(default_factory=lambda: _env("EDITOR_CEREBRO", "fixture"))                # fixture | anthropic | sessao
    modelo_direcao: str = field(default_factory=lambda: _env("EDITOR_MODELO_DIRECAO", "claude-opus-5-5"))
    modelo_leve: str = field(default_factory=lambda: _env("EDITOR_MODELO_LEVE", "claude-haiku-5-5"))
    # 10/12 (dono: "verifique o que é melhor"): o crítico e os diretores rivais do ULTRA usam outro modelo que o diretor. Um olhar
    # independente acha o que o mesmo modelo não vê, e custa a metade. "" = o mesmo modelo da direção.
    modelo_critico: str = field(default_factory=lambda: _env("EDITOR_MODELO_CRITICO", "claude-opus-5-5"))
    modelo_rival: str = field(default_factory=lambda: _env("EDITOR_MODELO_RIVAL", "claude-opus-5-5"))
    # 27/11: três esforços separados. A direção fica no que o dono escolher; correção do contrato e crítico não herdam
    # o esforço da direção (com max no diretor, cada correção custaria 60 a 100 s a mais).
    esforco_direcao: str = field(default_factory=lambda: _esforco("EDITOR_ESFORCO_DIRECAO", "high"))
    esforco_correcao: str = field(default_factory=lambda: _esforco("EDITOR_ESFORCO_CORRECAO", "low"))
    esforco_critico: str = field(default_factory=lambda: _esforco("EDITOR_ESFORCO_CRITICO", "medium"))
    orcamento_entrada: int = field(default_factory=lambda: int(_env("EDITOR_ORCAMENTO_ENTRADA", "15000")))
    orcamento_saida: int = field(default_factory=lambda: int(_env("EDITOR_ORCAMENTO_SAIDA", "4000")))
    render: str = field(default_factory=lambda: _env("EDITOR_RENDER", "cpu"))                      # cpu | modal
    render_workers: int = field(default_factory=lambda: int(_env("EDITOR_RENDER_WORKERS", "3")))
    threads: int = field(default_factory=lambda: int(_env("EDITOR_THREADS", "2")))
    nice: int = field(default_factory=lambda: int(_env("EDITOR_NICE", "5")))
    publicacao: str = field(default_factory=lambda: _env("EDITOR_PUBLICACAO", "nenhuma"))          # nenhuma | metricool | meta
    motor_token: str = field(default_factory=lambda: _env("MOTOR_TOKEN"))
    som: str = field(default_factory=lambda: _env("MK_SOM"))
    # banco de sons reais (M6): índice local + download educado do archive.org, cache em <dados>/cache/sons_reais
    sfx_banco: str = field(default_factory=lambda: _env("EDITOR_SFX_BANCO"))                     # sqlite do kit (dev); vazio = cópia do motor
    sons_reais: str = field(default_factory=lambda: _env("EDITOR_SONS_REAIS", "1"))               # 1 ligado | 0 desligado
    sons_reais_mb: float = field(default_factory=lambda: _num_env("EDITOR_SONS_REAIS_MB", 150.0))     # teto de download por filme
    cache_sons_mb: float = field(default_factory=lambda: _num_env("EDITOR_CACHE_SONS_MB", 2000.0))   # teto do cache
    # conversa com o editor (docs/plano-conversa-25-11.md, seção 13.6)
    conversa: str = field(default_factory=lambda: _env("EDITOR_CONVERSA", "auto").lower())               # auto | 0
    conversa_cerebro: str = field(default_factory=_conversa_cerebro)                                      # anthropic | gemini | falso (nunca em produção)
    # com a conversa no Gemini (__post_init__), vira o modelo Gemini fixado ou o primeiro da fila (rótulo do capítulo e do pré-voo;
    # o modelo que respondeu de fato vem na resposta e vai para o livro)
    modelo_conversa: str = field(default_factory=lambda: _env("EDITOR_MODELO_CONVERSA", "claude-opus-5-5"))
    esforco_conversa: str = field(default_factory=_esforco_conversa)
    teto_conversa_usd_dia: float = field(default_factory=_teto_conversa)
    andamento_conversa: bool = field(default_factory=lambda: _env("EDITOR_CONVERSA_ANDAMENTO", "1") != "0")
    sse_novo: bool = field(default_factory=lambda: _env("EDITOR_SSE_NOVO", "1") != "0")
    retencao_conversa_dias: int = field(default_factory=_retencao_conversa)                               # 0 = para sempre
    # 09/12 (dono: "corrigir demora e não sei se mexe só no que pedi"): ajuste simples do dono (tirar uma fala, música mais
    # baixa, corrigir uma palavra) vai direto na direção da versão anterior, sem chamar o diretor (motor/etapas/ajuste_direto.py).
    # Padrão ligado; "0" desliga e todo ajuste volta a passar pelo diretor.
    ajuste_direto: bool = field(default_factory=lambda: _env("EDITOR_AJUSTE_DIRETO", "1") != "0")

    def __post_init__(self):
        if self.conversa_cerebro == "falso":
            return
        try:
            from motor.cerebro import escolha
            if escolha.cerebro_conversa(self) == "gemini" and not self.modelo_conversa.startswith("gemini-"):
                from motor.cerebro import gemini_vertex
                m = escolha.modelo_conversa_gemini(self) or gemini_vertex.modelos(self)[0]
                object.__setattr__(self, "modelo_conversa", m)
        except Exception:  # noqa: BLE001 - a escolha do cérebro nunca derruba a leitura da configuração
            import logging
            logging.getLogger("motor.config").exception("não consegui decidir o cérebro da conversa; vale %s", self.modelo_conversa)

    @property
    def banco(self) -> pathlib.Path:
        return self.dados / "motor.db"

    def provedor_efetivo(self, tipo: str) -> str:
        """Provedor que vai rodar de fato: o pedido, ou o local quando falta a chave do pago."""
        pedido = getattr(self, tipo)
        if tipo == "visao" and pedido == "auto":
            return "vertex" if _tem("EDITOR_VERTEX_KEY") else "local"
        chave = {
            ("armazenamento", "r2"): "R2_SECRET_ACCESS_KEY",
            ("transcricao", "scribe"): "ELEVENLABS_API_KEY",
            ("visao", "gemini"): "GEMINI_API_KEY",
            ("visao", "vertex"): "EDITOR_VERTEX_KEY",
            ("visao", "claude-leve"): "ANTHROPIC_API_KEY",
            ("cerebro", "anthropic"): "ANTHROPIC_API_KEY",
            ("cerebro", "gemini"): "EDITOR_VERTEX_KEY",
            ("render", "modal"): "MODAL_TOKEN_SECRET",
            ("publicacao", "metricool"): "METRICOOL_TOKEN",
            ("publicacao", "meta"): "META_ACCESS_TOKEN",
        }.get((tipo, pedido))
        if chave and not _tem(chave):
            return {"armazenamento": "local", "transcricao": "faster-whisper", "visao": "local",
                    "cerebro": "fixture", "render": "cpu", "publicacao": "nenhuma"}[tipo]
        return pedido


    def motivo_queda(self, tipo: str) -> str | None:
        """Por que o provedor efetivo não é o pedido (None quando roda o pedido). Vai para o passo da mesa e para a saúde."""
        pedido, efetivo = getattr(self, tipo), self.provedor_efetivo(tipo)
        if tipo == "visao" and pedido == "auto":
            return None if efetivo != "local" else "auto sem EDITOR_VERTEX_KEY: visão local (heurística)"
        if efetivo == pedido:
            return None
        chave = {("visao", "gemini"): "GEMINI_API_KEY", ("visao", "vertex"): "EDITOR_VERTEX_KEY",
                 ("visao", "claude-leve"): "ANTHROPIC_API_KEY"}.get((tipo, pedido))
        return f"{pedido} pedido sem {chave}: usando {efetivo}" if chave else f"{pedido} pedido: usando {efetivo}"


def carregar() -> Config:
    c = Config()
    c.dados.mkdir(parents=True, exist_ok=True)
    return c
