"""Banco de músicas gravadas (22/12): escolha, chegada da faixa ao servidor, teto de espaço, queda de rede e o texto do diretor.
Sem internet: o «GitHub» é um servidor http local que entrega mp3 de verdade gerado aqui."""
from __future__ import annotations

import copy
import functools
import hashlib
import http.server
import json
import pathlib
import shutil
import subprocess
import threading
import time
import types
import urllib.parse
import urllib.request

import numpy as np
import pytest

from motor import acervo_musicas as AM
from motor import biblioteca as B
from motor.etapas import armazem_b, catalogo
from motor.provedores.armazenamento_local import ArmazenamentoLocal

BASE = "https://raw.githubusercontent.com/SoundSafari/CC0-1.0-Music/0000/"
LIC = {"fonte": "SoundSafari/CC0-1.0-Music (GitHub)", "termos_url": "https://creativecommons.org/publicdomain/zero/1.0/", "atribuicao": "Não exige crédito."}
CLIMAS = [("bm-samba-da-feira", "tropical", "latino", 4, 110.0), ("bm-piano-de-casa", "emocional", "piano", 2, 72.0),
          ("bm-festa-na-loja", "varejo", "pop", 4, 120.0), ("bm-guitarra-solta", "energetico", "rock", 5, 140.0),
          ("bm-rede-na-varanda", "tropical", "acustico", 2, 84.0)]


def _mp3(p: pathlib.Path, hz: float, dur: float = 45.0) -> None:
    """0,5 s de silêncio e um tom: dá para ver se o começo mudo saiu e se o nível foi a -14 LUFS."""
    p.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency={hz}:duration={dur}:sample_rate=48000", "-af",
                    "adelay=500:all=1,volume=0.8", "-ac", "2", "-b:a", "128k", str(p)], check=True)


@pytest.fixture(scope="module")
def gravacoes(tmp_path_factory):
    """As 5 músicas (mp3 de verdade) e as fichas medidas nelas: feitas uma vez só."""
    tmp, musicas = tmp_path_factory.mktemp("gravacoes"), []
    for i, (ident, clima, genero, energia, bpm) in enumerate(CLIMAS):
        cam = f"pasta com espaço/{ident} é.mp3"
        _mp3(tmp / "web" / cam, 330 + 60 * i)
        x, sr = _ler(tmp / "web" / cam, tmp)
        corte = B.inicio_som(x, sr) / sr
        b = (tmp / "web" / cam).read_bytes()
        musicas.append({"id": ident, "titulo": ident[3:].replace("-", " "), "autor": "Autora", "caminho": cam, "sha256": hashlib.sha256(b).hexdigest(),
                        "bytes": len(b), "dur": round(len(x) / sr - corte, 2), "corte": round(corte, 3), "ganho": round(-14 - B.loudness(x, sr), 2),
                        "pico": round(float(20 * np.log10(np.abs(x).max())), 2), "bpm": bpm, "fase": 0.1, "virada": 3.0, "tom": "lá menor",
                        "secoes": [[0, 8, 3], [8, 16, 4], [16, 45, 5]], "clima": clima, "genero": genero, "energia": energia, "etiquetas": ["teste"]})
    return tmp / "web", musicas


@pytest.fixture()
def banco(tmp_path, dados, monkeypatch, gravacoes):
    """Banco de 5 músicas servido por http local. `pedidos` conta o que foi baixado."""
    monkeypatch.setenv("EDITOR_BANCO_MUSICAS", "1")
    monkeypatch.delenv("EDITOR_TRILHAS", raising=False)
    monkeypatch.setattr(AM, "FOLGA_LIVRE", 0)
    monkeypatch.setattr(AM, "_rede_caiu_em", 0.0)
    web, musicas = tmp_path / "web", copy.deepcopy(gravacoes[1])
    shutil.copytree(gravacoes[0], web)
    arq = tmp_path / "banco.json"
    arq.write_text(json.dumps({"versao": "t", "base": BASE, "licenca": LIC, "musicas": musicas}), encoding="utf-8")
    monkeypatch.setattr(AM, "ARQ", arq)
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(web))
    h.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    pedidos: list[str] = []

    def abrir(url):
        assert url.startswith(BASE)
        pedidos.append(urllib.parse.unquote(url[len(BASE):]))
        return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{srv.server_port}/{url[len(BASE):]}", timeout=5)
    monkeypatch.setattr(AM, "_abrir", abrir)
    cfg = types.SimpleNamespace(dados=dados)
    pathlib.Path(dados).mkdir(parents=True, exist_ok=True)
    yield types.SimpleNamespace(cfg=cfg, arm=ArmazenamentoLocal(cfg), pedidos=pedidos, web=web, musicas=musicas)
    srv.shutdown()


def _ler(p, tmp):
    w = pathlib.Path(tmp) / "x.wav"
    B.converter(pathlib.Path(p), w, max_s=60)
    import soundfile as sf
    x, sr = sf.read(str(w), dtype="float32", always_2d=True)
    return x, sr


def _codigo(ident, clima, energia, bpm=110.0):
    """Trilha da casa feita por código, como as 34 do acervo."""
    return {"id": ident, "tipo": "trilha", "titulo": ident, "chave": f"biblioteca/trilhas/{ident}.wav", "dur": 60.0, "ativo": True, "bpm": bpm,
            "bpm_medido": True, "fase": 0.0, "clima": clima, "energia": energia, "origem": "composta por código (motor/ferramentas/acervo_compor.py)",
            "licenca": {"tipo": "propria", "fonte": "composta por código pela creat.MTT", "uso_comercial": True}}


def _na_casa(b, *itens):
    for t in itens:
        b.arm.gravar_bytes(t["chave"], b"RIFF")
    B._gravar(b.cfg, "trilha", B.ler(b.cfg, "trilha") + list(itens))


# ---------------------------------------------------------------- escolha
def test_escolhe_a_gravada_pelo_clima_genero_e_energia_e_so_entao_baixa(banco):
    _na_casa(banco, _codigo("batucada-digital", "tropical", 4))
    lista = armazem_b.trilhas(banco.cfg)
    assert len(lista) == 6 and not banco.pedidos                         # as 5 do banco aparecem e nada foi baixado
    t, av = B.escolher_da_direcao(lista, {"clima": "animado, brasileiro, samba", "curva": [4, 4]}, projeto="p1", recentes=[])
    assert t["id"] == "bm-samba-da-feira" and av == [] and not banco.pedidos
    t, av = AM.garantir(t, lista, None, cfg=banco.cfg, arm=banco.arm)
    assert av == [] and banco.pedidos == ["pasta com espaço/bm-samba-da-feira é.mp3"]
    assert t["chave"] == "biblioteca/trilhas/bm-samba-da-feira.wav" and banco.arm.existe(t["chave"])


def test_a_sintetizada_fica_na_reserva_mas_ganha_de_gravada_do_clima_errado(banco):
    cod = _codigo("saudade-boa", "emocional", 3)
    gravada = AM.ficha(banco.musicas[1])
    for semente in map(str, range(20)):                                  # nunca depende do sorteio
        assert B.escolher([cod, gravada], clima="emocional", energia=3, semente=semente)[0]["id"] == "bm-piano-de-casa"
        assert B.escolher([cod, AM.ficha(banco.musicas[3])], clima="emocional", energia=3, semente=semente)[0]["id"] == "saudade-boa"


def test_nao_repete_a_dos_ultimos_filmes_do_cliente(banco):
    """E conta TODAS as músicas do filme: a segunda (a da outra cena) voltava em todo filme do cliente (prova p3 da revisão)."""
    lista, dt = armazem_b.trilhas(banco.cfg), {"clima": "samba brasileiro"}
    edl = {"trilha": {"chave": AM.chave_de("bm-festa-na-loja"), "faixas": [{"chave": AM.chave_de("bm-festa-na-loja")},
                                                                         {"chave": AM.chave_de("bm-samba-da-feira")}]}}
    B.anotar_uso_do_edl(banco.cfg, cliente="Açougue", projeto="p_velho", versao="v1", edl=edl, trilhas=lista)
    assert B.recentes_do_cliente(banco.cfg, "Açougue") == ["bm-festa-na-loja", "bm-samba-da-feira"]
    assert B.escolher_da_direcao(lista, dt, cliente="Açougue", projeto="p_novo", cfg=banco.cfg)[0]["id"] == "bm-rede-na-varanda"
    # a entrega, que às vezes só sabe a principal, não apaga a segunda; e as duas contam no mês para os outros clientes
    B.anotar_entrega(banco.cfg, projeto="p_velho", versao="v1", edl={"trilha": {"chave": edl["trilha"]["chave"]}}, trilhas=lista, cliente="Açougue")
    assert set(B.usadas_em_entregas(banco.cfg)) == B.tocadas_em_entregas(banco.cfg) == {"bm-festa-na-loja", "bm-samba-da-feira"}


def test_leitura_do_material_completa_o_que_a_direcao_nao_disse(banco):
    sug = {"clima": "tropical", "genero": "forró com sanfona", "bpm": 112, "curva": [{"energia": 4.0}, {"energia": 4.4}]}
    assert AM.ler_pedido({"clima": "tropical"}, sug) == {"clima": "tropical", "genero": "latino", "energia": 4, "bpm": 112.0, "texto": "tropical"}
    # a direção foi para outro clima: a sugestão do material não puxa o gênero de volta
    p = AM.ler_pedido({"clima": "homenagem emocionante", "curva": [2, 2]}, sug)
    assert p["clima"] == "emocional" and p["genero"] is None and p["bpm"] is None and p["energia"] == 2
    p = AM.ler_pedido({"clima": "varejo, pop, 100 a 120 bpm, energia 4"})
    assert (p["clima"], p["genero"], p["energia"], p["bpm"]) == ("varejo", "pop", 4, 110.0)


def test_projetos_diferentes_nao_saem_todos_com_a_mesma_musica(monkeypatch):
    """Prova p2: «samba» deu a mesma faixa em 40 de 40 projetos. Entre as que servem de verdade, o projeto sorteia."""
    monkeypatch.setenv("EDITOR_BANCO_MUSICAS", "1")
    todas = [AM.ficha(m) for m in AM.catalogo()["musicas"].values()]
    for clima, genero in (("tropical, samba, 100 a 120 bpm, energia 4", "latino"), ("sax romântico", "romantico"), ("cômico, divertido", "comico")):
        saiu = [B.escolher_da_direcao(todas, {"clima": clima}, projeto=f"p{i}", recentes=[])[0] for i in range(40)]
        vezes = [sum(t["id"] == i for t in saiu) for i in {t["id"] for t in saiu}]
        assert len(vezes) >= 4 and max(vezes) <= 20 and {t["genero"] for t in saiu} == {genero}, clima


@pytest.mark.parametrize("texto", ["música calma para clínica", "relaxante", "bem tranquila", "calmo", "uma coisa serena"])
def test_calma_vira_clima(texto):
    assert B.clima_canonico(texto) == "lofi" and AM.ler_pedido({"clima": texto})["energia"] in (2, None)


def test_a_palavra_exata_do_pedido_vence_dentro_do_mesmo_genero(banco):
    reggae = {**AM.ficha(banco.musicas[0]), "id": "bm-reggae", "etiquetas": ["reggae"]}
    samba = {**reggae, "id": "bm-samba", "etiquetas": ["samba"]}
    for s in map(str, range(12)):
        assert B.escolher_da_direcao([reggae, samba], {"clima": "samba no churrasco"}, projeto=s, recentes=[])[0]["id"] == "bm-samba"
        assert B.escolher_da_direcao([reggae, samba], {"clima": "reggae de praia"}, projeto=s, recentes=[])[0]["id"] == "bm-reggae"


def _so_a_musica(b, dt, anterior=None, **kw):
    """O resolvedor só com a costura da música."""
    from motor.etapas.resolvedor import Resolvedor
    r = Resolvedor.__new__(Resolvedor)
    r.d, r.cat, r.trilhas, r.avisos, r.perfil, r.cliente, r.projeto = {"trilha": dt}, {}, armazem_b.trilhas(b.cfg), [], {}, "x", "p1"
    r.trilha_do_dono, r.exigir_ancora, r.m, r.musica_anterior, r.manter_musica, r._natal = False, False, {}, anterior, False, False
    for k, v in kw.items():
        setattr(r, k, v)
    return r


def test_conserto_e_ajuste_tocam_as_mesmas_musicas_da_versao_anterior(banco):
    """Prova p5: com ou sem id na direção, com a 2a faixa, com faixa que o dono retirou e com o banco desligado."""
    _na_casa(banco, _codigo("ciranda-nova", "tropical", 4))
    ant = {"chave": AM.chave_de("bm-guitarra-solta"), "faixas": [{"chave": AM.chave_de("bm-guitarra-solta")}, {"chave": AM.chave_de("bm-piano-de-casa")}]}
    for dt in ({"clima": "samba > pop"}, {"clima": "samba", "id": "bm-samba-da-feira"}, {"clima": "samba", "ids": ["ciranda-nova", "bm-festa-na-loja"]}):
        r = _so_a_musica(banco, dt, ant)
        assert r._trilha()["id"] == "bm-guitarra-solta" and r._ids_musica == ["bm-guitarra-solta", "bm-piano-de-casa"] and r.avisos == []
    B.retirar(banco.cfg, "trilha", "bm-guitarra-solta")
    assert _so_a_musica(banco, {"clima": "samba"}, ant)._trilha()["id"] == "bm-guitarra-solta"
    assert _so_a_musica(banco, {"clima": "samba", "id": "ciranda-nova"}, ant, trilha_do_dono=True)._trilha()["id"] == "ciranda-nova"   # o dono pediu
    assert _so_a_musica(banco, {"clima": "samba"}, None)._trilha()["id"] == "bm-samba-da-feira"                                        # filme novo
    # sem o EDL anterior à mão: o livro do projeto decide, mesmo com outro id na direção
    B.anotar_uso(banco.cfg, cliente="x", projeto="p1", versao="v1", trilha="ciranda-nova")
    assert _so_a_musica(banco, {"clima": "tropical", "id": "bm-samba-da-feira"}, None, manter_musica=True)._trilha()["id"] == "ciranda-nova"


@pytest.mark.parametrize("texto,mantem", [("a legenda está errada no começo", True), ("abaixa o volume da música", True),
                                          ("troca a música", False), ("quero uma música mais animada", False),
                                          ("coloca um sertanejo no fundo", False), ("bota um rock pesado", False), ("quero um sax romântico", False),
                                          ("não gostei dessa canção", False), ("essa batida tá chata, troca", False),
                                          ("tira a cena da batida de loja", True), ("coloca a imagem do churrasco na brasa", True),
                                          ("refaz do zero, tudo diferente", False), ("refaz do zero, mas mantém a música", True)])
def test_quando_a_correcao_fica_com_a_musica(texto, mantem):
    from motor.etapas import direcao as D
    edl = {"trilha": {"chave": "biblioteca/trilhas/bm-x.wav"}}
    assert (D.musica_do_filme({"reprovacao": texto}, edl) == edl["trilha"]) is mantem
    assert D.musica_do_filme({"corrigir_qa": True}, edl) == edl["trilha"] and D.musica_do_filme(None, None) is None


def test_filme_pronto_nao_troca_de_musica_num_ajuste(banco):
    _na_casa(banco, _codigo("ciranda-nova", "tropical", 4))
    B.anotar_uso(banco.cfg, cliente="x", projeto="p1", versao="v1", trilha="ciranda-nova")
    lista, dt = armazem_b.trilhas(banco.cfg), {"clima": "samba", "curva": [4]}
    assert B.escolher_da_direcao(lista, dt, projeto="p1", cfg=banco.cfg, manter=True)[0]["id"] == "ciranda-nova"
    assert B.escolher_da_direcao(lista, dt, projeto="p1", cfg=banco.cfg)[0]["id"] == "bm-samba-da-feira"      # direção nova escolhe de novo


# ---------------------------------------------------------------- chegada
def test_a_faixa_chega_nivelada_com_ficha_licenca_e_sem_o_silencio_do_comeco(banco):
    t = AM.trazer(banco.cfg, banco.arm, "bm-piano-de-casa")
    import soundfile as sf
    x, sr = sf.read(str(banco.arm.caminho_local(t["chave"])), dtype="float32", always_2d=True)
    assert sr == 48000 and x.shape[1] == 2 and abs(B.loudness(x, sr) + 14) < 1.0 and B.pico_real(x) <= -0.9
    assert B.inicio_som(x, sr) < 0.03 * sr                               # o meio segundo mudo saiu
    reg = B.ler(banco.cfg, "trilha")[0]
    assert reg == t and reg["bpm"] == 72.0 and reg["virada"] == 3.0 and reg["secoes"][1] == {"t0": 8, "t1": 16, "energia": 4}
    assert reg["licenca"]["tipo"] == "livre" and B.problema_licenca(reg["licenca"]) is None and reg["licenca"]["autor"] == "Autora"
    assert "bm-piano-de-casa" in reg["licenca"]["fonte"] and reg["origem_url"].startswith(BASE) and " " not in reg["origem_url"]
    assert [i["id"] for i in B.trilhas_validas(banco.cfg, banco.arm)[0]] == ["bm-piano-de-casa"]
    AM.trazer(banco.cfg, banco.arm, "bm-piano-de-casa")
    assert len(banco.pedidos) == 1 and len(B.ler(banco.cfg, "trilha")) == 1        # segunda vez não baixa nem duplica
    assert sum(i["id"] == "bm-piano-de-casa" for i in armazem_b.trilhas(banco.cfg)) == 1


def test_arquivo_trocado_na_origem_nunca_entra(banco):
    p = banco.web / banco.musicas[0]["caminho"]
    b = bytearray(p.read_bytes())
    b[-1] ^= 1
    p.write_bytes(bytes(b))
    with pytest.raises(AM.BancoFora, match="não é o que foi catalogado"):
        AM.trazer(banco.cfg, banco.arm, "bm-samba-da-feira")
    p.write_bytes(bytes(b) + b"x" * 400_000)
    with pytest.raises(AM.BancoFora, match="maior que o catalogado"):
        AM.trazer(banco.cfg, banco.arm, "bm-samba-da-feira")
    assert B.ler(banco.cfg, "trilha") == [] and not banco.arm.existe(AM.chave_de("bm-samba-da-feira"))


def test_so_abre_o_endereco_permitido(monkeypatch):
    for url in ("https://exemplo.com/a.mp3", "http://raw.githubusercontent.com/a.mp3", "https://raw.githubusercontent.com.exemplo.com/a", "file:///etc/passwd"):
        with pytest.raises(AM.BancoFora, match="fora do permitido"):
            AM._abrir(url)


def test_rede_caiu_vale_a_melhor_que_ja_esta_aqui_com_aviso(banco, monkeypatch):
    _na_casa(banco, _codigo("ciranda-nova", "tropical", 4), _codigo("arrancada", "energetico", 5))
    n = []

    def cai(url):
        n.append(url)
        raise OSError("sem rota")
    monkeypatch.setattr(AM, "_abrir", cai)
    lista = armazem_b.trilhas(banco.cfg)
    dt = {"clima": "samba", "curva": [4]}

    def escolher(xs):
        return B.escolher_da_direcao(xs, dt, projeto="p", recentes=[])
    for _ in range(3):
        t, av = AM.garantir(escolher(lista)[0], lista, escolher, cfg=banco.cfg, arm=banco.arm)
        assert t["id"] == "ciranda-nova" and "não chegou ao servidor" in av[0] and "ciranda-nova" in av[0]
    assert len(n) == 1                                                   # não insiste na rede a cada passada do resolvedor
    t, av = AM.garantir(AM.ficha(banco.musicas[0]), [AM.ficha(banco.musicas[0])], escolher, cfg=banco.cfg, arm=banco.arm)
    assert t is None and "sem música" in av[0]                           # servidor vazio: o filme sai mesmo assim


# ---------------------------------------------------------------- espaço
def _envelhecer(b, dias=90):
    itens = B.ler(b.cfg, "trilha")
    for i in itens:
        i["baixada_em"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - dias * 86400))
    B._gravar(b.cfg, "trilha", itens)


def _sem_rede(url):
    raise AssertionError("não podia usar a rede")


def test_filme_entregue_remonta_sem_rede_depois_que_o_audio_saiu(banco, monkeypatch):
    """Prova p4: o WAV sai por espaço, o mp3 de música entregue nunca; a remontagem reconverte sem internet, com o banco desligado e
    mesmo com a faixa retirada pelo dono. O áudio volta igual."""
    from motor.etapas.montagem.comum import Fontes
    ids = ["bm-samba-da-feira", "bm-piano-de-casa"]
    for i in ids:
        AM.trazer(banco.cfg, banco.arm, i)
    antes = banco.arm.caminho_local(AM.chave_de(ids[0])).read_bytes()
    _envelhecer(banco)
    B.anotar_uso(banco.cfg, cliente="a", projeto="p1", versao="v1", trilha="bm-festa-na-loja", faixas=[ids[0]], entregue=True, em="2026-01-05T00:00:00Z")
    monkeypatch.setattr(AM, "_teto", lambda: 0)
    with pytest.raises(AM.BancoFora, match="sem espaço"):
        AM.abrir_espaco(banco.cfg, banco.arm, 1)
    assert not any(banco.arm.existe(AM.chave_de(i)) for i in ids)                        # os dois WAVs saíram
    assert banco.arm.existe(AM.chave_mp3(ids[0])) and not banco.arm.existe(AM.chave_mp3(ids[1]))   # entregue (mesmo como 2a faixa) guarda o mp3
    assert [t["id"] for t in B.ler(banco.cfg, "trilha")] == [ids[0]]
    monkeypatch.setattr(AM, "_abrir", _sem_rede)
    monkeypatch.setenv("EDITOR_BANCO_MUSICAS", "0")
    B.retirar(banco.cfg, "trilha", ids[0])
    p = Fontes({"fontes": {}}, banco.arm).arquivo_qualquer(AM.chave_de(ids[0]))
    assert p.read_bytes() == antes
    assert B.ler(banco.cfg, "trilha")[0]["ativo"] is False                               # voltou para o filme, continua fora da escolha


def test_limpeza_so_mexe_no_que_e_do_banco_e_nao_no_que_esta_sendo_montado(banco, monkeypatch):
    casa = {**_codigo("ciranda-nova", "tropical", 4), "bytes_wav": 10 ** 9, "baixada_em": "2020-01-01T00:00:00Z"}
    _na_casa(banco, casa)
    for m in banco.musicas[:4]:
        AM.trazer(banco.cfg, banco.arm, m["id"])
    _envelhecer(banco)
    B.retirar(banco.cfg, "trilha", "bm-samba-da-feira")                                  # retirada pelo dono: não entra na conta
    assert AM.de_volta(AM.chave_de("bm-piano-de-casa"), banco.arm)                        # uma remontagem está lendo esta agora
    monkeypatch.setattr(AM, "_teto", lambda: 0)
    with pytest.raises(AM.BancoFora):
        AM.abrir_espaco(banco.cfg, banco.arm, 1)
    ficou = {i["id"] for i in B.ler(banco.cfg, "trilha") if banco.arm.existe(i["chave"])}
    assert ficou == {"ciranda-nova", "bm-samba-da-feira", "bm-piano-de-casa"}


def test_pacote_editavel_leva_a_musica_que_tinha_saido(banco, monkeypatch):
    import sqlite3

    from motor.api import editavel
    monkeypatch.setattr(editavel.config, "carregar", lambda: banco.cfg)
    ch = AM.chave_de("bm-samba-da-feira")
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE arquivos (projeto, chave, nome)")
    con.row_factory = sqlite3.Row
    out = editavel.resolver_midias(con, banco.arm, "p1", "v1", [{"tipo": "trilha", "nome": "música", "no_pacote": "Midia/m.wav", "chave": ch}])
    assert out[0]["incluido"] and out[0]["bytes"] > 8_000_000
    assert editavel._chave_ok("p1", "trilha", "biblioteca/trilhas/bm-inventada.wav") is None


def test_quem_monta_com_o_armazem_da_direcao_tambem_recupera_a_musica(banco):
    """Prova p4 (5): o ajuste e o pré-voo passavam um armazenamento de mentira, só com caminho_local, e a música nunca voltava."""
    from motor.etapas.montagem.comum import Fontes
    arm = armazem_b.Armazem(dados=banco.cfg.dados)
    assert Fontes({"fontes": {}}, arm).arquivo_qualquer(AM.chave_de("bm-samba-da-feira")).exists()

    class SoCaminho:
        caminho_local = staticmethod(banco.arm.caminho_local)
    assert Fontes({"fontes": {}}, SoCaminho()).arquivo_qualquer(AM.chave_de("bm-piano-de-casa")).exists()


def test_disco_cheio_nao_deixa_nada_para_tras(banco, monkeypatch):
    """Prova p7: cheio ao gravar a ficha ou o WAV."""
    cheio = OSError(28, "No space left")

    def g(*a):
        raise cheio
    with monkeypatch.context() as mp:
        mp.setattr(B, "_gravar", g)
        with pytest.raises(AM.BancoFora):
            AM.trazer(banco.cfg, banco.arm, "bm-samba-da-feira")
    orig = banco.arm.gravar
    with monkeypatch.context() as mp:
        mp.setattr(banco.arm, "gravar", lambda ch, o, mover=False: g() if ch.endswith(".wav") else orig(ch, o, mover=mover))
        with pytest.raises(AM.BancoFora):
            AM.trazer(banco.cfg, banco.arm, "bm-samba-da-feira")
    raiz = pathlib.Path(banco.cfg.dados)
    assert [p for p in raiz.rglob("*") if p.is_file() and p.suffix in (".wav", ".mp3", ".tmp")] == [] and B.ler(banco.cfg, "trilha") == []
    assert AM.trazer(banco.cfg, banco.arm, "bm-samba-da-feira")["id"] == "bm-samba-da-feira"      # sobrou espaço: entra normal
    assert list((raiz / "tmp").iterdir()) == []


def test_rede_que_pinga_respeita_o_prazo_total(banco, monkeypatch):
    """Prova p1: 1 byte por vez dentro do tempo do soquete segurava a vez de todo mundo sem limite."""
    class Pinga(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "5000000")
            self.end_headers()
            try:
                for _ in range(100):
                    self.wfile.write(b"x")
                    self.wfile.flush()
                    time.sleep(0.1)
            except OSError:
                pass

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pinga)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(AM, "_abrir", lambda url: urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
        f"http://127.0.0.1:{srv.server_port}/x", timeout=1))
    monkeypatch.setattr(AM, "TEMPO_TOTAL_S", 1.0)
    fora = []

    def outra():                                                 # quem espera a vez também tem prazo
        t1 = time.monotonic()
        try:
            AM.trazer(banco.cfg, banco.arm, "bm-piano-de-casa", prazo_s=0.4)
        except AM.BancoFora as e:
            fora.append((str(e), time.monotonic() - t1))
    th = threading.Timer(0.2, outra)
    th.start()
    t0 = time.monotonic()
    with pytest.raises(AM.BancoFora):
        AM.trazer(banco.cfg, banco.arm, "bm-samba-da-feira")
    assert time.monotonic() - t0 < 2.0
    th.join()
    assert fora[0][0] == "outra música está chegando agora" and fora[0][1] < 1.0
    srv.shutdown()


def test_dois_processos_gravam_o_indice_sem_se_atropelar(banco, monkeypatch):
    """Prova p6: a API retira uma trilha enquanto o worker está entre ler e gravar o índice. As duas mudanças ficam."""
    import sys
    _na_casa(banco, _codigo("do-dono", "tropical", 4))
    orig, filhos = B._gravar, []
    cod = ("import sys,types,pathlib;from motor import biblioteca as B;"
           "print(B.retirar(types.SimpleNamespace(dados=pathlib.Path(sys.argv[1])),'trilha','do-dono'))")

    def lento(cfg, tipo, itens):
        filhos.append(subprocess.Popen([sys.executable, "-c", cod, str(cfg.dados)], cwd=pathlib.Path(B.__file__).parents[1], stdout=subprocess.PIPE))
        time.sleep(1.5)                                          # tempo de sobra para o outro processo chegar na trava
        assert filhos[0].poll() is None                          # e ele está esperando, não gravando por baixo
        orig(cfg, tipo, itens)
    monkeypatch.setattr(B, "_gravar", lento)
    AM.trazer(banco.cfg, banco.arm, "bm-samba-da-feira")
    assert filhos[0].communicate(timeout=30)[0].strip() == b"True"
    por = {t["id"]: t for t in B.ler(banco.cfg, "trilha")}
    assert por["do-dono"]["ativo"] is False and "bm-samba-da-feira" in por


def test_trava_da_biblioteca_tem_prazo_e_e_reentrante(banco):
    with B.trava(banco.cfg), B.trava(banco.cfg):
        r = []

        def outro():
            try:
                with B.trava(banco.cfg, 0.2):
                    r.append("entrou")
            except B.BibliotecaOcupada:
                r.append("ocupada")
        th = threading.Thread(target=outro)
        th.start()
        th.join()
    assert r == ["ocupada"]
    with B.trava(banco.cfg, 0.2):
        pass


def test_retirada_pelo_dono_nao_volta_pelo_banco(banco):
    AM.trazer(banco.cfg, banco.arm, "bm-festa-na-loja")
    B.retirar(banco.cfg, "trilha", "bm-festa-na-loja")
    assert "bm-festa-na-loja" not in {t["id"] for t in armazem_b.trilhas(banco.cfg)}
    with pytest.raises(AM.BancoFora, match="retirada"):
        AM.trazer(banco.cfg, banco.arm, "bm-festa-na-loja")


def test_desligado_volta_ao_acervo_de_antes(banco, monkeypatch):
    _na_casa(banco, _codigo("ciranda-nova", "tropical", 4))
    monkeypatch.setenv("EDITOR_BANCO_MUSICAS", "0")
    assert [t["id"] for t in armazem_b.trilhas(banco.cfg)] == ["ciranda-nova"]
    # prova p8: a escolha desligada é a de antes, conta por conta (clima 1,6/1,2, energia 0,6 por nível, 0,35 de sorteio)
    casa = [_codigo(f"casa-{i}", "tropical", e, b) for i, (e, b) in enumerate([(2, 90), (4, 128), (4, 105), (5, 140)])]
    casa[1]["genero"], casa[1]["etiquetas"] = "latino", ["samba"]
    for clima, curva in (("tropical, energia 2", None), ("tropical, samba, 100 a 110 bpm", [4, 4]), ("tropical > rock", [2])):
        for p in map(str, range(30)):
            e = B._energia_alvo({"curva": curva})
            alvo = B.clima_canonico(clima)
            esperado = min(casa, key=lambda t: (0.0 if B.clima_canonico(t["clima"]) == alvo else 1.6) + (0.6 * abs(t["energia"] - e) if e else 0)
                           + 0.35 * B._sorteio(p, t["id"]))
            assert B.escolher_da_direcao(casa, {"clima": clima, "curva": curva}, projeto=p, recentes=[])[0]["id"] == esperado["id"]
    AM_item = {**AM.ficha(banco.musicas[0]), "no_servidor": True}
    _na_casa(banco, AM_item)
    assert [t["id"] for t in armazem_b.trilhas(banco.cfg)] == ["ciranda-nova"]             # nem a do banco que já estava baixada
    assert AM.sequencia(casa[0], casa, {"clima": "a > b"}, None) == ([], [])
    assert AM.para_catalogo(armazem_b.trilhas(banco.cfg), "p") == (armazem_b.trilhas(banco.cfg), None)


# ---------------------------------------------------------------- de ponta a ponta: catálogo -> direção -> EDL -> montagem
def test_filme_inteiro_com_musica_do_banco_do_catalogo_a_mixagem(banco, monkeypatch):
    """Catálogo -> direção sem id, dois climas -> resolvedor de verdade -> EDL válido -> a música montada sai com som do começo ao fim."""
    import validar
    from b_sintetico import analise, direcao

    from motor.etapas import resolvedor
    from motor.etapas.montagem import trilha as TR
    from motor.etapas.montagem.comum import SR, Fontes
    from motor.memoria.loja import Loja
    an, loja = analise(), Loja()
    lista = armazem_b.trilhas(banco.cfg)
    cat, txt = catalogo.montar([an], {"texto": "reel do açougue"}, "p_t", trilhas=lista)
    validar.validar("catalogo", cat)
    assert "bm-samba-da-feira" in txt and not banco.pedidos
    d = direcao()
    d["trilha"] = {"id": None, "clima": "animado, brasileiro > varejo, pop", "curva": [4, 4], "troca_em": ["B2"]}
    assert validar.erros("direcao", d) == []
    edl = resolvedor.resolver(d, cat, [an], loja.modelo("evento-reel"), lista, vocabulario=loja.vocabulario(), exigir_ancora=False)
    assert validar.erros("edl", edl) == [] and edl["origem"]["musica"]["id"] == "bm-samba-da-feira"
    fx = edl["trilha"]["faixas"]
    assert [f["id"] for f in fx] == ["bm-samba-da-feira", "bm-festa-na-loja"] and len(banco.pedidos) == 2
    f = Fontes(edl, banco.arm)
    y, _ = TR.montar_trilha(edl, f.arquivo_qualquer(edl["trilha"]["chave"]), {x["chave"]: f.arquivo_qualquer(x["chave"]) for x in fx})
    meio = y[int(0.5 * SR):int((edl["duracao"] - 2.5) * SR)]
    nivel = [float(np.sqrt((meio[i:i + SR // 4] ** 2).mean())) for i in range(0, len(meio) - SR // 4, SR // 4)]
    assert min(nivel) > 0.02 and abs(len(y) / SR - edl["duracao"]) < 0.01
    # o conserto do mesmo filme, com o diretor escrevendo outra música: as mesmas duas faixas nos mesmos pontos (prova p5)
    d2 = copy.deepcopy(d)
    d2["trilha"] = {"id": "bm-guitarra-solta", "clima": "rock", "curva": [5, 5], "troca_em": ["B2"]}
    de_novo = resolvedor.resolver(d2, cat, [an], loja.modelo("evento-reel"), armazem_b.trilhas(banco.cfg), vocabulario=loja.vocabulario(),
                                  exigir_ancora=False, musica_anterior=edl["trilha"], manter_musica=False)
    assert de_novo["trilha"]["faixas"] == fx and len(banco.pedidos) == 2


def test_resolvedor_escolhe_baixa_e_grava_no_edl(banco, monkeypatch):
    from motor.etapas.resolvedor import Resolvedor
    _na_casa(banco, _codigo("batucada-digital", "tropical", 4))
    r = Resolvedor.__new__(Resolvedor)                                   # só a costura da música: o resto do resolvedor tem teste próprio
    r.d, r.cat = {"trilha": {"id": None, "clima": "açougue, animado, brasileiro", "curva": [4, 4]}}, {}
    r.trilhas, r.avisos, r.perfil, r.cliente, r.projeto = armazem_b.trilhas(banco.cfg), [], {}, "Açougue", "p_z"
    r.trilha_do_dono, r.exigir_ancora, r.m = False, True, {"trilha": {"ganho_db": -14}}
    t = r._trilha()
    assert t["id"] == "bm-samba-da-feira" and r.avisos == []
    edl = {"trilha": r._trilha_edl(t, {"duracao": 5.0, "blocos": [], "fecho_t": 4.0}), "duracao": 5.0}
    edl = r._emendar_musicas(edl)
    assert edl["trilha"]["chave"] == "biblioteca/trilhas/bm-samba-da-feira.wav" and edl["trilha"]["bpm"] == 110.0
    assert edl["origem"]["musica"]["autor"] == "Autora" and "tropical, latino, energia 4" in edl["origem"]["musica"]["porque"]
    from motor.etapas.montagem.comum import Fontes
    assert Fontes(edl, banco.arm).arquivo_qualquer(edl["trilha"]["chave"]).stat().st_size > 8_000_000
    from motor.api import editavel
    monkeypatch.setattr(editavel.config, "carregar", lambda: banco.cfg)
    assert edl["trilha"]["chave"] in editavel.trilhas_conhecidas()       # o pacote editável leva a música
    assert B.anotar_uso_do_edl(banco.cfg, cliente="Açougue", projeto="p_z", versao="v1", edl=edl, trilhas=r.trilhas) == "bm-samba-da-feira"


def test_duas_musicas_do_banco_em_sequencia_vem_as_duas(banco):
    from motor.etapas.resolvedor import Resolvedor
    r = Resolvedor.__new__(Resolvedor)
    r.d = {"trilha": {"clima": "samba", "ids": ["bm-samba-da-feira", "bm-festa-na-loja"]}}
    r.cat, r.trilhas, r.avisos, r.perfil, r.cliente, r.projeto = {}, armazem_b.trilhas(banco.cfg), [], {}, None, "p"
    r.trilha_do_dono, r.exigir_ancora, r.m = False, True, {}
    t = r._trilha()
    r._emendar_musicas({"trilha": r._trilha_edl(t, {"duracao": 5.0, "blocos": [], "fecho_t": 4.0}), "duracao": 5.0})
    assert banco.arm.existe(AM.chave_de("bm-samba-da-feira")) and banco.arm.existe(AM.chave_de("bm-festa-na-loja"))


def test_tres_climas_viram_tres_musicas_que_emendam(banco):
    """«samba > pop > rock»: cada cena com a sua; entre as que servem, a do andamento e tom da anterior."""
    base = [t for t in armazem_b.trilhas(banco.cfg) if t["id"] in ("bm-samba-da-feira", "bm-guitarra-solta")]
    longe = {**_codigo("pop-longe", "varejo", 4, 137.0), "genero": "pop", "tom": "fá# maior", "licenca": {"tipo": "livre"}}
    perto = {**longe, "id": "pop-perto", "bpm": 112.0, "tom": "dó maior"}
    dt = {"clima": "samba > varejo, pop > rock", "curva": [4]}
    for semente in map(str, range(12)):
        def escolher(lista, d, semente=semente):
            return B.escolher_da_direcao(lista, d, projeto=semente, recentes=[])
        t, _ = escolher(base + [longe, perto], dt)
        assert t["id"] == "bm-samba-da-feira"
        outras, _ = AM.sequencia(t, base + [longe, perto], dt, escolher)
        assert [x["id"] for x in outras] == ["pop-perto", "bm-guitarra-solta"]
    assert AM.sequencia(t, base, {"clima": "samba"}, escolher) == ([], [])


def test_natalina_so_toca_quando_pedem(banco):
    """Prova p2/p3: nem nos exemplos com id que o diretor lê, nem pelo id que ele escolheu, sem alguém falar em Natal."""
    banco.musicas[2]["genero"] = "natal"
    AM.ARQ.write_text(json.dumps({"versao": "t", "base": BASE, "licenca": LIC, "musicas": banco.musicas}), encoding="utf-8")
    AM._catalogo.cache_clear()
    todas = AM.juntar([])
    for p in map(str, range(20)):
        assert "natal" not in {t["genero"] for t in AM.para_catalogo(todas, p)[0]} and "natal" not in AM.para_catalogo(todas, p)[1]
    assert "natal" in {t["genero"] for t in AM.para_catalogo(todas, "p", natal=True)[0]}
    dt = {"id": "bm-festa-na-loja", "clima": "varejo alegre"}
    t, av = B.escolher_da_direcao(todas, dt, projeto="p", recentes=[])
    assert t["genero"] != "natal" and "é de Natal" in av[0]
    assert B.escolher_da_direcao(todas, dt, projeto="p", recentes=[], natal=True)[0]["genero"] == "natal"
    assert B.escolher_da_direcao(todas, dt, projeto="p", recentes=[], respeitar_pedida=True)[0]["genero"] == "natal"      # o dono pelo nome
    r = _so_a_musica(banco, {"clima": "rock", "ids": ["bm-guitarra-solta", "bm-festa-na-loja"]})
    r._trilha()
    assert r._ids_musica == ["bm-guitarra-solta"] and "é de Natal" in r.avisos[-1]
    assert AM.fala_de_natal("ceia de Natal") and AM.fala_de_natal("clima natalino") and not AM.fala_de_natal("nossa loja em Natal/RN", None)
    natal = {**AM.ficha(banco.musicas[2]), "id": "bm-sininho", "genero": "natal"}
    lista = [natal, AM.ficha(banco.musicas[4])]
    assert B.escolher_da_direcao(lista, {"clima": "varejo alegre"}, projeto="p", recentes=[])[0]["id"] == "bm-rede-na-varanda"
    assert B.escolher_da_direcao(lista, {"clima": "varejo, natalino"}, projeto="p", recentes=[])[0]["id"] == "bm-sininho"


# ---------------------------------------------------------------- o que o diretor lê e o arquivo de verdade
def test_o_arquivo_do_banco_e_so_metadado_e_cobre_os_climas(monkeypatch):
    monkeypatch.setenv("EDITOR_BANCO_MUSICAS", "1")
    ms = list(AM.catalogo()["musicas"].values())
    assert AM.ARQ.stat().st_size < 600_000 and 250 <= len(ms) <= 400
    assert len({m["sha256"] for m in ms}) == len(ms) == len({m["caminho"] for m in ms})
    por = {c: sum(m["clima"] == c for m in ms) for c in B.CLIMAS_CANONICOS}
    assert min(por.values()) >= 12, por                                  # nenhum clima da casa sem opção
    autores = {"HoliznaCC0", "Komiku", "Monplaisir", "Loyalty Freak Music", "John Bartmann", "TRG Banks", "Soft and Furious", "FreePD"}
    for m in ms:
        assert m["autor"] in autores and B.ID_OK.match(m["id"]) and m["genero"] in AM.GENEROS and 1 <= m["energia"] <= 5
        assert 40 <= m["dur"] <= 480 and len(m["sha256"]) == 64 and m["bytes"] < 25_000_000
        f = AM.ficha(m)
        d = f["licenca"]["declaracao_url"]                               # a página do próprio artista ou site que declara o domínio público
        assert d == "https://freepd.com/" if m["autor"] == "FreePD" else d.startswith("https://freemusicarchive.org/music/") and len(d) > 45
        assert B.problema_licenca(f["licenca"]) is None and f["origem_url"].startswith("https://raw.githubusercontent.com/SoundSafari/")


def test_o_texto_do_diretor_nao_explode(dados, monkeypatch):
    """O catálogo com o banco inteiro cabe em ~1.500 tokens de música e passa no schema."""
    import validar
    monkeypatch.setenv("EDITOR_BANCO_MUSICAS", "1")
    p = pathlib.Path(__file__).resolve().parents[3] / "packages" / "schemas" / "exemplos" / "analise.json"
    an = json.loads(p.read_text(encoding="utf-8"))
    casa = [_codigo("ciranda-nova", "tropical", 4)]
    com = AM.juntar(casa)
    cat, txt = catalogo.montar([an], {"texto": "reel"}, "p_a", trilhas=com)
    sem = catalogo.montar([an], {"texto": "reel"}, "p_a", trilhas=[])[1]
    validar.validar("catalogo", cat)
    assert (len(txt) - len(sem)) / 4 < 1900 and len(cat["trilhas"]) <= 24
    assert "ciranda-nova" not in txt and "trilha.clima" in txt and "tropical" in cat["banco_musicas"]
    ids = {t["id"] for t in cat["trilhas"]}
    assert ids != {t["id"] for t in catalogo.montar([an], {}, "p_b", trilhas=com)[0]["trilhas"]}      # os exemplos variam por projeto


def test_trilha_da_casa_sem_audio_ou_sem_licenca_nao_volta_no_conserto(banco, monkeypatch):
    """22/12 (revisão): restauro de backup leva as fichas e não o áudio; o conserto escolhia a que não existe e o filme não saía."""
    _na_casa(banco, _codigo("casa-x", "varejo", 4), _codigo("casa-y", "varejo", 4))
    monkeypatch.setattr(AM, "_arm", lambda cfg: banco.arm)
    casa = B.ler(banco.cfg, "trilha")[0]
    assert AM.ficha_da_chave(casa["chave"], banco.cfg)["id"] == casa["id"]
    audio = banco.arm.caminho_local(casa["chave"])
    guardado = pathlib.Path(audio).read_bytes()
    pathlib.Path(audio).unlink()
    assert AM.ficha_da_chave(casa["chave"], banco.cfg) is None
    s = _so_a_musica(banco, {"clima": casa["clima"]}, {"chave": casa["chave"]})
    t = s._trilha()
    assert (t or {}).get("chave") != casa["chave"] and any("versão anterior" in a for a in s.avisos)
    pathlib.Path(audio).write_bytes(guardado)
    B._gravar(banco.cfg, "trilha", [{**t, "licenca": None} if t["id"] == casa["id"] else t for t in B.ler(banco.cfg, "trilha")])
    assert AM.ficha_da_chave(casa["chave"], banco.cfg) is None


def test_filme_pronto_volta_a_tocar_com_o_disco_no_minimo_da_montagem(banco, monkeypatch):
    import collections
    U = collections.namedtuple("U", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda p: U(10 << 30, 0, 1650 << 20))
    monkeypatch.setattr(AM, "FOLGA_LIVRE", 1700 << 20)
    AM.abrir_espaco(banco.cfg, banco.arm, 30 << 20, teto=False)
    with pytest.raises(AM.BancoFora):
        AM.abrir_espaco(banco.cfg, banco.arm, 30 << 20)


def test_filme_pronto_ainda_limpa_mirando_a_folga_cheia(banco, monkeypatch):
    """22/12 (revisão): com a folga menor decidindo a limpeza, sobrava música parada no disco e a montagem morria sem espaço."""
    import collections
    ids = ["bm-samba-da-feira", "bm-piano-de-casa"]
    for i in ids:
        AM.trazer(banco.cfg, banco.arm, i)
    _envelhecer(banco)
    U = collections.namedtuple("U", "total used free")
    monkeypatch.setattr(AM, "FOLGA_LIVRE", 1700 << 20)
    monkeypatch.setattr(shutil, "disk_usage", lambda p: U(10 << 30, 0, 900 << 20))
    AM.abrir_espaco(banco.cfg, banco.arm, 30 << 20, teto=False)             # 900 MB livres: não recusa, mas tira o que está parado
    assert not any(banco.arm.existe(AM.chave_de(i)) for i in ids)
    monkeypatch.setattr(shutil, "disk_usage", lambda p: U(10 << 30, 0, 100 << 20))
    with pytest.raises(AM.BancoFora):                                       # sem disco de verdade: recusa até a do filme pronto
        AM.abrir_espaco(banco.cfg, banco.arm, 30 << 20, teto=False)


@pytest.mark.parametrize("texto, fala", [
    ("a logo da Eletrônica Silva está errada", False), ("troca a logo da Eletrônica Silva", False), ("o samba da vitrine está escuro", False),
    ("o piano de cauda da loja ficou cortado", False), ("coloca um sertanejo no fundo", True), ("troca por um samba", True), ("que tal um forró?", True),
    ("coloca a Eletrônica Silva no final", False), ("quero o samba da vitrine mais claro", False), ("mudar o piano de lugar", False),
    ("por piano na lista de produtos", False), ("coloca um brega funk", True), ("coloca um bom sertanejo", True), ("coloca um ritmo de forró", True),
    ("troca o fundo para forró", True), ("queria que fosse um samba", True), ("põe só piano", True), ("coloca eletrônica no fundo", True), ("quero eletrônica", True),
    ("não gostei dessa batida", True), ("um piano no fundo ficaria bom", True)])
def test_genero_so_e_musica_quando_mandam_por_ou_trocar(texto, fala):
    from motor import pedido
    assert pedido.fala_da_musica(texto) is fala


def test_trilha_da_casa_com_nome_de_uma_letra_volta(banco, monkeypatch):
    monkeypatch.setattr(AM, "_arm", lambda cfg: banco.arm)
    _na_casa(banco, _codigo("x", "varejo", 4))
    assert AM.ficha_da_chave("biblioteca/trilhas/x.wav", banco.cfg)["id"] == "x"
