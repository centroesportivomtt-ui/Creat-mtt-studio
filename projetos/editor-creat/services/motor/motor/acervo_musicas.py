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
registrar a música de outro no Content ID: cada ficha guarda `licenca.fonte`, `autor`, `origem_url` e `licenca.declaracao_url` (a página
do próprio artista ou site que declara o domínio público, aberta e conferida faixa por faixa em 22/12) para o dono poder contestar.

Regras do servidor (volume com pouco espaço livre):
- de cada faixa escolhida ficam o mp3 original (~6 MB, em `biblioteca/banco/<id>.mp3`) e o WAV que a montagem lê (~32 MB). O WAV sai
  primeiro quando falta espaço e volta do mp3 em segundos, SEM rede: filme antigo remonta sempre;
- o mp3 de música que toca em versão ENTREGUE nunca sai. Os outros saem só depois de RECENTE_DIAS sem uso;
- teto para a soma dos dois (EDITOR_BANCO_MUSICAS_MB, padrão 900). Trilha do dono, as da casa e a que o dono retirou nunca são tocadas:
  só se apaga id deste banco que ESTE módulo gravou;
- sem rede, rede lenta ou arquivo que não confere: a escolha cai na melhor faixa que já está no servidor, com aviso. O filme sempre sai,
  e nunca espera mais que TEMPO_TOTAL_S;
- EDITOR_BANCO_MUSICAS=0 desliga o banco inteiro (volta à escolha e ao acervo de antes, sem novo deploy); filme que já usa uma faixa daqui continua com ela.
"""
from __future__ import annotations

import contextlib
import functools
import hashlib
import io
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
FOLGA_VOLTA = 200 << 20                        # a de um filme pronto que volta a tocar a dele
TEMPO_REDE_S, TEMPO_TOTAL_S = 15, 60         # sem resposta; tudo somado (esperar a vez, baixar, converter)
DESCANSO_REDE_S = 600                         # a rede falhou agora: não insiste a cada passada do resolvedor
RECENTE_DIAS = 21                             # filme mexido há menos que isto segura o mp3 da música dele
CARENCIA_S = 24 * 3600                        # chegou ou tocou agora há pouco: pode estar sendo montada, o WAV não sai
USO = ".uso"                                   # marca ao lado do WAV: a hora em que uma montagem pediu o áudio
CAMA_CHEIA_DB = 5.0                           # `cama`: quanto o som cai (dB, percentil 10 de 0,2 s) abaixo da mediana dela nos primeiros 80 s
EMPATE = 0.55                                 # custo: dentro disto da melhor é empate, e o projeto sorteia
_PRAZO = threading.local()                    # até quando a chamada de agora pode esperar
_TRAVA = threading.RLock()
_rede_caiu_em = 0.0


class BancoFora(RuntimeError):
    """A faixa não veio (rede, espaço, arquivo que não confere). Quem chama cai na melhor que já está no servidor."""


class RedeLenta(BancoFora):
    pass


def _resta() -> float:
    return getattr(_PRAZO, "fim", time.monotonic() + TEMPO_TOTAL_S) - time.monotonic()


def ligado() -> bool:
    return os.environ.get("EDITOR_BANCO_MUSICAS", "1").strip() != "0" and not os.environ.get("EDITOR_TRILHAS")


# ---------------------------------------------------------------- catálogo
@functools.lru_cache(maxsize=2)
def _catalogo(arq: str, _marca: float) -> dict:
    d = json.loads(pathlib.Path(arq).read_text(encoding="utf-8"))
    base = d["base"]
    if urllib.parse.urlsplit(base).hostname != HOST or not base.startswith("https://"):
        raise ValueError("a base do banco de músicas não é o endereço permitido")
    return {"base": base, "licenca": d["licenca"], "autores": d.get("autores") or {}, "declaracoes": d.get("declaracoes") or "",
            "musicas": {m["id"]: m for m in d["musicas"] if str(m["id"]).startswith(PREFIXO)}}


def catalogo() -> dict:
    """{base, licenca, musicas: {id: ficha crua}}. Arquivo ausente ou ilegível: banco vazio, com aviso no log."""
    try:
        return _catalogo(str(ARQ), ARQ.stat().st_mtime)
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.warning("banco de músicas ilegível (%s): fica o acervo do servidor", e)
        return {"base": "", "licenca": {}, "autores": {}, "declaracoes": "", "musicas": {}}


def do_banco(ident: str | None) -> bool:
    return bool(ident) and str(ident).startswith(PREFIXO) and str(ident) in catalogo()["musicas"]


def chave_de(ident: str) -> str:
    return f"biblioteca/trilhas/{ident}.wav"


def chave_mp3(ident: str) -> str:
    return f"biblioteca/banco/{ident}.mp3"


def _url(m: dict) -> str:
    return catalogo()["base"] + urllib.parse.quote(m["caminho"])


def _licenca(m: dict) -> dict:
    lic, cat = catalogo()["licenca"], catalogo()
    declara = cat["declaracoes"] + m["declaracao"] if m.get("declaracao") else (cat["autores"].get(m["autor"]) or {}).get("declaracao")
    return {"tipo": "livre", "fonte": f"{lic['fonte']} · {m['caminho']}", "autor": m["autor"], "termos_url": lic["termos_url"],
            "atribuicao": lic["atribuicao"], "declaracao_url": declara, "uso_comercial": True}


def ficha(m: dict) -> dict:
    """A música do banco no formato de trilhas.json (o que o resolvedor, o diretor e a troca de música leem), sem estar no servidor."""
    out = {"id": m["id"], "tipo": "trilha", "titulo": m["titulo"], "chave": chave_de(m["id"]), "dur": m["dur"], "ativo": True,
           "licenca": _licenca(m), "origem_url": _url(m), "bpm": m.get("bpm") or 120.0, "bpm_medido": bool(m.get("bpm")),
           "fase": m.get("fase") or 0.0, "clima": m["clima"], "genero": m["genero"], "energia": m["energia"], "lufs": -14.0,
           "etiquetas": list(m.get("etiquetas") or []), "origem": "banco", "autor": m["autor"], "no_servidor": False}
    for k in ("virada", "tom", "compasso", "certeza", "cama"):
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


_NATAL = re.compile(r"\bnatal(?!\s*(?:rn|r n|rio grande)\b)\b|\bnatalin|\bnoel\b|\bceia\b")


def fala_de_natal(*textos) -> bool:
    """O pedido fala em Natal? (a cidade de Natal/RN não conta)."""
    return any(_NATAL.search(re.sub(r"[^a-z0-9 ]+", " ", _limpo(t))) for t in textos if t)


def sem_natal(ids: list[str], trilhas: list[dict], natal: bool) -> tuple[list[str], list[str]]:
    """As músicas pedidas por id, sem as de Natal quando ninguém falou em Natal (a 1a já foi vista na escolha)."""
    de_natal = {t.get("id") for t in trilhas if t.get("genero") == "natal"} if ligado() and not natal else set()
    fora = [i for i in ids if i in de_natal]
    return [i for i in ids if i not in de_natal], [f"a música {i} é de Natal e o pedido não fala em Natal: ficou de fora" for i in fora]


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
    if not ligado() or not primeira or len(ps) < 2 or dt.get("id") or dt.get("ids"):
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


_FORTE = re.compile(r"\b(animad|agitad|agito|festa|explosiv|pesad|intens|rapid|euforic|adrenalina)")
_FRACA = re.compile(r"\b(calm|relax|suave|tranquil|seren|delicad|intimist|homenagem)")


_SO_FORCA = re.compile(r"\b(energia|energetic[oa]|animad[oa]|alta|forte|pra cima|para cima|alto astral|e)\b")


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
    if c_s and s.get("estado") and not _SO_FORCA.sub(" ", so_clima).strip(" ,.;"):      # 23/12: «energia» diz a força, não a música: o clima é o do material
        out["clima"], out["energia"] = None, out["energia"] or 4
    if s.get("estado"):
        out["sob_fala"] = True
        if out["clima"] is None and not out["genero"]:
            out["texto"] = f"{txt} {_limpo(s.get('genero'))}"      # «samba» do assunto vale como a palavra dita pela direção
    if c_s and out["clima"] in (None, c_s):                    # a direção que foi para outro clima manda sozinha
        out["clima"] = c_s
        out["genero"] = out["genero"] or genero_de(s.get("genero")) or genero_de(s.get("instrumentos"))
        if out["bpm"] is None and isinstance(s.get("bpm"), (int, float)):
            out["bpm"] = float(s["bpm"])
    if out["energia"] is None:                                 # «forró animado» e «calma para clínica» dizem a força sem dar número
        out["energia"] = 4 if _FORTE.search(txt) else (2 if _FRACA.search(txt) else None)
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
        longe = 0.9 if p.get("clima") and p["genero"] != "natal" else 2.2   # só o gênero foi dito («sax romântico», «rock»), ou é Natal: ele decide
        c += 0.0 if g == p["genero"] else (0.7 * longe if g in VIZINHOS.get(p["genero"], ()) else longe)
        if g == p["genero"]:
            c += 0.4 * (1 - float(t.get("certeza", 1)))           # entre duas «latinas», a que soa latina sem dúvida
    if any(re.search(r"\b" + re.escape(_limpo(e)) + r"\b", p.get("texto") or "") for e in t.get("etiquetas") or [] if len(e) > 2 and _limpo(e).replace(" ", "_") not in GENEROS):
        c -= 0.6                                                  # «samba», «reggae», «sax», «ukulele»: a palavra exata está na ficha
    if p.get("bpm") and t.get("bpm") and t.get("bpm_medido", True):
        r = min(abs(float(t["bpm"]) * k / p["bpm"] - 1) for k in (0.5, 1.0, 2.0))
        c += min(0.6, max(0.0, r - 0.05) * 2.5)
    if t.get("genero") == "natal" and p.get("genero") != "natal" and not p.get("natal"):
        c += 9.0                                                  # sino de Natal em março entrega que ninguém ouviu a música
    if p.get("sob_fala") and t.get("cama") is not None:         # 23/12: música que some entre uma batida e outra deixa buraco debaixo da fala
        c += min(1.5, 0.15 * max(0.0, -float(t["cama"]) - CAMA_CHEIA_DB)) + (0.0 if t.get("bpm_medido", True) else 0.6)      # sem batida medida o corte não cai no ritmo
    if p.get("par"):
        from motor import musica
        c += 0.0 if musica.razao_de_tempo(p["par"].get("bpm"), t.get("bpm"))[1] else 0.35
        c += 0.0 if musica.combina(p["par"].get("tom"), t.get("tom")) else 0.3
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


def para_catalogo(trilhas: list[dict], semente: str = "", por_clima: int = CATALOGO_POR_CLIMA, *, natal: bool = False) -> tuple[list[dict], str | None]:
    """(trilhas que vão no catálogo do diretor, linha do banco). Sem música do banco: a lista inteira, como antes. Com o banco:
    as do dono, um punhado por clima (muda de projeto para projeto; as de Natal só com `natal`, o pedido falando nisso) e UMA linha dizendo quantas há por clima e gênero e como pedir.
    Despejar as centenas de fichas custaria dezenas de milhares de tokens por direção; a escolha fina é do motor."""
    from motor import biblioteca as B
    banco = [t for t in trilhas if do_banco(t.get("id")) and (natal or t.get("genero") != "natal")]
    if not banco or not ligado():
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
    return urllib.request.build_opener(_SemDesvio).open(urllib.request.Request(url, headers={"User-Agent": "editor/1"}), timeout=max(0.05, min(TEMPO_REDE_S, _resta())))


def _baixar(m: dict, destino: pathlib.Path) -> None:
    """Teto de bytes = o tamanho do arquivo catalogado; teto de tempo; sha256 conferido. Qualquer diferença: nada é usado."""
    n, h = 0, hashlib.sha256()
    with _abrir(_url(m)) as r, destino.open("wb") as f:
        soquete = getattr(getattr(getattr(r, "fp", None), "raw", None), "_sock", None)
        # 22/12 (revisão): `read(n)` só devolve o controle com os n bytes; uma rede que pinga 1 byte por segundo segurava a vez de
        # todo mundo sem o relógio ser olhado. `read1` devolve o que chegou, e o tempo sem resposta encolhe com o prazo.
        while True:
            if (resta := _resta()) <= 0:
                raise RedeLenta("a rede está lenta demais")
            if soquete is not None:
                with contextlib.suppress(OSError):
                    soquete.settimeout(max(0.05, min(TEMPO_REDE_S, resta)))
            if not (b := r.read1(1 << 16)):
                break
            n += len(b)
            if n > m["bytes"]:
                raise BancoFora("arquivo maior que o catalogado")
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
                        "-c:a", "pcm_s16le", str(destino)], capture_output=True, text=True, timeout=max(5.0, _resta()), check=False)
    if r.returncode != 0 or not destino.exists():
        raise BancoFora("a música veio mas não abriu")
    import soundfile as sf
    dur = float(sf.info(str(destino)).duration)
    if abs(dur - m["dur"]) > 0.3:                               # a grade de batidas é a deste áudio; outro tamanho = outra grade
        raise BancoFora(f"a música tem {dur:.1f} s e a ficha diz {m['dur']} s")
    return dur


@contextlib.contextmanager
def _vez(cfg):
    """Uma faixa por vez, entre threads e entre processos (a API e o worker dividem o volume). Espera só até o prazo da chamada."""
    pasta = pathlib.Path(cfg.dados) / "biblioteca"
    pasta.mkdir(parents=True, exist_ok=True)
    if not _TRAVA.acquire(timeout=max(0.0, _resta())):
        raise BancoFora("outra música está chegando agora")
    try:
        with (pasta / ".banco_musicas.trava").open("w") as f:
            while True:
                try:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if _resta() <= 0:
                        raise BancoFora("outra música está chegando agora") from None
                    time.sleep(0.05)
                except (ImportError, OSError):                   # volume sem flock: vale a vez entre threads
                    break
            yield
    finally:
        _TRAVA.release()


def _arm(cfg):
    from motor.provedores import armazenamento_de
    return armazenamento_de(cfg)


def _apagar(arm, *chaves: str) -> None:
    for ch in chaves:
        with contextlib.suppress(Exception):
            if arm.existe(ch):
                arm.apagar(ch)


def _mp3_guardado(arm, m: dict) -> bool:
    """O original já está no servidor, inteiro (mesmo tamanho do catálogo)?"""
    ch = chave_mp3(m["id"])
    try:
        return bool(arm.existe(ch)) and int(arm.tamanho(ch)) == int(m["bytes"])
    except Exception:  # noqa: BLE001 - armazenamento que não responde: trata como ausente
        return False


def trazer(cfg, arm, ident: str, *, de_filme: bool = False, prazo_s: float | None = None) -> dict:
    """A faixa no servidor, com a ficha completa em trilhas.json. Já está lá: devolve a ficha. Com o mp3 guardado não usa a rede.
    `de_filme`: um filme que já existe toca esta música; vale mesmo com o banco desligado ou com a faixa retirada pelo dono (retirar
    é «não use mais», não «estrague o que está pronto»). Levanta BancoFora se não vier, sempre antes de `prazo_s` (TEMPO_TOTAL_S)."""
    from motor import biblioteca as B
    m = catalogo()["musicas"].get(ident)
    if m is None or not (ligado() or de_filme):
        raise BancoFora(f"{ident} não está no banco de músicas")
    antes = getattr(_PRAZO, "fim", None)
    _PRAZO.fim = time.monotonic() + (TEMPO_TOTAL_S if prazo_s is None else float(prazo_s))
    try:
        with _vez(cfg):
            item = next((t for t in B.ler(cfg, "trilha") if t.get("id") == ident), None)
            if item and item.get("ativo") is False and not de_filme:
                raise BancoFora(f"{ident} foi retirada da biblioteca")
            if item and arm.existe(item["chave"]):
                return item
            return _instalar(cfg, arm, m, item, de_filme)
    except (OSError, subprocess.SubprocessError, B.BibliotecaOcupada) as e:
        raise BancoFora(f"não consegui guardar a música ({type(e).__name__})") from e
    finally:
        if antes is None:
            del _PRAZO.fim
        else:
            _PRAZO.fim = antes


def _instalar(cfg, arm, m: dict, item: dict | None, de_filme: bool = False) -> dict:
    """Baixa (se o mp3 não está guardado), nivela, grava mp3, WAV e ficha. Falhou em qualquer ponto: nada fica para trás."""
    global _rede_caiu_em
    from motor import biblioteca as B
    ident, tinha = m["id"], _mp3_guardado(arm, m)
    if not tinha and _rede_caiu_em and time.monotonic() - _rede_caiu_em < DESCANSO_REDE_S:
        raise BancoFora("o endereço das músicas não respondeu há pouco")
    abrir_espaco(cfg, arm, int(m["dur"] * 48000 * 4) + (0 if tinha else m["bytes"]), menos=ident, teto=not de_filme)
    with tempfile.TemporaryDirectory(prefix="banco_", dir=_tmp(cfg)) as d:
        mp3, wav = pathlib.Path(d) / "a.mp3", pathlib.Path(d) / "a.wav"
        if tinha:
            mp3 = pathlib.Path(arm.caminho_local(chave_mp3(ident)))
        else:
            try:
                _baixar(m, mp3)
            except Exception as e:                               # DNS, tempo, 404, 429, arquivo trocado...
                if isinstance(e, BancoFora) and not isinstance(e, RedeLenta):
                    raise
                _rede_caiu_em = time.monotonic()
                raise e if isinstance(e, BancoFora) else BancoFora(f"não consegui baixar a música ({type(e).__name__})") from e
            _rede_caiu_em = 0.0
        dur = _nivelar(mp3, wav, m)
        novo = {**ficha(m), "dur": round(dur, 2), "sha256_origem": m["sha256"], "bytes_wav": int(dur * 48000 * 4), "baixada_em": B._agora()}
        novo.pop("no_servidor")
        novo["licenca"]["registrado_em"] = B._agora()
        if item and item.get("ativo") is False:                  # voltou só para o filme antigo: continua retirada
            novo.update(ativo=False, retirado_em=item.get("retirado_em"))
        try:
            if not tinha:
                arm.gravar(chave_mp3(ident), mp3, mover=True)    # `mover`: a cópia de trabalho vira a definitiva, sem o dobro de disco
            arm.gravar(chave_de(ident), wav, mover=True)
            with B.trava(cfg):
                B._gravar(cfg, "trilha", [t for t in B.ler(cfg, "trilha") if t.get("id") != ident] + [novo])
        except BaseException:
            _apagar(arm, chave_de(ident), *([] if tinha else [chave_mp3(ident)]))
            raise
    log.info("música do banco no servidor: %s (%s, %s)", ident, m["titulo"], m["autor"])
    return novo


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
            quando = float(calendar.timegm(time.strptime(str(i.get("em")), "%Y-%m-%dT%H:%M:%SZ")))
            for x in B._ids_da_anotacao(i):
                out[x] = max(out.get(x, 0.0), quando)
    return out


def abrir_espaco(cfg, arm, precisa: int, agora: float | None = None, menos: str | None = None,
                 teto: bool = True) -> list[str]:
    """Deixa caber mais `precisa` bytes no teto do banco e no volume. Devolve os ids que perderam alguma coisa. Ordem:
    1. o WAV de quem tem o mp3 guardado, do parado há mais tempo ao mais novo (volta sem rede; só o de hoje não sai);
    2. a faixa inteira que não toca em versão entregue e está parada há RECENTE_DIAS (volta a ser só uma ficha do banco).
    Faixa retirada pelo dono e trilha que não é do banco nunca entram na conta. Não coube: BancoFora.
    `teto=False` (a música é de um filme pronto): abre o espaço que der, e só a falta de disco de verdade recusa."""
    import calendar

    from motor import biblioteca as B
    agora = time.time() if agora is None else agora
    uso, entregues = _ultimo_uso(cfg), B.tocadas_em_entregas(cfg)

    def chegou(t) -> float:
        try:
            return float(calendar.timegm(time.strptime(str(t.get("baixada_em")), "%Y-%m-%dT%H:%M:%SZ")))
        except ValueError:
            return agora                                         # sem data confiável: trata como nova (não sai)

    def tam(ch: str) -> int:
        return int(arm.tamanho(ch)) if arm.existe(ch) else 0
    minhas = [t for t in B.ler(cfg, "trilha") if do_banco(t.get("id")) and t.get("origem") == "banco" and t.get("baixada_em")
              and t.get("ativo") is not False and t.get("chave") == chave_de(t["id"])]
    ocupa = {t["id"]: [max(tam(t["chave"]), int(t.get("bytes_wav") or 0)) if arm.existe(t["chave"]) else 0, tam(chave_mp3(t["id"]))] for t in minhas}

    def lido(ch: str) -> float:                                  # `de_volta` marca a hora no arquivo: remontagem de filme antigo em curso
        with contextlib.suppress(Exception):
            return pathlib.Path(arm.caminho_local(ch)).stat().st_mtime
        return 0.0
    mexida = {t["id"]: max(chegou(t), uso.get(t["id"], 0.0)) for t in minhas}
    em_uso = {t["id"] for t in minhas if agora - lido(t["chave"] + USO) < CARENCIA_S}
    fila = sorted((t["id"] for t in minhas if t["id"] != menos), key=mexida.get)

    def falta() -> bool:                                         # o que decide a limpeza: sempre a folga cheia, a montagem precisa dela
        return sum(map(sum, ocupa.values())) + precisa > _teto() or shutil.disk_usage(cfg.dados).free - precisa < FOLGA_LIVRE
    saiu, sumiu = [], []
    for i in fila:
        if falta() and i not in em_uso and ocupa[i][0] and ocupa[i][1] and agora - mexida[i] > CARENCIA_S:
            _apagar(arm, chave_de(i), chave_de(i) + USO)
            ocupa[i][0] = 0
            saiu.append(i)
    for i in fila:
        if falta() and i not in em_uso and sum(ocupa[i]) and i not in entregues and agora - mexida[i] > RECENTE_DIAS * 86400:
            _apagar(arm, chave_de(i), chave_de(i) + USO, chave_mp3(i))
            ocupa[i] = [0, 0]
            sumiu.append(i)
    if sumiu:
        with B.trava(cfg):
            B._gravar(cfg, "trilha", [t for t in B.ler(cfg, "trilha") if t.get("id") not in sumiu or t.get("ativo") is False])
    if saiu or sumiu:
        log.info("banco de músicas: abriu espaço com %s", ", ".join(dict.fromkeys(saiu + sumiu)))
    # filme pronto remontando: limpou o que dava; só a falta de disco de verdade recusa a música dele
    if falta() and (teto or shutil.disk_usage(cfg.dados).free - precisa < FOLGA_VOLTA):
        raise BancoFora("sem espaço para mais uma música no servidor")
    return list(dict.fromkeys(saiu + sumiu))


def garantir(t: dict | None, trilhas: list[dict], escolher_entre, *, cfg=None, arm=None, de_filme: bool = False) -> tuple[dict | None, list[str]]:
    """A trilha escolhida, com o áudio no servidor. Trilha que já estava lá passa direto. Não veio: `escolher_entre(lista)` escolhe de
    novo só entre as que o servidor tem (com o áudio, ou com o mp3 guardado), e o aviso diz o que aconteceu. Nunca levanta."""
    if not t or t.get("no_servidor") is not False:
        return t, []

    def chegou(x: dict, **kw) -> dict:
        item = trazer(cfg, arm, x["id"], de_filme=de_filme, **kw)
        for i, y in enumerate(trilhas):                          # quem lê a mesma lista depois (emendas, rivais) já a vê no servidor
            if y.get("id") == x["id"]:
                trilhas[i] = item
        return item
    try:
        if cfg is None:
            from motor import config
            cfg = config.carregar()
        arm = arm or _arm(cfg)
        return chegou(t), []
    except Exception as e:  # noqa: BLE001 - música que não veio nunca derruba o filme
        motivo = str(e) if isinstance(e, BancoFora) else f"erro {type(e).__name__}"
        log.warning("música %s do banco não veio: %s", t.get("id"), e)
    novo, av = None, []
    for com_mp3 in (True, False):
        aqui = [x for x in trilhas if x.get("id") != t["id"] and (x.get("no_servidor") is not False
                or com_mp3 and arm is not None and do_banco(x.get("id")) and _mp3_guardado(arm, catalogo()["musicas"][x["id"]]))]
        novo, av = escolher_entre(aqui) if aqui else (None, [])
        if not novo or novo.get("no_servidor") is not False:
            break
        try:
            novo = chegou(novo, prazo_s=20)
            break
        except Exception:  # noqa: BLE001 - nem a do mp3 guardado: na volta seguinte só as que já têm o áudio
            novo = None
    return novo, [f"a música escolhida ({t.get('titulo') or t.get('id')}) não chegou ao servidor: {motivo}; "
                  + (f"entrou {novo.get('id')}, a melhor que já estava aqui" if novo else "o filme sai sem música")] + av


def ficha_da_chave(chave: str | None, cfg=None) -> dict | None:
    """A música que um EDL pronto toca, esteja ela ativa, retirada ou fora do servidor (para o filme continuar com ela)."""
    m = re.fullmatch(r"biblioteca/trilhas/([a-z0-9][a-z0-9_-]{0,40})\.wav", str(chave or ""))
    if not m:
        return None
    from motor import biblioteca as B
    from motor import config
    cfg = cfg or config.carregar()
    item = next((t for t in B.ler(cfg, "trilha") if t.get("chave") == chave), None)
    if item is not None and not do_banco(m[1]):
        # 22/12 (revisão): a trilha da casa ou do dono só volta se ainda pode tocar: sem o áudio o filme não montava
        arm = _arm(cfg)
        return item if B.problema_licenca(item.get("licenca")) is None and (arm is None or B._audio_ok(arm, item)) else None
    if item is not None:
        return {**item, "no_servidor": False}
    return ficha(catalogo()["musicas"][m[1]]) if do_banco(m[1]) else None


def de_volta(chave: str, arm, prazo_s: float | None = None) -> bool:
    """Filme pronto cuja faixa saiu por espaço: traz de novo antes de montar (do mp3 guardado, sem rede). True se o áudio está no
    servidor. Vale com o banco desligado e com a faixa retirada: o filme que já existe não muda."""
    m = re.fullmatch(r"biblioteca/trilhas/(" + re.escape(PREFIXO) + r"[a-z0-9_-]{1,38})\.wav", str(chave or ""))
    if not m or not do_banco(m[1]):
        return False
    try:
        from motor import config
        cfg = config.carregar()
        if not (hasattr(arm, "existe") and hasattr(arm, "gravar") and hasattr(arm, "tamanho")):
            arm = _arm(cfg)
        with contextlib.suppress(Exception):                     # alguém vai ler este áudio agora: a limpeza não o tira debaixo da montagem
            arm.gravar(chave + USO, io.BytesIO(b"."))
        if arm.existe(chave):
            return True
        trazer(cfg, arm, m[1], de_filme=True, prazo_s=prazo_s)
        return True
    except Exception as e:  # noqa: BLE001 - quem monta trata a falta do arquivo como sempre tratou
        log.warning("a música %s não voltou: %s", m[1], e)
        return False
