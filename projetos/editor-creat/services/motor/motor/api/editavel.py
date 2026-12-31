"""Exportação editável pela tela (16/12, onda 8): o projeto de uma versão APROVADA para abrir no Premiere e no DaVinci Resolve.

Por quê (ordem do dono, 16/12: "é para você usar tudo, é para dar um jeito, resolver"): a onda 6 escreveu o exportador
(motor/exportar_editavel.py) e ele só rodava por comando. Aqui ele ganha rota, sem escrever nada no armazenamento: tudo é
gerado do EDL a cada pedido, em pasta temporária.

GET  /v1/projetos/{pid}/versoes/{v}/editavel                -> o que o pacote traz: arquivos do projeto, a lista da mídia (cada
                                                             uma com o caminho dentro do pacote e o endereço para baixar), as
                                                             faixas já mixadas (stems), o pacote e como abrir em cada app
GET  /v1/projetos/{pid}/versoes/{v}/editavel/fcpxml         -> o .fcpxml (DaVinci Resolve e Final Cut Pro)   ?fcpxml=1.9|1.10
GET  /v1/projetos/{pid}/versoes/{v}/editavel/premiere       -> o .xml do Premiere (xmeml 5)
GET  /v1/projetos/{pid}/versoes/{v}/editavel/legenda        -> o .srt (404 quando o filme não tem legenda)
GET  /v1/projetos/{pid}/versoes/{v}/editavel/leia           -> o LEIA (como abrir e religar)
GET|HEAD /v1/projetos/{pid}/versoes/{v}/editavel/midia/{m}  -> UMA mídia da lista, pelo id dela (m1, m2...), com Range
GET  /v1/projetos/{pid}/versoes/{v}/editavel/pacote.zip     -> zip do projeto; ?midia=tudo põe a mídia dentro (pasta Midia/)

Regras:
- só versão ENTREGUE (passou em tudo que bloqueia e foi liberada) e com a conferência aprovada no qa.json (`trava`, a mesma
  que /v1/arquivos usa para saidas/<p>/<v>/projeto_editavel/). Tentativa interna responde 403 com `versoes.NAO_MOSTRA`;
  versão reprovada (pelo dono ou pela conferência), montando, com erro ou sem conferência aprovada responde 403 "esta versão
  ainda não foi aprovada" (onda 7: "versão com defeito não deve sair de forma nenhuma"). Vale para TODAS as rotas daqui;
- trilha só da biblioteca (biblioteca/trilhas/), com ficha registrada e licença válida;
- os caminhos do projeto são relativos ao pacote (`Midia/<arquivo>`, efeitos em `Midia/sfx/`): a pasta baixada abre em
  qualquer máquina. A mídia sai só do material DESTE projeto (entrada/<pid>/, derivados/<pid>/) e da biblioteca da casa; o
  cliente nunca manda chave nem caminho (a mídia é pedida pelo id da lista);
- efeito sonoro da casa (gravações do Sonniss embutidas no kit) não vem solto: a licença é só dentro do filme, a mesma regra
  do stem `reais` (api/projetos._NUNCA_SERVIDO). O clipe fica no projeto com o nome do efeito, offline, e a faixa de efeitos já
  mixada (stems/sfx) está na lista para pôr no lugar;
- nenhuma resposta leva caminho do servidor, chave do armazenamento, endereço assinado nem variável de ambiente;
- armazenamento na nuvem (R2): a lista vem inteira, mas o zip com a mídia não é oferecido (o motor não baixa gigas do R2 para
  empacotar); acima de EDITOR_EDITAVEL_PACOTE_MAX_GB (padrão 8) também não: baixa-se pela lista, um arquivo por vez.
"""
from __future__ import annotations

import json
import mimetypes
import os
import pathlib
import re
import tempfile
import time
import zipfile
from contextlib import contextmanager
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import RedirectResponse, Response, StreamingResponse

from motor import banco, config
from motor import exportar_editavel as X
from motor.api import versoes as V
from motor.provedores.armazenamento_local import ChaveInvalida, validar_chave

rotas = APIRouter(tags=["editavel"])
CAB = {"Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff", "X-Robots-Tag": "noindex, nofollow"}
QUAIS = {"fcpxml": ("fcpxml", "application/xml", "DaVinci Resolve e Final Cut Pro"),
         "premiere": ("premiere", "application/xml", "Premiere Pro"),
         "legenda": ("srt", "application/x-subrip", "a legenda em texto"),
         "leia": ("leia", "text/plain; charset=utf-8", "como abrir e religar a mídia")}
ID_MIDIA = re.compile(r"^m[0-9]{1,3}$")
PASTA_STEMS = "Stems"
PACOTE_MAX_GB = 8.0
COMO_ABRIR = {
    "resolve": "DaVinci Resolve: Arquivo > Importar > Linha do tempo e escolha o .fcpxml. Mídia offline: clique direito > Relink, aponte para a pasta Midia.",
    "premiere": "Premiere Pro: Arquivo > Importar e escolha o arquivo «- premiere.xml». Se pedir a mídia (Link Media), aponte para a pasta Midia.",
    "final_cut": "Final Cut Pro: Arquivo > Importar > XML e escolha o .fcpxml.",
}
NAO_VEM = ("Grafismo animado, transições e velocidade vêm como marcadores com o texto. Cor, estabilização e limpeza de voz são do "
           "render do editor: o app recebe as gravações como foram enviadas.")
EFEITO_DA_CASA = "efeito sonoro da casa: a licença vale só dentro do filme (use a faixa de efeitos já mixada, em Stems)"
EFEITO_SEM_ARQUIVO = "efeito gerado pelo editor na hora da montagem: não existe como arquivo (use a faixa de efeitos já mixada, em Stems)"
SEM_ARQUIVO = "o arquivo não está mais no servidor"
FORA_DO_PROJETO = "mídia de fora deste projeto: não sai por aqui"


@contextmanager
def _ctx():
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    try:
        from motor.provedores import armazenamento_de
        yield cfg, con, armazenamento_de(cfg)
    finally:
        con.close()


def _valida(pid: str, v: str) -> None:
    if not V.ID.match(pid) or not V.ID.match(v):
        raise HTTPException(422, "identificador inválido")


def pacote_max_bytes() -> int:
    try:
        gb = float(os.environ.get("EDITOR_EDITAVEL_PACOTE_MAX_GB", "") or PACOTE_MAX_GB)
    except ValueError:
        gb = PACOTE_MAX_GB
    return int(max(0.0, gb) * (1 << 30))


NAO_APROVADA = "esta versão ainda não foi aprovada"


def qa_aprova(qa) -> bool:
    """A conferência gravada aprova sem nada que bloqueie? qa.json ausente, malformado (lista, texto) ou com bloqueio: não."""
    if not isinstance(qa, dict) or qa.get("aprovado") is not True:
        return False
    checagens = qa.get("checagens") or []
    if not isinstance(checagens, list):
        return False
    return not any(isinstance(c, dict) and not c.get("ok", True) and c.get("bloqueia") for c in checagens)


def trava(con, arm, pid: str, v: str) -> tuple[dict, dict]:
    """16/12 (fecho da onda 8): a ÚNICA trava do projeto editável, usada pela rota /editavel e por /v1/arquivos
    (saidas/<p>/<v>/projeto_editavel/*). Sai só de versão ENTREGUE, que não é tentativa interna e com a conferência gravada
    aprovada sem bloqueio. 404 projeto ou versão que não existe; 403 `versoes.NAO_MOSTRA` para tentativa interna; 403
    NAO_APROVADA para o resto (reprovada pelo dono ou pela conferência, montando, erro, qa.json ausente, malformado ou com
    bloqueio). Devolve (linha do projeto, dados do projeto)."""
    r = con.execute("SELECT nome, dados FROM projetos WHERE id=?", (pid,)).fetchone()
    if r is None:
        raise HTTPException(404, "projeto não encontrado")
    ver = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (pid, v)).fetchone()
    if ver is None:
        raise HTTPException(404, "versão não encontrada")
    try:
        dados = json.loads(r["dados"] or "{}")
    except ValueError:
        dados = {}
    if not isinstance(dados, dict):
        dados = {}
    if V.interna(dados, v, ver["estado"]):
        raise HTTPException(403, V.NAO_MOSTRA)
    if ver["estado"] != "entregue":
        raise HTTPException(403, NAO_APROVADA)
    try:
        qa = V._ler(arm, f"saidas/{pid}/{v}/qa.json") if arm is not None else None
    except Exception:  # noqa: BLE001 - conferência ilegível: na dúvida, não sai
        qa = None
    if not qa_aprova(qa):
        raise HTTPException(403, NAO_APROVADA)        # entregue sem conferência aprovada no disco: na dúvida, não sai
    return r, dados


def aprovada(con, arm, pid: str, v: str) -> dict:
    """O EDL da versão, só se ela passa na `trava`; 410 quando os arquivos da versão já foram apagados."""
    r, dados = trava(con, arm, pid, v)
    base = f"saidas/{pid}/{v}"
    if arm is None or not arm.existe(f"{base}/edl.json"):
        raise HTTPException(410, "os arquivos desta versão não existem mais no editor")
    edl = V._ler(arm, f"{base}/edl.json")
    if not isinstance(edl, dict):
        raise HTTPException(410, "os arquivos desta versão não existem mais no editor")
    edl.setdefault("origem", {})
    if isinstance(edl["origem"], dict):
        edl["origem"].setdefault("versao", v)
    # o nome vira nome de arquivo e de pasta dentro do zip: sem acento, sem barra e nunca só pontos ("..")
    nome = X.sem_acento((dados.get("dropbox") or {}).get("nome") or r["nome"] or "filme").strip(" .") or "filme"
    return {"edl": edl, "nome": nome, "dados": dados}


def _kit_sfx(som: str) -> bool:
    try:
        return (config.KIT / "assets" / "sfx" / f"{som}.flac").exists()
    except OSError:
        return False


RE_TRILHA = re.compile(r"^biblioteca/trilhas/[A-Za-z0-9][A-Za-z0-9_.-]{0,120}\.(?:wav|flac|mp3|m4a|aac|ogg)$")


def trilhas_conhecidas() -> set[str]:
    """16/12 (fecho da onda 8, achado do revisor): as trilhas que o pacote pode levar: só a da biblioteca (biblioteca/trilhas/),
    com a ficha registrada (trilhas.json) e a licença válida. Antes qualquer chave que começasse por `biblioteca/` saía."""
    try:
        from motor import biblioteca as B
        cfg = config.carregar()
        from motor import acervo_musicas as AM                 # 22/12: a do banco vale mesmo que o áudio tenha saído (volta em `resolver_midias`)
        return {AM.chave_de(i) for i in AM.catalogo()["musicas"]} | {str(t["chave"]) for t in B.ler(cfg, "trilha")
                if isinstance(t, dict) and isinstance(t.get("chave"), str) and RE_TRILHA.match(t["chave"])
                and B.problema_licenca(t.get("licenca")) is None}
    except Exception:  # noqa: BLE001 - ficha ilegível: nenhuma trilha sai solta (o filme e a faixa mixada continuam)
        return set()


def _chave_ok(pid: str, tipo: str, chave: str | None, trilhas: set[str] | None = None) -> str | None:
    """A chave do EDL só vale se for do material DESTE projeto (gravação, trecho) ou uma trilha da biblioteca com ficha."""
    if not chave or not isinstance(chave, str):
        return None
    try:
        validar_chave(chave)
    except ChaveInvalida:
        return None
    if tipo in ("gravacao", "trecho"):
        return chave if chave.startswith((f"entrada/{pid}/", f"derivados/{pid}/")) else None
    if tipo == "trilha":
        if chave.startswith(f"entrada/{pid}/"):               # 31/12, show ao vivo: a trilha é o som da gravação do próprio projeto
            return chave
        conhecidas = trilhas_conhecidas() if trilhas is None else trilhas
        return chave if RE_TRILHA.match(chave) and chave in conhecidas else None
    return None


def _musica_de_volta(ch: str, arm) -> bool:
    """22/12: a música do banco cujo áudio saiu por espaço volta do mp3 guardado antes de ir no pacote."""
    from motor import acervo_musicas
    return acervo_musicas.de_volta(ch, arm, prazo_s=20)


def resolver_midias(con, arm, pid: str, v: str, lista: list[dict], trilhas: set[str] | None = None) -> list[dict]:
    """Cada mídia do projeto ganha id (m1, m2...), tamanho, se vem no pacote e o porquê quando não vem. `_chave` e `_local`
    são internos (nunca vão para a resposta: `publica()` tira). A lista vem do exportador já sem repetição por chave; aqui a
    mesma mídia (mesmo caminho no pacote) também nunca entra duas vezes."""
    originais = {r["chave"]: r["nome"] for r in con.execute("SELECT chave, nome FROM arquivos WHERE projeto=? AND chave IS NOT NULL", (pid,))}
    trilhas = trilhas_conhecidas() if trilhas is None else trilhas
    vistos: set[str] = set()
    unicos = []
    for m in lista:
        if m["no_pacote"] in vistos:
            continue
        vistos.add(m["no_pacote"])
        unicos.append(m)
    out = []
    for i, m in enumerate(unicos, 1):
        d = {"id": f"m{i}", "tipo": m["tipo"], "nome": m["nome"], "no_pacote": m["no_pacote"], "incluido": False, "bytes": None,
             "motivo": None, "url": None, "_chave": None}
        if m["tipo"] == "efeito":
            som = str(m.get("som") or "")
            ch = next((c for c in (f"biblioteca/sfx/{som}.wav", f"biblioteca/{som}.wav")
                       if re.fullmatch(r"[A-Za-z0-9_-]{1,60}", som) and arm.existe(c)), None)
            if ch:                                         # efeito que o dono registrou na biblioteca: é dele, vem
                d["_chave"], d["origem"] = ch, "biblioteca"
            else:
                d["origem"] = "casa" if _kit_sfx(som) else "gerado"
                d["motivo"] = EFEITO_DA_CASA if d["origem"] == "casa" else EFEITO_SEM_ARQUIVO
        else:
            ch = _chave_ok(pid, m["tipo"], m.get("chave"), trilhas)
            if isinstance(m.get("de_banco"), dict):          # 22/12: nunca o arquivo solto do banco, só onde ele mora
                ch, lic = None, m["de_banco"]
                d["motivo"] = "imagem de banco: a licença vale só dentro do filme" + (f"; original em {lic['pagina']}" if lic.get("pagina") else "")
            elif ch is None:
                d["motivo"] = FORA_DO_PROJETO
            elif not arm.existe(ch) and not (m["tipo"] == "trilha" and _musica_de_volta(ch, arm)):
                d["motivo"] = SEM_ARQUIVO
            else:
                d["_chave"] = ch
            if m.get("chave") in originais and originais[m["chave"]] != m["nome"]:
                d["nome_original"] = originais[m["chave"]]
        if d["_chave"]:
            d["incluido"] = True
            d["bytes"] = int(arm.tamanho(d["_chave"]))
            d["url"] = f"/v1/projetos/{pid}/versoes/{v}/editavel/midia/{d['id']}"
        out.append(d)
    return out


def _stems(arm, pid: str, v: str) -> list[dict]:
    """As faixas já mixadas da versão (voz, trilha, efeitos, direto, ambiente). O stem `reais` nunca sai (licença)."""
    out = []
    try:
        chaves = sorted(arm.listar(f"saidas/{pid}/{v}/stems/"))
    except Exception:  # noqa: BLE001 - sem listar, o pacote só fica sem as faixas de apoio
        chaves = []
    for ch in chaves:
        nome = ch.rsplit("/", 1)[-1]
        if re.match(r"^reais(\.|$)", nome) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,60}", nome):
            continue
        out.append({"nome": nome, "no_pacote": f"{PASTA_STEMS}/{nome}", "bytes": int(arm.tamanho(ch)), "url": f"/v1/arquivos/{ch}", "_chave": ch})
    return out


def _medidor(arm, pid: str, edl: dict, trilhas: set[str] | None = None):
    """A duração real da mídia para o XML, só de arquivo que esta rota também entregaria (chave conferida): o EDL nunca faz o
    servidor abrir um arquivo de fora do projeto."""
    medir = X.medidor(arm, edl)
    fontes = edl.get("fontes") or {}
    trilhas = trilhas_conhecidas() if trilhas is None else trilhas

    def duracao_de(tipo, chave):
        if tipo == "video" and _chave_ok(pid, "gravacao", (fontes.get(chave) or {}).get("chave")) is None:
            return None
        if tipo == "audio" and _chave_ok(pid, "trilha", chave, trilhas) is None:
            return None
        return medir(tipo, chave)
    return duracao_de


def publica(d: dict) -> dict:
    return {k: x for k, x in d.items() if not k.startswith("_")}


def montar(con, arm, pid: str, v: str, pasta: pathlib.Path, *, fcpxml: str = X.VERSAO_FCPXML) -> dict:
    """Confere a versão, gera o projeto em `pasta` e devolve tudo que as rotas precisam (com os campos internos)."""
    if fcpxml not in X.VERSOES_FCPXML:
        raise HTTPException(422, f"fcpxml deve ser {' ou '.join(X.VERSOES_FCPXML)}")
    base = aprovada(con, arm, pid, v)
    edl = base["edl"]
    trilhas = trilhas_conhecidas()
    mids = resolver_midias(con, arm, pid, v, X.midias(edl), trilhas)
    fora = {m["no_pacote"] for m in mids if not m["incluido"]}
    res = X.exportar(edl, pasta, nome=base["nome"], raiz_midia=X.PASTA_MIDIA, duracao_de=_medidor(arm, pid, edl, trilhas), versao_fcpxml=fcpxml,
                     nomes_originais={m["nome"]: m["nome_original"] for m in mids if m.get("nome_original")}, fora_do_pacote=fora)
    return {"nome": base["nome"], "res": res, "midias": mids, "stems": _stems(arm, pid, v), "local": getattr(arm, "nome", "") == "local"}


def _arquivo(m: dict, qual: str) -> pathlib.Path | None:
    arq = m["res"]["arquivos"].get(QUAIS[qual][0])
    return pathlib.Path(arq) if arq else None


def _pronto(m: dict) -> None:
    if m["res"]["problemas"]:
        raise HTTPException(409, "o projeto editável desta versão não passou na conferência do arquivo: "
                            + "; ".join(str(p) for p in m["res"]["problemas"][:3]))


def _disposicao(nome: str) -> str:
    limpo = re.sub(r'[^A-Za-z0-9 ._()-]+', "_", X.sem_acento(nome))[:120] or "arquivo"
    return f'attachment; filename="{limpo}"'


@rotas.get("/projetos/{pid}/versoes/{v}/editavel")
def manifesto(pid: str, v: str, fcpxml: str = X.VERSAO_FCPXML):
    _valida(pid, v)
    url = f"/v1/projetos/{pid}/versoes/{v}/editavel"
    with _ctx() as (cfg, con, arm), tempfile.TemporaryDirectory() as d:
        m = montar(con, arm, pid, v, pathlib.Path(d), fcpxml=fcpxml)
        res = m["res"]
        sufixo = f"?fcpxml={fcpxml}" if fcpxml != X.VERSAO_FCPXML else ""
        arquivos = []
        for qual, (_k, _tipo, para) in QUAIS.items():
            arq = _arquivo(m, qual)
            if arq is not None and arq.is_file():
                arquivos.append({"qual": qual, "nome": arq.name, "para": para, "bytes": arq.stat().st_size,
                                 "url": f"{url}/{qual}" + (sufixo if qual == "fcpxml" else "")})
        b_proj = sum(a["bytes"] for a in arquivos)
        b_midia = sum(int(x["bytes"] or 0) for x in m["midias"] if x["incluido"]) + sum(s["bytes"] for s in m["stems"])
        teto = pacote_max_bytes()
        motivo = None
        if not m["local"]:
            motivo = "a mídia está guardada na nuvem: baixe os arquivos pela lista"
        elif b_midia > teto:
            motivo = f"a mídia soma {b_midia / (1 << 30):.1f} GB (o pacote único vai até {teto / (1 << 30):.0f} GB): baixe pela lista"
        return {"projeto": pid, "versao": v, "nome": m["nome"], "pronto": not res["problemas"],
                "fcpxml": {"versao": fcpxml, "versoes": list(X.VERSOES_FCPXML)},
                "arquivos": arquivos, "midias": [publica(x) for x in m["midias"]], "stems": [publica(s) for s in m["stems"]],
                "pacote": {"url": f"{url}/pacote.zip{sufixo}", "bytes": b_proj,
                           "com_midia": {"url": f"{url}/pacote.zip?midia=tudo" + sufixo.replace("?", "&"), "bytes": b_proj + b_midia,
                                         "disponivel": motivo is None, "motivo": motivo}},
                "contagem": res["contagem"], "avisos": list(res["avisos"]), "problemas": list(res["problemas"]),
                "pasta_midia": X.PASTA_MIDIA, "como_abrir": COMO_ABRIR, "nao_vem": NAO_VEM}


def _baixar_arquivo(pid: str, v: str, qual: str, fcpxml: str = X.VERSAO_FCPXML) -> Response:
    _valida(pid, v)
    with _ctx() as (cfg, con, arm), tempfile.TemporaryDirectory() as d:
        m = montar(con, arm, pid, v, pathlib.Path(d), fcpxml=fcpxml)
        _pronto(m)
        arq = _arquivo(m, qual)
        if arq is None or not arq.is_file():
            raise HTTPException(404, "este filme não tem legenda para exportar" if qual == "legenda" else "arquivo não encontrado")
        corpo, nome = arq.read_bytes(), arq.name
    return Response(corpo, media_type=QUAIS[qual][1], headers={**CAB, "Content-Disposition": _disposicao(nome)})


@rotas.get("/projetos/{pid}/versoes/{v}/editavel/fcpxml")
def baixar_fcpxml(pid: str, v: str, fcpxml: str = X.VERSAO_FCPXML):
    return _baixar_arquivo(pid, v, "fcpxml", fcpxml)


@rotas.get("/projetos/{pid}/versoes/{v}/editavel/premiere")
def baixar_premiere(pid: str, v: str):
    return _baixar_arquivo(pid, v, "premiere")


@rotas.get("/projetos/{pid}/versoes/{v}/editavel/legenda")
def baixar_legenda(pid: str, v: str):
    return _baixar_arquivo(pid, v, "legenda")


@rotas.get("/projetos/{pid}/versoes/{v}/editavel/leia")
def baixar_leia(pid: str, v: str):
    return _baixar_arquivo(pid, v, "leia")


def _midia(con, arm, pid: str, v: str, mid: str) -> dict:
    if not ID_MIDIA.match(mid):
        raise HTTPException(422, "identificador de mídia inválido")
    base = aprovada(con, arm, pid, v)
    m = next((x for x in resolver_midias(con, arm, pid, v, X.midias(base["edl"])) if x["id"] == mid), None)
    if m is None:
        raise HTTPException(404, "mídia não encontrada nesta versão")
    if not m["incluido"]:
        raise HTTPException(403, f"esta mídia não vem no pacote: {m['motivo']}")
    return m


@rotas.get("/projetos/{pid}/versoes/{v}/editavel/midia/{mid}")
def baixar_midia(pid: str, v: str, mid: str, range: Optional[str] = Header(default=None)):
    _valida(pid, v)
    from motor.api.projetos import com_range
    with _ctx() as (cfg, con, arm):
        m = _midia(con, arm, pid, v, mid)
        if getattr(arm, "nome", "") != "local":           # como /v1/arquivos: fora do disco, o armazenamento entrega direto
            return RedirectResponse(arm.url(m["_chave"]), status_code=307)
        caminho = arm.caminho_local(m["_chave"])
    tipo = mimetypes.guess_type(m["nome"])[0] or "application/octet-stream"
    return com_range(caminho, range, tipo, {**CAB, "Content-Disposition": _disposicao(m["nome"])})


@rotas.head("/projetos/{pid}/versoes/{v}/editavel/midia/{mid}")
def cabecalho_midia(pid: str, v: str, mid: str):
    _valida(pid, v)
    with _ctx() as (cfg, con, arm):
        m = _midia(con, arm, pid, v, mid)
    tipo = mimetypes.guess_type(m["nome"])[0] or "application/octet-stream"
    return Response(headers={**CAB, "Accept-Ranges": "bytes", "Content-Length": str(m["bytes"]), "Content-Type": tipo,
                             "Content-Disposition": _disposicao(m["nome"])})


class _Saida:
    """Destino sem `seek` para o zipfile: ele passa a escrever em fluxo (tamanho e CRC depois de cada arquivo) e o motor manda
    cada bloco assim que sai, sem montar o zip em disco nem na memória."""

    def __init__(self):
        self._buf = bytearray()
        self._pos = 0

    def write(self, b) -> int:
        self._buf += b
        self._pos += len(b)
        return len(b)

    def tell(self) -> int:
        return self._pos

    def flush(self) -> None:
        pass

    def pegar(self) -> bytes:
        d = bytes(self._buf)
        self._buf.clear()
        return d


def zip_em_blocos(itens: list[tuple[str, bytes | pathlib.Path]]):
    """Gera o zip em blocos de até 1 MiB. Texto (bytes) vai comprimido; mídia (caminho) vai sem compressão, lida aos poucos.
    Mídia que sumiu no meio do caminho é pulada (o LEIA lista os nomes; o resto do pacote continua válido)."""
    saida = _Saida()
    agora = time.localtime()[:6]
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
        for nome, origem in itens:
            if isinstance(origem, (bytes, bytearray)):
                zi = zipfile.ZipInfo(nome, date_time=agora)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = 0o644 << 16
                z.writestr(zi, bytes(origem))
            else:
                try:
                    f = open(origem, "rb")
                except OSError:
                    continue
                with f:
                    zi = zipfile.ZipInfo(nome, date_time=agora)
                    zi.compress_type = zipfile.ZIP_STORED
                    zi.external_attr = 0o644 << 16
                    with z.open(zi, "w", force_zip64=True) as dest:
                        while True:
                            bloco = f.read(1 << 20)
                            if not bloco:
                                break
                            dest.write(bloco)
                            yield saida.pegar()
            yield saida.pegar()
    yield saida.pegar()


@rotas.get("/projetos/{pid}/versoes/{v}/editavel/pacote.zip")
def baixar_pacote(pid: str, v: str, midia: str = "nenhuma", fcpxml: str = X.VERSAO_FCPXML):
    """O pacote para abrir no app. `midia=nenhuma` (padrão): só o projeto (leve, na hora). `midia=tudo`: o projeto, a pasta
    Midia/ com o que vem no pacote e Stems/ com as faixas mixadas; só com a mídia no disco do servidor e dentro do teto."""
    _valida(pid, v)
    if midia not in ("nenhuma", "tudo"):
        raise HTTPException(422, "midia deve ser nenhuma ou tudo")
    with _ctx() as (cfg, con, arm), tempfile.TemporaryDirectory() as d:
        m = montar(con, arm, pid, v, pathlib.Path(d), fcpxml=fcpxml)
        _pronto(m)
        raiz = m["nome"]
        itens: list[tuple[str, bytes | pathlib.Path]] = []
        for qual in QUAIS:
            arq = _arquivo(m, qual)
            if arq is not None and arq.is_file():
                itens.append((f"{raiz}/{arq.name}", arq.read_bytes()))
        if midia == "tudo":
            if not m["local"]:
                raise HTTPException(409, "a mídia está guardada na nuvem: baixe os arquivos pela lista")
            total = sum(int(x["bytes"] or 0) for x in m["midias"] if x["incluido"]) + sum(s["bytes"] for s in m["stems"])
            if total > pacote_max_bytes():
                raise HTTPException(413, f"a mídia soma {total / (1 << 30):.1f} GB, acima do pacote único: baixe pela lista")
            no_zip = {nome for nome, _o in itens}
            for x in m["midias"]:
                if x["incluido"] and f"{raiz}/{x['no_pacote']}" not in no_zip:     # cada arquivo uma vez só no zip
                    no_zip.add(f"{raiz}/{x['no_pacote']}")
                    itens.append((f"{raiz}/{x['no_pacote']}", arm.caminho_local(x["_chave"])))
            for s in m["stems"]:
                if f"{raiz}/{s['no_pacote']}" not in no_zip:
                    no_zip.add(f"{raiz}/{s['no_pacote']}")
                    itens.append((f"{raiz}/{s['no_pacote']}", arm.caminho_local(s["_chave"])))
    nome_zip = f"{raiz} - projeto editavel.zip"
    return StreamingResponse(zip_em_blocos(itens), media_type="application/zip",
                             headers={**CAB, "Content-Disposition": _disposicao(nome_zip)})
