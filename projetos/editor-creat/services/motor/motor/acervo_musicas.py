"""BANCO DE MÚSICAS GRAVADAS (22/12/2026): centenas de faixas instrumentais em domínio público, com ficha medida.

Por quê: 34 das 35 trilhas do acervo eram sintetizadas por código e soavam pobres ao lado de um filme de editor humano. Aqui fica
só METADADO (`acervo_musicas.json`): título, autor, caminho no repositório de origem, sha256, andamento, 1º tempo forte, virada,
partes, tom, energia, clima, gênero. O andamento vem do beat_this com reta ajustada nas batidas (não da mediana, que arredonda a 20 ms
e em 60 s de filme já saía da batida). O áudio NÃO está neste repositório nem ocupa o servidor: a faixa só é baixada quando é
ESCOLHIDA para um filme, conferida pelo sha256, nivelada e gravada na mesma chave das outras (`biblioteca/trilhas/<id>.wav`) com a
ficha em trilhas.json. Dali em diante montagem, conferência, troca de música, pacote editável e livro de uso não sabem a diferença.

Fonte e procedência: SoundSafari/CC0-1.0-Music (GitHub, commit fixo). Só entraram artistas e sites que declaram domínio público
ELES MESMOS: HoliznaCC0, Komiku, Monplaisir, Loyalty Freak Music, John Bartmann, TRG Banks, Soft and Furious e freepd.com. O
resto do repositório (freesound.org, pixabay, chosic de outros autores, artistas avulsos do Free Music Archive) ficou de FORA de
propósito: lá a licença foi copiada por terceiros e não dá para provar. CC0 libera uso comercial sem crédito, mas alguém pode
registrar a música de outro no Content ID: cada ficha guarda `licenca.fonte`, `autor` e `origem_url` para o dono poder contestar.

Regras do servidor (volume com pouco espaço livre):
- teto para as faixas baixadas (EDITOR_BANCO_MUSICAS_MB, padrão 900). Passou: sai a usada há mais tempo que nenhum filme recente
  usa. Trilha registrada pelo dono e as da casa nunca saem: só se apaga id que está neste banco e que ESTE módulo gravou;
- a faixa que saiu volta sozinha se um filme antigo for remontado (`de_volta`, chamada por montagem/comum.Fontes);
- sem rede (ou arquivo que não confere): a escolha cai na melhor faixa que já está no servidor, com aviso. O filme sempre sai;
- EDITOR_BANCO_MUSICAS=0 desliga o banco inteiro (volta ao acervo de antes, sem novo deploy).
"""
from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import logging
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request

log = logging.getLogger("motor.acervo_musicas")

ARQ = pathlib.Path(__file__).with_name("acervo_musicas.json")
HOST = "raw.githubusercontent.com"            # o único endereço de onde este módulo baixa
PREFIXO = "bm-"                               # todo id do banco começa assim; id sem isto nunca é apagado daqui
TETO_MB = 900
FOLGA_LIVRE = 1700 << 20                      # nunca deixa o volume abaixo disto (a montagem pede 1,5 GB)
TEMPO_REDE_S, TEMPO_TOTAL_S = 15, 75
DESCANSO_REDE_S = 600                         # a rede falhou agora: não insiste a cada passada do resolvedor
RECENTE_DIAS = 21                             # filme mexido há menos que isto segura a faixa dele no servidor
CARENCIA_S = 24 * 3600                        # recém-baixada: o filme que a escolheu pode ainda não estar no livro de uso
_TRAVA = threading.RLock()
_rede_caiu_em = 0.0


class BancoFora(RuntimeError):
    """A faixa não veio (rede, espaço, arquivo que não confere). Quem chama cai na melhor que já está no servidor."""


def ligado() -> bool:
    return os.environ.get("EDITOR_BANCO_MUSICAS", "1").strip() != "0" and not os.environ.get("EDITOR_TRILHAS")


# ---------------------------------------------------------------- catálogo
@functools.lru_cache(maxsize=2)
def _catalogo(arq: str, _marca: float) -> dict:
    d = json.loads(pathlib.Path(arq).read_text(encoding="utf-8"))
    base = d["base"]
    if urllib.parse.urlsplit(base).hostname != HOST or not base.startswith("https://"):
        raise ValueError("a base do banco de músicas não é o endereço permitido")
    return {"base": base, "licenca": d["licenca"], "musicas": {m["id"]: m for m in d["musicas"] if str(m["id"]).startswith(PREFIXO)}}


def catalogo() -> dict:
    """{base, licenca, musicas: {id: ficha crua}}. Arquivo ausente ou ilegível: banco vazio, com aviso no log."""
    try:
        return _catalogo(str(ARQ), ARQ.stat().st_mtime)
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.warning("banco de músicas ilegível (%s): fica o acervo do servidor", e)
        return {"base": "", "licenca": {}, "musicas": {}}


def do_banco(ident: str | None) -> bool:
    return bool(ident) and str(ident).startswith(PREFIXO) and str(ident) in catalogo()["musicas"]


def chave_de(ident: str) -> str:
    return f"biblioteca/trilhas/{ident}.wav"


def _url(m: dict) -> str:
    return catalogo()["base"] + urllib.parse.quote(m["caminho"])


def _licenca(m: dict) -> dict:
    lic = catalogo()["licenca"]
    return {"tipo": "livre", "fonte": f"{lic['fonte']} · {m['caminho']}", "autor": m["autor"], "termos_url": lic["termos_url"],
            "atribuicao": lic["atribuicao"], "uso_comercial": True}


def ficha(m: dict) -> dict:
    """A música do banco no formato de trilhas.json (o que o resolvedor, o diretor e a troca de música leem), sem estar no servidor."""
    out = {"id": m["id"], "tipo": "trilha", "titulo": m["titulo"], "chave": chave_de(m["id"]), "dur": m["dur"], "ativo": True,
           "licenca": _licenca(m), "origem_url": _url(m), "bpm": m.get("bpm") or 120.0, "bpm_medido": bool(m.get("bpm")),
           "fase": m.get("fase") or 0.0, "clima": m["clima"], "genero": m["genero"], "energia": m["energia"], "lufs": -14.0,
           "etiquetas": list(m.get("etiquetas") or []), "origem": "banco", "autor": m["autor"], "no_servidor": False}
    for k in ("virada", "tom", "compasso", "certeza"):
        if m.get(k) is not None:
            out[k] = m[k]
    out["secoes"] = [{"t0": a, "t1": b, "energia": e} for a, b, e in m.get("secoes") or []]
    return out


def juntar(registradas: list[dict], todas: list[dict] | None = None) -> list[dict]:
    """As trilhas do servidor e, depois delas, as do banco que ainda não estão lá. `todas` = trilhas.json inteiro: a música do banco
    que o dono retirou (ativo falso) continua fora."""
    if not ligado():
        return list(registradas)
    ja = {t.get("id") for t in registradas} | {t.get("id") for t in todas or [] if t.get("ativo") is False}
    return list(registradas) + [ficha(m) for i, m in catalogo()["musicas"].items() if i not in ja]


def sintetizada(t: dict) -> bool:
    """A trilha feita por código pela casa (acervo_compor/acervo_gerar): só toca quando não há gravação que sirva."""
    lic = t.get("licenca") or {}
    return lic.get("tipo") == "propria" and "por codigo" in _limpo(f"{lic.get('fonte')} {t.get('origem')}")


# ---------------------------------------------------------------- o pedido de música
GENEROS: dict[str, tuple[str, ...]] = {
    # chave = como a ficha grava; valores = como o diretor, o dono e a leitura do material escrevem («*» = começo de palavra).
    # «funk» sozinho é o brasileiro (o mesmo que clima_canonico entende); o americano é «funky», «groove» ou «soul»
    "romantico": ("romantic*", "sax*", "balada*", "sensual", "namoro"), "natal": ("natal", "natalin*"),
    "lofi": ("lofi", "lo fi", "chillhop"), "hiphop": ("hip hop", "hiphop", "boom bap", "rap"), "trap": ("trap", "drill", "808"),
    "funk_soul": ("funk americano", "soul", "groove*", "disco", "funky", "metais curtos"),
    "eletronica": ("house", "eletronic*", "edm", "techno", "dance", "synthwave", "sintetizador*"),
    "pop": ("pop", "palmas", "assobio"), "rock": ("rock", "guitarra*", "indie", "punk"),
    "acustico": ("acustic*", "violao", "violoes", "folk", "ukulele", "country"), "piano": ("piano",),
    "cinematico": ("cinematografic*", "cinematic*", "orquestra*", "cordas", "epic*", "trailer"),
    "corporativo": ("corporativ*", "institucional", "motivacional"),
    "latino": ("latin*", "tropical", "samba", "bossa*", "cumbia", "salsa", "reggae*", "forro", "piseiro", "brasileir*", "brasil", "axe",
               "pagode", "afro*", "baile", "mpb", "sertanej*", "funk", "carnaval", "sanfona", "churrasco"),
    "jazz": ("jazz*", "swing", "blues"), "suspense": ("suspense", "tensao", "misterio*"),
    "comico": ("infantil", "comic*", "humor", "engracad*", "bem humorad*", "circo", "brincadeira", "divertid*"),
    "ambiente": ("ambiente", "ambient", "pads"),
    "mundo": ("cigan*", "oriental", "indian*", "arabe", "celta", "irlandes*", "medieval", "acordeao"),
}
VIZINHOS = {"romantico": {"jazz", "funk_soul"}, "natal": {"comico"}, "lofi": {"hiphop", "jazz"},
            "hiphop": {"lofi", "trap", "funk_soul"}, "trap": {"hiphop", "eletronica"},
            "funk_soul": {"jazz", "hiphop", "pop"},
            "eletronica": {"trap", "pop"}, "pop": {"funk_soul", "eletronica", "acustico", "corporativo"}, "rock": {"pop"}, "acustico": {"pop", "piano"},
            "piano": {"cinematico", "acustico", "ambiente"}, "cinematico": {"piano", "suspense", "ambiente"}, "corporativo": {"pop", "eletronica", "piano"},
            "latino": {"funk_soul", "pop"}, "jazz": {"funk_soul", "lofi", "romantico"}, "suspense": {"cinematico", "ambiente"}, "comico": {"pop", "jazz"},
            "ambiente": {"cinematico", "piano", "lofi"}, "mundo": {"latino", "acustico"}}


def _limpo(s) -> str:
    from motor.biblioteca import _sem_acento
    return re.sub(r"[-_/]+", " ", _sem_acento(str(s or "")))


def genero_de(texto: str | None) -> str | None:
    """Texto livre -> gênero do banco. Ganha quem aparece primeiro no texto (o diretor escreve o principal antes)."""
    t = _limpo(texto)
    pos = {g: min((m.start() for k in ks if (m := re.search(r"\b" + re.escape(k.rstrip("*")) + ("" if k.endswith("*") else r"\b"), t))),
                  default=None) for g, ks in GENEROS.items()}
    pos = {g: p for g, p in pos.items() if p is not None}
    return min(pos, key=pos.get) if pos else None


def partes(dt: dict | None) -> list[str]:
    """«cômico, divertido > samba > sax romântico» -> os climas de até 3 músicas do mesmo filme, na ordem das cenas."""
    return [p.strip() for p in str((dt or {}).get("clima") or "").split(">") if p.strip()][:3] or [""]


def sequencia(primeira: dict | None, trilhas: list[dict], dt: dict, escolher) -> tuple[list[dict], list[str]]:
    """As músicas das cenas seguintes (22/12, receita aprovada pelo dono: divertida na abertura, samba no churrasco, sax romântico na
    piada). Cada uma casa com o clima da sua cena e, entre as que servem, puxa para o andamento e o tom da anterior, que é o que o
    resolvedor precisa para emendar sem tranco. A `curva` é do filme e fica com a primeira; a cena que quer outra força diz «energia 2»
    no pedaço dela. `escolher(lista, dt)` -> (trilha, avisos)."""
    ps = partes(dt)
    if not primeira or len(ps) < 2 or dt.get("id") or dt.get("ids"):
        return [], []
    seq, avisos = [primeira], []
    for p in ps[1:]:
        ja = {t["id"] for t in seq}
        a = seq[-1]
        t, av = escolher([t for t in trilhas if t.get("id") not in ja], {**dt, "clima": p, "curva": None, "par": {"bpm": a.get("bpm"), "tom": a.get("tom")}})
        avisos += av
        if t:
            seq.append(t)
    return seq[1:], avisos


def ler_pedido(dt: dict | None, sugerida: dict | None = None) -> dict:
    """{clima, genero, energia, bpm, texto} do pedido de música. Sai de `trilha.clima` da direção (texto livre: «tropical, samba, 100 a 120
    bpm, energia 4») e, no que ela não disser, da `musica_sugerida` que a leitura do material põe no catálogo, quando existe.
    Vários climas separados por «>» são várias músicas: aqui vale o primeiro (`partes`)."""
    from motor import biblioteca as B
    txt = _limpo(partes(dt)[0])
    so_clima = re.sub(r"energia\s*:?\s*[1-5]\b", " ", txt)        # «energia 4» é nível, não o clima energético
    s = sugerida if isinstance(sugerida, dict) and not (dt or {}).get("par") else {}   # as músicas seguintes são só da cena delas
    out = {"clima": B.clima_canonico(so_clima), "genero": genero_de(txt), "energia": B._energia_alvo(dt), "bpm": None, "texto": txt}
    if (m := re.search(r"energia\s*:?\s*([1-5])\b", txt)):
        out["energia"] = int(m[1])
    if (m := re.search(r"(\d{2,3})(?:\s*(?:a|ate)\s*(\d{2,3}))?\s*bpm", txt)):
        out["bpm"] = (int(m[1]) + int(m[2] or m[1])) / 2
    c_s = B.clima_canonico(s.get("clima"))
    if c_s and out["clima"] in (None, c_s):                    # a direção que foi para outro clima manda sozinha
        out["clima"] = c_s
        out["genero"] = out["genero"] or genero_de(s.get("genero")) or genero_de(s.get("instrumentos"))
        if out["bpm"] is None and isinstance(s.get("bpm"), (int, float)):
            out["bpm"] = float(s["bpm"])
    if (dt or {}).get("par"):
        out["par"] = dt["par"]
    if out["energia"] is None and isinstance(s.get("curva"), list):
        c = [p.get("energia") if isinstance(p, dict) else p for p in s["curva"]]
        out["energia"] = B._energia_alvo({"curva": [round(x) for x in c if isinstance(x, (int, float))]})
    return out


def custo_do_pedido(t: dict, pedido: dict | None) -> float:
    """O quanto a trilha se afasta do que foi pedido além de clima e energia (que `biblioteca.escolher` já pesa): sintetizada fica
    na reserva; gênero (vizinho pesa menos) e andamento (metade e dobro valem como iguais: é a mesma batida)."""
    c = 1.5 if sintetizada(t) else 0.0
    p = pedido or {}
    if p.get("genero"):
        g = t.get("genero")
        longe = 0.7 if p.get("clima") else 1.6                    # só o gênero foi dito («sax romântico», «rock»): ele decide
        c += 0.0 if g == p["genero"] else (longe / 2 if g in VIZINHOS.get(p["genero"], ()) else longe)
        if g == p["genero"]:
            c += 0.4 * (1 - float(t.get("certeza", 1)))           # entre duas «latinas», a que soa latina sem dúvida
    if any(re.search(r"\b" + re.escape(_limpo(e)) + r"\b", p.get("texto") or "") for e in t.get("etiquetas") or [] if len(e) > 2 and _limpo(e).replace(" ", "_") not in GENEROS):
        c -= 0.35                                                 # «samba», «reggae», «sax», «ukulele»: a palavra exata está na ficha
    if p.get("bpm") and t.get("bpm") and t.get("bpm_medido", True):
        r = min(abs(float(t["bpm"]) * k / p["bpm"] - 1) for k in (0.5, 1.0, 2.0))
        c += min(0.6, max(0.0, r - 0.05) * 2.5)
    if t.get("genero") == "natal" and p.get("genero") != "natal":
        c += 2.5                                                  # sino de Natal em março entrega que ninguém ouviu a música
    if p.get("par"):
        from motor import musica
        c += 0.0 if musica.razao_de_tempo(p["par"].get("bpm"), t.get("bpm"))[1] else 0.25
        c += 0.0 if musica.combina(p["par"].get("tom"), t.get("tom")) else 0.2
    return c


def porque(t: dict | None, pedido: dict | None = None) -> str:
    """A escolha em uma frase, para o dono e para a mesa."""
    if not t:
        return "sem música"
    p = {k: v for k, v in (pedido or {}).items() if v}
    q = ", ".join(str(x) for x in (p.get("clima"), p.get("genero"), f"energia {p['energia']}" if p.get("energia") else None,
                                   f"{p['bpm']:.0f} bpm" if p.get("bpm") else None) if x) or "sem pedido de clima"
    tem = ", ".join(str(x) for x in (t.get("clima"), t.get("genero"), f"energia {t['energia']}" if t.get("energia") else None,
                                     f"{float(t['bpm']):.0f} bpm" if t.get("bpm") and t.get("bpm_medido", True) else None) if x)
    tipo = "gravada, domínio público" if t.get("origem") == "banco" else ("sintetizada, reserva" if sintetizada(t) else "do acervo")
    return f"«{t.get('titulo') or t.get('id')}»" + (f", de {t['autor']}" if t.get("autor") else "") + f" ({tipo}): pedido {q}; a faixa é {tem}"


# ---------------------------------------------------------------- o que o diretor lê
CATALOGO_POR_CLIMA = 3


def para_catalogo(trilhas: list[dict], semente: str = "", por_clima: int = CATALOGO_POR_CLIMA) -> tuple[list[dict], str | None]:
    """(trilhas que vão no catálogo do diretor, linha do banco). Sem música do banco: a lista inteira, como antes. Com o banco:
    as do dono, um punhado por clima (muda de projeto para projeto) e UMA linha dizendo quantas há por clima e gênero e como pedir.
    Despejar as centenas de fichas custaria dezenas de milhares de tokens por direção; a escolha fina é do motor."""
    from motor import biblioteca as B
    banco = [t for t in trilhas if do_banco(t.get("id"))]
    if not banco:
        return list(trilhas), None
    casa = [t for t in trilhas if not do_banco(t.get("id")) and not sintetizada(t)]
    por: dict[str, list[dict]] = {}
    for t in banco:
        por.setdefault(t["clima"], []).append(t)
    amostra = []
    for c in sorted(por):
        usados: set = set()
        for t in sorted(por[c], key=lambda t: B._sorteio(semente, t["id"])):
            if len(usados) < por_clima and t["genero"] not in usados:       # gêneros diferentes no mesmo clima
                usados.add(t["genero"])
                amostra.append({**t, "clima": f"{t['clima']}, {t['genero']}"})
    linhas = []
    for c in sorted(por):
        g: dict[str, int] = {}
        for t in por[c]:
            g[t["genero"]] = g.get(t["genero"], 0) + 1
        linhas.append(f"{c} {len(por[c])} ({', '.join(f'{k} {n}' for k, n in sorted(g.items(), key=lambda x: (-x[1], x[0]))[:5])})")
    txt = (f"banco de músicas GRAVADAS: {len(banco)} faixas; as de id {PREFIXO}* acima são só exemplos. Para o editor escolher no banco "
           "inteiro, deixe `trilha.id` nulo e escreva em `trilha.clima` clima + gênero + andamento (ex.: «tropical, samba, 100 a 120 bpm»); "
           "a `curva` dá a energia. Até 3 músicas por filme, uma por tipo de cena: climas separados por « > » («cômico, divertido > samba > sax "
           "romântico») e os blocos das trocas em `trilha.troca_em`. Há: " + "; ".join(linhas))
    return casa + amostra, txt


# ---------------------------------------------------------------- trazer a faixa escolhida
class _SemDesvio(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                                              # endereço que manda para outro lugar é erro, não caminho


def _abrir(url: str):
    if urllib.parse.urlsplit(url).hostname != HOST or not url.startswith("https://"):
        raise BancoFora("endereço fora do permitido")
    return urllib.request.build_opener(_SemDesvio).open(urllib.request.Request(url, headers={"User-Agent": "editor/1"}), timeout=TEMPO_REDE_S)


def _baixar(m: dict, destino: pathlib.Path) -> None:
    """Teto de bytes = o tamanho do arquivo catalogado; teto de tempo; sha256 conferido. Qualquer diferença: nada é usado."""
    fim, n, h = time.monotonic() + TEMPO_TOTAL_S, 0, hashlib.sha256()
    with _abrir(_url(m)) as r, destino.open("wb") as f:
        while (b := r.read(1 << 18)):
            n += len(b)
            if n > m["bytes"]:
                raise BancoFora("arquivo maior que o catalogado")
            if time.monotonic() > fim:
                raise BancoFora("a rede está lenta demais")
            h.update(b)
            f.write(b)
    if n != m["bytes"] or h.hexdigest() != m["sha256"]:
        raise BancoFora("o arquivo que veio não é o que foi catalogado")


def _nivelar(origem: pathlib.Path, destino: pathlib.Path, m: dict) -> float:
    """WAV 48 kHz a -14 LUFS (o nível de todo o acervo), pelo ganho já medido na catalogação e tirando o silêncio do começo. Em ffmpeg
    e não em `biblioteca.normalizar`: uma música de 5 minutos em numpy pedia ~700 MB de memória, e aqui o filme está esperando."""
    f = f"atrim=start={m['corte']:.3f},asetpts=PTS-STARTPTS,volume={m['ganho']:.2f}dB"
    if m["ganho"] + m["pico"] > -1.3:
        f += ",alimiter=limit=0.82:level=disabled:attack=5:release=60"        # -1,7 dBFS: sobra para o pico entre amostras
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(origem), "-vn", "-ac", "2", "-ar", "48000", "-af", f, "-ar", "48000",
                        "-c:a", "pcm_s16le", str(destino)], capture_output=True, text=True, timeout=180, check=False)
    if r.returncode != 0 or not destino.exists():
        raise BancoFora("a música veio mas não abriu")
    import soundfile as sf
    dur = float(sf.info(str(destino)).duration)
    if abs(dur - m["dur"]) > 0.3:                               # a grade de batidas é a deste áudio; outro tamanho = outra grade
        raise BancoFora(f"a música tem {dur:.1f} s e a ficha diz {m['dur']} s")
    return dur


@contextlib.contextmanager
def _vez(cfg):
    """Uma faixa por vez, entre threads e entre processos (a API e o worker dividem o volume)."""
    pasta = pathlib.Path(cfg.dados) / "biblioteca"
    pasta.mkdir(parents=True, exist_ok=True)
    with _TRAVA, (pasta / ".banco_musicas.trava").open("w") as f:
        with contextlib.suppress(ImportError, OSError):
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
        yield


def _arm(cfg):
    from motor.provedores import armazenamento_de
    return armazenamento_de(cfg)


def trazer(cfg, arm, ident: str) -> dict:
    """A faixa no servidor, com a ficha completa em trilhas.json. Já está lá: devolve a ficha. Levanta BancoFora se não vier."""
    global _rede_caiu_em
    from motor import biblioteca as B
    m = catalogo()["musicas"].get(ident)
    if m is None or not ligado():
        raise BancoFora(f"{ident} não está no banco de músicas")
    with _vez(cfg):
        item = next((t for t in B.ler(cfg, "trilha") if t.get("id") == ident), None)
        if item and item.get("ativo") is False:
            raise BancoFora(f"{ident} foi retirada da biblioteca")
        if item and arm.existe(item["chave"]):
            return item
        if _rede_caiu_em and time.monotonic() - _rede_caiu_em < DESCANSO_REDE_S:
            raise BancoFora("o endereço das músicas não respondeu há pouco")
        abrir_espaco(cfg, arm, int(m["dur"] * 48000 * 4), m["bytes"])
        try:
            with tempfile.TemporaryDirectory(prefix="banco_", dir=_tmp(cfg)) as d:
                mp3, wav = pathlib.Path(d) / "a.mp3", pathlib.Path(d) / "a.wav"
                try:
                    _baixar(m, mp3)
                except BancoFora:
                    raise
                except Exception as e:                          # DNS, tempo, 404, 429...
                    _rede_caiu_em = time.monotonic()
                    raise BancoFora(f"não consegui baixar a música ({type(e).__name__})") from e
                dur = _nivelar(mp3, wav, m)
                arm.gravar(chave_de(ident), wav)
        except (OSError, subprocess.SubprocessError) as e:
            raise BancoFora(f"não consegui guardar a música ({type(e).__name__})") from e
        _rede_caiu_em = 0.0
        item = {**ficha(m), "dur": round(dur, 2), "sha256_origem": m["sha256"], "bytes_wav": int(dur * 48000 * 4), "baixada_em": B._agora()}
        item.pop("no_servidor")
        item["licenca"]["registrado_em"] = B._agora()
        with B._TRAVA:
            B._gravar(cfg, "trilha", [t for t in B.ler(cfg, "trilha") if t.get("id") != ident] + [item])
        log.info("música do banco no servidor: %s (%s, %s)", ident, m["titulo"], m["autor"])
        return item


def _tmp(cfg) -> str:
    p = pathlib.Path(cfg.dados) / "tmp"
    p.mkdir(parents=True, exist_ok=True)
    return str(p)


def _teto() -> int:
    try:
        return int(float(os.environ.get("EDITOR_BANCO_MUSICAS_MB") or TETO_MB) * (1 << 20))
    except ValueError:
        return TETO_MB << 20


def _ultimo_uso(cfg) -> dict[str, float]:
    """{id: quando tocou pela última vez}, do livro de uso (toda versão gravada, entregue ou não)."""
    import calendar

    from motor import biblioteca as B
    try:
        itens = json.loads(B._arq_uso(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict[str, float] = {}
    for i in itens:
        with contextlib.suppress(ValueError, TypeError):
            out[i["trilha"]] = max(out.get(i["trilha"], 0.0), calendar.timegm(time.strptime(str(i.get("em")), "%Y-%m-%dT%H:%M:%SZ")))
    return out


def abrir_espaco(cfg, arm, precisa: int, de_passagem: int = 0, agora: float | None = None) -> list[str]:
    """Deixa caber mais `precisa` bytes no teto do banco e no volume (que ainda segura o mp3 e a cópia de trabalho por uns segundos). Só saem faixas DESTE banco, da usada há mais tempo para a mais
    nova, nunca a de filme recente nem a que acabou de chegar. Não coube: BancoFora (a escolha cai no que já está no servidor)."""
    import calendar

    from motor import biblioteca as B
    agora = time.time() if agora is None else agora
    uso = _ultimo_uso(cfg)

    def chegou(t) -> float:
        try:
            return float(calendar.timegm(time.strptime(str(t.get("baixada_em")), "%Y-%m-%dT%H:%M:%SZ")))
        except ValueError:
            return agora                                         # sem data confiável: trata como nova (não sai)
    minhas = [t for t in B.ler(cfg, "trilha") if do_banco(t.get("id")) and t.get("origem") == "banco" and t.get("baixada_em")
              and t.get("chave") == chave_de(t["id"]) and arm.existe(t["chave"])]
    total = sum(int(t.get("bytes_wav") or 0) for t in minhas)
    podem = sorted((t for t in minhas if agora - uso.get(t["id"], 0.0) > RECENTE_DIAS * 86400 and agora - chegou(t) > CARENCIA_S),
                   key=lambda t: uso.get(t["id"], chegou(t)))

    def falta() -> bool:
        return total + precisa > _teto() or shutil.disk_usage(cfg.dados).free - 2 * precisa - de_passagem < FOLGA_LIVRE
    sairam = []
    while falta() and podem:
        t = podem.pop(0)
        arm.apagar(t["chave"])
        total -= int(t.get("bytes_wav") or 0)
        sairam.append(t["id"])
    if sairam:
        with B._TRAVA:                                           # volta a ser só uma ficha do banco (baixa de novo se for escolhida)
            B._gravar(cfg, "trilha", [t for t in B.ler(cfg, "trilha") if t.get("id") not in sairam or t.get("ativo") is False])
        log.info("banco de músicas: saíram %s para abrir espaço", ", ".join(sairam))
    if falta():
        raise BancoFora("sem espaço para mais uma música no servidor")
    return sairam


def garantir(t: dict | None, trilhas: list[dict], escolher_entre, *, cfg=None, arm=None) -> tuple[dict | None, list[str]]:
    """A trilha escolhida, com o áudio no servidor. Trilha que já estava lá passa direto. Não veio: `escolher_entre(lista)` escolhe de
    novo só entre as que estão no servidor, e o aviso diz o que aconteceu. Nunca levanta."""
    if not t or t.get("no_servidor") is not False:
        return t, []
    try:
        if cfg is None:
            from motor import config
            cfg = config.carregar()
        item = trazer(cfg, arm or _arm(cfg), t["id"])
        for i, x in enumerate(trilhas):                          # quem lê a mesma lista depois (emendas, rivais) já a vê no servidor
            if x.get("id") == t["id"]:
                trilhas[i] = item
        return item, []
    except Exception as e:  # noqa: BLE001 - música que não veio nunca derruba o filme
        motivo = str(e) if isinstance(e, BancoFora) else f"erro {type(e).__name__}"
        log.warning("música %s do banco não veio: %s", t.get("id"), e)
        aqui = [x for x in trilhas if x.get("no_servidor") is not False]
        novo, av = escolher_entre(aqui) if aqui else (None, [])
        return novo, [f"a música escolhida ({t.get('titulo') or t.get('id')}) não chegou ao servidor: {motivo}; "
                      + (f"entrou {novo.get('id')}, a melhor que já estava aqui" if novo else "o filme sai sem música")] + av


def de_volta(chave: str, arm) -> bool:
    """Filme antigo cuja faixa saiu por espaço: traz de novo antes de montar. True se o áudio está no servidor agora."""
    m = re.fullmatch(r"biblioteca/trilhas/(" + re.escape(PREFIXO) + r"[a-z0-9_-]{1,38})\.wav", str(chave or ""))
    if not m or not do_banco(m[1]):
        return False
    try:
        if arm.existe(chave):
            return True
        from motor import config
        trazer(config.carregar(), arm, m[1])
        return True
    except Exception as e:  # noqa: BLE001 - quem monta trata a falta do arquivo como sempre tratou
        log.warning("a música %s não voltou: %s", m[1], e)
        return False
