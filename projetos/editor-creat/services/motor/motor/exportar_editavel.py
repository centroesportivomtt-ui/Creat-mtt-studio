"""EXPORTAÇÃO EDITÁVEL (16/12, onda 6): a montagem do EDL vira projeto aberto para o editor humano mexer, na pasta
"7 - Projeto editável" do Dropbox (regra oficial de organização do dono).

O que sai (sem acento no nome, porque o envio ao Dropbox descarta arquivo com acento em silêncio):
- `<nome>.fcpxml`: FCPXML 1.10 (DaVinci Resolve e Final Cut Pro). Linha do tempo com um vão (gap) do tamanho do filme na
  história principal e tudo ligado a ele em faixas: planos (vídeo, faixa 1 e acima), falas (voz, faixas negativas), trilha e
  efeitos sonoros. Velocidade (vel) vira timeMap; ganho vira adjust-volume. Grafismo do kit (motion), transição (fx) e bloco
  da direção viram MARCADORES com o texto, para o editor recriar o grafismo onde ele estava;
- `<nome> - premiere.xml`: XML do Final Cut 7 (xmeml 5), o formato que o Premiere importa (o Premiere não lê FCPXML);
- `<nome> - legenda.srt`: as palavras confirmadas da legenda, em frases;
- `LEIA - projeto editavel.txt`: como abrir e religar a mídia (as gravações originais, pelos mesmos nomes de arquivo).

O que não sai: o grafismo desenhado (é do kit, vira marcador), a cor e a estabilização do render (o editor refaz no app), a
limpeza de voz. O filme final continua sendo o do motor; isto é o ponto de partida editável.

Validação: `validar_fcpxml` relê com o parser (xml.etree) e confere versão, referências, tempos múltiplos do quadro, faixas sem
sobreposição e tudo dentro da duração. Formato conferido contra o que o auto-editor 31.12 exporta (só como referência).
EDL antigo (sem fx, blocos, legendas ou trilha) exporta igual: cada parte que falta só some do projeto.

16/12 (onda 8): PACOTE com caminhos relativos. `raiz_midia` sem barra na frente (padrão do pacote: "Midia") faz o FCPXML e o
XML do Premiere apontarem para `Midia/<arquivo>` (efeitos em `Midia/sfx/`), relativo à pasta onde o projeto está: a pasta
baixada abre em qualquer máquina sem depender de `/Midia` existir. `midias(edl)` devolve a lista dessa mídia com o mesmo nome
e a mesma pasta do XML (é o que a rota GET /v1/projetos/{p}/versoes/{v}/editavel entrega). O FCPXML sai em 1.10 (padrão) ou
1.9 (Resolve mais antigo); `validar_fcpxml` confere também os caminhos (relativos, sem `..`, todos na lista do pacote), a
ordem dos filhos que o DTD da Apple exige e o trecho de cada clipe dentro da mídia. Nota de marcador nunca leva caminho do
servidor (só o nome do arquivo). `raiz_midia` absoluta ("/Midia") continua saindo como antes.

uso: python -m motor.exportar_editavel <projeto> <versao> [--raiz-midia /Volumes/Midia] [--pacote] [--fcpxml 1.9]
"""
from __future__ import annotations

import itertools
import json
import pathlib
import re
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
from fractions import Fraction
from urllib.parse import quote, unquote

PASTA_DROPBOX = "7 - Projeto editável"
VERSAO_FCPXML = "1.10"
VERSOES_FCPXML = ("1.9", "1.10")     # 16/12 (onda 8): as duas que o Resolve e o Final Cut leem e que têm <media-rep>
PASTA_MIDIA = "Midia"                # 16/12 (onda 8): pasta da mídia DENTRO do pacote (caminho relativo ao projeto)
TICKS_PPRO = 254016000000            # ticks por segundo do Premiere (pproTicksIn/Out)
SFX_PADRAO_S = 1.0
TEMPO_RE = re.compile(r"^-?\d+(/\d+)?s$")


# ------------------------------------------------------------------ tempo
def taxa(fps) -> Fraction:
    """Quadros por segundo como fração exata (29,97 = 30000/1001)."""
    f = float(fps or 30)
    for alvo, fr in ((23.976, Fraction(24000, 1001)), (29.97, Fraction(30000, 1001)), (59.94, Fraction(60000, 1001))):
        if abs(f - alvo) < 0.01:
            return fr
    return Fraction(f).limit_denominator(1001)


class Relogio:
    def __init__(self, fps):
        self.fps = taxa(fps)
        self.quadro = 1 / self.fps

    def q(self, t: float) -> int:
        """Segundos -> quadro inteiro mais próximo."""
        return round(Fraction(float(t)) * self.fps)

    def s(self, quadros: int) -> str:
        """Quadros -> tempo FCPXML ('67/30s', '2s')."""
        v = Fraction(int(quadros)) * self.quadro
        return f"{v.numerator}s" if v.denominator == 1 else f"{v.numerator}/{v.denominator}s"


def segundos(txt: str) -> Fraction:
    """'67/30s' -> Fraction(67, 30)."""
    t = str(txt).rstrip("s")
    if "/" in t:
        a, b = t.split("/")
        return Fraction(int(a), int(b))
    return Fraction(t)


def sem_acento(s: str) -> str:
    t = unicodedata.normalize("NFKD", str(s))
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^\w .@()-]+", "", t).strip() or "projeto"


# ------------------------------------------------------------------ leitura do EDL
def _faixas(intervalos: list[tuple[int, int]]) -> list[int]:
    """Faixa (0, 1, 2...) de cada intervalo [a, b) sem sobreposição na mesma faixa (encaixe guloso, na ordem de entrada)."""
    fim: list[int] = []
    out = []
    for a, b in intervalos:
        for i, f in enumerate(fim):
            if f <= a:
                fim[i] = b
                out.append(i)
                break
        else:
            fim.append(b)
            out.append(len(fim) - 1)
    return out


_RE_CAMINHO = re.compile(r"^(?:(?:/[\w.@~+-]+){2,}/?|[A-Za-z]:\\\S+|"
                         r"(?:entrada|derivados|saidas|biblioteca|marcas|projetos|acervo_gerado|fila_geracao|cache|tmp)/\S+)$")


def _sem_caminho(v):
    """16/12 (onda 8): o que vai para a nota do marcador nunca leva caminho do servidor nem chave do armazenamento: fica só o
    nome do arquivo (o editor humano precisa saber QUAL arte era, não onde ela mora no servidor)."""
    if isinstance(v, dict):
        return {k: _sem_caminho(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_sem_caminho(x) for x in v]
    if isinstance(v, str) and _RE_CAMINHO.match(v.strip()):
        return pathlib.PurePosixPath(v.strip().replace("\\", "/")).name
    return v


def _texto_motion(m: dict) -> str:
    pr = m.get("props") or {}
    partes = []
    for k in ("linhas", "texto", "titulo", "nome", "funcao", "cta", "apoio", "arroba", "frase"):
        v = pr.get(k)
        if isinstance(v, list):
            partes.append(" ".join(map(str, v)))
        elif isinstance(v, (str, int, float)) and str(v).strip():
            partes.append(str(v))
    return " / ".join(partes)[:160]


def clipes(edl: dict) -> dict:
    """Função pura: tudo que vai para a linha do tempo, em segundos do filme. {planos, voz, trilha, sfx, marcadores, capitulos}."""
    fontes = edl.get("fontes") or {}
    dur = float(edl.get("duracao") or 0)
    planos = []
    for p in edl.get("planos") or []:
        t0, t1 = float(p["t0"]), float(p["t1"])
        if t1 <= t0:
            continue
        off = float((fontes.get(p["fonte"]) or {}).get("offset") or 0)
        planos.append({"id": p.get("id"), "fonte": p["fonte"], "t0": t0, "t1": t1, "s0": max(0.0, float(p.get("s0", 0)) - off),
                       "vel": float(p.get("vel") or 1.0), "nome": p.get("id")})
    voz = []
    for v in edl.get("voz") or []:
        t0, t1 = float(v["t0"]), float(v["t1"])
        if t1 <= t0:
            continue
        off = float((fontes.get(v["fonte"]) or {}).get("offset") or 0)
        vel = float(v.get("vel") or 1.0)
        voz.append({"id": v.get("id"), "fonte": v["fonte"], "t0": t0, "t1": t1, "s0": max(0.0, float(v["s0"]) - off), "vel": vel,
                    "ganho_db": float(v.get("ganho_db") or 0), "nome": (v.get("texto") or v.get("id") or "fala")[:60]})
    trilha = []
    tr = edl.get("trilha") or {}
    g = float(tr.get("ganho_db", -14) if tr.get("ganho_db") is not None else -14)
    if tr.get("faixas"):
        fx = sorted(tr["faixas"], key=lambda f: float(f.get("entra_em", 0)))
        for i, f in enumerate(fx):
            ini = float(f.get("entra_em", 0))
            fim = (float(fx[i + 1].get("entra_em", dur)) + float(fx[i + 1].get("xf", 0) or 0)) if i + 1 < len(fx) else dur
            if fim > ini:
                trilha.append({"chave": f["chave"], "t0": ini, "t1": min(fim, dur) if dur else fim, "s0": float(f.get("s_de", 0)),
                               "vel": float(f.get("razao") or 1.0), "ganho_db": g, "nome": f.get("id") or pathlib.PurePosixPath(f["chave"]).stem})
    elif tr.get("chave") and tr.get("emendas"):
        for e in tr["emendas"]:
            t, de, ate = float(e[0]), float(e[1]), float(e[2])
            if ate > de:
                trilha.append({"chave": tr["chave"], "t0": t, "t1": t + (ate - de), "s0": de, "vel": 1.0, "ganho_db": g,
                               "nome": pathlib.PurePosixPath(tr["chave"]).stem})
    elif tr.get("chave") and dur > 0:
        trilha.append({"chave": tr["chave"], "t0": 0.0, "t1": dur, "s0": 0.0, "vel": 1.0, "ganho_db": g,
                       "nome": pathlib.PurePosixPath(tr["chave"]).stem})
    sfx = [{"som": str(s["som"]), "t": float(s["t"]), "ganho_db": float(s.get("g", -8) if s.get("g") is not None else -8),
            "ancora": s.get("ancora") or "inicio"} for s in edl.get("sfx") or [] if s.get("som") and s.get("t") is not None]
    marc = []
    for m in edl.get("motion") or []:
        modelo = str(m.get("modelo") or "")
        if modelo.startswith("legenda"):
            continue
        txt = _texto_motion(m)
        marc.append({"t": float(m.get("de", 0)), "ate": float(m.get("ate", m.get("de", 0))),
                     "valor": f"GRAFISMO {modelo or m.get('id')}" + (f": {txt}" if txt else "") + (" (atrás da pessoa)" if m.get("atras") else ""),
                     "nota": json.dumps({"id": m.get("id"), "modelo": modelo, "de": m.get("de"), "ate": m.get("ate"),
                                         "props": _sem_caminho(m.get("props"))}, ensure_ascii=False)[:900]})
    for x in edl.get("fx") or []:
        if x.get("t") is None:
            continue
        marc.append({"t": float(x["t"]), "ate": float(x["t"]) + float(x.get("dur") or 0),
                     "valor": f"TRANSIÇÃO {x.get('tipo')}" + (f" {x['nome']}" if x.get("nome") else ""),
                     "nota": json.dumps(_sem_caminho(x), ensure_ascii=False)[:400]})
    for p in edl.get("planos") or []:
        if abs(float(p.get("vel") or 1.0) - 1.0) > 1e-3:
            marc.append({"t": float(p["t0"]), "ate": float(p["t0"]), "valor": f"VELOCIDADE {p.get('id')}: {float(p['vel']):.2f}x",
                         "nota": "plano com velocidade alterada (timeMap no FCPXML, Time Remap no Premiere)"})
    caps = [{"t": float(b["t0"]), "valor": f"Bloco {b.get('id')}: {b.get('funcao') or ''}".strip()} for b in edl.get("blocos") or []
            if b.get("t0") is not None]
    return {"planos": planos, "voz": voz, "trilha": trilha, "sfx": sfx, "marcadores": sorted(marc, key=lambda m: m["t"]),
            "capitulos": caps, "duracao": dur}


# ------------------------------------------------------------------ FCPXML 1.10
def relativa(raiz) -> bool:
    """16/12 (onda 8): a raiz da mídia é relativa ao pacote (sem barra na frente e sem esquema)? "Midia" sim; "/Midia" não."""
    r = str(raiz or "/Midia").strip()
    return not r.startswith("/") and "://" not in r and not re.match(r"^[A-Za-z]:", r)


def _url(raiz: str, nome: str) -> str:
    if relativa(raiz):                      # pacote: caminho relativo à pasta do projeto (sem file://, sem barra na frente)
        return quote(f"{str(raiz).strip().strip('/')}/{nome}")
    raiz = "/" + str(raiz or "/Midia").strip("/")
    return "file://" + quote(f"{raiz}/{nome}")


def nomes_fontes(edl: dict) -> dict[str, str]:
    """Nome de arquivo de cada fonte no projeto. 16/12 (onda 8): duas fontes de chaves diferentes com o MESMO nome de arquivo
    (trechos em pastas diferentes) ganham o id da fonte na frente; antes as duas apontavam para um arquivo só."""
    fontes = edl.get("fontes") or {}
    chave = {fid: str((f or {}).get("chave") or fid) for fid, f in fontes.items()}
    base = {fid: pathlib.PurePosixPath(ch).name for fid, ch in chave.items()}
    out = {}
    for fid, nome in base.items():
        repetido = len({chave[o] for o, n in base.items() if n == nome}) > 1
        out[fid] = f"{sem_acento(fid)}_{nome}" if repetido else nome
    return out


def _nome_fonte(edl: dict, fid: str) -> str:
    return nomes_fontes(edl).get(fid) or pathlib.PurePosixPath(str(fid)).name


def chave_da_fonte(edl: dict, fid: str) -> tuple[str, str]:
    """16/12 (fecho da onda 8, achado do revisor): a identidade do ARQUIVO de uma fonte. Duas fontes do EDL com a mesma chave
    (o mesmo arquivo, ids diferentes) são uma mídia só: um asset no FCPXML, um <file> no XML do Premiere, uma linha na lista e
    uma entrada no zip. Fonte sem chave fica pelo id."""
    ch = str(((edl.get("fontes") or {}).get(fid) or {}).get("chave") or "")
    return ("chave", ch) if ch else ("id", str(fid))


def midias(edl: dict, *, pasta: str = PASTA_MIDIA) -> list[dict]:
    """16/12 (onda 8): a mídia que o projeto editável referencia, com o MESMO nome e a mesma pasta que o XML escreve.
    [{tipo: gravacao | trecho | trilha | efeito, nome, no_pacote, chave (do armazenamento; None no efeito), fonte | som}].
    `trecho` = pedaço já cortado pelo editor (derivados/), não a gravação do celular. Função pura."""
    c = clipes(edl)
    fontes = edl.get("fontes") or {}
    pasta = str(pasta).strip().strip("/")
    out: list[dict] = []
    vistos: set = set()
    for x in c["planos"] + c["voz"]:
        fid = x["fonte"]
        if ("f", chave_da_fonte(edl, fid)) in vistos:       # mesma chave = mesmo arquivo, ainda que com outro id
            continue
        vistos.add(("f", chave_da_fonte(edl, fid)))
        ch = str((fontes.get(fid) or {}).get("chave") or "")
        nome = _nome_fonte(edl, fid)
        out.append({"tipo": "trecho" if ch.startswith("derivados/") else "gravacao", "fonte": fid, "nome": nome,
                    "no_pacote": f"{pasta}/{nome}", "chave": ch or None,
                    # 22/12: imagem de banco (apoio de fora): a licença vale dentro do filme; o arquivo solto não vai no pacote
                    **({"de_banco": (fontes.get(fid) or {}).get("licenca") or {}} if (fontes.get(fid) or {}).get("origem") == "apoio" else {})})
    for t in c["trilha"]:
        if ("t", t["chave"]) in vistos:
            continue
        vistos.add(("t", t["chave"]))
        nome = pathlib.PurePosixPath(t["chave"]).name
        out.append({"tipo": "trilha", "nome": nome, "no_pacote": f"{pasta}/{nome}", "chave": str(t["chave"])})
    for s in c["sfx"]:
        if ("s", s["som"]) in vistos:
            continue
        vistos.add(("s", s["som"]))
        out.append({"tipo": "efeito", "som": s["som"], "nome": f"{s['som']}.wav", "no_pacote": f"{pasta}/sfx/{s['som']}.wav", "chave": None})
    return out


def _vol(el, db: float) -> None:
    if abs(db) > 1e-6:
        ET.SubElement(el, "adjust-volume", amount=f"{db:+.1f}dB".replace("+", ""))


def _timemap(el, r: Relogio, fim_q: int, vel: float) -> None:
    """Velocidade constante: o tempo do clipe t vira o tempo da mídia t*vel (de 0 ao fim)."""
    tm = ET.SubElement(el, "timeMap")
    ET.SubElement(tm, "timept", time="0s", value="0s", interp="smooth2")
    ET.SubElement(tm, "timept", time=r.s(fim_q), value=r.s(round(fim_q * vel)), interp="smooth2")


def _dur_sfx(duracao_de, som: str) -> float:
    """Duração do efeito (medida, quando dá; senão SFX_PADRAO_S)."""
    try:
        d = duracao_de("sfx", som) if duracao_de else None
    except Exception:  # noqa: BLE001
        d = None
    return float(d) if d else SFX_PADRAO_S


def gerar_fcpxml(edl: dict, *, nome: str, raiz_midia: str = "/Midia", duracao_de=None, versao: str = VERSAO_FCPXML) -> tuple[str, list[str]]:
    """(texto do .fcpxml, avisos). duracao_de(tipo, chave) -> segundos ou None (tamanho real da mídia).
    16/12 (onda 8): `versao` = "1.10" (padrão) ou "1.9" (a estrutura usada é a mesma nas duas; conferida nos dois DTDs)."""
    if versao not in VERSOES_FCPXML:
        raise ValueError(f"FCPXML {versao!r} não é exportado (há: {', '.join(VERSOES_FCPXML)})")
    avisos: list[str] = []
    fmt = edl.get("formato") or {}
    W, H = int(fmt.get("w", 1080)), int(fmt.get("h", 1920))
    r = Relogio(fmt.get("fps", 30))
    c = clipes(edl)
    dur_q = max(1, r.q(c["duracao"]))
    raiz = ET.Element("fcpxml", version=versao)
    res = ET.SubElement(raiz, "resources")
    fd = r.s(1)
    ET.SubElement(res, "format", id="r1", name=f"FFVideoFormat{W}x{H}p{round(float(r.fps))}", frameDuration=fd, width=str(W), height=str(H),
                  colorSpace="1-1-1 (Rec. 709)")
    ids = {"n": 1}
    assets: dict = {}

    def asset(tipo: str, chave, nome_arq: str, uso_fim_s: float, medir=None) -> str:
        """`chave` identifica o arquivo (um asset por arquivo); `medir` é o que vai para duracao_de (o id da fonte, no vídeo)."""
        k = (tipo, chave)
        if k in assets:
            a = assets[k]
            a["fim"] = max(a["fim"], uso_fim_s)
            return a["id"]
        ids["n"] += 1
        aid = f"r{ids['n']}"
        real = None
        try:
            real = duracao_de(tipo, chave if medir is None else medir) if duracao_de else None
        except Exception:  # noqa: BLE001 - sem medir, vale o uso
            real = None
        assets[k] = {"id": aid, "tipo": tipo, "nome": nome_arq, "fim": uso_fim_s, "real": real}
        return aid

    for p in c["planos"]:
        p["ref"] = asset("video", chave_da_fonte(edl, p["fonte"]), _nome_fonte(edl, p["fonte"]), p["s0"] + (p["t1"] - p["t0"]) * p["vel"], p["fonte"])
    for v in c["voz"]:
        v["ref"] = asset("video", chave_da_fonte(edl, v["fonte"]), _nome_fonte(edl, v["fonte"]), v["s0"] + (v["t1"] - v["t0"]) * v["vel"], v["fonte"])
    for t in c["trilha"]:
        t["ref"] = asset("audio", t["chave"], pathlib.PurePosixPath(t["chave"]).name, t["s0"] + (t["t1"] - t["t0"]) * t["vel"])
    for s in c["sfx"]:
        nome_sfx = f"{s['som']}.wav"
        s["dur"] = _dur_sfx(duracao_de, s["som"])
        s["ref"] = asset("sfx", s["som"], nome_sfx, s["dur"])
    for (tipo, chave), a in assets.items():
        fim = max(float(a["real"] or 0), a["fim"])
        el = ET.SubElement(res, "asset", id=a["id"], name=pathlib.PurePosixPath(a["nome"]).stem, start="0s", duration=r.s(max(1, r.q(fim) + 1)),
                           hasAudio="1", audioSources="1", audioChannels="2", audioRate="48000")
        if tipo == "video":
            el.set("hasVideo", "1")
            el.set("format", "r1")
        ET.SubElement(el, "media-rep", kind="original-media", src=_url(raiz_midia + ("/sfx" if tipo == "sfx" else ""), a["nome"]))
        if a["real"] is None and tipo != "sfx":
            avisos.append(f"duração de {a['nome']} não medida: o asset cobre só o trecho usado")
    lib = ET.SubElement(raiz, "library")
    ev = ET.SubElement(lib, "event", name=nome)          # 16/12 (fechamento): o nome do filme, sem a marca da casa (peça de cliente)
    proj = ET.SubElement(ev, "project", name=nome)
    seq = ET.SubElement(proj, "sequence", format="r1", duration=r.s(dur_q), tcStart="0s", tcFormat="NDF", audioLayout="stereo", audioRate="48k")
    spine = ET.SubElement(seq, "spine")
    gap = ET.SubElement(spine, "gap", name="Gap", offset="0s", start="0s", duration=r.s(dur_q))

    def ligados(itens, base_lane: int, sinal: int, tipo: str) -> int:
        ints = []
        for it in itens:
            a = r.q(it["t0"])
            b = min(dur_q, r.q(it["t1"]))
            ints.append((a, b))
        lanes = _faixas(ints)
        for it, (a, b), ln in zip(itens, ints, lanes):
            if b <= a:
                continue
            vel = float(it.get("vel") or 1.0)
            ok_vel = abs(vel - 1.0) > 1e-3
            s0q = r.q(it["s0"])
            start_q = round(s0q / vel) if ok_vel else s0q
            el = ET.SubElement(gap, "asset-clip", ref=it["ref"], lane=str(sinal * (base_lane + ln)), offset=r.s(a), start=r.s(start_q),
                               duration=r.s(b - a), name=str(it.get("nome") or "")[:60], tcFormat="NDF")
            if tipo == "video":
                el.set("srcEnable", "video")
            else:
                el.set("srcEnable", "audio")
                el.set("audioRole", {"voz": "dialogue", "trilha": "music", "sfx": "effects"}[tipo])
            if ok_vel:
                _timemap(el, r, start_q + (b - a) + 1, vel)
            _vol(el, float(it.get("ganho_db") or 0))
        return (max(lanes) + 1) if lanes else 0

    ligados(c["planos"], 1, 1, "video")
    nv = ligados(c["voz"], 1, -1, "voz")
    nt = ligados(c["trilha"], 1 + nv, -1, "trilha")
    sfx_itens = []
    for s in c["sfx"]:
        t0 = s["t"] - s["dur"] if s["ancora"] == "fim" else s["t"]
        t0 = max(0.0, t0)
        sfx_itens.append({**s, "t0": t0, "t1": min(c["duracao"], t0 + s["dur"]), "s0": 0.0, "nome": s["som"]})
    ligados([s for s in sfx_itens if s["t1"] > s["t0"]], 1 + nv + nt, -1, "sfx")
    for m in c["marcadores"]:
        q = min(max(0, r.q(m["t"])), dur_q - 1)
        ET.SubElement(gap, "marker", start=r.s(q), duration=fd, value=m["valor"][:200], note=m["nota"])
    for k in c["capitulos"]:
        q = min(max(0, r.q(k["t"])), dur_q - 1)
        ET.SubElement(gap, "chapter-marker", start=r.s(q), duration=fd, value=k["valor"][:120], posterOffset="0s")
    ET.indent(raiz, space=" ")
    txt = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<!DOCTYPE fcpxml>\n" + ET.tostring(raiz, encoding="unicode") + "\n"
    return txt, avisos


def problema_caminho(src: str | None) -> str | None:
    """16/12 (onda 8): o que impede um caminho de mídia de ser relativo ao pacote (None = está certo)."""
    s = str(src or "")
    if not s:
        return "vazio"
    if "://" in s or s.startswith("file:"):
        return "tem esquema (file://): é caminho absoluto de uma máquina"
    if s.startswith("/") or re.match(r"^[A-Za-z]:", s):
        return "começa na raiz do disco"
    if "\\" in s:
        return "usa barra invertida"
    if any(seg in ("..", ".") for seg in unquote(s).split("/")):
        return "sai da pasta do pacote (..)"
    return None


def validar_fcpxml(xml, *, relativo: bool | None = None, arquivos=None) -> list[str]:
    """Problemas do FCPXML (lista vazia = ok). Aceita texto ou caminho.
    16/12 (onda 8): versão 1.9 ou 1.10; todo asset com <media-rep src>; `relativo=True` exige caminho relativo ao pacote (sem
    file://, sem raiz, sem ..), `relativo=False` exige file://; `arquivos` (nomes `Midia/...`) exige cada mídia na lista do
    pacote; a ordem dos filhos que o DTD cobra (timeMap antes do volume; clipes antes dos marcadores) e o trecho de cada clipe
    dentro da duração da mídia."""
    probs: list[str] = []
    try:
        txt = pathlib.Path(xml).read_text(encoding="utf-8") if isinstance(xml, pathlib.Path) or (isinstance(xml, str) and not xml.lstrip().startswith("<")) else xml
        raiz = ET.fromstring(txt.encode("utf-8"))
    except Exception as e:  # noqa: BLE001
        return [f"XML não lê: {e}"]
    if raiz.tag != "fcpxml":
        return ["raiz não é fcpxml"]
    if raiz.get("version") not in VERSOES_FCPXML:
        probs.append(f"versão {raiz.get('version')} (esperada {' ou '.join(VERSOES_FCPXML)})")
    res = raiz.find("resources")
    if res is None:
        return probs + ["sem resources"]
    ids = [e.get("id") for e in res]
    if len(ids) != len(set(ids)):
        probs.append("id repetido em resources")
    fmt = res.find("format")
    if fmt is None or not fmt.get("frameDuration"):
        return probs + ["sem format com frameDuration"]
    quadro = segundos(fmt.get("frameDuration"))
    lista = None if arquivos is None else {str(a) for a in arquivos}
    dur_asset: dict = {}
    for a in res.findall("asset"):
        rep = a.find("media-rep")
        src = rep.get("src") if rep is not None else None
        if not src:
            probs.append(f"asset {a.get('id')} sem media-rep com src")
            continue
        if relativo is True:
            ruim = problema_caminho(src)
            if ruim:
                probs.append(f"mídia {src!r} não é relativa ao pacote: {ruim}")
        elif relativo is False and not src.startswith("file://"):
            probs.append(f"mídia {src!r} sem file://")
        if lista is not None and unquote(src) not in lista:
            probs.append(f"mídia {unquote(src)!r} não está na lista do pacote")
        try:
            dur_asset[a.get("id")] = segundos(a.get("start", "0s")) + segundos(a.get("duration", "0s"))
        except (ValueError, ZeroDivisionError):
            pass
    for el in raiz.iter():
        for at in ("offset", "start", "duration", "time", "value", "frameDuration", "tcStart"):
            v = el.get(at)
            if v is None or (el.tag in ("marker", "chapter-marker") and at == "value"):
                continue
            if not TEMPO_RE.match(v):
                probs.append(f"{el.tag}.{at}={v!r} não é tempo FCPXML")
            elif el.tag not in ("timept",) and (segundos(v) / quadro).denominator != 1:
                probs.append(f"{el.tag}.{at}={v} fora da grade de quadros")
        ref = el.get("ref")
        if ref is not None and ref not in ids:
            probs.append(f"{el.tag} aponta para {ref}, que não existe")
    seq = raiz.find("./library/event/project/sequence")
    if seq is None:
        return probs + ["sem sequence"]
    if seq.get("format") not in ids:
        probs.append("sequence sem format válido")
    dur = segundos(seq.get("duration", "0s"))
    gap = seq.find("./spine/gap")
    if gap is None:
        return probs + ["sem gap na spine"]
    if segundos(gap.get("duration", "0s")) != dur:
        probs.append("o vão da história principal não tem a duração do filme")
    viu_marcador = False
    for filho in gap:                       # DTD: (anchor_item)* e só depois (marker_item)*
        if filho.tag in ("marker", "chapter-marker"):
            viu_marcador = True
        elif filho.tag == "asset-clip" and viu_marcador:
            probs.append("clipe depois de marcador dentro do vão (o DTD exige os clipes antes)")
            break
    por_lane: dict = {}
    for cl in gap.findall("asset-clip"):
        filhos = [f.tag for f in cl]
        if "timeMap" in filhos and "adjust-volume" in filhos and filhos.index("timeMap") > filhos.index("adjust-volume"):
            probs.append(f"clipe {cl.get('name')}: timeMap depois do volume (o DTD exige o tempo antes)")
        try:                                # sem timeMap o trecho lido é [start, start+duration]: tem de caber na mídia
            fim_src = segundos(cl.get("start", "0s")) + segundos(cl.get("duration", "0s"))
            if "timeMap" not in filhos and cl.get("ref") in dur_asset and fim_src > dur_asset[cl.get("ref")]:
                probs.append(f"clipe {cl.get('name')} lê além do fim da mídia ({float(fim_src):.2f} > {float(dur_asset[cl.get('ref')]):.2f} s)")
        except (ValueError, ZeroDivisionError):
            pass
        ln = int(cl.get("lane") or 0)
        if ln == 0:
            probs.append("clipe ligado sem lane")
        a = segundos(cl.get("offset"))
        b = a + segundos(cl.get("duration"))
        if b > dur:
            probs.append(f"clipe {cl.get('name')} passa do fim do filme ({float(b):.2f} > {float(dur):.2f})")
        por_lane.setdefault(ln, []).append((a, b, cl.get("name")))
    for ln, xs in por_lane.items():
        xs.sort()
        for (a1, b1, n1), (a2, _b2, n2) in itertools.pairwise(xs):
            if a2 < b1:
                probs.append(f"faixa {ln}: {n1} e {n2} se sobrepõem")
    for mk in list(gap.findall("marker")) + list(gap.findall("chapter-marker")):
        if segundos(mk.get("start")) >= dur:
            probs.append(f"marcador {mk.get('value')!r} depois do fim")
    return probs


# ------------------------------------------------------------------ xmeml (Premiere)
def _rate(el, r: Relogio) -> None:
    rt = ET.SubElement(el, "rate")
    ET.SubElement(rt, "timebase").text = str(round(float(r.fps)))
    ET.SubElement(rt, "ntsc").text = "TRUE" if r.fps.denominator == 1001 else "FALSE"


def gerar_xmeml(edl: dict, *, nome: str, raiz_midia: str = "/Midia", duracao_de=None) -> str:
    """XML do Final Cut 7 (xmeml 5) para o Premiere: as mesmas faixas, marcadores na sequência."""
    fmt = edl.get("formato") or {}
    W, H = int(fmt.get("w", 1080)), int(fmt.get("h", 1920))
    r = Relogio(fmt.get("fps", 30))
    c = clipes(edl)
    dur_q = max(1, r.q(c["duracao"]))
    raiz = ET.Element("xmeml", version="5")
    seq = ET.SubElement(raiz, "sequence", explodedTracks="true")
    ET.SubElement(seq, "name").text = nome
    ET.SubElement(seq, "duration").text = str(dur_q)
    _rate(seq, r)
    media = ET.SubElement(seq, "media")
    video = ET.SubElement(media, "video")
    vf = ET.SubElement(ET.SubElement(video, "format"), "samplecharacteristics")
    ET.SubElement(vf, "width").text = str(W)
    ET.SubElement(vf, "height").text = str(H)
    ET.SubElement(vf, "pixelaspectratio").text = "square"
    _rate(vf, r)
    audio = ET.SubElement(media, "audio")
    ET.SubElement(audio, "numOutputChannels").text = "2"
    arquivos: dict = {}
    n = {"clip": 0, "file": 0}
    fps = float(r.fps)

    descricao: dict = {}

    def arquivo(el, chave, nome_arq: str, tem_video: bool, sub: str = "") -> None:
        """Só a referência (<file id>). A descrição completa entra depois, no PRIMEIRO <file> daquele id na ordem do documento
        (`_descrever_na_primeira`): o Premiere lê o XML de cima para baixo e recusa a referência que vem antes da descrição."""
        if chave not in arquivos:
            n["file"] += 1
            arquivos[chave] = f"file-{n['file']}"
            descricao[arquivos[chave]] = (nome_arq, tem_video, sub)
        ET.SubElement(el, "file", id=arquivos[chave])

    def descrever(f, nome_arq: str, tem_video: bool, sub: str) -> None:
        ET.SubElement(f, "name").text = nome_arq
        # 16/12 (onda 8): no pacote o caminho é relativo à pasta do projeto (o Premiere religa pela pasta Midia ao lado)
        ET.SubElement(f, "pathurl").text = (quote(str(raiz_midia).strip().strip("/") + sub + "/" + nome_arq) if relativa(raiz_midia)
                                            else "file://localhost" + quote("/" + str(raiz_midia).strip("/") + sub + "/" + nome_arq))
        _rate(f, r)
        m = ET.SubElement(f, "media")
        if tem_video:
            sc = ET.SubElement(ET.SubElement(m, "video"), "samplecharacteristics")
            ET.SubElement(sc, "width").text = str(W)
            ET.SubElement(sc, "height").text = str(H)
        ET.SubElement(ET.SubElement(m, "audio"), "channelcount").text = "2"

    def faixa(pai, itens, tipo: str) -> None:
        ints = [(r.q(i["t0"]), min(dur_q, r.q(i["t1"]))) for i in itens]
        lanes = _faixas(ints)
        trilhas = [ET.SubElement(pai, "track") for _ in range((max(lanes) + 1) if lanes else 0)]
        for it, (a, b), ln in zip(itens, ints, lanes):
            if b <= a:
                continue
            n["clip"] += 1
            ci = ET.SubElement(trilhas[ln], "clipitem", id=f"clipitem-{n['clip']}")
            ET.SubElement(ci, "name").text = str(it.get("nome") or "")[:60]
            ET.SubElement(ci, "enabled").text = "TRUE"
            _rate(ci, r)
            vel = float(it.get("vel") or 1.0)
            ini = r.q(it["s0"])
            fim = ini + round((b - a) * vel)
            for k, v in (("start", a), ("end", b), ("in", ini), ("out", fim)):
                ET.SubElement(ci, k).text = str(v)
            ET.SubElement(ci, "pproTicksIn").text = str(round(ini * TICKS_PPRO / fps))
            ET.SubElement(ci, "pproTicksOut").text = str(round(fim * TICKS_PPRO / fps))
            if tipo in ("video", "voz"):
                arquivo(ci, ("f",) + chave_da_fonte(edl, it["fonte"]), _nome_fonte(edl, it["fonte"]), True)
            elif tipo == "trilha":
                arquivo(ci, "t:" + it["chave"], pathlib.PurePosixPath(it["chave"]).name, False)
            else:
                arquivo(ci, "s:" + it["som"], f"{it['som']}.wav", False, "/sfx")
            if abs(vel - 1.0) > 1e-3:
                fl = ET.SubElement(ET.SubElement(ci, "filter"), "effect")
                for k, v in (("name", "Time Remap"), ("effectid", "timeremap"), ("effectcategory", "motion"), ("effecttype", "motion"),
                             ("mediatype", "video" if tipo == "video" else "audio")):
                    ET.SubElement(fl, k).text = v
                pr = ET.SubElement(fl, "parameter")
                ET.SubElement(pr, "parameterid").text = "speed"
                ET.SubElement(pr, "name").text = "speed"
                ET.SubElement(pr, "value").text = f"{vel * 100:.1f}"
            db = float(it.get("ganho_db") or 0)
            if tipo != "video" and abs(db) > 1e-6:
                fl = ET.SubElement(ET.SubElement(ci, "filter"), "effect")
                for k, v in (("name", "Audio Levels"), ("effectid", "audiolevels"), ("effectcategory", "audiolevels"),
                             ("effecttype", "audiolevels"), ("mediatype", "audio")):
                    ET.SubElement(fl, k).text = v
                pr = ET.SubElement(fl, "parameter")
                ET.SubElement(pr, "parameterid").text = "level"
                ET.SubElement(pr, "name").text = "Level"
                ET.SubElement(pr, "value").text = f"{10 ** (db / 20):.5f}"

    faixa(video, c["planos"], "video")
    faixa(audio, c["voz"], "voz")
    faixa(audio, c["trilha"], "trilha")
    sfx_itens = []
    for s in c["sfx"]:
        d = _dur_sfx(duracao_de, s["som"])
        t0 = max(0.0, s["t"] - d if s["ancora"] == "fim" else s["t"])
        sfx_itens.append({**s, "t0": t0, "t1": min(c["duracao"], t0 + d), "s0": 0.0, "nome": s["som"]})
    faixa(audio, [s for s in sfx_itens if s["t1"] > s["t0"]], "sfx")
    # 16/12 (fecho da onda 8, achado do revisor: 7 dos 9 EDLs reais do Super Kal davam 409 em toda rota de download). Os clipes
    # nascem na ordem do TEMPO, mas o XML é escrito faixa por faixa: o arquivo descrito num clipe da faixa 2 (às 3 s) era
    # referenciado antes, por um clipe da faixa 1 (às 10 s). A descrição vai agora para o primeiro <file> na ordem do documento.
    descritos: set = set()
    for f in list(raiz.iter("file")):
        fid = f.get("id")
        if fid in descritos or fid not in descricao:
            continue
        descritos.add(fid)
        descrever(f, *descricao[fid])
    for m in c["marcadores"]:
        mk = ET.SubElement(seq, "marker")
        ET.SubElement(mk, "comment").text = m["nota"][:400]
        ET.SubElement(mk, "name").text = m["valor"][:200]
        ET.SubElement(mk, "in").text = str(min(max(0, r.q(m["t"])), dur_q - 1))
        ET.SubElement(mk, "out").text = "-1"
    ET.indent(raiz, space=" ")
    return "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<!DOCTYPE xmeml>\n" + ET.tostring(raiz, encoding="unicode") + "\n"


def validar_xmeml(xml, *, relativo: bool | None = None, arquivos=None) -> list[str]:
    """Problemas do XML do Premiere (lista vazia = ok). Cada <file> descrito UMA vez, na primeira aparição na ordem do documento,
    e só referenciado (id, sem filhos) depois. 16/12 (fecho da onda 8): `relativo=True` exige o pathurl relativo ao pacote,
    `relativo=False` exige file://; `arquivos` (nomes `Midia/...`) exige cada mídia na lista do pacote."""
    probs = []
    try:
        txt = pathlib.Path(xml).read_text(encoding="utf-8") if not str(xml).lstrip().startswith("<") else xml
        raiz = ET.fromstring(txt.encode("utf-8"))
    except Exception as e:  # noqa: BLE001
        return [f"XML não lê: {e}"]
    if raiz.tag != "xmeml":
        return ["raiz não é xmeml"]
    lista = None if arquivos is None else {str(a) for a in arquivos}
    definidos = set()
    for f in raiz.iter("file"):
        fid = f.get("id")
        if not fid:
            probs.append("arquivo sem id")
            continue
        pu = f.find("pathurl")
        if pu is not None:
            if fid in definidos:
                probs.append(f"arquivo {fid} descrito mais de uma vez")
            definidos.add(fid)
            src = (pu.text or "").strip()
            if relativo is True:
                ruim = problema_caminho(src)
                if ruim:
                    probs.append(f"mídia {src!r} não é relativa ao pacote: {ruim}")
            elif relativo is False and not src.startswith("file://"):
                probs.append(f"mídia {src!r} sem file://")
            if lista is not None and unquote(src) not in lista:
                probs.append(f"mídia {unquote(src)!r} não está na lista do pacote")
        elif fid not in definidos:
            probs.append(f"arquivo {fid} usado antes de ser descrito")
        elif len(f):
            probs.append(f"arquivo {fid} referenciado com descrição incompleta")
    for ci in raiz.iter("clipitem"):
        try:
            if int(ci.findtext("end")) <= int(ci.findtext("start")) or int(ci.findtext("out")) <= int(ci.findtext("in")):
                probs.append(f"{ci.get('id')} com duração zero ou negativa")
        except (TypeError, ValueError):
            probs.append(f"{ci.get('id')} sem start/end/in/out")
    return probs


# ------------------------------------------------------------------ legenda
def _srt_t(t: float) -> str:
    ms = round(max(0.0, t) * 1000)
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def gerar_srt(edl: dict, max_letras: int = 32, pausa: float = 0.6) -> str:
    pal = [p for p in (edl.get("legendas") or {}).get("palavras") or [] if isinstance(p, (list, tuple)) and len(p) >= 3]
    linhas, atual = [], []
    for p in pal:
        t0, t1, w = float(p[0]), float(p[1]), str(p[2])
        if atual and (t0 - atual[-1][1] > pausa or len(" ".join(x[2] for x in atual + [p])) > max_letras):
            linhas.append(atual)
            atual = []
        atual.append((t0, t1, w))
        if w.endswith((".", "!", "?")):
            linhas.append(atual)
            atual = []
    if atual:
        linhas.append(atual)
    out = []
    for i, ln in enumerate(linhas, 1):
        out.append(f"{i}\n{_srt_t(ln[0][0])} --> {_srt_t(ln[-1][1])}\n{' '.join(x[2] for x in ln)}\n")
    return "\n".join(out)


LEIA = """PROJETO EDITAVEL - {nome}

O que e: a montagem do filme ({versao}) aberta para mexer no app.
- {nome}.fcpxml: DaVinci Resolve (Arquivo > Importar > Linha do tempo) e Final Cut Pro (Arquivo > Importar > XML).
- {nome} - premiere.xml: Premiere Pro (Arquivo > Importar).
- {nome} - legenda.srt: a legenda em texto.

Faixas: video na faixa de cima; falas, trilha e efeitos sonoros embaixo, nesta ordem.
Grafismo, transicoes, blocos e velocidade estao como MARCADORES com o texto: o grafismo animado e do motor e nao vem junto.
Cor, estabilizacao e limpeza de voz sao do render do motor: o app recebe as gravacoes originais.

{midia}
{arquivos}
{nota_trechos}{nota_fora}"""
MIDIA_ABSOLUTA = ("Midia: os arquivos apontam para {raiz}/<nome do arquivo> (efeitos em {raiz}/sfx). Use \"religar midia\"\n"
                  "(Resolve: Relink; Premiere: Link Media) apontando para a pasta com a midia, pelos mesmos nomes:")
# 16/12 (onda 8): pacote com caminhos relativos (a pasta abre em qualquer máquina)
MIDIA_PACOTE = ("Midia: fica na pasta \"{raiz}\" AO LADO destes arquivos (efeitos em {raiz}/sfx). Os caminhos do projeto sao relativos a\n"
                "esta pasta: mantenha tudo junto e abra o projeto daqui. Se o app mostrar midia offline (Resolve: Relink; Premiere:\n"
                "Link Media), aponte para a pasta {raiz}: os nomes sao os mesmos. Arquivos:")
NOTA_TRECHOS = ("Os arquivos marcados com (trecho) sao pedacos ja cortados pelo editor, nao as gravacoes do celular: os tempos do\n"
                "projeto valem para esses pedacos. Peca esses arquivos a equipe antes de religar.\n")
NOTA_FORA = ("Os marcados com (nao vem no pacote) ficam offline no app: sao efeitos sonoros da casa, licenciados so dentro do filme.\n"
             "Ponha no lugar um efeito da sua biblioteca com o mesmo nome, ou use a faixa de efeitos ja mixada (Stems/sfx).\n")


def exportar(edl: dict, destino, *, nome: str | None = None, raiz_midia: str = "/Midia", duracao_de=None,
             versao_fcpxml: str = VERSAO_FCPXML, nomes_originais: dict | None = None, fora_do_pacote=()) -> dict:
    """Grava os quatro arquivos em `destino`. Devolve {arquivos: {fcpxml, premiere, srt, leia}, avisos, problemas, contagem,
    midias, relativo}.
    16/12 (onda 8): `raiz_midia` relativa ("Midia") = pacote com caminhos relativos, conferidos pelo validador contra a lista
    de `midias`; `versao_fcpxml` 1.9 ou 1.10; `nomes_originais` {nome no pacote: nome que o dono subiu} entra no LEIA;
    `fora_do_pacote` = nomes `Midia/...` que o pacote não traz (efeito da casa), marcados no LEIA."""
    destino = pathlib.Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    # 16/12 (fechamento da onda 6, achado do revisor): sem o código interno do projeto (regra de nome do Dropbox); quem entrega
    # passa o nome do filme (`nome`)
    nome = sem_acento(nome or "filme - projeto editavel")
    rel = relativa(raiz_midia)
    pasta = str(raiz_midia).strip().strip("/")
    fcp, avisos = gerar_fcpxml(edl, nome=nome, raiz_midia=raiz_midia, duracao_de=duracao_de, versao=versao_fcpxml)
    xm = gerar_xmeml(edl, nome=nome, raiz_midia=raiz_midia, duracao_de=duracao_de)
    srt = gerar_srt(edl)
    c = clipes(edl)
    lista = midias(edl, pasta=pasta)
    fora = {str(x) for x in fora_do_pacote}
    orig = nomes_originais or {}
    linhas = []
    for m in lista:
        if m["tipo"] == "efeito" and not rel:
            continue                         # o LEIA de caminho absoluto lista só gravações e trilha, como antes
        marca = (" (trecho)" if m["tipo"] == "trecho" else "") + (" (nao vem no pacote)" if m["no_pacote"] in fora else "")
        de = orig.get(m["nome"])
        linhas.append(f"  - {m['no_pacote'] if rel else m['nome']}{marca}" + (f"  = {sem_acento(de)}" if de and de != m["nome"] else ""))
    out = {"fcpxml": destino / f"{nome}.fcpxml", "premiere": destino / f"{nome} - premiere.xml", "leia": destino / "LEIA - projeto editavel.txt"}
    out["fcpxml"].write_text(fcp, encoding="utf-8")
    out["premiere"].write_text(xm, encoding="utf-8")
    if srt.strip():
        out["srt"] = destino / f"{nome} - legenda.srt"
        out["srt"].write_text(srt, encoding="utf-8")
    raiz_txt = pasta if rel else "/" + pasta
    out["leia"].write_text(LEIA.format(nome=nome, versao=(edl.get("origem") or {}).get("versao") or "versao",
                                       midia=(MIDIA_PACOTE if rel else MIDIA_ABSOLUTA).format(raiz=raiz_txt),
                                       arquivos="\n".join(sorted(linhas) if not rel else linhas) or "  (nenhum)",
                                       nota_trechos=NOTA_TRECHOS if any(m["tipo"] == "trecho" for m in lista) else "",
                                       nota_fora=NOTA_FORA if rel and fora else ""),
                           encoding="utf-8")
    nomes_pacote = {m["no_pacote"] for m in lista}
    problemas = (validar_fcpxml(fcp, relativo=True, arquivos=nomes_pacote) if rel else validar_fcpxml(fcp)) \
        + [f"premiere: {p}" for p in (validar_xmeml(xm, relativo=True, arquivos=nomes_pacote) if rel else validar_xmeml(xm))]
    return {"arquivos": {k: str(v) for k, v in out.items()}, "avisos": avisos, "problemas": problemas,
            "contagem": {"planos": len(c["planos"]), "voz": len(c["voz"]), "trilha": len(c["trilha"]), "sfx": len(c["sfx"]),
                         "marcadores": len(c["marcadores"]), "capitulos": len(c["capitulos"])},
            "pasta_dropbox": PASTA_DROPBOX, "midias": lista, "relativo": rel, "versao_fcpxml": versao_fcpxml}


_DUR_MEMO: dict = {}


def _ffprobe_dur(arq: pathlib.Path) -> float | None:
    try:
        st = arq.stat()
        k = (str(arq), st.st_mtime_ns, st.st_size)       # 16/12 (onda 8): a rota mede a mesma gravação várias vezes; mede uma
        if k in _DUR_MEMO:
            return _DUR_MEMO[k]
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(arq)],
                           capture_output=True, text=True, timeout=30, check=False)
        d = float(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None
        if d is not None:
            if len(_DUR_MEMO) > 2000:
                _DUR_MEMO.clear()
            _DUR_MEMO[k] = d
        return d
    except Exception:  # noqa: BLE001
        return None


def medidor(arm, edl: dict):
    """duracao_de(tipo, chave) para `exportar`: a duração real da mídia, só quando o arquivo já está no disco (armazenamento
    local). Nunca baixa gravação do R2 só para isto (devolve None e o asset cobre o trecho usado)."""
    local = getattr(arm, "nome", "") == "local"
    fontes = edl.get("fontes") or {}

    def duracao_de(tipo, chave):
        if not local:
            return None
        if tipo == "video":
            ch = (fontes.get(chave) or {}).get("chave")
            if not ch or str(ch).startswith("/"):
                return _ffprobe_dur(pathlib.Path(ch)) if ch and pathlib.Path(ch).is_file() else None
            pth = arm.caminho_local(ch)
            return _ffprobe_dur(pth) if pth.is_file() else None
        if tipo == "audio":
            pth = arm.caminho_local(chave) if not str(chave).startswith("/") else pathlib.Path(chave)
            return _ffprobe_dur(pth) if pth.is_file() else None
        return None
    return duracao_de


def exportar_versao(cfg, arm, p: str, v: str, *, nome: str | None = None, raiz_midia: str = "/Midia",
                    versao_fcpxml: str = VERSAO_FCPXML) -> dict:
    """Lê saidas/<p>/<v>/edl.json, exporta e guarda em saidas/<p>/<v>/projeto_editavel/. A entrega no Dropbox leva esta pasta
    para "7 - Projeto editável". A duração real da mídia só é medida quando o arquivo já está no disco (armazenamento local):
    nunca baixa gravação do R2 só para isto. 16/12 (onda 8): `raiz_midia="Midia"` grava a versão de pacote (caminho relativo).
    Quem chama garante que a versão foi aprovada (a rota da API confere; esta função é a do comando da engenharia)."""
    import tempfile
    edl = arm.ler_json(f"saidas/{p}/{v}/edl.json")
    edl.setdefault("origem", {}).setdefault("versao", v)
    with tempfile.TemporaryDirectory() as d:
        res = exportar(edl, d, nome=nome, raiz_midia=raiz_midia, duracao_de=medidor(arm, edl), versao_fcpxml=versao_fcpxml)
        chaves = []
        for arq in res["arquivos"].values():
            ch = f"saidas/{p}/{v}/projeto_editavel/{pathlib.Path(arq).name}"
            arm.gravar(ch, pathlib.Path(arq))
            chaves.append(ch)
    return {**res, "chaves": chaves}


def _main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m motor.exportar_editavel")
    ap.add_argument("projeto")
    ap.add_argument("versao")
    ap.add_argument("--nome")
    ap.add_argument("--raiz-midia", default="/Midia")
    ap.add_argument("--pacote", action="store_true", help="caminhos relativos: a mídia fica na pasta Midia ao lado do projeto")
    ap.add_argument("--fcpxml", default=VERSAO_FCPXML, choices=VERSOES_FCPXML)
    a = ap.parse_args(argv)
    from motor import config
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    r = exportar_versao(cfg, armazenamento_de(cfg), a.projeto, a.versao, nome=a.nome,
                        raiz_midia=PASTA_MIDIA if a.pacote else a.raiz_midia, versao_fcpxml=a.fcpxml)
    print(json.dumps({k: r[k] for k in ("chaves", "avisos", "problemas", "contagem", "pasta_dropbox")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
