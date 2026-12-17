"""Etapa de fundo `dropbox` (10/12, pedido do dono): o filme entregue cai sozinho na pasta do Dropbox dele.

O projeto guarda em `dados.dropbox` o endereço de uma "solicitação de arquivos" do Dropbox (envio sem chave, só upload; criada
pelo conector do Dropbox para a pasta certa, ex.: `.../0 - Para aprovar/Vídeos`), o nome do filme e o nome de quem envia
(o Dropbox põe esse nome na frente do arquivo). Depois da entrega, `pipeline.depois` põe esta etapa na fila; ela copia o
filme e a capa com nome claro e SEM ACENTO (nome com acento é descartado em silêncio pela solicitação) e envia pelo mesmo
navegador do backup. Falha volta à fila (3 tentativas) e, no fim, vira um aviso: o filme continua pronto no editor e o
projeto nunca vai a "erro" por causa do Dropbox.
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


def sem_acento(texto: str, limite: int = 80) -> str:
    """Nome de arquivo que a solicitação do Dropbox aceita: sem acento, sem caractere proibido, espaços simples."""
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    t = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", t)
    t = re.sub(r"\s+", " ", t).strip(" .-")
    return t[:limite].rstrip(" .-")


def nomes(dados: dict, nome_projeto: str, versao: str, numero: int | None = None) -> tuple[str, str]:
    """17/12 (onda 10): `numero` é o que o dono vê (V1, V2... sem tentativa interna); o arquivo nunca leva o id técnico (v29)."""
    base = sem_acento((dados.get("dropbox") or {}).get("nome") or nome_projeto) or "Filme"
    n = str(numero) if numero else (versao[1:] if re.match(r"^v[0-9]+\Z", versao) else versao)
    return f"{base} - versao {n}.mp4", f"{base} - versao {n} capa.jpg"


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
    url = cfg_db.get("pedido") or ""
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
    n_video, n_capa = nomes(dados, r["nome"], v, banco.numeros_do_projeto(ctx.con, p, dados).get(v))
    tmp = pathlib.Path(ctx.cfg.dados) / "tmp" / "dropbox" / p / v
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        arquivos = []
        for chave, nome in ((f"{base}/final.mp4", n_video), (f"{base}/capa.jpg", n_capa)):
            if not arm.existe(chave):
                continue
            destino = tmp / nome
            origem = pathlib.Path(arm.caminho_local(chave))
            try:
                os.link(origem, destino)          # mesmo disco: sem copiar 200 MB
            except OSError:
                shutil.copyfile(origem, destino)
            arquivos.append(str(destino))
        ainda_e_minha(ctx)
        ok, linha = backup.enviar(ctx.cfg, arquivos, url, remetente=sem_acento(cfg_db.get("remetente") or REMETENTE_PADRAO, 40))
        if not ok:
            raise RuntimeError(f"envio ao Dropbox falhou: {linha[-300:]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    quando = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    def mexer(d):
        db = d.setdefault("dropbox", {})
        db.setdefault("enviados", {})[v] = {"em": quando, "arquivos": [pathlib.Path(a).name for a in arquivos]}
    banco.atualizar_dados(ctx.con, p, mexer)
    banco.emitir(ctx.con, p, "aviso", alvo=v, mensagem=f"A {v.upper()} foi enviada ao Dropbox ({n_video}).",
                 dados={"dropbox": True, "arquivos": [pathlib.Path(a).name for a in arquivos]})
    return {"versao": v, "arquivos": [pathlib.Path(a).name for a in arquivos]}
