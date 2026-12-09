"""logo_100: logo de marca só de VETOR e conferida a 100%.

Regra do dono (02/12/2026): "Logo em vídeo, de qualquer empresa: a logo entra SEMPRE animada, a partir do arquivo
vetorial (SVG/PDF) rasterizado no tamanho final ou maior, com fundo transparente: nunca dentro de selo, caixa, pílula ou
quadrado de cor, nunca PNG pequeno ampliado, nunca parada. Conferir o quadro a 100% (1080x1920) antes de entregar."
Antes (17/11, logo da Elite Drako serrilhada na abertura): raster aceito até 1,15x do arquivo.

Para cada logo em cena (camadas com `logo`/`logo_cliente`/`logo_parceiro`, `src` que é logo, fechos com a logo
padrão e `edl.qa.logos`): logo que não é .svg REPROVA (bloqueia), mesmo sem ampliação; a ampliação do raster continua
medida e relatada. Imagem de marca que não é logo (`src` de mascote, placa) só reprova se ampliada além de 1,15x.
O quadro 1080x1920 a 100% do instante em que a logo está pousada é salvo como evidência (vetor e raster).

09/12: a logo de cliente cadastrada (`marcas/<slug>/logo.png`) passa quando a ficha da marca diz que o PNG foi desenhado do
`logo.svg` ao lado (SVG enviado, PDF convertido ou raster VETORIZADO pelo editor) e o PNG em disco é o mesmo da ficha
(sha256). O relatório diz a origem ("svg", "pdf", "vetorizado"); o fecho novo já aponta para o `logo.svg` (resolvedor), e a
logo só em PNG cadastrada antes é vetorizada na direção (`marcas.garantir_vetor`). Sem vetor possível, o fecho sai sem a
logo do cliente e esta checagem AVISA sem bloquear ("logo do cliente só em PNG: mande o SVG").
"""
import hashlib
import json
import pathlib
import re

from motor import config

ID, BLOQUEIA = "logo_100", True
LIMITE = 1.15
# a marca OFICIAL (creat.MTT STUDIO, vetorizada em 02/12/2026); a versão antiga (outra caligrafia, sem STUDIO) não é padrão
PADRAO_LOGO = "assets/marca/logo_creatMTT_studio_claro.svg"
LARGURA_PADRAO = {"fecho": 620, "fecho2": 800, "fecho_logo": 800}   # fecho_logo: larguraLogo padrão do kit (02/12)
# instante, depois do início da camada, em que a logo está inteira e pousada (quadro de evidência a 100%). O fecho_logo
# termina de escrever o MTT em 1,65 s e o STUDIO pousa em ~2,0 s; os outros mostram a logo inteira até 1,6 s.
POUSO = {"fecho_logo": 2.2}
REGRA = "regra do dono de 02/12/2026: logo em vídeo só a partir do vetor (SVG), animada e sem caixa por trás"
CONSERTO = "ponha o SVG da marca em assets/marca ou nas marcas do projeto e aponte a camada para ele"


def _arquivo(v: str, c):
    v = re.sub(r"^/@abs", "", v)
    if v.startswith("/"):
        return pathlib.Path(v)
    if v.startswith(("assets/", "kit/")):
        return config.KIT / v
    if getattr(c, "fontes", None) is not None:
        try:
            return c.fontes.arquivo_qualquer(v)
        except Exception:  # noqa: BLE001
            return None
    return None


def _vetor_de_marca(v: str, c) -> str | None:
    """`marcas/<slug>/logo.png` desenhado do logo.svg da marca (ou o próprio logo.svg)? -> origem do vetor ou None."""
    limpo = re.sub(r"^/@abs", "", str(v))
    m = re.search(r"(?:^|/)marcas/[a-z0-9-]+/logo\.(png|svg)$", limpo)
    if not m:
        return None
    base = str(v)[: str(v).rfind("/") + 1]
    try:
        from motor import marcas
        j, sv, png = _arquivo(base + "marca.json", c), _arquivo(base + "logo.svg", c), _arquivo(base + "logo.png", c)
        if not all(x is not None and x.exists() for x in (j, sv)):
            return None
        ficha = json.loads(j.read_text(encoding="utf-8")).get("logo")
        if not isinstance(ficha, dict):
            return None
        vet = ficha.get("vetor") if isinstance(ficha.get("vetor"), dict) else {}
        if m.group(1) == "svg":                     # o SVG em si: origem pela ficha (só informa; SVG já é vetor)
            return vet.get("origem") if vet.get("sha256") == hashlib.sha256(sv.read_bytes()).hexdigest() else None
        if png is None or not png.exists() or ficha.get("sha256") != hashlib.sha256(png.read_bytes()).hexdigest():
            return None
        return marcas.vetor_da_ficha(ficha)
    except Exception:  # noqa: BLE001 - ficha ilegível: vale a regra antiga (raster reprova)
        return None


def _largura_px(p: pathlib.Path):
    if p.suffix.lower() == ".svg":
        return None
    from PIL import Image
    with Image.open(p) as im:
        return im.width, im.height


def _eh_logo_src(src: str) -> bool:
    """`src` de imagem que é uma logo (nome com "logo", ou a pasta de marca do kit); mascote e placa não."""
    nome = pathlib.Path(re.sub(r"^/@abs", "", src)).name
    return bool(re.search(r"logo", nome, re.I)) or src.startswith("assets/marca/")


def _usos(c):
    usos = []
    for m in c.edl.get("motion", []) or []:
        pr = m.get("props") or {}
        src = str(pr.get("src", ""))
        logo, exige = pr.get("logo"), True
        if not logo and re.search(r"logo|marca", src, re.I):
            logo, exige = pr.get("src"), _eh_logo_src(src)
        if not logo and m["modelo"] in LARGURA_PADRAO:
            logo = PADRAO_LOGO
        t = min(m["ate"] - 0.1, m["de"] + POUSO.get(m["modelo"], 1.6))
        if logo:
            tela = pr.get("larguraLogo") or pr.get("largura") or pr.get("w") or LARGURA_PADRAO.get(m["modelo"])
            altura = pr.get("altura") if not tela else None
            usos.append({"camada": m["id"], "modelo": m["modelo"], "logo": logo, "tela": tela, "altura": altura, "t": t, "vetor_obrigatorio": exige})
        for k, alt in (("logo_cliente", pr.get("alturaCliente") or 430), ("logo_parceiro", pr.get("alturaCliente") or 340)):
            if pr.get(k):
                usos.append({"camada": m["id"], "modelo": m["modelo"], "logo": pr[k], "tela": None, "altura": alt, "t": t, "vetor_obrigatorio": True})
    conhecidos = {pathlib.Path(re.sub(r"^/@abs", "", u["logo"])).as_posix() for u in usos} | {pathlib.Path(re.sub(r"^/@abs", "", u["logo"])).name for u in usos}
    for q in (c.edl.get("qa") or {}).get("logos", []) or []:
        ch = re.sub(r"^/@abs", "", q["chave"])
        if ch not in conhecidos and pathlib.Path(ch).name not in conhecidos:
            usos.append({"camada": None, "modelo": None, "logo": q["chave"], "tela": None, "altura": None, "t": q["t"], "vetor_obrigatorio": True})
    return usos


def _motivo_raster(p: pathlib.Path) -> str:
    irmao = p.with_suffix(".svg")
    dica = f" (já existe {irmao.name} ao lado: aponte para ele)" if irmao.exists() else ""
    if not dica and p.name.lower().startswith("logo_creatmtt"):    # PNG antigo da casa: o vetor oficial é outro arquivo
        dica = f" (a marca da casa em vetor é {PADRAO_LOGO}: aponte para ela)"
    tipo = "PDF (converta para SVG)" if p.suffix.lower() == ".pdf" else f"{p.suffix.lstrip('.').upper() or 'raster'}, não vetor"
    return f"{p.name} é {tipo}: reprovado pela {REGRA}. Conserto: {CONSERTO}{dica}"


def _aviso_so_png(c) -> str | None:
    from motor.marcas import AVISO_SO_PNG
    for r in ((c.edl.get("qa") or {}).get("riscos") or []) + ((c.edl.get("origem") or {}).get("avisos") or []):
        if isinstance(r, str) and r.startswith(AVISO_SO_PNG):
            return r
    return None


def checar(c):
    r = _checar(c)
    aviso = _aviso_so_png(c)
    if aviso:                                       # não bloqueia: o filme saiu sem a logo do cliente, o dono precisa saber
        r["aviso"] = aviso
        r["detalhe"] = f"{r['detalhe']}. Aviso: {aviso}"
    return r


def _checar(c):
    usos = _usos(c)
    if not usos:
        return {"ok": True, "detalhe": "nenhuma logo em cena"}
    ruins, val, evid = [], [], []
    for i, u in enumerate(usos):
        p = _arquivo(u["logo"], c)
        if p is None or not p.exists():
            ruins.append(f"{u['logo']}: arquivo não encontrado. Conserto: {CONSERTO}")
            val.append({**u, "erro": "arquivo não encontrado"})
            continue
        origem = _vetor_de_marca(u["logo"], c)
        vetor = p.suffix.lower() == ".svg" or origem is not None
        item = {"camada": u["camada"], "logo": p.name, "vetor": vetor, "t": round(u["t"], 2)}
        if origem:
            item["origem"] = origem
        if not vetor and u["vetor_obrigatorio"]:
            item["erro"] = "não é vetor"
            ruins.append(_motivo_raster(p))
        if p.suffix.lower() not in (".svg", ".pdf"):        # o PNG desenhado do vetor também tem a ampliação medida
            dim = _largura_px(p)
            tela = u["tela"] or (u["altura"] * dim[0] / dim[1] if u["altura"] else None)
            item["px"] = dim[0]
            if tela is None:
                item["aviso"] = "largura em tela não declarada"
            else:
                r = float(tela) / dim[0]
                item.update({"tela_px": round(float(tela)), "ampliacao": round(r, 2)})
                if r > LIMITE:
                    ruins.append(f"{p.name} tem {dim[0]} px e aparece com {round(float(tela))} px ({r:.2f}x): ampliado além de {LIMITE}x")
        val.append(item)
        q = c.quadro(u["t"]) if hasattr(c, "quadro") else None
        if q is not None:
            evid.append(c.salvar_quadro(q, f"logo_{i}_{p.stem[:24]}.jpg"))
    return {"ok": not ruins, "valor": val, "evidencia": evid,
            "detalhe": "; ".join(ruins) if ruins else f"{len(val)} logo(s) de vetor (SVG){_nota_origem(val)}; quadro a 100% salvo"}


def _nota_origem(val) -> str:
    n = sum(1 for x in val if x.get("origem") == "vetorizado")
    return f" ({n} da marca do cliente: vetorizado a partir do PNG)" if n else ""
