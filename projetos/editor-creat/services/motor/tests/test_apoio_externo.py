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
import time
import types
import urllib.error
import urllib.parse

import cv2
import numpy as np
import pytest
import validar
from b_sintetico import TRILHAS, analise, direcao

from motor import disco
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
    for n in ("EDITOR_APOIO_IA", "EDITOR_APOIO_LIVRE_GB", "EDITOR_APOIO_FILME_MAX", "EDITOR_APOIO_FILME_MB", "EDITOR_APOIO_CACHE_MB", "EDITOR_APOIO_ABERTOS"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("EDITOR_PRATELEIRA", "0")                  # aqui são os bancos; a prateleira da casa tem os testes dela
    monkeypatch.setenv("PIXABAY_API_KEY", CHAVE)
    monkeypatch.setenv("EDITOR_NICE", "0")
    monkeypatch.setattr(disco, "livre", lambda _d: 50 << 30)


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


def test_servidor_que_pinga_nao_passa_do_teto_de_tempo(tmp_path):
    """Um servidor de verdade nesta máquina manda um byte a cada 0,1 s, para sempre; outro abre e cala. O teto vale para o total."""
    import socket
    import threading
    import urllib.request

    from motor.apoio_externo.rede import ErroRede
    op, fim = urllib.request.build_opener(urllib.request.ProxyHandler({})), threading.Event()
    for pinga in (True, False):
        srv = socket.create_server(("127.0.0.1", 0))

        def servir(srv=srv, pinga=pinga):
            c, _ = srv.accept()
            with c:
                c.recv(4096)
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 4000000\r\n\r\nx")
                try:
                    while not fim.wait(0.1):
                        if pinga:
                            c.sendall(b"x")
                except OSError:
                    pass
        t = threading.Thread(target=servir, daemon=True)
        t.start()
        r = Rede(lambda rq, timeout, porta=srv.getsockname()[1]: op.open(f"http://127.0.0.1:{porta}/", timeout=timeout))
        t0 = time.monotonic()
        with pytest.raises(ErroRede, match="demorou"):
            r.baixar("https://cdn.pixabay.com/x", tmp_path / "a", teto_mb=5, tempo_s=0.6)
        assert time.monotonic() - t0 < 2.0 and not (tmp_path / "a").exists()
        srv.close()
    fim.set()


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
    # 22/12 (mudou com a medida do filme aprovado; antes cobrava o COMEÇO da frase): a imagem entra NA palavra dela, 0,2 s antes. O começo
    # da frase («a gente trabalha com automação») está a mais de 1 s da palavra, longe demais para a imagem nascer lá
    ancora = next(a for a in edl["origem"]["ancoras"] if a["na_palavra"] == "automação" and "apoio" in a["quem"])
    assert p["t0"] == pytest.approx(ancora["t_palavra"] - 0.2, abs=0.02) and p["t1"] >= ancora["t_palavra"] + 0.3 / edl["vel_fala"] and 0.7 <= p["t1"] - p["t0"] <= 3.0
    assert abs(p["enquadre"][-1][1] - p["enquadre"][0][1]) == pytest.approx(0.16) and p["etiqueta"] == {"pt": "churrasco no quintal", "en": "backyard barbecue"}
    assert validar.erros("edl", edl) == [] and CHAVE not in json.dumps([d, edl])
    assert not net.baixou("g2.jpg")                                                          # diretor rival não baixa arquivo
    assert BF.materializar_apoio(s, d, edl) == [] and len(net.baixou("g2.jpg")) == 1
    arq = casa[1].caminho(f["chave"])
    m = meta(arq)
    assert (m.w, m.h, m.tem_audio) == (c["apoio"]["w"], c["apoio"]["h"], True) and m.dur == pytest.approx(6.0, abs=0.2)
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
    _palavras(rv, "Chegou dezembro. Bota na brasa sai por trinta e quatro reais o quilo")
    f = lambda alvo: rv._faixa_do_apoio("apoio", alvo, alvo, alvo + 2.0, 1.0, 9.0, None)  # noqa: E731
    a, z = rv._faixa_do_apoio("apoio", 2.2, 2.2, 4.2, 0.5, 9.0, None)                                   # «brasa»: a frase começa em «Bota», a 0,6 s
    assert a == pytest.approx(1.6 - 0.05) and z <= 1.0 + 6 * 0.3 and z - a >= 0.7      # acaba antes de «por trinta e quatro reais»
    a, z = f(1.0 + 7 * 0.3)                                   # a própria palavra é o preço: não entra, e avisa
    assert a == z and "perto do preço" in rv.avisos[-1]
    _palavras(rv, " ".join(["palavra"] * 20))                 # frase comprida: até 3 s e a palavra continua coberta
    a, z = f(1.0 + 15 * 0.3)
    assert z - a <= 3.0 + 1e-6 and a < 5.5 and z >= 5.75
    # 22/12 (mudou: a frase de antes era «A picanha na brasa»): com outra coisa concreta dita entre o começo da frase e a palavra, a
    # imagem da brasa não nasce em cima de «picanha»; entra na palavra dela, 0,2 s antes
    _palavras(rv, "Chegou dezembro. A picanha na brasa sai por trinta e quatro reais o quilo")
    a, z = rv._faixa_do_apoio("apoio", 2.5, 2.5, 4.5, 0.5, 9.0, None, coisa="brasa")
    assert a == pytest.approx(2.5 - 0.2) and z <= 1.0 + 7 * 0.3 and z >= 2.75


def _como_no_acougue(rv):
    """Os tempos do filme do açougue v14: «...procurando algumas | carnes selecionadas pra você fazer sua ceia aqui no mercado...»."""
    ws = [(1.13, 1.77, "procurando"), (1.77, 2.36, "algumas"), (2.82, 3.02, "carnes"), (3.06, 3.58, "selecionadas"), (3.58, 3.74, "pra"), (3.74, 3.94, "você"),
          (3.98, 4.16, "fazer"), (4.20, 4.36, "sua"), (4.44, 4.67, "ceia"), (4.79, 5.00, "aqui"), (5.00, 5.12, "no"), (5.14, 5.64, "mercado"), (5.92, 6.13, "você"),
          (6.13, 6.24, "vai"), (6.24, 6.62, "encontrar")]
    rv._palavras_filme = lambda L: [[a, z, w, "B1"] for a, z, w in ws]
    rv.voc = []
    return {"m": "M900.1", "apoio": {"id": "x", "busca": "ceia de Natal"}, "na_palavra": "fazer sua ceia", "sobre": "F", "dur": 1.8}


def test_a_imagem_entra_na_palavra_dela_e_nao_em_cima_de_outra_coisa():
    """22/12 (açougue v14): a imagem da ceia entrou em 2,77 s, em cima de «carnes selecionadas», e saiu em 4,57 s, antes de «ceia»
    acabar. A medida do filme aprovado: até 1 s antes da palavra, só no começo de uma frase curta dela, e nunca sai antes do fim."""
    rv = _res()
    cb = _como_no_acougue(rv)
    (a, z), = rv._cob_na_palavra([(cb, {"id": "B1"}, None)], [(2.8, 4.6)], 0.2, 7.8, None)
    assert a == pytest.approx(4.44 - 0.2) and a >= 3.58                       # nada da imagem em cima de «carnes selecionadas»
    assert z >= 4.67 + 0.25 - 1e-6 and 0.7 - 1e-6 <= z - a <= 3.0             # fica até «ceia» acabar, mais o respiro
    # frase curta que começa perto da palavra, sem outra coisa no meio: a imagem começa com a frase («bota uma batatinha do lado.»)
    rv._palavras_filme = lambda L: [[t, t + 0.2, w, "B1"] for t, w in ((1.0, "show"), (1.25, "de"), (1.5, "bola."), (2.4, "Bota"), (2.65, "uma"), (2.9, "batatinha"),
                                                                     (3.2, "do"), (3.4, "lado."), (4.2, "É"), (4.45, "massa"))]
    cb = {"m": "M901.1", "apoio": {"id": "y", "busca": "batata"}, "na_palavra": "batatinha", "sobre": "F"}
    (a, z), = rv._cob_na_palavra([(cb, {"id": "B1"}, None)], [(2.0, 4.0)], 0.2, 5.0, None)
    assert a == pytest.approx(2.4 - 0.05) and z == pytest.approx(3.6)         # do começo da frase ao fim dela («do lado.»), que está perto
    # a expressão ancorada é comprida («churrasquinho brasileiro», 0,93 s): a imagem só sai depois da ÚLTIMA palavra dela
    rv._palavras_filme = lambda L: [[a, z, w, "B1"] for a, z, w in ((0.3, 0.6, "iria"), (0.8, 1.02, "do"), (1.02, 1.27, "bom"), (1.27, 1.44, "e"), (1.44, 1.74, "velho"),
                                                                   (2.9, 3.36, "churrasquinho"), (3.36, 3.83, "brasileiro"), (3.83, 3.92, "que"), (3.92, 4.16, "nós"),
                                                                   (4.16, 4.52, "temos"), (4.6, 4.8, "aqui"), (4.8, 5.0, "na"), (5.0, 5.3, "loja"), (5.3, 5.6, "tudo"), (5.6, 5.9, "isso"))]
    cb = {"m": "M902.1", "apoio": {"id": "z", "busca": "churrasco"}, "na_palavra": "churrasquinho brasileiro", "sobre": "F", "dur": 1.0}
    (a, z), = rv._cob_na_palavra([(cb, {"id": "B1"}, None)], [(2.0, 3.0)], 0.2, 6.0, None)
    assert a == pytest.approx(2.9 - 0.2) and z == pytest.approx(3.83 + 0.25)


def test_imagem_e_texto_de_tela_dizem_a_mesma_coisa():
    """22/12 (açougue v14: o rótulo «CARNES SELECIONADAS» por cima da foto da ceia). Sem a régua, a imagem nasce por baixo do rótulo."""
    carnes = lambda de, ate: [(de, ate, "CARNES SELECIONADAS", regras.radicais("CARNES SELECIONADAS carnes selecionadas"))]  # noqa: E731
    faixa = lambda rv, cb, textos: rv._faixa_do_apoio("apoio de fora M900.1 (B1)", 4.44, 2.8, 4.6, 0.2, 7.8, None, fim=4.67, coisa=regras.radicais("ceia de Natal"),  # noqa: E731
                                                      textos=textos)
    rv = _res()
    cb = _como_no_acougue(rv)
    a, z = faixa(rv, cb, carnes(3.9, 6.1))                                    # o rótulo acabou de nascer e cobre a palavra «ceia»: a imagem não entra
    assert a == z and "CARNES SELECIONADAS" in rv.avisos[-1] and "outra coisa" in rv.avisos[-1]
    a, z = faixa(rv, cb, carnes(2.717, 4.917))                                # o caso real: lido 1,5 s. A imagem entra na palavra dela...
    assert a == pytest.approx(4.24) and z >= 4.92 - 1e-6
    rv._apoios_na_palavra = [{"cid": "A1", "coisa": regras.radicais("ceia de Natal"), "nome": "ceia de Natal", "t0": a, "t1": z}]
    planos = [{"id": "P1", "fonte": "C01", "t0": 0.0, "t1": a}, {"id": "P2", "fonte": "A1", "t0": a, "t1": z, "origem": "apoio"}]
    motion = [{"id": "texto_B1_0", "modelo": "rotulo", "de": 2.717, "ate": 4.917, "props": {"titulo": "CARNES SELECIONADAS"},
               "ancora": {"na_palavra": "carnes selecionadas", "t_palavra": 2.817, "achou": True}},
              {"id": "texto_B1_1", "modelo": "rotulo", "de": 4.3, "ate": 6.5, "props": {"titulo": "CEIA COMPLETA"}, "ancora": {"na_palavra": "ceia"}}]
    rv._texto_cede_ao_apoio(planos, motion)
    assert motion[0]["ate"] == pytest.approx(a) and motion[1]["ate"] == 6.5   # ...e o rótulo da outra coisa sai ali; o da mesma coisa fica
    assert any("CARNES SELECIONADAS" in x and "sai em" in x for x in rv.avisos)
    n = len(rv.avisos)
    a2, z2 = faixa(rv, cb, [(3.9, 6.1, "CEIA DE NATAL", regras.radicais("CEIA DE NATAL fazer sua ceia"))])
    assert a2 == pytest.approx(4.24) and z2 > a2 and len(rv.avisos) == n      # texto da MESMA coisa, recém-nascido: a imagem entra por baixo dele
    # o contrário: o texto de outra coisa nasce na palavra dele, depois: a imagem da ceia sai antes dele entrar
    a, z = faixa(rv, cb, [(5.04, 7.24, "PICANHA DA CASA", regras.radicais("PICANHA DA CASA picanha"))])
    assert a == pytest.approx(4.24) and 4.67 <= z <= 5.04 + 1e-6
    assert rv._texto_cede_ao_apoio([{"fonte": "A1", "t0": a, "t1": z}], [{"id": "texto_x", "de": 0.5}]) is None          # camada torta: aviso, nunca erro
    assert "não rodou" in rv.avisos[-1]


def test_texto_de_outra_coisa_sai_quando_a_imagem_entra_no_filme_inteiro(casa):
    """De ponta a ponta: o texto de tela preso em «a gente trabalha» não fica por cima da imagem que entra em «automação»."""
    net = Internet(*_pixabay(_hit(2)), ("p2.jpg", _jpg(VERMELHO)), ("g2.jpg", _foto(VERMELHO)))
    s = _servico(casa, net)
    an = analise()
    cat, _ = catalogo.montar([an], {}, "p_t")
    d = direcao()
    d["blocos"][1]["cobertura"] = [dict(ITEM)]
    achar = lambda fs: {}                                 # noqa: E731
    achar.fora = s
    saiu = {}
    for texto in ("PÃO QUENTINHO", "GENTE QUE TRABALHA", "R$ 29,90"):
        d["blocos"][1]["texto_tela"] = [{"texto": texto, "na_palavra": "a gente trabalha"}]
        edl, prob = D._resolver_uma(copy.deepcopy(d), catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido={}, trilhas=TRILHAS, buscar_broll=achar)
        assert prob == [], prob
        p = next(p for p in edl["planos"] if p.get("origem") == "apoio")
        tx = next(c for c in edl["motion"] if c["id"].startswith("texto_B2"))
        saiu[texto] = (tx["ate"] - tx["de"], tx["ate"] - p["t0"], [a for a in edl["origem"].get("avisos") or [] if "outra coisa" in a])
        assert tx["de"] < p["t0"] and validar.erros("edl", edl) == []
    dur, por_cima, avisos = saiu["PÃO QUENTINHO"]
    assert por_cima <= 0.05 and 1.1 <= dur < 2.0 and avisos                   # nomeia outra coisa: sai quando a imagem entra, já lido
    # 22/12 (conferência): o texto que não nomeia coisa nenhuma e o preço convivem com a imagem, inteiros, como antes da régua
    assert saiu["GENTE QUE TRABALHA"][0] == saiu["R$ 29,90"][0] > dur and saiu["GENTE QUE TRABALHA"][1] > 0.3 and saiu["R$ 29,90"][1] > 0.3
    assert saiu["GENTE QUE TRABALHA"][2] == saiu["R$ 29,90"][2] == []


def test_a_coisa_no_fim_da_fala_tambem_ganha_a_imagem(casa):
    """22/12 (conferência): em português a coisa costuma fechar a frase («bota na brasa»), e a fala acaba uns 0,1 s depois da palavra.
    Com 0,2 s antes + a palavra + 0,1 s a imagem não chegava a 0,7 s e era recusada: de 7 frases assim, 6 ficavam sem imagem."""
    rv = _res()
    rv.voc = []
    cb = lambda w: [({"m": "M900.1", "apoio": {"id": "x", "busca": w}, "na_palavra": w, "sobre": "F"}, {"id": "B1"}, None)]  # noqa: E731

    def fala(texto, ultima=0.30, cauda=0.1):
        ws = [[round(1.0 + 0.3 * i, 3), round(1.25 + 0.3 * i, 3), w, "B1"] for i, w in enumerate(texto.split())]
        ws[-1][1] = round(ws[-1][0] + ultima, 3)
        rv._palavras_filme = lambda L: ws
        return ws, ws[-1][1] + cauda
    ws, f1 = fala("depois é só temperar bem e botar tudo isso na brasa")
    (a, z), = rv._cob_na_palavra(cb("brasa"), [(1.0, 3.0)], 1.0, f1, None)
    assert z == pytest.approx(f1) and z - a == pytest.approx(0.7) and ws[-1][0] - 1.0 <= a < ws[-1][0] - 0.2      # recua o começo; o fim é o da fala
    ws, f1 = fala("hoje a gente bota a picanha na brasa", 0.28, 0.04)         # recua, mas nunca para cima de outra coisa («picanha»)
    (a, z), = rv._cob_na_palavra(cb("brasa"), [(1.0, 3.0)], 1.0, f1, None)
    assert z == pytest.approx(f1) and a == pytest.approx(ws[-3][1]) and z - a >= 0.65
    ws, f1 = fala("olha que beleza essa carne brasa", cauda=0.05)             # colada na outra coisa e sem 0,7 s: não entra, e diz por quê
    (a, z), = rv._cob_na_palavra(cb("brasa"), [(1.0, 3.0)], 1.0, f1, None)
    assert a == z and "a fala não tem 0,70 s" in rv.avisos[-1] and "preço" not in rv.avisos[-1]
    ws, f1 = fala("é nove e noventa brasa", cauda=0.05)                       # o preço no caminho: não recua para cima dele
    (a, z), = rv._cob_na_palavra(cb("brasa"), [(1.0, 3.0)], 1.0, f1, None)
    assert a == z and "perto do preço" in rv.avisos[-1]
    # de ponta a ponta: a palavra da imagem é a última da fala
    net = Internet(*_pixabay(_hit(2)), ("p2.jpg", _jpg(VERMELHO)), ("g2.jpg", _foto(VERMELHO)))
    an = analise(falas=[(1.0, "o pessoal da creit está aqui voando a filmagem capturando tudo"), (6.0, "a gente trabalha todo santo dia com muita automação"),
                        (11.0, "hoje foi um dia incrível de evento"), (22.0, "então sigam a create")])
    cat, _ = catalogo.montar([an], {}, "p_t")
    d = direcao()
    d["blocos"][1]["cobertura"] = [dict(ITEM)]
    achar = lambda fs: {}                                 # noqa: E731
    achar.fora = _servico(casa, net)
    edl, prob = D._resolver_uma(d, catalogo=cat, analises={an["arquivo"]["id"]: an}, loja=Loja(), pedido={}, trilhas=TRILHAS, buscar_broll=achar)
    assert prob == [], prob
    p = next(p for p in edl["planos"] if p.get("origem") == "apoio")
    ancora = next(x for x in edl["origem"]["ancoras"] if x["na_palavra"] == "automação" and "apoio" in x["quem"])
    assert p["t0"] < ancora["t_palavra"] < p["t1"] and p["t1"] - p["t0"] >= 0.65 and validar.erros("edl", edl) == []


def test_duas_cenas_do_mesmo_arquivo_cada_rotulo_com_a_sua():
    """22/12 (conferência): duas cenas do próprio material tiradas do MESMO vídeo têm o mesmo id de clipe. Casando só pelo id, o rótulo
    certo «LINGUIÇA TOSCANA» era julgado contra «picanha»: aviso falso para o crítico e, lido 1,2 s, rótulo cortado."""
    an = analise(falas=[(1.0, "o pessoal da creit está aqui voando a filmagem capturando tudo"),
                        (6.0, "hoje tem picanha maturada na brasa e depois vem a linguiça toscana bem fresquinha"),
                        (13.0, "hoje foi um dia incrível de evento"), (22.0, "então sigam a create")])
    cat, _ = catalogo.montar([an], {}, "p_t")
    d = direcao()
    d["blocos"][1]["cobertura"] = [{"m": m, "sobre": "F01.2", "na_palavra": w, "dur": 1.2, "cena": {"arquivo": "a001", "t0": t0, "t1": t0 + 3.0, "desc": w}}
                                   for m, w, t0 in (("M800.1", "picanha", 14.0), ("M801.1", "linguiça", 25.0))]
    d["blocos"][1]["texto_tela"] = [{"texto": "PICANHA MATURADA", "na_palavra": "picanha"}, {"texto": "LINGUIÇA TOSCANA", "na_palavra": "linguiça"}]
    edl = resolvedor.resolver(d, cat, [an], Loja().modelo("evento-reel"), TRILHAS, vocabulario=Loja().vocabulario())
    cenas = [p for p in edl["planos"] if p["fonte"] == "Sa001"]
    rot = [c for c in edl["motion"] if c["id"].startswith("texto_B2")]
    assert len(cenas) == 2 and len(rot) == 2 and rot[1]["de"] < cenas[1]["t1"] and rot[1]["ate"] > cenas[1]["t0"]        # o rótulo da linguiça está na cena dela
    assert all(c["ate"] - c["de"] == pytest.approx(2.2) for c in rot) and not [a for a in edl["origem"].get("avisos") or [] if "outra coisa" in a]
    # o registro leva a faixa de cada imagem: o mesmo clipe, em outra hora, mostra outra coisa
    rv = _res()
    rv._apoios_na_palavra = [{"cid": "Sa002", "coisa": regras.radicais(w), "nome": w, "t0": t0, "t1": t1} for w, t0, t1 in (("picanha", 2.0, 3.0), ("linguiça", 6.0, 7.2))]
    planos = [{"id": "P1", "fonte": "Sa002", "t0": 2.0, "t1": 3.0}, {"id": "P2", "fonte": "Sa002", "t0": 6.0, "t1": 7.2}]
    motion = [{"id": "texto_B1_0", "de": 1.9, "ate": 4.1, "props": {"titulo": "PICANHA MATURADA"}, "ancora": {"na_palavra": "picanha"}},
              {"id": "texto_B1_1", "de": 4.6, "ate": 6.8, "props": {"titulo": "LINGUIÇA TOSCANA"}, "ancora": {"na_palavra": "linguiça"}},
              {"id": "texto_B1_2", "de": 4.7, "ate": 6.9, "props": {"titulo": "COSTELA NO BAFO"}, "ancora": {"na_palavra": "costela"}}]
    n = len(rv.avisos)
    rv._texto_cede_ao_apoio(planos, motion)
    assert [c["ate"] for c in motion] == [4.1, 6.8, 6.0] and len(rv.avisos) == n + 1 and "COSTELA NO BAFO" in rv.avisos[-1] and "linguiça" in rv.avisos[-1]


def test_a_mesma_coisa_e_a_palavra_inteira_ou_o_diminutivo():
    """22/12 (conferência): o começo igual de 5 letras errava para os dois lados."""
    for a, b in (("churrasco", "churrasquinho"), ("batata", "batatinha"), ("sal", "salzinho"), ("carne", "carninha"), ("bife", "bifinho"), ("bolo", "bolinho"),
                 ("fogo", "foguinho"), ("ovo", "ovinho"), ("pão", "pãozinho"), ("assado", "assada"), ("flor", "flores"), ("CARNES SELECIONADAS", "carne")):
        assert regras.mesma_coisa(a, b) and regras.mesma_coisa(b, a), (a, b)
    for a, b in (("picanha", "picante"), ("linguiça", "linguagem"), ("contrafilé", "contrato"), ("especial", "especiaria"), ("churrasco", "churrasqueira"),
                 ("bolo", "bola"), ("sal", "salada"), ("ceia de Natal", "CARNES DE NATAL")):
        assert not regras.mesma_coisa(a, b) and not regras.mesma_coisa(b, a), (a, b)


def test_o_que_a_regua_da_palavra_cobra_caso_a_caso():
    """22/12 (conferência): seis regras da régua não tinham teste que caísse quando desligadas."""
    rv = _res()
    rv.voc = []
    f = lambda ws, alvo, f1, **k: rv._faixa_do_apoio("apoio", alvo, alvo, alvo + 2.0, 1.0, f1, None, **k)       # noqa: E731
    pal = lambda *x: [[a, a + 0.2, w, "B1"] for a, w in x]                                                          # noqa: E731
    # 1) texto de tela de outra coisa no caminho até o começo da frase: a imagem não nasce por baixo dele; entra na palavra dela
    ws = pal((1.0, "show"), (1.25, "de"), (1.5, "bola."), (2.4, "Bota"), (2.65, "uma"), (2.9, "batatinha"), (3.2, "do"), (3.4, "lado."), (4.2, "É"), (4.45, "massa"))
    rv._palavras_filme = lambda L: ws
    assert f(ws, 2.9, 5.0, fim=3.1, coisa="batata")[0] == pytest.approx(2.4 - 0.05)                        # sem texto: o começo da frase
    a, z = f(ws, 2.9, 5.0, fim=3.1, coisa="batata", textos=[(1.2, 2.6, "PICANHA", regras.radicais("PICANHA picanha"))])
    assert a == pytest.approx(2.9 - 0.2) and z > 3.1
    # 2) a imagem nunca sai antes de a palavra acabar: o preço colado depois da palavra tira a imagem, e o aviso diz que foi o preço
    ws = pal((1.0, "olha"), (1.3, "a"), (1.6, "picanhaaaa"), (1.75, "9,99"), (2.4, "hoje"), (2.7, "aqui"), (3.0, "sim"))
    ws[2][1] = 2.3                                            # a palavra dura 0,7 s e o preço cai dentro dela
    rv._palavras_filme = lambda L: ws
    a, z = f(ws, 1.6, 4.0, fim=2.3, coisa="picanha")
    assert a == z and "perto do preço" in rv.avisos[-1]
    # 3) expressão ancorada de mais de 3 s: a imagem cobre a palavra da coisa e o respiro (antes da conferência: não entrava)
    ws = [[1.0, 1.6, "churrasquinho", "B1"], [1.65, 2.55, "maravilhoso", "B1"], [2.6, 2.8, "no", "B1"], [2.85, 3.25, "fundo", "B1"], [3.3, 3.5, "da", "B1"],
          [3.55, 3.85, "sua", "B1"], [3.9, 4.4, "casa", "B1"], [4.7, 4.95, "com", "B1"], [5.0, 5.25, "a", "B1"], [5.3, 5.55, "família", "B1"]]
    rv._palavras_filme = lambda L: ws
    a, z = f(ws, 1.0, 5.6, fim=4.4, coisa="churrasco em casa")
    assert a == 1.0 and z == pytest.approx(1.6 + 0.25)
    # 4) o texto de outra coisa que nasce DEPOIS, na palavra dele, corta a imagem ali (sem ele, ela iria até o fim da frase)
    ws = pal((1.0, "olha"), (1.3, "só"), (2.0, "brasa"), (2.35, "na"), (2.6, "mesa."), (3.4, "E"), (3.7, "tem"), (4.0, "mais"))
    rv._palavras_filme = lambda L: ws
    assert f(ws, 2.0, 5.0, fim=2.2, coisa="brasa") == (pytest.approx(1.8), pytest.approx(2.8))
    assert f(ws, 2.0, 5.0, fim=2.2, coisa="brasa", textos=[(2.6, 4.8, "PICANHA", regras.radicais("PICANHA picanha"))]) == (pytest.approx(1.8), pytest.approx(2.6))
    # 5) o texto de outra coisa só sai depois de lido 1,2 s; antes disso fica e vira aviso
    rv._apoios_na_palavra = [{"cid": "A1", "coisa": regras.radicais("brasa"), "nome": "brasa", "t0": 3.0, "t1": 4.0}]
    planos = [{"id": "P2", "fonte": "A1", "t0": 3.0, "t1": 4.0}]
    motion = [{"id": "texto_B1_0", "de": 1.7, "ate": 3.9, "props": {"titulo": "PICANHA"}, "ancora": {"na_palavra": "picanha"}},
              {"id": "texto_B1_1", "de": 2.2, "ate": 4.4, "props": {"titulo": "LINGUIÇA"}, "ancora": {"na_palavra": "linguiça"}},
              {"id": "texto_B1_2", "de": 1.7, "ate": 3.9, "props": {"titulo": "NA BRASA"}, "ancora": {"na_palavra": "brasa"}},
              {"id": "texto_B1_3", "de": 1.7, "ate": 3.9, "props": {"titulo": "PICANHA R$ 59,90"}, "ancora": {"na_palavra": "picanha"}},
              {"id": "texto_B1_4", "de": 1.7, "ate": 3.9, "props": {"titulo": "CARINHO"}, "ancora": {"na_palavra": "carinho"}}]
    rv._texto_cede_ao_apoio(planos, motion)
    # lido 1,3 s: sai; lido 0,8 s: fica (aviso); a MESMA coisa, o preço e o texto sem coisa nenhuma ficam inteiros
    assert [c["ate"] for c in motion] == [3.0, 4.4, 3.9, 3.9, 3.9] and "LINGUIÇA" in rv.avisos[-1] and "fica por cima" in rv.avisos[-1]


PRECOS = [("Temos Bombom Garoto hoje 9,99", "9,99"), ("hoje o ovo branco apenas 12,99 tá bom", "12,99"), ("a picanha tá saindo a 59 e 90 hoje", "a 59 e 90"), ("temos milho de pipoca, 2,99 da marca Piranji", "2,99"),
          ("a picanha nove e noventa hoje", "nove e noventa"), ("leva a linguiça por 14 e 90 tá bom", "por 14 e 90"), ("alcatra trinta e nove e noventa e nove só hoje", "trinta e nove e noventa e nove")]


@pytest.mark.parametrize("fala,preco", PRECOS)
def test_preco_sem_reais_nem_quilo_nunca_fica_coberto(fala, preco):
    ws = fala.split()
    assert regras.fala_de_oferta(fala) and " ".join(ws[i] for i in regras.palavras_de_preco(ws)) == preco
    rv = _res()
    _palavras(rv, fala, passo=0.4)
    caras = rv._palavras_filme(None)
    dele = [w for w, i in zip(caras, range(len(ws))) if i in regras.palavras_de_preco(ws)]
    for w in caras:                                           # qualquer palavra da fala como âncora
        a, z = rv._faixa_do_apoio("apoio", w[0], w[0], w[0] + 2.5, 1.0, caras[-1][1], None)
        assert not any(p[0] < z and p[1] > a for p in dele if z > a), (w, a, z)


@pytest.mark.parametrize("fala", ["abre às 8 e 30", "das 8 e 30 às 20", "dias 24 e 31 fechado", "de 20 a 30 pessoas", "vinte e quatro horas", "são 14 vídeos", "cabe entre 20 e 30 pessoas", "trinta e quatro famílias"])
def test_hora_data_e_contagem_nao_sao_preco(fala):
    assert not regras.fala_de_oferta(fala) and regras.palavras_de_preco(fala.split()) == []


def test_a_segunda_imagem_da_frase_nao_e_empurrada_para_cima_do_preco():
    rv = _res()
    _palavras(rv, "traz a carne e a cerveja 9,99 pra todo mundo")
    itens = [({"m": m, "apoio": {"id": "x"}, "na_palavra": w, "sobre": "F"}, {"id": "B1"}, None) for m, w in (("M900.1", "carne"), ("M901.1", "cerveja"))]
    rv.voc = []
    preco = 1.0 + 6 * 0.3
    for a, z in rv._cob_na_palavra(itens, [(1.0, 2.5), (2.5, 4.0)], 1.0, 4.7, None):
        assert z <= a or z <= preco or a >= preco + 0.25


def test_conserto_nao_poe_imagem_em_cima_do_preco_solto(monkeypatch, casa):
    for fala, _ in PRECOS:
        edl, an = _reprovado([0.3, 0.35, 0.4, 0.3], 1080, 1920, reserva={"busca": "churrasco"})
        edl["legendas"] = {"palavras": [[2.0 + i * 0.2, 2.15 + i * 0.2, w, 0] for i, w in enumerate(fala.split())]}

        class Nunca:
            def achar(self, *a):
                raise AssertionError("procurou imagem para a fala do preço")
        notas, motivo = CL.trocar_por_apoio(edl, "P1", Nunca())
        assert notas == [] and "preço" in motivo


def test_duas_imagens_na_mesma_frase_uma_depois_da_outra():
    rv = _res()
    _palavras(rv, "traz a carne na brasa e uma cerveja gelada pra todo mundo")
    itens = [({"m": m, "apoio": {"id": "x"}, "na_palavra": w, "sobre": "F"}, {"id": "B1"}, None) for m, w in (("M901.1", "cerveja"), ("M900.1", "carne"))]
    rv.voc = []
    b, a = rv._cob_na_palavra(itens, [(1.0, 2.5), (2.5, 4.0)], 1.0, 4.7, None)
    # 22/12 (mudou com a medida do filme aprovado): a 1a imagem fica até «carne» acabar e mais o respiro, não até a 2a; a 2a entra 0,2 s
    # antes de «cerveja» (antes: 0,1 s), e o rosto volta 0,8 s entre as duas
    assert a[0] == 1.0 and a[1] == pytest.approx(1.6 + 0.25 + 0.25) and b[0] == pytest.approx(1.0 + 7 * 0.3 - 0.2) and b[1] - b[0] >= 0.7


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
    assert preparo.dims(2160, 3840, {"w": 1080, "h": 1920}) == (1252, 2228)                  # 4K desce até sobrar o zoom da foto (1,16x)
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
    monkeypatch.setenv("EDITOR_APOIO_IA", "1")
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
    fora = D.acervo_para_prompt({}, apoio=True, hf=False, fora=True, banco=True)
    sem_banco = D.acervo_para_prompt({}, apoio=True, hf=False, fora=True)
    assert "35%" not in sem_banco and "fica com a gravação" in sem_banco and "sem meta" in sem_banco        # não promete o que não existe
    assert all("gerar uma imagem" not in t for t in (fora, sem_banco)) and "gerar uma imagem" in D.texto_do_apoio(True, True)
    assert "loja, a equipe" in fora and "{uso}" not in fora
    assert "só quando nenhum M.. mostra" in fora and "COISA dita" in fora and "começo da frase" not in fora       # 22/12: material próprio primeiro
    dentro = D.acervo_para_prompt({}, apoio=True, hf=False)
    assert "busca_en" in fora and "35% a 50%" in fora and "banco" in fora and "banco" not in dentro and "nunca `busca` para o que não foi gravado" in dentro
    assert max(orcamento.estimar_tokens(D.texto_do_apoio(b, i)) for b in (True, False) for i in (True, False)) < 480
    cfg, arm = casa
    ctx = types.SimpleNamespace(cfg=cfg, projeto="p_t")
    assert BF.apoio_de_fora(arm, ctx, pedido={"proibido": ["Cena fora do açougue"]}, vetorizador=Olho()) is None
    s = BF.apoio_de_fora(arm, ctx, pedido={}, vetorizador=Olho())
    assert s.tem_banco() and not s.tem_ia()
    assert BF.apoio_de_fora(arm, ctx, pedido={}) is None                                     # sem o SigLIP ninguém confere a imagem: desligado


# ================================================================ 11. revisão de 22/12: IA nunca é saída de erro
def _sem_modelo(erro):
    class Quebrado(Olho):
        def imagens(self, arqs):
            raise erro
    return Quebrado()


def test_ia_desligada_por_padrao(casa, monkeypatch):
    _, gerador = _ia(monkeypatch)
    monkeypatch.delenv("EDITOR_APOIO_IA")
    assert not geracao.ligada()
    assert _servico(casa, Internet(*_pixabay()), gerador=gerador).achar([{"busca": "churrasco"}])[0][0] is None


@pytest.mark.parametrize("caso", ["memoria", "fila", "429", "prazo", "sem_chave", "previa"])
def test_ia_nunca_entra_por_falha(casa, monkeypatch, caso):
    """Só «um banco com chave respondeu e não tem a cena» abre a vez da IA. Falha deixa a frase com a gravação."""
    pedidos, gerador = _ia(monkeypatch)
    olho, net = Olho(), Internet(*_pixabay(_hit(1, tags="random words")), ("p1.jpg", _jpg(VERDE)))
    controle = _servico(casa, net, gerador=gerador).achar([{"busca": "churrasco"}])[0][0]
    assert controle["provedor"] == "ia"                                                       # respondeu, nada serve: aí sim
    if caso in ("memoria", "fila"):
        olho = _sem_modelo(MemoryError("memória livre 0,4 GB") if caso == "memoria" else TimeoutError("ocupado"))
    elif caso == "429":
        net = Internet(("pixabay.com", _http(429)))
    elif caso == "prazo":
        monkeypatch.setenv("EDITOR_APOIO_PRAZO_S", "0")
    elif caso == "sem_chave":
        monkeypatch.delenv("PIXABAY_API_KEY")
        net = Internet(("commons.wikimedia.org", {"query": {"pages": []}}), ("api.openverse.org", {"results": []}))
    else:
        net = Internet(*_pixabay(_hit(3, tags="random words")), ("p3.jpg", _http(500)))
    f, motivo = _servico((types.SimpleNamespace(dados=casa[0].dados.parent / "outra", nice=0, threads=2), casa[1]), net, olho=olho,
                         gerador=gerador).achar([{"busca": "churrasco"}])[0]
    assert f is None and "nenhum banco" in motivo and pedidos == [], (caso, f, motivo)


def test_uma_rede_que_falha_em_parte_tambem_fecha_a_vez_da_ia(casa, monkeypatch):
    monkeypatch.setenv("PEXELS_API_KEY", CHAVE)
    _, gerador = _ia(monkeypatch)
    net = Internet(*_pixabay(), ("api.pexels.com", _http(429)))
    assert _servico(casa, net, gerador=gerador).achar([{"busca": "churrasco"}])[0][0] is None    # o Pixabay não tem; o Pexels ninguém sabe


def test_sem_o_modelo_a_escolha_e_pelo_titulo_com_corte_alto(casa):
    """Memória curta: entra só o que o banco descreve com quase todas as palavras da busca; e o filme avisa."""
    net = Internet(*_pixabay(_hit(1, tags="food, table"), _hit(2, tags="family, barbecue, garden"), _hit(3, tags="barbecues, backyard, families"),
                             _hit(4, tags="family barbecue backyard", w=6000, h=4000)), ("p", _jpg(VERDE)))
    s = _servico(casa, net, olho=_sem_modelo(MemoryError("0,4 GB")))
    f = s.achar([{"busca": "família no churrasco", "busca_en": "family backyard barbecue"}])[0][0]
    assert (f["ref"], f["escolha"]) == ("3", "texto")            # as três palavras (plural conta); a «2» tem duas de três e a «4» é deitada
    assert s.achar([{"busca": "casal na cozinha", "busca_en": "couple kitchen"}])[0][0] is None
    d, edl, _, _ = _filme(casa, net, dict(ITEM), olho=_sem_modelo(MemoryError("0,4 GB")))
    assert d["blocos"][1]["cobertura"][0]["apoio"]["escolha"] == "texto" and validar.erros("direcao", d) == []
    assert any("título do banco" in a for a in edl["origem"]["avisos"])


# ================================================================ 12. produto, loja e gente do cliente
def test_a_loja_e_a_equipe_nunca_vem_de_fora_e_a_situacao_da_fala_passa():
    for b in ("loja do cliente", "supermercado gôndola de carnes", "açougueiro cortando carne", "funcionária no caixa", "atendente sorrindo", "equipe do mercado",
              "prateleira cheia", "balcão do açougue", "butcher cutting meat", "cashier at the checkout", "supermarket aisle", "family grocery shopping"):
        assert regras.so_a_gravacao(b, {}), b
        assert regras.ia_nao_pode(b, "", {}), b
    for b in ("churrasco com a família", "family barbecue", "casal na cozinha", "trânsito parado", "criança correndo", "mãos cozinhando", "caixa de presente"):
        assert regras.so_a_gravacao(b, {}, ["Picanha Maturatta picanha"]) is None, b
    assert regras.so_a_gravacao("picanhas na brasa", {}, ["Picanha Maturatta picanha"])


def test_a_guarda_le_tambem_a_consulta_traduzida(casa):
    net = Internet(*_pixabay(_hit(1)))
    r = _servico(casa, net).achar([{"busca": "mulher fazendo mercado"}, {"busca": "gente feliz", "busca_en": "people at the store"}])
    assert [f for f, _ in r] == [None, None] and net.pedidos == []


def test_reserva_leva_produto_e_limite_e_o_conserto_respeita(casa, monkeypatch):
    ros = [0.3, 0.35, 0.4, 0.3]
    net = Internet(*_pixabay(_hit(2)), ("p2.jpg", _jpg(VERMELHO)), ("g2.jpg", _foto(VERMELHO)))
    for reserva in ({"busca": "churrasco", "busca_en": "barbecue", "produtos": ["Kit Churrasco churrasco"]}, {"busca": "", "origem_ok": "material"}):
        edl, an = _reprovado(ros, 1080, 1920, reserva=reserva)
        assert "volta para quem fala" in _consertar(monkeypatch, edl, an, _servico(casa, net))[0][0] and net.pedidos == []
    # sem reserva: o produto que o filme já mostra com nome (na palavra) também não vem de banco
    edl, an = _reprovado(ros, 1080, 1920)
    edl["legendas"]["palavras"] = [[2.1, 2.5, "churrasco", 0], [2.6, 3.0, "família", 0]]
    edl["motion"] = [{"id": "M1", "modelo": "produto_palavra", "t0": 2.1, "t1": 3.5, "props": {"nome": "Kit Churrasco"}}]
    assert "volta para quem fala" in _consertar(monkeypatch, edl, an, _servico(casa, net))[0][0] and net.pedidos == []
    # o conserto nunca pede IA, nem com ela ligada
    _, gerador = _ia(monkeypatch)
    edl, an = _reprovado(ros, 1080, 1920, reserva={"busca": "casal", "busca_en": "couple", "origem_ok": "ia"})
    assert "volta para quem fala" in _consertar(monkeypatch, edl, an, _servico(casa, Internet(*_pixabay()), gerador=gerador))[0][0]


def test_o_resolvedor_grava_a_reserva_com_produto_e_limite():
    an = analise()
    cat, _ = catalogo.montar([an], {}, "p_t")
    d = direcao()
    b = d["blocos"][1]
    b["cobertura"] = [{**b["cobertura"][0], "busca_en": "family dinner", "origem_ok": "banco"}]
    b["produtos"] = [{"imagem": "x.png", "na_palavra": "automação", "nome": "Peru Sadia"}]
    edl = resolvedor.resolver(d, cat, [an], Loja().modelo("evento-reel"), TRILHAS, vocabulario=Loja().vocabulario())
    r = next(p["reserva"] for p in edl["planos"] if p.get("reserva"))
    assert r == {"busca": "family dinner", "busca_en": "family dinner", "origem_ok": "banco", "produtos": ["Peru Sadia automação"]}
    assert [e for e in validar.erros("edl", edl) if "reserva" in str(e)] == []


# ================================================================ 13. disco
def _um_filme(casa, i=2, **k):
    net = Internet(*_pixabay(_hit(i)), (f"p{i}.jpg", _jpg(VERMELHO)), (f"g{i}.jpg", _foto(VERMELHO)))
    s = _servico(casa, net, **k)
    return s, s.achar([{"busca": "churrasco"}])[0][0], net


def test_apoio_para_antes_de_faltar_espaco_para_a_montagem(casa, monkeypatch):
    s, f, net = _um_filme(casa)
    monkeypatch.setattr(disco, "livre", lambda _d: 2 << 30)                           # 1,5 da montagem + 0,5: o arquivo comeria a folga
    with pytest.raises(servico.ErroApoio, match="pouco espaço"):
        s.materializar(f)
    assert not net.baixou("g2.jpg")
    monkeypatch.setenv("EDITOR_APOIO_LIVRE_GB", "0.1")                                 # nem afrouxando a variável come o mínimo da montagem
    monkeypatch.setattr(disco, "livre", lambda _d: int(1.6 * (1 << 30)))
    with pytest.raises(servico.ErroApoio, match="pouco espaço"):
        s.materializar(f)
    monkeypatch.setattr(disco, "livre", lambda _d: int(2.7 * (1 << 30)))
    s.materializar(f)


@pytest.mark.parametrize("provedor", [False, True])
def test_o_arquivo_do_filme_e_o_do_cache_ocupam_uma_vez_so(casa, provedor):
    from motor.provedores.armazenamento_local import ArmazenamentoLocal
    cfg, arm = casa
    if provedor:
        arm = Armazem(dados=cfg.dados, provedor=ArmazenamentoLocal(cfg))
    s, f, _ = _um_filme((cfg, arm))
    s.materializar(f)
    no_filme, no_cache = arm.caminho(f["chave"]), next((cfg.dados / "cache/apoio/arquivos").glob("*.mp4"))
    assert no_filme.stat().st_ino == no_cache.stat().st_ino and no_filme.stat().st_nlink == 2
    assert not list(no_filme.parent.glob("*.tmp"))
    assert servico.limpar_cache(cfg.dados / "cache/apoio", 0) == 0 and no_cache.exists()    # em filme: não ocupa a mais, não sai (o resto é recente)
    no_cache.unlink()
    assert meta(no_filme).tem_video                                                         # apagar um lado não mexe no outro


def test_sem_ligacao_fisica_copia(casa, monkeypatch):
    s, f, _ = _um_filme(casa)
    monkeypatch.setattr(servico.os, "link", lambda *a, **k: (_ for _ in ()).throw(OSError(18, "outro disco")))
    s.materializar(f)
    assert casa[1].caminho(f["chave"]).stat().st_nlink == 1 and meta(casa[1].caminho(f["chave"])).tem_video


def test_teto_de_arquivos_e_de_bytes_por_filme(casa, monkeypatch):
    s, f, _ = _um_filme(casa)
    pasta = casa[1].caminho("projetos/p_t/apoio/x").parent
    pasta.mkdir(parents=True)
    (pasta / "0000000000.mp4").write_bytes(b"x" * (3 << 20))
    monkeypatch.setenv("EDITOR_APOIO_FILME_MAX", "1")
    with pytest.raises(servico.ErroApoio, match="já tem 1 arquivos"):
        s.materializar(f)
    monkeypatch.setenv("EDITOR_APOIO_FILME_MAX", "9")
    monkeypatch.setenv("EDITOR_APOIO_FILME_MB", "3")
    with pytest.raises(servico.ErroApoio, match="passaria de 3 MB"):
        s.materializar(f)
    assert not casa[1].existe(f["chave"])


def test_disco_cheio_limpa_o_cache_do_apoio_e_guarda_as_fichas(casa, monkeypatch):
    import os
    raiz = casa[0].dados / "cache" / "apoio"
    for d in ("arquivos", "previas", "fichas"):
        (raiz / d).mkdir(parents=True)
        for i in range(2):
            (raiz / d / f"{i}").write_bytes(b"x" * (1 << 20))
            os.utime(raiz / d / f"{i}", (time.time() - 9000 + i,) * 2)
    disco.limpar_apoio(casa[0], ate=(1 << 20) + 1)
    assert sum(1 for d in ("arquivos", "previas") for _ in (raiz / d).iterdir()) == 2 and len(list((raiz / "fichas").iterdir())) == 2
    livre = lambda _d: (10 << 20) - sum(p.stat().st_size for p in raiz.rglob("*") if p.is_file())  # noqa: E731
    monkeypatch.setattr(disco, "livre", livre)
    r = disco.limpar(casa[0], None, precisa=8 << 20)
    assert r["liberado"] == 2 << 20 and len(list((raiz / "fichas").iterdir())) == 2


def _banco(versoes, aprovadas=(), fila=()):
    import sqlite3
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE projetos (id TEXT, dados TEXT)")
    con.execute("CREATE TABLE versoes (id TEXT, projeto TEXT, estado TEXT)")
    con.execute("CREATE TABLE jobs (projeto TEXT, alvo TEXT, estado TEXT)")
    con.execute("INSERT INTO projetos VALUES ('p_t', ?)", (json.dumps({"aprovadas": {v: {} for v in aprovadas}}),))
    con.executemany("INSERT INTO versoes VALUES (?, 'p_t', ?)", versoes)
    con.executemany("INSERT INTO jobs VALUES ('p_t', ?, 'pendente')", [(v,) for v in fila])
    return con


def test_versao_substituida_perde_o_apoio_e_a_retomada_baixa_de_novo(casa):
    from motor.provedores.armazenamento_local import ArmazenamentoLocal
    cfg = casa[0]
    prov = ArmazenamentoLocal(cfg)
    arm = Armazem(dados=cfg.dados, provedor=prov)
    s, f, net = _um_filme((cfg, arm))
    s.materializar(f)
    outros = {n: f"projetos/p_t/apoio/{n * 10}.mp4" for n in "abcde"}
    for k in outros.values():
        prov.gravar_bytes(k, b"x" * 10)
    usa = {"v1": [f["chave"], outros["a"]], "v2": [outros["b"]], "v3": [outros["c"]], "v4": [outros["a"]]}      # «d» e «e»: ninguém citou ainda
    for v, ks in usa.items():
        prov.gravar_json(f"saidas/p_t/{v}/edl.json", {"fontes": {f"A{i}": {"chave": k, "origem": "apoio"} for i, k in enumerate(ks)}})
    con = _banco([("v1", "reprovada_qa"), ("v2", "entregue"), ("v3", "reprovada_qa"), ("v4", "montando")], fila=("v3",))
    assert BF.limpar_apoio_substituido(con, prov, "p_t", "v4") > 1000
    assert not prov.existe(f["chave"]) and all(prov.existe(k) for k in outros.values()) and prov.existe(f["chave"][:-4] + ".json")
    # o dono volta à V1: o arquivo baixa de novo pela ficha guardada, mesmo sem o cache
    import shutil
    shutil.rmtree(cfg.dados / "cache")
    edl = {"fontes": {"A" + f["id"]: fonte.fonte_edl(f)}, "planos": [], "voz": []}
    from motor.apoio_externo import rede
    antes, rede._abridor.open = rede._abridor.open, net
    try:
        assert BF.garantir_apoio(prov, types.SimpleNamespace(cfg=cfg), edl) == [] and prov.existe(f["chave"])
        prov.apagar(f["chave"])
        prov.apagar(f["chave"][:-4] + ".json")
        shutil.rmtree(cfg.dados / "cache")
        e2 = _edl_conf()
        e2["fontes"]["Aabc"]["chave"] = f["chave"]
        assert "não entrou" in BF.garantir_apoio(prov, types.SimpleNamespace(cfg=cfg), e2)[0]          # sem ficha: quem fala volta
        assert all(p["fonte"] == "C01" for p in e2["planos"])
    finally:
        rede._abridor.open = antes


def test_edl_ilegivel_de_versao_que_fica_nao_apaga_nada(casa):
    from motor.provedores.armazenamento_local import ArmazenamentoLocal
    prov = ArmazenamentoLocal(casa[0])
    k = "projetos/p_t/apoio/aaaaaaaaaa.mp4"
    prov.gravar_bytes(k, b"x")
    prov.gravar_json("saidas/p_t/v1/edl.json", {"fontes": {"A": {"chave": k}}})
    prov.gravar_bytes("saidas/p_t/v2/edl.json", b"{quebrado")
    assert BF.limpar_apoio_substituido(_banco([("v1", "reprovada"), ("v2", "entregue")]), prov, "p_t", "v3") == 0 and prov.existe(k)


# ================================================================ 14. a ficha guardada manda
def test_ficha_mexida_pelo_modelo_e_recusada(casa):
    s, f, net = _um_filme(casa)
    for muda in ({"w": 9999}, {"h": 64}, {"dur": 40.0}, {"licenca": "cc0", "provedor": "commons"}, {"ref": "77"}, {"tipo": "video"}):
        ruim = {**f, **muda}
        assert s.conferir(ruim) is None, muda
        with pytest.raises(servico.ErroApoio, match="não confere"):
            s.materializar(ruim)
    assert not net.baixou("g2.jpg")
    # autor e página trocados pelo texto do modelo: a direção volta com os guardados
    d = {"blocos": [{"id": "B1", "cobertura": [{"m": "M900.1", "apoio": {**f, "autor": "Outro", "pagina": "https://golpe.example/"}}]}]}
    BF._limpar_apoio(d, None, s)
    assert d["blocos"][0]["cobertura"][0]["apoio"] == f
    s.materializar(f)
    with pytest.raises(servico.ErroApoio):
        s.materializar({**f, "w": 9999})                                                      # também com o arquivo já no lugar


# ================================================================ 15. limites da borda
def test_imagem_de_mais_de_64_megapixels_nao_e_aberta(casa, tmp_path, monkeypatch):
    assert preparo.variante({"variantes": [{"url": "x", "w": 9000, "h": 16000, "mb": 5}]}, {"w": 1080, "h": 1920}, 80) is None
    monkeypatch.setattr(preparo, "medidas", lambda _a: (9000, 16000))                            # o banco disse outra coisa
    monkeypatch.setattr(preparo, "ffmpeg", lambda *a, **k: pytest.fail("não podia decodificar"))
    (tmp_path / "a.jpg").write_bytes(b"x")
    with pytest.raises(RuntimeError, match="64 megapixels"):
        preparo.clipe(tmp_path / "a.jpg", tmp_path / "b.mp4", tipo="imagem", w=1080, h=1920, dur=6.0)


def test_quem_esperava_a_trava_ve_o_descanso_que_o_outro_criou():
    import threading
    dentro, soltar, saidas, erros = threading.Event(), threading.Event(), [], []

    def abre(rq, timeout=None):
        saidas.append(rq.full_url)
        dentro.set()
        soltar.wait(5)
        raise _http(429)
    r = Rede(abre)

    def pede():
        try:
            r.json("https://commons.wikimedia.org/w/api.php", {"q": "x"})
        except Exception as e:  # noqa: BLE001
            erros.append(type(e).__name__)
    ts = [threading.Thread(target=pede) for _ in range(3)]
    ts[0].start()
    assert dentro.wait(5)
    [t.start() for t in ts[1:]]
    time.sleep(0.3)                                         # os outros dois já passaram pela primeira conferência e esperam a trava
    soltar.set()
    [t.join(10) for t in ts]
    assert erros == ["Recuo"] * 3 and len(saidas) == 1


def test_wikimedia_que_recusa_descansa_e_o_pedido_nao_leva_contato(casa):
    pedidos = []

    def abre(rq, timeout=None):
        pedidos.append(rq)
        raise _http(403)
    p = provedores.Commons(casa[0], Rede(abre))
    for _ in range(3):
        with pytest.raises(Recuo):
            p.buscar("barbecue", tipo="imagem")
    ua = pedidos[0].get_header("User-agent")
    assert len(pedidos) == 1 and "@" not in ua and "http" not in ua and ua.startswith("editor-de-video")


def test_previas_respeitam_o_prazo(casa):
    s, _, net = _um_filme(casa)
    import shutil
    shutil.rmtree(casa[0].dados / "cache/apoio/previas")
    n, falhas = len(net.pedidos), []
    a = {"provedor": "pixabay", "tipo": "imagem", "id": "2", "url_previa": "https://pixabay.com/get/p2.jpg"}
    assert s._previas([a], falhas, time.monotonic() - 1) == {} and len(net.pedidos) == n and "prazo" in falhas[0]
    assert len(s._previas([a], [], time.monotonic() + 30)) == 1


def test_apagar_o_projeto_leva_as_fichas_dele_e_so_elas(casa):
    from motor import apagar
    pasta = casa[0].dados / "cache/apoio/fichas"
    pasta.mkdir(parents=True)
    nomes = ["p_t_0123456789.json", "p_t_0123456789.12.34.tmp", "p_t_x_0123456789.json", "p_tt_0123456789.json"]
    for n in nomes:
        (pasta / n).write_text("{}")
    apagar._limpar_caches(casa[0], "p_t", {"apagados": 0, "recusados": 0, "restos": []})
    assert sorted(p.name for p in pasta.iterdir()) == ["p_t_x_0123456789.json", "p_tt_0123456789.json"]


def test_foto_deitada_nao_entra_e_video_deitado_e_medido_pelo_recorte_do_meio(casa):
    """Vídeo 4K deitado com o churrasco só na ponta esquerda: o quadro inteiro parece churrasco, o recorte 9:16 do meio não mostra nada."""
    lado = np.full((360, 640, 3), AZUL, np.uint8)
    lado[:, :210] = (0, 0, 255)
    meio = np.full((360, 640, 3), AZUL, np.uint8)
    meio[:, 210:430] = (0, 0, 230)

    def vid(i):
        return {"id": i, "pageURL": f"https://pixabay.com/videos/{i}/", "tags": "barbecue", "duration": 14, "user": "Bia", "videos": {
            "large": {"url": f"https://cdn.pixabay.com/v{i}.mp4", "width": 3840, "height": 2160, "size": 30 << 20},
            "tiny": {"url": f"https://cdn.pixabay.com/t{i}.mp4", "width": 640, "height": 360, "size": 1 << 20, "thumbnail": f"https://cdn.pixabay.com/v{i}.jpg"}}}
    jpg = lambda q: cv2.imencode(".jpg", q, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()  # noqa: E731
    net = Internet(*_pixabay(_hit(5, w=6000, h=4000), videos=[vid(1), vid(2)]), ("v1.jpg", jpg(lado)), ("v2.jpg", jpg(meio)), ("p5.jpg", _jpg(VERMELHO, 640, 360)))
    s = _servico(casa, net)
    r = s.achar([{"busca": "churrasco"}])
    assert r[0][0] and r[0][0]["ref"] == "2", r
    assert s.achar([{"busca": "churrasco"}], usados={fonte_id_de(s, 2)})[0][0] is None and not net.baixou("p5.jpg")


def fonte_id_de(s, ref):
    return next(k for k, a in s._brutos.items() if a["id"] == str(ref))


def test_o_plano_de_fora_mostra_o_recorte_que_foi_pontuado(casa):
    net = Internet(*_pixabay(_hit(2)), ("p2.jpg", _jpg(VERMELHO)))
    _, edl, _, _ = _filme(casa, net, dict(ITEM))
    p = next(p for p in edl["planos"] if p.get("origem") == "apoio")
    assert p["seguir"] == "nao" and all(k[2:] == [0.5, 0.5] for k in p["enquadre"]) and "trajeto" not in p


def test_um_modelo_de_imagem_por_vez_na_maquina(casa, monkeypatch):
    import fcntl

    from motor.etapas import broll_busca as BR
    vz = BR.Vetorizador(casa[0], motor="onnx")
    monkeypatch.setattr(vz, "_rodar_na_vez", lambda i, f: "rodou")
    assert vz._rodar([], ["x"]) == "rodou"
    vz.espera_s = 0.05
    with open(casa[0].dados / "tmp" / "siglip.lock", "a") as outro:                             # outro processo com o modelo aberto
        fcntl.flock(outro, fcntl.LOCK_EX)
        with pytest.raises(TimeoutError, match="ocupado"):
            vz._rodar([], ["x"])
    assert vz._rodar([], ["x"]) == "rodou"                                                     # soltou: a vez volta


def test_pagina_so_de_site_conhecido(casa):
    from motor.apoio_externo.rede import pagina_ok
    assert pagina_ok("https://www.flickr.com/photos/x/1")
    for ruim in ("http://www.flickr.com/x", "javascript:alert(1)", "https://golpe.example/x", "https://flickr.com.golpe.example/", None, ""):
        assert not pagina_ok(ruim), ruim
    net = Internet(("api.openverse.org", {"results": [{"id": "c", "license": "pdm", "url": "https://live.staticflickr.com/c.jpg", "width": 2000, "height": 3000,
                                                       "foreign_landing_url": "https://golpe.example/pagar"}]}))
    assert not provedores.Openverse(casa[0], Rede(net)).buscar("barbecue", tipo="imagem")[0]["pagina"]


def test_sem_nenhuma_chave_os_abertos_sao_procurados_e_a_frase_fica_com_a_gravacao(casa, monkeypatch):
    """O servidor de hoje: nenhum banco com chave, Commons e Openverse no limite, IA desligada."""
    monkeypatch.delenv("PIXABAY_API_KEY")
    net = Internet(("", _http(429)))
    d, edl, s, _ = _filme(casa, net, dict(ITEM))
    assert not s.tem_banco() and d["blocos"][1]["cobertura"] == [] and validar.erros("edl", edl) == []
    assert {urllib.parse.urlsplit(u).hostname for u in net.pedidos} == {"commons.wikimedia.org", "api.openverse.org"} and len(net.pedidos) == 2
    assert not (casa[0].dados / "gastos.jsonl").exists()


def test_master_nao_sai_com_um_plano_a_menos_que_o_filme_aprovado(casa, monkeypatch):
    from motor.etapas import ErroDefinitivo
    from motor.etapas.montagem import master
    from motor.provedores.armazenamento_local import ArmazenamentoLocal
    cfg, prov = casa[0], ArmazenamentoLocal(casa[0])
    edl = _edl_conf()
    edl["fontes"]["Aabc"]["chave"] = "projetos/p_t/apoio/aaaaaaaaaa.mp4"                       # saiu na limpeza e não há ficha para baixar
    prov.gravar_json("saidas/p_t/v1/edl.json", edl)
    con = _banco([("v1", "entregue")], aprovadas=("v1",))
    con.execute("ALTER TABLE jobs ADD COLUMN id")
    con.execute("ALTER TABLE jobs ADD COLUMN etapa")
    con.execute("ALTER TABLE jobs ADD COLUMN aluguel_ate")
    marcas = []
    monkeypatch.setattr(master, "marcar", lambda *a, **k: marcas.append(a[3]))
    monkeypatch.setattr(master, "montar_master", lambda *a, **k: pytest.fail("não podia montar"))
    ctx = types.SimpleNamespace(con=con, armazenamento=prov, projeto="p_t", alvo="v1", cfg=cfg, job={"id": 1})
    with pytest.raises(ErroDefinitivo, match="imagem de banco"):
        master.etapa_master(ctx)
    assert marcas == ["recusado"]
