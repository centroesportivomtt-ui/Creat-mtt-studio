"""Qual cérebro dirige o editor, escolhido pelo dono na tela Sistema (pedido de 03/12/2026: "tem que ter a opção de trocar o
cérebro", sem depender do Claude). Guardado em <dados>/config/cerebro.json; sem arquivo, vale a variável EDITOR_CEREBRO.

- cerebro: "gemini" (Google Vertex, EDITOR_VERTEX_KEY) ou "anthropic" (Claude, EDITOR_ANTHROPIC_KEY);
- modelo: "" = automático (o mais forte que a conta alcança, na ordem de gemini_vertex.MODELOS) ou um id fixo da lista.

Vale para a direção, a crítica, o conserto e o olho de IA. Se o cérebro escolhido falhar, a direção ainda tenta o outro
(direcao._outro_cerebro), como antes.
"""
from __future__ import annotations

import json
import os
import pathlib

CEREBROS = {"gemini": "Gemini (Google)", "anthropic": "Claude (Anthropic)"}
MODELOS_GEMINI = {
    "": "Automático: o mais forte que a conta alcança",
    "gemini-4-carbon": "Gemini 4 Carbon (o mais forte; liberado na conta)",
    "gemini-4-argon": "Gemini 4 Argon (reserva do Carbon)",
    "gemini-4-neon": "Gemini 4 Neon (o Google ainda limita a conta)",
    "gemini-4-hydrogen": "Gemini 4 Hydrogen (rápido e barato)",
    "gemini-3.1-pro-preview": "Gemini 3.1 Pro",
    "gemini-3.8-flash": "Gemini 3.8 Flash (o mais barato)",
}
MODELOS_CLAUDE = {
    "": "Padrão do servidor",
    "claude-fable-5-2": "Claude Fable 5.2 (o mais inteligente)",
    "claude-opus-5-5": "Claude Opus 5.5",
    "claude-sonnet-5-5": "Claude Sonnet 5.5 (mais barato)",
}
CHAVES = {"gemini": "EDITOR_VERTEX_KEY", "anthropic": ("EDITOR_ANTHROPIC_KEY", "ANTHROPIC_API_KEY")}


def _arq(cfg=None) -> pathlib.Path:
    if cfg is None:
        from motor import config
        cfg = config.carregar()
    return pathlib.Path(cfg.dados) / "config" / "cerebro.json"


def tem_chave(nome: str) -> bool:
    ch = CHAVES.get(nome)
    ch = (ch,) if isinstance(ch, str) else (ch or ())
    return any(os.environ.get(c, "").strip() for c in ch)


def ler(cfg=None) -> dict:
    """{"cerebro", "modelo", "origem": "tela"|"servidor"} do que vale agora."""
    try:
        d = json.loads(_arq(cfg).read_text(encoding="utf-8"))
        if d.get("cerebro") in CEREBROS:
            lista = MODELOS_GEMINI if d["cerebro"] == "gemini" else MODELOS_CLAUDE
            return {"cerebro": d["cerebro"], "modelo": str(d.get("modelo") or "") if d.get("modelo") in lista else "",
                    "origem": "tela"}
    except (OSError, ValueError):
        pass
    env = (os.environ.get("EDITOR_CEREBRO") or "").strip()
    return {"cerebro": env if env in CEREBROS else "gemini", "modelo": (os.environ.get("EDITOR_VERTEX_MODELO") or "").strip(),
            "origem": "servidor"}


def gravar(cerebro: str, modelo: str = "", cfg=None) -> dict:
    if cerebro not in CEREBROS:
        raise ValueError(f"cérebro desconhecido: {cerebro}")
    if modelo and modelo not in (MODELOS_GEMINI if cerebro == "gemini" else MODELOS_CLAUDE):
        raise ValueError(f"modelo desconhecido para {cerebro}: {modelo}")
    if not tem_chave(cerebro):
        raise ValueError(f"o servidor não tem a chave do {CEREBROS[cerebro]}")
    p = _arq(cfg)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"cerebro": cerebro, "modelo": modelo}), encoding="utf-8")
    os.replace(tmp, p)
    limpar_claude_sem_credito()        # o dono escolheu de novo: a conversa volta a seguir a tela
    return ler(cfg)


def cerebro_efetivo(cfg) -> str | None:
    """O que a tela escolheu (None = vale o EDITOR_CEREBRO do servidor, inclusive fixture/sessão nos testes)."""
    try:
        d = json.loads(_arq(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    c = d.get("cerebro")
    return c if c in CEREBROS and tem_chave(c) else None


def modelo_gemini(cfg=None) -> str:
    """Modelo Gemini fixado (variável do servidor manda; depois a tela); "" = automático."""
    env = (os.environ.get("EDITOR_VERTEX_MODELO") or "").strip()
    if env:
        return env
    try:
        d = json.loads(_arq(cfg).read_text(encoding="utf-8"))
        m = str(d.get("modelo") or "")
        return m if d.get("cerebro") == "gemini" and m in MODELOS_GEMINI else ""
    except (OSError, ValueError):
        return ""


def modelo_claude(cfg=None) -> str:
    """Modelo do Claude escolhido na tela ("" = o do servidor, EDITOR_MODELO_DIRECAO)."""
    try:
        d = json.loads(_arq(cfg).read_text(encoding="utf-8"))
        m = str(d.get("modelo") or "")
        return m if d.get("cerebro") == "anthropic" and m in MODELOS_CLAUDE else ""
    except (OSError, ValueError):
        return ""


# ---------------- a conversa (09/12/2026: o crédito do Claude acabou e a conversa parava em todo turno) ----------------
SEM_CREDITO_VALE_S = 6 * 3600       # depois de um "sem crédito" do Claude, a conversa fica no Gemini por 6 h (neste processo)
_claude_sem_credito_em = 0.0


def marcar_claude_sem_credito() -> None:
    global _claude_sem_credito_em
    import time
    _claude_sem_credito_em = time.time()


def limpar_claude_sem_credito() -> None:
    global _claude_sem_credito_em
    _claude_sem_credito_em = 0.0


def claude_sem_credito() -> bool:
    import time
    return bool(_claude_sem_credito_em) and time.time() - _claude_sem_credito_em < SEM_CREDITO_VALE_S


def sem_credito(status: int | None, texto: str) -> bool:
    """A resposta do Claude é de falta de crédito (402, ou 400/403 com a mensagem de saldo/cobrança)?"""
    baixo = (texto or "").lower()
    if status is None:
        return "credit balance" in baixo or "purchase credits" in baixo
    return status == 402 or (status in (400, 403) and any(x in baixo for x in ("credit balance", "billing", "purchase credits")))


def erro_sem_credito(e: BaseException) -> bool:
    """A exceção (do SDK da Anthropic ou embrulhada) diz que o Claude está sem crédito?"""
    status = getattr(e, "status_code", None)
    if status is None:
        status = getattr(getattr(e, "response", None), "status_code", None)
    return sem_credito(status if isinstance(status, int) else None, str(e))


def marcar_se_sem_credito(e: BaseException) -> bool:
    """21/12: quem viu o Claude responder "sem crédito" marca o processo; ninguém tenta o Claude de novo por SEM_CREDITO_VALE_S."""
    if erro_sem_credito(e):
        marcar_claude_sem_credito()
        return True
    return False


def cerebro_conversa(cfg) -> str:
    """Quem responde na conversa: "falso" (testes), "gemini" ou "anthropic".
    Gemini quando: EDITOR_CONVERSA_CEREBRO=gemini, EDITOR_MODELO_CONVERSA=gemini-..., a tela Sistema escolheu o Gemini, falta a
    chave do Claude ou o Claude respondeu "sem crédito" há menos de 6 h. Sempre exige EDITOR_VERTEX_KEY."""
    pedido = str(getattr(cfg, "conversa_cerebro", "anthropic") or "anthropic")
    if pedido == "falso":
        return "falso"
    if not tem_chave("gemini"):
        return "anthropic"
    if pedido == "gemini" or (os.environ.get("EDITOR_MODELO_CONVERSA") or "").strip().startswith("gemini-"):
        return "gemini"
    # 21/12: sem arquivo da tela, vale o cérebro do servidor (EDITOR_CEREBRO=gemini também manda a conversa direto ao Gemini)
    if (cerebro_efetivo(cfg) or str(getattr(cfg, "cerebro", "") or "")) == "gemini" or not tem_chave("anthropic") or claude_sem_credito():
        return "gemini"
    return "anthropic"


def modelo_conversa_gemini(cfg=None) -> str:
    """Modelo Gemini fixado para a conversa ("" = automático, o primeiro da fila que a conta alcança)."""
    env = (os.environ.get("EDITOR_MODELO_CONVERSA") or "").strip()
    return env if env.startswith("gemini-") else modelo_gemini(cfg)


def opcoes() -> dict:
    return {"cerebros": [{"id": k, "nome": v, "disponivel": tem_chave(k)} for k, v in CEREBROS.items()],
            "modelos_gemini": [{"id": k, "nome": v} for k, v in MODELOS_GEMINI.items()],
            "modelos_claude": [{"id": k, "nome": v} for k, v in MODELOS_CLAUDE.items()]}


def nome_modelo(mid: str | None) -> str:
    """'gemini-4-carbon' -> 'Gemini 4 Carbon'; 'claude-opus-5-5' -> 'Claude Opus 5.5' (para a tela)."""
    m = str(mid or "")
    rot = MODELOS_GEMINI.get(m) or MODELOS_CLAUDE.get(m)
    if rot and m:
        return rot.split(" (")[0]
    if m.startswith("gemini-"):
        return "Gemini " + " ".join(x.capitalize() for x in m[7:].replace("-preview", "").split("-"))
    if m.startswith("claude-"):
        partes = m[7:].split("-")
        return "Claude " + partes[0].capitalize() + (" " + ".".join(partes[1:]) if len(partes) > 1 else "")
    return m
