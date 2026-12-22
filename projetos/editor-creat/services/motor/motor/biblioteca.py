"""BIBLIOTECA da casa: trilhas e efeitos sonoros com licença registrada (fila do dono, item E).

Regra: nada toca num filme sem licença registrada que permita uso comercial (vídeo de cliente e anúncio).
- `<dados>/biblioteca/trilhas.json` e `sfx.json`: um item por som, com a ficha da licença (tipo, fonte, autor, link dos
  termos, atribuição, quem registrou e quando). O áudio fica no armazenamento em `biblioteca/{trilhas,sfx}/<id>.wav`
  (no volume do servidor; o backup leva as fichas, não o áudio).
- Entrada por link (Dropbox ou Drive, como o material): baixa, converte para WAV 48 kHz, mede duração e, na trilha,
  o andamento (BPM) e a fase da batida, que o resolvedor usa para cortar na batida.
- `trilhas_validas()` é o que o diretor e o resolvedor enxergam: só item ativo, com licença válida e áudio presente.
  Efeito sonoro com o nome que o modelo pede (abre, chip, cta, embaralha, impacto, risco…) substitui o sintético.
"""
from __future__ import annotations

import contextlib
import json
import os
import pathlib
import re
import subprocess
import tempfile
import threading
import time

import numpy as np

TIPOS_LICENCA = {"propria": "gravada ou composta pela creat.MTT", "comprada": "biblioteca paga (Artlist, Epidemic, Musicbed…)",
                 "gerada_ia": "gerada por IA em plano que permite uso comercial", "livre": "livre de direitos (CC0, licença Pixabay…)"}
NOMES_SFX = ("abre", "chip", "cta", "embaralha", "impacto", "risco", "whoosh_curto", "hit_boom_grave")
ID_OK = re.compile(r"^[a-z0-9][a-z0-9_-]{1,40}$")
SR = 48000
_TRAVA = threading.RLock()
_NA_TRAVA = threading.local()
ESPERA_TRAVA_S = 30.0


class BibliotecaOcupada(RuntimeError):
    """Outro processo segurou o índice da biblioteca além do prazo. Quem chamou tenta de novo; nada foi gravado."""


@contextlib.contextmanager
def trava(cfg, espera_s: float | None = None):
    """22/12 (revisão): UM dono por vez de todo ler-alterar-gravar da biblioteca, entre threads E entre processos. A API e o worker
    são processos diferentes sobre o mesmo volume: com a trava só de thread, a trilha que o dono retirava pela tela voltava quando
    o worker gravava a lista que tinha lido antes. Reentrante na mesma thread; com prazo, para ninguém ficar parado para sempre."""
    fim = time.monotonic() + (ESPERA_TRAVA_S if espera_s is None else float(espera_s))
    if not _TRAVA.acquire(timeout=max(0.0, fim - time.monotonic())):
        raise BibliotecaOcupada("a biblioteca está ocupada; tente de novo em instantes")
    arq = None
    try:
        _NA_TRAVA.n = getattr(_NA_TRAVA, "n", 0) + 1
        if _NA_TRAVA.n == 1:
            try:
                import fcntl
                _raiz(cfg).mkdir(parents=True, exist_ok=True)
                arq = (_raiz(cfg) / ".trava").open("w")
            except (ImportError, OSError):                       # volume sem flock: vale a trava de thread, como antes
                arq = None
            while arq is not None:
                try:
                    fcntl.flock(arq, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= fim:
                        raise BibliotecaOcupada("a biblioteca está ocupada; tente de novo em instantes") from None
                    time.sleep(0.05)
                except OSError:
                    break
        yield
    finally:
        _NA_TRAVA.n -= 1
        if arq is not None:
            arq.close()                                          # fechar solta o flock
        _TRAVA.release()


def _agora() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _raiz(cfg) -> pathlib.Path:
    return pathlib.Path(cfg.dados) / "biblioteca"


# 15/12 (onda 3): uma ficha por tipo do acervo grande. Antes era "trilha ou sfx" e qualquer outro tipo caía em sfx.json em
# silêncio; agora tipo desconhecido é erro (lut no arquivo de efeitos sonoros viraria som quebrado na montagem).
ARQUIVOS_TIPO = {"trilha": "trilhas.json", "sfx": "sfx.json", "lut": "luts.json", "textura": "texturas.json",
                 "legenda": "legendas.json", "broll": "brolls.json"}


def _arq(cfg, tipo: str) -> pathlib.Path:
    if tipo not in ARQUIVOS_TIPO:
        raise ValueError(f"tipo de acervo desconhecido: {tipo!r}")
    return _raiz(cfg) / ARQUIVOS_TIPO[tipo]


def ler(cfg, tipo: str) -> list[dict]:
    try:
        d = json.loads(_arq(cfg, tipo).read_text(encoding="utf-8"))
        return d if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _gravar(cfg, tipo: str, itens: list[dict]) -> None:
    arq = _arq(cfg, tipo)
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_name(arq.name + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(itens, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, arq)


def problema_licenca(lic: dict | None) -> str | None:
    """None se a licença permite usar em vídeo de cliente; senão, o motivo (em pt-BR)."""
    if not isinstance(lic, dict):
        return "sem licença registrada"
    if lic.get("tipo") not in TIPOS_LICENCA:
        return "tipo de licença desconhecido"
    if not str(lic.get("fonte") or "").strip():
        return "falta dizer de onde veio (fonte)"
    if lic.get("uso_comercial") is not True:
        return "licença não confirmada para uso comercial"
    return None


# 17/12 (frente de tempo): no R2 cada `existe` é um HEAD (~0,1 s); a lista de trilhas e do acervo é conferida várias vezes
# por direção (trilhas do resolvedor, caixa de ferramentas, troca de música). O SIM fica guardado por EXISTE_TTL_S; o NÃO é
# sempre perguntado de novo (arquivo que acabou de subir entra na hora). Armazenamento local não usa o cache (stat é barato).
EXISTE_TTL_S = 600
_EXISTE: dict = {}


def _remoto(arm) -> str | None:
    for o in (arm, getattr(arm, "provedor", None)):
        if o is not None and getattr(o, "s3", None) is not None:
            return str(getattr(o, "bucket", "") or id(o))
    return None


def _audio_ok(arm, item: dict) -> bool:
    try:
        if not item.get("chave") or arm is None:
            return False
        rem = _remoto(arm)
        if rem is None:
            return arm.existe(item["chave"])
        k = (rem, item["chave"])
        t = _EXISTE.get(k)
        if t is not None and time.monotonic() - t < EXISTE_TTL_S:
            return True
        ok = arm.existe(item["chave"])
        if ok:
            if len(_EXISTE) > 5000:
                _EXISTE.clear()
            _EXISTE[k] = time.monotonic()
        return ok
    except Exception:  # noqa: BLE001
        return False


def trilhas_validas(cfg, arm=None) -> tuple[list[dict], list[str]]:
    """(trilhas que podem tocar, avisos do que ficou de fora). Item antigo sem licença fica de fora."""
    ok, fora = [], []
    for t in ler(cfg, "trilha"):
        if t.get("ativo") is False:
            continue
        prob = problema_licenca(t.get("licenca"))
        if prob:
            fora.append(f"trilha {t.get('id')}: {prob}")
        elif arm is not None and not _audio_ok(arm, t):
            fora.append(f"trilha {t.get('id')}: áudio não encontrado")
        else:
            ok.append(t)
    return ok, fora


def trilhas_disponiveis(cfg, arm=None) -> tuple[list[dict], list[str]]:
    """22/12: as que já estão no servidor (`trilhas_validas`) e as do banco de músicas gravadas (motor/acervo_musicas.py), que só são
    baixadas quando escolhidas. Faixa do banco que saiu por espaço não é aviso de áudio perdido: ela volta a ser ficha do banco."""
    from motor import acervo_musicas as AM
    ok, fora = trilhas_validas(cfg, arm)
    if not AM.ligado():                                         # desligado: nem as do banco que já estavam baixadas entram em filme novo
        return [t for t in ok if not AM.do_banco(t.get("id"))], [f for f in fora if not f.startswith(f"trilha {AM.PREFIXO}")]
    return AM.juntar(ok, ler(cfg, "trilha")), [f for f in fora if not f.startswith(f"trilha {AM.PREFIXO}")]


def pasta_sfx(cfg) -> pathlib.Path:
    """Onde a montagem procura `<nome>.wav` licenciado (montagem/trilha.som olha `<pasta>/sfx/<nome>.wav`)."""
    return pathlib.Path(cfg.dados) / "armazenamento" / "biblioteca"


# ---------------------------------------------------------------- medição
def ler_wav(p: pathlib.Path) -> tuple[np.ndarray, int]:
    import soundfile as sf
    x, sr = sf.read(str(p), dtype="float32", always_2d=True)
    return x.mean(axis=1), sr


def andamento(x: np.ndarray, sr: int) -> tuple[float | None, float]:
    """(BPM, fase em s da 1ª batida) pela autocorrelação do fluxo de energia (onsets). None se não houver pulso claro."""
    hop = max(1, sr // 100)                              # 10 ms
    n = len(x) // hop
    if n < 400:
        return None, 0.0
    q = x[: n * hop].astype(np.float64).reshape(n, hop)
    e = np.log10((q * q).mean(axis=1) + 1e-10)
    fluxo = np.maximum(0.0, np.diff(e, prepend=e[0]))
    fluxo -= fluxo.mean()
    ac = np.correlate(fluxo, fluxo, "full")[n - 1:]
    if ac[0] <= 0:
        return None, 0.0
    ac /= ac[0]
    lag_min, lag_max = int(6000 / 180), int(6000 / 70)     # 70 a 180 BPM, em quadros de 10 ms
    lags = np.arange(lag_min, min(lag_max, n - 1) + 1)
    if not len(lags):
        return None, 0.0
    pont = ac[lags] + 0.5 * ac[np.minimum(2 * lags, n - 1)]   # reforça o lag cujo dobro também bate
    k = int(lags[int(np.argmax(pont))])
    if ac[k] < 0.08:
        return None, 0.0
    # refino sub-quadro pela parábola
    a, b, c = ac[k - 1], ac[k], ac[min(k + 1, n - 1)]
    desl = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
    periodo = (k + float(np.clip(desl, -0.5, 0.5))) / 100.0
    bpm = 60.0 / periodo
    # fase: deslocamento do pente de batidas que mais coincide com os onsets
    passo = periodo * 100
    melhor, fase = -1.0, 0.0
    for f in range(int(passo)):
        idx = (f + np.arange(0, n / passo) * passo).astype(int)
        idx = idx[idx < n]
        s = float(fluxo[idx].sum())
        if s > melhor:
            melhor, fase = s, f / 100.0
    return round(bpm, 2), round(fase, 3)


def converter(origem: pathlib.Path, destino: pathlib.Path, *, max_s: float) -> float:
    """Qualquer áudio (ou vídeo com áudio) -> WAV 48 kHz estéreo 16 bits. Devolve a duração."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_name(destino.name + ".tmp.wav")
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(origem), "-vn", "-t", f"{max_s:.0f}", "-ac", "2", "-ar", str(SR),
                        "-c:a", "pcm_s16le", str(tmp)], capture_output=True, text=True)
    if r.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise ValueError("esse arquivo não tem áudio que eu consiga ler")
    import soundfile as sf
    dur = float(sf.info(str(tmp)).duration)
    if dur < 0.05:
        tmp.unlink(missing_ok=True)
        raise ValueError("o áudio está vazio")
    os.replace(tmp, destino)
    return dur


# ---------------------------------------------------------------- entrada
def _ident(titulo: str, existentes: set[str]) -> str:
    import unicodedata
    base = unicodedata.normalize("NFKD", titulo.lower())
    base = re.sub(r"[^a-z0-9]+", "-", "".join(c for c in base if not unicodedata.combining(c))).strip("-")[:30] or "som"
    i, ident = 1, base
    while ident in existentes:
        i += 1
        ident = f"{base}-{i}"
    return ident


def registrar(cfg, arm, arquivo: pathlib.Path, *, tipo: str, titulo: str, licenca: dict, clima: str | None = None,
              nome: str | None = None, origem_url: str | None = None, geracao: dict | None = None, ficha: dict | None = None,
              ident: str | None = None, sha256_origem: str | None = None) -> dict:
    """Converte, mede e registra. Recusa sem licença válida. Efeito com o mesmo nome substitui o anterior.
    `geracao`: ficha da trilha gerada por IA (modelo, rota, pedido, custo, bpm alvo; motor/provedores/musica_lyria.py).
    `ficha` (15/12, onda 2): campos do acervo medidos na catalogação (energia, clima canônico, loudness, origem, tags...);
    só entram as chaves de CAMPOS_FICHA. `ident`: id fixo do acervo (o mesmo do índice), para subir de novo sem duplicar.
    `sha256_origem` (15/12, onda 3): sha256 do arquivo que chegou no pacote; o pacote igual subido de novo é reconhecido e pulado."""
    if tipo not in ("trilha", "sfx"):
        raise ValueError("tipo deve ser trilha ou sfx")
    prob = problema_licenca(licenca)
    if prob:
        raise ValueError(f"não registro som sem licença válida: {prob}")
    if tipo == "sfx" and (not nome or not ID_OK.match(nome)):
        raise ValueError("o efeito precisa de um nome curto (ex.: impacto, chip, cta)")
    if tipo == "trilha" and ident is not None and not ID_OK.match(ident):
        raise ValueError("id do acervo inválido")
    # 16/12 (fechamento da onda 6, achado do revisor): converter e MEDIR (o beat_this leva até minutos, em processo à parte)
    # fica FORA da trava do acervo; só a escolha do id, a gravação do wav e a do índice ficam dentro. Assim o filme que escolhe
    # música não espera a trilha nova ser medida.
    with tempfile.TemporaryDirectory() as d:
        wav = pathlib.Path(d) / "a.wav"
        dur = converter(arquivo, wav, max_s=600 if tipo == "trilha" else 15)
        bpm, fase = andamento(*ler_wav(wav)) if tipo == "trilha" else (None, 0.0)
        grade_bt = {}
        if tipo == "trilha":
            # 16/12 (onda 6): batidas, tempos fortes e andamento pelo beat_this (processo separado; 11 de 12 contra 6 de 12
            # do detector acima no garimpo). Sem o beat_this, fica o detector de antes. O andamento declarado na ficha manda.
            try:
                from motor.ferramentas import batidas as BT
                grade_bt = BT.escolher((bpm, fase), BT.medir(wav, dur), (ficha or {}).get("bpm"))
                bpm, fase = (grade_bt["bpm"] if grade_bt.get("bpm_medido") else None), grade_bt.get("fase", fase)
            except Exception:  # noqa: BLE001 - batida que não se mede nunca impede a trilha de entrar
                grade_bt = {}
        ouvida = {}
        if tipo == "trilha":                                  # o editor ouve a música: virada, partes e tom (motor/musica.py)
            try:
                from motor import musica
                ouvida = musica.mapa(*ler_wav(wav), bpm, fase)
            except Exception:  # noqa: BLE001 - música sem mapa continua valendo (corte na batida como antes)
                ouvida = {}
        with trava(cfg):
            itens = ler(cfg, tipo)
            if not (tipo == "trilha" and ident is not None):
                ident = nome if tipo == "sfx" else _ident(titulo, {i.get("id") for i in itens})
            chave = f"biblioteca/{'trilhas' if tipo == 'trilha' else 'sfx'}/{ident}.wav"
            arm.gravar(chave, wav)
            item = {"id": ident, "tipo": tipo, "titulo": titulo.strip()[:80], "chave": chave, "dur": round(dur, 2), "ativo": True,
                    "licenca": {**{k: licenca.get(k) for k in ("tipo", "fonte", "autor", "termos_url", "atribuicao")},
                                "uso_comercial": True, "registrado_em": _agora()}, "origem_url": origem_url}
            if tipo == "trilha":
                item.update(bpm=bpm or 120.0, bpm_medido=bpm is not None, fase=fase, clima=(clima or "").strip()[:40] or None)
                item.update({k: v for k, v in ouvida.items() if v})
                # 15/12 (onda 2): ficha do acervo (energia, loudness, origem...). O clima fica como veio: a escolha traduz texto
                # livre ("animado", "oferta") para o clima canônico na hora (`clima_canonico`), sem reescrever fichas antigas.
                for k, v in (ficha or {}).items():
                    if (k in CAMPOS_FICHA or k in CAMPOS_MEDIDOS) and v is not None:
                        item[k] = v
                if ficha and ficha.get("bpm"):
                    item["bpm_medido"] = True
                if grade_bt.get("grade_fonte"):                        # 16/12 (onda 6): a grade gravada do beat_this
                    item.update({k: grade_bt[k] for k in ("batidas", "tempos_fortes", "compasso", "grade_fonte") if k in grade_bt})
                    if "fase" in grade_bt:                              # 1º tempo forte (vence a fase do pente de ataques da ficha)
                        item["fase"] = grade_bt["fase"]
            if sha256_origem:
                item["sha256_origem"] = sha256_origem
            if geracao:
                item["geracao"] = {**{k: geracao[k] for k in ("modelo", "rota", "prompt", "custo_usd", "bpm_alvo", "dur_pedida", "curva",
                                                               "marca_dagua", "mime") if geracao.get(k) is not None}, "gerada_em": _agora()}
            itens = [i for i in itens if i.get("id") != ident] + [item]
            _gravar(cfg, tipo, itens)
            return item


def retirar(cfg, tipo: str, ident: str) -> bool:
    with trava(cfg):
        itens = ler(cfg, tipo)
        achou = False
        for i in itens:
            if i.get("id") == ident:
                i["ativo"], i["retirado_em"], achou = False, _agora(), True
        if achou:
            _gravar(cfg, tipo, itens)
        return achou


def sfx_da_casa() -> list[dict]:
    """Efeitos da casa embutidos no kit (sempre disponíveis; um efeito registrado com o mesmo nome vence)."""
    from motor import config
    try:
        d = json.loads((config.KIT / "assets" / "sfx" / "sfx.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [dict(s, origem="kit") for s in d.get("sfx", []) if (config.KIT / "assets" / "sfx" / s.get("arquivo", "")).exists()]


def listar(cfg, arm=None) -> dict:
    def ficha(i):
        prob = problema_licenca(i.get("licenca"))
        return {**{k: i.get(k) for k in ("id", "tipo", "titulo", "dur", "bpm", "bpm_medido", "clima", "ativo", "licenca", "geracao",
                                         "energia", "tom", "virada", "origem", "descricao")},
                "pode_tocar": bool(i.get("ativo", True)) and prob is None and (arm is None or _audio_ok(arm, i)), "problema": prob}
    proprios = [ficha(i) for i in ler(cfg, "sfx")]
    ativos = {s["id"] for s in proprios if s.get("ativo", True)}
    casa = [dict({k: s.get(k) for k in ("id", "tipo", "titulo", "dur", "licenca")}, ativo=True, pode_tocar=s["id"] not in ativos, origem="kit",
                 problema=("substituído pelo efeito que você registrou" if s["id"] in ativos else None)) for s in sfx_da_casa()]
    return {"trilhas": [ficha(i) for i in ler(cfg, "trilha")], "sfx": proprios + casa,
            "tipos_licenca": TIPOS_LICENCA, "nomes_sfx": list(NOMES_SFX),
            **listar_acervo(cfg, arm)}          # 15/12 (onda 3): luts, texturas, legendas e brolls com ficha


# ================================================================ acervo com ficha (onda 2, 15/12)
# Por quê (releitura de 15/12, item crítico 6): a biblioteca no ar tinha UMA trilha ("70 Abas") e ela tocou nos 108 EDLs,
# de supermercado a bastidor; e trilha pedida que não existia virava a primeira da lista. Daqui para baixo: cada trilha tem
# ficha medida (clima, energia, bpm, tom, partes, virada, loudness), a escolha é por clima e energia, não repete a trilha
# dos últimos filmes do mesmo cliente e nunca troca em silêncio (todo desvio do pedido vira aviso com o motivo).

CLIMAS_CANONICOS: dict[str, tuple[str, ...]] = {
    "energetico": ("energetico", "energia", "animado", "agito", "festa", "explosivo", "intenso", "esporte", "academia", "treino",
                   "pulsante", "eletronico", "edm", "dance", "viral", "adrenalina", "rapido"),
    "emocional": ("emocional", "emocao", "emocionante", "sensivel", "delicado", "nostalgico", "saudade", "piano", "inspirador",
                  "esperanca", "depoimento", "tocante", "afeto", "familia", "homenagem"),
    "corporativo": ("corporativo", "institucional", "empresa", "profissional", "confiavel", "tecnologia", "moderno", "comunicado",
                    "apresentacao", "negocio", "luxo", "premium", "elegante", "sofisticado", "clean"),
    "varejo": ("varejo", "oferta", "promocao", "preco", "supermercado", "mercado", "loja", "desconto", "liquidacao", "feirao",
               "compras", "alegre", "divertido", "feliz", "produto", "encarte"),
    "cinematografico": ("cinematografico", "cinema", "epico", "trailer", "dramatico", "grandioso", "suspense", "tensao", "revelacao",
                        "filme", "abertura", "heroico", "misterio"),
    "lofi": ("lofi", "lo-fi", "calmo", "calma", "relaxante", "tranquila", "sereno", "serena", "suave", "relaxado", "tranquilo", "chill", "bastidor", "cafe", "aconchegante", "leve",
             "intimista", "ambiente", "jazz"),
    "urbano": ("urbano", "hip hop", "hiphop", "trap", "rap", "rua", "street", "confiante", "atitude", "808", "moda", "boom bap",
               "drill", "grave"),
    "tropical": ("tropical", "brasileiro", "brasil", "samba", "funk", "pagode", "forro", "bossa", "axe", "verao", "praia",
                 "carnaval", "piseiro", "baile", "nordeste", "mpb"),
}
CAMPOS_FICHA = ("energia", "energia_alvo", "energia_medida", "lufs", "pico_dbtp", "ganho_db", "origem", "tags", "descricao",
                "instrumentos", "clipe_pct", "silencio_max_s", "brilho", "densidade", "ouvida_em", "acervo", "genero")
# medidas que a catalogação já fez com o andamento certo (bpm declarado pelo compositor ou pelo pedido, conferido no áudio):
# o registrar mediria de novo só pelo pulso e erra metade/dobro/3:2 em música sincopada (funk, samba, trap; medido em 15/12)
CAMPOS_MEDIDOS = ("bpm", "fase", "virada", "secoes", "tom", "tom_origem", "bpm_ouvido")
ALVO_LUFS, TETO_DBTP = -14.0, -1.0
JANELA_RECENTES = 3                      # últimos filmes do mesmo cliente que a escolha não repete (prova da onda 2)
JANELA_MES_DIAS = 30                     # 17/12 (onda 11): trilha de filme entregue de outro projeto nestes dias não volta sozinha


def _dia(iso: str | None) -> str:
    """'2026-12-03T14:00:00Z' -> '03/12' (texto do aviso); sem data, 'data desconhecida'."""
    s = str(iso or "")
    return f"{s[8:10]}/{s[5:7]}" if len(s) >= 10 and s[4] == "-" else "data desconhecida"


def _sem_acento(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def clima_canonico(texto: str | None) -> str | None:
    """Texto livre do diretor ou da ficha ("animado, oferta de verão") -> um dos 8 climas do acervo, ou None.
    Ganha o clima com mais palavras no texto; empate fica com o que aparece primeiro."""
    t = _sem_acento(texto or "").replace("_", " ").replace("-", " ")
    if not t.strip():
        return None
    melhor, pos_m, pts_m = None, 10 ** 9, 0
    for canon, chaves in CLIMAS_CANONICOS.items():
        achadas = [t.find(k.replace("-", " ")) for k in chaves if k.replace("-", " ") in t]
        if not achadas:
            continue
        pts, pos = len(achadas), min(achadas)
        if pts > pts_m or (pts == pts_m and pos < pos_m):
            melhor, pos_m, pts_m = canon, pos, pts
    return melhor


# ---------------------------------------------------------------- ouvir a trilha (análise de áudio)
def loudness(x: np.ndarray, sr: int) -> float:
    """LUFS integrado (BS.1770, pyloudnorm, o mesmo medidor do master da montagem). x mono ou (n, 2)."""
    import pyloudnorm as pyln
    v = float(pyln.Meter(sr).integrated_loudness(np.asarray(x, dtype=np.float64)))
    return v if np.isfinite(v) else -99.0


def pico_real(x: np.ndarray) -> float:
    """Pico real aproximado (dBTP) por sobreamostragem 4x."""
    from scipy.signal import resample_poly
    y = np.asarray(x, dtype=np.float64)
    if y.ndim == 1:
        y = y[:, None]
    p = 0.0
    for c in range(y.shape[1]):
        for i in range(0, len(y), 48000 * 20):          # em pedaços: música de 3 min sem pico de memória
            p = max(p, float(np.abs(resample_poly(y[i:i + 48000 * 20, c], 4, 1)).max(initial=0.0)))
    return round(20 * np.log10(p + 1e-12), 2)


def clipes(x: np.ndarray) -> float:
    """% de amostras em platô de clipe: 3+ amostras seguidas no mesmo valor perto do fundo de escala (>= 0,98)."""
    y = np.asarray(x, dtype=np.float32)
    if y.ndim == 2:
        y = np.abs(y).max(axis=1)
    else:
        y = np.abs(y)
    alto = y >= 0.98
    if not alto.any():
        return 0.0
    igual = np.concatenate([[False], np.isclose(y[1:], y[:-1], atol=1e-5)]) & alto
    plato = igual & np.concatenate([[False], igual[:-1]])           # 3 seguidas: a atual e a anterior repetem
    return round(100.0 * float(plato.sum()) / len(y), 4)


def silencios(x: np.ndarray, sr: int, limiar_db: float = -50.0) -> tuple[float, float]:
    """(maior silêncio interno em s, % de silêncio) em janelas de 100 ms abaixo de `limiar_db` dBFS RMS.
    Os 2 s finais não contam (cauda do acorde final é natural)."""
    y = np.asarray(x, dtype=np.float32)
    if y.ndim == 2:
        y = y.mean(axis=1)
    h = sr // 10
    n = len(y) // h
    if n == 0:
        return 0.0, 100.0
    q = y[: n * h].reshape(n, h)
    db = 10 * np.log10(np.einsum("ij,ij->i", q, q, dtype=np.float64) / h + 1e-12)
    corpo = db[: max(1, n - 20)]
    mudo = corpo < limiar_db
    maior, corrida = 0, 0
    for m in mudo:
        corrida = corrida + 1 if m else 0
        maior = max(maior, corrida)
    return round(maior * 0.1, 2), round(100.0 * float(mudo.mean()), 2)


def _densidade_brilho(y: np.ndarray, sr: int) -> tuple[float, float]:
    """(ataques por segundo, centroide espectral médio em Hz): os dois ouvidos da energia além do andamento."""
    hop = max(1, sr // 100)
    n = len(y) // hop
    if n < 50:
        return 0.0, 0.0
    q = y[: n * hop].astype(np.float64).reshape(n, hop)
    e = np.log10((q * q).mean(axis=1) + 1e-10)
    fl = np.maximum(0.0, np.diff(e, prepend=e[0]))
    lim = fl.mean() + 1.5 * fl.std()
    picos = (fl[1:-1] > lim) & (fl[1:-1] >= fl[:-2]) & (fl[1:-1] >= fl[2:])
    dens = float(picos.sum()) / (len(y) / sr)
    nfft = 4096
    freqs = np.fft.rfftfreq(nfft, 1 / sr)
    cents = []
    for i in range(0, len(y) - nfft, max(nfft, len(y) // 60)):
        m = np.abs(np.fft.rfft(y[i:i + nfft] * np.hanning(nfft)))
        if m.sum() > 1e-6:
            cents.append(float((freqs * m).sum() / m.sum()))
    return round(dens, 2), round(float(np.median(cents)) if cents else 0.0, 1)


def energia_de(bpm: float | None, densidade: float, brilho: float) -> int:
    """Energia 1..5 pelo que se ouve: andamento, ataques por segundo e brilho. Pesos ajustados em 15/12 nas 34 trilhas do acervo
    contra a energia pedida a cada uma (24 de 34 iguais, nenhuma a mais de 2 de distância); o arpejo rápido de uma balada
    contava como "muitos ataques" e dava energia 5 a piano lento, por isso os ataques pesam pouco. Passe o andamento CERTO
    (o conferido), não o medido cru: o medidor erra 3:2 e dobro em música sincopada."""
    b = float(np.clip(((bpm or 100.0) - 70.0) / 80.0, 0, 1))        # 70 bpm -> 0, 150 -> 1
    d = float(np.clip((densidade - 1.0) / 6.0, 0, 1))               # 1 ataque/s -> 0, 7 -> 1
    br = float(np.clip((brilho - 900.0) / 2600.0, 0, 1))            # 900 Hz -> 0, 3,5 kHz -> 1
    s = 0.40 * b + 0.10 * d + 0.50 * br
    return int(np.clip(1 + round(s * 4.4), 1, 5))


def ouvir(x: np.ndarray, sr: int) -> dict:
    """Ficha medida de uma trilha (x mono ou estéreo): dur, bpm, fase, tom, partes, virada, loudness, pico, clipe, silêncio,
    densidade, brilho e energia medida. É o que o acervo grava e o que o resolvedor usa (bpm/fase/virada/secoes)."""
    from motor import musica
    y = np.asarray(x, dtype=np.float32)
    mono = y.mean(axis=1) if y.ndim == 2 else y
    bpm, fase = andamento(mono, sr)
    mp = musica.mapa(mono, sr, bpm, fase)
    dens, bri = _densidade_brilho(mono, sr)
    sil_max, sil_pct = silencios(mono, sr)
    return {"dur": round(len(mono) / sr, 2), "bpm": bpm, "bpm_medido": bpm is not None, "fase": fase, "tom": mp.get("tom"),
            "virada": mp.get("virada"), "secoes": mp.get("secoes") or [], "lufs": round(loudness(y, sr), 2),
            "pico_dbtp": pico_real(y), "clipe_pct": clipes(y), "silencio_max_s": sil_max, "silencio_pct": sil_pct,
            "densidade": dens, "brilho": bri, "energia_medida": energia_de(bpm, dens, bri)}


def problemas_audio(f: dict, *, alvo_lufs: float = ALVO_LUFS) -> list[str]:
    """O que impede a trilha de entrar no acervo (vazio = boa). Lê a ficha de `ouvir` da versão JÁ normalizada."""
    out = []
    if f.get("dur", 0) < 25:
        out.append(f"curta demais ({f.get('dur')} s; o acervo pede pelo menos 25 s)")
    if f.get("clipe_pct", 0) > 0.01:
        out.append(f"clipe em {f['clipe_pct']}% das amostras")
    if f.get("silencio_max_s", 0) > 1.5:
        out.append(f"silêncio de {f['silencio_max_s']} s no meio")
    if abs(f.get("lufs", -99) - alvo_lufs) > 1.0:
        out.append(f"loudness {f.get('lufs')} LUFS fora do alvo {alvo_lufs} (±1)")
    if f.get("pico_dbtp", 0) > TETO_DBTP + 0.3:
        out.append(f"pico real {f.get('pico_dbtp')} dBTP acima de {TETO_DBTP}")
    if not f.get("secoes"):
        out.append("sem partes medidas (a música não muda de energia)")
    return out


def inicio_som(x: np.ndarray, sr: int, limiar_db: float = -50.0) -> int:
    """Primeira amostra com som (acima de `limiar_db`), menos 10 ms. `normalizar` corta o silêncio antes dela."""
    y = np.asarray(x, dtype=np.float32)
    env = np.abs(y).max(axis=1) if y.ndim == 2 else np.abs(y)
    acima = np.nonzero(env > 10 ** (limiar_db / 20))[0]
    return int(max(0, acima[0] - int(0.01 * sr))) if len(acima) else 0


def fase_com_bpm(x: np.ndarray, sr: int, bpm: float) -> float:
    """Fase (s da 1a batida) para um andamento conhecido: o pente de batidas que mais coincide com os ataques."""
    y = np.asarray(x, dtype=np.float32)
    mono = y.mean(axis=1) if y.ndim == 2 else y
    hop = max(1, sr // 100)
    n = len(mono) // hop
    if n < 50 or not bpm:
        return 0.0
    q = mono[: n * hop].astype(np.float64).reshape(n, hop)
    e = np.log10((q * q).mean(axis=1) + 1e-10)
    fluxo = np.maximum(0.0, np.diff(e, prepend=e[0]))
    passo = 6000.0 / bpm
    melhor, fase = -1.0, 0.0
    for f in range(int(passo)):
        idx = (f + np.arange(0, n / passo) * passo).astype(int)
        idx = idx[idx < n]
        s = float(fluxo[idx].sum())
        if s > melhor:
            melhor, fase = s, f / 100.0
    return round(fase, 3)


def bpm_confere(medido: float | None, declarado: float | None, tol: float = 0.04) -> tuple[float | None, bool]:
    """(andamento, bateu). Bate quando o medido é o declarado ou uma razão comum de erro do medidor (1/2, 2, 2/3, 3/2, 3/4,
    4/3): aí vale o declarado (exato). Sem declarado vale o medido. Quando não bate, quem chama decide: na trilha feita por
    código o declarado é a verdade (a grade foi escrita nele); na gerada por IA, o medido (o modelo nem sempre obedece)."""
    if not declarado:
        return medido, medido is not None
    if not medido:
        return float(declarado), False
    for r in (1.0, 0.5, 2.0, 2 / 3, 1.5, 0.75, 4 / 3):
        if abs(medido / (declarado * r) - 1) <= tol:
            return float(declarado), True
    return float(declarado), False


def normalizar(x: np.ndarray, sr: int, *, alvo_lufs: float = ALVO_LUFS, teto_dbtp: float = TETO_DBTP) -> tuple[np.ndarray, float]:
    """Leva a trilha a `alvo_lufs` (ganho único) e segura o pico real em `teto_dbtp` com limitador suave (só onde passa).
    Devolve (áudio, ganho em dB). Silêncio do começo sai (a música começa no primeiro som)."""
    y = np.asarray(x, dtype=np.float32)
    if y.ndim == 1:
        y = np.stack([y, y], 1)
    y = y[inicio_som(y, sr):]
    ganho = alvo_lufs - loudness(y, sr)
    y = (y * 10 ** (ganho / 20)).astype(np.float32)
    # limitador com antecipação (5 ms): o ganho de cada amostra é o mínimo exigido na vizinhança, alisado; só age nos picos.
    # (15/12: o joelho por tanh deixava trilha com pico alto até 1,7 LU abaixo do alvo, ex.: carrinho-cheio a -15,7 LUFS)
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    jan = max(3, int(0.005 * sr))
    margem = 0.4
    for _ in range(5):                                     # o pico real (entre amostras) pode passar: baixa o limiar e repete
        teto = 10 ** ((teto_dbtp - margem) / 20)
        for _ in range(3):
            a = np.abs(y).max(axis=1)
            if a.max() <= teto:
                break
            r = np.minimum(1.0, teto / np.maximum(a, 1e-9))
            g = uniform_filter1d(minimum_filter1d(r, size=2 * jan + 1), size=jan)
            y = (y * g[:, None]).astype(np.float32)
        pk = pico_real(y)
        if pk <= teto_dbtp:
            break
        margem += pk - teto_dbtp + 0.1
    pk = pico_real(y)
    if pk > teto_dbtp:                                     # garantia final: ganho global pelo excesso (como o master da montagem)
        y = y * np.float32(10 ** ((teto_dbtp - pk - 0.05) / 20))
    return y.astype(np.float32), round(float(ganho), 2)


# ---------------------------------------------------------------- escolher a trilha
def _energia_alvo(dt: dict | None) -> int | None:
    """Energia que a direção pede: média entre o pico e a média da curva (a trilha precisa aguentar o auge sem gritar o filme todo)."""
    c = [int(v) for v in ((dt or {}).get("curva") or []) if isinstance(v, (int, float))]
    if not c:
        return None
    return round((max(c) + sum(c) / len(c)) / 2)


def _sorteio(semente: str, tid: str) -> float:
    import hashlib
    return int(hashlib.sha1(f"{semente}|{tid}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def escolher(trilhas: list[dict], *, pedida: str | None = None, clima: str | None = None, energia: int | None = None,
             recentes: list[str] | tuple = (), semente: str = "", respeitar_pedida: bool = False,
             mes: dict[str, str] | None = None, pedido: dict | None = None) -> tuple[dict | None, list[str]]:
    """(trilha, avisos). `pedido` (22/12): {genero, bpm} além de clima e energia, para escolher entre centenas de gravações; a trilha
    feita por código fica na reserva (acervo_musicas.custo_do_pedido). Regras de 15/12:
    - `pedida` que existe e não tocou nos últimos filmes do cliente: é ela.
    - `pedida` que existe mas tocou nos últimos filmes: troca pela melhor do mesmo clima, COM aviso; só fica se `respeitar_pedida`
      (pedido do dono pelo nome, ex.: troca de música escolhida na tela).
    - `pedida` que não existe: aviso com o nome pedido e o que entrou no lugar (nunca a primeira da lista em silêncio).
    - sem pedida: a de clima canônico igual, energia mais perto e fora de `recentes`; o desempate varia com a `semente`
      (o projeto), para dois filmes do mesmo clima não saírem sempre com a mesma.
    `recentes`: ids das trilhas dos últimos filmes do mesmo cliente, do mais novo ao mais velho.
    `mes` (17/12, onda 11): {id: data ISO} das trilhas que tocaram em filme ENTREGUE de outro projeto nos últimos 30 dias (de
    qualquer cliente; «70 Abas» em 4 de 5 filmes do mês). Ficam de fora como as `recentes`; toda troca por causa delas vira aviso
    (vai para qa.riscos). Sem alternativa no acervo, repete a entregue há mais tempo, com aviso: nunca segura o filme."""
    avisos: list[str] = []
    if not trilhas:
        if pedida:
            avisos.append(f"trilha {pedida} pedida, mas o acervo está vazio: o filme sai sem música")
        return None, avisos
    rec = [r for r in (recentes or []) if r]
    mes = {k: str(d or "") for k, d in (mes or {}).items() if k and k not in rec}
    por_id = {t.get("id"): t for t in trilhas}
    c_alvo = clima_canonico(clima)
    from motor import acervo_musicas as AM
    if pedida and pedida in por_id:
        t = por_id[pedida]
        if (pedida not in rec and pedida not in mes) or respeitar_pedida:
            if pedida in rec:
                avisos.append(f"trilha {pedida} já tocou num dos últimos filmes deste cliente; mantida porque foi pedida pelo nome")
            elif pedida in mes:
                avisos.append(f"trilha {pedida} tocou num filme entregue em {_dia(mes[pedida])} (outro projeto, últimos "
                              f"{JANELA_MES_DIAS} dias); mantida porque foi pedida pelo nome")
            return t, avisos
        c_alvo = c_alvo or clima_canonico(t.get("clima"))
        energia = energia or t.get("energia")

    def custo(t: dict, sorteio: bool = True) -> float:
        ct = clima_canonico(t.get("clima"))
        c = 0.0 if not c_alvo or ct == c_alvo else (1.6 if ct else 1.2)
        e = t.get("energia")
        if energia and e:
            c += 0.6 * abs(int(e) - int(energia))
        return c + (AM.custo_do_pedido(t, pedido) if AM.ligado() else 0.0) + (0.35 * _sorteio(semente, str(t.get("id"))) if sorteio else 0.0)

    def melhor(lista: list[dict]) -> dict:
        """22/12 (revisão): com centenas de gravações, uma ficha um pouco mais certa ganhava em todo projeto («samba» deu a mesma
        faixa em 40 de 40). Entre as que empatam perto da melhor, quem decide é o projeto."""
        if not AM.ligado():
            return min(lista, key=custo)
        c = {id(t): custo(t, sorteio=False) for t in lista}
        corte = min(c.values()) + AM.EMPATE
        return min((t for t in lista if c[id(t)] <= corte), key=lambda t: _sorteio(semente, str(t.get("id"))))

    def _livres(fora: set) -> list[dict]:
        # 15/12 (revisão da onda 2): trilha sem ficha (sem clima e sem energia, como a 70-abas de antes do acervo) só toca quando
        # pedida pelo nome. Na escolha automática ela vencia por estar sozinha e o filme refeito saía com a mesma música de
        # sempre. Se o acervo inteiro é sem ficha (bancada, testes), vale como antes.
        lv = [t for t in trilhas if t.get("id") not in fora]
        return [t for t in lv if t.get("clima") or t.get("energia")] or lv

    livres = _livres(set(rec) | set(mes))
    if not livres and mes:
        # 17/12 (onda 11): todas as livres tocaram em filme entregue no mês. Repete a entregue há MAIS tempo (aviso, não bloqueio)
        so_cli = _livres(set(rec))
        if so_cli:
            escolha = min(so_cli, key=lambda t: (mes.get(t.get("id"), ""), custo(t)))
            avisos.append(f"todas as trilhas livres do acervo tocaram em filmes entregues nos últimos {JANELA_MES_DIAS} dias; "
                          f"repeti a usada há mais tempo ({escolha.get('id')}, entregue em {_dia(mes.get(escolha.get('id')))}). "
                          "Mande trilhas novas com licença para o acervo")
            if pedida and pedida not in por_id:
                avisos.insert(0, f"trilha {pedida} não está no acervo; usei {escolha.get('id')}")
            return escolha, avisos
    if not livres:
        # todas tocaram nos últimos filmes: repete a que tocou há mais tempo (a última da lista de recentes)
        idade = {tid: i for i, tid in enumerate(rec)}
        escolha = max(trilhas, key=lambda t: (idade.get(t.get("id"), -1), -custo(t)))
        avisos.append(f"todas as trilhas do acervo tocaram nos últimos filmes deste cliente; repeti a mais antiga ({escolha.get('id')})")
        if pedida and pedida not in por_id:
            avisos.insert(0, f"trilha {pedida} não está no acervo; usei {escolha.get('id')}")
        return escolha, avisos
    escolha = melhor(livres)
    if c_alvo and clima_canonico(escolha.get("clima")) != c_alvo:
        avisos.append(f"não há trilha de clima {c_alvo} livre no acervo; usei {escolha.get('id')} ({escolha.get('clima') or 'sem clima'})")
    if pedida and pedida in rec:
        avisos.append(f"trilha {pedida} tocou num dos últimos filmes deste cliente; troquei por {escolha.get('id')}, do mesmo clima")
    elif pedida and pedida in mes:
        avisos.append(f"trilha {pedida} tocou num filme entregue em {_dia(mes[pedida])} (outro projeto, últimos {JANELA_MES_DIAS} "
                      f"dias); troquei sozinho por {escolha.get('id')} ({escolha.get('clima') or 'sem clima'}, energia "
                      f"{escolha.get('energia') or '?'}), do mesmo clima e energia parecida")
    elif not pedida and mes:
        # a escolha sem o filtro do mês: se ela era uma das entregues no mês, a troca fica registrada (vai para qa.riscos)
        ideal = melhor(_livres(set(rec)) or livres)
        if ideal.get("id") in mes and ideal.get("id") != escolha.get("id"):
            avisos.append(f"trilha {ideal.get('id')} tocou num filme entregue em {_dia(mes[ideal.get('id')])} (outro projeto, "
                          f"últimos {JANELA_MES_DIAS} dias); troquei sozinho por {escolha.get('id')} "
                          f"({escolha.get('clima') or 'sem clima'}, energia {escolha.get('energia') or '?'})")
    if pedida and pedida not in por_id:
        avisos.insert(0, f"trilha {pedida} não está no acervo; usei {escolha.get('id')} pelo clima {c_alvo or 'pedido'}")
    return escolha, avisos


def escolher_da_direcao(trilhas: list[dict], dt: dict | None, *, cliente: str | None = None, projeto: str | None = None,
                        recentes: list[str] | None = None, respeitar_pedida: bool = False, cfg=None,
                        mes: dict[str, str] | None = None, sugerida: dict | None = None,
                        manter: bool = False, natal: bool | None = None) -> tuple[dict | None, list[str]]:
    """O que o resolvedor chama (no lugar de `_trilha`): lê `trilha.id`/`ids`, `clima` e `curva` da direção e devolve
    (trilha, avisos). `recentes` None: lê o livro de uso do cliente (`recentes`), fora o projeto atual. `mes` None (17/12,
    onda 11): lê do livro as trilhas de filmes ENTREGUES de outros projetos nos últimos 30 dias (`usadas_em_entregas`).
    22/12: `sugerida` = a `musica_sugerida` do catálogo (leitura do material), que completa gênero e andamento. `manter` = direção
    guardada (ajuste, conserto): fica a música que o filme já tocava, com ou sem id na direção (o id pode ser de uma que o motor já
    tinha trocado); sem isso um ajuste de legenda trocava a música de filme pronto. `natal`: o pedido do dono fala em Natal? (None:
    só a direção diz.) Com o banco desligado, tudo isto fica fora e a escolha é a de antes."""
    from motor import acervo_musicas as AM
    dt = dt or {}
    pedida = dt.get("id") or (dt.get("ids") or [None])[0]
    ligado = AM.ligado()
    if ligado and manter and projeto and not dt.get("par") and not respeitar_pedida:
        try:
            from motor import config
            atual = trilha_do_projeto(cfg or config.carregar(), projeto)
        except Exception:  # noqa: BLE001 - sem o livro, escolhe como filme novo
            atual = None
        achou = next((t for t in trilhas if atual and t.get("id") == atual), None)
        if achou:
            return achou, []
    pd = AM.ler_pedido(dt, sugerida) if ligado else {"clima": None, "energia": _energia_alvo(dt)}
    avisos: list[str] = []
    if ligado and pedida and not respeitar_pedida and not natal and not AM.fala_de_natal(dt.get("clima"), (sugerida or {}).get("frase")):
        t = next((t for t in trilhas if t.get("id") == pedida), None)
        if (t or {}).get("genero") == "natal":
            avisos.append(f"a música {pedida} é de Natal e o pedido não fala em Natal: escolhi outra do mesmo clima")
            pedida = None
    if mes is None and recentes is not None:
        mes = {}                                     # chamada de bancada com recentes à mão: sem ler o livro
    if mes is None:
        try:
            from motor import config
            c = cfg or config.carregar()
            mes = usadas_em_entregas(c, fora_projeto=projeto, entregues=entregues_do_banco(c))
            if pedida and pedida == trilha_do_projeto(c, projeto):   # a trilha que o próprio projeto já toca continua
                mes.pop(pedida, None)
        except Exception:  # noqa: BLE001 - sem o livro, só a regra do cliente
            mes = {}
    if recentes is None:
        recentes = []
        if cliente:
            try:
                from motor import config
                c = cfg or config.carregar()
                recentes = recentes_do_cliente(c, cliente, fora_projeto=projeto)
                # 15/12 (revisão da onda 2): ajuste pontual e conserto mantêm a trilha.id da versão anterior. Se essa trilha
                # também tocou num dos últimos filmes do cliente, a v2 trocava a música sem ninguém pedir. A trilha que o
                # PRÓPRIO projeto já toca continua, sem aviso.
                if pedida and pedida == trilha_do_projeto(c, projeto):
                    recentes = [r for r in recentes if r != pedida]
            except Exception:  # noqa: BLE001 - sem o livro, escolhe só por clima e energia
                recentes = []
    t, av = escolher(trilhas, pedida=pedida, clima=pd["clima"] or dt.get("clima"), energia=pd["energia"], recentes=recentes,
                     semente=str(projeto or ""), respeitar_pedida=respeitar_pedida, mes=mes, pedido=pd)
    return t, avisos + av


def sugerir_troca(trilhas: list[dict], atual: str | None, *, clima: str | None = None, energia: int | None = None,
                  recentes: list[str] | tuple = (), semente: str = "") -> tuple[dict | None, str]:
    """«Mude a música» sem nome: (trilha nova, motivo). Nunca devolve a atual nem uma dos últimos filmes do cliente; sem
    alternativa, devolve (None, recusa explicada) em vez de repetir em silêncio."""
    fora = {atual, *recentes}
    candidatas = [t for t in trilhas if t.get("id") not in fora]
    if not candidatas:
        n = len(trilhas)
        return None, (f"não troco: o acervo tem {n} trilha{'s' if n != 1 else ''} e todas já tocaram neste filme ou nos últimos "
                      "filmes deste cliente; mande uma música com licença ou peça uma nova")
    t, av = escolher(candidatas, clima=clima, energia=energia, semente=semente)
    return t, f"troquei por {t.get('id')} ({t.get('clima') or 'sem clima'}, energia {t.get('energia') or '?'})" + (f"; {av[0]}" if av else "")


# ---------------------------------------------------------------- livro de uso (o que tocou em cada filme do cliente)
def _arq_uso(cfg) -> pathlib.Path:
    return _raiz(cfg) / "uso_trilhas.json"


def ids_do_edl(edl: dict | None, trilhas: list[dict] | None = None) -> list[str]:
    """Todas as músicas que a versão toca (a principal e as `faixas` das outras cenas), na ordem do filme."""
    tr = (edl or {}).get("trilha") or {}
    de = {t.get("chave"): t.get("id") for t in trilhas or []}
    chaves = [c for c in [tr.get("chave")] + [f.get("chave") for f in tr.get("faixas") or [] if isinstance(f, dict)] if c]
    return list(dict.fromkeys(de.get(c) or pathlib.PurePosixPath(str(c)).stem for c in chaves))


def _ids_da_anotacao(i: dict) -> list[str]:
    return list(dict.fromkeys(x for x in [i.get("trilha")] + list(i.get("faixas") or []) if x))


def anotar_uso(cfg, *, cliente: str | None, projeto: str, versao: str, trilha: str | None, entregue: bool = False,
               em: str | None = None, faixas: list[str] | None = None) -> None:
    """Registra a trilha de uma versão (chamar quando o EDL da versão é gravado). Mesmo projeto+versão substitui.
    17/12 (onda 11): `entregue=True` (etapa de entrega) grava também `entregue_em`; é o que a regra do mês lê
    (`usadas_em_entregas`). Uma anotação nova da mesma versão sem `entregue` não apaga a marca de entregue.
    22/12: `faixas` = todas as músicas do filme; sem isto só a primeira contava e a segunda voltava no filme seguinte do cliente."""
    if not trilha or not projeto:
        return
    from motor.entregas_r2 import slug
    with trava(cfg):
        arq = _arq_uso(cfg)
        try:
            itens = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            itens = []
        antes = next((i for i in itens if i.get("projeto") == projeto and i.get("versao") == versao), None)
        itens = [i for i in itens if not (i.get("projeto") == projeto and i.get("versao") == versao)]
        novo = {"cliente": slug(cliente) if cliente else None, "projeto": projeto, "versao": versao, "trilha": trilha,
                "em": em or _agora()}
        outras = [x for x in dict.fromkeys(faixas or []) if x and x != trilha]
        if not outras and antes and antes.get("trilha") == trilha:       # a entrega que só sabe a principal não apaga as outras
            outras = list(antes.get("faixas") or [])
        if outras:
            novo["faixas"] = outras
        if entregue:
            novo["entregue_em"] = em or _agora()
        elif antes and antes.get("entregue_em") and antes.get("trilha") == trilha:
            novo["entregue_em"] = antes["entregue_em"]
        itens.append(novo)
        arq.parent.mkdir(parents=True, exist_ok=True)
        tmp = arq.with_name(arq.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(itens[-5000:], ensure_ascii=False, indent=0), encoding="utf-8")
        os.replace(tmp, arq)


def recentes_do_cliente(cfg, cliente: str | None, *, fora_projeto: str | None = None, n: int = JANELA_RECENTES) -> list[str]:
    """Trilhas dos últimos `n` filmes (projetos) do cliente, do mais novo ao mais velho; de cada filme vale a última versão.
    O projeto atual fica de fora: num ajuste pontual a trilha da versão anterior pode continuar."""
    if not cliente:
        return []
    from motor.entregas_r2 import slug
    alvo = slug(cliente)
    try:
        itens = json.loads(_arq_uso(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    filmes: list[str] = []
    ultima: dict[str, list[str]] = {}
    for i in reversed(itens):                                   # do mais novo para o mais velho
        p = i.get("projeto")
        if i.get("cliente") != alvo or not p or p == fora_projeto or p in ultima:
            continue
        ultima[p] = _ids_da_anotacao(i)
        filmes.append(p)
        if len(filmes) >= n:
            break
    return list(dict.fromkeys(x for p in filmes for x in ultima.get(p) or []))


def entregues_do_banco(cfg) -> set[tuple[str, str]]:
    """Revisão da onda 11: (projeto, versão) já ENTREGUES segundo o banco. O livro só ganha `entregue_em` nas entregas feitas
    depois desta onda; os filmes do mês que já saíram («70 Abas» em 4 de 5) estão no livro só com a data de gravação. Com isto
    eles contam na regra dos 30 dias desde já, sem rodar ferramenta à mão. Sem banco: vazio (a regra vale só para as novas)."""
    try:
        from motor import banco
        if not pathlib.Path(cfg.banco).exists():          # nunca cria um banco vazio só para ler
            return set()
        con = banco.conectar_leitura(cfg.banco)
        try:
            return {(r["projeto"], r["id"]) for r in con.execute("SELECT projeto, id FROM versoes WHERE estado='entregue'")}
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        return set()


def usadas_em_entregas(cfg, *, fora_projeto: str | None = None, dias: int = JANELA_MES_DIAS, agora: float | None = None,
                       entregues: set | None = None) -> dict[str, str]:
    """17/12 (onda 11): {trilha: data da entrega mais nova} dos filmes ENTREGUES de outros projetos (qualquer cliente) nos
    últimos `dias`. Versão só gravada (não entregue) não conta: o dono nunca viu aquela música no ar. `entregues`: pares
    (projeto, versão) que o banco diz entregues; a anotação antiga sem `entregue_em` conta pela data dela (`em`)."""
    import calendar
    try:
        itens = json.loads(_arq_uso(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    limite = (agora if agora is not None else time.time()) - dias * 86400
    out: dict[str, str] = {}
    for i in itens:
        quando, tid = i.get("entregue_em"), i.get("trilha")
        if not quando and entregues and (i.get("projeto"), i.get("versao")) in entregues:
            quando = i.get("em")
        if not quando or not tid or (fora_projeto and i.get("projeto") == fora_projeto):
            continue
        try:
            ts = calendar.timegm(time.strptime(str(quando), "%Y-%m-%dT%H:%M:%SZ"))
        except ValueError:
            continue
        for x in _ids_da_anotacao(i) if ts >= limite else ():
            out[x] = max(str(quando), out.get(x, ""))
    return out


def tocadas_em_entregas(cfg) -> set[str]:
    """22/12: toda música que toca num filme ENTREGUE, de qualquer data (acervo_musicas nunca apaga o original dela)."""
    try:
        itens = json.loads(_arq_uso(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    ent = entregues_do_banco(cfg)
    return {x for i in itens if i.get("entregue_em") or (i.get("projeto"), i.get("versao")) in ent for x in _ids_da_anotacao(i)}


def anotar_entrega(cfg, *, projeto: str, versao: str, edl: dict, trilhas: list[dict], cliente: str | None = None) -> str | None:
    """17/12 (onda 11): a etapa de entrega marca a trilha da versão como ENTREGUE no livro (a regra dos 30 dias lê isso)."""
    chave = ((edl or {}).get("trilha") or {}).get("chave")
    if not chave:
        return None
    ids = ids_do_edl(edl, trilhas)
    if cliente is None:
        cliente = ((edl.get("origem") or {}).get("marca") or {}).get("slug")
    anotar_uso(cfg, cliente=cliente, projeto=projeto, versao=versao, trilha=ids[0], entregue=True, faixas=ids[1:])
    return ids[0]


def trilha_do_projeto(cfg, projeto: str | None) -> str | None:
    """15/12 (revisão da onda 2): a trilha da última versão anotada deste projeto (None sem livro ou sem versão)."""
    if not projeto:
        return None
    try:
        itens = json.loads(_arq_uso(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return next((i.get("trilha") for i in reversed(itens) if i.get("projeto") == projeto), None)


def preencher_uso_dos_edls(cfg, arm, *, cliente_de=None, criado_de=None, valer: bool = True) -> dict:
    """15/12 (revisão da onda 2): o livro de uso começava vazio e a regra «não repetir as 3 últimas do cliente» só agia
    depois de 3 filmes novos de cada cliente. Isto lê os EDLs já gravados (`saidas/<p>/<v>/edl.json`) e monta o livro em
    ordem de criação, juntando com o que já estava anotado (mesmo projeto+versão: fica o anotado). Idempotente.
    `arm`: armazenamento com listar/ler_json. `cliente_de(p, edl)`: a dona (slug) do projeto; sem ela, `origem.marca.slug`
    do EDL ou, em EDL antigo, a dona deduzida (motor/marca.py) com o cliente do pedido. `criado_de(p, v)`: a data da versão
    (o banco); sem ela, a ordem do número da versão. `valer=False`: só conta (prova a seco). Devolve {lidos, anotados,
    sem_trilha, por_cliente}."""
    import re as _re

    from motor import marca as MARCA
    from motor.entregas_r2 import slug
    try:
        trilhas = ler(cfg, "trilha")
    except Exception:  # noqa: BLE001 - sem o acervo, o id vem do nome do arquivo da trilha
        trilhas = []
    achados = []
    lidos = sem = 0
    for k in sorted(arm.listar("saidas/")):
        m = _re.fullmatch(r"saidas/([^/]+)/(v\d+)/edl\.json", k)
        if not m:
            continue
        p, v = m.groups()
        try:
            edl = arm.ler_json(k)
        except Exception:  # noqa: BLE001, S112 - EDL ilegível fica de fora
            continue
        lidos += 1
        chave = ((edl or {}).get("trilha") or {}).get("chave")
        if not chave:
            sem += 1
            continue
        tid = next((t.get("id") for t in trilhas if t.get("chave") == chave), None) or pathlib.PurePosixPath(str(chave)).stem
        cli = (cliente_de(p, edl) if cliente_de else None) or ((edl.get("origem") or {}).get("marca") or {}).get("slug")
        if not cli and MARCA.dona_do_edl(edl) == MARCA.CLIENTE:     # EDL antigo de cliente: o slug sai dos textos de tela
            txt = json.dumps([mm.get("props") for mm in edl.get("motion") or [] if not str(mm.get("modelo", "")).startswith("legenda")],
                             ensure_ascii=False)
            cli = MARCA._achar_cliente(txt, MARCA._clientes_conhecidos(None))
        cli = cli or MARCA.SLUG_CASA
        em = (criado_de(p, v) if criado_de else None) or f"0000-v{int(v[1:]):05d}"
        outras = [x for x in ids_do_edl(edl, trilhas) if x != tid]
        achados.append({"cliente": slug(cli) if cli else None, "projeto": p, "versao": v, "trilha": tid, "em": em, **({"faixas": outras} if outras else {})})
    with trava(cfg):
        arq = _arq_uso(cfg)
        try:
            itens = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            itens = []
        ja = {(i.get("projeto"), i.get("versao")) for i in itens}
        novos = [a for a in achados if (a["projeto"], a["versao"]) not in ja]
        por_cliente: dict[str, int] = {}
        for a in novos:
            por_cliente[str(a["cliente"])] = por_cliente.get(str(a["cliente"]), 0) + 1
        if not valer:
            return {"lidos": lidos, "anotados": len(novos), "sem_trilha": sem, "por_cliente": por_cliente, "gravado": False}
        juntos = sorted(itens + novos, key=lambda i: str(i.get("em") or ""))
        arq.parent.mkdir(parents=True, exist_ok=True)
        tmp = arq.with_name(arq.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(juntos[-5000:], ensure_ascii=False, indent=0), encoding="utf-8")
        os.replace(tmp, arq)
    return {"lidos": lidos, "anotados": len(novos), "sem_trilha": sem, "por_cliente": por_cliente, "gravado": True}


def anotar_uso_do_edl(cfg, *, cliente: str | None, projeto: str, versao: str, edl: dict, trilhas: list[dict]) -> str | None:
    """Anota no livro a trilha que a versão toca, lida do EDL (a chave do áudio vira o id do acervo). Devolve o id."""
    chave = ((edl or {}).get("trilha") or {}).get("chave")
    if not chave:
        return None
    ids = ids_do_edl(edl, trilhas)
    anotar_uso(cfg, cliente=cliente, projeto=projeto, versao=versao, trilha=ids[0], faixas=ids[1:])
    return ids[0]


# ================================================================ acervo grande: pacote com vários tipos (onda 3, 15/12)
# Por quê (decisão do dono, 15/12: "preciso de um banco de dados bem grande pra tudo: músicas, filtros, texturas, legendas,
# b-rolls"): até aqui só entrava trilha e efeito, um link por vez, e o acervo de 34 trilhas não chegava ao servidor (o zip
# do Dropbox é privado). Agora um pacote (zip com `indice.json`) sobe em partes pelo R2 (motor/api/biblioteca.py) e entra
# aqui: cada item tem ficha mínima do seu tipo, sha256 conferido e licença conferida; o mesmo pacote subido de novo não
# duplica nada (id fixo + sha256 da origem). Regra de licença dos tipos novos: só Pexels, Pixabay, CC0 ou própria.

TIPOS_ACERVO = ("lut", "textura", "legenda", "broll")
TIPOS_PACOTE = ("trilha",) + TIPOS_ACERVO
CHAVES_INDICE = {"trilhas": "trilha", "luts": "lut", "texturas": "textura", "legendas": "legenda", "brolls": "broll"}
PASTA_TIPO = {"trilha": "trilhas", "lut": "luts", "textura": "texturas", "legenda": "legendas", "broll": "brolls"}
LICENCAS_MIDIA = ("propria", "pexels", "pixabay", "cc0")
CATEGORIAS_TEXTURA = {"grao": "overlay", "poeira": "screen", "vazamento_luz": "screen", "arranhado": "screen", "bokeh": "screen",
                      # 16/12 (onda 5, acervo gerado por código): papel/cartão, multiplicado sobre a imagem (fibra escura, branco some)
                      "papel": "multiply",
                      # 16/12 (onda 8, acervo navegável): o pacote grande trazia fita, tubo, vinheta, degradê e halação dentro de
                      # "arranhado" e "vazamento_luz" (20 itens numa categoria só: o diretor não achava a vinheta). Cada uma com
                      # a mistura que o gerador já usa. As 6 de antes continuam valendo (ficha antiga não muda).
                      "vhs": "overlay", "crt": "overlay", "vinheta": "multiply", "gradiente": "soft_light", "halacao": "screen"}
MISTURAS = ("screen", "overlay", "soft_light", "multiply", "add")
EXT_IMAGEM = (".png", ".jpg", ".jpeg", ".webp")
EXT_VIDEO = (".mp4", ".mov", ".webm", ".m4v")
EXT_AUDIO_PACOTE = (".flac", ".wav", ".mp3", ".m4a", ".aac", ".ogg", ".opus")
LADO_MIN_PX = 720                        # textura e b-roll esticados num 1080x1920: menos que HD vira borrão
BROLL_DUR = (1.0, 180.0)
MAX_ENTRADAS_ZIP = 20000
MAX_DESCOMPACTADO = 20 << 30             # 20 GiB: trava contra zip-bomba e contra encher o volume do servidor
# dados por quadro do kit (não são estilo): ficam fora do JSON de estilo de legenda
_PROPS_DADOS = {"palavras", "texto", "frases", "inicio", "toFixed", "ritmo"}
# campos da ficha de trilha que a catalogação mediu e sobem com ela (os mesmos de acervo_subir na onda 2)
CAMPOS_SUBIR_TRILHA = ("energia", "energia_alvo", "energia_medida", "lufs", "pico_dbtp", "ganho_db", "origem", "descricao",
                       "instrumentos", "clipe_pct", "silencio_max_s", "brilho", "densidade", "ouvida_em", "acervo", "bpm", "fase",
                       "virada", "secoes", "tom", "tom_origem", "bpm_ouvido")


def _sha256(arq: pathlib.Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(arq, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def origem_licenca(lic: dict | None) -> str | None:
    """De qual das licenças aceitas no acervo de mídia a ficha é: propria, pexels, pixabay, cc0. None se não é nenhuma."""
    if not isinstance(lic, dict):
        return None
    if lic.get("tipo") == "propria":
        return "propria"
    if lic.get("tipo") != "livre":
        return None
    txt = _sem_acento(" ".join(str(lic.get(k) or "") for k in ("fonte", "nome", "termos_url", "atribuicao")))
    if "pexels" in txt:
        return "pexels"
    if "pixabay" in txt:
        return "pixabay"
    if re.search(r"\bcc0\b|cc-0|creative commons zero|dominio publico|public domain", txt):
        return "cc0"
    return None


def problema_licenca_item(tipo: str, lic: dict | None) -> str | None:
    """Licença por tipo. Trilha segue a regra de sempre (inclui comprada e gerada por IA, como o Lyria com autorização do
    dono); LUT, textura, estilo de legenda e b-roll só entram com Pexels, Pixabay, CC0 ou própria (decisão de 15/12)."""
    prob = problema_licenca(lic)
    if prob or tipo not in TIPOS_ACERVO:
        return prob
    if origem_licenca(lic) is None:
        return (f"licença de {tipo} só entra se for Pexels, Pixabay, CC0 ou própria "
                f"(veio tipo {lic.get('tipo')!r}, fonte {str(lic.get('fonte'))[:40]!r})")
    return None


def _sondar(arq: pathlib.Path) -> dict:
    """largura, altura e duração (vídeo) pelo ffprobe. Arquivo que o ffprobe não lê é recusado."""
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", str(arq)],
                       capture_output=True, text=True, timeout=120)
    try:
        d = json.loads(r.stdout or "{}")
    except ValueError:
        d = {}
    v = next((s for s in d.get("streams") or [] if s.get("codec_type") == "video"), None)
    if r.returncode != 0 or v is None:
        raise ValueError("arquivo de imagem ou vídeo que eu não consigo ler")
    larg, alt = int(v.get("width") or 0), int(v.get("height") or 0)
    rot = 0
    for sd in v.get("side_data_list") or []:          # vídeo de celular gravado em pé com rotação nos metadados
        if "rotation" in sd:
            rot = abs(int(float(sd["rotation"]))) % 180
    if str((v.get("tags") or {}).get("rotate") or "0").lstrip("-") in ("90", "270"):
        rot = 90
    if rot == 90:
        larg, alt = alt, larg
    try:
        dur = float((d.get("format") or {}).get("duration") or v.get("duration") or 0)
    except (TypeError, ValueError):
        dur = 0.0
    return {"largura": larg, "altura": alt, "dur": round(dur, 2), "codec": v.get("codec_name")}


def _texto(f: dict, campo: str, *, minimo: int = 2, maximo: int = 60, obrigatorio: bool = True) -> str | None:
    v = str(f.get(campo) or "").strip()
    if not v:
        if obrigatorio:
            raise ValueError(f"falta {campo} na ficha")
        return None
    if not minimo <= len(v) <= maximo:
        raise ValueError(f"{campo} deve ter de {minimo} a {maximo} letras")
    return v


def conferir_lut(arq: pathlib.Path) -> dict:
    """Filtro de cor .cube (Adobe/Resolve): LUT_3D_SIZE N (2 a 65) com N³ linhas de 3 números, ou LUT_1D_SIZE com N linhas."""
    if arq.suffix.lower() != ".cube":
        raise ValueError("filtro de cor precisa ser um arquivo .cube")
    if arq.stat().st_size > 64 << 20:
        raise ValueError("arquivo .cube grande demais")
    dim = n = None
    linhas = 0
    for bruta in arq.read_text(encoding="utf-8", errors="replace").splitlines():
        ln = bruta.strip()
        if not ln or ln.startswith("#"):
            continue
        cab = ln.split()
        if cab[0] in ("LUT_3D_SIZE", "LUT_1D_SIZE"):
            try:
                dim, n = (3 if cab[0] == "LUT_3D_SIZE" else 1), int(cab[1])
            except (IndexError, ValueError):
                raise ValueError("tamanho do .cube ilegível") from None
            continue
        if cab[0] in ("TITLE", "DOMAIN_MIN", "DOMAIN_MAX", "LUT_3D_INPUT_RANGE", "LUT_1D_INPUT_RANGE"):
            continue
        try:
            nums = [float(x) for x in cab]
        except ValueError:
            raise ValueError(f".cube com linha que não é número: {ln[:40]!r}") from None
        if len(nums) != 3 or not all(np.isfinite(nums)):
            raise ValueError(".cube com linha que não tem 3 números")
        linhas += 1
    if dim is None:
        raise ValueError(".cube sem LUT_3D_SIZE nem LUT_1D_SIZE")
    if dim == 3 and not 2 <= n <= 65:
        raise ValueError("LUT_3D_SIZE fora de 2 a 65")
    if dim == 1 and not 2 <= n <= 65536:
        raise ValueError("LUT_1D_SIZE fora de 2 a 65536")
    esperadas = n ** 3 if dim == 3 else n
    if linhas != esperadas:
        raise ValueError(f".cube incompleto: {linhas} linhas de cor, esperava {esperadas}")
    return {"lut_dim": dim, "lut_tamanho": n}


def modelos_legenda() -> dict[str, set[str]]:
    """{modelo do kit: props de estilo que ele lê}, lido do próprio kit (packages/kit/kit/modelos/legenda*.js). Assim o
    estilo do acervo nunca promete um parâmetro que o kit ignora em silêncio."""
    from motor import config
    out: dict[str, set[str]] = {}
    for js in sorted((config.KIT / "kit" / "modelos").glob("legenda*.js")):
        try:
            txt = js.read_text(encoding="utf-8")
        except OSError:
            continue
        props = set(re.findall(r"\bp\.([A-Za-z_][A-Za-z0-9_]*)", txt))
        if "p.fonte ? p : {}" in txt:                   # 22/12: `e` são os props do estilo com fonte própria
            props |= set(re.findall(r"\be\.([A-Za-z_][A-Za-z0-9_]*)", txt))
            if "cssEstilo(" in txt:                     # contorno e sombra são lidos em kit/destaque.js (cssEstilo)
                props |= {"contorno", "sombra", "corSombra"}
        out[js.stem] = props - _PROPS_DADOS
    return out


def fontes_do_kit() -> dict:
    """{corte: ficha} de packages/kit/assets/fonts/fontes.json (22/12), o que `fonte` e `fonteChave` aceitam."""
    from motor.etapas.montagem.texto_caixas import cortes
    return cortes()


def _regra_prop(modelo: str, nome: str) -> tuple:
    """Como conferir cada prop de estilo (lido dos modelos do kit em 15/12): cor, verdadeiro/falso, espaçamento em "em",
    escolha fixa ou número com faixa. A legenda revelada mede em pixels; as outras, em fração da altura."""
    if nome.startswith("cor"):
        return ("cor",)
    if nome in ("veu", "letras", "fita"):
        return ("bool",)
    if nome in ("espaco", "espacoChave"):
        return ("em",)
    # 22/12 (estilos com fonte própria)
    if nome in ("fonte", "fonteChave"):
        return ("fonte",)
    if nome in ("caixa", "caixaChave"):
        return ("escolha", {"alta", "baixa", "natural"})
    if nome == "sombra":
        return ("escolha", {"suave", "dura", "nenhuma"})
    if nome == "entrada" and modelo != "legenda_revelada":
        return ("escolha", {"pulo", "bate", "sobe", "seca"})
    if nome == "contorno":
        return ("num", 0.04, 0.2)
    if nome == "inclinar":
        return ("num", -4, 4)
    if nome == "escalaChave":
        return ("num", 1.0, 1.6)
    if nome == "entrelinha":
        return ("num", 0.85, 1.4)
    if nome == "balanco":
        return ("num", 0, 1.2)
    if modelo == "legenda_revelada":
        # 16/12 (onda 5): a legenda revelada mede a largura em PIXELS (padrão 820 em legenda_revelada.js); a faixa antiga
        # (0,2 a 1) recusava o estilo certo e aceitava um que virava coluna de 1 px
        return {"x": ("num", 0, 1080), "base": ("num", 0, 1920), "tam": ("num", 24, 260), "largura": ("num", 300, 1000),
                "entrada": ("num", 0, 5), "saida": ("num", 0, 5)}.get(nome, ("num", 0, 1))
    if nome == "saida":
        return ("escolha", {"corte", "fade"})
    if nome in ("y", "largura", "base", "topo", "chaveLargura"):
        return ("num", 0.0, 1.0)
    if nome in ("acima", "abaixo"):
        return ("num", 0.3, 3.0)
    if nome == "tamanhoChave":
        # 16/12 (onda 5): a chave da legenda cinética tem padrão 330 px (legenda_cinetica.js); o teto antigo de 260 recusava
        # estilo com a chave no tamanho de sempre
        return ("num", 24, 420)
    if nome in ("tamanho", "tam"):
        return ("num", 24, 260)
    if nome == "porPagina":
        return ("num", 1, 8)
    if nome == "peso":
        return ("num", 100, 900)
    return ("num", 0, 60)


def conferir_legenda(arq: pathlib.Path) -> dict:
    """Estilo de legenda = JSON {modelo, props}: modelo de legenda do kit e só os props de estilo que ele lê, com cor em
    #rrggbb e número dentro da faixa. Prop desconhecido é recusado (erro de digitação viraria estilo que não aparece)."""
    if arq.suffix.lower() != ".json":
        raise ValueError("estilo de legenda precisa ser um arquivo .json")
    try:
        d = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("estilo de legenda com JSON ilegível") from None
    if not isinstance(d, dict):
        raise ValueError("estilo de legenda deve ser um objeto {modelo, props}")
    modelos = modelos_legenda()
    modelo = d.get("modelo")
    if modelo not in modelos:
        raise ValueError(f"modelo de legenda {modelo!r} não existe no kit (há: {', '.join(sorted(modelos))})")
    props = d.get("props") or {}
    if not isinstance(props, dict) or not props:
        raise ValueError("estilo de legenda sem props")
    sobra = sorted(set(props) - modelos[modelo])
    if sobra:
        raise ValueError(f"{modelo} não lê {', '.join(sobra)}")
    for k, v in props.items():
        regra = _regra_prop(modelo, k)
        if regra[0] == "cor":
            if not (isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v)):
                raise ValueError(f"{k} deve ser uma cor #rrggbb")
        elif regra[0] == "bool":
            if not isinstance(v, bool):
                raise ValueError(f"{k} deve ser verdadeiro ou falso")
        elif regra[0] == "fonte":
            if v not in fontes_do_kit():
                raise ValueError(f"{k}: a fonte {str(v)[:40]!r} não está no kit (assets/fonts/fontes.json)")
        elif regra[0] == "em":
            # 22/12: o aperto negativo (até -0.06em) só no estilo com fonte própria
            if not (isinstance(v, str) and (re.fullmatch(r"(0|[0-2](\.\d{1,3})?)em", v)
                                            or (props.get("fonte") and re.fullmatch(r"-0\.0[0-6]\d?em", v)))):
                raise ValueError(f"{k} deve ser um espaçamento como 0.2em (até 2em)")
        elif regra[0] == "escolha":
            if v not in regra[1]:
                raise ValueError(f"{k} deve ser um de: {', '.join(sorted(regra[1]))}")
        else:
            lo, hi = regra[1], regra[2]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not np.isfinite(v) or not lo <= v <= hi:
                raise ValueError(f"{k} deve ser número entre {lo:g} e {hi:g}")
    so_com_fonte = sorted(set(props) & _SO_COM_FONTE)
    if so_com_fonte and not props.get("fonte") and modelo in LEGENDA_NO_FILME:
        raise ValueError(f"{', '.join(so_com_fonte)} só vale com `fonte` (sem ela o kit ignora)")
    return {"modelo": modelo, "props": props}


# 22/12: campos que o kit só lê no estilo com fonte própria (`p.fonte ? p : {}` nos modelos)
_SO_COM_FONTE = {"fonteChave", "caixa", "caixaChave", "espacoChave", "entrelinha", "inclinar", "corContorno", "contorno", "sombra",
                 "corSombra", "escalaChave", "corFala", "corFita", "fita", "balanco", "entrada"}

ETIQUETAS_MAX = 12


def etiquetas_da_ficha(f: dict) -> list[str]:
    """16/12 (onda 5): etiquetas de todo tipo do acervo (lista de até 12 palavras curtas, minúsculas, sem repetir). Por quê:
    o diretor escolhe LUT, textura, estilo de legenda e b-roll pelo prompt; só título e clima não bastavam para ele achar
    "papel", "noturno" ou "academia". Aceita `etiquetas` ou `tags` (o nome que o b-roll já usava)."""
    bruto = f.get("etiquetas")
    if bruto is None:
        # 16/12 (fechamento da onda 5, achado do revisor): `tags` é o campo ANTIGO (só o b-roll lia). Ficha antiga de LUT,
        # textura ou legenda com `tags` em outro formato passava antes (o campo era ignorado) e não pode virar recusa agora:
        # texto vira lista pela vírgula; qualquer outra coisa é ignorada. Só `etiquetas` (o campo novo) é conferido a rigor.
        bruto = f.get("tags") or []
        if isinstance(bruto, str):
            bruto = [t for t in bruto.split(",")]
        if not isinstance(bruto, list):
            bruto = []
        bruto = [t for t in bruto if isinstance(t, str) and len(t) <= 40][:40]
    if not isinstance(bruto, list) or len(bruto) > 40 or any(not isinstance(t, str) or len(t) > 40 for t in bruto):
        raise ValueError(f"etiquetas: lista de até 40 palavras curtas (ficam as {ETIQUETAS_MAX} primeiras)")
    out: list[str] = []
    for t in bruto:
        t = " ".join(t.strip().lower().split())
        if t and t not in out:
            out.append(t)
    return out[:ETIQUETAS_MAX]            # b-roll antigo com até 20 tags continua entrando: as 12 primeiras viram etiqueta


def conferir_ficha(tipo: str, arq: pathlib.Path, f: dict) -> dict:
    """Ficha mínima por tipo + medidas do arquivo. Devolve os campos que vão para a biblioteca; erro explica o que falta.
    16/12 (onda 5): todo tipo leva `etiquetas` (opcional; ficha antiga sem etiqueta continua valendo)."""
    out = _conferir_ficha_tipo(tipo, arq, f)
    et = etiquetas_da_ficha(f)
    if et:
        out["etiquetas"] = et
    return out


def _conferir_ficha_tipo(tipo: str, arq: pathlib.Path, f: dict) -> dict:
    if tipo == "lut":
        out = conferir_lut(arq)
        out.update({k: _texto(f, k, maximo=160 if k == "descricao" else 80, obrigatorio=False) for k in ("clima", "ambiente", "descricao")})
        inten = f.get("intensidade", 1.0)
        if isinstance(inten, bool) or not isinstance(inten, (int, float)) or not 0.05 <= float(inten) <= 1.0:
            raise ValueError("intensidade do filtro vai de 0,05 a 1")
        out["intensidade"] = float(inten)
        out.update(_meta_lut(f))                 # 16/12 (onda 8): família, força, usos e prova de pele não se perdem mais
        return {k: v for k, v in out.items() if v is not None}
    if tipo == "legenda":
        out = conferir_legenda(arq)
        out.update({k: _texto(f, k, maximo=160 if k == "descricao" else 80, obrigatorio=False) for k in ("clima", "descricao")})
        out.update(_meta_legenda(f))             # 16/12 (onda 8): em que fundo o estilo lê e o contraste medido
        return {k: v for k, v in out.items() if v is not None}
    if tipo == "textura":
        ext = arq.suffix.lower()
        if ext not in EXT_IMAGEM + EXT_VIDEO:
            raise ValueError("textura precisa ser imagem (png, jpg, webp) ou vídeo (mp4, mov, webm)")
        cat = str(f.get("categoria") or "").strip()
        if cat not in CATEGORIAS_TEXTURA:
            raise ValueError(f"categoria da textura deve ser uma de: {', '.join(CATEGORIAS_TEXTURA)}")
        mistura = str(f.get("mistura") or CATEGORIAS_TEXTURA[cat])
        if mistura not in MISTURAS:
            raise ValueError(f"mistura deve ser uma de: {', '.join(MISTURAS)}")
        m = _sondar(arq)
        if min(m["largura"], m["altura"]) < LADO_MIN_PX:
            raise ValueError(f"textura pequena demais ({m['largura']}x{m['altura']}); o menor lado precisa de {LADO_MIN_PX} px")
        video = ext in EXT_VIDEO
        if video and m["dur"] < 1.0:
            raise ValueError("textura em vídeo precisa de pelo menos 1 s")
        return {"categoria": cat, "mistura": mistura, "midia": "video" if video else "imagem", "largura": m["largura"],
                "altura": m["altura"], **({"dur": m["dur"]} if video else {}),
                **{k: v for k, v in {"descricao": _texto(f, "descricao", maximo=160, obrigatorio=False),
                                     "clima": _texto(f, "clima", maximo=80, obrigatorio=False)}.items() if v}}
    if tipo == "broll":
        if arq.suffix.lower() not in EXT_VIDEO:
            raise ValueError("b-roll precisa ser vídeo (mp4, mov, webm)")
        tema, lugar = _texto(f, "tema"), _texto(f, "lugar")
        ori = str(f.get("orientacao") or "").strip()
        if ori not in ("vertical", "horizontal"):
            raise ValueError("orientacao do b-roll deve ser vertical ou horizontal")
        m = _sondar(arq)
        medida = "vertical" if m["altura"] > m["largura"] else "horizontal" if m["largura"] > m["altura"] else "quadrado"
        if medida != ori:
            raise ValueError(f"a ficha diz {ori}, mas o vídeo é {medida} ({m['largura']}x{m['altura']})")
        if min(m["largura"], m["altura"]) < LADO_MIN_PX:
            raise ValueError(f"b-roll pequeno demais ({m['largura']}x{m['altura']}); o menor lado precisa de {LADO_MIN_PX} px")
        if not BROLL_DUR[0] <= m["dur"] <= BROLL_DUR[1]:
            raise ValueError(f"b-roll deve ter de {BROLL_DUR[0]:g} a {BROLL_DUR[1]:g} s (tem {m['dur']:g} s)")
        tags = f.get("tags") or []
        if not isinstance(tags, list) or len(tags) > 20 or any(not isinstance(t, str) or len(t) > 40 for t in tags):
            raise ValueError("tags do b-roll: lista de até 20 palavras curtas")
        return {"tema": tema, "lugar": lugar, "orientacao": ori, "largura": m["largura"], "altura": m["altura"], "dur": m["dur"],
                **({"tags": [t.strip() for t in tags if t.strip()]} if tags else {}),
                **{k: v for k, v in {"clima": _texto(f, "clima", maximo=80, obrigatorio=False),
                                     "descricao": _texto(f, "descricao", maximo=160, obrigatorio=False)}.items() if v}}
    raise ValueError(f"tipo de acervo desconhecido: {tipo!r}")


def registrar_midia(cfg, arm, arquivo: pathlib.Path, *, tipo: str, ident: str, titulo: str, licenca: dict, ficha: dict,
                    sha256: str) -> dict:
    """Registra LUT, textura, estilo de legenda ou b-roll: confere ficha e licença, grava o arquivo em
    `biblioteca/<tipo>s/<id><ext>` e a ficha em `<dados>/biblioteca/<tipo>s.json`. Mesmo id substitui (não duplica)."""
    if tipo not in TIPOS_ACERVO:
        raise ValueError(f"tipo de acervo desconhecido: {tipo!r}")
    if not ID_OK.match(str(ident or "")):
        raise ValueError("id do acervo inválido")
    prob = problema_licenca_item(tipo, licenca)
    if prob:
        raise ValueError(prob)
    campos = completar_pelo_pacote(tipo, ident, conferir_ficha(tipo, arquivo, ficha))
    chave = f"biblioteca/{PASTA_TIPO[tipo]}/{ident}{arquivo.suffix.lower()}"
    with trava(cfg):
        itens = ler(cfg, tipo)
        arm.gravar(chave, arquivo)
        item = {"id": ident, "tipo": tipo, "titulo": (titulo or ident).strip()[:80], "chave": chave, "ativo": True, **campos,
                "licenca": {**{k: licenca.get(k) for k in ("tipo", "fonte", "autor", "termos_url", "atribuicao")},
                            "origem": origem_licenca(licenca), "uso_comercial": True, "registrado_em": _agora()},
                "sha256_origem": sha256, "bytes": arquivo.stat().st_size}
        velho = next((i for i in itens if i.get("id") == ident), None)
        if velho and velho.get("chave") != chave:           # trocou de extensão (jpg -> png): o arquivo antigo sai
            try:
                arm.apagar(velho["chave"])
            except Exception:  # noqa: BLE001 - sobra no armazenamento não quebra o registro
                pass
        itens = [i for i in itens if i.get("id") != ident] + [item]
        _gravar(cfg, tipo, itens)
        return item


def acervo_valido(cfg, tipo: str, arm=None) -> tuple[list[dict], list[str]]:
    """(itens que a montagem pode usar, avisos do que ficou de fora) para lut, textura, legenda ou broll."""
    ok, fora = [], []
    for i in ler(cfg, tipo):
        if i.get("ativo") is False:
            continue
        prob = problema_licenca_item(tipo, i.get("licenca"))
        if prob:
            fora.append(f"{tipo} {i.get('id')}: {prob}")
        elif arm is not None and not _audio_ok(arm, i):
            fora.append(f"{tipo} {i.get('id')}: arquivo não encontrado")
        else:
            ok.append(i)
    return ok, fora


def listar_acervo(cfg, arm=None) -> dict:
    out = {}
    for tipo in TIPOS_ACERVO:
        lista = []
        for i in ler(cfg, tipo):
            prob = problema_licenca_item(tipo, i.get("licenca"))
            lista.append({**{k: v for k, v in i.items() if k not in ("chave", "sha256_origem")},
                          "pode_usar": bool(i.get("ativo", True)) and prob is None and (arm is None or _audio_ok(arm, i)),
                          "problema": prob})
        out[PASTA_TIPO[tipo]] = lista
    return out


# ================================================================ catálogo por tipo para o prompt do diretor (onda 5, 16/12)
# Por quê (docs/releitura-editor-2026-12-15.md, onda 5: "caixa de ferramentas escrita no prompt... o diretor só promete o que
# existe"): o acervo cresceu (trilhas, filtros de cor, texturas, estilos de legenda, b-roll) e o diretor não tinha como saber o
# que há. `catalogo_por_tipo` devolve só o que a montagem PODE usar (ativo, licença válida, arquivo presente quando há
# armazenamento), em fichas curtas com id, título, etiquetas e o que muda a escolha de cada tipo; `texto_para_diretor` vira
# isso em linhas para o prompt (o mesmo texto para Claude e Gemini). Ficha antiga sem etiqueta sai com etiqueta vazia.
TIPOS_LISTA = ("trilha", "lut", "textura", "legenda", "broll")
_CAMPOS_DIRETOR = {
    "trilha": ("clima", "genero", "energia", "bpm", "dur", "tom"),
    "lut": ("clima", "ambiente", "intensidade"),
    "textura": ("categoria", "mistura", "midia", "clima"),
    "legenda": ("modelo", "clima"),
    "broll": ("tema", "lugar", "orientacao", "dur", "clima"),
}


def _ficha_diretor(tipo: str, i: dict) -> dict:
    out = {"id": i.get("id"), "titulo": i.get("titulo") or i.get("id"),
           "etiquetas": list(i.get("etiquetas") or i.get("tags") or [])[:ETIQUETAS_MAX]}
    for k in _CAMPOS_DIRETOR[tipo]:
        if i.get(k) not in (None, "", []):
            out[k] = i[k]
    if i.get("descricao"):
        out["descricao"] = str(i["descricao"])[:160]
    return out


def catalogo_por_tipo(cfg, arm=None, tipos=None) -> dict[str, list[dict]]:
    """{tipo: [ficha curta]} do que pode entrar num filme agora, para trilha, lut, textura, legenda e broll (ou só `tipos`).
    Tipo desconhecido é erro (o diretor não pode pedir uma categoria que o motor não sabe montar)."""
    pedidos = list(TIPOS_LISTA if tipos is None else ([tipos] if isinstance(tipos, str) else tipos))
    ruins = [t for t in pedidos if t not in TIPOS_LISTA]
    if ruins:
        raise ValueError(f"tipo de acervo desconhecido: {', '.join(map(repr, ruins))} (há: {', '.join(TIPOS_LISTA)})")
    out: dict[str, list[dict]] = {}
    for tipo in pedidos:
        itens = trilhas_disponiveis(cfg, arm)[0] if tipo == "trilha" else acervo_valido(cfg, tipo, arm)[0]
        out[tipo] = sorted((_ficha_diretor(tipo, i) for i in itens), key=lambda x: str(x["id"]))
    return out


_NOMES_TIPO = {"trilha": "Trilhas", "lut": "Filtros de cor (LUT)", "textura": "Texturas", "legenda": "Estilos de legenda",
               "broll": "B-roll"}


def texto_para_diretor(cfg, arm=None, tipos=None, *, max_por_tipo: int = 8) -> str:
    """O catálogo em linhas curtas para o prompt: «- id: título [etiquetas] (campo valor; ...)». Tipo vazio diz que está vazio
    (o diretor não inventa um item que não existe). 16/12 (fechamento): padrão de 8 por tipo (era 40: até ~22 mil caracteres
    nos 5 tipos); o prompt do diretor ainda passa pela caixa de ferramentas, que resume dentro do teto."""
    cat = catalogo_por_tipo(cfg, arm, tipos)
    linhas = []
    for tipo, itens in cat.items():
        linhas.append(f"{_NOMES_TIPO[tipo]} ({len(itens)}):" if itens else f"{_NOMES_TIPO[tipo]}: nenhum no acervo (não prometa).")
        for i in itens[:max_por_tipo]:
            extra = "; ".join(f"{k} {i[k]}" for k in _CAMPOS_DIRETOR[tipo] if k in i)
            et = f" [{', '.join(i['etiquetas'])}]" if i["etiquetas"] else ""
            linhas.append(f"- {i['id']}: {i['titulo']}{et}" + (f" ({extra})" if extra else ""))
        if len(itens) > max_por_tipo:
            linhas.append(f"- ... e mais {len(itens) - max_por_tipo}")
    return "\n".join(linhas)


# ---------------------------------------------------------------- pacote (zip com indice.json)
def extrair_pacote(zip_arq: pathlib.Path, destino: pathlib.Path) -> pathlib.Path:
    """Abre o zip com cuidado (sem caminho para fora, sem link simbólico, sem zip-bomba, com espaço no disco) e devolve a
    pasta onde está o `indice.json`."""
    import shutil
    import zipfile
    try:
        z = zipfile.ZipFile(zip_arq)
    except zipfile.BadZipFile:
        raise ValueError("o arquivo enviado não é um zip") from None
    with z:
        infos = z.infolist()
        if len(infos) > MAX_ENTRADAS_ZIP:
            raise ValueError(f"zip com {len(infos)} arquivos: o limite por pacote é {MAX_ENTRADAS_ZIP}")
        total = 0
        for i in infos:
            n = i.filename
            if n.startswith("/") or "\\" in n or ".." in pathlib.PurePosixPath(n).parts or re.match(r"^[A-Za-z]:", n):
                raise ValueError(f"zip com caminho suspeito: {n[:80]}")
            if (i.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError(f"zip com link simbólico: {n[:80]}")
            total += i.file_size
        if total > MAX_DESCOMPACTADO:
            raise ValueError(f"o pacote aberto passa de {MAX_DESCOMPACTADO >> 30} GB; divida em pacotes menores")
        destino.mkdir(parents=True, exist_ok=True)
        livre = shutil.disk_usage(destino).free
        if total + (512 << 20) > livre:
            raise ValueError(f"sem espaço no disco do servidor para abrir o pacote ({total >> 20} MB; livres {livre >> 20} MB)")
        z.extractall(destino)
    achados = sorted(destino.rglob("indice.json"), key=lambda p: len(p.parts))
    if not achados:
        raise ValueError("o pacote não tem indice.json")
    return achados[0].parent


def itens_do_indice(ind: dict) -> list[tuple[str, dict]]:
    """[(tipo, ficha)] das listas `trilhas`, `luts`, `texturas`, `legendas`, `brolls` e da lista genérica `itens` (com tipo)."""
    out = []
    for chave, tipo in CHAVES_INDICE.items():
        for f in ind.get(chave) or []:
            if isinstance(f, dict):
                out.append((tipo, f))
    for f in ind.get("itens") or []:
        if isinstance(f, dict):
            out.append((str(f.get("tipo") or ""), f))
    return out


def _arquivo_do_item(pasta: pathlib.Path, f: dict) -> pathlib.Path:
    nome = str(f.get("arquivo") or "")
    rel = pathlib.PurePosixPath(nome)
    if not nome or rel.is_absolute() or ".." in rel.parts or "\\" in nome:
        raise ValueError("nome de arquivo inválido")
    arq = (pasta / rel).resolve()
    if pasta.resolve() not in arq.parents or not arq.is_file():
        raise ValueError("arquivo não está no pacote")
    return arq


def conferir_pacote(pasta: pathlib.Path) -> tuple[list[dict], list[str]]:
    """(itens prontos, problemas) sem gravar nada. Cada item pronto: {tipo, id, arquivo (Path), sha256, ficha}. Confere tipo,
    id, arquivo dentro do pacote, sha256 da ficha e licença do tipo. As medidas de mídia (ffprobe, .cube, estilo) ficam para
    o registro, que recusa o item com o motivo."""
    try:
        ind = json.loads((pasta / "indice.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("indice.json ilegível") from None
    if not isinstance(ind, dict):
        raise ValueError("indice.json deve ser um objeto")
    ok, erros, vistos = [], [], set()
    for tipo, f in itens_do_indice(ind):
        ident = str(f.get("id") or "")
        rot = f"{tipo or '?'} {ident or '?'}"
        if tipo not in TIPOS_PACOTE:
            erros.append(f"{rot}: tipo desconhecido (aceitos: {', '.join(TIPOS_PACOTE)})")
            continue
        if not ID_OK.match(ident):
            erros.append(f"{rot}: id inválido")
            continue
        if (tipo, ident) in vistos:
            erros.append(f"{rot}: id repetido no índice")
            continue
        vistos.add((tipo, ident))
        if f.get("aceita") is False or (tipo == "trilha" and not f.get("aceita")):
            erros.append(f"{rot}: a catalogação não aceitou")
            continue
        try:
            arq = _arquivo_do_item(pasta, f)
        except ValueError as e:
            erros.append(f"{rot}: {e}")
            continue
        if tipo == "trilha" and arq.suffix.lower() not in EXT_AUDIO_PACOTE:
            erros.append(f"{rot}: trilha precisa ser áudio")
            continue
        sha = _sha256(arq)
        if sha != str(f.get("sha256") or "").lower():
            erros.append(f"{rot}: o arquivo não é o da ficha (sha256 diferente)")
            continue
        prob = problema_licenca_item(tipo, f.get("licenca"))
        if prob:
            erros.append(f"{rot}: {prob}")
            continue
        ok.append({"tipo": tipo, "id": ident, "arquivo": arq, "sha256": sha, "ficha": f})
    return ok, erros


def _ja_esta(cfg, arm, tipo: str, ident: str, sha: str) -> bool:
    i = next((x for x in ler(cfg, tipo) if x.get("id") == ident), None)
    return bool(i) and i.get("sha256_origem") == sha and i.get("ativo") is not False and (arm is None or _audio_ok(arm, i))


def registrar_pacote(cfg, arm, pasta: pathlib.Path, *, so: set[str] | None = None, avisar=None) -> dict:
    """Confere e registra todo o pacote. Item igual ao que já está (mesmo tipo, id e sha256, ativo e com arquivo) é pulado;
    sha256 novo substitui; item com problema fica de fora com o motivo; item retirado pelo dono fica retirado. Nunca duplica."""
    prontos, fora = conferir_pacote(pasta)
    res = {"novos": [], "atualizados": [], "iguais": [], "retirados": [], "fora": list(fora), "metadados": []}
    for it in prontos:
        tipo, ident, f = it["tipo"], it["id"], it["ficha"]
        if so and ident not in so:
            continue
        rot = f"{tipo} {ident}"
        # 15/12 (fechamento da onda 3): item que o dono tirou de uso (POST /v1/biblioteca/<tipo>/<id>/retirar) não volta por
        # reenviar o pacote. Antes, _ja_esta não o via como igual e registrar/registrar_midia gravavam "ativo": True por cima do
        # retirado_em: o b-roll ou a trilha que ele não quer mais voltava aos filmes sem ninguém pedir. Para voltar, só a mão.
        if any(x.get("id") == ident and x.get("ativo") is False for x in ler(cfg, tipo)):
            res["retirados"].append(f"{rot}: retirado pelo dono; o pacote não o põe de volta")
            continue
        if _ja_esta(cfg, arm, tipo, ident, it["sha256"]):
            # 16/12 (onda 8): arquivo igual, ficha nova. Antes o item era pulado inteiro e a família, a força, os usos, a
            # prova de pele e a categoria do pacote grande nunca chegavam a quem subiu o pacote com o motor de antes. O
            # arquivo não é regravado; só a ficha (`metadados` diz quais). Continua contando como "igual".
            try:
                if tipo != "trilha" and atualizar_ficha(cfg, tipo, ident, it["arquivo"], f):
                    res["metadados"].append(rot)
            except Exception:  # noqa: BLE001 - ficha que não confere não mexe no que já está registrado
                pass
            res["iguais"].append(rot)
            continue
        existia = any(x.get("id") == ident for x in ler(cfg, tipo))
        try:
            if tipo == "trilha":
                lic = {k: f["licenca"].get(k) for k in ("tipo", "fonte", "autor", "termos_url", "atribuicao", "uso_comercial")}
                registrar(cfg, arm, it["arquivo"], tipo="trilha", titulo=f.get("titulo") or ident, licenca=lic, clima=f.get("clima"),
                          ident=ident, geracao=f.get("geracao") or None, sha256_origem=it["sha256"],
                          ficha={k: f.get(k) for k in CAMPOS_SUBIR_TRILHA if f.get(k) is not None})
            else:
                registrar_midia(cfg, arm, it["arquivo"], tipo=tipo, ident=ident, titulo=f.get("titulo") or ident,
                                licenca=f["licenca"], ficha=f, sha256=it["sha256"])
        except Exception as e:  # noqa: BLE001 - um item ruim não derruba o pacote; o motivo vai para o dono
            res["fora"].append(f"{rot}: {str(e)[:200]}")
            continue
        res["atualizados" if existia else "novos"].append(rot)
        if avisar:
            avisar(rot)
    res["por_tipo"] = {t: sum(1 for k in ("novos", "atualizados", "iguais") for r in res[k] if r.split(" ", 1)[0] == t)
                       for t in TIPOS_PACOTE}
    return res


# ================================================================ acervo navegável por família (onda 8, 16/12/2026)
# Por quê (ordens do dono de 16/12: «preciso ter um banco de dados bem grande pra ter infinitas possibilidades» e «as edições
# são sempre no mesmo padrão»): o diretor via só a contagem por tipo (a lista de 8 por tipo nunca cabia na caixa de
# ferramentas) e o prompt dizia que filtro, textura e legenda não entravam pela direção. Agora ele vê o acervo INTEIRO
# resumido (filtros por família com as forças, texturas por categoria, legendas por personalidade, trilhas por clima e bpm),
# escolhe família + intenção, e o motor sorteia um item dentro dela, fora do que os últimos filmes usaram. Família que o
# servidor não tem cai na parente mais próxima, com registro; nunca quebra.
# Metadado: o pacote grande traz família, força, usos e a prova de pele na ficha; para o que subiu com o motor de antes (que
# jogava isso fora), o mesmo dado vem de `motor/ferramentas/acervo_grande.json`, pelo id.
FORCAS = ("suave", "media", "forte")
PERSONALIDADE_LEGENDA = {"legenda": "classica", "legenda_adesivo": "adesivo", "legenda_cinetica": "cinetica",
                         "legenda_cinema": "cinema", "legenda_letra": "letra", "legenda_revelada": "revelada"}
# modelos que o overlay pagina a partir das palavras ditas e que a régua de texto (montagem/texto_caixas) mede: só estes entram
# num filme pelo acervo. `legenda_letra` (um bloco só, sem página) e `legenda_revelada` (frase inteira, do formato revelação)
# continuam sendo dos formatos que já os usam.
LEGENDA_NO_FILME = ("legenda", "legenda_adesivo", "legenda_cinetica", "legenda_cinema")
CONTRASTE_LEGENDA_MIN = 4.5                       # o mesmo mínimo da conferência (qa/legenda_contraste) e do kit
CATEGORIA_MAE = {"vhs": "arranhado", "crt": "arranhado", "vinheta": "vazamento_luz", "gradiente": "vazamento_luz",
                 "halacao": "vazamento_luz"}       # de onde cada categoria nova saiu (parente mais próxima)
ARQ_PACOTE = pathlib.Path(__file__).with_name("ferramentas") / "acervo_grande.json"
CAMPOS_META = {"lut": ("clima", "ambiente", "descricao", "intensidade", "familia", "forca", "usos", "pele", "etiquetas"),
               "textura": ("categoria", "mistura", "descricao", "clima", "etiquetas"),
               "legenda": ("clima", "descricao", "fundo", "contraste", "serve", "nao_serve", "etiquetas"),
               "broll": ("tema", "lugar", "tags", "clima", "descricao", "etiquetas")}
_PACOTE_MEMO: dict = {}
_ESTILO_MEMO: dict = {}


def meta_do_pacote() -> dict:
    """O metadado do pacote grande, pelo id: {"lut": {id: {familia, forca, usos, clima}}, "textura": {id: {categoria}},
    "reprovados_pele": {id antigo: id protegido | None}, "familias_lut": {id: nome}}. Arquivo ausente ou ilegível: tudo
    vazio (o acervo segue navegável só com o que a ficha de cada item traz)."""
    try:
        st = ARQ_PACOTE.stat()
        chave = (st.st_mtime_ns, st.st_size)
    except OSError:
        return {"lut": {}, "textura": {}, "reprovados_pele": {}, "familias_lut": {}}
    if _PACOTE_MEMO.get("chave") == chave:
        return _PACOTE_MEMO["meta"]
    try:
        d = json.loads(ARQ_PACOTE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    lut: dict = {}
    for ident, m in (d.get("base_meta") or {}).items():
        if isinstance(m, dict):
            lut[str(ident)] = {k: m[k] for k in ("familia", "forca", "usos") if m.get(k)}
    for it in d.get("luts") or []:
        if isinstance(it, dict) and it.get("id"):
            lut[str(it["id"])] = {k: it[k] for k in ("familia", "forca", "usos", "clima") if it.get(k)}
    finas = {str(k): str(v) for k, v in (d.get("categorias_finas") or {}).items() if v in CATEGORIAS_TEXTURA}
    textura: dict = {}
    for it in d.get("texturas") or []:
        if isinstance(it, dict) and it.get("id"):
            cat = finas.get(str(it["id"])) or it.get("categoria")
            textura[str(it["id"])] = {"categoria": cat}
            if it.get("video"):
                textura[f"{it['id']}-loop"] = {"categoria": cat}      # a versão em vídeo do mesmo item (acervo_gerar)
    for ident, cat in finas.items():
        textura.setdefault(ident, {"categoria": cat})
    meta = {"lut": lut, "textura": textura, "familias_lut": dict(d.get("familias_lut") or {}),
            "reprovados_pele": {str(k): (str(v) if v else None) for k, v in (d.get("reprovados_pele") or {}).items()}}
    _PACOTE_MEMO.update(chave=chave, meta=meta)
    return meta


def _estilo_do_kit(ident: str) -> dict:
    """{fundo, contraste} do estilo de legenda de mesmo id no kit (packages/kit/estilos/legendas/<id>.json); {} sem ele."""
    if ident in _ESTILO_MEMO:
        return _ESTILO_MEMO[ident]
    out: dict = {}
    try:
        from motor import config
        if ID_OK.match(str(ident or "")):
            d = json.loads((config.KIT / "estilos" / "legendas" / f"{ident}.json").read_text(encoding="utf-8"))
            out = _meta_legenda(d.get("ficha") or {})
    except (OSError, ValueError, AttributeError):
        out = {}
    _ESTILO_MEMO[ident] = out
    return out


def _meta_lut(f: dict) -> dict:
    """família, força, usos e prova de pele da ficha de um filtro (opcionais; valor estranho é ignorado, nunca recusa o item)."""
    out: dict = {}
    fam = f.get("familia")
    if isinstance(fam, str) and 1 < len(fam.strip()) <= 40:
        out["familia"] = fam.strip()
    if f.get("forca") in FORCAS:
        out["forca"] = f["forca"]
    usos = f.get("usos")
    if isinstance(usos, list):
        us = list(dict.fromkeys(u.strip() for u in usos if isinstance(u, str) and 0 < len(u.strip()) <= 30))[:8]
        if us:
            out["usos"] = us
    pele = f.get("pele")
    if isinstance(pele, bool):
        out["pele"] = {"passa": pele}
    elif isinstance(pele, dict):
        # a medida da prova (giro de matiz, croma, luz, estouro) em números curtos; `passa` ausente = passou (o gerador só
        # põe no pacote o que passou)
        med = {str(k)[:24]: round(float(v), 3) for k, v in list(pele.items())[:16]
               if isinstance(v, (int, float)) and not isinstance(v, bool) and np.isfinite(v)}
        out["pele"] = {**med, "passa": bool(pele.get("passa", True))}
    return out


# 22/12 (o estilo de academia sorteado num filme de açougue): os assuntos que um filme pode ter. A ficha do estilo diz em quais ele
# serve (`serve`) e em quais NUNCA entra (`nao_serve`); o assunto do filme sai do pedido (etapas/tipografia.assuntos_do_filme).
ASSUNTOS = ("varejo", "comida", "festa", "esporte", "servico", "institucional", "emocional", "bastidor")


def _assuntos(v) -> list[str]:
    return [a for a in ASSUNTOS if a in v] if isinstance(v, (list, tuple, set)) else []


def _meta_legenda(f: dict) -> dict:
    """Em que fundo o estilo lê (`fundo`: qualquer, claro, escuro), o contraste medido {claro, escuro, minimo} e os assuntos em
    que ele serve e não serve (22/12)."""
    out: dict = {}
    for k in ("serve", "nao_serve"):
        if _assuntos(f.get(k)):
            out[k] = _assuntos(f[k])
    fundo = f.get("fundo")
    if isinstance(fundo, str) and 0 < len(fundo.strip()) <= 20:
        out["fundo"] = fundo.strip()
    ct = f.get("contraste")
    if isinstance(ct, dict):
        med = {k: round(float(ct[k]), 2) for k in ("claro", "escuro", "minimo")
               if isinstance(ct.get(k), (int, float)) and not isinstance(ct.get(k), bool) and np.isfinite(ct[k])}
        if med:
            out["contraste"] = med
    return out


def completar_pelo_pacote(tipo: str, ident: str, campos: dict) -> dict:
    """Os campos de um item com o que o pacote grande sabe dele pelo id e a ficha não trouxe: família, força e usos do filtro;
    a categoria nova da textura (vhs, crt, vinheta, gradiente, halacao); fundo e contraste do estilo de legenda."""
    out = dict(campos)
    meta = meta_do_pacote()
    if tipo == "lut":
        m = meta["lut"].get(str(ident)) or {}
        for k in ("familia", "forca", "usos"):
            if k not in out and m.get(k):
                out[k] = m[k]
    elif tipo == "textura":
        fina = (meta["textura"].get(str(ident)) or {}).get("categoria")
        if fina in CATEGORIAS_TEXTURA and CATEGORIA_MAE.get(fina) == out.get("categoria"):
            out["categoria"] = fina                # o pacote de antes dizia "arranhado"; o item é da categoria nova
    elif tipo == "legenda":
        e = _estilo_do_kit(str(ident))
        for k in ("fundo", "contraste", "serve", "nao_serve"):    # 22/12: os assuntos chegam ao que já subiu, sem reenviar pacote
            if k not in out and e.get(k):
                out[k] = e[k]
    return out


def atualizar_ficha(cfg, tipo: str, ident: str, arq: pathlib.Path, f: dict) -> bool:
    """Regrava SÓ a ficha (campos de CAMPOS_META e o título) de um item que já está registrado com o mesmo arquivo. Campo que
    a ficha nova não traz fica como está (reenviar um pacote antigo nunca apaga dado). Devolve se algo mudou."""
    if tipo not in CAMPOS_META:
        return False
    campos = conferir_ficha(tipo, arq, f)
    with trava(cfg):
        itens = ler(cfg, tipo)
        velho = next((x for x in itens if x.get("id") == ident), None)
        if velho is None:
            return False
        novo = dict(velho)
        for k in CAMPOS_META[tipo]:
            if k in campos:
                novo[k] = campos[k]
        # o que nem a ficha nova nem o registro têm vem do metadado do pacote, pelo id (nunca por cima do que já está)
        novo.update(completar_pelo_pacote(tipo, ident, {k: novo[k] for k in CAMPOS_META[tipo] if k in novo}))
        if isinstance(f.get("titulo"), str) and f["titulo"].strip():
            novo["titulo"] = f["titulo"].strip()[:80]
        if novo == velho:
            return False
        novo["ficha_atualizada_em"] = _agora()
        _gravar(cfg, tipo, [novo if x.get("id") == ident else x for x in itens])
        return True


def prova_de_pele(item: dict) -> bool | None:
    """True = o filtro passou na prova de pele; False = reprovou (os 9 de antes da prova); None = nunca foi provado (filtro
    que o dono subiu por fora do pacote)."""
    p = item.get("pele")
    if isinstance(p, dict) and "passa" in p:
        return bool(p["passa"])
    meta = meta_do_pacote()
    ident = str(item.get("id") or "")
    if ident in meta["reprovados_pele"]:
        return False
    return True if ident in meta["lut"] else None


def ficha_navegavel(tipo: str, i: dict) -> dict:
    """A ficha de um item para a navegação por família (o que a escolha e o sorteio leem)."""
    ident = str(i.get("id"))
    out = {"id": ident, "titulo": i.get("titulo") or ident, "etiquetas": list(i.get("etiquetas") or i.get("tags") or [])[:ETIQUETAS_MAX]}
    if tipo == "lut":
        c = completar_pelo_pacote("lut", ident, {k: i[k] for k in ("familia", "forca", "usos") if i.get(k)})
        out.update(familia=c.get("familia") or "outros", forca=c.get("forca") if c.get("forca") in FORCAS else "media",
                   usos=list(c.get("usos") or []), clima=i.get("clima") or (meta_do_pacote()["lut"].get(ident) or {}).get("clima"),
                   pele=prova_de_pele(i), intensidade=i.get("intensidade"))
    elif tipo == "textura":
        c = completar_pelo_pacote("textura", ident, {"categoria": i.get("categoria")})
        out.update(categoria=c.get("categoria") or "outras", mistura=i.get("mistura"), midia=i.get("midia") or "imagem")
    elif tipo == "legenda":
        c = completar_pelo_pacote("legenda", ident, {k: i[k] for k in ("fundo", "contraste", "serve", "nao_serve") if i.get(k)})
        ct = c.get("contraste") or {}
        pior = min((ct[k] for k in ("claro", "escuro") if k in ct), default=None)
        provado = c.get("fundo") == "qualquer" and pior is not None and pior >= float(ct.get("minimo") or CONTRASTE_LEGENDA_MIN)
        out.update(modelo=i.get("modelo"), personalidade=PERSONALIDADE_LEGENDA.get(str(i.get("modelo")), "outras"),
                   clima=i.get("clima"), fundo=c.get("fundo"), contraste=pior, props=dict(i.get("props") or {}),
                   no_filme=i.get("modelo") in LEGENDA_NO_FILME, provado=bool(provado),
                   serve=list(c.get("serve") or []), nao_serve=list(c.get("nao_serve") or []))
    elif tipo == "trilha":
        out.update(clima=clima_canonico(i.get("clima")) or (str(i.get("clima")).strip().lower()[:24] if i.get("clima") else "sem clima"),
                   bpm=i.get("bpm"), energia=i.get("energia"))
    return out


TIPOS_NAVEGAVEIS = ("lut", "textura", "legenda", "trilha")


def acervo_navegavel(cfg, arm=None, tipos=None) -> dict[str, list[dict]]:
    """{tipo: [ficha navegável]} do que pode entrar num filme agora (ativo, licença válida, arquivo presente), por id. Tipo
    ilegível vira lista vazia (a navegação nunca derruba a direção)."""
    out: dict[str, list[dict]] = {}
    for tipo in (TIPOS_NAVEGAVEIS if tipos is None else tipos):
        try:
            itens = trilhas_disponiveis(cfg, arm)[0] if tipo == "trilha" else acervo_valido(cfg, tipo, arm)[0]
            out[tipo] = sorted((ficha_navegavel(tipo, i) for i in itens if i.get("id")), key=lambda x: x["id"])
        except Exception:  # noqa: BLE001
            out[tipo] = []
    return out


def _ordem(xs, ordem=()):
    return sorted(xs, key=lambda x: (ordem.index(x) if x in ordem else len(ordem), str(x)))


def texto_navegavel(nav: dict | None, *, usos: bool = True) -> str:
    """O acervo inteiro em poucas linhas para o prompt do diretor: famílias de filtro com quantos há em cada força (e os usos),
    texturas por categoria, legendas por personalidade (só as provadas em qualquer fundo, com os climas) e trilhas por clima
    com a faixa de bpm. Sem id nenhum: o diretor escolhe a família e o motor sorteia. `usos=False` encurta (teto de tokens)."""
    nav = nav or {}
    linhas: list[str] = []
    luts = nav.get("lut") or []
    if luts:
        fams: dict[str, list[dict]] = {}
        for i in luts:
            fams.setdefault(i["familia"], []).append(i)
        linhas.append(f"Filtro de cor ({len(luts)}), `acervo.lut` = {{\"familia\", \"forca\"}}:")
        for fam in sorted(fams):
            its = fams[fam]
            forcas = ", ".join(f"{fo} {sum(1 for i in its if i['forca'] == fo)}" for fo in FORCAS if any(i["forca"] == fo for i in its))
            us = _ordem({u for i in its for u in i.get("usos") or []})
            linhas.append(f"- {fam}: {forcas}" + (f" · {', '.join(us)}" if usos and us else ""))
    tex = nav.get("textura") or []
    if tex:
        cats: dict[str, int] = {}
        for i in tex:
            cats[i["categoria"]] = cats.get(i["categoria"], 0) + 1
        linhas.append(f"Textura ({len(tex)}), `acervo.textura` = {{\"categoria\"}}: "
                      + ", ".join(f"{c} {n}" for c, n in sorted(cats.items())) + ".")
    leg = [i for i in nav.get("legenda") or [] if i.get("no_filme") and i.get("provado")]
    if leg:
        pers: dict[str, list[dict]] = {}
        for i in leg:
            pers.setdefault(i["personalidade"], []).append(i)
        linhas.append(f"Legenda ({len(leg)} estilos com contraste medido), `acervo.legenda` = {{\"personalidade\", \"clima\"}} (o editor só sorteia os que servem ao assunto do filme): "
                      + "; ".join(f"{p} {len(its)}" + (f" ({', '.join(_ordem({str(i['clima']) for i in its if i.get('clima')}))})" if usos else "")
                                  for p, its in sorted(pers.items())) + ".")
    tri = nav.get("trilha") or []
    if tri:
        climas: dict[str, list[dict]] = {}
        for i in tri:
            climas.setdefault(i["clima"], []).append(i)

        def faixa(its):
            b = sorted(float(i["bpm"]) for i in its if isinstance(i.get("bpm"), (int, float)) and i["bpm"])
            return f" ({b[0]:.0f}-{b[-1]:.0f} bpm)" if b and b[-1] - b[0] >= 1 else (f" ({b[0]:.0f} bpm)" if b else "")
        linhas.append(f"Trilhas ({len(tri)}) por clima (`trilha.clima`; o id é o do cabeçalho do catálogo): "
                      + "; ".join(f"{c} {len(its)}{faixa(its)}" for c, its in sorted(climas.items())) + ".")
    return "\n".join(linhas)


_VIZINHA = {"suave": ("media", "forte"), "media": ("suave", "forte"), "forte": ("media", "suave")}
PARENTE_MIN = {"lut": 2.5, "textura": 2.0, "legenda": 4.0}


def _parentesco(tipo: str, alvo: dict, i: dict) -> float:
    """Quanto o item `i` parece com o que foi pedido (`alvo`): família/categoria/personalidade pesa mais; depois força, uso,
    clima e etiqueta. 0 = nada em comum."""
    s = 0.0
    if tipo == "lut":
        # preto e branco só é parente de preto e branco: trocar cor por P&B (ou o contrário) muda o filme, não o varia
        if alvo.get("familia") and (alvo["familia"] == "pb") != (i.get("familia") == "pb"):
            return 0.0
        s += 4.0 if alvo.get("familia") and i.get("familia") == alvo["familia"] else 0.0
        if alvo.get("forca") in FORCAS:
            s += 1.0 if i.get("forca") == alvo["forca"] else (0.5 if i.get("forca") == _VIZINHA[alvo["forca"]][0] else 0.0)
        us, meus = list(alvo.get("usos") or []), set(i.get("usos") or [])
        if alvo.get("uso") and alvo["uso"] in meus:
            s += 1.5                                       # o uso do pedido (varejo, evento...) pesa mais que os da família
        s += min(1.0, 0.5 * len({u for u in us if u != alvo.get("uso")} & meus))
        s += 1.5 if alvo.get("clima") and i.get("clima") == alvo["clima"] else 0.0
    elif tipo == "textura":
        ca, ci = alvo.get("categoria"), i.get("categoria")
        if ca and ci == ca:
            s += 4.0
        elif ca and (CATEGORIA_MAE.get(ca) == ci or CATEGORIA_MAE.get(ci) == ca
                     or (CATEGORIA_MAE.get(ca) and CATEGORIA_MAE.get(ca) == CATEGORIA_MAE.get(ci))):
            s += 2.0
        s += 0.5 if alvo.get("mistura") and i.get("mistura") == alvo["mistura"] else 0.0
    elif tipo == "legenda":
        s += 4.0 if alvo.get("personalidade") and i.get("personalidade") == alvo["personalidade"] else 0.0
        s += 2.0 if alvo.get("clima") and clima_canonico(i.get("clima")) == clima_canonico(alvo["clima"]) else 0.0
    s += 0.25 * len({str(e).lower() for e in alvo.get("etiquetas") or []} & {str(e).lower() for e in i.get("etiquetas") or []})
    return s


def _alvo_do_pedido(tipo: str, pedido: dict, itens: dict[str, dict]) -> dict:
    """O que o pedido quer, em campos comparáveis: o que ele escreveu, mais o que o pacote sabe do id pedido (item que ainda
    não subiu ao servidor) e, no filtro, a família escrita no lugar do id."""
    alvo = {k: pedido[k] for k in ("familia", "forca", "categoria", "personalidade", "clima", "uso") if pedido.get(k)}
    pid = str(pedido.get("id") or "")
    meta = meta_do_pacote()
    if pid and pid not in itens:
        if tipo == "lut":
            m = meta["lut"].get(pid) or ({"familia": pid} if pid in meta["familias_lut"] else {})
            for k in ("familia", "forca", "usos", "clima"):
                if k not in alvo and m.get(k):
                    alvo[k] = m[k]
        elif tipo == "textura":
            cat = (meta["textura"].get(pid) or {}).get("categoria") or (pid if pid in CATEGORIAS_TEXTURA else None)
            if cat and "categoria" not in alvo:
                alvo["categoria"] = cat
        elif tipo == "legenda":
            p = next((v for v in PERSONALIDADE_LEGENDA.values() if pid.startswith(v + "-") or pid == v), None)
            if p and "personalidade" not in alvo:
                alvo["personalidade"] = p
        alvo.setdefault("etiquetas", [t for t in re.split(r"[-_ ]+", pid) if len(t) > 2])
    if tipo == "lut" and alvo.get("familia"):
        # o que o pacote sabe da FAMÍLIA pedida (para achar a parente quando o servidor não a tem): os usos e o clima dela
        da_fam = [m for m in meta["lut"].values() if m.get("familia") == alvo["familia"]]
        if da_fam and not alvo.get("usos"):
            alvo["usos"] = sorted({u for m in da_fam for u in m.get("usos") or []})
        climas = [m["clima"] for m in da_fam if m.get("clima")]
        if climas and not alvo.get("clima"):
            alvo["clima"] = max(sorted(set(climas)), key=climas.count)
    if alvo.get("uso"):
        alvo["usos"] = [alvo["uso"]] + [u for u in alvo.get("usos") or [] if u != alvo["uso"]]
    return alvo


def legenda_serve(i: dict, assuntos) -> bool:
    """O estilo pode entrar num filme com estes assuntos: nenhum deles está no `nao_serve` da ficha (22/12)."""
    return not set(i.get("nao_serve") or []) & set(assuntos or ())


def _por_assunto(cands: list[dict], assuntos) -> list[dict]:
    """Os estilos de `cands` que servem ao assunto do filme, os mais próximos primeiro: do assunto principal; de outro assunto do
    filme; sem conflito. Filme sem assunto claro: os versáteis (servem a 3 ou mais), nunca o de nicho. Estilo sem ficha de
    assunto (o dono subiu por fora) conta como sem conflito."""
    ass = [a for a in assuntos or () if a in ASSUNTOS]
    if not ass:
        return [i for i in cands if len(i.get("serve") or []) >= 3] or [i for i in cands if len(i.get("serve") or []) != 1] or cands
    ok = [i for i in cands if legenda_serve(i, ass)]
    return ([i for i in ok if ass[0] in (i.get("serve") or [])] or [i for i in ok if set(ass) & set(i.get("serve") or [])]
            or [i for i in ok if not i.get("serve")] or ok)


def escolher_do_acervo(nav: dict | None, tipo: str, pedido: dict | None, *, evitar=(), semente: str = "",
                       pessoa: bool = True, assuntos=None) -> tuple[dict | None, str, str]:
    """(ficha, como, motivo) do item que atende ao pedido da direção para `tipo` (lut, textura, legenda).
    `pedido`: {"id"} (item pelo nome) e/ou {"familia", "forca", "uso"} (filtro), {"categoria"} (textura),
    {"personalidade", "clima"} (legenda). `como`:
      - "id": o item pedido pelo nome, que existe no servidor;
      - "protegido": o item pedido reprovou na prova de pele e há pessoa em cena: entrou a versão protegida (a gêmea
        `-pele` ou a mais parecida da mesma família que passou);
      - "familia": sorteado dentro da família (categoria, personalidade) pedida: força e uso pedidos primeiro, fora do que
        os últimos filmes usaram (`evitar`), nunca um reprovado na pele quando há outro; o desempate varia com a `semente`;
      - "parente": o pedido não existe no servidor; entrou o mais parecido que existe;
      - "nenhum": nada serve (ficha None): o filme segue como se a direção não tivesse escolhido.
    Legenda só sorteia estilo provado em qualquer fundo e de modelo que o overlay pagina (LEGENDA_NO_FILME).
    22/12: `assuntos` (do principal para o secundário; None = quem chama não sabe, vale a regra de antes) filtra a legenda: estilo
    que diz não servir a um deles nunca entra, nem pelo nome; personalidade sem estilo que sirva cede a outra que sirva."""
    pedido = pedido if isinstance(pedido, dict) else {}
    todos = [i for i in (nav or {}).get(tipo) or [] if isinstance(i, dict) and i.get("id")]
    if tipo == "legenda":
        todos = [i for i in todos if i.get("no_filme")]
    itens = {i["id"]: i for i in todos}
    if not todos:
        return None, "nenhum", f"o acervo do servidor não tem {_NOMES_TIPO.get(tipo, tipo).lower()}"
    evitar = [str(e) for e in (evitar or []) if e]
    meta = meta_do_pacote()
    pid = str(pedido.get("id") or "")

    def sorte(cands: list[dict]) -> dict:
        livres = [i for i in cands if i["id"] not in evitar] or cands
        return min(livres, key=lambda i: (_sorteio(semente, i["id"]), i["id"]))

    def seguros(cands: list[dict]) -> list[dict]:
        if tipo == "lut" and pessoa:
            return [i for i in cands if i.get("pele") is not False] or cands
        if tipo == "legenda":
            return [i for i in cands if i.get("provado")]
        return cands

    if pid and pid in itens:
        it = itens[pid]
        if tipo == "lut" and pessoa and it.get("pele") is False:
            gemea = meta["reprovados_pele"].get(pid)
            if gemea and gemea in itens and itens[gemea].get("pele") is not False:
                return itens[gemea], "protegido", f"«{pid}» reprovou na prova de pele; entrou «{gemea}», com a pele protegida"
            irmaos = [i for i in todos if i["familia"] == it["familia"] and i.get("pele") is True]
            if irmaos:
                esc = sorte([i for i in irmaos if i["forca"] == it["forca"]] or irmaos)
                return esc, "protegido", f"«{pid}» reprovou na prova de pele; entrou «{esc['id']}», da mesma família e com a pele protegida"
            return it, "id", f"«{pid}» reprovou na prova de pele e o servidor não tem versão protegida da família; ficou ele"
        if tipo == "legenda" and assuntos is not None and not legenda_serve(it, assuntos):
            certos = _por_assunto([i for i in todos if i.get("provado")], assuntos)
            esc = sorte([i for i in certos if i["personalidade"] == it["personalidade"]] or certos) if certos else None
            if esc is None:
                return None, "nenhum", f"estilo de legenda «{pid}» não serve para {', '.join(assuntos)}; ficou a legenda da linguagem"
            return esc, "parente", f"estilo de legenda «{pid}» não serve para {', '.join(assuntos)}; entrou «{esc['id']}»"
        if tipo == "legenda" and not it.get("provado"):
            irmaos = [i for i in todos if i["personalidade"] == it["personalidade"] and i.get("provado")]
            if not irmaos:
                return None, "nenhum", f"estilo de legenda «{pid}» não tem contraste medido em qualquer fundo; ficou a legenda da linguagem"
            esc = sorte(irmaos)
            return esc, "parente", f"estilo «{pid}» não tem contraste medido em qualquer fundo; entrou «{esc['id']}», da mesma personalidade"
        return it, "id", ""

    alvo = _alvo_do_pedido(tipo, pedido, itens)
    campo = {"lut": "familia", "textura": "categoria", "legenda": "personalidade"}[tipo]
    quer = alvo.get(campo)
    if not quer and not pid:
        return None, "nenhum", ""
    cands = seguros([i for i in todos if quer and i.get(campo) == quer])
    if cands and tipo == "legenda" and assuntos is not None:
        do_assunto = _por_assunto(cands, assuntos)
        if not do_assunto:
            outros = _por_assunto(seguros(todos), assuntos)
            if not outros:
                return None, "nenhum", f"nenhum estilo de legenda do acervo serve para {', '.join(assuntos)}; ficou a legenda da linguagem"
            esc = sorte(outros)
            return esc, "parente", (f"nenhum estilo de personalidade «{quer}» serve para {', '.join(assuntos)}; entrou «{esc['id']}» "
                                    f"({esc['personalidade']})")
        cands = do_assunto
    if cands:
        if tipo == "lut":
            fo = alvo.get("forca")
            if fo in FORCAS:
                cands = next(([i for i in cands if i["forca"] == f] for f in (fo,) + _VIZINHA[fo]
                              if any(i["forca"] == f for i in cands)), cands)
            us = set(alvo.get("usos") or [])
            cands = [i for i in cands if us & set(i.get("usos") or [])] or cands
        elif tipo == "legenda" and alvo.get("clima"):
            cands = [i for i in cands if clima_canonico(i.get("clima")) == clima_canonico(alvo["clima"])
                     or str(i.get("clima")) == str(alvo["clima"])] or cands
        esc = sorte(cands)
        if pid:
            return esc, "parente", f"«{pid}» não está no acervo do servidor; entrou «{esc['id']}», da mesma {campo} ({quer})"
        return esc, "familia", ""
    # a família (categoria, personalidade) pedida não existe no servidor: o mais parecido que existe
    # parente de verdade: no filtro, pelo menos dois sinais em comum (uso, clima, força); na textura, a categoria de onde a
    # pedida saiu; na legenda, só a mesma personalidade. Menos que isso não é parente: vale o padrão da linguagem.
    pont = [(round(_parentesco(tipo, alvo, i), 3), i) for i in seguros(todos)
            if tipo != "legenda" or assuntos is None or legenda_serve(i, assuntos)]
    melhor = max((p for p, _ in pont), default=0.0)
    if melhor < PARENTE_MIN[tipo]:
        return None, "nenhum", (f"{campo} «{quer or pid}» não existe no acervo do servidor e nada parecido o bastante foi achado; "
                                "ficou o padrão da linguagem")
    esc = sorte([i for p, i in pont if p == melhor])
    return esc, "parente", (f"{campo} «{quer or pid}» não existe no acervo do servidor; entrou «{esc['id']}» "
                            f"({esc.get(campo)}), a parente mais próxima")
