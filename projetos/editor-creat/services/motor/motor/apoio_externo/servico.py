"""Da frase ao arquivo (22/12): `achar` escolhe pela prévia, `materializar` baixa só o que ficou no filme."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import pathlib
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from motor.apoio_externo import consultas, fonte, geracao, licencas, ligado, num, pasta_cache, prateleira, preparo, provedores, regras
from motor.apoio_externo.rede import ErroRede, Rede, Recuo

log = logging.getLogger("motor.apoio")

PREVIAS_POR_FRASE = 14
ARQUIVO_MAX_MB = 80.0
FOLGA_MONTAGEM = 512 << 20            # o apoio para de baixar bem antes de a montagem ficar sem o mínimo dela
FICHA_VALE_S = 30 * 86400
TEXTO_MIN = 0.75                      # escolha pelo texto do banco: fração das palavras da busca que o título ou as etiquetas precisam ter
VAZIAS = {"a", "an", "the", "in", "on", "of", "at", "with", "and", "for", "to", "de", "da", "do", "no", "na", "com", "e", "o", "um", "uma", "em"}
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
        self.prazo: float | None = None                      # até quando (monotonic) os arquivos de um filme podem ser baixados (`abrir_prazo`)
        from motor.etapas.montagem import formatos as FMT
        self.fmt = FMT.dimensoes(self.pedido.get("formato"))

    def tem_banco(self) -> bool:
        """Há banco de imagem COM CHAVE neste servidor? Os abertos (Commons, Openverse) são procurados mesmo sem ele, mas têm pouca
        coisa e recusam muito: o diretor não pode contar com eles (direcao.acervo_para_prompt)."""
        return any(p.com_chave for r in provedores.todos(self.cfg, self.rede) for p in r)

    def abrir_prazo(self) -> None:
        """23/12: os arquivos de um filme vinham um por um, até 60 s cada: com 14 vídeos e rede lenta eram vários minutos sem ninguém saber. Dali em
        diante o que não chegou em EDITOR_APOIO_BAIXAR_S não entra: a tela fica com quem fala."""
        self.prazo = time.monotonic() + num("EDITOR_APOIO_BAIXAR_S", 240)

    def da_prateleira(self) -> str:
        """Os nomes do que a prateleira da casa tem, para o diretor pedir pelo nome; vazio com ela desligada."""
        return prateleira.nomes() if prateleira.ligada() else ""

    def tem_ia(self) -> bool:
        return geracao.ligada(self.cfg) and not regras.ia_proibida(self.pedido, self.recado)

    def proibido(self) -> str | None:
        if not ligado():
            return "o apoio de fora está desligado neste servidor"
        return regras.fora_proibido(self.pedido, self.recado)

    # ------------------------------------------------------------ achar
    def achar(self, itens: list[dict], usados=()) -> list[tuple[dict | None, str]]:
        """`itens` = [{busca, busca_en?, origem_ok?, palavra?, fala?, produtos?}] -> [(ficha ou None, motivo)], na mesma ordem. Nunca repete um
        arquivo no mesmo filme (`usados` = ids já no filme). A prateleira da casa primeiro (sem rede, sem modelo); o que ela não tem segue
        para os bancos. Nunca levanta."""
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
            # a guarda lê também o que vai ser digitado no banco: «fazendo compras» vira «grocery shopping»
            ditas = " ".join([str(x.get("busca") or ""), str(x.get("busca_en") or ""), *[q for q, _ in consultas.para(x.get("busca") or "", x.get("busca_en"))]])
            porque = regras.so_a_gravacao(ditas, self.pedido, x.get("produtos"))
            if not porque and not x.get("busca_en") and prateleira.so_engano(x.get("busca")):
                porque = "nome de mercado que engana banco de imagem (corte, miúdo ou produto composto)"
            if porque:
                out[i] = (None, porque)
                pend.remove(i)
        # 23/12: vídeo antes de foto. O da casa responde na hora; onde ela só tem foto e há banco com chave, a foto fica de reserva enquanto
        # o banco procura um vídeo (antes a foto da casa tirava a frase da fila e o banco nem era perguntado)
        tem_banco, reserva = self.tem_banco(), {}
        for i in list(pend):
            f = self._na_prateleira(itens[i], vistos)
            if f is None:
                continue
            vistos.add(f["id"])
            if f["tipo"] == "imagem" and tem_banco:
                reserva[i] = f
                continue
            out[i] = (f, "")
            pend.remove(i)
        falhas: list[str] = []
        # por frase: um banco COM CHAVE respondeu? alguma falha impediu de saber se ele tem a cena? Só o primeiro sem o segundo abre a
        # vez da imagem por IA (servico._por_ia)
        estado = {i: {"respondeu": False, "impedido": False} for i in pend}
        sem_modelo = False
        for rodada in provedores.todos(self.cfg, self.rede, self.raiz / "buscas"):
            if not pend or not rodada:
                continue
            frases, ests = [itens[i] for i in pend], [estado[i] for i in pend]
            cands = [self._candidatos(x, rodada, fim, falhas, e) for x, e in zip(frases, ests)]
            notas = None
            if not sem_modelo:
                try:
                    notas = self._ranquear(frases, cands, fim, falhas, ests)
                except Exception as e:  # noqa: BLE001 - sem memória, na fila do modelo, filho que caiu
                    log.warning("apoio de fora: a escolha por imagem falhou (%s: %s)", type(e).__name__, e)
                    falhas.append(f"a escolha por imagem falhou ({type(e).__name__})")
                    sem_modelo = True
            if notas is None:
                for e in ests:
                    e["impedido"] = True
                notas = [self._por_texto(x, cs) for x, cs in zip(frases, cands)]
            for i, fichas in zip(list(pend), notas):
                f = next((f for f in fichas if f["id"] not in vistos and (i not in reserva or f["tipo"] == "video")), None)
                if f is None and i in reserva:
                    out[i] = (reserva.pop(i), "")
                    pend.remove(i)
                    continue
                if f is not None:
                    vistos.add(f["id"])
                    self._guardar(f["id"], {"ficha": f, "achado": self._brutos[f["id"]]})      # só a escolhida pode ser baixada
                    out[i] = (f, "")
                    pend.remove(i)
        for i, f in reserva.items():                         # o prazo acabou antes de o banco responder
            if i in pend:
                out[i] = (f, "")
                pend.remove(i)
        reservadas = 0
        for i in pend:
            f, motivo = self._por_ia(itens[i], reservadas, vistos, estado[i])
            if f is not None:
                vistos.add(f["id"])
                reservadas += not self.arm.existe(f["chave"])
            out[i] = (f, motivo if f is None and motivo else "" if f else "nenhum banco tem imagem que sirva")
            if f is None and falhas:
                out[i] = (None, f"{out[i][1]} ({'; '.join(dict.fromkeys(falhas))[:160]})")
        return out

    def _na_prateleira(self, x: dict, vistos: set, *, tipo: str | None = None) -> dict | None:
        """A imagem da casa para esta frase (prateleira.py), já conferida no recorte: nem prévia nem modelo. Site que pediu para esperar,
        ou que acabou de não responder (`_baixar`), fica de fora. `tipo`: só "video" ou só "imagem". `x.situacao`: a ficha leva a marca (AF.nao_serve_mais)."""
        if not prateleira.ligada():
            return None
        try:
            for m in prateleira.candidatos(x, projeto=self.projeto, cfg=self.cfg, produtos=x.get("produtos")):
                if tipo and m["tipo"] != tipo:
                    continue
                a, site = prateleira.achado(m), urllib.parse.urlsplit(m["url"]).hostname
                if self.rede.descansando(site):
                    continue
                # no filme deitado a foto em pé vira uma faixa: não serve. O contrário serve, porque a ficha diz onde está o assunto
                if (self.fmt["w"] > self.fmt["h"] and a["w"] < a["h"]) or {self._fid(a), self._fid(a, antes=True)} & set(vistos) or not licencas.permitida(a):
                    continue
                v = preparo.variante(a, self.fmt, ARQUIVO_MAX_MB)
                if v is None:
                    continue
                f = {**self._ficha({**a, "variante": v}, x, 1.0), **({"situacao": True} if x.get("situacao") else {})}
                self._guardar(f["id"], {"ficha": f, "achado": self._brutos[f["id"]], "frase": {k: x[k] for k in ("busca", "busca_en", "palavra", "produtos", "situacao") if x.get(k)}})
                return f
        except Exception as e:  # noqa: BLE001 - ficha torta, disco: a frase segue para os bancos de fora
            log.warning("prateleira: a frase não foi atendida (%s: %s)", type(e).__name__, e)
        return None

    def corrida(self, f: dict) -> dict:
        """23/12: a ficha guardada de um vídeo da prateleira, na cadência de hoje (preparo.corrida). Outro arquivo, com outro nome: o que o filme
        entregue usa fica como está. A própria ficha quando não é vídeo da casa, já é dela ou a prateleira não a tem mais."""
        m = prateleira.item(f.get("ref")) if f.get("provedor") == prateleira.PROVEDOR and f.get("tipo") == "video" and not f.get("corrido") else None
        a = prateleira.achado(m) if m else None
        v = preparo.variante(a, self.fmt, ARQUIVO_MAX_MB) if a else None
        if v is None:
            return f
        nova = {**self._ficha({**a, "variante": v}, f, float(f.get("nota") or 1.0)), **({"situacao": True} if f.get("situacao") else {})}
        frase = {**{k: f[k] for k in ("busca", "busca_en", "situacao") if f.get(k)}, **(self._guardado(f).get("frase") or {})}
        self._guardar(nova["id"], {"ficha": nova, "achado": self._brutos[nova["id"]], "frase": frase})
        return nova

    def outra(self, f: dict, vistos) -> dict | None:
        """A ficha da prateleira não veio: outra imagem do mesmo conceito (de outro site, se o dela não respondeu). None quando não é da
        prateleira ou não há."""
        p = self._guardado(f)
        if f.get("provedor") != prateleira.PROVEDOR or not p.get("frase"):
            return None
        return self._na_prateleira(p["frase"], {*vistos, f["id"]})

    def _por_ia(self, x: dict, reservadas: int, vistos: set, estado: dict) -> tuple[dict | None, str]:
        """A IA nunca é saída de erro: só com ela ligada E um banco com chave tendo respondido, sem falha nenhuma, que não tem a cena."""
        busca = str(x.get("busca") or "").strip()
        if x.get("origem_ok") == "banco" or not geracao.ligada(self.cfg) or not estado["respondeu"] or estado["impedido"]:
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

    def _candidatos(self, x: dict, rodada, fim: float, falhas: list, estado: dict) -> list[dict]:
        """Os achados da rodada para a frase, já com licença, forma e assunto filtrados; vertical e vídeo na frente. Anota em
        `estado` se um banco com chave respondeu e se algum deles falhou ou ficou sem tempo."""
        vertical = self.fmt["h"] >= self.fmt["w"]
        vistos, out = set(), []
        for q, lang in consultas.para(x.get("busca") or "", x.get("busca_en")):
            for p in rodada:
                for tipo in p.tipos:
                    resta = fim - time.monotonic()
                    if resta <= 0:
                        estado["impedido"] = estado["impedido"] or p.com_chave
                        return self._em_ordem(out)
                    if lang == "pt" and p.nome in ("commons", "openverse"):
                        continue
                    try:
                        achados = p.buscar(q, tipo=tipo, orientacao="vertical" if vertical else "horizontal", n=8, lang=lang)
                    except ErroRede as e:                   # este banco fica de fora desta vez; os outros seguem
                        falhas.append(str(e))
                        estado["impedido"] = estado["impedido"] or p.com_chave
                        continue
                    estado["respondeu"] = estado["respondeu"] or p.com_chave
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
                        de_pe = (v["h"] >= v["w"]) == vertical
                        if tipo == "imagem" and not de_pe:      # foto deitada: o recorte joga fora dois terços dela
                            continue
                        vistos.add(ch)
                        out.append({**a, "variante": v, "de_pe": de_pe, "com_chave": p.com_chave})
            if len(out) >= PREVIAS_POR_FRASE:
                break
        return self._em_ordem(out)

    @staticmethod
    def _em_ordem(out: list[dict]) -> list[dict]:
        # vídeo antes de foto, de pé antes de deitado; a foto guarda 4 lugares para a frase que nenhum vídeo mostra
        out.sort(key=lambda a: not a["de_pe"])
        fotos = [a for a in out if a["tipo"] != "video"]
        videos = [a for a in out if a["tipo"] == "video"][:PREVIAS_POR_FRASE - min(4, len(fotos))]
        return videos + fotos[:PREVIAS_POR_FRASE - len(videos)]

    def _por_texto(self, x: dict, cands: list[dict]) -> list[dict]:
        """Sem o modelo de imagem nesta hora: a escolha pelo que o banco ESCREVEU do item, com corte alto. Só banco com chave (o título
        dos abertos é nome de arquivo), só gravado na posição do filme, e quase todas as palavras da busca no título ou nas etiquetas."""
        raiz = lambda w: w[:-3] + "y" if w.endswith("ies") and len(w) > 4 else w[:-1] if w.endswith("s") and len(w) > 3 else w  # noqa: E731
        buscas = [{raiz(w) for w in regras.norm(q).split() if w not in VAZIAS} for q, _ in consultas.para(x.get("busca") or "", x.get("busca_en"))[:1]]
        out = []
        for a in cands:
            if not a.get("com_chave") or not a["de_pe"]:
                continue
            tem = {raiz(w) for w in regras.norm(a.get("tags")).split()}
            n = max((len(b & tem) / len(b) for b in buscas if b and len(b & tem) >= min(2, len(b))), default=0.0)
            if n >= TEXTO_MIN:
                out.append(((a["tipo"] != "video", -n), {**self._ficha(a, x, n), "escolha": "texto"}))
        return [f for _, f in sorted(out, key=lambda t: t[0])]

    def _ranquear(self, itens: list[dict], cands: list[list[dict]], fim: float, falhas: list, estados: list[dict]) -> list[list[dict]]:
        """Para cada frase, as fichas que passam da nota mínima, melhor primeiro. O modelo roda uma vez para todas."""
        from motor.etapas import broll_busca as BR
        unicos = {(a["provedor"], a["id"]): a for cs in cands for a in cs}
        previas = self._previas(list(unicos.values()), falhas, fim)
        for cs, e in zip(cands, estados):                 # prévia que não veio: não dá para dizer que o banco não tem a cena
            if any(a.get("com_chave") and (a["provedor"], a["id"]) not in previas for a in cs):
                e["impedido"] = True
        chaves = [k for k in unicos if k in previas]
        if not chaves:
            return [[] for _ in itens]
        vz = self._vz or BR.Vetorizador(self.cfg)
        if isinstance(vz, BR.Vetorizador):
            vz.espera_s = max(5.0, fim - time.monotonic())    # outro filme com o modelo aberto: espera a vez até o prazo desta busca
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

    @staticmethod
    def _fid(a: dict, antes: bool = False) -> str:
        """O vídeo de hoje é preparado em outra cadência (`corrido`) e por isso tem outro nome de arquivo; `antes`: o nome que ele tinha."""
        return hashlib.sha1(f"{a['provedor']}:{a['tipo']}:{a['id']}{':corrido' if a['tipo'] == 'video' and not antes else ''}".encode()).hexdigest()[:10]

    def _ficha(self, a: dict, x: dict, nota: float) -> dict:
        fid = self._fid(a)
        v = a["variante"]
        w, h = preparo.dims(v["w"], v["h"], self.fmt)
        dur = min(preparo.DUR_VIDEO_MAX_S, float(a["dur"])) if a["tipo"] == "video" else preparo.DUR_IMAGEM_S
        f = {"id": fid, "provedor": a["provedor"], "ref": a["id"], "tipo": a["tipo"], "chave": f"projetos/{self.projeto}/apoio/{fid}.mp4",
             "w": w, "h": h, "dur": round(dur - (0.1 if a["tipo"] == "video" else 0), 2), "licenca": a["licenca"], "autor": a.get("autor"),
             "pagina": a.get("pagina"), "busca": str(x.get("busca") or "")[:80],
             "busca_en": str(x.get("busca_en") or "")[:80] or None, "nota": round(nota, 3)}
        if a["tipo"] == "video":
            f["corrido"] = True                             # 23/12: nenhum quadro repetido (preparo.corrida)
            f["trecho"] = "melhor"                          # 23/12: entra o melhor pedaço, não o começo do arquivo (a ficha de antes remonta do começo)
        f = {k: y for k, y in f.items() if y is not None}
        self._brutos[fid] = {k: y for k, y in a.items() if k != "variantes"}
        return f

    def _previas(self, achados: list[dict], falhas: list, fim: float) -> dict:
        """{(provedor, id): miniatura}, até o prazo da busca: a que não chegou a tempo fica de fora. Vídeo deitado é medido pelo recorte
        do meio, que é o que aparece no filme (o plano dele não segue ninguém)."""
        pasta = self.raiz / "previas"
        razao = self.fmt["w"] / self.fmt["h"]

        def uma(a):
            arq = pasta / (hashlib.sha1(f"{a['provedor']}:{a['tipo']}:{a['id']}:{razao:.3f}".encode()).hexdigest()[:16] + ".jpg")
            if not arq.is_file():
                resta = fim - time.monotonic()
                if resta <= 0:
                    raise ErroRede("o prazo da busca acabou antes da prévia")
                tmp = arq.with_name(f"{arq.stem}.{os.getpid()}.{threading.get_ident()}.tmp")
                try:
                    self.rede.baixar(a["url_previa"], tmp, teto_mb=4, tempo_s=min(15.0, resta))
                    m = preparo.medidas(tmp)
                    if not m or m[0] * m[1] > 16_000_000:
                        raise ErroRede("prévia que não é uma miniatura")
                    import cv2
                    q = cv2.imread(str(tmp))
                    if q is None:
                        raise ErroRede("prévia que não é imagem")
                    h, w = q.shape[:2]
                    if w / h > razao * 1.02:                   # só a janela que vai para a tela
                        lw = max(8, int(h * razao))
                        q = q[:, (w - lw) // 2:(w - lw) // 2 + lw]
                    ok, dados = cv2.imencode(".jpg", q, [cv2.IMWRITE_JPEG_QUALITY, 92])
                    if not ok:
                        raise ErroRede("prévia que não se grava")
                    tmp.write_bytes(dados.tobytes())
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

    def _registro(self, f: dict) -> str:
        return f["chave"][:-4] + ".json"

    def _guardado(self, f: dict) -> dict:
        """O que o EDITOR gravou desta ficha: {ficha, achado} do cache ou, para o que já entrou no filme, do registro ao lado do arquivo."""
        try:
            return json.loads(self._pendente(f["id"]).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        try:
            return self.arm.ler_json(self._registro(f), padrao={}) or {}
        except Exception:  # noqa: BLE001 - registro ilegível é registro que não existe
            return {}

    def conferir(self, f) -> dict | None:
        """A ficha GUARDADA desta, ou None. O texto da direção passa por um modelo: medida, licença e origem que vierem dele só valem se
        forem as mesmas que o editor gravou."""
        if not fonte.valida(f) or f["chave"] != f"projetos/{self.projeto}/apoio/{f['id']}.mp4":
            return None
        g = self._guardado(f).get("ficha")
        if not fonte.valida(g) or any(g.get(k) != f.get(k) for k in ("id", "chave", "provedor", "ref", "tipo", "licenca", "w", "h", "dur")):
            return None
        if "luz" not in g:                                   # escolhida de novo depois de baixada: o que se mediu está no registro ao lado do arquivo
            try:
                medido = (self.arm.ler_json(self._registro(g), padrao={}) or {}).get("ficha") or {}
            except Exception:  # noqa: BLE001 - sem registro, vale a ficha
                medido = {}
            g = {**g, **{k: medido[k] for k in ("luz", "parado") if k in medido}}
        return dict(g)

    # ------------------------------------------------------------ materializar
    def _espaco(self, mb: float) -> None:
        from motor import disco
        piso = max(int(num("EDITOR_APOIO_LIVRE_GB", 2.0) * (1 << 30)), disco.minimo_bytes("montagem") + FOLGA_MONTAGEM)
        livre = disco.livre(self.cfg.dados)
        if livre - int(mb * (1 << 20)) < piso:
            raise ErroApoio(f"pouco espaço no servidor ({livre / (1 << 30):.1f} GB livres)".replace(".", ","))

    def _teto_do_filme(self, novos: int) -> None:
        """Arquivos e bytes de apoio deste filme, com o que está para entrar."""
        pref = f"projetos/{self.projeto}/apoio/"
        tam = []
        for k in self.arm.listar(pref):
            if str(k).endswith(".mp4"):
                try:
                    prov = getattr(self.arm, "provedor", None)
                    tam.append(prov.tamanho(k) if prov is not None else self.arm.caminho(k).stat().st_size)
                except Exception:  # noqa: BLE001, S112 - sumiu no meio: não conta
                    continue
        n, mb = int(num("EDITOR_APOIO_FILME_MAX", 45)), num("EDITOR_APOIO_FILME_MB", 350)
        if len(tam) + 1 > n:
            raise ErroApoio(f"o filme já tem {n} arquivos de fora")
        if sum(tam) + novos > mb * (1 << 20):
            raise ErroApoio(f"o apoio de fora deste filme passaria de {mb:.0f} MB")

    def _por_no_projeto(self, alvo: pathlib.Path, chave: str) -> None:
        """O arquivo do cache entra no armazenamento do projeto sem ocupar em dobro (ligação física); em outro disco ou no R2, cópia.
        Nada aqui regrava um arquivo no lugar (sempre troca), então apagar um lado nunca mexe no outro."""
        prov = getattr(self.arm, "provedor", None)
        if prov is None or getattr(prov, "nome", "") == "local":
            dest = pathlib.Path(self.arm.caminho(chave))
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(f".{dest.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            try:
                os.link(alvo, tmp)
                os.replace(tmp, dest)
                return
            except OSError:
                pass
            finally:
                tmp.unlink(missing_ok=True)
        if prov is not None:
            prov.gravar(chave, alvo)
        else:
            self.arm.gravar_bytes(chave, alvo.read_bytes())

    def materializar(self, f: dict) -> dict:
        """Garante o arquivo da ficha no armazenamento do projeto. -> a ficha, com o que só o arquivo na mão diz (`parado`, `luz`). Levanta
        ErroApoio com o motivo; nada fica pela metade."""
        g = self.conferir(f)
        if g is None:
            raise ErroApoio("a ficha do apoio não confere com a que o editor guardou")
        f, p = g, self._guardado(f)
        da_casa = f["provedor"] == prateleira.PROVEDOR
        if self.arm.existe(f["chave"]):
            return f
        a = p.get("achado") or {}
        marcado = prateleira.comeco(f["ref"]) if da_casa and f.get("trecho") else None
        alvo = self.raiz / "arquivos" / f"{f['id']}_{f['w']}x{f['h']}{'' if not f.get('trecho') else '_m' if marcado is None else f'_{marcado:.1f}'}{'_c' if f.get('corrido') else ''}.mp4"
        alvo.parent.mkdir(parents=True, exist_ok=True)
        bruto = alvo.with_name(f"{alvo.stem}.{os.getpid()}.bruto")
        try:
            if not alvo.is_file():
                # o bruto e o clipe pronto convivem por alguns segundos; banco que não diz o tamanho conta como 20 MB
                self._espaco((float((a.get("variante") or {}).get("mb") or 0) or 20.0) * 1.5)
                if p.get("ia"):
                    self._gerar(self.cfg, self.arm, self.projeto, p["busca"], p.get("busca_en"), bruto, razao=self._razao())
                else:
                    self._baixar(a, bruto, f["ref"] if da_casa else None)
                ini, passo = 0.0, preparo.corrida(bruto, float(f["dur"])) if f.get("corrido") else 1.0
                gasta = float(f["dur"]) * passo                # quanto da origem o clipe lê
                if f.get("trecho"):
                    ini = preparo.melhor_pedaco(bruto, gasta) if marcado is None else min(marcado, max(0.0, preparo.duracao(bruto) - gasta - 0.1))
                preparo.clipe(bruto, alvo, tipo=f["tipo"], w=int(f["w"]), h=int(f["h"]), dur=float(f["dur"]), cfg=self.cfg, ini=ini, corrido=passo > 1.0)
            f.update(luz=preparo.luz(alvo, *fonte.foco(f)[:2], self.fmt["w"] / self.fmt["h"]), parado=f["tipo"] == "video" and preparo.parado(alvo))
            f = {k: y for k, y in f.items() if y is not None and y is not False}
            self._teto_do_filme(alvo.stat().st_size)
            self._por_no_projeto(alvo, f["chave"])
        except ErroApoio:
            raise
        except (ErroRede, geracao.SemImagem) as e:
            raise ErroApoio(str(e)) from None
        except Exception as e:  # noqa: BLE001 - ffmpeg, disco: o detalhe fica no log
            log.warning("apoio %s não ficou pronto (%s: %s)", f["id"], type(e).__name__, str(e)[-300:])
            raise ErroApoio(f"o arquivo não serviu ({type(e).__name__})") from None
        finally:
            bruto.unlink(missing_ok=True)
        reg = licencas.ficha({**a, "provedor": f["provedor"], "id": f.get("ref") or f["id"], "licenca": f["licenca"]})
        p = {**p, "ficha": f}
        self._guardar(f["id"], p)
        # a ficha e o endereço ficam ao lado do arquivo: se ele sair na limpeza e o filme voltar a precisar dele, baixa de novo
        self.arm.gravar_json(self._registro(f), {**reg, "arquivo": f["chave"], "url_arquivo": (a.get("variante") or {}).get("url"),
                                                 **({"declaracao_url": a["declaracao_url"]} if a.get("declaracao_url") else {}),
                                                 "busca": p.get("busca") or f.get("busca"), "projeto": self.projeto,
                                                 **{k: p[k] for k in ("ficha", "achado", "frase", "ia", "busca_en") if k in p}})
        if da_casa:
            prateleira.usou(self.cfg, f["ref"], self.projeto)
        limpar_cache(self.raiz)
        return f

    def _baixar(self, a: dict, bruto: pathlib.Path, ref: str | None) -> None:
        """Da prateleira, o arquivo só entra se for byte a byte o que foi olhado; o que não veio ou mudou descansa, e o próximo filme pega
        outro do mesmo conceito. Banco que pediu para esperar não é defeito do item."""
        try:
            resta = self.prazo - time.monotonic() if self.prazo else 60.0
            if resta < 3:
                raise ErroApoio("o tempo de baixar as imagens deste filme acabou")
            self.rede.baixar(a["variante"]["url"], bruto, teto_mb=ARQUIVO_MAX_MB, tempo_s=min(60.0, resta))
            if ref:
                with open(bruto, "rb") as g:
                    veio = hashlib.file_digest(g, "sha256").hexdigest()
                if veio != a.get("sha256"):
                    raise ErroRede("a imagem da prateleira mudou na origem (o sha256 não confere)")
        except ErroRede as e:
            if ref and not isinstance(e, Recuo):
                mudou = "sha256" in str(e) or "respondeu 4" in str(e)
                prateleira.descansar(self.cfg, ref, mudou=mudou)
                if not mudou:                                # 23/12: o site não respondeu; os outros vídeos do filme não esperam o mesmo tempo, um por um
                    self.rede.recuar(urllib.parse.urlsplit(a["variante"]["url"]).hostname)
            raise

    def _razao(self) -> str:
        from motor.etapas.montagem import formatos as FMT
        return FMT.razao(self.fmt["w"], self.fmt["h"])


def limpar_cache(raiz: pathlib.Path, teto_mb: float | None = None) -> int:
    """Tira os arquivos mais antigos até o cache caber no teto. O que entrou em filme é uma ligação física: não ocupa nada a mais aqui e
    não conta. As fichas (1 KB, o registro do que o editor escolheu) só saem depois de FICHA_VALE_S."""
    teto = (num("EDITOR_APOIO_CACHE_MB", 300) if teto_mb is None else teto_mb) * (1 << 20)
    agora, arqs, saiu = time.time(), [], 0
    with _TRAVA_CACHE:
        for a in pathlib.Path(raiz).rglob("*"):
            try:
                st = a.lstat()
                if not a.is_file() or a.is_symlink():
                    continue
                if a.parent.name == "fichas":
                    if agora - st.st_mtime > FICHA_VALE_S:
                        a.unlink(missing_ok=True)
                    continue
            except OSError:
                continue
            arqs.append((st.st_mtime, st.st_size if st.st_nlink == 1 else 0, a))
        total = sum(x[1] for x in arqs)
        for quando, tam, a in sorted(arqs, key=lambda x: x[0]):
            if total <= teto:
                break
            if not tam or agora - quando < 120:               # ligado a um filme, ou alguém ainda está escrevendo nele
                continue
            a.unlink(missing_ok=True)
            total -= tam
            saiu += 1
    return saiu


def ocupado(raiz: pathlib.Path) -> int:
    """Bytes que a limpeza do cache pode devolver ao disco."""
    n = 0
    for a in pathlib.Path(raiz).rglob("*"):
        try:
            st = a.lstat()
            if a.is_file() and not a.is_symlink() and a.parent.name != "fichas" and st.st_nlink == 1:
                n += st.st_size
        except OSError:
            continue
    return n
