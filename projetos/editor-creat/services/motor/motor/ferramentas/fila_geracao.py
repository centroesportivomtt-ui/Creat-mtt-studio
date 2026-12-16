"""FILA DE PEDIDOS DE GERAÇÃO (16/12, onda 6): quando a melhor ferramenta de uma função é um conector do dono (Adobe, DaVinci AI,
ElevenLabs, ImagineArt, Picsart, vidIQ, Higgsfield app) ou um app do PC dele pela Filmit, o servidor não consegue chamá-la.
O editor grava o pedido aqui (prompt, formato, onde entra no filme e prazo) e segue o filme com a próxima opção disponível
(motor/ferramentas_registro.escolher). Uma sessão do Claude, que tem os conectores, lista os pedidos abertos, gera, e devolve o
arquivo ao acervo com `concluir`; a próxima versão do filme já encontra o pedido concluído (o id é fixo pelo conteúdo).

Onde fica: um JSON por pedido no armazenamento, `fila_geracao/<id>.json` (sem disputa de escrita entre workers). O arquivo
devolvido vai para `acervo_gerado/<projeto>/<id>/<arquivo>`; música e efeito sonoro também entram na biblioteca da casa com
licença `gerada_ia` (motor/biblioteca.registrar), para o diretor e o resolvedor enxergarem. Cada conclusão é um uso registrado
(ferramentas_registro.registrar_uso).

16/12 (onda 8, ordem do dono: "é para usar tudo... de forma que a gente não tenha que gastar"): a fila entrou NO FLUXO.
Depois de cada direção (motor/pipeline.apos_etapa, fora da transação, sem travar a montagem), `pedidos_do_filme` lê o EDL e
abre os pedidos que o filme deixou sem atender: imagem de apoio que o material não tem (b-roll por IA), música quando o filme
ficou sem trilha, e voz quando a direção pede locução. Cada pedido leva o CUSTO ESTIMADO (preço de tabela do registro; None =
preço a conferir), o TETO da versão (ferramentas_registro.teto_versao), `dentro_do_teto` e o estado. Nada é gerado nem gasto
aqui: o pedido espera uma sessão com os conectores (ou o "pode" do dono para a API paga) e o filme segue com o que tem.
Pedido de tentativa interna (onda 7) guarda o número em `versao_tecnica`: o dono nunca vê número de versão que não saiu.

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
           extra: dict | None = None, interna: bool = False, custo_estimado_usd: float | None = None,
           teto_usd: float | None = None) -> dict:
    """Grava (ou devolve o já existente) o pedido. Não gasta nada: só anota.
    16/12 (onda 8): todo pedido leva custo estimado (o informado, ou o preço de tabela da ferramenta; None = a conferir), o
    teto da versão e `dentro_do_teto`. `interna=True` (tentativa que ainda não passou na conferência): o número vai em
    `versao_tecnica` e `versao` fica None, para nenhuma tela mostrar versão que não saiu."""
    from motor import ferramentas_registro as R
    pid = ident(projeto=projeto, funcao=funcao, ferramenta=ferramenta, prompt=prompt, onde_entra=onde_entra)
    ja = ler(arm, pid)
    # 16/12 (fechamento da onda 6, achado do revisor): cancelado também fica como está (a remontagem não reabre o que a sessão
    # ou o dono cancelou); para pedir de novo, mude o prompt ou o lugar no filme (outro id)
    if ja is not None and ja.get("estado") in ("aberto", "concluido", "cancelado"):
        return ja
    ach = R.achar(ferramenta)
    f = ach[1] if ach else {"id": ferramenta}
    custo = custo_estimado_usd if custo_estimado_usd is not None else (f.get("custo_usd") if isinstance(f.get("custo_usd"), (int, float)) else None)
    try:
        teto = float(R.teto_versao() if teto_usd is None else teto_usd)
    except Exception:  # noqa: BLE001
        teto = None
    orcamento = {"custo_estimado_usd": custo, "teto_usd": teto,
                 "dentro_do_teto": (custo <= teto + 1e-9) if isinstance(custo, (int, float)) and teto is not None else None,
                 "preco_a_conferir": custo is None}
    if interna:
        orcamento["versao_tecnica"], versao = versao, None
    p = {"id": pid, "estado": "aberto", "criado_em": _agora(), **orcamento,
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


# ------------------------------------------------------------------ 16/12 (onda 8): a fila no fluxo do filme
# As frases que avisam "apoio por frase sem imagem" (direção e etapas/broll_frase escrevem o mesmo começo).
# Fecho da onda 8: também «a imagem que serve já está em outro ponto do filme» e «... é um momento de fala» (o material não tem
# OUTRA imagem para a frase: é caso de plano gerado).
RE_APOIO_SEM_IMAGEM = re.compile(r"apoio por frase «([^»]{2,160})»[^:]*: .*(nenhuma imagem|não está disponível|falhou|a imagem que serve)", re.I)
PISO_GERACAO = 7.0


# 16/12 (fecho da onda 8, achado do revisor): "sem música" não é só o texto do pedido original. O dono também tira a música
# por ajuste («tira a música, só a voz»), e isso chega no EDL como restrição viva (origem.restricoes), como ajuste herdado
# (origem.ajustes.sem_trilha) ou no texto do ajuste (origem.pedido).
RE_SEM_MUSICA = re.compile(r"\b(?:sem|tir\w*|remov\w*|retir\w*|cort\w*)\s+(?:a\s+|o\s+)?(?:m[uú]sica|trilha|som de fundo)", re.I)
MARCA_DO_FILME = "do_filme"            # pedido aberto pelo fluxo (pedidos_do_filme), não por comando: a versão seguinte pode fechar


def filme_sem_musica_a_pedido(edl: dict | None, pedido: dict | None = None) -> bool:
    """O dono mandou o filme ficar sem música? (pedido original, ajuste escrito, restrição viva ou ajuste herdado)"""
    origem = (edl or {}).get("origem") or {}
    textos = [str((pedido or {}).get(k) or "") for k in ("texto", "pedido", "musica", "observacoes", "transcricao")] + [str(origem.get("pedido") or "")]
    return bool("sem_musica" in (origem.get("restricoes") or []) or (origem.get("ajustes") or {}).get("sem_trilha")
                or any(RE_SEM_MUSICA.search(t) for t in textos))


def _pedir(cfg, arm, funcao: str, *, prompt: str, formato, onde_entra, projeto, versao, interna, seguiu_com=None) -> dict | None:
    """Um pedido pela regra do roteador: a melhor ferramenta de geração da função (conector do dono ou API paga), com custo
    estimado e teto. Nunca gera nem gasta. None quando a função não tem ferramenta de geração no registro."""
    from motor import ferramentas_registro as R
    e = R.no_fluxo(cfg, funcao, PISO_GERACAO, projeto=projeto, versao=versao)
    alvo = e.get("pedido_para")
    if not alvo:                                         # nenhum conector na frente: a melhor paga do ranking (só anotada)
        alvo = next((f for f in (R.ferramentas(funcao) if funcao in R.funcoes() else [])
                     if f.get("tipo") == "api" and f.get("id") in (e.get("ranking") or [])), None)
    if not alvo:
        return None
    return gravar(arm, funcao=funcao, ferramenta=alvo["id"], prompt=prompt, formato=formato, onde_entra=onde_entra,
                  projeto=projeto, versao=versao, seguiu_com=seguiu_com or e.get("usar"), porque=e.get("porque"), interna=interna,
                  extra={MARCA_DO_FILME: True})


def _da_versao(arm, p: dict, versao: str | None, interna: bool) -> dict:
    """O pedido aberto que a versão nova continua querendo passa a apontar para ela (a tentativa anterior não existe mais)."""
    campo = "versao_tecnica" if interna else "versao"
    if p.get("estado") == "aberto" and versao and p.get(campo) != versao:
        p[campo] = versao
        if not interna:
            p.pop("versao_tecnica", None)
        else:
            p["versao"] = None
        _gravar(arm, p)
    return p


def pedidos_do_filme(cfg, arm, projeto: str, versao: str | None, edl: dict, *, interna: bool = True, pedido: dict | None = None,
                     direcao: dict | None = None, max_pedidos: int = 8) -> list[dict]:
    """O que o filme pediu e o servidor não tinha: vira pedido na fila (estado aberto, custo estimado, teto). Só anota.
    - b-roll por IA: cada apoio por frase que saiu sem imagem (avisos do EDL, `origem.broll_busca` com `m` vazio);
    - música: o filme ficou sem trilha e ninguém pediu "sem música" (pedido, ajuste, restrição viva: filme_sem_musica_a_pedido);
    - voz: a direção traz `locucao` (texto a ser dito).
    Devolve os pedidos (os já existentes voltam como estão: o id é fixo pelo conteúdo). Nunca levanta.
    Fecho da onda 8 (achado do revisor): a direção mais nova do projeto é quem manda no que a fila deve ter. (1) O pedido de
    música aberto do projeto é UM só: a tentativa seguinte (conceito novo, outro texto) reaproveita o que já está aberto em vez
    de abrir outro. (2) Pedido aberto PELO FLUXO (marca `do_filme`) que a versão nova não quer mais (frase que saiu, filme
    que ganhou trilha ou ficou sem música a pedido, tentativa descartada) é cancelado na hora, com o motivo. Pedido aberto por
    comando ou já concluído nunca é tocado. Assim uma rodada de 3 tentativas deixa no máximo `max_pedidos` abertos."""
    out: list[dict] = []
    try:
        abertos_do_filme = [x for x in listar(arm, estado="aberto", projeto=projeto) if x.get(MARCA_DO_FILME)] if projeto else []
        origem = (edl or {}).get("origem") or {}
        fmt = (edl or {}).get("formato") or {}
        formato = {"w": fmt.get("w"), "h": fmt.get("h"), "fps": fmt.get("fps")}
        frases: list[tuple[str, str | None]] = []
        for x in origem.get("broll_busca") or []:
            if isinstance(x, dict) and x.get("busca") and not x.get("m"):
                frases.append((str(x["busca"]).strip(), x.get("bloco")))
        for av in origem.get("avisos") or []:
            m = RE_APOIO_SEM_IMAGEM.search(str(av))
            if m:
                b = re.search(r"no bloco (B\d+)", str(av))
                frases.append((m.group(1).strip(), b.group(1) if b else None))
        vistos = set()
        for frase, bloco in frases:
            if not frase or frase.lower() in vistos or len(out) >= max_pedidos:
                continue
            vistos.add(frase.lower())
            p = _pedir(cfg, arm, "broll", prompt=frase, formato={**formato, "dur_s": 4, "tipo": "video"},
                       onde_entra={"bloco": bloco, "papel": "apoio por frase"}, projeto=projeto, versao=versao, interna=interna,
                       seguiu_com="sem o plano (o bloco segue com a cobertura que tem)")
            if p:
                out.append(p)
        sem_musica = filme_sem_musica_a_pedido(edl, pedido)
        if isinstance(edl, dict) and not (edl.get("trilha") or {}).get("chave") and not sem_musica and len(out) < max_pedidos:
            ja = next((x for x in abertos_do_filme if x.get("funcao") == "musica"), None)
            if ja is not None:
                p = _da_versao(arm, ja, versao, interna)       # um pedido de música aberto por projeto: a tentativa nova o herda
            else:
                clima = str(origem.get("conceito") or (direcao or {}).get("conceito") or "trilha instrumental para o filme")[:300]
                p = _pedir(cfg, arm, "musica", prompt=clima, formato={"dur_s": round(float(edl.get("duracao") or 30.0), 1), "tipo": "audio"},
                           onde_entra={"papel": "trilha do filme"}, projeto=projeto, versao=versao, interna=interna,
                           seguiu_com="sem trilha")
            if p:
                out.append(p)
        loc = (direcao or {}).get("locucao") if isinstance(direcao, dict) else None
        if isinstance(loc, dict):
            loc = loc.get("texto")
        if isinstance(loc, str) and loc.strip() and len(out) < max_pedidos:
            p = _pedir(cfg, arm, "voz", prompt=loc.strip()[:2000], formato={"tipo": "audio", "idioma": "pt-BR"},
                       onde_entra={"papel": "locução"}, projeto=projeto, versao=versao, interna=interna,
                       seguiu_com="só a voz gravada")
            if p:
                out.append(p)
        # o que o fluxo abriu para uma tentativa anterior e esta versão não quer mais: fecha (nada foi gerado nem gasto)
        querem = {x.get("id") for x in out}
        for x in abertos_do_filme:
            if x.get("id") in querem:
                _da_versao(arm, x, versao, interna)
                continue
            try:
                cancelar(arm, x["id"], "a versão que pediu foi substituída e a nova não precisa mais deste arquivo"
                         if not (x.get("funcao") == "musica" and sem_musica) else "o dono pediu o filme sem música")
            except Exception:  # noqa: BLE001, S110 - pedido que não cancela fica como está (vence no prazo)
                pass
    except Exception as e:  # noqa: BLE001 - a fila é a mais: nunca trava a montagem
        import logging
        logging.getLogger("motor.fila_geracao").warning("pedidos do filme %s não foram para a fila: %s", projeto, e)
    return out


def resumo(arm, projeto: str | None = None) -> dict:
    """Para a tela e para o relatório: quantos pedidos por estado, o custo estimado dos abertos e os que passam do teto."""
    todos = listar(arm, estado=None, projeto=projeto)
    abertos = [p for p in todos if p.get("estado") == "aberto"]
    return {"abertos": len(abertos), "concluidos": sum(1 for p in todos if p.get("estado") == "concluido"),
            "cancelados": sum(1 for p in todos if p.get("estado") == "cancelado"),
            "custo_estimado_usd": round(sum(float(p["custo_estimado_usd"]) for p in abertos
                                            if isinstance(p.get("custo_estimado_usd"), (int, float))), 4),
            "preco_a_conferir": sum(1 for p in abertos if p.get("custo_estimado_usd") is None),
            "fora_do_teto": [p["id"] for p in abertos if p.get("dentro_do_teto") is False]}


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
