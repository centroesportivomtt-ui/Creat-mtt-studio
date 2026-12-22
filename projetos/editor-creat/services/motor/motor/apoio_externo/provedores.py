"""Os bancos do apoio de fora, com a mesma cara (22/12):

    buscar(consulta, *, tipo="video"|"imagem", orientacao="vertical"|"horizontal", n=8, lang="en")
      -> [{provedor, id, tipo, url_previa, url_arquivo, w, h, dur, licenca, autor, pagina, tags, ia, variantes}]

`variantes` = [{url, w, h, mb}] do menor para o maior (quem escolhe pega a menor que não amplia demais). `ia` = o próprio banco
diz que a peça foi gerada por IA (preferência do dono: imagem real gravada por gente). A resposta da busca fica guardada por
24 h (regra da API do Pixabay). Formatos conferidos em 22/12/2026: pixabay.com/api/docs, pexels.com/api/documentation,
mediawiki.org/wiki/API:Imageinfo, api.openverse.org/v1."""
from __future__ import annotations

import hashlib
import html
import json
import os
import pathlib
import re
import time

from motor.apoio_externo import chaves, licencas
from motor.apoio_externo.rede import ErroRede, Rede, Recuo, pagina_ok

BUSCA_VALE_S = 24 * 3600


def _int(x) -> int:
    try:
        return int(x or 0)
    except (TypeError, ValueError):
        return 0


def _texto(x, n: int = 120) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str(x or ""))).split())[:n]


class Provedor:
    nome = ""
    tipos: tuple = ("video", "imagem")
    com_chave = True                                         # banco de imagem com chave (Pixabay, Pexels); os abertos são False

    def __init__(self, cfg, rede: Rede | None = None, cache: pathlib.Path | None = None, chave: str | None = None):
        self.cfg, self.rede, self.cache, self._chave = cfg, rede or Rede(), cache, chave

    def ligado(self) -> bool:
        return bool(self.chave())

    def chave(self) -> str:
        return self._chave or chaves.chave(self.cfg, self.nome)

    def buscar(self, consulta: str, *, tipo: str = "video", orientacao: str = "vertical", n: int = 8, lang: str = "en") -> list[dict]:
        consulta = " ".join(str(consulta or "").split())[:100]
        if not consulta or tipo not in self.tipos or not self.ligado():
            return []
        arq = None
        if self.cache is not None:
            ch = hashlib.sha256(json.dumps([self.nome, consulta.lower(), tipo, orientacao, n, lang]).encode()).hexdigest()[:24]
            arq = pathlib.Path(self.cache) / f"{self.nome}_{ch}.json"
            try:
                if time.time() - arq.stat().st_mtime < BUSCA_VALE_S:
                    return json.loads(arq.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        achados = [a for a in self._buscar(consulta, tipo, orientacao, n, lang) if licencas.permitida(a) and a["variantes"]][:n]
        for a in achados:
            a["variantes"].sort(key=lambda v: v["w"] * v["h"])
            maior = a["variantes"][-1]
            a.update(url_arquivo=maior["url"], w=maior["w"], h=maior["h"])
        if arq is not None:
            try:
                arq.parent.mkdir(parents=True, exist_ok=True)
                tmp = arq.with_suffix(f".{os.getpid()}.tmp")
                tmp.write_text(json.dumps(achados, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, arq)
            except OSError:
                pass
        return achados

    def _buscar(self, consulta, tipo, orientacao, n, lang) -> list[dict]:
        raise NotImplementedError

    def _achado(self, ref, tipo, previa, variantes, *, licenca, autor=None, pagina=None, dur=None, tags="", ia=False) -> dict:
        return {"provedor": self.nome, "id": str(ref), "tipo": tipo, "url_previa": previa, "url_arquivo": None, "w": 0, "h": 0,
                "dur": float(dur) if dur else None, "licenca": licenca, "autor": _texto(autor, 80) or None, "pagina": pagina_ok(pagina),
                "tags": _texto(tags, 300), "ia": bool(ia),
                "variantes": [v for v in variantes if v.get("url") and v["w"] > 0 and v["h"] > 0]}


class Pixabay(Provedor):
    nome = "pixabay"

    def _buscar(self, consulta, tipo, orientacao, n, lang):
        q = {"key": self.chave(), "q": consulta, "lang": lang, "safesearch": "true", "per_page": max(20, min(60, n * 4))}
        out = []
        if tipo == "video":                               # a API de vídeo não filtra orientação nem duração: quem filtra é a escolha
            for h in self.rede.json("https://pixabay.com/api/videos/", {**q, "video_type": "film"}).get("hits") or []:
                vs = [v for v in (h.get("videos") or {}).values() if isinstance(v, dict)]
                previa = next((v.get("thumbnail") for k in ("small", "tiny", "medium") for v in [(h.get("videos") or {}).get(k) or {}]
                               if v.get("thumbnail")), None)
                out.append(self._achado(h.get("id"), "video", previa,
                                        [{"url": v.get("url"), "w": _int(v.get("width")), "h": _int(v.get("height")),
                                          "mb": round(_int(v.get("size")) / (1 << 20), 1)} for v in vs],
                                        licenca="pixabay", autor=h.get("user"), pagina=h.get("pageURL"), dur=h.get("duration"),
                                        tags=h.get("tags"), ia=h.get("isAiGenerated") or "ai generated" in str(h.get("tags")).lower()))
            return sorted(out, key=lambda a: _deitado(a) if orientacao == "vertical" else 0)
        for h in self.rede.json("https://pixabay.com/api/", {**q, "image_type": "photo", "orientation": orientacao}).get("hits") or []:
            w, a = _int(h.get("imageWidth")), _int(h.get("imageHeight"))
            esc = min(1.0, 1280 / max(w, a, 1))              # largeImageURL: até 1280 px no lado maior
            out.append(self._achado(h.get("id"), "imagem", h.get("webformatURL") or h.get("previewURL"),
                                    [{"url": h.get("largeImageURL"), "w": int(w * esc), "h": int(a * esc), "mb": 1.0}],
                                    licenca="pixabay", autor=h.get("user"), pagina=h.get("pageURL"), tags=h.get("tags"),
                                    ia=h.get("isAiGenerated") or "ai generated" in str(h.get("tags")).lower()))
        return out


class Pexels(Provedor):
    nome = "pexels"

    def _buscar(self, consulta, tipo, orientacao, n, lang):
        cab = {"Authorization": self.chave()}
        q = {"query": consulta, "per_page": max(15, min(40, n * 2)), "orientation": "portrait" if orientacao == "vertical" else "landscape",
             "locale": "pt-BR" if lang == "pt" else None}
        if tipo == "video":
            return [self._achado(v.get("id"), "video", v.get("image"),
                                 [{"url": f.get("link"), "w": _int(f.get("width")), "h": _int(f.get("height")),
                                   "mb": round(_int(f.get("size")) / (1 << 20), 1)} for f in v.get("video_files") or []
                                  if str(f.get("file_type") or "video/mp4") == "video/mp4"],
                                 licenca="pexels", autor=(v.get("user") or {}).get("name"), pagina=v.get("url"), dur=v.get("duration"),
                                 tags=str(v.get("url") or "").rstrip("/").rsplit("/", 1)[-1].replace("-", " "))
                    for v in self.rede.json("https://api.pexels.com/v1/videos/search", q, cab).get("videos") or []]
        return [self._achado(p.get("id"), "imagem", (p.get("src") or {}).get("medium"),
                             [{"url": (p.get("src") or {}).get("original"), "w": _int(p.get("width")), "h": _int(p.get("height")), "mb": 0}],
                             licenca="pexels", autor=p.get("photographer"), pagina=p.get("url"), tags=p.get("alt"))
                for p in self.rede.json("https://api.pexels.com/v1/search", q, cab).get("photos") or []]


class Commons(Provedor):
    """Wikimedia Commons, sem chave: só CC0 e domínio público, e nada com restrição de marca ou de imagem de pessoa."""
    nome = "commons"
    com_chave = False

    def ligado(self) -> bool:
        return os.environ.get("EDITOR_APOIO_ABERTOS", "1").strip() != "0"

    def _buscar(self, consulta, tipo, orientacao, n, lang):
        d = self.rede.json("https://commons.wikimedia.org/w/api.php", {
            "action": "query", "format": "json", "formatversion": 2, "maxlag": 5, "generator": "search", "gsrnamespace": 6, "gsrlimit": 30,
            "gsrsearch": f"{consulta} filetype:{'video' if tipo == 'video' else 'bitmap'} haslicense:unrestricted",
            "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 512,
            "iiextmetadatafilter": "License|LicenseShortName|Artist|Restrictions|ImageDescription"})
        if d.get("error"):                                   # «ocupado» e «maxlag» vêm com HTTP 200
            self.rede.recuar("commons.wikimedia.org")
            raise Recuo("commons.wikimedia.org está ocupado: pediu para esperar")
        paginas = (d.get("query") or {}).get("pages") or []
        out = []
        for p in sorted(paginas, key=lambda x: _int(x.get("index"))):
            ii = (p.get("imageinfo") or [{}])[0]
            m = {k: (v or {}).get("value") for k, v in (ii.get("extmetadata") or {}).items() if isinstance(v, dict)}
            mime = str(ii.get("mime") or "")
            if m.get("Restrictions") or (tipo == "imagem" and mime not in ("image/jpeg", "image/png", "image/webp")):
                continue
            out.append(self._achado(p.get("pageid"), tipo, ii.get("thumburl"),
                                    [{"url": ii.get("url"), "w": _int(ii.get("width")), "h": _int(ii.get("height")),
                                      "mb": round(_int(ii.get("size")) / (1 << 20), 1)}],
                                    licenca=licencas.de_commons(m.get("License"), m.get("LicenseShortName")), autor=m.get("Artist"),
                                    pagina=ii.get("descriptionurl"), dur=ii.get("duration"),
                                    tags=f"{p.get('title')} {m.get('ImageDescription') or ''}"))
        return out


class Openverse(Provedor):
    """Openverse, sem chave: só imagem, só CC0 e domínio público, e só de sites da lista de `rede.HOSTS`."""
    nome = "openverse"
    com_chave = False
    tipos = ("imagem",)

    def ligado(self) -> bool:
        return os.environ.get("EDITOR_APOIO_ABERTOS", "1").strip() != "0"

    def _buscar(self, consulta, tipo, orientacao, n, lang):
        from motor.apoio_externo.rede import host_ok
        d = self.rede.json("https://api.openverse.org/v1/images/", {
            "q": consulta, "license": "cc0,pdm", "category": "photograph", "page_size": 20, "mature": "false",
            "aspect_ratio": "tall" if orientacao == "vertical" else "wide"})
        return [self._achado(r.get("id"), "imagem", f"https://api.openverse.org/v1/images/{r.get('id')}/thumb/",
                             [{"url": r.get("url"), "w": _int(r.get("width")), "h": _int(r.get("height")), "mb": 0}],
                             licenca=str(r.get("license") or "").lower(), autor=r.get("creator"), pagina=r.get("foreign_landing_url"),
                             tags=f"{r.get('title')} " + " ".join(str((t or {}).get("name") or "") for t in r.get("tags") or []))
                for r in d.get("results") or [] if host_ok(r.get("url"))]


def _deitado(a: dict) -> int:
    v = a["variantes"][-1] if a["variantes"] else {"w": 1, "h": 1}
    return 0 if v["h"] >= v["w"] else 1


def todos(cfg, rede: Rede | None = None, cache=None) -> list[list[Provedor]]:
    """Em rodadas: primeiro os bancos com chave; os abertos só entram para a frase que ninguém ilustrou."""
    rede = rede or Rede()
    return [[p for p in (P(cfg, rede, cache) for P in linha) if p.ligado()] for linha in ((Pixabay, Pexels), (Commons, Openverse))]


def testar(cfg, banco: str, chave: str, rede: Rede | None = None) -> dict:
    """1 busca de verdade com a chave: {"funciona": True | False (o banco recusou) | None (não deu para saber), "motivo"}."""
    P = {"pixabay": Pixabay, "pexels": Pexels}[banco]
    try:
        achou = P(cfg, rede, chave=chave).buscar("food", tipo="imagem", n=3)
        return {"funciona": True, "motivo": "" if achou else "respondeu, mas sem nenhum resultado"}
    except Recuo:
        return {"funciona": None, "motivo": "o banco pediu para esperar; a chave não foi conferida"}
    except ErroRede as e:
        return {"funciona": False if re.search(r"respondeu 40[013]$", str(e)) else None, "motivo": str(e)}
