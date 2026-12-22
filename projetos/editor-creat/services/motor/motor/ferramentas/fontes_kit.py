"""Fontes abertas do kit (22/12/2026): baixa por arquivo do repositório oficial google/fonts com o commit fixado, confere a
licença, os glifos do português e as medidas, e grava o manifesto `packages/kit/assets/fonts/fontes.json`.

Por quê (ordem do dono de 22/12, «banco de recursos rico … tipografia»): o texto de tela era sempre Anton e os 40 estilos de
legenda só usavam Inter, Anton e Lilita One. O kit ganhou 35 famílias escolhidas para vídeo vertical de comércio brasileiro.

Um CORTE é uma família num peso (`barlow_cond_black`): é o nome que `props.fonte` leva no EDL, e é por ele que o kit
(kit/fontes.js) carrega o arquivo e o motor (montagem/texto_caixas.py) mede a largura. O corte guarda também as medidas
verticais (`sobe`, `desce`): a maiúscula fica no meio da linha em toda fonte, como na Inter, então trocar a fonte não desloca o
texto. Os arquivos entram SEM alteração (o nome reservado da OFL continua valendo) e cada um leva a licença em `licencas/`.

Uso, em services/motor:
    python -m motor.ferramentas.fontes_kit --baixar     # baixa o que falta (commit fixado) e regrava o manifesto
    python -m motor.ferramentas.fontes_kit --conferir   # sem rede: sha256, licença, glifos e tamanho do que está no kit
Fonte nova é corte novo (nome novo): o cache do overlay não olha este manifesto.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import struct
import sys
import urllib.parse

REPO = "https://github.com/google/fonts"
COMMIT = "ba5b6e57f9ba58c967fbe54dafb5eaa12fcc77c9"           # main em 22/12/2026
TETO_BYTES = 12_000_000                                       # o que as fontes novas podem somar no repositório
# o que toda fonte do kit tem de desenhar: o alfabeto, os acentos do português, preço, por cento e pontuação de fala
GLIFOS = ("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789" "áàâãéêíóôõúçÁÀÂÃÉÊÍÓÔÕÚÇ" "R$%,.;:!?-/()\"'“”‘’")
CLASSES = ("impacto", "grotesca", "cartaz", "arredondada", "serifa_editorial", "serifa_impacto", "manuscrita", "mono")

# corte: (família, classe, caminho no google/fonts, peso). Curadoria de 22/12: 100 arquivos olhados com «CHURRASQUINHO R$ 34,99
# O KG» e «Chega pra cá, irmão!»; ficaram de fora, entre outras, Koulen (sem acento), Barrio e Bahiana (traço fino demais para
# celular), Rye (falha no miolo), Lobster e Pacifico (cara de meme), Luckiest Guy (o $ lê como ‡),
# Fraunces (o corte óptico muda a largura com o tamanho).
NOVOS: dict[str, tuple] = {
    # condensadas de impacto
    "bebas": ("Bebas Neue", "impacto", "ofl/bebasneue/BebasNeue-Regular.ttf", 400),
    "league_gothic": ("League Gothic", "impacto", "ofl/leaguegothic/LeagueGothic[wdth].ttf", 400),
    "oswald": ("Oswald", "impacto", "ofl/oswald/Oswald[wght].ttf", 700),
    "barlow_cond_black": ("Barlow Condensed", "impacto", "ofl/barlowcondensed/BarlowCondensed-Black.ttf", 900),
    "saira_cond_black": ("Saira Extra Condensed", "impacto", "ofl/sairaextracondensed/SairaExtraCondensed-Black.ttf", 900),
    "teko": ("Teko", "impacto", "ofl/teko/Teko[wght].ttf", 700),
    # grotescas pesadas
    "archivo_black": ("Archivo Black", "grotesca", "ofl/archivoblack/ArchivoBlack-Regular.ttf", 400),
    "familjen": ("Familjen Grotesk", "grotesca", "ofl/familjengrotesk/FamiljenGrotesk[wght].ttf", 700),
    "bricolage": ("Bricolage Grotesque", "grotesca", "ofl/bricolagegrotesque/BricolageGrotesque[opsz,wdth,wght].ttf", 800),
    "rubik_black": ("Rubik", "grotesca", "ofl/rubik/Rubik[wght].ttf", 900),
    "unbounded": ("Unbounded", "grotesca", "ofl/unbounded/Unbounded[wght].ttf", 800),
    "kanit_corrida": ("Kanit", "grotesca", "ofl/kanit/Kanit-BlackItalic.ttf", 900),
    "syne": ("Syne", "grotesca", "ofl/syne/Syne[wght].ttf", 800),
    # letra de placa, cartaz e feira
    "bowlby": ("Bowlby One", "cartaz", "ofl/bowlbyone/BowlbyOne-Regular.ttf", 400),
    "passion": ("Passion One", "cartaz", "ofl/passionone/PassionOne-Bold.ttf", 700),
    "ranchers": ("Ranchers", "cartaz", "ofl/ranchers/Ranchers-Regular.ttf", 400),
    "protest_strike": ("Protest Strike", "cartaz", "ofl/proteststrike/ProtestStrike-Regular.ttf", 400),
    "carter": ("Carter One", "cartaz", "ofl/carterone/CarterOne.ttf", 400),
    "bungee": ("Bungee", "cartaz", "ofl/bungee/Bungee-Regular.ttf", 400),
    # arredondadas de varejo
    "fredoka": ("Fredoka", "arredondada", "ofl/fredoka/Fredoka[wdth,wght].ttf", 700),
    "baloo": ("Baloo 2", "arredondada", "ofl/baloo2/Baloo2[wght].ttf", 800),
    "titan": ("Titan One", "arredondada", "ofl/titanone/TitanOne-Regular.ttf", 400),
    "dynapuff": ("DynaPuff", "arredondada", "ofl/dynapuff/DynaPuff[wdth,wght].ttf", 700),
    "nunito_black": ("Nunito", "arredondada", "ofl/nunito/Nunito[wght].ttf", 1000),
    # serifadas de editorial
    "dm_serif": ("DM Serif Display", "serifa_editorial", "ofl/dmserifdisplay/DMSerifDisplay-Regular.ttf", 400),
    "dm_serif_italica": ("DM Serif Display", "serifa_editorial", "ofl/dmserifdisplay/DMSerifDisplay-Italic.ttf", 400),
    "young_serif": ("Young Serif", "serifa_editorial", "ofl/youngserif/YoungSerif-Regular.ttf", 400),
    "gloock": ("Gloock", "serifa_editorial", "ofl/gloock/Gloock-Regular.ttf", 400),
    # serifadas de impacto
    "abril": ("Abril Fatface", "serifa_impacto", "ofl/abrilfatface/AbrilFatface-Regular.ttf", 400),
    "alfa_slab": ("Alfa Slab One", "serifa_impacto", "ofl/alfaslabone/AlfaSlabOne-Regular.ttf", 400),
    "shrikhand": ("Shrikhand", "serifa_impacto", "ofl/shrikhand/Shrikhand-Regular.ttf", 400),
    # manuscritas e pincel
    "marcador": ("Permanent Marker", "manuscrita", "apache/permanentmarker/PermanentMarker-Regular.ttf", 400),
    "caveat": ("Caveat", "manuscrita", "ofl/caveat/Caveat[wght].ttf", 700),
    "knewave": ("Knewave", "manuscrita", "ofl/knewave/Knewave-Regular.ttf", 400),
    "oleo": ("Oleo Script", "manuscrita", "ofl/oleoscript/OleoScript-Bold.ttf", 700),
    # monoespaçada
    "space_mono": ("Space Mono", "mono", "ofl/spacemono/SpaceMono-Bold.ttf", 700),
}
# cortes das famílias que o kit já tinha (FONTES.txt): agora também podem ser pedidas pelo nome
DA_CASA: dict[str, tuple] = {
    "anton": ("Anton", "impacto", "Anton-Regular.ttf", 400),
    "inter_black": ("Inter", "grotesca", "static_InterBlack.ttf", 900),
    "montserrat_black": ("Montserrat", "grotesca", "static_MontserratBlack.ttf", 900),
    "poppins_extra": ("Poppins", "grotesca", "Poppins-ExtraBold.ttf", 800),
    "space_grotesk": ("Space Grotesk", "grotesca", "SpaceGrotesk-VF.ttf", 700),
    "outfit": ("Outfit", "arredondada", "Outfit-VF.ttf", 800),
    "gabarito": ("Gabarito", "arredondada", "Gabarito-VF.ttf", 800),
    "lilita": ("Lilita One", "arredondada", "LilitaOne-Regular.ttf", 400),
    "playfair_black": ("Playfair Display", "serifa_editorial", "PlayfairDisplay-VF.ttf", 900),
    "playfair_italica": ("Playfair Display", "serifa_editorial", "PlayfairDisplay-Italic-VF.ttf", 800),
    "instrument_italica": ("Instrument Serif", "serifa_editorial", "InstrumentSerif-Italic.ttf", 400),
    "kaushan": ("Kaushan Script", "manuscrita", "KaushanScript-Regular.ttf", 400),
    "jetbrains": ("JetBrains Mono", "mono", "JetBrainsMono-Bold.ttf", 700),
}
LINHA_EM = 1.2          # ascendente + descendente de todo corte (a da Inter é 1,21): a maiúscula fica no meio da linha


def pasta_fontes() -> pathlib.Path:
    from motor import config
    return config.KIT / "assets" / "fonts"


def _tabelas(b: bytes) -> dict[str, tuple[int, int]]:
    n = struct.unpack(">H", b[4:6])[0]
    out = {}
    for i in range(n):
        tag, _cs, o, tam = struct.unpack(">4sIII", b[12 + 16 * i:28 + 16 * i])
        out[tag.decode("latin-1")] = (o, tam)
    return out


def caracteres(b: bytes) -> set[int]:
    """Os códigos Unicode que a fonte desenha (tabela cmap, formatos 4 e 12), sem depender de biblioteca de fonte."""
    o = _tabelas(b)["cmap"][0]
    k = struct.unpack(">H", b[o + 2:o + 4])[0]
    cps: set[int] = set()
    for i in range(k):
        plat, _enc, off = struct.unpack(">HHI", b[o + 4 + 8 * i:o + 12 + 8 * i])
        if plat not in (0, 3):
            continue
        s = o + off
        fmt = struct.unpack(">H", b[s:s + 2])[0]
        if fmt == 4:
            sc = struct.unpack(">H", b[s + 6:s + 8])[0] // 2
            fim = struct.unpack(f">{sc}H", b[s + 14:s + 14 + 2 * sc])
            ini = struct.unpack(f">{sc}H", b[s + 16 + 2 * sc:s + 16 + 4 * sc])
            delta = struct.unpack(f">{sc}h", b[s + 16 + 4 * sc:s + 16 + 6 * sc])
            r0 = s + 16 + 6 * sc
            ro = struct.unpack(f">{sc}H", b[r0:r0 + 2 * sc])
            for j in range(sc):
                for c in range(ini[j], fim[j] + 1):
                    if c == 0xFFFF:
                        continue
                    if ro[j] == 0:
                        g = (c + delta[j]) & 0xFFFF
                    else:
                        q = r0 + 2 * j + ro[j] + 2 * (c - ini[j])
                        g = struct.unpack(">H", b[q:q + 2])[0] if q + 2 <= len(b) else 0
                        g = (g + delta[j]) & 0xFFFF if g else 0
                    if g:
                        cps.add(c)
        elif fmt == 12:
            for j in range(struct.unpack(">I", b[s + 12:s + 16])[0]):
                a, z, _g = struct.unpack(">III", b[s + 16 + 12 * j:s + 28 + 12 * j])
                cps.update(range(a, z + 1))
    return cps


def eixos(b: bytes) -> list[list]:
    """[[tag, mínimo, padrão, máximo]] da fonte variável (tabela fvar), na ordem do arquivo; [] para fonte estática."""
    t = _tabelas(b)
    if "fvar" not in t:
        return []
    o = t["fvar"][0]
    ini, _res, n, tam = struct.unpack(">HHHH", b[o + 4:o + 12])
    out = []
    for i in range(n):
        p = o + ini + i * tam
        out.append([b[p:p + 4].decode("latin-1")] + [round(v / 65536, 3) for v in struct.unpack(">iii", b[p + 4:p + 16])])
    return out


def faltam(b: bytes, precisa: str = GLIFOS) -> str:
    tem = caracteres(b)
    return "".join(c for c in dict.fromkeys(precisa) if ord(c) not in tem)


def _desenho(arq: pathlib.Path, peso: int, eix: list[list], txt: str):
    from PIL import ImageFont
    f = ImageFont.truetype(str(arq), 1000)
    if eix:
        f.set_variation_by_axes([min(mx, max(mn, peso)) if tag == "wght" else (min(mx, 100) if tag == "opsz" else pad)
                                 for tag, mn, pad, mx in eix])
    return f.getbbox(txt, anchor="ls")                 # (x0, topo, x1, pé) com a linha de base em 0


def ficha_do_corte(arq: pathlib.Path, familia: str, classe: str, peso: int) -> dict:
    b = arq.read_bytes()
    eix = eixos(b)
    cap = -_desenho(arq, peso, eix, "H")[1] / 1000
    tem_minuscula = abs(_desenho(arq, peso, eix, "a")[1]) < abs(_desenho(arq, peso, eix, "A")[1]) * 0.97
    numeros_antigos = _desenho(arq, peso, eix, "349")[3] > 90          # algarismo que desce da linha (não serve para preço)
    sobe = round((LINHA_EM + cap) / 2, 4)
    wg = next(([mn, mx] for tag, mn, _p, mx in eix if tag == "wght"), None)
    return {"familia": familia, "classe": classe, "arquivo": arq.name, "peso": peso, **({"faixa": [int(wg[0]), int(wg[1])]} if wg else {}),
            **({"eixos": eix} if eix else {}), "maiuscula": round(cap, 4), "sobe": sobe, "desce": round(LINHA_EM - sobe, 4),
            **({} if tem_minuscula else {"so_alta": True}), **({"numeros_antigos": True} if numeros_antigos else {}),
            "sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)}


def _baixar(caminho: str) -> bytes:
    import httpx
    url = f"https://raw.githubusercontent.com/google/fonts/{COMMIT}/{urllib.parse.quote(caminho)}"
    r = httpx.get(url, timeout=60, follow_redirects=True)
    r.raise_for_status()
    return r.content


def nome_no_kit(caminho: str) -> str:
    """O nome do arquivo no kit: o do google/fonts sem colchetes (`Oswald[wght].ttf` -> `Oswald-VF.ttf`, como os de antes)."""
    n = caminho.rsplit("/", 1)[-1]
    return n.split("[")[0] + "-VF.ttf" if "[" in n else n


def gerar(baixar: bool = True) -> dict:
    """Baixa o que falta, copia a licença de cada família e devolve (e grava) o manifesto."""
    pasta = pasta_fontes()
    (pasta / "licencas").mkdir(parents=True, exist_ok=True)
    cortes: dict = {}
    for ident, (familia, classe, caminho, peso) in NOVOS.items():
        arq = pasta / nome_no_kit(caminho)
        dirf = caminho.rsplit("/", 1)[0]
        apache = caminho.startswith("apache/")
        lic = pasta / "licencas" / f"{dirf.split('/')[-1]}-{'Apache-2.0' if apache else 'OFL'}.txt"
        if not arq.exists():
            if not baixar:
                raise FileNotFoundError(arq.name)
            arq.write_bytes(_baixar(caminho))
        if not lic.exists():
            if not baixar:
                raise FileNotFoundError(lic.name)
            lic.write_bytes(_baixar(f"{dirf}/{'LICENSE.txt' if apache else 'OFL.txt'}"))
        falta = faltam(arq.read_bytes())
        if falta:
            raise ValueError(f"{ident}: {familia} não desenha {falta}")
        cortes[ident] = {**ficha_do_corte(arq, familia, classe, peso), "origem": caminho, "licenca": "Apache-2.0" if apache else "OFL-1.1",
                         "arquivo_licenca": f"licencas/{lic.name}"}
    for ident, (familia, classe, nome, peso) in DA_CASA.items():
        cortes[ident] = {**ficha_do_corte(pasta / nome, familia, classe, peso), "da_casa": True, "licenca": "OFL-1.1", "arquivo_licenca": "OFL.txt"}
    man = {"_leia": "22/12/2026: cortes (família num peso) que `props.fonte` aceita. Gerado por motor/ferramentas/fontes_kit.py; não edite "
                    "à mão. `sobe` e `desce`: medidas verticais que o kit impõe para a maiúscula ficar no meio da linha.",
           "repositorio": REPO, "commit": COMMIT, "cortes": cortes}
    (pasta / "fontes.json").write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return man


def conferir(pasta: pathlib.Path | None = None) -> list[str]:
    """Problemas do que está no kit (sem rede): arquivo, sha256, licença, glifos, commit e o teto de tamanho das novas."""
    pasta = pasta or pasta_fontes()
    man = json.loads((pasta / "fontes.json").read_text(encoding="utf-8"))
    ruins = [] if man.get("commit") == COMMIT else ["o manifesto não é deste commit do google/fonts"]
    total = {}
    for ident, c in man["cortes"].items():
        arq, lic = pasta / c["arquivo"], pasta / c["arquivo_licenca"]
        if not arq.is_file():
            ruins.append(f"{ident}: falta {c['arquivo']}")
            continue
        b = arq.read_bytes()
        if hashlib.sha256(b).hexdigest() != c["sha256"]:
            ruins.append(f"{ident}: {c['arquivo']} mudou (sha256)")
        if not lic.is_file() or not any(k in lic.read_text(encoding="utf-8", errors="replace").upper()
                                        for k in ("SIL OPEN FONT LICENSE", "APACHE LICENSE")):
            ruins.append(f"{ident}: sem o texto da licença")
        falta = faltam(b)
        if falta:
            ruins.append(f"{ident}: não desenha {falta}")
        if not c.get("da_casa"):
            total[c["arquivo"]] = len(b)
    if sum(total.values()) > TETO_BYTES:
        ruins.append(f"as fontes novas somam {sum(total.values()) / 1e6:.1f} MB (teto {TETO_BYTES / 1e6:.0f} MB)")
    return ruins


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="fontes abertas do kit")
    ap.add_argument("--baixar", action="store_true")
    ap.add_argument("--conferir", action="store_true")
    a = ap.parse_args(argv)
    if a.baixar:
        man = gerar()
        print(f"{len(man['cortes'])} cortes no manifesto")
    ruins = conferir()
    print("\n".join(ruins) or "fontes conferidas: arquivo, licença, glifos e tamanho")
    return 1 if ruins else 0


if __name__ == "__main__":
    sys.exit(main())
