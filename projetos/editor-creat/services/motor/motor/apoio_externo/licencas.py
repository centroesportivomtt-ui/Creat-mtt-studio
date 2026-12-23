"""Licença de apoio de fora: lista branca. O que não está aqui não entra, nem para ser comparado (22/12)."""
from __future__ import annotations

# tipo -> (nome, endereço dos termos). Lidos em 22/12/2026: uso comercial e modificação permitidos, crédito não obrigatório.
BRANCA = {
    "pixabay": ("Licença de Conteúdo Pixabay", "https://pixabay.com/service/license-summary/"),
    "pexels": ("Licença Pexels", "https://www.pexels.com/license/"),
    "cc0": ("CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/"),
    "pdm": ("Domínio público", "https://creativecommons.org/publicdomain/mark/1.0/"),
    "gerada_ia": ("Imagem gerada por IA pelo editor", ""),
}
# quem pode usar qual licença: um item do Openverse nunca entra dizendo-se "pixabay"
POR_PROVEDOR = {"pixabay": {"pixabay"}, "pexels": {"pexels"}, "commons": {"cc0", "pdm"}, "openverse": {"cc0", "pdm"},
                "prateleira": {"cc0", "pdm", "pexels", "pixabay"}, "ia": {"gerada_ia"}}


def permitida(achado: dict) -> bool:
    lic = str(achado.get("licenca") or "")
    return lic in BRANCA and lic in POR_PROVEDOR.get(str(achado.get("provedor") or ""), set())


def de_commons(codigo: str | None, nome: str | None) -> str | None:
    """extmetadata.License / LicenseShortName do Commons -> 'cc0' | 'pdm' | None. CC BY, SA, NC e "fair use": None."""
    c, n = str(codigo or "").strip().lower(), str(nome or "").strip().lower()
    if c in ("cc0", "cc-zero") or n in ("cc0", "cc0 1.0"):
        return "cc0"
    if c == "pd" or c.startswith("pd-") or n == "public domain":
        return "pdm"
    return None


def ficha(achado: dict) -> dict:
    """O que fica guardado de cada arquivo usado: de onde veio, de quem é e com que licença."""
    import time
    nome, url = BRANCA[achado["licenca"]]
    return {"tipo": achado["licenca"], "nome": nome, "url": url or None, "fonte": achado["provedor"], "id": str(achado["id"]),
            "pagina": achado.get("pagina") or None, "autor": achado.get("autor") or None, "uso_comercial": True,
            "data": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
