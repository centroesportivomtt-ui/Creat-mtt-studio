"""Fechamento da onda 3 (15/12): os 9 achados da revisão das três frentes (consertos, checagens e acervo), um teste por achado.

Cada teste falha no código da onda 3 como as frentes entregaram e passa no código fechado:
(1) guarda do LK: o giro que transborda tenta o próximo zoom com giro e o giro em parte antes de ir só por translação, e o giro
    que sobra entra na régua; (2) estab_borda e voz_natural não agem mais como aviso de carona no conserto; (3) a cama de ambiente
    segue o fundo LOCAL (a fala limpa não ganha o ruído da fonte suja); (4) faixa preta fina e cunha de canto do vidstab recusam;
(5) item de mudança já atendido e desfeito depois não segura; (6) retenção: o fecho não é ar morto, a fala no som direto conta,
    filme sem fala não prova, e a checagem fica em observação; (7) item retirado pelo dono não volta pelo pacote; (8) pacote maior
    que o teto do pacote aberto é recusado na abertura e sem disco nem baixa. O achado (9) (proxy do site) é TypeScript: conferido
    com node no fechamento, sem teste aqui.
Tudo sintético: nenhum material de cliente."""
from __future__ import annotations

import json

import numpy as np
import pytest
from conversa_util import app_conversa  # noqa: F401

from motor import config
from motor import pedido as PED
from motor.etapas import conserto_local as CL
from motor.etapas.montagem import planos as PL

SR = 48000


# ================================================================ (1) guarda do LK com giro
def _caminho_giro(n=90, giro=0.01, treme=0.0, seed=3):
    rng = np.random.default_rng(seed)
    t = np.arange(n) / 30
    x = treme * np.sin(2 * np.pi * 5 * t) + rng.normal(0, 0.3, n)
    y = treme * np.cos(2 * np.pi * 4 * t) + rng.normal(0, 0.3, n)
    return np.stack([x, y, giro * np.sin(2 * np.pi * 3 * t)], 1)


def test_guarda_lk_prefere_o_proximo_zoom_com_giro_a_tirar_o_giro():
    """Fonte vertical, tremor de mão com giro: no zoom 1,05 o giro amostra fora; no 1,10 cabe. Antes ia só por translação no 1,05
    e o giro sem correção rolava no canto; agora vai no 1,10 com o giro inteiro."""
    c = _caminho_giro(treme=2.0)
    margem = {1.0: 0.0, 1.05: 2.5, 1.10: 5.0, 1.16: 8.0}
    tb = lambda d, mult: max(0.0, float(np.max(np.abs(d[:, 2]))) * 520.0 - margem[mult])
    g = PL.guarda_lk(c, np.arange(len(c)), 540.0, 960.0, 1.0, (1.0, 1.05, 1.10, 1.16), 540, tb)
    assert g["translacao"] is False and g["mult"] == 1.10 and g["giro"] == 1.0, g["notas"]
    assert np.any(g["d"][:, 2] != 0.0) and g["transbordo_px"] <= PL.TRANSBORDO_MAX_PX
    assert any("zoom 1,05 -> 1,10" in n for n in g["notas"])


def test_guarda_lk_no_zoom_fixo_corrige_o_giro_em_parte():
    """No conserto (zoom fixo, um só na lista) não há zoom maior: o giro é corrigido no tanto que cabe, não zerado."""
    c = _caminho_giro(treme=2.0)
    tb = lambda d, mult: max(0.0, float(np.max(np.abs(d[:, 2]))) * 520.0 - 2.0)       
    g = PL.guarda_lk(c, np.arange(len(c)), 540.0, 960.0, 1.0, (1.10,), 540, tb)
    assert g["translacao"] is False and 0.0 < g["giro"] < 1.0 and g["transbordo_px"] <= PL.TRANSBORDO_MAX_PX
    assert any("giro corrigido a" in n for n in g["notas"])


def test_guarda_lk_so_translacao_relata_o_giro_que_sobra():
    """Quando nada cabe, vai só por translação, mas o giro que fica sem correção entra no `jit` (meia diagonal x resíduo
    angular) e nas notas. Antes o `jit` só olhava x e y e o plano saía dado como estabilizado."""
    c = _caminho_giro(giro=0.01, treme=0.0)
    tb = lambda d, mult: 50.0 if np.any(d[:, 2] != 0) else 0.0                           
    g = PL.guarda_lk(c, np.arange(len(c)), 540.0, 960.0, 1.0, (1.0, 1.05, 1.10, 1.16), 540, tb)
    assert g["translacao"] is True and g["giro"] == 0.0
    assert g["jit"] > PL.ONDA_GUARDA_PX and any("giro que sobra" in n for n in g["notas"])
    assert PL.tremor_giro(c[:, 2], 551.0) > 2.0 and PL.tremor_giro(np.zeros(90), 551.0) == 0.0


# ================================================================ (4) faixa preta fina e cunha de canto
def test_faixa_preta_fina_e_cunha_de_canto_sao_medidas_na_beira():
    fonte = np.full((1920, 1080, 3), 120, np.uint8)
    saida = fonte.copy()
    saida[:, :2] = 0                                        # faixa de 2 px na lateral de uma fonte vertical
    assert PL.preto_novo(saida, fonte) < PL.PRETO_FRACAO_MAX  # a régua de área deixava passar (0,185%)
    frac, canto = PL.faixa_preta(saida, fonte)
    assert frac >= PL.FAIXA_LINHA_MIN
    cunha = fonte.copy()
    for k in range(40):                                     # cunha de giro: triângulo de 40 px no canto de cima
        cunha[k, : 40 - k] = 0
    frac, canto = PL.faixa_preta(cunha, fonte)
    assert canto >= PL.CANTO_PX and PL.preto_novo(cunha, fonte) < PL.PRETO_FRACAO_MAX
    camisa = fonte.copy()
    fonte2 = fonte.copy()
    fonte2[1500:, 300:700] = 0                              # camisa preta encostada na base: a fonte já era preta ali
    camisa[1500:, 300:700] = 0
    assert PL.faixa_preta(camisa, fonte2) == (0.0, 0)


precisa_vidstab = pytest.mark.skipif(not PL.tem_vidstab(), reason="ffmpeg desta máquina sem libvidstab")


@precisa_vidstab
def test_vidstab_com_cunha_preta_no_canto_vai_pelo_lk(tmp_path, monkeypatch):
    """Cunha preta de 40 px no canto (0,15% da área, abaixo do limite de área de 0,2%): antes o vidstab valia e a cunha chegava
    ao filme; agora é recusado e o plano vai pelo LK guardado."""
    import cv2

    from tests.test_estab_cor_hdr import FMT, _plano, _tremido
    src, out = tmp_path / "t.mp4", tmp_path / "o.mkv"
    _tremido(src, 6, n=60)
    real = PL.vidstab

    def com_cunha(n, w, h, fps, pega, recebe=None, **k):
        def pinta(i, q):
            q = q.copy()
            for j in range(40):
                q[j, : 40 - j] = 0
            recebe(i, q)
        return real(n, w, h, fps, pega, pinta, **k)
    monkeypatch.setattr(PL, "vidstab", com_cunha)
    info = PL.render_plano(_plano(estab="sim", estab_metodo="vidstab"), str(src), 0.0, str(out), FMT, nice=0)
    assert info["estab_metodo"] == "lk", info
    assert any("faixa preta na beira" in n for n in info["estab_guarda"]["notas"])
    cap = cv2.VideoCapture(str(out))
    pretos = 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        pretos += int(fr[2, 2].max() <= 8)
    cap.release()
    assert pretos == 0


# ================================================================ (2) conserto: estab_borda e voz_natural não pegam carona
def _edl_planos():
    return {"versao": "1", "projeto": "p", "duracao": 9.0, "formato": {"w": 1080, "h": 1920, "fps": 30},
            "voz": [{"id": "V1", "fonte": "a", "s0": 0.0, "s1": 4.0, "t0": 0.0, "t1": 4.0}],
            "planos": [{"id": "P1", "fonte": "a", "s0": 10.0, "t0": 0.0, "t1": 3.0, "estab": "auto"},
                       {"id": "P2", "fonte": "a", "s0": 13.0, "t0": 3.0, "t1": 6.0, "estab": "auto"},
                       {"id": "P3", "fonte": "b", "s0": 2.0, "t0": 6.0, "t1": 9.0, "estab": "auto"}],
            "legendas": {"palavras": [], "y": 0.62}, "tom_sala": {"fonte": "a", "s0": 50.0, "s1": 52.0, "db": -48}}


def test_aviso_falso_de_borda_e_de_voz_nao_mexe_no_edl_quando_outra_checagem_barra():
    """A academia v14: estab_borda acusa bordas que eram camisa preta e teto escuro (1 de 8 real) e voz_natural acusa saltos
    (6 de 13 reais) enquanto outra checagem barra. Antes, o conserto punha zoom fixo de 1,10 pelo LK no take (tirando-o do
    vidstab) e subia o tom de sala sem motivo real. Agora só a outra checagem é consertada."""
    estab = {"id": "estab_borda", "ok": False, "bloqueia": False,
             "valor": {"planos": [{"plano": "P2", "borda": {"lados": ["base"], "tipo": ["preta"]}}], "limiares": {}}}
    voz = {"id": "voz_natural", "ok": False, "bloqueia": False,
           "valor": {"buracos": [{"t": 4.0, "vao_db": -52.0, "piso_db": -39.0}], "saltos": []}}
    zona = {"id": "zona_segura", "ok": False, "bloqueia": True, "valor": {}}
    edl = _edl_planos()
    novo, feitos, _ = CL.consertar(edl, {"checagens": [zona, estab, voz]})
    # 17/12 (onda 12, regra do dono: "defeito conhecido se resolve no próprio filme, sem rodadas"): o aviso entra na MESMA volta
    # do que barra. Contra o alarme falso, como aviso o recorte é o mínimo (1,04, não o 1,10 de antes) e só o take acusado
    pl = {p["id"]: p for p in novo["planos"]}
    assert pl["P2"]["estab_zoom"] == CL.ESTAB_ZOOM_AVISO_MIN and pl["P1"]["estab_zoom"] == CL.ESTAB_ZOOM_AVISO_MIN   # mesmo take
    assert "estab_zoom" not in pl["P3"] and pl["P3"]["estab"] == "auto"
    assert novo["tom_sala"]["db"] > -48 and any("tom de sala sobe" in f for f in feitos)


# ================================================================ (3) cama de ambiente com o fundo local
def _voz_duas_fontes(n):
    """Salão (fundo -38 dB, gente e música) de 0,5 a 4,0 s e carro (fundo -65 dB) de 4,8 a 8,3 s, com palavras por cima."""
    rng = np.random.default_rng(11)
    voz = np.zeros(n, np.float32)
    pecas = [("V1", "salao", 0.5, 4.0, -38.0), ("V2", "carro", 4.8, 8.3, -65.0)]
    for _, _, a, b, piso in pecas:
        i, j = int(a * SR), int(b * SR)
        voz[i:j] += (rng.standard_normal(j - i) * 10 ** (piso / 20)).astype(np.float32)
        t, k = a + 0.1, 0
        while t + 0.35 <= b - 0.1:
            pi, pj = int(t * SR), int((t + 0.35) * SR)
            voz[pi:pj] += (rng.standard_normal(pj - pi) * 10 ** (-20 / 20)).astype(np.float32)
            t += 0.35 + (0.3 if k % 2 == 0 else 0.6)
            k += 1
    edl = {"duracao": 9.0, "voz": [{"id": i, "fonte": f, "s0": a, "s1": b, "t0": a, "t1": b} for i, f, a, b, _ in pecas],
           "tom_sala": None}
    return voz, edl


def _db(x):
    m = x.mean(1) if x.ndim == 2 else x
    return 20 * np.log10(np.sqrt(np.mean(m.astype(np.float64) ** 2)) + 1e-12)


def test_cama_segue_o_fundo_local_e_a_fala_limpa_nao_ganha_o_ruido_do_salao():
    """Antes a cama ia ao maior fundo (-37 dB, o do salão) e cobria o filme inteiro: a fala no carro (-65 dB) ganhava quase 30 dB
    de chiado e murmúrio. Agora, sob a peça do carro, o fundo sobe no máximo ~3,5 dB; sob o salão, a cama casa com o salão."""
    from motor.etapas.montagem import mix as MX
    n = int(9.0 * SR)
    voz, edl = _voz_duas_fontes(n)
    nova, rel = MX.casar_cama(np.zeros((n, 2), np.float32), voz, edl, n)
    cama = rel["cama"]
    assert cama["origem"] == "fundo da voz" and cama["timbres"] == ["carro", "salao"]
    pausa_carro = slice(int(5.35 * SR), int(5.65 * SR))       # 1a pausa de 0,3 s da peça do carro
    pausa_salao = slice(int(1.05 * SR), int(1.35 * SR))
    so_voz = _db(voz[pausa_carro])
    com_cama = _db(voz[pausa_carro] + nova[pausa_carro].mean(1))
    assert com_cama - so_voz <= 4.0, (so_voz, com_cama)
    assert _db(voz[pausa_salao] + nova[pausa_salao].mean(1)) - _db(voz[pausa_salao]) <= 4.0
    vao = slice(int(4.1 * SR), int(4.7 * SR))                  # o vão entre as duas: rampa, nunca abaixo da peça limpa
    assert _db(nova[vao]) >= cama["alvos_pecas_db"]["V2"] - 1.0


# ================================================================ (5) pedido de mudança atendido e desfeito depois
def _edl_trilha(chave):
    return {"versao": "1", "projeto": "p", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 10.0, "voz": [], "planos": [],
            "motion": [], "legendas": {"palavras": []}, "trilha": {"chave": chave, "ganho_db": -14}, "sfx": [], "origem": {}}


def _pedidos_musica():
    dados: dict = {}
    PED.registrar(dados, "Mude a música", PED.ler("Mude a música"), de="v8", antes=PED.assinatura(_edl_trilha("A")))
    PED.marcar(dados, _edl_trilha("B"), "v9")              # a v9 trocou: atendido
    return dados


def test_mudanca_atendida_e_desfeita_depois_avisa_e_nao_segura():
    """pd1 «Mude a música» (antes A). A v9 sai com B (atendido). O dono escreve «volta a música de antes»: o leitor não gera item,
    e a v10 volta para A. Antes: «NÃO atendido» e a versão certa ficava presa. Agora: desfeito, aviso, não segura."""
    from motor.etapas.qa import pedido_atendido as PA
    assert PED.ler("volta a música de antes", n_trilhas=5)["itens"] == []
    dados = _pedidos_musica()
    edl10 = _edl_trilha("A")
    PED.marcar(dados, edl10, "v10")                         # a direção marca antes da conferência: o item volta a "aberto"
    vivos = PED.vivos(dados)
    edls = {9: _edl_trilha("B")}
    atendidos = PA.atendidos_antes(vivos, "v10", lambda n: edls[n])
    assert atendidos == {"pd1": ["trilha_diferente"]}
    r = PA.conferir(edl10, vivos, atendidos)
    assert r["ok"] is False and r["bloqueia"] is False and "voltou ao que era" in r["detalhe"]
    assert [x["estado"] for x in r["valor"]["itens"]] == ["desfeito"]


def test_mudanca_nunca_atendida_segue_segurando():
    """O caso de «marcos 71»: «Mude a música» nunca foi atendido (v9 e v10 com a mesma trilha): segura."""
    from motor.etapas.qa import pedido_atendido as PA
    dados: dict = {}
    PED.registrar(dados, "Mude a música", PED.ler("Mude a música"), de="v8", antes=PED.assinatura(_edl_trilha("A")))
    PED.marcar(dados, _edl_trilha("A"), "v9")
    vivos = PED.vivos(dados)
    atendidos = PA.atendidos_antes(vivos, "v10", lambda n: _edl_trilha("A"))
    assert atendidos == {}
    r = PA.conferir(_edl_trilha("A"), vivos, atendidos)
    assert r["bloqueia"] is True and "NÃO atendido" in r["detalhe"]
    assert PA.atendidos_antes(vivos, None, lambda n: _edl_trilha("B")) == {}       # sem a versão atual: não inventa


# ================================================================ (6) retenção
def test_fecho_ate_o_fim_nao_e_trecho_sem_novidade():
    """Fecho padrão de 3,6 s no fim, sem legenda nem som depois da entrada: antes virava trecho longo (e podia segurar no convite)."""
    from motor.etapas.qa import retencao as R
    from tests.test_onda3_checagens import _falado, _fecho
    edl = _falado(dur=10.0, falas=((0.2, 6.4),), motion=[_fecho(de=6.4, ate=10.0)])
    assert R.fecho_ate_o_fim(edl) == (6.4, 10.0)
    assert R.medir_edl(edl)["trechos_longos"] == []


def test_fala_no_som_direto_conta_como_fala():
    from motor.etapas.qa import retencao as R
    calada = np.full(8, -90.0)
    direto = np.array([-90, -90, -30, -28, -90, -90, -90, -90], float)
    f = R.fala_db([calada, direto, None])
    assert f.max() > R.LIMIAR_VOZ_DB and R.fala_db([None]) is None
    p = R.provar(np.zeros(7), f, None)
    assert p["morto"] is False and p["prova"] == "tem voz no trecho"


def test_retencao_em_filme_sem_fala_nao_prova_ar_morto(tmp_path, monkeypatch):
    """Filme só com música (sem peças de voz): o stem de voz fica calado do começo ao fim, e um plano longo e quieto viraria
    "ar morto". Mesmo com o bloqueio ligado, só informa."""
    from motor.etapas.qa import _rodar
    from motor.etapas.qa import retencao as RT
    from tests.test_onda3_checagens import _conf, _falado, _filme, _wav
    monkeypatch.setattr(RT, "BLOQUEIO_LIGADO", True)
    edl = _falado(dur=8.0, falas=(), blocos=[{"id": "B1", "funcao": "convite", "t0": 0.0, "t1": 8.0, "intensidade": 3}],
                  motion=[{"id": "T1", "modelo": "texto", "de": 0.1, "ate": 2.0}, {"id": "T2", "modelo": "texto", "de": 2.1, "ate": 2.6}])
    final = _filme(tmp_path, 8.0, 2.0)
    voz = _wav(tmp_path, "voz.wav", 8.0, [])
    mix = _wav(tmp_path, "mix.wav", 8.0, [], ruido_db=-24.0)
    item = _rodar("retencao", _conf(tmp_path, edl, final=final, mix=mix, stems={"voz": str(voz)}))
    assert item["bloqueia"] is False and "filme sem fala" in item["detalhe"]


def test_retencao_em_observacao_ate_o_gabarito():
    from motor.etapas.qa import retencao as RT
    assert RT.BLOQUEIO_LIGADO is False and RT.BLOQUEIA is False


# ================================================================ (7) e (8) acervo
def test_item_retirado_pelo_dono_nao_volta_pelo_pacote(tmp_path, dados):
    import tests.test_onda3_acervo as TA
    from motor import biblioteca as B
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    arm = armazenamento_de(cfg)
    m = tmp_path / "midia"
    m.mkdir()
    TA._ff("-f", "lavfi", "-i", "color=c=gray:s=720x1280", "-frames:v", "1", str(m / "grao.png"))
    TA._ff("-f", "lavfi", "-i", "testsrc=size=720x1280:rate=24", "-t", "1.5", "-pix_fmt", "yuv420p", "-c:v", "mpeg4", str(m / "feira.mp4"))
    TA._trilha(m / "batida.wav")
    pasta = TA._pacote(tmp_path / "pac", m)
    assert len(B.registrar_pacote(cfg, arm, pasta)["novos"]) == 5
    assert B.retirar(cfg, "broll", "feira-livre") and B.retirar(cfg, "trilha", "batida-teste")
    r = B.registrar_pacote(cfg, arm, pasta)                 # o mesmo pacote de novo
    assert sorted(x.split(":")[0] for x in r["retirados"]) == ["broll feira-livre", "trilha batida-teste"]
    assert "broll feira-livre" not in r["atualizados"] and "trilha batida-teste" not in r["atualizados"]
    assert [i.get("ativo") for i in B.ler(cfg, "broll")] == [False] and [i.get("ativo") for i in B.ler(cfg, "trilha")] == [False]
    assert B.acervo_valido(cfg, "broll", arm)[0] == []


@pytest.fixture()
def s3_falso(monkeypatch):
    from motor.api import envio_r2 as ENV
    from motor.provedores import envio_r2 as R2
    from tests.test_onda3_acervo import S3Multipart
    f = S3Multipart()
    monkeypatch.setattr(R2, "_CORS", {"feito": False, "negado": False})
    monkeypatch.setattr(R2, "ligado", lambda: True)
    monkeypatch.setattr(ENV, "_s3", lambda: R2.EnvioR2(cliente=f, bucket="bucket-teste"))
    return f


def test_pacote_acima_do_teto_aberto_e_recusado_na_abertura(app_conversa, s3_falso):
    from motor import biblioteca as B
    from motor.provedores import envio_r2 as R2
    tam = B.MAX_DESCOMPACTADO + 1
    assert tam <= R2.MAX_BYTES                              # cabe no limite do envio, mas não no do pacote aberto
    with app_conversa() as c:
        r = c.post("/v1/biblioteca/acervo/envio/iniciar", json={"nome": "acervo.zip", "tamanho": tam})
        assert r.status_code == 422 and "divida em pacotes menores" in r.json()["detail"]


def test_sem_espaco_no_disco_o_registro_nem_baixa_o_zip(dados, monkeypatch):
    import collections

    from motor.api import biblioteca as AB
    cfg = config.carregar()
    sessao = "a_00000000000000aa"
    AB._gravar_sessao(cfg, sessao, {"chave": f"envio/acervo/{sessao}.zip", "nome": "acervo.zip", "tamanho": 5 << 30, "parte": 1,
                                    "estado": "registrando"})
    baixou = []
    monkeypatch.setattr(AB, "_baixar_do_r2", lambda *a: baixou.append(a))
    monkeypatch.setattr(AB, "_s3", lambda: object())
    Uso = collections.namedtuple("Uso", "total used free")
    monkeypatch.setattr(AB._shutil, "disk_usage", lambda p: Uso(100 << 30, 92 << 30, 8 << 30))
    AB._registrar_sessao(sessao)
    s = json.loads((AB._pasta_acervo(cfg) / f"{sessao}.json").read_text())
    assert s["estado"] == "erro" and "sem espaço no servidor" in s["erro"] and baixou == []

