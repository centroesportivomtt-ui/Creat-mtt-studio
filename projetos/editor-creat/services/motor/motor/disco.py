"""Disco do volume de dados (09/12/2026): um ENOSPC no meio da montagem derrubava a versão.

Antes de cada etapa pesada (`garantir`):
1. mede o espaço livre do volume de dados (`cfg.dados`);
2. faltou: limpa o cache antigo, nesta ordem, até sobrar o mínimo:
   a. pastas de trabalho (`<dados>/tmp/{montagem,qa,master}/<p>/<v>`) de versões ENTREGUES ou RETIRADAS (reprovada,
      erro, linha apagada por "limpar versões", projeto que não existe mais) e, quando o job passa `atual=(p, v)`, das
      OUTRAS versões paradas do mesmo projeto (reprovada_qa, aprovada_qa, montada: as que `limpar_versoes_antigas` apaga
      na linha seguinte da montagem; sem isso V1 a V3 reprovadas travavam a V4 para sempre). O filme mora no armazenamento
      (`saidas/`), não aqui: só sai o intermediário. Nunca sai a pasta do job atual, de versão aprovada que ainda não foi
      entregue, de versão com job pendente ou rodando (rechecado no banco logo antes de cada rmtree), de versão parada de
      outro projeto, nem pasta mexida nos últimos 2 minutos. A parada é decidida pelo livre medido depois de cada pasta;
   b. o cache de sons reais mais velho (por uso), com a proteção de uso recente do próprio módulo de som;
   c. 22/12: o cache do apoio de fora (`<dados>/cache/apoio`), do mais velho para o mais novo; o que está em filme é ligação física e fica;
3. ainda faltou: `DiscoCheio` ("disco cheio: liberei X GB, faltam Y GB"), antes de a etapa começar a escrever. Se outro
   job pesado (montagem, master, qa) está rodando, o espaço pode ser dele: o worker devolve o job à fila com atraso
   ("esperando espaço: outro filme está montando"). Sem nada rodando, para com essa frase para o dono e a versão fica
   em "erro" (refazer depois de liberar espaço volta a montar).

Nunca apaga: gravações (armazenamento/entrada), leituras delas (derivados), saídas de versão (armazenamento/saidas),
marcas, banco, memória. Só mexe em `<dados>/tmp/{montagem,qa}`, `<dados>/cache/sons_reais` e `<dados>/cache/apoio`.

Mínimos (GB), por etapa: EDITOR_DISCO_MIN_GB_<ETAPA> (MONTAGEM 1.5, RENDER_KIT 1.0, MASTER 1.0) ou EDITOR_DISCO_MIN_GB
para todas. A montagem chama `garantir(cfg, "render_kit")` e `garantir(cfg, "master")` antes dessas fases (ponto de
chamada dentro de etapas/montagem, a cargo de quem cuida dela); o worker já confere antes da etapa "montagem".
"""
from __future__ import annotations

import json
import logging
import os
import pathlib
import re
import shutil
import time

from motor.etapas import ErroDefinitivo

log = logging.getLogger("motor.disco")
GB = 1 << 30
MINIMOS_GB = {"montagem": 1.5, "render_kit": 1.0, "master": 1.0}
ETAPAS_DO_WORKER = ("montagem",)                 # etapas da fila conferidas pelo worker antes de rodar
MSG = "disco cheio"                              # começo fixo: a mesa e o pipeline reconhecem a causa
_RE_V = re.compile(r"^v[0-9]{1,3}$")
_RE_P = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_RETIRADAS = ("reprovada", "erro")


class DiscoCheio(ErroDefinitivo):
    """Etapa parada antes de começar: o disco não tem o mínimo nem depois da limpeza. Nova tentativa só depois de liberar."""

    def __init__(self, etapa: str, liberado: int, falta: int):
        self.etapa, self.liberado, self.falta = etapa, liberado, falta
        super().__init__(f"{MSG}: liberei {_gb(liberado)} GB, faltam {_gb(falta)} GB")


def _gb(n: float) -> str:
    return f"{max(0.0, n) / GB:.1f}".replace(".", ",")


def minimo_bytes(etapa: str) -> int:
    for var in (f"EDITOR_DISCO_MIN_GB_{etapa.upper()}", "EDITOR_DISCO_MIN_GB"):
        v = os.environ.get(var, "").strip()
        if v:
            try:
                return int(max(0.0, float(v.replace(",", "."))) * GB)
            except ValueError:
                pass
    return int(MINIMOS_GB.get(etapa, 1.0) * GB)


def livre(dados) -> int:
    p = pathlib.Path(dados)
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free


def estado(cfg) -> dict:
    """Para a /saude: livre, total, o mínimo da montagem e se ela cabe agora."""
    p = pathlib.Path(cfg.dados)
    du = shutil.disk_usage(p if p.exists() else p.parent)
    m = minimo_bytes("montagem")
    return {"livre_gb": round(du.free / GB, 1), "total_gb": round(du.total / GB, 1), "minimo_montagem_gb": round(m / GB, 1),
            "ok": du.free >= m}


_PASTAS: dict = {"em": -1e9, "raiz": None, "valor": None}
PASTAS_VALEM_S = 600.0


def por_pasta(cfg, *, prazo_s: float = 20.0) -> dict:
    """22/12: o que ocupa o disco, em GB, por pasta de dois níveis (`armazenamento/entrada`, `cache/planos`...). Só número e nome de
    pasta da casa: nunca nome de projeto, cliente ou arquivo. Para no prazo e diz que parou."""
    raiz = pathlib.Path(cfg.dados)
    if _PASTAS["raiz"] == str(raiz) and time.monotonic() - _PASTAS["em"] < PASTAS_VALEM_S:
        return _PASTAS["valor"]                          # varrer custa: uma vez a cada 10 min, por mais que peçam
    fim = time.monotonic() + prazo_s
    soma: dict[str, int] = {}
    parcial = False
    for d, _, arqs in os.walk(raiz):
        if time.monotonic() > fim:
            parcial = True
            break
        rel = pathlib.Path(d).relative_to(raiz).parts
        nome = "/".join(p if re.fullmatch(r"[a-z][a-z0-9_-]{1,24}", p) and "p_" not in p else "outros" for p in rel[:2]) or "."
        for a in arqs:
            try:
                soma[nome] = soma.get(nome, 0) + os.lstat(os.path.join(d, a)).st_blocks * 512
            except OSError:
                continue
    itens = sorted(soma.items(), key=lambda x: -x[1])[:25]
    valor = {"pastas_gb": {k: round(v / GB, 2) for k, v in itens if v >= 0.005 * GB}, "parcial": parcial}
    _PASTAS.update(em=time.monotonic(), raiz=str(raiz), valor=valor)
    return valor


# ---------------------------------------------------------------- limpeza
PASTAS_DE_TRABALHO = ("montagem", "qa", "master")   # só <dados>/tmp/<estas>/<p>/<v>; nunca saidas/, entrada/, backup, memória
RECENTE_S = 120.0                                    # pasta mexida há menos que isto: alguém pode estar escrevendo nela


def _classe(con, p: str, v: str, atual=None):
    """None = guarda; 0 = resto (entregue, retirada, projeto apagado); 1 = versão parada do MESMO projeto do job atual
    (as que `limpar_versoes_antigas` apaga na linha seguinte da montagem). Consulta nova a cada chamada (sem cache): a
    versão pode ganhar um job ("refazer") durante a limpeza."""
    if con is None:
        return None
    if atual is not None and (p, v) == tuple(atual):
        return None
    if con.execute("SELECT 1 FROM jobs WHERE projeto=? AND alvo=? AND estado IN ('pendente','rodando') LIMIT 1",
                   (p, v)).fetchone():
        return None
    r = con.execute("SELECT dados FROM projetos WHERE id=?", (p,)).fetchone()
    if r is None:
        return 0                                         # projeto que não existe mais: tudo dele é resto
    lv = con.execute("SELECT estado FROM versoes WHERE projeto=? AND id=?", (p, v)).fetchone()
    if lv is None:
        return 0                                         # versão retirada por "limpar versões"
    est = lv["estado"]
    try:
        aprovadas = set((json.loads(r["dados"] or "{}").get("aprovadas") or {}))
    except (ValueError, AttributeError):
        aprovadas = set()
    if v in aprovadas and est != "entregue":
        return None                                      # aprovada e ainda não entregue: fica
    if est == "entregue" or est in _RETIRADAS:
        return 0
    if atual is not None and p == atual[0]:
        return 1                                         # reprovada_qa, aprovada_qa, montada... do projeto que vai montar
    return None                                          # parada de OUTRO projeto: ainda espera o dono ou um conserto


def _situacao(con, p: str, v: str, atual=None) -> str:
    """"livre" (pode apagar a pasta de trabalho) ou "guarda". Sem banco: guarda tudo."""
    return "guarda" if _classe(con, p, v, atual) is None else "livre"


def _recente(d: pathlib.Path, agora: float) -> bool:
    """Alguma coisa na pasta (ela ou o que há dentro) mexida nos últimos RECENTE_S segundos."""
    pilha = [d]
    while pilha:
        x = pilha.pop()
        try:
            if agora - x.lstat().st_mtime < RECENTE_S:
                return True
            if x.is_dir() and not x.is_symlink():
                pilha.extend(x.iterdir())
        except OSError:
            continue
    return False


def _candidatos(cfg) -> list[tuple[float, pathlib.Path, str]]:
    """(mtime, pasta, projeto) de cada <dados>/tmp/{montagem,qa,master}/<p>/<v>. Nada fora dali; nenhum link seguido."""
    raiz = pathlib.Path(cfg.dados) / "tmp"
    if raiz.is_symlink():
        return []
    cands = []
    for etapa_dir in PASTAS_DE_TRABALHO:
        base = raiz / etapa_dir
        if not base.is_dir() or base.is_symlink():
            continue
        for pd in base.iterdir():
            if not pd.is_dir() or pd.is_symlink() or not _RE_P.match(pd.name):
                continue
            for vd in pd.iterdir():
                if vd.is_dir() and not vd.is_symlink() and _RE_V.match(vd.name):
                    try:
                        cands.append((vd.stat().st_mtime, vd, pd.name))
                    except OSError:
                        pass
    return cands


def limpar_intermediarios(cfg, con, *, ate: int | None = None, atual=None) -> int:
    """Apaga pastas de trabalho livres (resto primeiro, depois as paradas do projeto atual; a mais antiga primeiro) até
    o livre do disco subir `ate` bytes. Mede o livre depois de cada pasta: o cache de partes usa hardlink dos arquivos da
    montagem, e apagar a pasta não libera o que o cache ainda referencia (somar st_size mentia)."""
    ordem = []
    for mt, vd, p in _candidatos(cfg):
        c = _classe(con, p, vd.name, atual)
        if c is not None:
            ordem.append((c, mt, vd, p))
    inicio = livre(cfg.dados)
    liberado = 0
    for _, _, vd, p in sorted(ordem, key=lambda x: (x[0], x[1])):
        if ate is not None and liberado >= ate:
            break
        if _recente(vd, time.time()) or _situacao(con, p, vd.name, atual) != "livre":   # recheque na hora do rmtree
            continue
        shutil.rmtree(vd, ignore_errors=True)
        liberado = max(0, livre(cfg.dados) - inicio)
    return liberado


def limpar_sons(cfg, *, ate: int) -> int:
    """Cache de sons reais: baixa o teto até sair `ate` bytes (os mais velhos por uso; o recente fica protegido)."""
    try:
        from motor import sons_reais
        from motor.sons_reais import indice
        pasta = indice.pasta_cache(cfg)
    except Exception:  # noqa: BLE001 - sem módulo de som, nada a limpar
        return 0
    if not pasta.is_dir():
        return 0
    atual = sum(f.stat().st_size for f in pasta.glob("*.flac") if f.is_file())
    alvo_mb = max(0.0, (atual - ate) / 1e6)
    return int(sons_reais.limpar_cache(pasta, alvo_mb))


def limpar_apoio(cfg, *, ate: int) -> int:
    """22/12: prévias, buscas e arquivos do apoio de fora que nenhum filme usa (baixam de novo se fizerem falta)."""
    from motor.apoio_externo import pasta_cache, servico
    pasta = pasta_cache(cfg)
    if not pasta.is_dir():
        return 0
    return servico.limpar_cache(pasta, max(0.0, (servico.ocupado(pasta) - ate) / (1 << 20)))


def limpar(cfg, con=None, *, precisa: int, atual=None) -> dict:
    """Libera espaço até ter `precisa` bytes livres (ou acabar o que pode sair). -> {liberado, livre}."""
    liberado = 0
    for passo in (lambda falta: limpar_intermediarios(cfg, con, ate=falta, atual=atual), lambda falta: limpar_sons(cfg, ate=falta),
                  lambda falta: limpar_apoio(cfg, ate=falta)):
        antes = livre(cfg.dados)
        falta = precisa - antes
        if falta <= 0:
            break
        try:
            passo(falta)
        except Exception:  # noqa: BLE001 - limpeza nunca derruba a etapa; o que não saiu conta como falta
            log.exception("limpeza do disco falhou num passo")
        liberado += max(0, livre(cfg.dados) - antes)      # o que o disco ganhou de verdade, não a soma dos tamanhos
    return {"liberado": liberado, "livre": livre(cfg.dados)}


IGUAIS_MIN = 20_000_000                               # só vale a pena para gravação; arquivo pequeno não enche disco


def _sha(p: pathlib.Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while bloco := f.read(4 << 20):
            h.update(bloco)
    return h.hexdigest()


def unir_iguais(cfg, *, prazo_s: float = 240.0) -> dict:
    """22/12: a mesma gravação enviada em dois projetos ocupava o disco duas vezes (7,4 GB de 87 com 2,7 livres). Arquivos de
    `armazenamento/entrada` com o MESMO conteúdo (tamanho e sha256) passam a ser um só no disco, por ligação física: cada projeto
    continua com o seu caminho, e apagar um não mexe no outro. Nada é apagado. O original enviado nunca é reescrito no lugar (quem
    substitui grava outro arquivo e troca), então um projeto não altera o do outro. O sha de cada arquivo fica guardado por
    (caminho, tamanho, data): a varredura seguinte não lê tudo de novo."""
    raiz = pathlib.Path(cfg.dados) / "armazenamento" / "entrada"
    livro = pathlib.Path(cfg.dados) / "cache" / "iguais.json"
    rel = {"unidos": 0, "liberado": 0, "parcial": False}
    if not raiz.is_dir():
        return rel
    fim = time.monotonic() + prazo_s
    try:
        sabidos = json.loads(livro.read_text())
    except (OSError, ValueError):
        sabidos = {}
    por_tam: dict[int, list] = {}
    for p in raiz.rglob("*"):
        try:
            if p.is_symlink() or not p.is_file():
                continue
            st = p.stat()
        except OSError:
            continue
        if st.st_size >= IGUAIS_MIN and time.time() - st.st_mtime > RECENTE_S:         # envio em andamento fica de fora
            por_tam.setdefault(st.st_size, []).append((p, st))
    novos: dict[str, str] = {}
    for tam, lista in sorted(por_tam.items(), reverse=True):
        if len({st.st_ino for _, st in lista}) < 2:
            continue
        por_sha: dict[str, list] = {}
        for p, st in lista:
            k = f"{p.relative_to(raiz)}|{tam}|{int(st.st_mtime)}"
            if k not in sabidos:
                if time.monotonic() > fim:
                    rel["parcial"] = True
                    continue
                try:
                    sabidos[k] = _sha(p)
                except OSError:
                    continue
            novos[k] = sabidos[k]
            por_sha.setdefault(sabidos[k], []).append((p, st))
        for iguais in por_sha.values():
            base, st0 = iguais[0]
            for p, st in iguais[1:]:
                if st.st_ino == st0.st_ino or st.st_dev != st0.st_dev:
                    continue
                tmp = p.with_name(f".{p.name}.{os.getpid()}.igual")
                try:
                    agora = p.stat()
                    if (agora.st_size, agora.st_mtime) != (st.st_size, st.st_mtime):
                        continue                                # mudou enquanto era lido: fica para a próxima
                    os.link(base, tmp)
                    os.replace(tmp, p)
                    rel["unidos"] += 1
                    rel["liberado"] += tam if st.st_nlink == 1 else 0
                except OSError:
                    tmp.unlink(missing_ok=True)
    try:
        livro.parent.mkdir(parents=True, exist_ok=True)
        livro.write_text(json.dumps({**{k: v for k, v in sabidos.items() if k in novos}, **novos}))
    except OSError:
        pass
    if rel["unidos"]:
        log.info("disco: %s gravação(ões) repetida(s) viraram uma só; %s GB liberados", rel["unidos"], _gb(rel["liberado"]))
    return rel


def unir_iguais_parado(con, agora: float | None = None) -> dict:
    """Volta periódica: ler gigabytes para comparar disputa disco com a montagem, então só roda com a fila parada."""
    from motor import config
    n = con.execute("SELECT COUNT(*) FROM jobs WHERE estado IN ('pendente','rodando')").fetchone()[0]
    return {"adiado": True} if n else unir_iguais(config.carregar())


def garantir(cfg, etapa: str, con=None, *, precisa: int | None = None, atual: tuple[str, str] | None = None) -> dict:
    """Confere o espaço antes de uma etapa pesada; limpa se faltar; levanta DiscoCheio se ainda faltar.
    `atual` = (projeto, versão) do job: essa pasta nunca sai, e as OUTRAS versões paradas do mesmo projeto podem sair."""
    precisa = minimo_bytes(etapa) if precisa is None else int(precisa)
    try:
        antes = livre(cfg.dados)
    except OSError:
        return {"ok": True, "medido": False}             # sem como medir: não trava a etapa por isso
    if antes >= precisa:
        return {"ok": True, "livre": antes, "liberado": 0}
    r = limpar(cfg, con, precisa=precisa, atual=atual)
    log.warning("disco antes de %s: livre %.2f GB, mínimo %.2f GB, liberei %.2f GB", etapa, antes / GB, precisa / GB, r["liberado"] / GB)
    if r["livre"] >= precisa:
        return {"ok": True, "livre": r["livre"], "liberado": r["liberado"]}
    raise DiscoCheio(etapa, r["liberado"], precisa - r["livre"])
