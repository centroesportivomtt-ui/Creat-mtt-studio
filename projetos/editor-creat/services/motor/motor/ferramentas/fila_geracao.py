"""FILA DE PEDIDOS DE GERAÇÃO (16/12, onda 6): quando a melhor ferramenta de uma função é um conector do dono (Adobe, DaVinci AI,
ElevenLabs, ImagineArt, Picsart, vidIQ, Higgsfield app) ou um app do PC dele pela Filmit, o servidor não consegue chamá-la.
O editor grava o pedido aqui (prompt, formato, onde entra no filme e prazo) e segue o filme com a próxima opção disponível
(motor/ferramentas_registro.escolher). Uma sessão do Claude, que tem os conectores, lista os pedidos abertos, gera, e devolve o
arquivo ao acervo com `concluir`; a próxima versão do filme já encontra o pedido concluído (o id é fixo pelo conteúdo).

Onde fica: um JSON por pedido no armazenamento, `fila_geracao/<id>.json` (sem disputa de escrita entre workers). O arquivo
devolvido vai para `acervo_gerado/<projeto>/<id>/<arquivo>`; música e efeito sonoro também entram na biblioteca da casa com
licença `gerada_ia` (motor/biblioteca.registrar), para o diretor e o resolvedor enxergarem. Cada conclusão é um uso registrado
(ferramentas_registro.registrar_uso).

uso (na máquina do motor, com EDITOR_DADOS do servidor):
    python -m motor.ferramentas.fila_geracao listar [--todos] [--projeto p_x]
    python -m motor.ferramentas.fila_geracao mostrar <id>
    python -m motor.ferramentas.fila_geracao concluir <id> <arquivo-ou-https> [--nota "..."] [--custo 0.12] [--sem-acervo]
    python -m motor.ferramentas.fila_geracao cancelar <id> --motivo "..."
"""
from __future__ import annotations

import hashlib
import io
import json
import pathlib
import re
import tempfile
import time

PREFIXO = "fila_geracao/"
PRAZO_PADRAO_H = 48
MAX_BAIXAR = 600 * 1024 * 1024
ESTADOS = ("aberto", "concluido", "cancelado")
# como a sessão do Claude atende cada plataforma (texto da lista; o nome da ferramenta do conector, quando há uma óbvia)
COMO_ATENDER = {
    "ElevenLabs": "conector ElevenLabs (creative_generate_speech / creative_generate_in_flow; saldo em account_get_usage)",
    "DaVinci AI": "conector DaVinci AI (generate_voice, generate_music, upscale_video; saldo em balance; get_cost antes)",
    "ImagineArt": "conector ImagineArt (generate_*; saldo em get_balance)",
    "Picsart": "conector Picsart (saldo em picsart_balance)",
    "vidIQ": "conector vidIQ (saldo em vidiq_balance)",
    "Higgsfield": "conector Higgsfield do app (generate_*; carteira diferente da API)",
    "Adobe": "conector Adobe (chamar adobe_mandatory_init primeiro)",
}


def _agora() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _chave(pid: str) -> str:
    if not re.fullmatch(r"g_[0-9a-f]{12}", str(pid or "")):
        raise ValueError(f"id de pedido inválido: {pid!r}")
    return f"{PREFIXO}{pid}.json"


def ident(*, projeto, funcao, ferramenta, prompt, onde_entra) -> str:
    """Id fixo pelo conteúdo: o mesmo pedido feito de novo (remontagem) cai no mesmo pedido, sem duplicar."""
    base = json.dumps([projeto, funcao, ferramenta, str(prompt or "").strip(), onde_entra], ensure_ascii=False, sort_keys=True)
    return "g_" + hashlib.sha256(base.encode()).hexdigest()[:12]


def _gravar(arm, p: dict) -> None:
    arm.gravar(_chave(p["id"]), io.BytesIO(json.dumps(p, ensure_ascii=False, indent=1).encode()))


def ler(arm, pid: str) -> dict | None:
    k = _chave(pid)
    if not arm.existe(k):
        return None
    return json.loads(pathlib.Path(arm.caminho_local(k)).read_text(encoding="utf-8"))


def gravar(arm, *, funcao: str, ferramenta: str, prompt: str, formato, onde_entra, prazo: str | None = None,
           projeto: str | None = None, versao: str | None = None, seguiu_com: str | None = None, porque: str | None = None,
           extra: dict | None = None) -> dict:
    """Grava (ou devolve o já existente) o pedido. Não gasta nada: só anota."""
    from motor import ferramentas_registro as R
    pid = ident(projeto=projeto, funcao=funcao, ferramenta=ferramenta, prompt=prompt, onde_entra=onde_entra)
    ja = ler(arm, pid)
    # 16/12 (fechamento da onda 6, achado do revisor): cancelado também fica como está (a remontagem não reabre o que a sessão
    # ou o dono cancelou); para pedir de novo, mude o prompt ou o lugar no filme (outro id)
    if ja is not None and ja.get("estado") in ("aberto", "concluido", "cancelado"):
        return ja
    ach = R.achar(ferramenta)
    f = ach[1] if ach else {"id": ferramenta}
    p = {"id": pid, "estado": "aberto", "criado_em": _agora(),
         "prazo": prazo or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + PRAZO_PADRAO_H * 3600)),
         "funcao": funcao, "ferramenta": ferramenta, "ferramenta_nome": f.get("nome"), "plataforma": f.get("plataforma"),
         "tipo": f.get("tipo"), "projeto": projeto, "versao": versao, "prompt": str(prompt or "").strip(), "formato": formato,
         "onde_entra": onde_entra, "seguiu_com": seguiu_com, "porque": porque,
         "como_atender": COMO_ATENDER.get(str(f.get("plataforma") or ""), "sessão no PC do dono pela Filmit" if f.get("tipo") == "app_pc" else None),
         "saldo": (f.get("saldo") or {}).get("como"), **(extra or {})}
    _gravar(arm, p)
    return p


def listar(arm, *, estado: str | None = "aberto", projeto: str | None = None) -> list[dict]:
    out = []
    for k in sorted(arm.listar(PREFIXO)):
        if not k.endswith(".json"):
            continue
        try:
            p = json.loads(pathlib.Path(arm.caminho_local(k)).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001, S112 - pedido ilegível não esconde os outros
            continue
        if (estado is None or p.get("estado") == estado) and (projeto is None or p.get("projeto") == projeto):
            out.append(p)
    return sorted(out, key=lambda p: (str(p.get("prazo") or ""), str(p.get("criado_em") or "")))


def _baixar(url: str, pasta: pathlib.Path) -> pathlib.Path:
    import urllib.parse
    import urllib.request
    nome = pathlib.PurePosixPath(urllib.parse.urlparse(url).path).name or "arquivo"
    nome = re.sub(r"[^\w.-]+", "_", nome)[:80] or "arquivo"
    dest = pasta / nome
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "editor-motor/0.1"}), timeout=120) as r, open(dest, "wb") as f:
        total = 0
        while True:
            bloco = r.read(1 << 20)
            if not bloco:
                break
            total += len(bloco)
            if total > MAX_BAIXAR:
                raise ValueError("arquivo maior que o teto da fila (600 MB)")
            f.write(bloco)
    return dest


def concluir(cfg, arm, pid: str, arquivo, *, nota: str | None = None, custo_usd: float | None = None, acervo: bool = True) -> dict:
    """Devolve o arquivo gerado ao acervo e fecha o pedido. `arquivo` = caminho local ou link https."""
    p = ler(arm, pid)
    if p is None:
        raise ValueError(f"pedido {pid} não existe")
    if p.get("estado") == "cancelado":
        raise ValueError(f"pedido {pid} foi cancelado")
    with tempfile.TemporaryDirectory() as d:
        arq = _baixar(str(arquivo), pathlib.Path(d)) if str(arquivo).startswith("https://") else pathlib.Path(arquivo)
        if not arq.is_file() or arq.stat().st_size == 0:
            raise ValueError(f"arquivo não encontrado ou vazio: {arquivo}")
        nome = re.sub(r"[^\w.-]+", "_", arq.name)[:80]
        chave = f"acervo_gerado/{p.get('projeto') or 'geral'}/{pid}/{nome}"
        arm.gravar(chave, arq)
        p.update(estado="concluido", concluido_em=_agora(), arquivo=chave, nota=nota, custo_usd=custo_usd)
        if acervo and p.get("funcao") in ("musica", "efeito_sonoro"):
            try:
                from motor import biblioteca as B
                lic = {"tipo": "gerada_ia", "fonte": str(p.get("plataforma") or p.get("ferramenta")), "uso_comercial": True,
                       "autor": p.get("ferramenta_nome"), "termos_url": None}
                tipo = "trilha" if p["funcao"] == "musica" else "sfx"
                item = B.registrar(cfg, arm, arq, tipo=tipo, titulo=f"{p.get('plataforma') or 'gerada'} {pid}", licenca=lic,
                                   nome=(p.get("nome_sfx") or f"ger-{pid[2:10]}") if tipo == "sfx" else None,
                                   geracao={"modelo": p.get("ferramenta"), "rota": "fila_geracao", "prompt": p.get("prompt"), "custo_usd": custo_usd})
                p["acervo_id"] = item.get("id")
            except Exception as e:  # noqa: BLE001 - o arquivo já está guardado; a ficha da biblioteca é a mais
                p["acervo_erro"] = f"{type(e).__name__}: {str(e)[:160]}"
    _gravar(arm, p)
    try:
        from motor import ferramentas_registro as R
        R.registrar_uso(cfg, p["ferramenta"], projeto=p.get("projeto"), versao=p.get("versao"), custo_usd=custo_usd or 0.0,
                        detalhe=f"fila {pid}")
    except Exception:  # noqa: BLE001, S110 - registrar nunca derruba a conclusão
        pass
    return p


def cancelar(arm, pid: str, motivo: str) -> dict:
    p = ler(arm, pid)
    if p is None:
        raise ValueError(f"pedido {pid} não existe")
    p.update(estado="cancelado", cancelado_em=_agora(), motivo=str(motivo or "")[:200])
    _gravar(arm, p)
    return p


def escolher_e_enfileirar(cfg, arm, funcao: str, piso: float = 0.0, *, pedido: dict, uso: str | None = None,
                          projeto: str | None = None, versao: str | None = None, **kw) -> dict:
    """escolher() + grava o pedido quando a melhor é um conector ou app do PC. `pedido` = {prompt, formato, onde_entra, prazo?}.
    Devolve a escolha com `pedido_fila` (id) e `pedido_estado` (concluido = o arquivo já está em `pedido_arquivo`)."""
    from motor import ferramentas_registro as R
    e = R.escolher(funcao, piso, uso=uso, cfg=cfg, **kw)
    if e.get("fila") and e.get("pedido_para"):
        try:
            p = gravar(arm, funcao=funcao, ferramenta=e["pedido_para"]["id"], prompt=pedido.get("prompt", ""),
                       formato=pedido.get("formato"), onde_entra=pedido.get("onde_entra"), prazo=pedido.get("prazo"),
                       projeto=projeto, versao=versao, seguiu_com=e.get("id"), porque=e.get("porque"))
            e.update(pedido_fila=p["id"], pedido_estado=p.get("estado"), pedido_arquivo=p.get("arquivo"))
        except Exception as ex:  # noqa: BLE001 - a fila é a mais; o filme segue com a escolha de agora
            e.setdefault("avisos", []).append(f"pedido não foi para a fila: {type(ex).__name__}")
    return e


def _main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m motor.ferramentas.fila_geracao", description="fila de pedidos de geração do editor")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a_l = sub.add_parser("listar")
    a_l.add_argument("--todos", action="store_true")
    a_l.add_argument("--projeto")
    a_m = sub.add_parser("mostrar")
    a_m.add_argument("id")
    a_c = sub.add_parser("concluir")
    a_c.add_argument("id")
    a_c.add_argument("arquivo")
    a_c.add_argument("--nota")
    a_c.add_argument("--custo", type=float)
    a_c.add_argument("--sem-acervo", action="store_true")
    a_x = sub.add_parser("cancelar")
    a_x.add_argument("id")
    a_x.add_argument("--motivo", required=True)
    a = ap.parse_args(argv)
    from motor import config
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    arm = armazenamento_de(cfg)
    if a.cmd == "listar":
        out = listar(arm, estado=None if a.todos else "aberto", projeto=a.projeto)
    elif a.cmd == "mostrar":
        out = ler(arm, a.id)
    elif a.cmd == "concluir":
        out = concluir(cfg, arm, a.id, a.arquivo, nota=a.nota, custo_usd=a.custo, acervo=not a.sem_acervo)
    else:
        out = cancelar(arm, a.id, a.motivo)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
