"""A ficha do apoio de fora e como ela vira fonte e plano do EDL (22/12). Contas puras, sem rede.

A FICHA vai gravada no item de cobertura da direção (`cobertura[].apoio`), ao lado de um `m` reservado (M900.1, M901.1...): a
direção guardada re-resolve igual, sem buscar de novo, e quem lê `m` continua lendo. Os momentos do catálogo nunca chegam a 900."""
from __future__ import annotations

import re

from motor.apoio_externo import licencas

RE_ID = re.compile(r"^[0-9a-f]{10}$")
RE_M = re.compile(r"^M9[0-9]{2}\.1$")
RE_CHAVE = re.compile(r"^projetos/[A-Za-z0-9_-]{1,64}/apoio/[0-9a-f]{10}\.mp4$")
ORIGEM = "apoio"


def valida(f) -> bool:
    """A ficha é do editor (e não um texto parecido que o modelo de direção escreveu)?"""
    try:
        return bool(isinstance(f, dict) and RE_ID.match(f["id"]) and RE_CHAVE.match(f["chave"]) and f["chave"].endswith(f"/{f['id']}.mp4")
                    and f["licenca"] in licencas.POR_PROVEDOR.get(f["provedor"], ()) and f["tipo"] in ("video", "imagem")
                    and int(f["w"]) > 0 and int(f["h"]) > 0 and float(f["dur"]) > 0.5)
    except (KeyError, TypeError, ValueError):
        return False


def nao_serve_mais(f, *, palavra=None, produtos=(), hoje: bool = False) -> str:
    """22/12: a ficha GUARDADA ainda responde à busca dela? "" = sim (ou não dá para saber); senão o porquê. Só a ficha da prateleira
    da casa é perguntada de novo (regra muda sem rede: `so_com`, produto do cliente, ficha que perdeu o conceito); a de banco de fora
    foi escolhida pela prévia e fica. Com a prateleira desligada ninguém pergunta: o filme sai como saía. Nunca levanta."""
    from motor.apoio_externo import prateleira
    try:
        if not isinstance(f, dict) or f.get("provedor") != prateleira.PROVEDOR or not prateleira.ligada():
            return ""
        if f.get("situacao"):                               # a imagem da situação («botou na brasa»), longe do nome do produto: broll_frase.completar_apoio
            produtos = ()
        return prateleira.responde(f.get("ref"), {"busca": f.get("busca"), "busca_en": f.get("busca_en"), "palavra": palavra}, produtos, hoje=hoje)
    except Exception:  # noqa: BLE001 - a pergunta nova nunca derruba a resolução: na dúvida a imagem fica
        return ""


def m_livre(usados) -> str:
    return next(f"M{n}.1" for n in range(900, 1000) if f"M{n}.1" not in usados)


def fonte_id(f: dict) -> str:
    return "A" + f["id"]                               # sem «_»: o EDL usa C03_1 para o trecho 1 do clipe


def clipe(f: dict, m: str) -> tuple[dict, dict, dict]:
    """(clipe, momento, análise) no formato que o resolvedor lê do catálogo e das análises."""
    fid, dur = fonte_id(f), float(f["dur"])
    mom = {"id": m, "tipo": ORIGEM, "t0": 0.0, "t1": dur, "nota": 3, "desc": str(f.get("busca") or "")}
    cli = {"id": fid, "arquivo": fid, "falas": [], "momentos": [mom], "ambientes": [], "_apoio": f}
    an = {"arquivo": {"id": fid, "chave": f["chave"]}, "derivados": {"trechos": [], "quadros_chave": []},
          "midia": {"w": int(f["w"]), "h": int(f["h"]), "fps": 30.0, "duracao": dur}, "sinais": {}, "transcricao": {"segmentos": []}}
    return cli, mom, an


def fonte_edl(f: dict) -> dict:
    from motor.apoio_externo import prateleira
    nome, url = licencas.BRANCA[f["licenca"]]
    fonte = prateleira.nome_da_fonte(f.get("ref")) if f["provedor"] == prateleira.PROVEDOR else f["provedor"]
    return {"chave": f["chave"], "audio": None, "offset": 0.0, "rotacao": 0, "fps": 30.0, "origem": ORIGEM,
            "licenca": {"tipo": f["licenca"], "nome": nome, "url": url or None, "fonte": fonte, "id": str(f.get("ref") or f["id"]),
                        "pagina": f.get("pagina") or None, "autor": f.get("autor") or None}}


def etiqueta(busca: str, busca_en: str | None) -> dict:
    """O que se vê no plano, curto, em português e inglês ("carne na grelha" / "meat grill"): quem escolhe o som do plano lê daqui."""
    from motor.apoio_externo import consultas
    return {"pt": str(busca)[:80], "en": (str(busca_en or "").strip() or consultas.traduzir(busca) or str(busca))[:80]}


FOTO_ZOOM, FOTO_ANDA = 1.16, 0.03
PARADO_ZOOM = 1.14                                    # vídeo de banco em que quase nada se mexe


def camera(k: int, cx: float = 0.5, cy: float = 0.5, foto: bool = False, parado: bool = False, perto: float = 1.0) -> list[list[float]]:
    """Movimento em todo plano de fora, nunca o mesmo duas vezes seguidas. O vídeo já se mexe: zoom lento de 8%, aproximando e afastando
    (receita do filme aprovado pelo dono: 5 a 10%). A FOTO com 8% em 2 s lia como parada (23/12, açougue v23: as 4 imagens de apoio
    eram fotos): 16%, em rodízio de aproximar, correr de lado, afastar e subir, sempre em volta do assunto (`cx`, `cy`)."""
    if not foto:
        z = PARADO_ZOOM if parado else 1.08
        a, b = (round(perto * q, 4) for q in ((1.0, z) if k % 2 == 0 else (z, 1.0)))
        return [[0, a, cx, cy], [1, b, cx, cy]]
    z, d = FOTO_ZOOM, FOTO_ANDA
    a, b = (((1.0, 0, 0), (z, 0, 0)), ((z, -d, 0), (z, d, 0)), ((z, 0, 0), (1.0, 0, 0)), ((z, 0, d), (z, 0, -d)))[k % 4]
    return [[t, q[0], round(min(1.0, max(0.0, cx + q[1])), 4), round(min(1.0, max(0.0, cy + q[2])), 4)] for t, q in ((0, a), (1, b))]


def vestir(p: dict, k: int, f: dict, hoje: bool = False) -> None:
    """A câmera do plano de fora e, no filme de hoje, o que só se sabe com o arquivo na mão (servico.materializar): o vídeo parado ganha mais
    câmera, e a luz e o branco andam metade do caminho até o filme. Só metade, e a luz pouco: brasa no escuro é escura mesmo."""
    p["enquadre"] = camera(k, *foco(f), **({"parado": True} if hoje and f.get("parado") else {}), perto=_aperto(f))
    if not hoje:
        return
    p["apoio_tipo"] = f["tipo"]
    if isinstance(f.get("luz"), dict):
        from motor.etapas import cor as COR
        b = COR.balanco({**f["luz"], "pele": None}, p.get("cor") or "neutro")
        p["balanco"] = {"ganho": [round(1 + (g - 1) / 2, 3) for g in b["ganho"]], "exp": round(min(1.1, max(0.88, b["exp"] ** 0.5)), 3)}


def _aperto(f: dict) -> float:
    from motor.apoio_externo import prateleira
    return prateleira.aperto(f.get("ref")) if f.get("provedor") == prateleira.PROVEDOR else 1.0


def foco(f: dict) -> tuple[float, float, bool]:
    """Onde o recorte da tela é centrado, e se é foto (o que `camera` precisa). Banco de fora: o meio, que é o que a escolha pontuou.
    Prateleira: o ponto marcado na ficha."""
    from motor.apoio_externo import prateleira
    cx, cy = prateleira.foco(f.get("ref")) if f.get("provedor") == prateleira.PROVEDOR else (0.5, 0.5)
    return cx, cy, f.get("tipo") == "imagem"
