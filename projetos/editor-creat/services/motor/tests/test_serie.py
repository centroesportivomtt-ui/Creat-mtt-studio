"""21/12: um pedido, vários filmes (motor/serie.py). O pedido real do Super Kal («quero videos grandes para postar varios», 23 vídeos) virou UM
filme de 36 s. Aqui: a leitura do pedido, a duração por palavra, a pauta com e sem IA, os projetos irmãos ponta a ponta com a fila de verdade
(catálogo real, etapas pagas falsas), um filme de cada vez, apagar um sem quebrar outro, reinício e o projeto comum igual a antes."""
import json
import os
import pathlib

import pytest

from b_sintetico import analise
from s3_falso import S3Falso

from motor import apagar, banco, config, etapas, pipeline, serie, worker
from motor.etapas import catalogo, direcao
from motor.etapas import duracao_pedida as DP
from motor.provedores import armazenamento_de

PEDIDO_REAL = "escolha um formato para esse tipo de video, quero videos grandes para postar varios"
SIM = (
    'escolha um formato para esse tipo de video, quero videos grandes para postar varios',
    'quero vários vídeos do mercado',
    'faz varios videos',
    'uns 5 vídeos',
    'quero uns 5 videos',
    '3 reels',
    'faz 3 reels disso',
    'um vídeo por setor',
    '1 video por setor',
    'um video pra cada setor',
    'quero uma série',
    'faz uma serie de videos sobre o mercado',
    'quero os videos separados',
    'faz varios vidios pra postar',
    'quero mais de um video',
    'preciso de 4 reels pro insta',
    'transforme em 3 reels',
    'mandei 23 vídeos, quero vários',
    'mandei 23 vídeos, faz 4 filmes com isso',
    'nao quero um video so, quero varios',
    'cada setor um video',
    'cada corredor vira um reels',
    'videos pra postar todo dia, faz ai',
    'edita uns dez videos curtos',
    'quero 5 vídeos de 30 segundos cada',
    'quero três filmes longos',
    'divide em 4 videos',
    'um vídeo do açougue e outro da padaria',
    'faça um vídeo do açougue, um da padaria e um do hortifruti',
    'quero vários vídeos: açougue, padaria e caixa',
    'pode fazer diversos videos',
    'queria varios reels diferentes',
    'faz um pacote de 5 reels',
    'quero varioss videoos',
    'um reels de cada setor',
    'separa por setor, videos grandes',
    'quero postar vários',
    'faz um video separado para cada produto',
)
NAO = (
    'vários cortes',
    'quero um vídeo com vários cortes',
    'um reel com vários planos',
    'corta 2 segundos do começo',
    'quero um 3 em 1',
    'um vídeo só',
    'quero um video so',
    'junte vários vídeos num só',
    'junta esses 5 videos em um',
    'mandei 5 vídeos, faz um reel',
    'faz um reel com esses 3 vídeos',
    'são 23 vídeos do passeio, quero um filme de 1 minuto',
    'reel do evento',
    'quero um video de 90 segundos',
    'usa os melhores momentos dos 5 vídeos',
    'um vídeo mostrando vários produtos',
    'faz um filme mostrando um pouco de cada setor',
    'um video por favor',
    'quero uma série de produtos aparecendo rápido',
    'estilo série da netflix',
    'gravei varios videos no mercado, faz um reel bem legal',
    'não quero vários vídeos',
    'quero um reel juntando varios videos que mandei',
    'vídeo com 3 pessoas falando',
    'mostra varios setores',
    'quero vários efeitos no vídeo',
    'o video tem 2 pessoas',
    'faça um vídeo sobre açougue, padaria e caixa',
    'um vídeo com começo, meio e fim',
    'edite varios videos que mandei num filme',
    'quero um vídeo com vários vídeos na tela ao mesmo tempo',
    'faz do seu jeito',
    '',
    'um filme da série A do brasileirão',
    'reel com 5 dicas',
    'quero 1 vídeo de 3 minutos',
    'coloca vários textos',
    'reels pro cliente, 9:16',
    'um take do açougue, um da padaria e um do caixa no vídeo',
    'tem varios videos ai, escolhe os melhores e faz um filme',
)


# ================================================================ o pedido
@pytest.mark.parametrize("texto", SIM)
def test_pede_varios_filmes(texto):
    assert serie.serie_do_pedido({"texto": texto}) is not None


@pytest.mark.parametrize("texto", NAO)
def test_nao_pede_varios_filmes(texto):
    assert serie.serie_do_pedido({"texto": texto}) is None


def test_quantos_por_e_temas():
    s = serie.serie_do_pedido
    assert s("quero uns 5 vídeos")["quantos"] == 5 and s("faz tres reels")["quantos"] == 3 and s(PEDIDO_REAL)["quantos"] is None
    assert s("um video por setor")["por"] == "setor"
    assert s("faça um vídeo do Açougue, um da padaria e um do hortifruti")["temas"] == ["Açougue", "padaria", "hortifruti"]
    assert s("vários vídeos\n1. açougue\n2. padaria")["temas"] == ["açougue", "padaria"]
    assert s("faz varios videos do mercado")["temas"] == []


def test_ajuste_de_filme_pronto_nunca_e_serie():
    assert serie.serie_do_pedido({"texto": "quero 3 videos", "ajustes_de": "v2"}) is None
    assert serie.serie_do_pedido(None) is None and serie.serie_do_pedido({}) is None


# ================================================================ a duração
@pytest.mark.parametrize("texto, alvo", [
    (PEDIDO_REAL, 90), ("vídeo bem longo", 90), ("vídeos completos", 90), ("um reels curtinho", 25), ("vídeo rápido", 25),
    ("vídeo grande de 2 minutos", 120), ("vídeos curtos de 40 segundos", 40), ("1 minuto e meio", 90), ("2 minutos e meio", 150), ("um minuto", 60),
    ("letra grande no vídeo", None), ("cortes rápidos", None), ("esses vídeos grandes que mandei", None), ("não quero vídeo longo", None),
    ("nos primeiros 10 segundos põe a logo", None), ("tenho 8 minutos de gravação", None), ("às 10:30 abre a loja", None)])
def test_duracao_por_palavra_e_numero(texto, alvo):
    assert DP.do_pedido({"texto": texto}) == alvo


def test_faixa_dos_filmes_da_serie():
    assert DP.faixa({"texto": PEDIDO_REAL}) == (60, 90) and DP.faixa({"texto": "3 vídeos de 45 segundos"}) == (45, 45)
    assert DP.faixa({"texto": "3 reels"}) == (30, 60) and DP.faixa({"texto": "x", "duracao_alvo": 70}) == (70, 70)


def test_o_alvo_chega_ao_resolvedor_e_o_ajuste_do_dono_manda():
    p = {"texto": PEDIDO_REAL}
    assert direcao.pedido_para_resolver(p, [])["duracao_alvo"] == 90 and "duracao_alvo" not in p
    assert "duracao_alvo" not in direcao.pedido_para_resolver(p, [], "deixa mais curto")
    assert direcao.pedido_para_resolver(p, [], "deixa com 40 segundos")["duracao_alvo"] == 40
    vivos = [{"texto": PEDIDO_REAL, "de": None}, {"texto": "quero com 50 segundos", "de": "v1"}, {"texto": "troca a música", "de": "v2"}]
    assert direcao.pedido_para_resolver(p, vivos)["duracao_alvo"] == 50
    # filme de série: a duração que a pauta deu vale, até o dono falar de duração num ajuste
    s = {**p, "duracao_alvo": 72.0, "serie": {"id": "s"}}
    assert direcao.pedido_para_resolver(s, [])["duracao_alvo"] == 72 and direcao.pedido_para_resolver(s, [], "com 40 segundos")["duracao_alvo"] == 40
    assert direcao.pedido_para_resolver(s, [], "deixa mais curto")["duracao_alvo"] is None
    assert direcao.pedido_para_resolver({"texto": "reel do evento"}, []) == {"texto": "reel do evento"}
    assert "DURAÇÃO PEDIDA PELO DONO: 90 s" in DP.linha_do_prompt(90)
    assert "Acrescente falas" in DP.aviso_ao_critico({"duracao": 36}, 90) and DP.aviso_ao_critico({"duracao": 88}, 90) is None


def test_prompt_do_diretor_leva_duracao_e_foco():
    from motor.memoria.loja import Loja
    p = {"texto": PEDIDO_REAL, "duracao_alvo": 90, "serie": {"id": "s", "n": 2, "de": 3, "titulo": "Padaria", "foco": "o pão", "outros": ["Açougue"]}}
    txt = direcao.montar_prompt(Loja(), "", p)[2]
    assert "`duracao_alvo` = 90" in txt and "FILME 2 DE 3: «Padaria»" in txt and "«Açougue»" in txt
    comum = direcao.montar_prompt(Loja(), "", {"texto": "reel"})[2]
    assert "DURAÇÃO PEDIDA" not in comum and "FILME" not in comum


class _Diretor:
    """Diretor que sempre fecha curto (alvo 16 s): o caso do dia, 36 s para quem pediu filme grande."""
    nome = "gemini"

    def dirigir(self, *, pedido_txt, **_):
        from b_sintetico import direcao as d0
        from motor.cerebro import orcamento
        self.pedido_txt, d = pedido_txt, d0()
        d["blocos"][1]["texto_tela"] = [{"texto": "ABA 01", "na_palavra": "a gente trabalha"}]
        d["blocos"][1]["cobertura"][0]["na_palavra"] = "automação"
        return d, orcamento.uso("x", entrada=1, saida=1)

    def criticar(self, *, direcao, problemas, **_):
        from motor.cerebro import orcamento
        self.problemas = problemas
        return direcao, orcamento.uso("x", entrada=1, saida=1)


def _dirigir(pedido, correcao=None):
    from b_sintetico import TRILHAS
    from motor.memoria.loja import Loja
    an, c = analise(), _Diretor()
    cat, txt = catalogo.montar([an], pedido, "p_t")
    return c, direcao.dirigir_e_resolver(cerebro=c, loja=Loja(), catalogo=cat, catalogo_txt=txt, pedido=direcao.pedido_para_resolver(pedido, []),
                                         analises={"a001": an}, trilhas=TRILHAS, correcao=correcao)


def test_o_diretor_nao_ignora_a_duracao_pedida(dados):
    c, r = _dirigir({"texto": PEDIDO_REAL})
    assert "DURAÇÃO PEDIDA PELO DONO: 90 s" in c.pedido_txt
    assert r["direcao"]["duracao_alvo"] == 90                                             # o alvo é o do dono, não os 16 s que ele escreveu
    assert c.problemas[0].startswith("DURAÇÃO: o dono pediu 90 s") and "Acrescente falas" in c.problemas[0]      # e o crítico é cobrado
    c, r = _dirigir({"texto": "um reel do evento"})
    assert r["direcao"]["duracao_alvo"] == 16 and not any(str(x).startswith("DURAÇÃO:") for x in c.problemas)     # sem pedido, como antes


# ================================================================ a pauta
TEMAS = {"açougue": "picanha", "padaria": "croissant", "hortifruti": "banana", "bebidas": "cerveja"}
RUIDO = "aqui tudo fresquinho para voce levar hoje com qualidade"


def _material(pid="p_original", por_tema=2, dur=100.0, temas=TEMAS):
    """`por_tema` vídeos de ~82 s de fala para cada tema, na ordem da gravação."""
    out, n = [], 0
    for tema, coisa in temas.items():
        for _ in range(por_tema):
            n += 1
            falas = [(1.0 + k * 10.0, f"{tema} {coisa} {tema} {coisa} {tema} " + " ".join(RUIDO.split() * 2)) for k in range(int(dur / 10) - 1)]
            a = analise(f"a{n:03d}", f"20261221_10{n:02d}00.mov", projeto=pid, falas=falas, dur=dur)
            a["arquivo"]["gravado_em"] = f"2026-12-21T10:{n:02d}:00-03:00"
            a["visao"] = {"provedor": "fixture", "resumo": f"passeio pelo {tema}", "momentos": [
                {"t0": 2.0, "t1": 8.0, "tipo": "broll", "desc": f"{coisa} no balcão", "nota": 4}]}
            out.append(a)
    return out


PEDIDO_TRES = "quero 3 videos grandes para postar"


def _quer(texto=PEDIDO_REAL):
    return serie.serie_do_pedido(texto)


def _cobre_sem_repetir(filmes):
    vistos = [(a, tuple(map(tuple, f["trechos"].get(a) or []))) for f in filmes for a in f["arquivos"]]
    inteiros = [a for a, t in vistos if not t]
    assert len(vistos) == len(set(vistos)) and len(inteiros) == len(set(inteiros)) and not set(inteiros) & {a for a, t in vistos if t}


def test_pauta_sem_ia_divide_por_assunto_e_e_determinista():
    m = _material()
    pl = serie.planejar(m, {"texto": "quero 4 videos grandes"}, _quer("quero 4 videos grandes"))
    assert pl["por"] == "código" and [f["arquivos"] for f in pl["filmes"]] == [["a001", "a002"], ["a003", "a004"], ["a005", "a006"], ["a007", "a008"]]
    assert all(60 <= f["duracao"] <= 90 for f in pl["filmes"]) and "çougue" in pl["filmes"][0]["titulo"].lower()
    assert len({f["titulo"] for f in pl["filmes"]}) == 4
    assert pl == serie.planejar(list(reversed(m)), {"texto": "quero 4 videos grandes"}, _quer("quero 4 videos grandes"))
    _cobre_sem_repetir(pl["filmes"])


def test_pauta_com_ia_e_conferida_por_codigo():
    visto = {}

    def ia(instr, texto, esquema):
        visto.update(instr=instr, texto=texto)
        return {"filmes": [{"titulo": "Carnes do dia", "tema": "", "foco": "o balcão de carnes", "pedacos": ["a001", "a002", "zzz"]},
                           {"titulo": "Pão quente", "tema": "", "foco": "a padaria", "pedacos": ["a002", "a003", "a004"]},
                           {"titulo": "Sem material", "tema": "", "foco": "x", "pedacos": ["a001"]}],
                "fora": [{"titulo": "Estacionamento", "motivo": "só imagem tremida"}]}
    pl = serie.planejar(_material(), {"texto": PEDIDO_REAL}, _quer(), ia)
    assert pl["por"] == "ia" and [f["titulo"] for f in pl["filmes"]] == ["Carnes do dia", "Pão quente"]
    assert pl["filmes"][1]["arquivos"] == ["a003", "a004"]                       # o a002 já era do primeiro
    assert {x["titulo"] for x in pl["fora"]} == {"Sem material", "Estacionamento"} and all(x["motivo"] for x in pl["fora"])
    assert "a001 |" in visto["texto"] and "picanha" in visto["texto"] and "60 a 90 s" in visto["instr"] and "no máximo 5 filmes" in visto["instr"]


@pytest.mark.parametrize("resposta", [None, "", {}, {"filmes": "x"}, {"filmes": [{"titulo": "Um só", "tema": "", "foco": "", "pedacos": ["a001", "a002"]}], "fora": []}])
def test_resposta_ruim_da_ia_cai_na_divisao_por_codigo(resposta):
    pl = serie.planejar(_material(), {"texto": PEDIDO_REAL}, _quer(), lambda *a: resposta)
    assert pl["por"] == "código" and 2 <= len(pl["filmes"]) <= 5

    def quebra(*a):
        raise RuntimeError("sem crédito")
    assert serie.planejar(_material(), {"texto": PEDIDO_REAL}, _quer(), quebra)["por"] == "código"


def test_no_maximo_cinco_e_material_pouco_segue_com_um():
    muitos = {f"tema{chr(97 + k)}xyz": f"coisa{chr(97 + k)}" for k in range(8)}
    assert len(serie.planejar(_material(temas=muitos), {"texto": "quero 10 vídeos"}, _quer("quero 10 vídeos"))["filmes"]) == 5
    pouco = serie.planejar(_material(por_tema=1, temas={"açougue": "picanha"}), {"texto": PEDIDO_REAL}, _quer())
    assert pouco["filmes"] == [] and "só dá para um filme" in pouco["motivo"]


def test_temas_do_dono_viram_os_filmes_conferidos_no_material():
    t = "quero vários vídeos grandes: açougue, padaria e farmácia"
    pl = serie.planejar(_material(), {"texto": t}, _quer(t))
    assert [f["arquivos"] for f in pl["filmes"]] == [["a001", "a002"], ["a003", "a004"]]
    assert pl["fora"] == [{"titulo": "farmácia", "motivo": "não achei ninguém falando nem imagem disso no material"}]
    # tema que existe mas não sustenta 60 s bons
    m = _material(temas={"açougue": "picanha", "padaria": "croissant"}) + [
        {**a, "arquivo": {**a["arquivo"], "id": "a009"}} for a in _material(por_tema=1, dur=40.0, temas={"bebidas": "cerveja"})]
    t = "faz um vídeo longo do açougue, um da padaria e um das bebidas"
    pl = serie.planejar(m, {"texto": t}, _quer(t))
    assert len(pl["filmes"]) == 2 and pl["fora"][0]["titulo"] == "bebidas" and "precisa de uns 69" in pl["fora"][0]["motivo"]


def test_com_ia_os_filmes_sao_so_os_temas_do_dono():
    t = "faz 3 vídeos grandes: Açougue, padaria e bebidas"

    def ia(instr, texto, esquema):
        assert "Açougue; padaria; bebidas" in instr
        return {"filmes": [{"titulo": "Pão quentinho", "tema": "padaria", "foco": "x", "pedacos": ["a003", "a004"]},
                           {"titulo": "O balcão de carnes", "tema": "Açougue", "foco": "y", "pedacos": ["a001", "a002"]},
                           {"titulo": "Frutas", "tema": "hortifruti", "foco": "z", "pedacos": ["a005", "a006"]}], "fora": []}
    pl = serie.planejar(_material(), {"texto": t}, _quer(t), ia)
    assert [f["titulo"] for f in pl["filmes"]] == ["Pão quentinho", "O balcão de carnes"]        # ninguém pediu hortifruti
    assert pl["fora"] == [{"titulo": "bebidas", "motivo": "o material disso não fecha um filme"}]


def test_lista_que_nao_e_tema_nao_estraga_a_pauta():
    t = "quero 3 vídeos sobre o mercado, bem dinâmicos e modernos"
    assert len(serie.planejar(_material(), {"texto": t}, _quer(t))["filmes"]) == 3


def test_video_longo_rende_varios_filmes_sem_repetir_trecho():
    a = _material(por_tema=1, dur=700.0, temas={"açougue": "picanha"})
    pl = serie.planejar(a, {"texto": "faz 3 videos"}, _quer("faz 3 videos"))
    assert len(pl["filmes"]) == 3 and all(f["arquivos"] == ["a001"] and f["trechos"]["a001"] for f in pl["filmes"])
    faixas = sorted(t for f in pl["filmes"] for t in f["trechos"]["a001"])
    assert faixas[0][0] == 0 and faixas[-1][1] == 700 and all(x[1] <= y[0] for x, y in zip(faixas, faixas[1:]))
    partes = [serie.do_filme(a, f) for f in pl["filmes"]]
    ss = [s["s"] for p in partes for s in p[0]["transcricao"]["segmentos"]]
    assert sorted(ss) == [s["s"] for s in a[0]["transcricao"]["segmentos"]] and len(ss) == len(set(ss))


# ================================================================ ponta a ponta
class Editor:
    """Fila de verdade, catálogo de verdade; as etapas pagas e de vídeo são falsas."""

    def __init__(self, monkeypatch, pedido=PEDIDO_REAL, material=None, pid="p_original", estado="dirigindo", dados_=None, **campos):
        self.cfg = config.carregar()
        self.arm = armazenamento_de(self.cfg)
        self.con = banco.conectar(self.cfg.banco)
        self.pid, self.dirigidos, self.reprova = pid, [], set()
        d = {"usuario": "xande", "envio_fechado": True, "pedido": {"texto": pedido, "cliente": "super-kal"}, "dicas": ["Kal"], **(dados_ or {})}
        t = banco.agora_iso()
        self.con.execute("INSERT INTO projetos (id, nome, estado, tipo_video, criado, atualizado, dados) VALUES (?,?,?,?,?,?,?)",
                         (pid, "Super Kal do dia", estado, "evento", t, t, json.dumps(d)))
        for a in material if material is not None else _material(pid):
            aid, base = a["arquivo"]["id"], f"derivados/{pid}/{a['arquivo']['id']}"
            self.arm.gravar_bytes(a["arquivo"]["chave"], b"video " + aid.encode())
            self.arm.gravar_bytes(f"{base}/audio.wav", b"som " + aid.encode())
            self.arm.gravar_bytes(f"{base}/kf/0000.jpg", b"jpg " + aid.encode())
            self.arm.gravar_json(f"{base}/uso_visao.json", {"custo_usd": 0.2})
            self.arm.gravar_json(f"{base}/ingest.json", {"assinatura": f"ing-{aid}", "arquivo": a["arquivo"]})
            a["derivados"] = {"audio_wav": f"{base}/audio.wav", "quadros_chave": [{"t": 2.0, "chave": f"{base}/kf/0000.jpg"}]}
            self.arm.gravar_json(f"{base}/analise.json", a)
            self.con.execute("INSERT INTO arquivos (id, projeto, nome, chave, bytes, estado, criado) VALUES (?,?,?,?,?,?,?)",
                             (aid, pid, a["arquivo"]["nome"], a["arquivo"]["chave"], 10, "analisado", t))
        self.arm.gravar_json(f"projetos/{pid}/pedido.json", {"versao": "1", "projeto": pid, "texto": pedido, "tipo_video": "evento", "modo": "cinema", "formato": "4:5",
                                                              "cliente": "super-kal", "obrigatorio": ["preço"], "proibido": ["palavrão"], **campos})

        def dirigir(ctx):
            self.dirigidos.append(ctx.projeto)
            return {"versao": f"v{self.dirigidos.count(ctx.projeto)}", "cerebro": "fixture"}
        etapas.carregar_todas()                      # importa as de verdade ANTES (um import tardio as poria no lugar das falsas)
        falsas = {n: (lambda ctx: {}) for n in etapas.ORDEM}
        falsas.update(catalogo=catalogo.rodar, direcao=dirigir, portao=lambda ctx: {"aprovado": True},
                      qa=lambda ctx: {"aprovado": ctx.projeto not in self.reprova})
        monkeypatch.setattr(etapas, "_REGISTRO", falsas)
        monkeypatch.setattr(worker, "carregar_todas", lambda: falsas)

    def rodar(self, ate=None):
        n = 0
        while (ate is None or not ate()) and worker.rodar_um(self.con, self.cfg, self.arm, "w"):
            n += 1
            assert n < 200

    def projetos(self):
        return {r["id"]: {**dict(r), "dados": json.loads(r["dados"])} for r in self.con.execute("SELECT * FROM projetos")}

    def filmes(self):
        return sorted((p for p in self.projetos().values() if p["dados"].get("serie")), key=lambda p: p["dados"]["serie"]["n"])

    def pedido(self, pid):
        return self.arm.ler_json(f"projetos/{pid}/pedido.json")


@pytest.fixture()
def ed(dados, monkeypatch):
    e = Editor(monkeypatch, pedido=PEDIDO_REAL)
    banco.enfileirar(e.con, "catalogo", e.pid, prioridade=3)
    return e


def test_ponta_a_ponta_um_projeto_por_filme_um_de_cada_vez(ed):
    import validar
    ed.rodar(ate=lambda: ed.dirigidos)
    fs = ed.filmes()
    de = len(fs)
    assert 2 <= de <= 5 and fs[0]["id"] == ed.pid
    # o segundo não gasta nada enquanto o primeiro não fica pronto
    assert ed.dirigidos == [ed.pid] and [f["estado"] for f in fs[1:]] == ["esperando"] * (de - 1)
    assert not ed.con.execute("SELECT 1 FROM jobs WHERE projeto<>?", (ed.pid,)).fetchone()
    ed.rodar()
    fs = ed.filmes()
    assert ed.dirigidos == [f["id"] for f in fs] and all(f["estado"] == "entregue" for f in fs)      # na ordem, uma direção para cada
    usados = [a for f in fs for a in f["dados"]["serie"]["arquivos"]]
    assert len(usados) == len(set(usados))
    for f in fs:
        s, p = f["dados"]["serie"], ed.pedido(f["id"])
        assert (s["id"], s["de"]) == (fs[0]["dados"]["serie"]["id"], de) and s["custo_previsto_usd"] == round(de * 0.4, 2) and s["fora"] == []
        assert f["dados"]["usuario"] == "xande" and f["tipo_video"] == "evento"
        assert validar.erros("pedido", p) == [] and p["projeto"] == f["id"] and p["serie"]["titulo"] == s["titulo"] and p["texto"] == PEDIDO_REAL
        assert (p["cliente"], p["modo"], p["formato"], p["obrigatorio"], p["proibido"]) == ("super-kal", "cinema", "4:5", ["preço"], ["palavrão"])
        assert 60 <= p["duracao_alvo"] <= 90
        cat = ed.arm.ler_json(f"projetos/{f['id']}/catalogo.json")
        assert [c["arquivo"] for c in cat["clipes"]] == s["arquivos"]                       # o diretor só vê o material deste filme
    for f in fs[1:]:
        assert f["nome"] == f"{f['dados']['serie']['titulo']} · Super Kal do dia"
        assert not ed.con.execute("SELECT 1 FROM jobs WHERE projeto=? AND etapa IN ('ingest','analise')", (f["id"],)).fetchone()     # nada lido de novo
        msgs = [e["mensagem"] or "" for e in banco.eventos_desde(ed.con, f["id"])]
        n = f["dados"]["serie"]["n"]
        assert any(f"Filme {n} de {de}: «{f['dados']['serie']['titulo']}»" in m and f"Esperando o filme {n - 1} ficar pronto" in m for m in msgs)
    aviso = next(e for e in banco.eventos_desde(ed.con, ed.pid) if e["tipo"] == "aviso")
    assert aviso["mensagem"].startswith(f"Seu pedido vira {de} filmes: ") and all(f["dados"]["serie"]["titulo"] in aviso["mensagem"] for f in fs)
    assert validar.erros("evento", {k: v for k, v in aviso.items()}) == []


@pytest.fixture()
def tres(dados, monkeypatch):
    e = Editor(monkeypatch, pedido=PEDIDO_TRES)
    banco.enfileirar(e.con, "catalogo", e.pid, prioridade=3)
    return e


def test_filme_com_defeito_segura_os_seguintes_ate_ser_entregue_ou_solto(tres):
    ed = tres
    ed.reprova.add(ed.pid)
    ed.rodar()
    fs = ed.filmes()
    assert fs[0]["estado"] == "reprovado_qa" and all(f["estado"] == "esperando" for f in fs[1:]) and set(ed.dirigidos) == {ed.pid}
    assert "ele parou e precisa de você" in serie.espera(ed.con, fs[1]["id"], "esperando", fs[1]["dados"]["serie"])["frase"]
    # reinício, varredura e pedido regravado não furam a fila
    assert pipeline.reconciliar(ed.con) == 0 and serie.varrer(ed.con) == {"soltos": 0} and pipeline.tentar_dirigir(ed.con, fs[1]["id"]) is False
    assert worker.limpezas(ed.con)["serie"] == {"soltos": 0}
    r = serie.soltar(ed.con, ed.pid)                                     # à mão: o próximo da fila
    assert r["solto"] == fs[1]["id"] and r["n"] == 2
    ed.rodar()
    assert [f["estado"] for f in ed.filmes()] == ["reprovado_qa"] + ["entregue"] * (len(fs) - 1)      # o 2 pronto solta o 3...
    assert serie.soltar(ed.con, ed.pid) is None


def test_a_varredura_recupera_entrega_perdida(tres, monkeypatch):
    ed = tres
    monkeypatch.setattr(serie, "entregue", lambda *a: (_ for _ in ()).throw(RuntimeError("caiu")))
    ed.rodar()
    fs = ed.filmes()
    assert fs[0]["estado"] == "entregue" and fs[1]["estado"] == "esperando"         # a entrega do 1 não cai por causa do 2
    assert serie.varrer(ed.con) == {"soltos": 1} and serie.varrer(ed.con) == {"soltos": 0}
    assert [f["estado"] for f in ed.filmes()] == ["entregue", "dirigindo", "esperando"]


def test_apagar_um_nao_quebra_os_outros(tres):
    ed = tres
    ed.rodar(ate=lambda: ed.dirigidos)
    ed.reprova.add(ed.pid)
    ed.rodar()
    fs = ed.filmes()
    aid = fs[1]["dados"]["serie"]["arquivos"][0]
    a, b = (ed.arm.caminho_local(f"entrada/{p}/{aid}.mov") for p in (ed.pid, fs[1]["id"]))
    assert os.path.samefile(a, b)                                         # hardlink: não gastou disco
    apagar.apagar(ed.cfg, ed.pid, "Super Kal do dia", limpar_agora=False)
    apagar.limpar_arquivos(ed.cfg, ed.pid)
    assert not a.exists() and b.read_bytes() == b"video " + aid.encode()
    an = ed.arm.ler_json(f"derivados/{fs[1]['id']}/{aid}/analise.json")
    assert ed.pid not in json.dumps(an) and an["arquivo"]["projeto"] == fs[1]["id"]
    assert ed.arm.existe(an["derivados"]["audio_wav"]) and ed.arm.existe(an["derivados"]["quadros_chave"][0]["chave"])
    assert not ed.arm.existe(f"derivados/{fs[1]['id']}/{aid}/uso_visao.json")      # o gasto da visão não entra duas vezes no livro
    assert serie.varrer(ed.con) == {"soltos": 1}                          # quem ele esperava não existe mais
    ed.rodar()
    assert all(f["estado"] == "entregue" for f in ed.filmes()) and len(ed.filmes()) == len(fs) - 1
    # e o contrário: apagar um irmão não toca no material do outro
    resto = ed.filmes()
    apagar.apagar(ed.cfg, resto[0]["id"], resto[0]["nome"], limpar_agora=False)
    apagar.limpar_arquivos(ed.cfg, resto[0]["id"])
    assert all(ed.arm.existe(r["chave"]) for r in ed.con.execute("SELECT chave FROM arquivos"))


def test_job_refeito_nao_cria_irmaos_em_dobro_nem_paga_a_pauta_de_novo(ed, monkeypatch):
    chamadas = []

    def ia(instr, texto, esquema):
        chamadas.append(1)
        return {"filmes": [{"titulo": t, "tema": "", "foco": t, "pedacos": ps} for t, ps in
                           (("Carnes", ["a001", "a002"]), ("Pães", ["a003", "a004"]), ("Frutas", ["a005", "a006"]))], "fora": []}
    monkeypatch.setattr(serie, "_perguntador", lambda ctx, p: ia)
    copiar, falhou = serie.copiar_material, []

    def cai_no_meio(arm, de, para, linhas):
        if not falhou and chamadas and para.startswith("p_") and falhou.append(para) is None:
            copiar(arm, de, para, linhas[:1])
            raise OSError("reinício no meio")
        return copiar(arm, de, para, linhas)
    monkeypatch.setattr(serie, "copiar_material", cai_no_meio)
    assert worker.rodar_um(ed.con, ed.cfg, ed.arm, "w")                   # a 1a tentativa cai com a pauta já paga
    assert len(ed.projetos()) == 1 and not list(ed.arm.listar(f"entrada/{falhou[0]}/"))
    ed.rodar(ate=lambda: ed.dirigidos)
    antes = sorted(ed.projetos())
    assert len(antes) == 3 and chamadas == [1] and falhou[0] in antes
    banco.enfileirar(ed.con, "catalogo", ed.pid, prioridade=3)            # "refazer do catálogo"
    ed.rodar()
    assert sorted(ed.projetos()) == antes and chamadas == [1]
    assert ed.pedido(ed.pid)["serie"]["titulo"] == "Carnes" and ed.filmes()[0]["dados"]["serie"]["irmaos"] == [f["id"] for f in ed.filmes()[1:]]


def test_falha_ate_o_fim_segue_com_um_filme_e_avisa(ed, monkeypatch):
    monkeypatch.setattr(serie, "copiar_material", lambda *a: (_ for _ in ()).throw(OSError("disco")))
    ed.rodar()
    assert ed.projetos()[ed.pid]["estado"] == "entregue" and len(ed.projetos()) == 1 and ed.dirigidos == [ed.pid]
    assert any("Não consegui separar" in (e["mensagem"] or "") for e in banco.eventos_desde(ed.con, ed.pid))


def test_projeto_comum_fica_como_antes(dados, monkeypatch):
    e = Editor(monkeypatch, pedido="um reel do passeio no mercado")
    antes = e.pedido(e.pid)
    banco.enfileirar(e.con, "catalogo", e.pid, prioridade=3)
    e.rodar()
    p = e.projetos()
    assert list(p) == [e.pid] and p[e.pid]["estado"] == "entregue" and "serie" not in p[e.pid]["dados"]
    assert e.pedido(e.pid) == antes and len(e.arm.ler_json(f"projetos/{e.pid}/catalogo.json")["clipes"]) == 8
    assert not e.arm.existe(f"projetos/{e.pid}/pauta.json")


def test_material_pouco_avisa_e_faz_um(dados, monkeypatch):
    e = Editor(monkeypatch, material=_material("p_original", por_tema=1, temas={"açougue": "picanha"}))
    banco.enfileirar(e.con, "catalogo", e.pid, prioridade=3)
    e.rodar()
    assert len(e.projetos()) == 1 and e.pedido(e.pid).get("serie") is None
    assert any("Você pediu mais de um filme, mas" in (x["mensagem"] or "") for x in banco.eventos_desde(e.con, e.pid))


def test_teto_de_gasto_vale_para_cada_filme(ed, monkeypatch):
    from motor.cerebro import gastos
    ed.rodar(ate=lambda: len(ed.dirigidos) == 2)
    um, dois = ed.filmes()[0]["id"], ed.filmes()[1]["id"]
    pipeline._mexer_dados(ed.con, um, lambda d: d.update(cerebro_ultimo="anthropic", relogio={"inicio": 1.0}))
    pipeline._mexer_dados(ed.con, dois, lambda d: d.update(cerebro_ultimo="anthropic", relogio={"inicio": 1.0}))
    gastos.registrar(ed.cfg, "direcao", {"custo_usd": 4.5}, projeto=dois, versao="v1")
    assert "teto" in pipeline.teto_do_filme(ed.cfg, ed.con, dois) and pipeline.teto_do_filme(ed.cfg, ed.con, um) is None
    # a pauta não conta como gasto do filme
    gastos.registrar(ed.cfg, "pauta", {"custo_usd": 9.0}, projeto=um)
    assert pipeline.teto_do_filme(ed.cfg, ed.con, um) is None


def test_custo_previsto_sai_do_livro(dados, monkeypatch):
    from motor.cerebro import gastos
    e = Editor(monkeypatch, pedido="quero 3 videos grandes")
    for k, c in enumerate((1.0, 2.0)):
        gastos.registrar(e.cfg, "direcao", {"custo_usd": c}, projeto=f"p_velho{k}", versao="v1")
    banco.enfileirar(e.con, "catalogo", e.pid, prioridade=3)
    e.rodar(ate=lambda: e.dirigidos)
    s = e.filmes()[0]["dados"]["serie"]
    assert s["de"] == 3 and s["custo_previsto_usd"] == 4.5
    assert "Custo previsto: US$ 4,50" in next(x["mensagem"] for x in banco.eventos_desde(e.con, e.pid) if x["tipo"] == "aviso")


# ================================================================ rotas e conversa
@pytest.fixture()
def cli(dados, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    monkeypatch.setenv("MOTOR_TOKEN", "tok-teste")
    from motor.api.app import criar
    c = TestClient(criar())
    c.headers.update({"Authorization": "Bearer tok-teste"})
    return c


def test_rodada_parada_com_pergunta_aberta_abre_a_serie_pelo_pedido(cli, monkeypatch):
    """O caso real: o projeto já tem análises, uma versão e «reprovado_qa» com pergunta. O pedido de novo abre a série e nada some."""
    e = Editor(monkeypatch, pedido="faz um reel", estado="reprovado_qa",
               dados_={"precisa_de_voce": {"frase": "tiro a palavra?", "pergunta": {"pergunta": "tiro?"}}, "voltas_pagas": 1, "correcoes_auto": 2})
    e.con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v1',?,'reprovada_qa','a')", (e.pid,))
    e.arm.gravar_json(f"saidas/{e.pid}/v1/edl.json", {"duracao": 36})
    r = cli.post(f"/v1/projetos/{e.pid}/pedido", json={"texto": PEDIDO_REAL, "cliente": "super-kal"})
    assert r.status_code == 201 and r.json()["dirigindo"] is True, r.text
    e.rodar(ate=lambda: e.dirigidos)
    fs = e.filmes()
    assert len(fs) >= 2 and fs[0]["id"] == e.pid and "precisa_de_voce" not in fs[0]["dados"]
    assert e.arm.ler_json(f"saidas/{e.pid}/v1/edl.json") == {"duracao": 36} and e.con.execute("SELECT 1 FROM versoes WHERE projeto=? AND id='v1'", (e.pid,)).fetchone()
    assert "precisa_de_voce" not in fs[1]["dados"] and "voltas_pagas" not in fs[1]["dados"]
    # a tela
    lista = {p["id"]: p for p in cli.get("/v1/projetos").json()}
    assert lista[fs[1]["id"]]["estado"] == "esperando" and lista[fs[1]["id"]]["serie"]["n"] == 2
    assert lista[fs[1]["id"]]["serie"]["espera"]["frase"] == "Esperando o filme 1 ficar pronto."
    v = cli.get(f"/v1/projetos/{e.pid}").json()
    assert [f["n"] for f in v["serie"]["filmes"]] == list(range(1, len(fs) + 1)) and v["serie"]["espera"] is None and v["serie"]["custo_previsto_usd"] > 0
    assert {a["id"] for a in v["arquivos"] if a["neste_filme"]} == set(fs[0]["dados"]["serie"]["arquivos"]) and len(v["arquivos"]) == 8
    # pedido regravado num filme que espera: continua esperando e continua sendo o filme dele
    r = cli.post(f"/v1/projetos/{fs[1]['id']}/pedido", json={"texto": "quero vários vídeos de 45 segundos"})
    assert r.status_code == 201 and r.json()["dirigindo"] is False and r.json()["pedido"]["serie"]["n"] == 2 and r.json()["pedido"]["duracao_alvo"] is None
    # soltar à mão
    r = cli.post(f"/v1/projetos/{fs[1]['id']}/serie/soltar")
    assert r.status_code == 202 and r.json()["solto"] == fs[1]["id"]
    for _ in fs[2:]:
        assert cli.post(f"/v1/projetos/{e.pid}/serie/soltar").status_code == 202
    assert cli.post(f"/v1/projetos/{e.pid}/serie/soltar").status_code == 409
    assert cli.post("/v1/projetos/p_naoexiste/serie/soltar").status_code == 404


def test_projeto_comum_na_api(cli, monkeypatch):
    e = Editor(monkeypatch, pedido="um reel")
    assert cli.get("/v1/projetos").json()[0]["serie"] is None and cli.get(f"/v1/projetos/{e.pid}").json()["serie"] is None
    assert cli.post(f"/v1/projetos/{e.pid}/serie/soltar").status_code == 409


def test_a_conversa_sabe_da_serie(ed):
    from motor.conversa import ferramentas
    ed.rodar(ate=lambda: ed.dirigidos)
    fs = ed.filmes()
    r = ferramentas.executar(ed.cfg, fs[1]["id"], None, "ver_projeto", {})[0]["serie"]
    assert (r["filme"], r["de"], r["esperando"]) == (2, len(fs), "o filme 1 ficar pronto") and [f["este"] for f in r["filmes"]].index(True) == 1
    assert r["titulo"] == {"de_fora": fs[1]["dados"]["serie"]["titulo"]}


def test_a_conversa_abre_a_serie_num_projeto_que_ja_parou(dados, monkeypatch):
    from motor.conversa import acoes
    e = Editor(monkeypatch, pedido="faz um reel", estado="entregue")
    e.con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v1',?,'entregue','a')", (e.pid,))
    assert acoes.guarda_pedido(e.con, e.pid) is not None and acoes.guarda_pedido(e.con, e.pid, entrada={"texto": "troca a música"}) is not None
    assert acoes.guarda_pedido(e.con, e.pid, entrada={"texto": PEDIDO_REAL}) is None
    assert "VÁRIOS filmes" in acoes.pode(e.con, e.pid, e.cfg)["porque"]
    c = acoes.cartao_pedido(e.cfg, e.con, e.pid, {"texto": PEDIDO_REAL}, turno="t", tool_use_id="x")
    assert "um projeto para cada um" in c["atencao"] and c["comeca_agora"] is True
    e.arm.gravar_json(f"projetos/{e.pid}/pedido.json", {**e.pedido(e.pid), "ajustes_de": "v1"})
    assert acoes.executar_pedido(e.cfg, e.pid, {"texto": PEDIDO_REAL}) == {"feito": True, "dirigindo": True} and e.pedido(e.pid)["ajustes_de"] is None
    assert acoes.guarda_pedido(e.con, e.pid, entrada={"texto": PEDIDO_REAL}) is not None      # com a fila rodando, não


# ================================================================ armazenamento
def test_r2_copia_dentro_do_r2_e_leva_o_cache(dados):
    from motor.provedores.armazenamento_r2 import ArmazenamentoR2

    class S3(S3Falso):
        def copy(self, origem, bucket, chave):
            self.obj[(bucket, chave)] = dict(self.obj[(origem["Bucket"], origem["Key"])])
    s3 = S3()
    arm = ArmazenamentoR2(config.carregar(), cliente=s3)
    arm.bucket = "b"
    s3.put_object("b", "entrada/p_a/x.mov", b"abc")
    p = arm.cache / "entrada/p_a/x.mov"
    p.parent.mkdir(parents=True)
    p.write_bytes(b"abc")
    for _ in range(2):                                                   # repetir é seguro
        arm.copiar("entrada/p_a/x.mov", "entrada/p_b/x.mov")
    assert not s3.subidas and s3.chaves("b") == ["entrada/p_a/x.mov", "entrada/p_b/x.mov"]
    assert os.path.samefile(p, arm.cache / "entrada/p_b/x.mov") and [q.name for q in (arm.cache / "entrada/p_b").iterdir()] == ["x.mov"]
    arm.apagar("entrada/p_a/x.mov")
    assert arm.existe("entrada/p_b/x.mov") and (arm.cache / "entrada/p_b/x.mov").read_bytes() == b"abc"


def test_copia_local_e_independente(dados):
    arm = armazenamento_de(config.carregar())
    arm.gravar_bytes("derivados/p_a/a001/x.bin", b"um")
    for _ in range(2):
        arm.copiar("derivados/p_a/a001/x.bin", "derivados/p_b/a001/x.bin")
    arm.gravar_bytes("derivados/p_a/a001/x.bin", b"dois")                 # regravar um não muda o outro
    assert pathlib.Path(arm.caminho_local("derivados/p_b/a001/x.bin")).read_bytes() == b"um"
    assert list(arm.listar("derivados/p_b/")) == ["derivados/p_b/a001/x.bin"]
