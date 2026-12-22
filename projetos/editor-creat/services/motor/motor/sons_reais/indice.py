"""Índice do banco de sons reais (peça M6): consulta em pt/en sobre as 7.546 gravações dos pacotes Sonniss #GameAudioGDC.

22/12: a parte com OU não aceita mais qualquer palavra. Resultado parcial só fica com cobertura do que importa no pedido e sem
tema errado (`relevancia.py`); a versão 2 do sqlite também separa palavras coladas ("FireCracklingInAWoodstove") e deixa o nome
do fabricante fora do texto procurado.

Porta de `kit-edicao-17-11/sfx-banco/buscar.py` como BIBLIOTECA: devolve dicts, nunca imprime e nunca sai do programa
(o `sys.exit` do script derrubaria a montagem). O dicionário PT e o ranking `bm25(busca, 6.0, 2.0, 3.0, 0.0)` nasceram do
script; a relevância é daqui.

Onde o índice vive:
- em produção o build do Railway só enxerga `projetos/editor-creat`, então o motor leva uma CÓPIA de `indice.jsonl.gz`
  (2,7 MB, só metadados, nenhum áudio) ao lado deste arquivo. Na primeira consulta ele monta
  `<dados>/cache/sons_reais/indice.sqlite` com ele e com o `cc0.json` (gravações CC0 do archive.org que o banco da Sonniss não
  tem, com a ficha de licença de cada uma), só com as linhas `principal=1` (espelhos ficam fora), a mesma tabela `sons` e o
  FTS5 `busca`. Grava num temporário e troca com `os.replace` (motor e worker dividem o volume). O sha256 do jsonl fica em
  `meta`; se a cópia mudar, o sqlite é refeito;
- `EDITOR_SFX_BANCO=<caminho.sqlite>` passa por cima (o índice do kit, em desenvolvimento).
Índice ausente, sem FTS5 ou corrompido levanta `IndiceIndisponivel`; quem chama transforma em aviso.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import pathlib
import re
import sqlite3
import threading

from motor.sons_reais import relevancia as RV

JSONL = pathlib.Path(__file__).with_name("indice.jsonl.gz")
CC0 = "cc0.json"                      # ao lado do jsonl: gravações CC0 que completam o banco (ids a partir de 900001)
VERSAO_INDICE = "3"
COLUNAS = ("id", "item", "pacote", "principal", "biblioteca", "nome", "caminho", "caminho_wav", "caminho_flac", "tam_wav", "tam_flac",
           "dur_s", "canais", "item_flac", "url_wav", "url_flac", "categorias", "risco_voz", "md5_wav", "md5_flac")
RANKING = "bm25(busca, 6.0, 2.0, 3.0, 0.0)"
RECALL = 600                          # quantas linhas o OU traz para a relevância filtrar
_TRAVA = threading.Lock()
_VISTO: dict = {}                     # (jsonl, tamanho, mtime) -> sha256 (o jsonl não é relido a cada consulta)


class IndiceIndisponivel(Exception):
    """Sem índice utilizável (arquivo ausente, sem FTS5, corrompido). Vira aviso; o filme sai sem sons reais."""


# dicionário pt -> en do buscar.py (cada entrada vira um grupo OU; grupos são ligados por E)
PT = {
    "agua": ["water"], "aguas": ["water"], "rio": ["river", "stream", "creek"], "riacho": ["stream", "creek", "brook"],
    "corrego": ["stream", "creek", "brook"], "cachoeira": ["waterfall", "cascade"], "queda": ["waterfall", "falls"],
    "respingo": ["splash", "drip"], "gota": ["drip", "drop"], "gotas": ["drip", "drop"], "poco": ["well", "pond", "cistern"],
    "lago": ["lake", "pond"], "mar": ["ocean", "sea", "waves"], "onda": ["waves", "wave"], "ondas": ["waves", "wave"],
    "passando": ["pass*", "flow*", "flowing"], "corrente": ["flowing", "stream", "running"], "correndo": ["running", "flowing"],
    "chuva": ["rain"], "chuvisco": ["drizzle", "rain"], "trovao": ["thunder"], "raio": ["lightning", "thunder"], "tempestade": ["storm"],
    "pisada": ["footstep*", "step*"], "pisadas": ["footstep*", "step*"], "passos": ["footstep*", "steps"], "passo": ["footstep*", "step"],
    "andando": ["walking", "walk"], "correr": ["running", "run"], "caminhando": ["walking", "walk"],
    "terra": ["dirt", "soil", "earth", "ground"], "barro": ["mud"], "lama": ["mud"], "areia": ["sand"], "cascalho": ["gravel"],
    "pedra": ["stone", "rock"], "pedras": ["stones", "rocks"], "neve": ["snow"], "grama": ["grass"], "capim": ["grass", "reeds"],
    "mato": ["grass", "brush", "bush*", "undergrowth", "foliage"], "folha": ["leaf", "leaves", "foliage"], "folhas": ["leaves", "leaf", "foliage"],
    "seca": ["dry"], "secas": ["dry"], "seco": ["dry"], "galho": ["branch*", "twig*", "stick*"], "galhos": ["branch*", "twig*", "stick*"],
    "samambaia": ["fern*", "foliage", "bush*"], "arvore": ["tree*"], "arvores": ["tree*"], "copa": ["canopy", "tree*", "leaves"],
    "eucalipto": ["eucalyptus", "forest", "tree*"], "floresta": ["forest", "jungle", "woods"], "mata": ["forest", "woods", "jungle"],
    "selva": ["jungle", "rainforest"], "natureza": ["nature", "forest"], "campo": ["field", "meadow", "countryside"],
    "vento": ["wind", "breeze", "gust*"], "brisa": ["breeze", "wind"], "rajada": ["gust*", "wind"],
    "passaro": ["bird*"], "passaros": ["bird*"], "ave": ["bird*"], "aves": ["bird*"], "tropical": ["tropical", "jungle", "rainforest", "thailand", "vietnam", "brazil"],
    "cigarra": ["cicada*"], "cigarras": ["cicada*"], "grilo": ["cricket*"], "grilos": ["cricket*"], "inseto": ["insect*"], "insetos": ["insect*"],
    "sapo": ["frog*"], "sapos": ["frog*"], "noite": ["night"], "manha": ["morning", "dawn"], "dia": ["day", "daytime"], "tarde": ["afternoon", "evening"],
    "ambiente": ["ambience", "ambient", "atmos*", "amb"], "ambiencia": ["ambience", "atmos*"],
    "carro": ["car", "vehicle"], "carros": ["car", "vehicle"], "porta": ["door"], "portas": ["door"], "malas": ["trunk", "tailgate", "hatch*"],
    "porta-malas": ["trunk", "tailgate", "hatch*"], "portamalas": ["trunk", "tailgate", "hatch*"], "tampa": ["lid", "trunk", "tailgate", "hatch*"],
    "traseira": ["rear", "trunk", "tailgate"], "abrindo": ["open*"], "abre": ["open*"], "abrir": ["open*"], "fechando": ["clos*"], "fecha": ["clos*"], "fechar": ["clos*"],
    "batendo": ["slam*", "close"], "cinto": ["seatbelt", "seat", "belt", "buckle*"], "fivela": ["buckle*"], "motor": ["engine", "motor"],
    "interior": ["interior", "int", "inside", "cabin"], "dentro": ["interior", "int", "inside", "cabin"], "fora": ["exterior", "ext", "outside"],
    "pneu": ["tire", "tyre"], "estrada": ["road", "dirt", "gravel"], "buzina": ["horn"], "moto": ["motorcycle", "motorbike"], "caminhao": ["truck"], "onibus": ["bus"],
    "vidro": ["glass"], "correr_porta": ["sliding"], "deslizando": ["slid*", "slide"], "tranca": ["lock*"], "trava": ["lock*"], "chave": ["key*"], "macaneta": ["handle*", "knob"],
    "whoosh": ["whoosh*", "swoosh*", "swish*"], "passagem": ["pass*", "whoosh*", "swish*"], "varada": ["swish*", "whoosh*"], "vara": ["rod", "pole", "stick", "swish*"],
    "tecido": ["cloth*", "fabric*"], "roupa": ["cloth*", "garment*", "fabric*"], "couro": ["leather"], "impacto": ["impact*", "hit*"], "pancada": ["hit*", "impact*", "thud*", "punch*"],
    "grave": ["low", "deep", "sub"], "baque": ["thud*", "impact*"], "explosao": ["explosion*", "blast*"], "subida": ["riser", "rise", "rising", "build*"],
    "riser": ["riser", "rising", "build*"], "transicao": ["transition*", "whoosh*", "sweep*", "riser", "impact*"], "cinema": ["cinematic", "trailer", "impact*", "whoosh*"],
    "cinematografico": ["cinematic", "trailer"], "fogo": ["fire", "flame", "campfire"], "fogueira": ["campfire", "fire", "bonfire"], "multidao": ["crowd"], "cidade": ["city", "urban", "street"],
    "rua": ["street", "road"], "trafego": ["traffic"], "sino": ["bell"], "campainha": ["doorbell", "bell"], "vozes": ["voice*", "voices"], "madeira": ["wood*"], "metal": ["metal*"],
    "pequena": ["small"], "pequeno": ["small"], "grande": ["large", "big"], "forte": ["heavy", "strong", "loud"], "fraco": ["light", "soft", "gentle"], "suave": ["soft", "gentle", "light"],
    "perto": ["close", "near"], "longe": ["distant", "far"], "distante": ["distant", "far"], "estereo": ["stereo"], "lento": ["slow"], "rapido": ["fast", "quick"],
    # comércio local e casa (22/12)
    "faca": ["knife"], "facas": ["knife"], "afiando": ["sharpen*"], "afiar": ["sharpen*"], "cortando": ["cut*", "chop*", "slic*"], "cortar": ["cut*", "chop*", "slic*"],
    "picando": ["chop*", "slic*"], "tabua": ["board"], "carne": ["meat", "steak", "beef"], "bife": ["steak", "meat"], "hamburguer": ["burger"], "chiando": ["sizzl*"],
    "fritando": ["fry*", "sizzl*"], "fritura": ["fry*", "sizzl*"], "frigideira": ["pan"], "grelha": ["grill"], "churrasco": ["grill", "barbecue"], "brasa": ["ember*", "campfire", "firewood"],
    "carvao": ["charcoal"], "estalando": ["crackl*"], "sal": ["salt"], "pimenta": ["pepper"], "tempero": ["spice*", "seasoning"], "moedor": ["grinder"], "moendo": ["grind*"],
    "farinha": ["flour"], "acucar": ["sugar"], "arroz": ["rice"], "graos": ["grain*", "beans"], "feijao": ["beans"], "legume": ["vegetable*"], "legumes": ["vegetable*"],
    "cenoura": ["carrot*"], "alface": ["lettuce"], "repolho": ["cabbage"], "cebola": ["onion*"], "tomate": ["tomato*"], "fruta": ["fruit*"], "macafruta": ["apple*"], "chabebida": ["tea"], "loucaprato": ["dishes", "crockery"], "bebenenem": ["baby"], "metrotrem": ["subway", "metro"], "paferramenta": ["shovel"], "caixaregistro": ["register"], "laranja": ["orange"],
    "fervendo": ["boil*"], "panela": ["pot", "pan", "saucepan"], "panelas": ["pots", "pans"], "forno": ["oven"], "microondas": ["microwave"], "liquidificador": ["blender"],
    "batedeira": ["mixer"], "garrafa": ["bottle"], "garrafas": ["bottle*"], "rolha": ["cork"], "lata": ["can"], "latas": ["can", "cans"], "cerveja": ["beer"], "vinho": ["wine"],
    "refrigerante": ["soda", "cola"], "champanhe": ["champagne"], "servindo": ["pour*"], "despejando": ["pour*"], "copo": ["glass", "cup"], "copos": ["glasses", "glass"], "gelo": ["ice"],
    "taca": ["glass"], "tacas": ["glasses", "glass"], "brinde": ["clink*", "cheers"], "talheres": ["cutlery", "silverware"], "garfo": ["fork"], "colher": ["spoon"],
    "prato": ["plate"], "pratos": ["plates", "plate", "dishes"], "xicara": ["cup"], "cafe": ["coffee", "espresso"], "expresso": ["espresso"], "pao": ["bread"], "papel": ["paper"],
    "sacola": ["bag"], "saco": ["bag"], "plastico": ["plastic"], "plastica": ["plastic"], "caixa": ["box"], "papelao": ["cardboard"], "embalagem": ["packag*", "wrapper"],
    "fita": ["tape"], "adesiva": ["duct", "masking", "shipping"], "registradora": ["register"], "moeda": ["coin*"], "moedas": ["coin*"], "dinheiro": ["money", "cash"], "leitor": ["scanner"],
    "carrinho": ["cart", "trolley"], "compras": ["shopping"], "geladeira": ["fridge", "refrigerator"], "gaveta": ["drawer"], "armario": ["cupboard", "cabinet"], "torneira": ["faucet", "tap"],
    "pia": ["sink"], "chuveiro": ["shower"], "tesoura": ["scissor*"], "secador": ["dryer"], "cabelo": ["hair"], "barbear": ["shav*", "razor"], "furadeira": ["drill*"],
    "martelo": ["hammer*"], "prego": ["nail*"], "serra": ["saw"], "parafusadeira": ["screwdriver"], "solda": ["weld*"], "vassoura": ["broom"], "aspirador": ["vacuum"], "borrifador": ["spray"],
    "ziper": ["zipper"], "costura": ["sewing"], "teclado": ["keyboard"], "digitando": ["typing", "keyboard"], "impressora": ["printer"], "telefone": ["telephone", "phone"], "celular": ["cellphone", "smartphone", "phone"],
    "notificacao": ["notification"], "relogio": ["clock"], "aplauso": ["applause", "clapping"], "aplausos": ["applause", "clapping"], "palmas": ["applause", "clapping"], "cachorro": ["dog"],
    "latindo": ["bark*"], "gato": ["cat"], "galo": ["rooster"], "vaca": ["cow"], "cavalo": ["horse"], "abelha": ["bee*"], "bicicleta": ["bicycle", "bike"], "trator": ["tractor"], "trem": ["train"],
    "fogos": ["firework*"], "foguete": ["firecracker", "firework*"], "balao": ["balloon*"], "praia": ["beach", "ocean", "surf"], "piscina": ["pool"], "fonte": ["fountain"], "quintal": ["backyard"],
    "motosserra": ["chainsaw"], "escada": ["ladder", "stairs"], "guarda-chuva": ["umbrella"], "violao": ["guitar"], "cha": ["tea"], "grampeador": ["stapler"],
    "obra": ["construction"], "oficina": ["workshop", "garage"], "cozinha": ["kitchen"], "loja": ["shop", "store"], "mercado": ["market", "supermarket"], "supermercado": ["supermarket"],
    "cortina": ["curtain*"], "caneta": ["pen"], "lapis": ["pencil"], "livro": ["book"], "pagina": ["page*"], "coracao": ["heart*"], "elevador": ["elevator"],
    "de": None, "da": None, "do": None, "na": None, "no": None, "em": None, "um": None, "uma": None, "e": None, "com": None, "para": None, "a": None, "o": None, "as": None, "os": None,
}
STOP = {k for k, v in PT.items() if v is None}


sem_acento = RV.sem_acento
_LIGA_PT = frozenset("sendo ao aos sobre pelo pela pelos pelas seu sua que se uns umas numa num dentro bem muito mais".split())
_MESMAS = frozenset("skate spray laptop notebook freezer shopping velcro video show surf motor metal hotel radio piano drone whoosh riser foley".split())     # iguais nas duas línguas


def montar_consulta(q: str, lingua: str | None = None) -> list[list[str]]:
    """Texto -> grupos de termos FTS (cada palavra pt vira o seu grupo em inglês; palavra desconhecida de 5+ letras vira
    prefixo; a forma inglesa cai na raiz: sizzling, sizzle e sizzles acham a mesma gravação).
    lingua="pt": texto em português. Palavra que o dicionário não traduz esvazia a consulta: procurar "manga" ou "salto" num banco em
    inglês acha outra coisa."""
    grupos = []
    for t in re.findall(r"[a-z0-9\*\-]+", RV.distinguir(q or "")):
        if t in STOP or (lingua == "pt" and t in _LIGA_PT):
            continue
        if t in PT and PT[t]:
            termos = list(PT[t])
        elif lingua == "pt" and t not in RV.GENERICAS and t not in RV.QUALIDADES and t not in _MESMAS:
            return []
        else:
            termos = [RV.raiz(t.replace("-", ""))]
        g = []
        for x in termos:
            x = x.replace('"', "")
            if not x.strip("*"):
                continue
            g.append('"%s"*' % x[:-1] if x.endswith("*") else '"%s"' % x)
        if g:
            grupos.append(g)
    return grupos


def fts_expr(grupos: list[list[str]], modo: str) -> str:
    if not grupos:
        return ""
    junta = " AND " if modo == "and" else " OR "
    return junta.join("(" + " OR ".join(g) + ")" for g in grupos)


# ---------------------------------------------------------------- onde fica o sqlite
def _dados(cfg) -> pathlib.Path:
    """Pasta de dados: a da Config (ou do SimpleNamespace de teste); sem cfg (resolvedor), a mesma regra da Config."""
    d = getattr(cfg, "dados", None) if cfg is not None else None
    if d:
        return pathlib.Path(d)
    from motor import config
    return pathlib.Path(os.environ.get("EDITOR_DADOS", "").strip() or str(config.RAIZ_REPO / "dados"))


def pasta_cache(cfg) -> pathlib.Path:
    return _dados(cfg) / "cache" / "sons_reais"


def caminho_banco(cfg) -> tuple[pathlib.Path, bool]:
    """(caminho do sqlite, é o do kit por variável de ambiente?)."""
    manual = (getattr(cfg, "sfx_banco", None) if cfg is not None else None) or os.environ.get("EDITOR_SFX_BANCO", "").strip()
    if manual:
        return pathlib.Path(manual), True
    return pasta_cache(cfg) / "indice.sqlite", False


def _sha256(p: pathlib.Path) -> str:
    st = p.stat()
    k = (str(p), st.st_size, st.st_mtime_ns)
    if k not in _VISTO:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        _VISTO[k] = h.hexdigest()
    return _VISTO[k]


def _sha_fontes(jsonl: pathlib.Path) -> str:
    """A impressão digital do que monta o índice: o jsonl e, se houver, o cc0.json ao lado dele."""
    extra = pathlib.Path(jsonl).with_name(CC0)
    return _sha256(jsonl) + (f"+{_sha256(extra)[:16]}" if extra.exists() else "")


def _som_cc0(id_banco: int, jsonl: pathlib.Path | None) -> tuple[dict, dict] | None:
    p = pathlib.Path(jsonl or JSONL).with_name(CC0)
    if int(id_banco) < 900001 or not p.exists():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    s = next((x for x in d["sons"] if x["id"] == int(id_banco)), None)
    return (d, s) if s else None


def ficha_cc0(id_banco: int, jsonl: pathlib.Path | None = None) -> dict | None:
    """{licenca, licenca_url, autor, pagina} de uma gravação CC0; None = é da Sonniss."""
    a = _som_cc0(id_banco, jsonl)
    return {"licenca": a[0]["licenca"], **a[0]["itens"][a[1]["item"]]} if a else None


def sha256_cc0(id_banco: int, jsonl: pathlib.Path | None = None) -> str | None:
    """SHA-256 do WAV inteiro, da ficha CC0; None = o índice da Sonniss só tem MD5."""
    a = _som_cc0(id_banco, jsonl)
    return a[1]["sha256"] if a else None


def _linha(j: dict) -> tuple:
    cats = j.get("categorias") or []
    cats = " ".join(cats) if isinstance(cats, list) else str(cats)
    v = {**j, "categorias": cats, "risco_voz": 1 if j.get("risco_voz") else 0, "canais": j.get("canais") or "",
         "principal": 1 if j.get("principal") else 0}
    return tuple(v.get(c) for c in COLUNAS)


def montar(jsonl: pathlib.Path, destino: pathlib.Path) -> dict:
    """jsonl.gz -> sqlite (só principal=1), num temporário trocado de uma vez (os.replace). Devolve {linhas, sha256}."""
    jsonl, destino = pathlib.Path(jsonl), pathlib.Path(destino)
    if not jsonl.exists():
        raise IndiceIndisponivel(f"índice de sons reais ausente ({jsonl.name})")
    sha = _sha_fontes(jsonl)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_name(f".{destino.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.unlink(missing_ok=True)
    n = 0
    try:
        con = sqlite3.connect(str(tmp))
        try:
            con.execute("CREATE TABLE sons(id INTEGER PRIMARY KEY, item TEXT, pacote TEXT, principal INTEGER, biblioteca TEXT, nome TEXT, "
                        "caminho TEXT, caminho_wav TEXT, caminho_flac TEXT, tam_wav INTEGER, tam_flac INTEGER, dur_s REAL, canais TEXT, "
                        "item_flac TEXT, url_wav TEXT, url_flac TEXT, categorias TEXT, risco_voz INTEGER, md5_wav TEXT, md5_flac TEXT)")
            try:
                con.execute("CREATE VIRTUAL TABLE busca USING fts5(nome, biblioteca, categorias, pacote, tokenize='unicode61 remove_diacritics 2')")
            except sqlite3.OperationalError as e:
                raise IndiceIndisponivel(f"este Python não tem FTS5 ({e})") from e
            con.execute("CREATE TABLE meta(chave TEXT PRIMARY KEY, valor TEXT)")
            lote = []
            with gzip.open(jsonl, "rt", encoding="utf-8") as f:
                for linha in f:
                    if not linha.strip():
                        continue
                    j = json.loads(linha)
                    if not j.get("principal"):
                        continue
                    lote.append(_linha(j))
                    if len(lote) >= 2000:
                        _inserir(con, lote)
                        n += len(lote)
                        lote = []
            if jsonl.with_name(CC0).exists():
                lote += [_linha(x) for x in json.loads(jsonl.with_name(CC0).read_text(encoding="utf-8"))["sons"]]
            _inserir(con, lote)
            n += len(lote)
            con.executemany("INSERT INTO meta VALUES (?,?)", [("fonte_sha256", sha), ("versao", VERSAO_INDICE), ("linhas", str(n)), ("fts5", "1")])
            con.commit()
        finally:
            con.close()
        os.replace(tmp, destino)
    except (OSError, ValueError, sqlite3.DatabaseError, EOFError) as e:
        tmp.unlink(missing_ok=True)
        raise IndiceIndisponivel(f"não consegui montar o índice de sons reais ({type(e).__name__}: {e})") from e
    finally:
        tmp.unlink(missing_ok=True)
    return {"linhas": n, "sha256": sha}


def _inserir(con, lote: list[tuple]) -> None:
    if not lote:
        return
    con.executemany(f"INSERT INTO sons({','.join(COLUNAS)}) VALUES ({','.join('?' * len(COLUNAS))})", lote)
    con.executemany("INSERT INTO busca(rowid, nome, biblioteca, categorias, pacote) VALUES (?,?,?,?,?)",
                    [(r[0], _colado(r[5]), _colado(RV.titulo_biblioteca(r[4])), r[16] or "", r[2] or "") for r in lote])


def _colado(t: str | None) -> str:
    """O texto como veio + as palavras coladas separadas, só quando muda alguma coisa."""
    t = t or ""
    s = RV.separar(t)
    return t if s.lower() == re.sub(r"[^0-9A-Za-zÀ-ÿ]+", " ", t).strip().lower() else f"{t} {s}"


def _meta(p: pathlib.Path) -> dict:
    try:
        con = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        try:
            return dict(con.execute("SELECT chave, valor FROM meta").fetchall())
        finally:
            con.close()
    except sqlite3.DatabaseError:
        return {}


def abrir(cfg=None, jsonl: pathlib.Path | None = None) -> sqlite3.Connection:
    """Conexão SÓ DE LEITURA ao índice, montando/refazendo o sqlite do cache quando preciso."""
    p, manual = caminho_banco(cfg)
    if not manual:
        fonte = pathlib.Path(jsonl or JSONL)
        if not fonte.exists():
            raise IndiceIndisponivel(f"índice de sons reais ausente ({fonte.name})")
        with _TRAVA:
            try:
                sha = _sha_fontes(fonte)
                m = _meta(p) if p.exists() else {}
                if m.get("fonte_sha256") != sha or m.get("versao") != VERSAO_INDICE:
                    montar(fonte, p)
            except OSError as e:                   # sem permissão, disco cheio: vira aviso, nunca derruba o EDL
                raise IndiceIndisponivel(f"não consegui ler o índice de sons reais ({type(e).__name__}: {e})") from e
    if not p.exists():
        raise IndiceIndisponivel(f"índice de sons reais não encontrado em {p.name}")
    try:
        con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, check_same_thread=False)
        con.row_factory = sqlite3.Row
        con.execute("SELECT count(*) FROM sons").fetchone()
        con.execute("SELECT rowid FROM busca WHERE busca MATCH ? LIMIT 1", ('"water"',)).fetchall()
    except sqlite3.DatabaseError as e:
        raise IndiceIndisponivel(f"índice de sons reais ilegível ({type(e).__name__}: {e})") from e
    return con


# ---------------------------------------------------------------- consulta
def buscar(con: sqlite3.Connection, consulta: str, *, filtros: list[str] | None = None, params: list | None = None,
           limite: int = 60, lingua: str | None = None) -> list[dict]:
    """Gravações que SÃO o que foi pedido, da melhor para a pior; [] quando nenhuma é (nunca uma parecida pela palavra genérica).

    As palavras genéricas saem da consulta; quem tem todas as que importam vem primeiro (`modo` "and"); o parcial ("or") só
    entra com a cobertura de `relevancia` e nenhum resultado pode ser de tema errado (gore, criatura, videogame...).
    Cada resultado é um dict da tabela `sons` + `pontos` (bm25: quanto MENOR, melhor) + `modo` + `cobertura`.
    Filtros extras entram como SQL PARAMETRIZADO (`s.dur_s >= ?` + params): nada de texto do pedido no SQL."""
    grupos = montar_consulta(consulta, lingua)
    pesos = [RV.peso(g) for g in grupos]
    nucleo = [g for g, p in zip(grupos, pesos) if p >= 1.0]
    if not nucleo:
        return []
    onde = " AND ".join(["s.principal=1"] + list(filtros or []))
    lugar = RV.pede_lugar(consulta)
    vistos, out = set(), []
    for modo in ("and", "or"):
        sql = (f"SELECT s.*, {RANKING} AS pontos FROM busca JOIN sons s ON s.id=busca.rowid WHERE busca MATCH ? AND {onde} "
               f"ORDER BY pontos, s.id LIMIT ?")
        try:
            linhas = con.execute(sql, [fts_expr(nucleo, modo)] + list(params or []) + [max(RECALL, int(limite))]).fetchall()
        except sqlite3.OperationalError as e:
            raise IndiceIndisponivel(f"consulta inválida no índice ({e})") from e
        achou = []
        for r in linhas:
            if r["id"] in vistos:
                continue
            d = dict(r)
            cob, serve = RV.cobertura(grupos, d, pesos)
            if not serve or RV.tema_errado(d, consulta) or (lugar and not RV.parece_lugar(d)):
                continue
            vistos.add(r["id"])
            achou.append({**d, "modo": "and" if cob >= 1.0 else "or", "cobertura": cob})
        achou.sort(key=lambda d: (-round(d["cobertura"], 2), d["pontos"], d["id"]))
        out += achou
        if len(out) >= limite or len(nucleo) == 1:
            break
    return out[:limite]


def info(con: sqlite3.Connection, id_banco: int) -> dict | None:
    r = con.execute("SELECT * FROM sons WHERE id=?", (int(id_banco),)).fetchone()
    return dict(r) if r else None
