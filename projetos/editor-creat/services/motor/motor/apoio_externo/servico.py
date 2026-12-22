"""Da frase ao arquivo (22/12): `achar` escolhe pela prévia, `materializar` baixa só o que ficou no filme."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import pathlib
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from motor.apoio_externo import consultas, fonte, geracao, licencas, ligado, num, pasta_cache, preparo, provedores, regras
from motor.apoio_externo.rede import ErroRede, Rede

log = logging.getLogger("motor.apoio")

PREVIAS_POR_FRASE = 14
ARQUIVO_MAX_MB = 150.0
LIVRE_MIN_MB = 1024                   # com menos que isto livre no volume, nada é baixado: a montagem precisa do espaço
DUR_MIN_S = 2.0
# Texto por cima ou marca d'água na prévia. Medido em 22/12 com o modelo do servidor (10 fotos reais limpas, as mesmas com letreiro e
# as mesmas com marca d'água repetida): a PROBABILIDADE do SigLIP para "watermark" ou "poster with text" fica em 0,000 até com letreiro
# gigante e não serve; a DIFERENÇA de semelhança entre "com texto" e "sem texto" separa as três pilhas sem erro (limpas até 0,000;
# letreiro de 0,007 para cima; marca d'água de 0,019 para cima).
SUJA = ("a photo with large text written over it", "a stock photo with a watermark", "an advertisement poster with words")
LIMPA = ("a clean photo without any text", "a photograph")
SUJA_MAX = 0.004
TAGS_FORA = ("illustration", "vector", "clipart", "logo", "typography", "template", "green screen", "chroma", "3d render", "cartoon",
             "animation", "wallpaper", "mockup", "screenshot", "painting", "engraving", "drawing")
_TRAVA_CACHE = threading.Lock()


class ErroApoio(RuntimeError):
    """O apoio não entrou; o texto já é o aviso."""


class Apoio:
    """`rede`, `vetorizador` e `gerador` são injetáveis (testes). `pedido` e `recado` (o ajuste do dono) valem para as proibições."""

    def __init__(self, cfg, arm, projeto: str, *, pedido: dict | None = None, recado: str | None = None, rede: Rede | None = None,
                 vetorizador=None, gerador=None):
        self.cfg, self.arm, self.projeto, self.pedido, self.recado = cfg, arm, projeto, pedido or {}, recado
        self.rede, self._vz, self._gerar = rede or Rede(), vetorizador, gerador or geracao.gerar
        self.raiz = pasta_cache(cfg)
        self._brutos: dict[str, dict] = {}
        from motor.etapas.montagem import formatos as FMT
        self.fmt = FMT.dimensoes(self.pedido.get("formato"))

    def proibido(self) -> str | None:
        if not ligado():
            return "o apoio de fora está desligado neste servidor"
        return regras.fora_proibido(self.pedido, self.recado)

    # ------------------------------------------------------------ achar
    def achar(self, itens: list[dict], usados=()) -> list[tuple[dict | None, str]]:
        """`itens` = [{busca, busca_en?, origem_ok?, fala?, produtos?}] -> [(ficha ou None, motivo)], na mesma ordem. Nunca repete um
        arquivo no mesmo filme (`usados` = ids já no filme). Nunca levanta."""
        out: list = [(None, "")] * len(itens)
        porque = self.proibido()
        if porque:
            return [(None, porque)] * len(itens)
        vistos, fim = set(usados), time.monotonic() + num("EDITOR_APOIO_PRAZO_S", 90)
        pend = [i for i, x in enumerate(itens) if x.get("origem_ok") != "material"]
        for i in set(range(len(itens))) - set(pend):
            out[i] = (None, "a direção só aceita imagem do material")
        for i in list(pend):
            x = itens[i]
            porque = regras.so_a_gravacao(f"{x.get('busca') or ''} {x.get('busca_en') or ''}", self.pedido, x.get("produtos"))
            if porque:
                out[i] = (None, porque)
                pend.remove(i)
        falhas: list[str] = []
        for rodada in provedores.todos(self.cfg, self.rede, self.raiz / "buscas"):
            if not pend or not rodada or time.monotonic() > fim:
                continue
            try:
                notas = self._ranquear([itens[i] for i in pend], rodada, fim, falhas)
            except Exception as e:  # noqa: BLE001 - modelo sem memória, filho que caiu: sem escolha medida nada entra
                log.warning("apoio de fora: a escolha falhou (%s: %s)", type(e).__name__, e)
                falhas.append(f"a escolha por imagem falhou ({type(e).__name__})")
                break
            for i, fichas in zip(list(pend), notas):
                f = next((f for f in fichas if f["id"] not in vistos), None)
                if f is not None:
                    vistos.add(f["id"])
                    self._guardar(f["id"], {"ficha": f, "achado": self._brutos[f["id"]]})      # só a escolhida pode ser baixada
                    out[i] = (f, "")
                    pend.remove(i)
        reservadas = 0
        for i in pend:
            f, motivo = self._por_ia(itens[i], reservadas, vistos)
            if f is not None:
                vistos.add(f["id"])
                reservadas += not self.arm.existe(f["chave"])
            out[i] = (f, motivo if f is None and motivo else "" if f else "nenhum banco tem imagem que sirva")
            if f is None and falhas:
                out[i] = (None, f"{out[i][1]} ({'; '.join(dict.fromkeys(falhas))[:160]})")
        return out

    def _por_ia(self, x: dict, reservadas: int, vistos: set) -> tuple[dict | None, str]:
        busca = str(x.get("busca") or "").strip()
        if x.get("origem_ok") == "banco" or not geracao.ligada(self.cfg):
            return None, ""
        porque = (regras.ia_proibida(self.pedido, self.recado) or regras.ia_nao_pode(f"{busca} {x.get('busca_en') or ''}", x.get("fala"), self.pedido, x.get("produtos")))
        fid = hashlib.sha1(f"ia:{self.projeto}:{busca.lower()}".encode()).hexdigest()[:10]
        ch = f"projetos/{self.projeto}/apoio/{fid}.mp4"
        if not porque and not self.arm.existe(ch):
            porque = geracao.cabe(self.arm, self.projeto, reservadas)
        if porque or fid in vistos:
            return None, f"nenhum banco tem a imagem e a IA não pode criar: {porque or 'a mesma cena já está no filme'}"
        w, h = (int(round(self.fmt[k] * 1.1 / 2)) * 2 for k in ("w", "h"))
        f = {"id": fid, "provedor": "ia", "ref": fid, "tipo": "imagem", "chave": ch, "w": w, "h": h, "dur": preparo.DUR_IMAGEM_S,
             "licenca": "gerada_ia", "busca": busca[:80], **({"busca_en": str(x["busca_en"])[:80]} if x.get("busca_en") else {})}
        self._guardar(fid, {"ficha": f, "ia": True, "busca": busca, "busca_en": x.get("busca_en")})
        return f, ""

    def _candidatos(self, x: dict, rodada, fim: float, falhas: list) -> list[dict]:
        """Os achados da rodada para a frase, já com licença, forma e assunto filtrados; vertical e vídeo na frente."""
        vertical = self.fmt["h"] >= self.fmt["w"]
        vistos, out = set(), []
        for q, lang in consultas.para(x.get("busca") or "", x.get("busca_en")):
            for p in rodada:
                for tipo in p.tipos:
                    if time.monotonic() > fim:
                        return out
                    if lang == "pt" and p.nome in ("commons", "openverse"):
                        continue
                    try:
                        achados = p.buscar(q, tipo=tipo, orientacao="vertical" if vertical else "horizontal", n=8, lang=lang)
                    except ErroRede as e:                   # este banco fica de fora desta vez; os outros seguem
                        falhas.append(str(e))
                        continue
                    for a in achados:
                        ch = (a["provedor"], a["id"])
                        if ch in vistos or not licencas.permitida(a) or a.get("ia") or not a.get("url_previa"):
                            continue
                        if tipo == "video" and float(a.get("dur") or 0) < DUR_MIN_S:
                            continue
                        if any(t in f" {str(a.get('tags')).lower()} " for t in TAGS_FORA):
                            continue
                        v = preparo.variante(a, self.fmt, ARQUIVO_MAX_MB)
                        if v is None:
                            continue
                        vistos.add(ch)
                        out.append({**a, "variante": v, "de_pe": (v["h"] >= v["w"]) == vertical})
            if len(out) >= PREVIAS_POR_FRASE:
                break
        # vídeo antes de foto, de pé antes de deitado; a foto guarda 4 lugares para a frase que nenhum vídeo mostra
        out.sort(key=lambda a: not a["de_pe"])
        fotos = [a for a in out if a["tipo"] != "video"]
        videos = [a for a in out if a["tipo"] == "video"][:PREVIAS_POR_FRASE - min(4, len(fotos))]
        return videos + fotos[:PREVIAS_POR_FRASE - len(videos)]

    def _ranquear(self, itens: list[dict], rodada, fim: float, falhas: list) -> list[list[dict]]:
        """Para cada frase, as fichas que passam da nota mínima, melhor primeiro. O modelo roda uma vez para todas."""
        from motor.etapas import broll_busca as BR
        cands = [self._candidatos(x, rodada, fim, falhas) for x in itens]
        unicos = {(a["provedor"], a["id"]): a for cs in cands for a in cs}
        previas = self._previas(list(unicos.values()), falhas)
        chaves = [k for k in unicos if k in previas]
        if not chaves:
            return [[] for _ in itens]
        vz = self._vz or BR.Vetorizador(self.cfg)
        # a frase em português e «a photo of ...» pontuam melhor que as palavras secas da busca (mesma medida: 0,75 e 0,36 contra 0,12
        # para o mesmo homem no carro); vale a maior das três
        def ditos(x):
            en, pt = str(x.get("busca_en") or "").strip(), str(x.get("busca") or "").strip()
            return [t for t in dict.fromkeys((pt, en, f"a photo of {en}" if en else "")) if t]
        frases = [ditos(x) for x in itens]
        textos = list(dict.fromkeys([t for ts in frases for t in ts] + [*SUJA, *LIMPA]))
        imgs = [str(previas[k]) for k in chaves]
        vi, vt = vz._rodar(imgs, textos) if hasattr(vz, "_rodar") else (vz.imagens(imgs), vz.textos(textos))
        sims = np.asarray(vt) @ np.asarray(vi).T                                            # textos x imagens
        notas = BR.nota(sims, vz.escala, vz.vies)
        lin, col, piso = {t: i for i, t in enumerate(textos)}, {k: i for i, k in enumerate(chaves)}, num("EDITOR_APOIO_NOTA", BR.NOTA_APOIO)
        suja = sims[[lin[t] for t in SUJA]].max(axis=0) - sims[[lin[t] for t in LIMPA]].max(axis=0)
        out = []
        for x, cs, ts in zip(itens, cands, frases):
            fichas = []
            for a in cs:
                j = col.get((a["provedor"], a["id"]))
                if j is None:
                    continue
                n = float(max(notas[lin[t], j] for t in ts))
                if n < piso or suja[j] > SUJA_MAX:
                    continue
                # receita do filme aprovado: vídeo antes de foto (as duas já passaram da nota mínima); de pé desempata notas parecidas
                fichas.append(((a["tipo"] != "video", -n * (1.25 if a["de_pe"] else 1.0)), self._ficha(a, x, n)))
            out.append([f for _, f in sorted(fichas, key=lambda t: t[0])])
        return out

    def _ficha(self, a: dict, x: dict, nota: float) -> dict:
        fid = hashlib.sha1(f"{a['provedor']}:{a['tipo']}:{a['id']}".encode()).hexdigest()[:10]
        v = a["variante"]
        w, h = preparo.dims(v["w"], v["h"], self.fmt)
        dur = min(preparo.DUR_VIDEO_MAX_S, float(a["dur"])) if a["tipo"] == "video" else preparo.DUR_IMAGEM_S
        f = {"id": fid, "provedor": a["provedor"], "ref": a["id"], "tipo": a["tipo"], "chave": f"projetos/{self.projeto}/apoio/{fid}.mp4",
             "w": w, "h": h, "dur": round(dur - (0.1 if a["tipo"] == "video" else 0), 2), "licenca": a["licenca"], "autor": a.get("autor"),
             "pagina": a.get("pagina"), "busca": str(x.get("busca") or "")[:80],
             "busca_en": str(x.get("busca_en") or "")[:80] or None, "nota": round(nota, 3)}
        f = {k: y for k, y in f.items() if y is not None}
        self._brutos[fid] = {k: y for k, y in a.items() if k != "variantes"}
        return f

    def _previas(self, achados: list[dict], falhas: list) -> dict:
        pasta = self.raiz / "previas"

        def uma(a):
            arq = pasta / (hashlib.sha1(f"{a['provedor']}:{a['tipo']}:{a['id']}".encode()).hexdigest()[:16] + ".jpg")
            if not arq.is_file():
                tmp = arq.with_name(f"{arq.stem}.{os.getpid()}.{threading.get_ident()}.tmp")
                try:
                    self.rede.baixar(a["url_previa"], tmp, teto_mb=4, tempo_s=15)
                    import cv2
                    if cv2.imread(str(tmp)) is None:
                        raise ErroRede("prévia que não é imagem")
                    tmp.replace(arq)
                finally:
                    tmp.unlink(missing_ok=True)
            return arq
        out = {}
        with ThreadPoolExecutor(max_workers=6, thread_name_prefix="previa") as pool:
            for a, fut in [(a, pool.submit(uma, a)) for a in achados]:
                try:
                    out[(a["provedor"], a["id"])] = fut.result()
                except Exception as e:  # noqa: BLE001 - sem a prévia, este não é comparado
                    if isinstance(e, ErroRede):
                        falhas.append(str(e))
        return out

    # ------------------------------------------------------------ fichas pendentes (o endereço do arquivo não vai na direção)
    def _pendente(self, fid: str) -> pathlib.Path:
        return self.raiz / "fichas" / f"{self.projeto}_{fid}.json"

    def _guardar(self, fid: str, d: dict) -> None:
        arq = self._pendente(fid)
        arq.parent.mkdir(parents=True, exist_ok=True)
        tmp = arq.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(arq)

    def tem(self, f: dict) -> bool:
        """A ficha é deste projeto e o arquivo existe (ou ainda pode ser baixado)?"""
        return fonte.valida(f) and f["chave"].startswith(f"projetos/{self.projeto}/") and (
            self.arm.existe(f["chave"]) or self._pendente(f["id"]).is_file())

    # ------------------------------------------------------------ materializar
    def materializar(self, f: dict) -> None:
        """Garante o arquivo da ficha no armazenamento do projeto. Levanta ErroApoio com o motivo; nada fica pela metade."""
        if self.arm.existe(f["chave"]):
            return
        try:
            p = json.loads(self._pendente(f["id"]).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ErroApoio("o arquivo do apoio não está mais guardado") from None
        livre = shutil.disk_usage(self.raiz).free >> 20
        if livre < LIVRE_MIN_MB:
            raise ErroApoio(f"pouco espaço no servidor ({livre} MB livres)")
        alvo = self.raiz / "arquivos" / f"{f['id']}_{f['w']}x{f['h']}.mp4"
        alvo.parent.mkdir(parents=True, exist_ok=True)
        bruto = alvo.with_name(f"{alvo.stem}.{os.getpid()}.bruto")
        a = p.get("achado") or {}
        try:
            if alvo.is_file():
                os.utime(alvo)
            else:
                if p.get("ia"):
                    self._gerar(self.cfg, self.arm, self.projeto, p["busca"], p.get("busca_en"), bruto, razao=self._razao())
                else:
                    self.rede.baixar(a["variante"]["url"], bruto, teto_mb=ARQUIVO_MAX_MB)
                preparo.clipe(bruto, alvo, tipo=f["tipo"], w=int(f["w"]), h=int(f["h"]), dur=float(f["dur"]), cfg=self.cfg)
            self.arm.gravar_bytes(f["chave"], alvo.read_bytes())
        except (ErroRede, geracao.SemImagem) as e:
            raise ErroApoio(str(e)) from None
        except Exception as e:  # noqa: BLE001 - ffmpeg, disco: o detalhe fica no log
            log.warning("apoio %s não ficou pronto (%s: %s)", f["id"], type(e).__name__, str(e)[-300:])
            raise ErroApoio(f"o arquivo não serviu ({type(e).__name__})") from None
        finally:
            bruto.unlink(missing_ok=True)
        reg = licencas.ficha({**a, "provedor": f["provedor"], "id": f.get("ref") or f["id"], "licenca": f["licenca"]})
        self.arm.gravar_json(f["chave"][:-4] + ".json", {**reg, "arquivo": f["chave"], "url_arquivo": (a.get("variante") or {}).get("url"),
                                                         "busca": f.get("busca"), "projeto": self.projeto})
        limpar_cache(self.raiz)

    def _razao(self) -> str:
        from motor.etapas.montagem import formatos as FMT
        return FMT.razao(self.fmt["w"], self.fmt["h"])


def limpar_cache(raiz: pathlib.Path, teto_mb: float | None = None) -> int:
    """Tira os arquivos menos usados até o cache caber no teto. O que entrou em filme está no projeto, não aqui."""
    teto = (num("EDITOR_APOIO_CACHE_MB", 2048) if teto_mb is None else teto_mb) * (1 << 20)
    with _TRAVA_CACHE:
        arqs = []
        for a in pathlib.Path(raiz).rglob("*"):
            try:
                st = a.stat()
            except OSError:
                continue
            if a.is_file():
                arqs.append((st.st_mtime, st.st_size, a))
        total, saiu = sum(x[1] for x in arqs), 0
        for _, tam, a in sorted(arqs, key=lambda x: x[0]):
            if total <= teto:
                break
            a.unlink(missing_ok=True)
            total -= tam
            saiu += 1
    return saiu
