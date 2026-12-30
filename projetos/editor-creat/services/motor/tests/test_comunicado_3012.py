"""30/12 (comunicado real de 3 min, a prova do editor novo): o filme parou perguntando «tem uma voz de fora em 31 s, tiro esse trecho?». Era o
próprio apresentador fechando a frase num tom mais grave, e a volta final grátis, que resolve isso sozinha, foi pulada."""
import numpy as np

from motor import audio_fala as AF
from motor.etapas.qa import fala_cortada, voz_externa as VE

SR = 16000


def _fala(linha):
    """Voz sintética: [(segundos, f0 no começo, f0 no fim, ganho)]; f0 0 = consoante muda."""
    partes, fase = [], 0.0
    for dur, f0, f1, ganho in linha:
        n = int(dur * SR)
        if not f0:
            partes.append(np.random.default_rng(1).normal(0, 1e-4, n))
            continue
        ang = fase + np.cumsum(2 * np.pi * np.linspace(f0, f1, n) / SR)
        fase = float(ang[-1])
        partes.append(ganho * sum(np.sin(k * ang) / k for k in range(1, 9)))
    return np.concatenate(partes).astype(np.float32)


FRASE = [(0.3, 0, 0, 0), (1.6, 215, 205, .2), (0.05, 0, 0, 0), (0.25, 200, 170, .2)]


def test_tom_que_desce_no_fim_da_frase_e_a_mesma_pessoa():
    x = _fala(FRASE + [(0.07, 0, 0, 0), (0.42, 168, 136, .055), (0.4, 0, 0, 0)])
    assert AF.vozes_de_fora(x, SR) and not AF.vozes_de_fora(x, SR, continuidade=True)


def test_outra_pessoa_que_entra_colada_continua_sendo_ouvida():
    for depois in ([(0.07, 0, 0, 0), (0.42, 118, 112, .1)], [(0.4, 0, 0, 0), (0.42, 140, 132, .055)]):      # com a altura dela; depois de uma pausa
        x = _fala(FRASE + depois + [(0.4, 0, 0, 0)])
        assert AF.vozes_de_fora(x, SR, continuidade=True), depois


PAL = [[180.24, 180.33, "por", .9], [180.46, 180.64, "uma", .9], [180.64, 180.79, "boa", .9], [180.85, 181.17, "causa,", .9], [181.27, 181.35, "tá", .9], [181.35, 181.56, "bom?", .9]]
V = {"id": "B5.2.0", "fonte": "C01", "s0": 179.9, "s1": 181.7, "texto": "Mas é por uma boa causa, tá bom?"}
A = {"id": "B5.2.0", "tipo": "voz", "fonte": "C01", "s": [180.9, 181.24], "motivo": "tom de outra pessoa", "razao_tom": .616, "abaixo_db": 1.1, "f0_fala": 219}
# do tom normal ao grave da palavra, e dali subindo até o tom dela de novo; ou a outra voz, que acaba e ela recomeça no tom dela
SOBE = _fala([(0.86, 230, 219, .2), (0.14, 0, 0, 0), (0.34, 139, 116, .2), (0.02, 0, 0, 0), (0.24, 155, 250, .2), (0.2, 0, 0, 0)])
OUTRA = _fala([(0.86, 230, 219, .2), (0.14, 0, 0, 0), (0.34, 139, 130, .2), (0.02, 0, 0, 0), (0.24, 215, 250, .2), (0.2, 0, 0, 0)])


def test_palavra_grave_no_meio_da_frase_e_a_mesma_pessoa(monkeypatch):
    monkeypatch.setattr(fala_cortada, "_palavras_fonte", lambda c, f: PAL)
    assert VE.mesma_pessoa_outro_tom(None, V, A, SOBE)
    assert not VE.mesma_pessoa_outro_tom(None, V, A, OUTRA)                            # quem fala recomeça já no tom dela: a palavra era de outra pessoa
    assert not VE.mesma_pessoa_outro_tom(None, V, {**A, "razao_tom": .53}, SOBE)             # homem junto da apresentadora
    assert not VE.mesma_pessoa_outro_tom(None, V, {**A, "abaixo_db": 9.0}, SOBE)             # longe do microfone: quem dirige
    assert not VE.mesma_pessoa_outro_tom(None, V, {**A, "s": [180.4, 181.24]}, SOBE)         # longo demais
    assert not VE.mesma_pessoa_outro_tom(None, {**V, "texto": "Mas é por uma boa, tá bom?"}, A, SOBE)      # a palavra não é da fala dela
    solta = [*PAL[:3], [181.05, 181.2, "causa,", .9], *PAL[4:]]                        # entrou depois de uma pausa
    monkeypatch.setattr(fala_cortada, "_palavras_fonte", lambda c, f: solta)
    assert not VE.mesma_pessoa_outro_tom(None, V, A, SOBE)
    monkeypatch.setattr(fala_cortada, "_palavras_fonte", lambda c, f: PAL[:4])          # nada depois: não dá para provar
    assert not VE.mesma_pessoa_outro_tom(None, V, A, SOBE)


def test_diretor_que_repetiria_ganha_a_volta_final_gratis_antes_de_perguntar(dados):
    import json

    from motor import banco, config, pipeline as PL
    con = banco.conectar(config.carregar().banco)
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, estado, criado, atualizado, dados) VALUES ('p1','k','dirigindo',?,?,?)", (t, t, json.dumps({"internas": ["v2"]})))
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v2','p1','tentativa_reprovada',?)", (t,))
    cq = {"checagens": [{"id": "voz_externa", "ok": False, "bloqueia": True, "valor": {"achados": [A]}}]}
    saida = {"versao": None, "sem_versao": True, "teto": True, "repetiu_ponto": True, "de": "v2", "corrigir_qa": cq, "motivo": "repetiria"}
    PL.depois(con, {"etapa": "direcao", "projeto": "p1", "alvo": None, "entrada": {"corrigir_qa": cq}}, saida)
    r = con.execute("SELECT estado, dados FROM projetos WHERE id='p1'").fetchone()
    assert r["estado"] == "dirigindo" and not json.loads(r["dados"]).get("precisa_de_voce")
    assert json.loads(con.execute("SELECT entrada FROM jobs WHERE projeto='p1' AND etapa='direcao'").fetchone()["entrada"])["volta_final"] is True
    PL.depois(con, {"etapa": "direcao", "projeto": "p1", "alvo": None, "entrada": {"corrigir_qa": cq, "volta_final": True}}, saida)      # uma vez só: aí pergunta
    assert con.execute("SELECT estado FROM projetos WHERE id='p1'").fetchone()["estado"] == "reprovado_qa"


def test_a_regua_da_voz_fraca_tambem_conhece_o_fim_da_frase():
    x = _fala(FRASE + [(0.07, 0, 0, 0), (0.42, 168, 136, .055), (0.4, 0, 0, 0)])
    nivel = AF.referencia([x], SR)["nivel"]
    assert not AF.tom_estavel(x, SR, nivel_fala=nivel)
    assert AF.tom_estavel(_fala(FRASE + [(0.4, 0, 0, 0), (0.42, 140, 132, .055), (0.4, 0, 0, 0)]), SR, nivel_fala=nivel)
