"""Onda 2 (15/12), frente da música: acervo grande e com ficha (item crítico 6 da releitura).

Antes: a biblioteca no ar tinha UMA trilha, ela tocava em 100% dos filmes e a trilha pedida que não existia virava a primeira
da lista sem ninguém saber. Estes testes provam: ficha medida por análise de áudio, escolha por clima e energia, sem repetir
a trilha dos últimos filmes do mesmo cliente, aviso (nunca troca silenciosa), recusa explicada quando não há alternativa,
compositor por código que passa na escuta, catalogação e subida idempotentes, e o gasto da fal conferido antes. Sem rede."""
import json
import pathlib

import numpy as np
import pytest

from motor import biblioteca as B
from motor import config

SR = 48000


def _t(tid, clima, energia, **kw):
    return {"id": tid, "titulo": tid, "clima": clima, "energia": energia, "bpm": 120.0, "fase": 0.0, "dur": 60.0,
            "chave": f"biblioteca/trilhas/{tid}.wav", **kw}


ACERVO = [_t("70-abas", None, None), _t("carrinho-cheio", "varejo", 4), _t("oferta-relampago", "varejo", 5),
          _t("sacola-feliz", "varejo", 4), _t("cafe-das-sete", "lofi", 2), _t("pulso-neon", "energetico", 5),
          _t("carta-aberta", "emocional", 2), _t("horizonte", "cinematografico", 4)]


# ---------------------------------------------------------------- clima e escolha
def test_clima_canonico_le_texto_livre_do_diretor():
    assert B.clima_canonico("Oferta de supermercado, alegre") == "varejo"
    assert B.clima_canonico("bastidor calmo, café") == "lofi"
    assert B.clima_canonico("épico, trailer") == "cinematografico"
    assert B.clima_canonico("samba de verão") == "tropical"
    assert B.clima_canonico("energia") == "energetico"
    assert B.clima_canonico("") is None and B.clima_canonico("xyz") is None


def test_escolhe_pelo_clima_e_pela_energia_nao_pela_primeira_da_lista():
    t, av = B.escolher(ACERVO, clima="oferta do supermercado", energia=5)
    assert t["id"] == "oferta-relampago" and av == []
    t, _ = B.escolher(ACERVO, clima="bastidor calmo", energia=2)
    assert t["id"] == "cafe-das-sete"
    t, _ = B.escolher(ACERVO, clima="emoção, depoimento", energia=2)
    assert t["id"] == "carta-aberta"
    # o resolvedor antigo devolvia trilhas[0] ("70-abas") sempre que a direção não trazia id: aqui nunca é ela por acaso
    escolhas = {B.escolher(ACERVO, clima=c, energia=e)[0]["id"] for c, e in (("varejo", 4), ("lofi", 2), ("energia", 5), ("epico", 4))}
    assert "70-abas" not in escolhas and len(escolhas) == 4


def test_mesmo_clima_varia_de_projeto_para_projeto():
    """Desempate pela semente (o projeto): dois filmes de varejo E4 não saem sempre com a mesma trilha."""
    vistas = {B.escolher(ACERVO, clima="varejo", energia=4, semente=f"p_{i:04d}")[0]["id"] for i in range(30)}
    assert vistas == {"carrinho-cheio", "sacola-feliz"}


def test_nao_repete_a_trilha_dos_ultimos_filmes_do_cliente():
    rec = ["carrinho-cheio", "sacola-feliz"]
    t, av = B.escolher(ACERVO, clima="varejo", energia=4, recentes=rec)
    assert t["id"] == "oferta-relampago" and av == []
    # o diretor pediu pelo nome uma que acabou de tocar: troca pela do mesmo clima, COM aviso
    t, av = B.escolher(ACERVO, pedida="carrinho-cheio", clima="varejo", recentes=rec)
    assert t["id"] == "oferta-relampago" and "carrinho-cheio tocou num dos últimos filmes" in av[0]
    # pedido do dono pelo nome (troca escolhida na tela) é respeitado, mas avisa
    t, av = B.escolher(ACERVO, pedida="carrinho-cheio", recentes=rec, respeitar_pedida=True)
    assert t["id"] == "carrinho-cheio" and "mantida porque foi pedida pelo nome" in av[0]
    # todas já tocaram: repete a mais antiga e diz
    t, av = B.escolher(ACERVO[1:3], clima="varejo", recentes=["carrinho-cheio", "oferta-relampago"])
    assert t["id"] == "oferta-relampago" and "repeti a mais antiga" in av[-1]


def test_trilha_pedida_que_nao_existe_vira_aviso_nunca_troca_silenciosa():
    t, av = B.escolher(ACERVO, pedida="trilha-fantasma", clima="lofi", energia=2)
    assert t["id"] == "cafe-das-sete"
    assert av and "trilha-fantasma não está no acervo" in av[0] and "cafe-das-sete" in av[0]
    t, av = B.escolher([], pedida="trilha-fantasma")
    assert t is None and "acervo está vazio" in av[0]


def test_sem_clima_livre_avisa_que_usou_a_mais_proxima():
    t, av = B.escolher([x for x in ACERVO if x.get("clima") != "urbano"], clima="trap urbano", energia=4)
    assert t is not None and any("não há trilha de clima urbano" in a for a in av)


def test_sugerir_troca_nunca_devolve_a_atual_e_recusa_explicada_sem_alternativa():
    t, motivo = B.sugerir_troca(ACERVO, "carrinho-cheio", clima="varejo", energia=4, recentes=["sacola-feliz"])
    assert t["id"] == "oferta-relampago" and motivo.startswith("troquei por oferta-relampago")
    t, motivo = B.sugerir_troca([ACERVO[1]], "carrinho-cheio")
    assert t is None and motivo.startswith("não troco") and "1 trilha" in motivo


# ---------------------------------------------------------------- livro de uso
def test_livro_de_uso_lembra_os_ultimos_filmes_do_cliente(dados):
    cfg = config.carregar()
    for p, tr in (("p_a", "carrinho-cheio"), ("p_b", "sacola-feliz"), ("p_c", "pulso-neon"), ("p_d", "horizonte")):
        B.anotar_uso(cfg, cliente="Super Kal", projeto=p, versao="v1", trilha=tr)
    B.anotar_uso(cfg, cliente="super-kal", projeto="p_d", versao="v2", trilha="oferta-relampago")     # a última versão vale
    B.anotar_uso(cfg, cliente="Loja de Motos", projeto="p_x", versao="v1", trilha="cafe-das-sete")
    assert B.recentes_do_cliente(cfg, "super_kal") == ["oferta-relampago", "pulso-neon", "sacola-feliz"]
    assert B.recentes_do_cliente(cfg, "Super Kal", fora_projeto="p_d") == ["pulso-neon", "sacola-feliz", "carrinho-cheio"]
    assert B.recentes_do_cliente(cfg, "Loja de Motos") == ["cafe-das-sete"] and B.recentes_do_cliente(cfg, None) == []
    # o que o resolvedor chama: lê clima e curva da direção e o livro do cliente
    t, av = B.escolher_da_direcao(ACERVO, {"clima": "varejo", "curva": [3, 4, 5, 3]}, cliente="Super Kal", projeto="p_novo", cfg=cfg)
    assert t["id"] == "carrinho-cheio" and av == []          # oferta-relampago e sacola-feliz tocaram nos 3 últimos
    t, av = B.escolher_da_direcao(ACERVO, {"clima": "varejo", "id": "nao-existe"}, cliente="Super Kal", projeto="p_novo", cfg=cfg)
    assert "nao-existe não está no acervo" in av[0]


# ---------------------------------------------------------------- escuta (análise de áudio)
def _tom(f=220.0, dur=30.0, amp=0.3):
    t = np.arange(int(dur * SR)) / SR
    x = amp * np.sin(2 * np.pi * f * t) * (0.6 + 0.4 * (t > dur / 2))
    return np.stack([x, x], 1).astype(np.float32)


def test_escuta_acha_clipe_silencio_e_normaliza_loudness_e_pico():
    x = _tom()
    assert B.clipes(x) == 0.0
    estourado = np.clip(x * 8, -1, 1)
    assert B.clipes(estourado) > 1.0
    com_buraco = x.copy()
    com_buraco[10 * SR:13 * SR] = 0
    assert B.silencios(com_buraco, SR)[0] >= 2.9 and B.silencios(x, SR)[0] == 0.0
    y, ganho = B.normalizar(x, SR)
    assert abs(B.loudness(y, SR) - B.ALVO_LUFS) < 0.5 and B.pico_real(y) <= B.TETO_DBTP + 0.05 and ganho != 0
    f = B.ouvir(com_buraco, SR)
    assert any("silêncio" in p for p in B.problemas_audio(f))


def test_andamento_conferido_contra_o_declarado():
    assert B.bpm_confere(87.16, 130) == (130.0, True)          # 2:3, erro típico do medidor no funk
    assert B.bpm_confere(182.2, 68) == (68.0, False)
    assert B.bpm_confere(None, 120) == (120.0, False) and B.bpm_confere(97.0, None) == (97.0, True)


# ---------------------------------------------------------------- compositor, catalogação e subida
def test_compositor_faz_trilha_que_passa_na_escuta():
    from motor.ferramentas import acervo_compor as C
    e = next(s for s in C.ESTILOS if s.id == "carrinho-cheio")
    x, ficha = C.compor(e, semente=7, dur_max=34)
    y, _ = B.normalizar(x, SR)
    f = B.ouvir(y, SR)
    assert B.problemas_audio(f) == [], B.problemas_audio(f)
    assert len(f["secoes"]) >= 3 and f["virada"] is not None                 # partes e virada medidas, não declaradas
    assert B.bpm_confere(f["bpm"], e.bpm)[1]
    assert ficha["clima"] == "varejo" and ficha["energia_alvo"] == 4 and ficha["forma"][0]["nome"] == "intro"
    # 8 climas cobertos, ids únicos e válidos para a biblioteca
    assert {s.clima for s in C.ESTILOS} == set(B.CLIMAS_CANONICOS)
    assert len({s.id for s in C.ESTILOS}) == len(C.ESTILOS) >= 30 and all(B.ID_OK.match(s.id) for s in C.ESTILOS)


def _bruto(tmp_path):
    import soundfile as sf

    from motor.ferramentas import acervo_compor as C
    pasta = tmp_path / "bruto" / "codigo"
    pasta.mkdir(parents=True)
    e = next(s for s in C.ESTILOS if s.id == "cafe-das-sete")
    x, ficha = C.compor(e, semente=3, dur_max=34)
    sf.write(str(pasta / f"{e.id}.wav"), x, SR, subtype="PCM_24")
    (pasta / f"{e.id}.json").write_text(json.dumps(ficha, ensure_ascii=False))
    ruim = _tom(dur=10.0)                                                    # curta demais: tem de ser recusada
    sf.write(str(pasta / "curtinha.wav"), ruim, SR)
    (pasta / "curtinha.json").write_text(json.dumps({"id": "curtinha", "clima": "lofi", "origem": "composta por código"}))
    return tmp_path / "bruto"


def test_catalogar_e_subir_gravam_a_ficha_completa_sem_duplicar(tmp_path, dados, monkeypatch):
    monkeypatch.delenv("EDITOR_TRILHAS", raising=False)
    from motor.ferramentas import acervo_catalogar as CAT
    from motor.ferramentas import acervo_subir as SUB
    from motor.provedores import armazenamento_de
    saida = tmp_path / "acervo"
    ind = CAT.catalogar(_bruto(tmp_path), saida)
    assert [t["id"] for t in ind["trilhas"]] == ["cafe-das-sete"] and ind["recusadas"][0]["id"] == "curtinha"
    assert any("curta demais" in p for p in ind["recusadas"][0]["problemas"])
    f = ind["trilhas"][0]
    for k in ("clima", "energia", "bpm", "fase", "tom", "secoes", "virada", "dur", "lufs", "licenca", "origem", "sha256"):
        assert f.get(k) not in (None, [], ""), k
    assert f["bpm"] == 82.0 and f["licenca"]["tipo"] == "propria" and abs(f["lufs"] + 14) <= 1
    # prova a seco não grava; --valer grava; rodar de novo substitui (id fixo)
    SUB.main(["--pasta", str(saida)])
    cfg = config.carregar()
    assert B.ler(cfg, "trilha") == []
    SUB.main(["--pasta", str(saida), "--valer"])
    SUB.main(["--pasta", str(saida), "--valer"])
    ok, fora = B.trilhas_validas(cfg, armazenamento_de(cfg))
    assert [t["id"] for t in ok] == ["cafe-das-sete"] and fora == []
    t = ok[0]
    assert t["clima"] == "lofi" and t["energia"] == f["energia"] and t["bpm"] == 82.0 and t["secoes"] == f["secoes"]
    assert t["virada"] == f["virada"] and t["origem"].startswith("composta por código") and t["acervo"] == "2026-12-15"
    from motor.etapas import armazem_b
    assert [x["id"] for x in armazem_b.trilhas(cfg)] == ["cafe-das-sete"]
    # arquivo trocado depois da escuta não sobe
    (saida / "cafe-das-sete.flac").write_bytes(b"x" * 100)
    prontas, erros = SUB.conferir(saida)
    assert prontas == [] and "sha256 diferente" in erros[0]


# ---------------------------------------------------------------- gasto na fal
def test_fal_confere_preco_saldo_e_teto_antes_de_gerar(tmp_path, monkeypatch):
    from motor.ferramentas import acervo_fal as F
    chamadas = []

    def falso(url, corpo=None, metodo=None, tempo=60):
        chamadas.append(url)
        if "pricing" in url:
            return {"prices": [{"endpoint_id": F.MODELO, "unit_price": falso.preco, "unit": "audios", "currency": "USD"}]}
        if "billing" in url:
            return {"credits": {"current_balance": 4.2}}
        raise AssertionError(f"não devia pedir geração: {url}")
    falso.preco = 0.08
    monkeypatch.setattr(F, "_req", falso)
    livro = tmp_path / "gastos.md"
    F.main(["--saida", str(tmp_path / "fal"), "--livro", str(livro), "--orcar"])
    assert not any("queue" in c for c in chamadas) and not livro.exists()
    falso.preco = 0.12
    with pytest.raises(SystemExit, match="preço mudou"):
        F.main(["--saida", str(tmp_path / "fal"), "--livro", str(livro)])
    falso.preco = 0.08
    with pytest.raises(SystemExit, match="passa do teto"):
        F.main(["--saida", str(tmp_path / "fal"), "--livro", str(livro), "--teto", "0.5"])
    F.livro_anotar(livro, ["2026-12-15 19:59", "x", F.MODELO, "0.08", "req1", "ok"])
    F.livro_anotar(livro, ["2026-12-15 20:00", "y", F.MODELO, "0.00", "-", "recusado HTTP 403 (não cobra)"])
    assert F.livro_total(livro) == 0.08 and "Teto desta frente" in livro.read_text()
    with livro.open("a") as f:                                              # notas embaixo da tabela: a linha nova entra na tabela
        f.write("\n**Total gasto: US$ 0,08**\n")
    F.livro_anotar(livro, ["2026-12-15 20:01", "z", F.MODELO, "0.08", "req2", "ok"])
    txt = livro.read_text().splitlines()
    assert txt.index("**Total gasto: US$ 0,08**") > max(i for i, ln in enumerate(txt) if ln.startswith("| 2026")) and F.livro_total(livro) == 0.16
    p = F.montar_pedido("lofi hip hop", 80)
    assert "80 BPM" in p and "no vocals" in p and "Intensity: 10/10" in p


# ---------------------------------------------------------------- o acervo entregue nesta sessão (pula fora dela)
def test_acervo_entregue_tem_30_trilhas_boas_em_8_climas():
    ind_arq = pathlib.Path("/tmp/claude-0/acervo/musica/indice.json")
    if not ind_arq.exists():
        pytest.skip("acervo de 15/12 não está nesta máquina")
    ind = json.loads(ind_arq.read_text())
    tr = ind["trilhas"]
    assert len(tr) >= 30 and {t["clima"] for t in tr} == set(B.CLIMAS_CANONICOS)
    assert all(t["aceita"] and not t["problemas"] and abs(t["lufs"] - B.ALVO_LUFS) <= 1 for t in tr)
    assert all(t.get("virada") is not None and len(t.get("secoes") or []) >= 3 for t in tr)
    assert len({t["energia"] for t in tr}) >= 3
