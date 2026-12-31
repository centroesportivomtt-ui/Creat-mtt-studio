"""Etapa de fundo `dropbox` (10/12, pedido do dono): o filme entregue cai sozinho na pasta do Dropbox dele.

O projeto guarda em `dados.dropbox` o endereço de uma "solicitação de arquivos" do Dropbox (envio sem chave, só upload; criada
pelo conector do Dropbox para a pasta certa, ex.: `.../0 - Para aprovar/Vídeos`), o nome do filme e o nome de quem envia
(o Dropbox põe esse nome na frente do arquivo). Depois da entrega, `pipeline.depois` põe esta etapa na fila; ela copia o
filme e a capa com nome claro e SEM ACENTO (nome com acento é descartado em silêncio pela solicitação) e envia pelo mesmo
navegador do backup. Falha volta à fila (3 tentativas) e, no fim, vira um aviso: o filme continua pronto no editor e o
projeto nunca vai a "erro" por causa do Dropbox.

17/12 (onda 11, padrão da casa):
- nome `Empresa - nome do vídeo - filme final` (refeito a pedido do dono: `filme final ajustado`; capa termina em "capa"). Empresa é a dona da peça:
  `dados.dropbox.empresa`, senão a marca do EDL (`origem.marca.nome`: o cliente na peça de cliente, creat.MTT na da casa),
  senão o remetente, senão creat.MTT. O remetente padrão passa a ser a Empresa (antes era sempre "creat.MTT", também na peça
  do Super Kal). Tudo transliterado para ASCII antes do envio, remetente incluído (acento no nome é descartado em silêncio).
- sem duplicar: o sha256 do filme enviado fica em `enviados[v]`; o mesmo arquivo (mesmo sha) não sobe de novo, nem pelo botão
  "mandar de novo" (só com `forcar`). A versão nova não repete o nome da anterior (V2, V3...), então o Dropbox nunca cria "(1)".
- versão nova substitui: a solicitação de arquivos só aceita envio (não move nada), então as versões anteriores enviadas vão
  para `dados.dropbox.mover_para_antigas` (destino "9 - Versões antigas", com os nomes) e a mesa avisa; quem tem o conector do
  Dropbox faz o `move` e tira o item da lista (`POST /projetos/{pid}/dropbox/antigas/feito`).
"""
from __future__ import annotations

import os
import pathlib
import re
import shutil
import time
import unicodedata

from motor import backup, banco
from motor.etapas import ErroDefinitivo, ainda_e_minha, etapa

REMETENTE_PADRAO = "creat.MTT"


def pedido_padrao() -> str:
    """31/12 (pedido do dono: o outro Dropbox, que tem espaço): a pasta de todo filme que não tem endereço próprio. O endereço vive só
    na hospedagem (EDITOR_DROPBOX_PEDIDO), nunca no repositório."""
    url = (os.environ.get("EDITOR_DROPBOX_PEDIDO") or "").strip()
    return url if backup.PEDIDO_OK.match(url) else ""


def pedido_das_capas() -> str:
    """A pasta das capas da casa (EDITOR_DROPBOX_PEDIDO_CAPAS): regra do dono, capa nunca misturada com vídeo. Sem ela, vai junto."""
    url = (os.environ.get("EDITOR_DROPBOX_PEDIDO_CAPAS") or "").strip()
    return url if backup.PEDIDO_OK.match(url) else ""


def nome_no_envio(nome: str, remetente: str) -> str:
    """O Dropbox põe «<remetente> - » na frente do arquivo: o nome que já começa por ele saía «Super Kal - Super Kal - ...» (visto na pasta)."""
    m = re.match(r"^(.+?)\s+-\s+(.+)$", nome)
    return m.group(2) if m and _chave(m.group(1)) == _chave(remetente) else nome


def pedido_do(db: dict | None) -> str:
    """O endereço do projeto; sem ele, o da casa. Quem desligou a entrega neste projeto não recebe nada."""
    db = db or {}
    desligou_antes = not db.get("pedido") and bool(db.get("nome"))      # até 30/12 desligar só apagava o endereço e deixava o nome do filme
    return "" if db.get("desligado") or desligou_antes else str(db.get("pedido") or pedido_padrao())


def sem_acento(texto: str, limite: int = 80) -> str:
    """Nome de arquivo que a solicitação do Dropbox aceita: sem acento, sem caractere proibido, espaços simples."""
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    t = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", t)
    t = re.sub(r"\s+", " ", t).strip(" .-")
    return t[:limite].rstrip(" .-")


PASTA_ANTIGAS = "9 - Versoes antigas"          # sem acento: é o nome que a pasta tem no Dropbox do dono (renomeada pelo conector)


def _chave(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", sem_acento(s).lower())


_CASA = {"creatmtt", "creat", "mtt", "creatmttstudio", "editorcreatmtt", "creatnuvem"}


def eh_casa(nome: str | None) -> bool:
    """Nome da casa (creat.MTT, Creat Nuvem, o remetente padrão do editor)."""
    return _chave(nome or "") in _CASA


def peca_de_cliente(edl: dict | None) -> bool:
    return ((((edl or {}).get("origem") or {}).get("marca") or {}).get("dona")) == "cliente"


def empresa(dados: dict, edl: dict | None = None) -> str:
    """A dona da peça, para o nome do arquivo e o remetente (ver o topo do arquivo). Revisão da onda 11: na peça de cliente
    (`origem.marca.dona == "cliente"`) um nome da casa gravado no projeto (empresa ou remetente "creat.MTT" de antes) nunca
    entra: vale a marca do cliente (regra "marca da casa nunca em filme de cliente")."""
    db = dados.get("dropbox") or {}
    marca = (((edl or {}).get("origem") or {}).get("marca") or {}).get("nome")
    cands = [db.get("empresa"), marca, db.get("remetente")]
    if peca_de_cliente(edl):
        cands = [c for c in cands if c and not eh_casa(c)]
    return sem_acento(next((c for c in cands if c), None) or REMETENTE_PADRAO, 40) or REMETENTE_PADRAO


def remetente_do_envio(dados: dict, edl: dict | None = None) -> str:
    """O nome que o Dropbox põe no arquivo: o remetente do projeto, a não ser que seja da casa numa peça de cliente."""
    rem = (dados.get("dropbox") or {}).get("remetente")
    if not rem or (peca_de_cliente(edl) and eh_casa(rem)):
        rem = empresa(dados, edl)
    return sem_acento(rem, 40) or REMETENTE_PADRAO


def nomes(dados: dict, nome_projeto: str, versao: str, numero: int | None = None, *, edl: dict | None = None) -> tuple[str, str]:
    """`Empresa - nome do vídeo - filme final.mp4` e `... capa.jpg`, sem acento. 17/12 (onda 10): `numero` é o que o dono vê (V1,
    V2... sem tentativa interna); o arquivo nunca leva o id técnico (v29). Nome que já começa pela empresa não a repete."""
    emp = empresa(dados, edl)
    base = sem_acento((dados.get("dropbox") or {}).get("nome") or nome_projeto) or "Filme"
    m = re.match(r"^(.+?)\s+-\s+(.+)$", base)
    if m and (_chave(m.group(1)) == _chave(emp) or (peca_de_cliente(edl) and eh_casa(m.group(1)))):
        base = m.group(2)
    base = re.sub(r"\s*-?\s*\bversao\s+[0-9]+\s*$", "", base, flags=re.I).strip(" .-") or "Filme"
    n = str(numero) if numero else (versao[1:] if re.match(r"^v[0-9]+\Z", versao) else versao)
    # 21/12 (pedido do dono: "não pode ter essa questão de V1, V2, V3"): o arquivo chama «filme final»; o filme refeito a pedido dele,
    # «filme final ajustado» (e «ajustado 2»...): o nome continua único, e o Dropbox não cria «(1)»
    k = int(n) if str(n).isdigit() else 1
    fim = "filme final" + (" ajustado" if k > 1 else "") + (f" {k - 1}" if k > 2 else "")
    raiz = f"{sem_acento(f'{emp} - {base}', 95)} - {fim}"
    return f"{raiz}.mp4", f"{raiz} capa.jpg"


def _sha_do_filme(arm, base: str) -> str:
    """O sha256 do final.mp4: o da entrega.json (já medido na entrega) ou medido agora."""
    import hashlib
    import json
    try:
        if arm.existe(f"{base}/entrega.json"):
            sha = json.loads(pathlib.Path(arm.caminho_local(f"{base}/entrega.json")).read_text(encoding="utf-8")).get("sha256")
            if sha:
                return str(sha)
    except (OSError, ValueError):
        pass
    h = hashlib.sha256()
    with open(arm.caminho_local(f"{base}/final.mp4"), "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _edl(arm, base: str) -> dict | None:
    import json
    try:
        if arm.existe(f"{base}/edl.json"):
            return json.loads(pathlib.Path(arm.caminho_local(f"{base}/edl.json")).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return None


_SEM_ESPACO = re.compile(r"quota|over_?quota|insufficient|out of space|not enough space|storage|is full|cheio|sem espa[cç]o|espa[cç]o insuficiente|armazenamento", re.I)


def frase_da_falha(linha: str) -> str:
    """21/12 (o Dropbox do dono encheu e a entrega falhava sem ninguém entender): o que a tela diz, em português simples."""
    if _SEM_ESPACO.search(linha or ""):
        return ("O filme está pronto aqui no editor, mas não coube no Dropbox: ele está cheio. Libere espaço lá e mande de novo "
                "(o filme continua guardado aqui).")
    return ("O filme está pronto aqui no editor, mas não chegou ao Dropbox. Se o Dropbox estiver cheio, libere espaço e mande de novo; "
            "o filme continua guardado aqui.")


def avisar_falha(ctx, p: str, v: str, linha: str) -> None:
    """Uma vez por versão (as novas tentativas do job não repetem o aviso)."""
    ja = []

    def mexer(d):
        falhas = d.setdefault("dropbox", {}).setdefault("falhas_avisadas", [])
        if v in falhas:
            ja.append(v)
        else:
            falhas.append(v)
            del falhas[:-20]
    banco.atualizar_dados(ctx.con, p, mexer)
    if not ja:
        banco.emitir(ctx.con, p, "aviso", alvo=v, mensagem=frase_da_falha(linha),
                     dados={"dropbox": False, "sem_espaco": bool(_SEM_ESPACO.search(linha or ""))})


@etapa("dropbox")
def etapa_dropbox(ctx) -> dict:
    p, v = ctx.projeto, ctx.alvo
    arm = ctx.armazenamento
    if arm is None:
        raise ErroDefinitivo("armazenamento indisponível")
    r = ctx.con.execute("SELECT nome, dados FROM projetos WHERE id=?", (p,)).fetchone()
    if r is None:
        raise ErroDefinitivo("projeto não existe mais")
    import json
    dados = json.loads(r["dados"] or "{}")
    cfg_db = dados.get("dropbox") or {}
    url = pedido_do(cfg_db)
    if not backup.PEDIDO_OK.match(url):
        return {"pulado": "sem endereço do Dropbox no projeto"}
    if (cfg_db.get("enviados") or {}).get(v) and not (ctx.job.get("entrada") or {}).get("de_novo"):
        return {"pulado": "já enviada"}
    base = f"saidas/{p}/{v}"
    if not arm.existe(f"{base}/final.mp4"):
        raise ErroDefinitivo(f"a {v.upper()} não tem filme final")
    est = ctx.con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (p, v)).fetchone()
    if est is None or est["estado"] != "entregue":
        raise ErroDefinitivo(f"a {v.upper()} não está entregue (estado {est['estado'] if est else 'nenhum'}): não vai ao Dropbox")
    entrada = ctx.job.get("entrada") if isinstance(ctx.job.get("entrada"), dict) else {}
    sha = _sha_do_filme(arm, base)
    if not entrada.get("forcar"):
        igual = next((x for x, e in (cfg_db.get("enviados") or {}).items() if isinstance(e, dict) and e.get("sha256") == sha), None)
        if igual:
            return {"pulado": f"o mesmo arquivo já está no Dropbox (enviado como {igual.upper()}): não subo de novo"}
    edl = _edl(arm, base)
    numeros = banco.numeros_do_projeto(ctx.con, p, dados)
    n_video, n_capa = nomes(dados, r["nome"], v, numeros.get(v), edl=edl)
    remetente = remetente_do_envio(dados, edl)
    tmp = pathlib.Path(ctx.cfg.dados) / "tmp" / "dropbox" / p / v
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        arquivos, nomes_env = [], []
        for chave, nome in ((f"{base}/final.mp4", n_video), (f"{base}/capa.jpg", n_capa)):
            if not arm.existe(chave):
                continue
            destino = tmp / nome_no_envio(nome, remetente)
            nomes_env.append(nome)
            origem = pathlib.Path(arm.caminho_local(chave))
            try:
                os.link(origem, destino)          # mesmo disco: sem copiar 200 MB
            except OSError:
                shutil.copyfile(origem, destino)
            arquivos.append(str(destino))
        ainda_e_minha(ctx)
        capas = arquivos[1:] if url == pedido_padrao() and pedido_das_capas() else []
        ok, linha = backup.enviar(ctx.cfg, arquivos[:1] if capas else arquivos, url, remetente=remetente)
        reserva = pedido_padrao()
        if not ok and _SEM_ESPACO.search(linha or "") and reserva and reserva != url:      # a pasta do projeto está cheia: vai para a da casa
            ainda_e_minha(ctx)
            capas = arquivos[1:] if pedido_das_capas() else []
            ok, linha = backup.enviar(ctx.cfg, arquivos[:1] if capas else arquivos, reserva, remetente=remetente)
        if ok and capas:
            ok_capa, linha_capa = backup.enviar(ctx.cfg, capas, pedido_das_capas(), remetente=remetente)
            if not ok_capa:                       # o filme já chegou: mandar tudo de novo por causa da capa deixaria o vídeo em dobro
                banco.emitir(ctx.con, p, "aviso", alvo=v, mensagem="O filme foi ao Dropbox, mas a capa não. Ela continua aqui no editor.", dados={"dropbox": True})
                nomes_env = nomes_env[:1]
        if not ok:
            avisar_falha(ctx, p, v, linha)
            raise RuntimeError(f"envio ao Dropbox falhou: {linha[-300:]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    quando = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    antigas: list[dict] = []

    def mexer(d):
        db = d.setdefault("dropbox", {})
        env = db.setdefault("enviados", {})
        fila = db.setdefault("mover_para_antigas", [])
        ja = {(i.get("versao"), tuple(i.get("arquivos") or ())) for i in fila}
        for x, e in env.items():                    # versão anterior enviada (outra versão) vai para "9 - Versões antigas"
            if x == v or not isinstance(e, dict) or e.get("antiga"):
                continue
            arqs = [a for a in (e.get("arquivos") or []) if a not in nomes_env]
            if arqs and (x, tuple(arqs)) not in ja:
                item = {"versao": x, "rotulo": banco.rotulo(numeros, x) or x.upper(), "arquivos": arqs, "para": PASTA_ANTIGAS,
                        "porque": f"substituída pela {banco.rotulo(numeros, v) or v.upper()}", "em": quando}
                fila.append(item)
                antigas.append(item)
            e["antiga"] = True
        env[v] = {"em": quando, "arquivos": nomes_env, "sha256": sha, "remetente": remetente}
        if not fila:
            db.pop("mover_para_antigas", None)
    banco.atualizar_dados(ctx.con, p, mexer)
    rot = banco.rotulo(numeros, v) or v.upper()
    msg = f"A {rot} foi enviada ao Dropbox ({n_video})."
    if antigas:
        msg += (" " + ", ".join(i["rotulo"] for i in antigas) + (" ficam marcadas" if len(antigas) > 1 else " fica marcada")
                + f" para ir à pasta \"{PASTA_ANTIGAS}\".")
    banco.emitir(ctx.con, p, "aviso", alvo=v, mensagem=msg,
                 dados={"dropbox": True, "arquivos": nomes_env, "mover_para_antigas": antigas})
    return {"versao": v, "arquivos": nomes_env, "sha256": sha, "mover_para_antigas": antigas}
