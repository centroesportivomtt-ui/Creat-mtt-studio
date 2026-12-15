"""Envia um pacote do acervo (zip com indice.json) ao motor PELO SITE, de qualquer máquina (onda 3, 15/12).

Por quê: o zip das trilhas estava no Dropbox do dono com link privado, que o servidor não baixa, e o acervo vai crescer para
filtros (.cube), texturas, estilos de legenda e b-roll. Este script usa a rota nova `/v1/biblioteca/acervo/envio/...` pelo
proxy do site (`/api/motor/...`), com o cookie de sessão do site lido de um arquivo (formato Netscape, como o do curl -c):
as partes vão direto ao R2 por URLs pré-assinadas (como o envio do material pelo navegador), sem passar pelo servidor,
e retomam de onde pararam. Ao fechar, o motor confere sha256, licença e ficha de cada item e registra; o mesmo pacote
enviado de novo não duplica nada.

O cookie NUNCA é impresso nem gravado em outro lugar: é lido do arquivo e vai só no cabeçalho Cookie das chamadas ao site.

    python -m motor.ferramentas.acervo_enviar /tmp/claude-0/acervo/acervo-musica-2026-12-15.zip --seco   # só confere aqui
    python -m motor.ferramentas.acervo_enviar /tmp/claude-0/acervo/acervo-musica-2026-12-15.zip         # envia e espera
Opções: --site (padrão EDITOR_SITE ou o endereço do Railway), --cookies (padrão /tmp/claude-0/rw/cj.txt), --paralelas,
--sem-esperar. O andamento fica em `<zip>.envio.json` (só a sessão e o tamanho; nada de cookie) para retomar.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import pathlib
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

SITE_PADRAO = "https://creat-mtt-studio-production.up.railway.app"
COOKIES_PADRAO = "/tmp/claude-0/rw/cj.txt"
ROTA = "biblioteca/acervo/envio"


class ErroEnvio(RuntimeError):
    pass


# ---------------------------------------------------------------- cookie (lido do arquivo, nunca mostrado)
def ler_cookie(arquivo: str | os.PathLike, host: str, agora: float | None = None) -> str:
    """Cabeçalho Cookie ("nome=valor; ...") com os cookies do arquivo Netscape que valem para `host`. Sem nenhum: erro que
    não mostra valor algum."""
    agora = time.time() if agora is None else agora
    try:
        linhas = pathlib.Path(arquivo).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        raise ErroEnvio(f"não achei o arquivo de cookies {arquivo}") from None
    pares = []
    for ln in linhas:
        if ln.startswith("#HttpOnly_"):
            ln = ln[len("#HttpOnly_"):]
        elif not ln.strip() or ln.startswith("#"):
            continue
        campos = ln.split("\t")
        if len(campos) != 7:
            continue
        dominio, _sub, _cam, _seg, expira, nome, valor = campos
        d = dominio.lstrip(".").lower()
        if not (host.lower() == d or host.lower().endswith("." + d)):
            continue
        try:
            if int(expira or 0) and int(expira) < agora:
                continue
        except ValueError:
            continue
        pares.append(f"{nome}={valor.strip()}")
    if not pares:
        raise ErroEnvio(f"o arquivo de cookies não tem sessão válida para {host}: entre no site de novo e salve o cookie")
    return "; ".join(pares)


# ---------------------------------------------------------------- transporte (HTTP de verdade; os testes trocam por um falso)
class Transporte:
    def __init__(self, site: str, cookie: str, timeout: float = 120):
        self.site = site.rstrip("/")
        self._cookie = cookie                      # só no cabeçalho; __repr__ não mostra
        self.timeout = timeout

    def __repr__(self):
        return f"Transporte({self.site!r})"

    def motor(self, metodo: str, caminho: str, corpo: dict | None = None) -> tuple[int, dict]:
        dados = json.dumps(corpo).encode() if corpo is not None else None
        req = urllib.request.Request(f"{self.site}/api/motor/v1/{caminho}", data=dados, method=metodo,
                                     headers={"Cookie": self._cookie, "Accept": "application/json",
                                              **({"Content-Type": "application/json"} if dados is not None else {})})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                det = json.loads(e.read() or b"{}")
            except ValueError:
                det = {}
            return e.code, det if isinstance(det, dict) else {"detail": str(det)[:200]}

    def put(self, url: str, dados: bytes) -> str:
        req = urllib.request.Request(url, data=dados, method="PUT", headers={"Content-Type": "application/octet-stream"})
        try:
            with urllib.request.urlopen(req, timeout=max(self.timeout, 600)) as r:
                etag = r.headers.get("ETag")
        except urllib.error.HTTPError as e:
            raise ErroEnvio(f"o R2 recusou a parte ({e.code})") from None
        if not etag:
            raise ErroEnvio("o R2 não devolveu o ETag da parte")
        return etag


# ---------------------------------------------------------------- conferência local (antes de gastar banda)
def conferir_local(zip_arq: pathlib.Path) -> tuple[dict, list[str]]:
    """Abre o índice dentro do zip e confere, sem extrair: tipo, id, arquivo presente, sha256 e licença por tipo (as mesmas
    regras do motor). Devolve ({tipo: quantos}, problemas). As medidas de mídia o motor faz ao registrar."""
    from motor import biblioteca as B
    try:
        z = zipfile.ZipFile(zip_arq)
    except (OSError, zipfile.BadZipFile):
        raise ErroEnvio(f"{zip_arq} não é um zip") from None
    with z:
        nomes = [n for n in z.namelist() if pathlib.PurePosixPath(n).name == "indice.json"]
        if not nomes:
            raise ErroEnvio("o zip não tem indice.json")
        ind_nome = min(nomes, key=lambda n: len(pathlib.PurePosixPath(n).parts))
        base = pathlib.PurePosixPath(ind_nome).parent
        try:
            ind = json.loads(z.read(ind_nome))
        except ValueError:
            raise ErroEnvio("indice.json ilegível") from None
        presentes = set(z.namelist())
        conta = {t: 0 for t in B.TIPOS_PACOTE}
        erros = []
        for tipo, f in B.itens_do_indice(ind):
            rot = f"{tipo or '?'} {f.get('id') or '?'}"
            if tipo not in B.TIPOS_PACOTE or not B.ID_OK.match(str(f.get("id") or "")):
                erros.append(f"{rot}: tipo ou id inválido")
                continue
            if f.get("aceita") is False or (tipo == "trilha" and not f.get("aceita")):
                erros.append(f"{rot}: a catalogação não aceitou")
                continue
            membro = str(base / str(f.get("arquivo") or "")) if str(base) != "." else str(f.get("arquivo") or "")
            if not f.get("arquivo") or membro not in presentes:
                erros.append(f"{rot}: arquivo não está no zip")
                continue
            h = hashlib.sha256()
            with z.open(membro) as m:
                for bloco in iter(lambda: m.read(1 << 20), b""):
                    h.update(bloco)
            if h.hexdigest() != str(f.get("sha256") or "").lower():
                erros.append(f"{rot}: sha256 diferente da ficha")
                continue
            prob = B.problema_licenca_item(tipo, f.get("licenca"))
            if prob:
                erros.append(f"{rot}: {prob}")
                continue
            conta[tipo] += 1
    return conta, erros


# ---------------------------------------------------------------- envio em partes
def _ler_estado(arq: pathlib.Path | None) -> dict:
    try:
        return json.loads(arq.read_text(encoding="utf-8")) if arq else {}
    except (OSError, ValueError):
        return {}


def _gravar_estado(arq: pathlib.Path | None, d: dict) -> None:
    if arq:
        arq.write_text(json.dumps(d), encoding="utf-8")


def _parte(zip_arq: pathlib.Path, n: int, parte_bytes: int) -> bytes:
    with open(zip_arq, "rb") as f:
        f.seek((n - 1) * parte_bytes)
        return f.read(parte_bytes)


def enviar(zip_arq: pathlib.Path, t, *, estado_arq: pathlib.Path | None = None, paralelas: int | None = None,
           esperar: bool = True, intervalo: float = 3.0, teto_s: float = 6 * 3600, saida=print) -> dict:
    """Envia (ou retoma) o pacote e, com `esperar`, acompanha o registro até pronto/erro. Devolve o último estado do motor."""
    zip_arq = pathlib.Path(zip_arq)
    tam = zip_arq.stat().st_size
    marca = {"tamanho": tam, "mtime": int(zip_arq.stat().st_mtime)}
    est = _ler_estado(estado_arq)
    sessao, parte_bytes, urls, feitas = None, 0, {}, {}
    if est.get("sessao") and all(est.get(k) == v for k, v in marca.items()):
        st, d = t.motor("GET", f"{ROTA}/{est['sessao']}")
        if st == 200:
            sessao, parte_bytes = est["sessao"], int(d["parte_bytes"])
            if d["estado"] != "enviando":
                saida(f"retomando: o pacote já foi enviado ({d['estado']})")
                return _concluir_e_esperar(t, sessao, [], estado_arq, esperar, intervalo, teto_s, saida, ja_fechado=True)
            feitas = {int(p["n"]): p["etag"] for p in d.get("enviadas") or []}
            saida(f"retomando: {len(feitas)} partes já estavam no R2")
    if sessao is None:
        st, d = t.motor("POST", f"{ROTA}/iniciar", {"nome": zip_arq.name, "tamanho": tam, **({"paralelas": paralelas} if paralelas else {})})
        if st == 200 and d.get("ligado") is False:
            raise ErroEnvio(d.get("motivo") or "o envio direto não está ligado no servidor")
        if st != 201:
            raise ErroEnvio(f"o motor recusou o envio ({st}): {d.get('detail')}")
        sessao, parte_bytes = d["sessao"], int(d["parte_bytes"])
        urls = {int(p["n"]): p["url"] for p in d["partes"]}
        paralelas = paralelas or int(d.get("paralelas") or 4)
        _gravar_estado(estado_arq, {**marca, "sessao": sessao})
    n_partes = -(-tam // parte_bytes)
    faltam = [n for n in range(1, n_partes + 1) if n not in feitas]
    if faltam and not urls:
        st, d = t.motor("POST", f"{ROTA}/{sessao}/partes", {"de": 1, "ate": n_partes})
        if st != 200:
            raise ErroEnvio(f"não consegui as URLs das partes ({st}): {d.get('detail')}")
        urls = {int(p["n"]): p["url"] for p in d["partes"]}

    def subir(n: int) -> tuple[int, str]:
        url = urls[n]
        for tentativa in range(4):
            try:
                return n, t.put(url, _parte(zip_arq, n, parte_bytes))
            except Exception:  # noqa: BLE001 - URL vencida ou rede: reassina e tenta de novo
                if tentativa == 3:
                    raise
                time.sleep(min(30, 2 ** tentativa))
                st, d = t.motor("POST", f"{ROTA}/{sessao}/partes", {"de": n, "ate": n})
                if st == 200:
                    url = d["partes"][0]["url"]
        raise ErroEnvio(f"a parte {n} não subiu")

    with cf.ThreadPoolExecutor(max_workers=max(1, min(8, paralelas or 4))) as pool:
        for i, (n, etag) in enumerate(pool.map(subir, faltam), 1):
            feitas[n] = etag
            if i == len(faltam) or i % 5 == 0:
                saida(f"partes: {len(feitas)}/{n_partes}")
    partes = [{"n": n, "etag": feitas[n]} for n in sorted(feitas)]
    return _concluir_e_esperar(t, sessao, partes, estado_arq, esperar, intervalo, teto_s, saida)


def _concluir_e_esperar(t, sessao, partes, estado_arq, esperar, intervalo, teto_s, saida, ja_fechado=False) -> dict:
    st, d = t.motor("POST", f"{ROTA}/{sessao}/concluir", {"partes": partes or [{"n": 1, "etag": "-"}]})
    if st != 202:
        raise ErroEnvio(f"o motor não fechou o envio ({st}): {d.get('detail')}")
    if not esperar:
        saida(f"enviado; o motor está registrando (sessão {sessao})")
        return d
    fim = time.monotonic() + teto_s
    while True:
        st, d = t.motor("GET", f"{ROTA}/{sessao}")
        if st != 200:
            raise ErroEnvio(f"perdi o envio no motor ({st}): {d.get('detail')}")
        if d["estado"] in ("pronto", "erro"):
            break
        if d.get("interrompido"):                  # o servidor reiniciou no meio do registro: pede de novo
            t.motor("POST", f"{ROTA}/{sessao}/concluir", {"partes": [{"n": 1, "etag": "-"}]})
        if time.monotonic() > fim:
            raise ErroEnvio("o registro passou do tempo; rode de novo para acompanhar")
        time.sleep(intervalo)
    if d["estado"] == "pronto" and estado_arq:
        estado_arq.unlink(missing_ok=True)
    return d


def resumo(d: dict) -> dict:
    r = d.get("resultado") or {}
    return {"estado": d.get("estado"), "erro": d.get("erro"), "novos": len(r.get("novos") or []),
            "atualizados": len(r.get("atualizados") or []), "iguais": len(r.get("iguais") or []),
            "retirados": len(r.get("retirados") or []),        # 15/12: retirado pelo dono não volta pelo pacote
            "por_tipo": r.get("por_tipo"), "fora": (r.get("fora") or [])[:20]}


def main(argv=None, transporte=None, saida=print):
    ap = argparse.ArgumentParser(description="Envia um pacote do acervo (zip com indice.json) ao motor pelo site.")
    ap.add_argument("zip")
    ap.add_argument("--site", default=os.environ.get("EDITOR_SITE") or SITE_PADRAO)
    ap.add_argument("--cookies", default=COOKIES_PADRAO)
    ap.add_argument("--paralelas", type=int, default=None)
    ap.add_argument("--seco", action="store_true", help="só confere o zip aqui; não envia nada")
    ap.add_argument("--sem-esperar", action="store_true")
    a = ap.parse_args(argv)
    zip_arq = pathlib.Path(a.zip)
    try:
        conta, erros = conferir_local(zip_arq)
        for e in erros:
            saida(f"fora: {e}")
        saida(json.dumps({"prontos": conta, "fora": len(erros), "mb": round(zip_arq.stat().st_size / 2**20, 1)}, ensure_ascii=False))
        if a.seco:
            saida("prova a seco: nada enviado")
            return 0
        if not sum(conta.values()):
            raise ErroEnvio("nenhum item do pacote passa na conferência; nada a enviar")
        if transporte is None:
            host = urllib.parse.urlsplit(a.site).hostname or ""
            transporte = Transporte(a.site, ler_cookie(a.cookies, host))
        d = enviar(zip_arq, transporte, estado_arq=zip_arq.with_name(zip_arq.name + ".envio.json"), paralelas=a.paralelas,
                   esperar=not a.sem_esperar, saida=saida)
        saida(json.dumps(resumo(d), ensure_ascii=False))
        return 0 if d.get("estado") in ("pronto", "registrando") else 1
    except ErroEnvio as e:
        saida(f"erro: {e}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
