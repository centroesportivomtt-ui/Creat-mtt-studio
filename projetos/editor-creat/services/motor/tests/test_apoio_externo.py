"""22/12: apoio de fala de fora do projeto (motor/apoio_externo), de ponta a ponta com a rede falsa.

busca -> filtro de licença -> escolha pela prévia -> ficha -> fonte e plano no EDL válido -> arquivo preparado -> quadro no filme.
Nenhum teste faz rede, carrega modelo ou gasta."""
from __future__ import annotations

import base64
import copy
import io
import json
import pathlib
import stat
import subprocess
import types
import urllib.error
import urllib.parse

import cv2
import numpy as np
import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

from motor.apoio_externo import chaves, consultas, fonte, geracao, licencas, preparo, provedores, regras, servico
from motor.apoio_externo.rede import Rede, Recuo
from motor.etapas import broll_frase as BF
from motor.etapas import catalogo, resolvedor
from motor.etapas import conserto_local as CL
from motor.etapas import direcao as D
from motor.etapas.armazem_b import Armazem
from motor.etapas.montagem.comum import Fontes, meta
from motor.etapas.qa import cobertura_sintonia as CS
from motor.memoria.loja import Loja

CHAVE = "chave-falsa-de-teste-0123456789"
VERMELHO, VERDE, AZUL = (0, 0, 230), (0, 230, 0), (230, 0, 0)


@pytest.fixture(autouse=True)
def _isolado(monkeypatch):
    monkeypatch.setattr(Rede, "_descanso", {})
    monkeypatch.setattr(geracao, "_FORA", set())
    for n in ("PEXELS_API_KEY", "EDITOR_VERTEX_KEY", "EDITOR_APOIO_IA_MODELO", "EDITOR_APOIO_EXTERNO", "EDITOR_APOIO_NOTA"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("PIXABAY_API_KEY", CHAVE)
    monkeypatch.setenv("EDITOR_NICE", "0")
    monkeypatch.setenv("EDITOR_APOIO_EXTERNO", "1")


def _jpg(cor, w=360, h=640) -> bytes:
    return cv2.imencode(".jpg", np.full((h, w, 3), cor, np.uint8))[1].tobytes()


def _foto(cor, w=853, h=1280) -> bytes:
    """Foto com um quadrado branco no meio: dá para medir a cor e o movimento da câmera."""
    img = np.full((h, w, 3), cor, np.uint8)
    img[h // 2 - 150:h // 2 + 150, w // 2 - 150:w // 2 + 150] = 255
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()


class Internet:
    """`rotas` = [(trecho da URL, corpo | exceção | função)]. Guarda tudo o que foi pedido."""

    def __init__(self, *rotas):
        self.rotas, self.pedidos = list(rotas), []

    def __call__(self, rq, timeout=None):
        url = rq.full_url
        self.pedidos.append(url)
        for trecho, corpo in self.rotas:
            if trecho in url:
                corpo = corpo(url) if callable(corpo) else corpo
                if isinstance(corpo, Exception):
                    raise corpo
                return io.BytesIO(corpo if isinstance(corpo, bytes) else json.dumps(corpo).encode())
        raise urllib.error.HTTPError(url, 404, "nada", {}, None)

    def baixou(self, trecho):
        return [u for u in self.pedidos if trecho in u]


def _http(cod, **cab):
    return urllib.error.HTTPError("https://x", cod, "erro", cab, None)


class Olho:
    """SigLIP de mentira: cor média da prévia contra a cor que a frase nomeia (vermelho = churrasco, verde = casal)."""
    escala, vies, nome = 10.0, -5.0, "falso"
    CORES = (("churrasco", [1, 0, 0]), ("barbecue", [1, 0, 0]), ("casal", [0, 1, 0]), ("couple", [0, 1, 0]))

    def imagens(self, arqs):
        v = np.asarray([cv2.imread(a).reshape(-1, 3).mean(0)[::-1] for a in arqs], np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    def textos(self, frases):
        return np.asarray([next((c for p, c in self.CORES if p in f), [0, 0, 0]) for f in frases], np.float32)


def _hit(i, tags="barbecue", w=2000, h=3000, **k):
    return {"id": i, "pageURL": f"https://pixabay.com/photos/{i}/", "tags": tags, "user": "Ana", "imageWidth": w, "imageHeight": h,
            "webformatURL": f"https://pixabay.com/get/p{i}.jpg", "largeImageURL": f"https://pixabay.com/get/g{i}.jpg", **k}


def _pixabay(*hits, videos=()):
    return [("pixabay.com/api/videos/", {"hits": list(videos)}), ("pixabay.com/api/?", {"hits": list(hits)})]


@pytest.fixture()
def casa(tmp_path):
    cfg = types.SimpleNamespace(dados=tmp_path / "dados", nice=0, threads=2)
    cfg.dados.mkdir()
    return cfg, Armazem(dados=cfg.dados)


def _servico(casa, net, **k):
    cfg, arm = casa
    return servico.Apoio(cfg, arm, "p_t", rede=Rede(net), vetorizador=k.pop("olho", Olho()), **k)


# ================================================================ 1. bancos e licença
def test_so_licenca_da_lista_branca_chega_a_escolha(casa):
    """Commons com CC BY, com restrição de marca e com CC0; Openverse com BY-SA, com site desconhecido e com domínio público."""
    def pag(i, lic, nome, **extra):
        return {"pageid": i, "index": i, "title": f"File:{i}.jpg", "imageinfo": [{
            "url": f"https://upload.wikimedia.org/{i}.jpg", "thumburl": f"https://upload.wikimedia.org/t{i}.jpg", "width": 3000, "height": 4500,
            "size": 1 << 20, "mime": "image/jpeg", "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{i}.jpg",
            "extmetadata": {"License": {"value": lic}, "LicenseShortName": {"value": nome}, "Artist": {"value": "<a href='x'>Zé</a>"}, **extra}}]}
    net = Internet(("commons.wikimedia.org/w/api.php", {"query": {"pages": [
        pag(1, "cc-by-4.0", "CC BY 4.0"), pag(2, "cc0", "CC0", Restrictions={"value": "trademarked"}), pag(3, "cc0", "CC0"), pag(4, "pd", "Public domain")]}}),
        ("api.openverse.org/v1/images/", {"results": [
            {"id": "a", "license": "by-sa", "url": "https://live.staticflickr.com/a.jpg", "width": 2000, "height": 3000},
            {"id": "b", "license": "cc0", "url": "https://qualquer.example/b.jpg", "width": 2000, "height": 3000},
            {"id": "c", "license": "pdm", "url": "https://live.staticflickr.com/c.jpg", "width": 2000, "height": 3000}]}))
    cfg, _ = casa
    r = provedores.Commons(cfg, Rede(net)).buscar("barbecue", tipo="imagem")
    assert [(a["id"], a["licenca"]) for a in r] == [("3", "cc0"), ("4", "pdm")] and r[0]["autor"] == "Zé"
    assert [(a["id"], a["licenca"]) for a in provedores.Openverse(cfg, Rede(net)).buscar("barbecue", tipo="imagem")] == [("c", "pdm")]
    assert not licencas.permitida({"provedor": "openverse", "licenca": "pixabay"})       # um banco não usa a licença do outro
    assert set(r[0]) >= {"provedor", "id", "tipo", "url_previa", "url_arquivo", "w", "h", "dur", "licenca", "autor", "pagina"}


def test_pexels_e_pixabay_leem_video_e_imagem(casa, monkeypatch):
    monkeypatch.setenv("PEXELS_API_KEY", CHAVE)
    cfg, _ = casa
    vid = {"id": 9, "pageURL": "https://pixabay.com/videos/9/", "tags": "barbecue", "duration": 14, "user": "Bia", "videos": {
        "large": {"url": "", "width": 0, "height": 0, "size": 0},
        "medium": {"url": "https://cdn.pixabay.com/m.mp4", "width": 1080, "height": 1920, "size": 9 << 20, "thumbnail": "https://cdn.pixabay.com/m.jpg"},
        "small": {"url": "https://cdn.pixabay.com/s.mp4", "width": 720, "height": 1280, "size": 4 << 20, "thumbnail": "https://cdn.pixabay.com/s.jpg"}}}
    net = Internet(*_pixabay(_hit(1), videos=[vid]), ("api.pexels.com/v1/videos/search", {"videos": [{
        "id": 5, "url": "https://www.pexels.com/video/family-barbecue-5/", "image": "https://images.pexels.com/5.jpg", "duration": 8, "user": {"name": "Leo"},
        "video_files": [{"link": "https://videos.pexels.com/5.mp4", "width": 1080, "height": 1920, "file_type": "video/mp4"}]}]}))
    v = provedores.Pixabay(cfg, Rede(net)).buscar("barbecue", tipo="video")[0]
    assert (v["w"], v["h"], v["dur"], v["licenca"], v["url_previa"]) == (1080, 1920, 14.0, "pixabay", "https://cdn.pixabay.com/s.jpg")
    # vertical 720 amplia 1,5x: serve e é a menor; deitado em 1080p ampliaria 1,78x: não serve
    fmt = {"w": 1080, "h": 1920}
    assert preparo.variante(v, fmt, 150)["w"] == 720
    assert preparo.variante({"variantes": [{"url": "x", "w": 1920, "h": 1080, "mb": 5}]}, fmt, 150) is None
    p = provedores.Pexels(cfg, Rede(net)).buscar("barbecue", tipo="video")[0]
    assert p["autor"] == "Leo" and p["tags"] == "family barbecue 5" and "orientation=portrait" in net.pedidos[-1]


def test_429_recua_e_ninguem_insiste_e_o_erro_nao_mostra_a_chave(casa):
    net = Internet(("pixabay.com", _http(429, **{"X-RateLimit-Reset": "50"})))
    p = provedores.Pixabay(casa[0], Rede(net))
    with pytest.raises(Recuo) as e:
        p.buscar("barbecue", tipo="imagem")
    assert CHAVE not in str(e.value) and "429" in str(e.value)
    with pytest.raises(Recuo):
        provedores.Pixabay(casa[0], Rede(net)).buscar("couple", tipo="imagem")
    assert len(net.pedidos) == 1                                      # a segunda nem saiu para a rede
    # «ocupado» do Commons vem com HTTP 200 e também recua
    net2 = Internet(("commons.wikimedia.org", {"error": {"code": "cirrussearch-too-busy-error"}}))
    with pytest.raises(Recuo):
        provedores.Commons(casa[0], Rede(net2)).buscar("x y", tipo="imagem")
    assert Rede().descansando("commons.wikimedia.org")


def test_rede_so_fala_com_os_bancos_e_nao_passa_do_teto(tmp_path):
    from motor.apoio_externo.rede import ErroRede, host_ok
    for ruim in ("http://pixabay.com/x", "https://pixabay.com.evil.com/x", "https://169.254.169.254/", "file:///etc/passwd", "https://pixabay.com:8080/x"):
        assert not host_ok(ruim), ruim
        with pytest.raises(ErroRede):
            Rede(Internet(("", b"x"))).baixar(ruim, tmp_path / "a", teto_mb=1)
    with pytest.raises(ErroRede, match="maior"):
        Rede(Internet(("", b"x" * (3 << 20)))).baixar("https://cdn.pixabay.com/x", tmp_path / "a", teto_mb=1)
    assert not (tmp_path / "a").exists()


# ================================================================ 2. frase, consulta e proibições
def test_frase_vira_de_uma_a_tres_consultas_em_ingles():
    assert consultas.para("família no churrasco no quintal", "family backyard barbecue") == [
        ("family backyard barbecue", "en"), ("family barbecue backyard", "en")]
    assert consultas.para("casal cozinhando", None) == [("couple cooking", "en")]
    assert consultas.para("sapateado irlandês") == [("sapateado irlandês", "pt")]           # sem tradução: em português, nos bancos que aceitam
    assert consultas.da_fala("aquele churrasco no fundo de casa com a família")["busca_en"] == "barbecue family"
    assert consultas.da_fala("então é isso, pessoal") is None


def test_o_pedido_que_proibe_cena_de_fora_e_respeitado(casa):
    acougue = {"proibido": ["Preço que não esteja dito", "Cena fora do açougue"]}
    assert "Cena fora do açougue" in regras.fora_proibido(acougue)
    for t in ("Não use imagem de banco.", "Quero só com o material gravado", "nada de vídeos da internet"):
        assert regras.fora_proibido({"texto": t}), t
        assert regras.fora_proibido({}, recado=t), t                                         # o ajuste do dono vale igual
    for livre in ({"proibido": ["Texto fora da zona segura"]}, {"texto": "Reel do açougue, pode usar imagem de banco"}, {}, None):
        assert regras.fora_proibido(livre) is None, livre
    net = Internet(*_pixabay(_hit(1)))
    assert _servico(casa, net, pedido=acougue).achar([{"busca": "churrasco"}])[0][0] is None and net.pedidos == []
    assert regras.ia_proibida({"proibido": ["imagem gerada por IA"]}) and not regras.ia_proibida({"texto": "ele não ia falar nada"})


# ================================================================ 3. a escolha
def test_escolha_pela_previa_nota_minima_e_so_a_escolhida_pode_ser_baixada(casa):
    net = Internet(*_pixabay(_hit(1), _hit(2), _hit(3, w=4000, h=1500), _hit(4, tags="barbecue, vector, illustration"), _hit(5, tags="ai generated")),
                   ("p1.jpg", _jpg(AZUL)), ("p2.jpg", _jpg(VERMELHO)), ("p", _jpg(VERMELHO)))
    s = _servico(casa, net)
    (f, motivo), (nada, porque) = s.achar([{"busca": "churrasco no quintal", "busca_en": "backyard barbecue"}, {"busca": "casal", "busca_en": "couple"}])
    assert f["ref"] == "2" and motivo == "" and fonte.valida(f) and f["licenca"] == "pixabay" and f["nota"] >= 0.1
    assert nada is None and "nenhum banco" in porque                                        # nada parecido com casal: não entra
    assert not net.baixou("g2.jpg")                                                          # só prévia até aqui
    assert not net.baixou("p3.jpg") and not net.baixou("p4.jpg") and not net.baixou("p5.jpg")  # não cobre 9:16, desenho, IA
    n = len(net.pedidos)
    assert s.achar([{"busca": "churrasco no quintal", "busca_en": "backyard barbecue"}], usados={f["id"]})[0][0] is None    # nunca repete no filme
    assert not [u for u in net.pedidos[n:] if "pixabay.com/api" in u and "barbecue" in u]    # a busca vale 24 h


def test_previa_com_letreiro_ou_marca_dagua_nao_entra(casa):
    class ComTexto(Olho):
        def textos(self, frases):
            v = super().textos(frases)
            for i, f in enumerate(frases):
                if f in servico.SUJA:
                    v[i] = [0.05, 0, 0]
            return v
    net = Internet(*_pixabay(_hit(1)), ("p1.jpg", _jpg(VERMELHO)))
    assert _servico(casa, net, olho=ComTexto()).achar([{"busca": "churrasco"}])[0][0] is None


# ================================================================ 4. da direção ao EDL
def _filme(casa, net, item, *, buscar=None, fala=None, **k):
    """Direção sintética com um item de cobertura por frase, resolvida como no fluxo. -> (direção, edl, serviço, análise)"""
    s = _servico(casa, net, **k)
    an = analise(falas=fala)
    cat, _ = catalogo.montar([an], {}, "p_t")
    d = direcao()
    d["blocos"][1]["cobertura"] = [item]
    achar = buscar or (lambda fs: {})
    achar_ = lambda fs: achar(fs)                         # noqa: E731 - função nova: o atributo é dela
    achar_.fora = s
    edl, prob = D._resolver_uma(d, catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido={}, trilhas=TRILHAS, buscar_broll=achar_)
    assert prob == [], prob
    return d, edl, s, an


ITEM = {"busca": "churrasco no quintal", "busca_en": "backyard barbecue", "sobre": "F01.2", "na_palavra": "automação", "dur": 1.5}


def test_frase_sem_material_vira_fonte_e_plano_mudo_no_edl_valido(casa):
    net = Internet(*_pixabay(_hit(2)), ("p2.jpg", _jpg(VERMELHO)), ("g2.jpg", _foto(VERMELHO)))
    d, edl, s, _ = _filme(casa, net, dict(ITEM))
    c = d["blocos"][1]["cobertura"][0]
    assert c["m"] == "M900.1" and c["apoio"]["provedor"] == "pixabay" and validar.erros("direcao", d) == []
    fid = fonte.fonte_id(c["apoio"])
    f = edl["fontes"][fid]
    assert f["origem"] == "apoio" and f["chave"] == f"projetos/p_t/apoio/{c['apoio']['id']}.mp4"
    assert f["licenca"] == {"tipo": "pixabay", "nome": "Licença de Conteúdo Pixabay", "url": "https://pixabay.com/service/license-summary/",
                            "fonte": "pixabay", "id": "2", "pagina": "https://pixabay.com/photos/2/", "autor": "Ana"}
    p = next(p for p in edl["planos"] if p["fonte"] == fid)
    assert p["origem"] == "apoio" and p["som_direto_db"] is None and p["estab"] == "nao"
    # receita do filme aprovado: entra no COMEÇO da frase da palavra («a gente trabalha com automação...»), cobre a palavra, até 3 s
    v = next(v for v in edl["voz"] if v["fala"] == "F01.2")
    ancora = next(a for a in edl["origem"]["ancoras"] if a["na_palavra"] == "automação" and "apoio" in a["quem"])
    assert p["t0"] <= v["t0"] + 0.35 and p["t0"] < ancora["t"] < p["t1"] and 0.7 <= p["t1"] - p["t0"] <= 3.0
    assert abs(p["enquadre"][-1][1] - p["enquadre"][0][1]) == pytest.approx(0.08) and p["etiqueta"] == {"pt": "churrasco no quintal", "en": "backyard barbecue"}
    assert validar.erros("edl", edl) == [] and CHAVE not in json.dumps([d, edl])
    assert not net.baixou("g2.jpg")                                                          # diretor rival não baixa arquivo
    assert BF.materializar_apoio(s, d, edl) == [] and len(net.baixou("g2.jpg")) == 1
    arq = casa[1].caminho(f["chave"])
    m = meta(arq)
    assert (m.w, m.h, m.tem_audio) == (c["apoio"]["w"], c["apoio"]["h"], True) and m.dur == pytest.approx(12.0, abs=0.2)
    reg = casa[1].ler_json(f["chave"][:-4] + ".json")
    assert reg["uso_comercial"] and reg["autor"] == "Ana" and reg["fonte"] == "pixabay" and reg["data"] and reg["url_arquivo"].endswith("g2.jpg")
    rel = edl["origem"]["apoio_externo"][0]
    assert (rel["plano"], rel["fonte"], rel["banco"], rel["autor"], rel["pagina"]) == (p["id"], fid, "pixabay", "Ana", "https://pixabay.com/photos/2/")
    assert validar.erros("edl", edl) == []
    # a direção guardada re-resolve igual, sem rede e sem buscar de novo
    n = len(net.pedidos)
    an = analise()
    cat, _ = catalogo.montar([an], {}, "p_t")
    edl2, _ = D._resolver_uma(copy.deepcopy(d), catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido={}, trilhas=TRILHAS)
    assert edl2["planos"] == edl["planos"] and edl2["fontes"] == edl["fontes"] and len(net.pedidos) == n


def test_o_material_do_projeto_continua_vencendo(casa):
    net = Internet(*_pixabay(_hit(2)), ("p2.jpg", _jpg(VERMELHO)))
    d, edl, _, _ = _filme(casa, net, dict(ITEM), buscar=lambda fs: {f: [{"origem": "projeto", "clipe": "a001", "t0": 14.0, "t1": 20.0, "tq": 16.0, "nota": 0.4}] for f in fs})
    c = d["blocos"][1]["cobertura"][0]
    assert c["m"] == "M01.1" and "apoio" not in c and net.pedidos == []
    assert all("origem" not in f for f in edl["fontes"].values())


def test_so_material_nao_sai_para_a_rede(casa):
    net = Internet()
    d, edl, _, _ = _filme(casa, net, {**ITEM, "origem_ok": "material"})
    assert d["blocos"][1]["cobertura"] == [] and net.pedidos == [] and any("só aceita imagem do material" in a for a in edl["origem"]["avisos"])


def test_rede_fora_vira_aviso_e_o_filme_segue(casa):
    net = Internet(("", TimeoutError(f"https://pixabay.com/api/?key={CHAVE}")))
    d, edl, _, _ = _filme(casa, net, dict(ITEM))
    assert d["blocos"][1]["cobertura"] == [] and validar.erros("edl", edl) == []
    aviso = next(a for a in edl["origem"]["avisos"] if "churrasco no quintal" in a)
    assert "não respondeu" in aviso and CHAVE not in aviso


def test_arquivo_que_nao_baixa_devolve_o_rosto_e_nao_deixa_resto(casa):
    net = Internet(*_pixabay(_hit(2)), ("p2.jpg", _jpg(VERMELHO)), ("g2.jpg", b"isto nao e uma imagem"))
    d, edl, s, _ = _filme(casa, net, dict(ITEM))
    fid = next(k for k, f in edl["fontes"].items() if f.get("origem") == "apoio")
    avisos = BF.materializar_apoio(s, d, edl)
    assert len(avisos) == 1 and "não entrou" in avisos[0] and avisos[0] in edl["origem"]["avisos"]
    assert fid not in edl["fontes"] and all(p["fonte"] != fid and p.get("origem") != "apoio" for p in edl["planos"])
    assert d["blocos"][1]["cobertura"] == [] and validar.erros("edl", edl) == [] and "apoio_externo" not in edl["origem"]
    pl = edl["planos"]
    assert pl[0]["t0"] == 0 and pl[-1]["t1"] == edl["duracao"] and all(abs(a["t1"] - b["t0"]) < 1e-3 for a, b in zip(pl, pl[1:]))
    assert not list((casa[0].dados / "cache/apoio/arquivos").glob("*"))


def test_ficha_inventada_ou_de_outro_projeto_nao_passa(casa):
    """O diretor copiou a ficha pela metade, ou a de outro projeto: sai, e a frase é procurada de novo."""
    net = Internet(*_pixabay(_hit(2)), ("p2.jpg", _jpg(VERMELHO)))
    falsa = {"id": "0123456789", "chave": "projetos/p_outro/apoio/0123456789.mp4", "provedor": "pixabay", "licenca": "pixabay", "tipo": "imagem",
             "w": 1080, "h": 1920, "dur": 12.0}
    for item in ({**ITEM, "m": "M900.1", "apoio": falsa}, {**ITEM, "m": "M900.1"}, {**ITEM, "m": "M900.1", "apoio": {"id": "x", "chave": "/etc/passwd"}}):
        d, edl, _, _ = _filme(casa, net, dict(item))
        assert d["blocos"][1]["cobertura"][0]["apoio"]["ref"] == "2" and "p_outro" not in json.dumps(edl)


def test_edl_sem_apoio_sai_sem_nenhum_campo_novo(casa):
    an = analise()
    cat, _ = catalogo.montar([an], {}, "p_t")
    edl = resolvedor.resolver(direcao(), cat, [an], Loja().modelo("evento-reel"), TRILHAS, vocabulario=Loja().vocabulario())
    assert all("origem" not in p and "reserva" not in p for p in edl["planos"]) and all(set(f) <= {"chave", "audio", "offset", "rotacao", "fps", "gravado_em"} for f in edl["fontes"].values())
    antes = copy.deepcopy(edl)
    assert BF.materializar_apoio(None, direcao(), edl) == [] and edl == antes


def _palavras(rv, texto, passo=0.3, t0=1.0):
    rv._palavras_filme = lambda L: [[t0 + i * passo, t0 + i * passo + 0.25, w, "B1"] for i, w in enumerate(texto.split())]


def _res():
    an = analise()
    cat, _ = catalogo.montar([an], {}, "p_t")
    return resolvedor.Resolvedor(direcao(), cat, {an["arquivo"]["id"]: an}, Loja().modelo("evento-reel"), TRILHAS)


def test_a_imagem_entra_no_comeco_da_frase_e_o_rosto_volta_no_preco():
    rv = _res()
    _palavras(rv, "Chegou dezembro. A picanha na brasa sai por trinta e quatro reais o quilo")
    f = lambda alvo: rv._faixa_do_apoio("apoio", alvo, alvo, alvo + 2.0, 1.0, 9.0, None)  # noqa: E731
    a, z = rv._faixa_do_apoio("apoio", 2.5, 2.5, 4.5, 0.5, 9.0, None)                                   # «brasa»: a frase começa em «A»
    assert a == pytest.approx(1.6 - 0.05) and z <= 1.0 + 7 * 0.3 and z - a >= 0.7      # acaba antes de «por trinta e quatro reais»
    a, z = f(1.0 + 9 * 0.3)                                   # a própria palavra é o preço: não entra, e avisa
    assert a == z and "perto do preço" in rv.avisos[-1]
    _palavras(rv, " ".join(["palavra"] * 20))                 # frase comprida: até 3 s e a palavra continua coberta
    a, z = f(1.0 + 15 * 0.3)
    assert z - a <= 3.0 + 1e-6 and a < 5.5 and z >= 5.75


def test_duas_imagens_na_mesma_frase_uma_depois_da_outra():
    rv = _res()
    _palavras(rv, "traz a carne na brasa e uma cerveja gelada pra todo mundo")
    itens = [({"m": m, "apoio": {"id": "x"}, "na_palavra": w, "sobre": "F"}, {"id": "B1"}, None) for m, w in (("M901.1", "cerveja"), ("M900.1", "carne"))]
    rv.voc = []
    b, a = rv._cob_na_palavra(itens, [(1.0, 2.5), (2.5, 4.0)], 1.0, 4.7, None)
    assert a[0] == 1.0 and a[1] == b[0] == pytest.approx(1.0 + 7 * 0.3 - 0.1) and b[1] - b[0] >= 0.7


def test_video_antes_de_foto_e_o_que_o_cliente_vende_nunca_vem_de_banco(casa):
    vid = {"id": 9, "pageURL": "https://pixabay.com/videos/9/", "tags": "barbecue", "duration": 14, "user": "Bia", "videos": {
        "medium": {"url": "https://cdn.pixabay.com/v9.mp4", "width": 1080, "height": 1920, "size": 9 << 20, "thumbnail": "https://cdn.pixabay.com/v9.jpg"}}}
    net = Internet(*_pixabay(_hit(1), videos=[vid]), ("p1.jpg", _jpg(VERMELHO)), ("v9.jpg", _jpg((60, 60, 230))))
    s = _servico(casa, net)
    f = s.achar([{"busca": "churrasco"}])[0][0]
    assert (f["tipo"], f["ref"]) == ("video", "9")                                              # a foto tem nota maior; o vídeo vem antes
    n = len(net.pedidos)
    r = s.achar([{"busca": "peru temperado", "produtos": ["Peru Sadia peru"]}, {"busca": "logo da marca"}])
    assert [x[0] for x in r] == [None, None] and "produto do cliente" in r[0][1] and len(net.pedidos) == n


def test_o_arquivo_solto_do_banco_nao_sai_do_editor(casa, dados):
    """Nem no pacote editável, nem na rota de arquivos: só dentro do filme."""
    from fastapi.testclient import TestClient

    from motor import exportar_editavel as X
    from motor.api import app, editavel
    net = Internet(*_pixabay(_hit(2)), ("p2.jpg", _jpg(VERMELHO)))
    _, edl, _, _ = _filme(casa, net, dict(ITEM))
    m = next(m for m in X.midias(edl) if "de_banco" in m)

    class Con:
        def execute(self, *_a):
            return []

    class Arm:
        def existe(self, _c):
            return True

        def tamanho(self, _c):
            return 1
    d = next(x for x in editavel.resolver_midias(Con(), Arm(), "p_t", "v1", X.midias(edl), set()) if x["nome"] == m["nome"])
    assert d["incluido"] is False and d["url"] is None and d["_chave"] is None and "https://pixabay.com/photos/2/" in d["motivo"]
    with TestClient(app.criar()) as c:
        assert c.get(f"/v1/arquivos/{m['chave']}").status_code == 403


# ================================================================ 5. o quadro de verdade (ffmpeg)
def _quadro(video, t):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t}", "-i", str(video), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True, check=True)
    m = meta(video)
    return np.frombuffer(r.stdout, np.uint8).reshape(m.h, m.w, 3)


def test_ponta_a_ponta_a_imagem_de_apoio_aparece_no_plano_e_se_mexe(casa, tmp_path):
    from motor.etapas.montagem import planos as PL
    net = Internet(*_pixabay(_hit(2)), ("p2.jpg", _jpg(VERMELHO)), ("g2.jpg", _foto(VERMELHO)))
    d, edl, s, an = _filme(casa, net, dict(ITEM))
    assert BF.materializar_apoio(s, d, edl) == []
    cfg, arm = casa
    fala = arm.caminho(an["arquivo"]["chave"])
    fala.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x1020C0:s=540x960:r=30:d=30", "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono",
                    "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-f", "mov", str(fala)], check=True)
    k = next(i for i, p in enumerate(edl["planos"]) if p.get("origem") == "apoio")
    p = edl["planos"][k]
    assert all(q["t1"] - q["t0"] >= 0.2 for q in edl["planos"])                                # nenhuma lasca de rosto antes ou depois
    ids = {edl["planos"][k - 1]["id"], p["id"]}
    res = PL.renderizar(edl, Fontes(edl, None, cfg.dados), tmp_path / "cache", workers=1, nice=0, ids=ids)
    clipe = res[p["id"]]["arquivo"]
    dur = p["t1"] - p["t0"]
    q0, q1 = _quadro(clipe, 0.0), _quadro(clipe, dur - 0.07)
    assert q0.shape == (1920, 1080, 3)
    b, g, r = q0[100:300, 100:300].reshape(-1, 3).mean(0)
    assert r > 120 and r > 2 * g and r > 2 * b                                              # a foto (vermelha) está na tela
    b, g, r = _quadro(res[edl["planos"][k - 1]["id"]]["arquivo"], 0.0)[100:300, 100:300].reshape(-1, 3).mean(0)
    assert b > r                                                                             # antes dela, quem fala (azul)
    larg = [int((q[960].min(axis=1) > 150).sum()) for q in (q0, q1)]
    assert abs(larg[1] - larg[0]) > 0.05 * larg[0], larg                                    # o quadrado do meio cresce ou encolhe: câmera viva
    assert meta(clipe).nb == pytest.approx(dur * 30, abs=1)


def test_video_de_banco_vira_clipe_mudo_a_30_qps(casa, tmp_path):
    src = tmp_path / "b.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=720x1280:r=25:d=5", "-f", "lavfi", "-i", "sine=d=5",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src)], check=True)
    assert preparo.dims(2160, 3840, {"w": 1080, "h": 1920}) == (1404, 2496)                  # 4K desce até sobrar 1,3x
    w, h = preparo.dims(720, 1280, {"w": 1080, "h": 1920})
    assert (w, h) == (720, 1280)                                                             # nunca aumenta a origem
    preparo.clipe(src, tmp_path / "c.mp4", tipo="video", w=w, h=h, dur=4.0, cfg=casa[0])
    m = meta(tmp_path / "c.mp4")
    assert (m.w, m.h, m.fps) == (w, h, 30.0) and m.dur == pytest.approx(4.0, abs=0.1)
    from motor.etapas.montagem.comum import ler_audio
    assert float(np.abs(ler_audio(tmp_path / "c.mp4", sr=16000)).max()) < 1e-4               # o som do banco nunca entra
    with pytest.raises(RuntimeError):
        preparo.clipe(src, tmp_path / "d.mp4", tipo="video", w=w, h=h, dur=8.0, cfg=casa[0])  # mais curto que o prometido
    assert not (tmp_path / "d.mp4").exists() and not list(tmp_path.glob("*.tmp.mp4"))


# ================================================================ 6. conferências
def _edl_conf(**plano):
    return {"formato": {"w": 1080, "h": 1920, "fps": 30}, "origem": {}, "duracao": 6.0,
            "fontes": {"C01": {"chave": "a.mov"}, "Aabc": {"chave": "x.mp4", "origem": "apoio"}},
            "voz": [{"id": "V1", "fonte": "C01", "s0": 0.0, "s1": 6.0, "t0": 0.0, "t1": 6.0, "vel": 1.0, "texto": "churrasco com a família"}],
            "legendas": {"palavras": []},
            "planos": [{"id": "P0", "fonte": "C01", "s0": 0.0, "t0": 0.0, "t1": 2.0, "vel": 1.0},
                       {"id": "P1", "fonte": "Aabc", "s0": 0.0, "t0": 2.0, "t1": 4.0, "vel": 1.0, "origem": "apoio", **plano},
                       {"id": "P2", "fonte": "C01", "s0": 4.0, "t0": 4.0, "t1": 6.0, "vel": 1.0}]}


def test_apoio_de_banco_com_rosto_nao_reprova_mas_sobre_preco_avisa():
    class C:
        W, H = 1080, 1920
        fontes = None

        def __init__(self, edl):
            self.edl = edl

        def quadro(self, _t):
            return np.zeros((1920, 1080, 3), np.uint8)

        def salvar_quadro(self, *_a):
            return "q.jpg"

    class SempreRosto:
        nome = "falso"

        def detectar(self, _i):
            return [[0.2, 0.2, 0.5, 0.4, 0.9]]
    edl = _edl_conf()
    r = CS.checar(C(edl), detector=SempreRosto())
    assert r["ok"] and "imagem de banco" in r["detalhe"] and CS.checar_antes_do_render(C(edl))["ok"]
    sem_marca = _edl_conf()
    sem_marca["planos"][1].pop("origem")
    assert not CS.checar(C(sem_marca), detector=SempreRosto())["ok"]                        # a régua do material continua igual
    # sobre preço: avisa e não segura; vale a palavra DEBAIXO do plano
    edl["legendas"]["palavras"] = [[0.5, 1.0, "oferta", 0], [2.5, 3.0, "R$ 34,99", 1]]
    r = CS.checar(C(edl), detector=SempreRosto())
    assert r["ok"] and "R$ 34,99" in r["valor"]["apoio_sobre_oferta"][0] and "AVISO" in r["detalhe"]
    edl["legendas"]["palavras"] = [[0.5, 1.0, "oferta", 0], [2.5, 3.0, "família", 1]]
    assert CS.apoio_sobre_oferta(edl) == []
    assert [x.get("apoio") for x in CS.coberturas_do_edl(edl)] == [True]                    # o olho de IA continua vendo, sabendo o que é


# ================================================================ 7. conserto: duas saídas antes de o rosto voltar
class _Ouv:
    fontes = None


def _reprovado(rosto, w=2160, h=3840, reserva=None):
    """Super Kal do açougue: o take do produto mostra o açougueiro falando outra frase."""
    edl = _edl_conf()
    edl["fontes"] = {"C01": {"chave": "a.mov"}, "C02": {"chave": "b.mov"}}
    edl["planos"][1] = {"id": "P1", "bloco": "B1", "fonte": "C02", "s0": 10.0, "t0": 2.0, "t1": 4.0, "vel": 1.0, "seguir": "rosto", "estab": "nao", "cor": "neutro",
                        "enquadre": [[0, 1.0, 0.5, 0.45], [1, 1.02, 0.5, 0.45]], **({"reserva": reserva} if reserva else {})}
    return edl, {"midia": {"w": w, "h": h}, "sinais": {"rostos": [{"t": t, "caixas": [rosto]} for t in (10.0, 11.0, 12.0)]},
                 "derivados": {"quadros_chave": [{"t": t} for t in (10.0, 11.0, 12.0)]}}


def _consertar(monkeypatch, edl, an, apoio=None, olhar=None):
    monkeypatch.setattr(CL, "apoio_sem_fala", lambda *a: ([], "nenhum trecho sem fala"))
    monkeypatch.setattr(CS, "analise_da_fonte", lambda *a, **k: an)
    return CL.consertar_sintonia(edl, ["P1"], _Ouv(), apoio=apoio, olhar=olhar)


def test_conserto_fecha_no_produto_com_a_boca_fora_do_quadro(monkeypatch):
    """O juiz só vê as mãos no canto de baixo à esquerda: é essa a janela que fica."""
    canto = lambda p, js: [0.035 if cx < 0.4 and cy > 0.6 else -0.04 for _, cx, cy in js]  # noqa: E731
    edl, an = _reprovado([0.35, 0.12, 0.3, 0.2])
    antes = CS.rosto_pela_analise(edl["planos"][1], [2.5, 3.0, 3.5], an, 1080, 1920)
    notas, sem, _ = _consertar(monkeypatch, edl, an, olhar=canto)
    p = edl["planos"][1]
    assert sem == [] and "fechado no produto" in notas[0] and p["fonte"] == "C02" and p["seguir"] == "nao"
    z, cx, cy = p["enquadre"][0][1:]
    assert cy - 0.5 / z >= 0.32 and cx < 0.4 and z * 1080 / 2160 <= CL.REENQUADRE_AMPLIA_MAX    # a borda de cima fica abaixo do queixo
    depois = CS.rosto_pela_analise(p, [2.5, 3.0, 3.5], an, 1080, 1920)
    assert antes["fracao"] == 1.0 and depois["fracao"] == 0.0                                  # a régua da própria conferência
    # voltou a reprovar: não fecha de novo; sem apoio de fora, o rosto volta (como antes)
    notas, sem, _ = _consertar(monkeypatch, edl, an, olhar=canto)
    assert sem == [] and "volta para quem fala" in notas[0]


def test_tronco_sem_cabeca_nao_entra_no_lugar_do_rosto(monkeypatch):
    """Medido em quadros reais: fechar abaixo do queixo às cegas dá jaleco e barriga. Sem produto na janela, ou sem juiz, não mexe."""
    for olhar in (None, lambda p, js: [-0.05] * len(js)):
        edl, an = _reprovado([0.35, 0.12, 0.3, 0.2])
        assert "volta para quem fala" in _consertar(monkeypatch, edl, an, olhar=olhar)[0][0]


def test_janelas_sem_rosto_nunca_tocam_no_rosto_nem_saem_da_fonte():
    for w, h, rosto in ((2160, 3840, [0.3, 0.1, 0.4, 0.25]), (3840, 2160, [0.4, 0.2, 0.15, 0.4]), (3840, 2160, [0.05, 0.1, 0.2, 0.3])):
        base = 1080 / (w if w < h else h * 9 / 16)
        js = CL.janelas_sem_rosto([rosto], w, h, 1080, 1920, 1.6 / base)
        assert js
        for z, cx, cy in js:
            vw, vh = (1 / z, 1 / z) if w < h else (h * 9 / 16 / w / z, 1 / z)
            assert -1e-2 <= cx - vw / 2 and cx + vw / 2 <= 1.01 and -1e-2 <= cy - vh / 2 and cy + vh / 2 <= 1.01 and z * base <= 1.6 + 1e-6
            fora = cx + vw / 2 <= rosto[0] or cx - vw / 2 >= rosto[0] + rosto[2] or cy - vh / 2 >= rosto[1] + rosto[3] or cy + vh / 2 <= rosto[1]
            assert fora, (z, cx, cy)
    assert CL.janelas_sem_rosto([[0.3, 0.35, 0.4, 0.3]], 1080, 1920, 1080, 1920, 1.6) == []      # Full HD com o rosto no meio: não cabe


def test_conserto_sem_pixel_para_fechar_busca_apoio_de_fora(casa, monkeypatch):
    net = Internet(*_pixabay(_hit(2)), ("p2.jpg", _jpg(VERMELHO)), ("g2.jpg", _foto(VERMELHO)))
    edl, an = _reprovado([0.3, 0.35, 0.4, 0.3], w=1080, h=1920)                                 # rosto no meio de fonte Full HD
    seco, _ = _reprovado([0.3, 0.35, 0.4, 0.3], w=1080, h=1920)
    notas, sem, _ = _consertar(monkeypatch, edl, an, _servico(casa, net))
    p = edl["planos"][1]
    assert sem == [] and "virou imagem de apoio" in notas[0] and p["origem"] == "apoio" and p["som_direto_db"] is None and (p["t0"], p["t1"]) == (2.0, 4.0)
    f = edl["fontes"][p["fonte"]]
    assert f["licenca"]["tipo"] == "pixabay" and casa[1].existe(f["chave"]) and edl["origem"]["apoio_externo"][0]["plano"] == "P1"
    # o pré-voo a seco (sem o serviço) não baixa nada: a saída é a de sempre
    n = len(net.pedidos)
    assert "volta para quem fala" in _consertar(monkeypatch, seco, an)[0][0] and len(net.pedidos) == n


def test_conserto_de_plano_comprido_poe_ate_3_s_de_banco_e_o_rosto_volta(casa, monkeypatch):
    net = Internet(*_pixabay(_hit(2)), ("p2.jpg", _jpg(VERMELHO)), ("g2.jpg", _foto(VERMELHO)))
    edl, an = _reprovado([0.3, 0.35, 0.4, 0.3], w=1080, h=1920)
    edl["planos"] = [{**edl["planos"][1], "t0": 0.0, "t1": 6.0}, ]
    _consertar(monkeypatch, edl, an, _servico(casa, net))
    pl = edl["planos"]
    assert [(p["fonte"][0], p["t0"], p["t1"]) for p in pl] == [("A", 0.0, 3.0), ("C", 3.0, 6.0)] and pl[1]["fonte"] == "C01" and pl[1]["s0"] == 3.0
    assert "etiqueta" in pl[0] and not {"origem", "etiqueta"} & set(pl[1])


def test_conserto_usa_a_reserva_do_diretor_e_nunca_cobre_preco(casa, monkeypatch):
    net = Internet(*_pixabay(_hit(7)), ("p7.jpg", _jpg(VERDE)), ("g7.jpg", _foto(VERDE)))
    ros = [0.3, 0.35, 0.4, 0.3]
    edl, an = _reprovado(ros, 1080, 1920, reserva={"busca": "casal cozinhando", "busca_en": "couple cooking"})
    assert "casal cozinhando" in _consertar(monkeypatch, edl, an, _servico(casa, net))[0][0]
    edl, an = _reprovado(ros, 1080, 1920, reserva={"busca": "casal cozinhando", "busca_en": "couple cooking"})
    edl["voz"][0]["texto"] = "a picanha está por 34 reais o quilo"
    n = len(net.pedidos)
    assert "volta para quem fala" in _consertar(monkeypatch, edl, an, _servico(casa, net))[0][0] and len(net.pedidos) == n


# ================================================================ 8. imagem por IA: último recurso, com teto
def _ia(monkeypatch, status=None):
    monkeypatch.setenv("EDITOR_VERTEX_KEY", "vertex-falsa")
    pedidos = []

    def abrir(rq, timeout=None):
        pedidos.append((rq.full_url, json.loads(rq.data)))
        if status and status(rq.full_url):
            raise _http(status(rq.full_url))
        return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": "ok"}, {"inlineData": {"data": base64.b64encode(_foto(VERMELHO, 768, 1376)).decode()}}]}}]}).encode())
    return pedidos, lambda *a, **k: geracao.gerar(*a, abrir=abrir, **k)


def test_ia_so_quando_nenhum_banco_tem_e_o_gasto_entra_no_livro(casa, monkeypatch):
    pedidos, gerador = _ia(monkeypatch, lambda u: 404 if "nano-banana-3" in u else None)
    net = Internet(*_pixabay())
    d, edl, s, _ = _filme(casa, net, dict(ITEM), gerador=gerador)
    f = next(f for f in edl["fontes"].values() if f.get("origem") == "apoio")
    assert f["licenca"]["tipo"] == "gerada_ia" and pedidos == []                              # ninguém pagou por diretor rival
    assert BF.materializar_apoio(s, d, edl) == [] and validar.erros("edl", edl) == []
    assert ["nano-banana-3" in pedidos[0][0], "gemini-3.1-flash-image" in pedidos[1][0]] == [True, True]    # modelo que a chave não alcança: o seguinte
    assert pedidos[1][1]["generationConfig"]["imageConfig"]["aspectRatio"] == "9:16" and "No text" in pedidos[1][1]["contents"][0]["parts"][0]["text"]
    livro = [json.loads(x) for x in (casa[0].dados / "gastos.jsonl").read_text().splitlines()]
    assert [(x["o_que"], x["servico"], x["custo_usd"], x["projeto"]) for x in livro] == [("apoio_ia", "google", 0.067, "p_t")]
    assert casa[1].existe(f["chave"]) and geracao.gasto(casa[1], "p_t") == {"imagens": 1, "usd": 0.067}
    BF.materializar_apoio(s, d, edl)
    assert len(pedidos) == 2                                                                 # a versão seguinte do filme não paga de novo


def test_ia_respeita_o_teto_e_nunca_desenha_o_que_e_do_cliente(casa, monkeypatch):
    _, gerador = _ia(monkeypatch)
    s = _servico(casa, Internet(*_pixabay()), gerador=gerador, pedido={"cliente": "super-kal"})
    casa[1].gravar_json("projetos/p_t/apoio/ia.json", {"imagens": 4, "usd": 0.30})
    r = s.achar([{"busca": "churrasco um"}, {"busca": "churrasco dois"}, {"busca": "churrasco três"}])
    assert [f is not None for f, _ in r] == [True, False, False] and "US$ 0,40" in r[1][1]       # 0,30 + 0,05 cabe; mais uma passaria
    casa[1].gravar_json("projetos/p_t/apoio/ia.json", {"imagens": 6, "usd": 0.0})
    assert "teto de 6 imagens" in s.achar([{"busca": "churrasco"}])[0][1]
    casa[1].gravar_json("projetos/p_t/apoio/ia.json", {})
    for x in ({"busca": "embalagem do peru"}, {"busca": "fachada do super kal"}, {"busca": "peru assado", "fala": "o peru sai por 34 reais"},
              {"busca": "churrasco", "origem_ok": "banco"}):
        assert s.achar([x])[0][0] is None, x
    monkeypatch.setenv("EDITOR_APOIO_IA", "0")
    assert s.achar([{"busca": "churrasco"}])[0][0] is None


# ================================================================ 9. chaves e cache
def test_rota_das_chaves_so_grava_testa_na_hora_e_nunca_devolve(dados, monkeypatch, caplog):
    from fastapi.testclient import TestClient

    from motor import config
    from motor.api import app
    monkeypatch.delenv("PIXABAY_API_KEY")
    boa, ma = "9876543-boa-boa-boa-boa", "1234567-ma-ma-ma-ma-ma"
    net = Internet((f"key={ma}", _http(400)), (f"key={boa}", {"hits": [_hit(1)]}))
    from motor.apoio_externo import rede
    monkeypatch.setattr(rede._abridor, "open", net)
    with TestClient(app.criar()) as c:
        assert c.get("/v1/bancos/chaves").json()["bancos"]["pixabay"] == {"ligado": False, "origem": None}
        r = c.put("/v1/bancos/chaves", json={"pixabay": ma})
        assert r.json()["teste"]["pixabay"] == {"funciona": False, "motivo": "pixabay.com respondeu 400", "guardada": False}
        assert not r.json()["bancos"]["pixabay"]["ligado"]
        r2 = c.put("/v1/bancos/chaves", json={"pixabay": boa})
        assert r2.json()["teste"]["pixabay"]["funciona"] is True and r2.json()["bancos"]["pixabay"] == {"ligado": True, "origem": "arquivo"}
        ruins = [c.put("/v1/bancos/chaves", json=x) for x in ({"pixabay": "curta segredo"}, {"outro": boa}, [boa], {}, {"pixabay": 123456789012345678})]
        assert [x.status_code for x in ruins] == [422] * 5
        corpo = "".join(x.text for x in (r, r2, c.get("/v1/bancos/chaves"), *ruins)) + caplog.text
        assert boa not in corpo and ma not in corpo and "curta segredo" not in corpo and "123456789012345678" not in corpo
        cfg = config.carregar()
        arq = pathlib.Path(cfg.dados) / "segredos" / "bancos.json"
        assert stat.S_IMODE(arq.stat().st_mode) == 0o600 and chaves.chave(cfg, "pixabay") == boa
        monkeypatch.setenv("PIXABAY_API_KEY", CHAVE)
        assert chaves.chave(cfg, "pixabay") == CHAVE and chaves.estado(cfg)["pixabay"]["origem"] == "variavel"
        monkeypatch.delenv("PIXABAY_API_KEY")
        assert c.put("/v1/bancos/chaves", json={"pixabay": None}).json()["bancos"]["pixabay"]["ligado"] is False


def test_rota_das_chaves_pede_o_token_do_motor(dados, monkeypatch):
    from fastapi.testclient import TestClient

    from motor.api import app
    monkeypatch.setenv("MOTOR_TOKEN", "token-do-motor-de-teste")
    with TestClient(app.criar()) as c:
        assert c.get("/v1/bancos/chaves").status_code == 401 and c.put("/v1/bancos/chaves", json={"pixabay": CHAVE}).status_code == 401


def test_cache_tem_teto_e_o_que_entrou_no_filme_fica(casa):
    import os
    raiz = casa[0].dados / "cache" / "apoio" / "arquivos"
    raiz.mkdir(parents=True)
    for i in range(4):
        (raiz / f"{i}.mp4").write_bytes(b"x" * (1 << 20))
        os.utime(raiz / f"{i}.mp4", (1000 + i, 1000 + i))
    assert servico.limpar_cache(raiz.parent, teto_mb=2.5) == 2
    assert sorted(p.name for p in raiz.iterdir()) == ["2.mp4", "3.mp4"]                        # saem os menos usados


# ================================================================ 10. o que o diretor lê
def test_texto_do_apoio_cabe_no_teto_e_so_oferece_banco_quando_ha_banco(casa):
    from motor.cerebro import orcamento
    fora = D.acervo_para_prompt({}, apoio=True, hf=False, fora=True)
    dentro = D.acervo_para_prompt({}, apoio=True, hf=False)
    assert "busca_en" in fora and "35% a 50%" in fora and "banco" in fora and "banco" not in dentro and "nunca `busca` para o que não foi gravado" in dentro
    assert orcamento.estimar_tokens(D.APOIO_TXT) < 420
    cfg, arm = casa
    ctx = types.SimpleNamespace(cfg=cfg, projeto="p_t")
    assert BF.apoio_de_fora(arm, ctx, pedido={"proibido": ["Cena fora do açougue"]}, vetorizador=Olho()) is None
    assert BF.apoio_de_fora(arm, ctx, pedido={}, vetorizador=Olho()) is not None
    assert BF.apoio_de_fora(arm, ctx, pedido={}) is None                                     # sem o SigLIP ninguém confere a imagem: desligado
