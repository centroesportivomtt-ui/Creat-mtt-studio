"""Onda 8 (16/12), frente "as ferramentas da onda 6 rodando sozinhas no fluxo".

Ordem do dono: "É para você usar tudo, é para dar um jeito, resolver". Cada teste falha no código de antes (a função, o gancho
ou o campo não existia) e passa no novo. Nenhum teste faz rede, carrega modelo ou gasta: o vetorizador é falso, o saldo é
uma função do teste e o beat_this é um programa de mentira.

(a) índice de b-roll na leitura do material e apoio por frase antes do resolvedor (nota mínima, nunca repete, nunca inventa);
(b) júri cego automático no fim da conferência, só como aviso, contra a anterior APROVADA;
(c) roteador perguntado pelo fluxo: transcrição, batida, recorte de pessoa, upscale; paga só com saldo e teto; conector
    do dono vira sugestão;
(d) fila de geração no fluxo, com custo estimado, teto e estado, sem travar a montagem.
"""
from __future__ import annotations

import io
import json
import os
import pathlib
import stat
import types

import numpy as np
import pytest

AQUI = pathlib.Path(__file__).resolve().parent
EXEMPLO_EDL = AQUI.parents[2] / "packages" / "schemas" / "exemplos" / "edl.json"
ONDA7 = pathlib.Path("/tmp/claude-0/onda7")


def _cfg(pasta):
    pathlib.Path(pasta).mkdir(parents=True, exist_ok=True)
    return types.SimpleNamespace(dados=str(pasta))


# ================================================================== (a) b-roll: índice na leitura e apoio por frase
class VetorizadorFalso:
    """Cor média do quadro -> vetor (vermelho, verde, azul); a frase escolhe a cor pela primeira palavra."""
    nome = "falso"
    escala, vies = 10.0, -5.0

    def __init__(self):
        self.imagens_vistas = 0

    def imagens(self, arquivos):
        import cv2
        self.imagens_vistas += len(arquivos)
        out = []
        for a in arquivos:
            b, g, r = cv2.imread(a).reshape(-1, 3).mean(0)
            out.append([r, g, b])
        v = np.asarray(out, np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    def textos(self, frases):
        cores = {"vermelho": [1, 0, 0], "verde": [0, 1, 0], "azul": [0, 0, 1]}
        return np.asarray([cores.get(f.split()[0], [0.3, 0.3, 0.3]) for f in frases], np.float32)


def _material(tmp_path, arm, projeto="p1"):
    """Um clipe a001 de 12 s: vermelho de 0 a 6 s, azul de 6 a 12 s, com os quadros-chave do ingest e a análise gravada."""
    import cv2
    video = pathlib.Path(arm.caminho(f"originais/{projeto}/a001.mp4"))
    video.parent.mkdir(parents=True, exist_ok=True)
    video.write_bytes(b"so para ter tamanho e data")
    quadros = []
    for t in range(12):
        chave = f"derivados/{projeto}/a001/kf/{t:04d}.jpg"
        f = pathlib.Path(arm.caminho(chave))
        f.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(f), np.full((90, 160, 3), (0, 0, 230) if t < 6 else (230, 0, 0), np.uint8))
        quadros.append({"t": float(t), "chave": chave})
    analise = {"arquivo": {"id": "a001", "chave": f"originais/{projeto}/a001.mp4", "tipo": "video"}, "midia": {"duracao": 12.0},
               "derivados": {"quadros_chave": quadros}, "sinais": {"cenas": [{"t0": 0.0, "t1": 6.0}, {"t0": 6.0, "t1": 12.0}]}}
    arm.gravar_json(f"derivados/{projeto}/a001/analise.json", analise)
    return analise


CATALOGO = {"projeto": "p1", "clipes": [{"id": "C01", "arquivo": "a001", "dur": 12.0, "momentos": [
    {"id": "M01.1", "t0": 0.0, "t1": 6.0, "desc": "parede vermelha"},
    {"id": "M01.2", "t0": 6.0, "t1": 12.0, "desc": "parede azul"}]}]}


def _direcao(*coberturas, extra_bloco=None):
    b = {"id": "B1", "cobertura": [dict(c) for c in coberturas]}
    if extra_bloco:
        b.update(extra_bloco)
    return {"blocos": [b]}


def test_indice_de_broll_e_feito_na_leitura_do_material(tmp_path):
    """Antes: o índice só nascia dentro da etapa do catálogo. Agora nasce depois de cada análise, incremental."""
    from motor.etapas import broll_busca as BR
    from motor.etapas import broll_frase as BF
    from motor.etapas.armazem_b import Armazem
    dados = tmp_path / "dados"
    arm, cfg = Armazem(dados=dados), _cfg(dados)
    _material(tmp_path, arm)
    vz = VetorizadorFalso()
    rel = BF.indexar_na_leitura(cfg, arm, "p1", vetorizador=vz)
    assert rel["feito"] and rel["novos"] == 1 and rel["planos"] == 2 and vz.imagens_vistas == 4
    assert arm.existe("derivados/p1/broll/indice.json") and arm.existe("derivados/p1/broll/vetores.npy")
    vz2 = VetorizadorFalso()                                       # a segunda leitura não roda o modelo de novo
    rel2 = BF.indexar_na_leitura(cfg, arm, "p1", vetorizador=vz2)
    assert rel2["feito"] and rel2["reaproveitados"] == 1 and vz2.imagens_vistas == 0
    r = BR.buscar(cfg, arm, ["azul claro"], projeto="p1", acervo=False, vetorizador=vz2)
    assert r["azul claro"][0]["t0"] == 6.0
    # 16/12: `tq` é UM tempo (o quadro que mais parece com a frase); a lista fica em `tqs`
    assert isinstance(r["azul claro"][0]["tq"], float) and isinstance(r["azul claro"][0]["tqs"], list)


def test_sem_modelo_o_indice_pula_sem_erro_e_registra_o_motivo(tmp_path, monkeypatch):
    from motor.etapas import broll_frase as BF
    from motor.etapas.armazem_b import Armazem
    monkeypatch.delenv("EDITOR_SIGLIP", raising=False)
    monkeypatch.delenv("EDITOR_VISAO_PY", raising=False)
    dados = tmp_path / "dados"
    arm, cfg = Armazem(dados=dados), _cfg(dados)
    _material(tmp_path, arm)
    rel = BF.indexar_na_leitura(cfg, arm, "p1")
    assert rel["feito"] is False and "SigLIP" in rel["motivo"] and not arm.existe("derivados/p1/broll/indice.json")
    monkeypatch.setenv("EDITOR_BROLL_NA_LEITURA", "0")
    assert "desligado" in BF.indexar_na_leitura(cfg, arm, "p1", vetorizador=VetorizadorFalso())["motivo"]
    ctx = types.SimpleNamespace(cfg=cfg, projeto="p1")
    assert BF.buscador(arm, ctx) is None                           # sem modelo: a direção nem oferece `busca`


def test_apoio_por_frase_recebe_fonte_e_intervalo_antes_do_resolvedor(tmp_path):
    from motor.etapas import broll_frase as BF
    from motor.etapas.armazem_b import Armazem
    dados = tmp_path / "dados"
    arm, cfg = Armazem(dados=dados), _cfg(dados)
    _material(tmp_path, arm)
    vz = VetorizadorFalso()
    assert BF.indexar_na_leitura(cfg, arm, "p1", vetorizador=vz)["feito"]
    ctx = types.SimpleNamespace(cfg=cfg, projeto="p1")
    buscar = BF.buscador(arm, ctx, vetorizador=vz)
    d = _direcao({"busca": "azul do mar", "sobre": "F01.1", "dur": 2})
    rastro = BF.apoio_por_frase(d, CATALOGO, buscar)
    c = d["blocos"][0]["cobertura"][0]
    assert c["m"] == "M01.2" and c["busca"] == "azul do mar"         # o resolvedor recebe `m`; a frase fica de rastro
    assert rastro == [{"bloco": "B1", "busca": "azul do mar", "m": "M01.2", "clipe": "a001", "fonte": "C01", "t0": 6.0, "t1": 12.0,
                       "nota": rastro[0]["nota"], "motivo": ""}]
    assert rastro[0]["nota"] >= BF.nota_apoio()


def test_apoio_por_frase_sem_resultado_bom_sai_e_avisa(tmp_path):
    """Nunca inventa imagem: achado abaixo da nota mínima medida não entra; o item sai e o motivo volta para a direção."""
    from motor.etapas import broll_busca as BR
    from motor.etapas import broll_frase as BF
    assert 0.05 <= BR.NOTA_APOIO <= 0.2 and BR.NOTA_APOIO > BR.NOTA_MIN
    fraco = lambda fs: {f: [{"origem": "projeto", "clipe": "a001", "t0": 0.0, "t1": 6.0, "tq": 3.0, "nota": 0.033}] for f in fs}  # noqa: E731
    d = _direcao({"busca": "sacola de compras", "sobre": "F01.1"}, {"m": "M01.1", "sobre": "F01.2"})
    rastro = BF.apoio_por_frase(d, CATALOGO, fraco)
    assert [c.get("m") for c in d["blocos"][0]["cobertura"]] == ["M01.1"]         # o item por frase saiu; o resto ficou
    assert rastro[0]["m"] is None and "sacola de compras" in rastro[0]["motivo"] and "nota mínima" in rastro[0]["motivo"]
    assert rastro[0]["motivo"].startswith("apoio por frase «sacola de compras» no bloco B1:")
    # sem buscador (modelo ausente) e com busca que quebra: sai do mesmo jeito, com o porquê, e nunca levanta
    d2 = _direcao({"busca": "qualquer coisa"})
    assert "não está disponível" in BF.apoio_por_frase(d2, CATALOGO, None)[0]["motivo"] and d2["blocos"][0]["cobertura"] == []

    def quebra(_fs):
        raise MemoryError("sem memória")
    d3 = _direcao({"busca": "qualquer coisa"})
    assert "falhou (MemoryError)" in BF.apoio_por_frase(d3, CATALOGO, quebra)[0]["motivo"] and d3["blocos"][0]["cobertura"] == []


def test_apoio_por_frase_nunca_repete_plano_ja_usado_no_filme():
    from motor.etapas import broll_frase as BF
    bom = lambda fs: {f: [{"origem": "projeto", "clipe": "a001", "t0": 6.0, "t1": 12.0, "tq": [7.8, 10.2], "nota": 0.6}] for f in fs}  # noqa: E731
    # o momento que serve já é o fundo de uma fala do filme (fora da cobertura): não entra de novo
    d = _direcao({"busca": "azul do mar"}, extra_bloco={"falas": [{"f": "F01.1", "fundo_de": "M01.2"}]})
    rastro = BF.apoio_por_frase(d, CATALOGO, bom)
    assert d["blocos"][0]["cobertura"] == [] and "não se repete" in rastro[0]["motivo"]
    # duas frases que acham o mesmo plano: a primeira leva, a segunda sai
    d2 = _direcao({"busca": "azul do mar"}, {"busca": "azul do céu"})
    r2 = BF.apoio_por_frase(d2, CATALOGO, bom)
    assert [x["m"] for x in r2] == ["M01.2", None] and len(d2["blocos"][0]["cobertura"]) == 1
    # `tq` em lista (índice gravado antes de 16/12) não derruba nem descarta o achado
    assert BF.momento_do_achado(CATALOGO, bom(["x"])["x"], set())[0]["id"] == "M01.2"


def test_apoio_por_frase_do_acervo_vira_sugestao_e_nao_entra_no_filme():
    from motor.etapas import broll_frase as BF
    so_acervo = lambda fs: {f: [{"origem": "acervo", "clipe": "b_praia", "t0": 0.0, "t1": 4.0, "tq": 2.0, "nota": 0.7}] for f in fs}  # noqa: E731
    d = _direcao({"busca": "praia com coqueiros"})
    r = BF.apoio_por_frase(d, CATALOGO, so_acervo)
    assert d["blocos"][0]["cobertura"] == [] and r[0]["m"] is None and r[0]["acervo"]["id"] == "b_praia"
    assert "sugestão registrada" in r[0]["motivo"]


def test_buscador_aplica_a_nota_minima_no_que_o_catalogo_ja_buscou(tmp_path):
    from motor.etapas import broll_frase as BF
    from motor.etapas.armazem_b import Armazem
    dados = tmp_path / "dados"
    arm, cfg = Armazem(dados=dados), _cfg(dados)
    arm.gravar_json("projetos/p1/broll.json", {"achados": {
        "caixa": [{"origem": "projeto", "clipe": "a001", "t0": 0, "t1": 6, "tq": 3, "nota": 0.126},
                  {"origem": "projeto", "clipe": "a001", "t0": 6, "t1": 12, "tq": 9, "nota": 0.028}]}})
    ctx = types.SimpleNamespace(cfg=cfg, projeto="p1")
    r = BF.buscador(arm, ctx, vetorizador=VetorizadorFalso())(["caixa"])
    assert [h["nota"] for h in r["caixa"]] == [0.126]


def test_busca_so_do_projeto_usa_a_nota_minima_do_apoio(tmp_path):
    """A busca que a direção faz para trocar a frase por um plano (`acervo=False`) não devolve achado fraco; a seção do
    catálogo (com o acervo junto, o diretor olha e julga) continua com o piso baixo de antes."""
    from motor.etapas import broll_busca as BR
    from motor.etapas import broll_frase as BF
    from motor.etapas.armazem_b import Armazem

    class Fraco(VetorizadorFalso):
        escala, vies = 10.0, -12.6                                  # cosseno 1,0 -> nota 0,069: entre NOTA_MIN e NOTA_APOIO

    dados = tmp_path / "dados"
    arm, cfg = Armazem(dados=dados), _cfg(dados)
    _material(tmp_path, arm)
    vz = Fraco()
    assert BF.indexar_na_leitura(cfg, arm, "p1", vetorizador=vz)["feito"]
    com_acervo = BR.buscar(cfg, arm, ["azul"], projeto="p1", acervo=True, vetorizador=vz)["azul"]
    assert com_acervo and BR.NOTA_MIN <= com_acervo[0]["nota"] < BR.NOTA_APOIO
    assert BR.buscar(cfg, arm, ["azul"], projeto="p1", acervo=False, vetorizador=vz)["azul"] == []
    assert BR.buscar(cfg, arm, ["azul"], projeto="p1", acervo=False, minimo=0.02, vetorizador=vz)["azul"]      # explícito manda


# ================================================================== (b) júri cego automático
def _edl_base():
    return json.loads(EXEMPLO_EDL.read_text(encoding="utf-8"))


def _qa(primeiro=0.3, maior=2.0, buracos=0, aprovado=True):
    ch = [{"id": "retencao", "ok": True, "bloqueia": False,
           "valor": {"primeiro_estimulo_s": primeiro, "maior_trecho": {"t0": 0, "t1": maior, "dur": maior}, "convite": {"ok": True},
                     "trechos_longos": [], "energia": {"buracos": [{"dur": 1.2}] * buracos}, "fecho": {"longo": False}}}]
    for cid in ("fatos", "legenda_x_fala", "voz_externa"):
        ch.append({"id": cid, "ok": True, "bloqueia": True})
    return {"aprovado": aprovado, "checagens": ch}


def _arm_local(dados):
    from motor import config
    from motor.provedores.armazenamento_local import ArmazenamentoLocal
    return ArmazenamentoLocal(config.carregar())


def test_juri_compara_com_a_anterior_aprovada_e_nao_com_tentativa_reprovada(dados):
    from motor.etapas.qa import juri_cego as J
    arm = _arm_local(dados)
    boa, tentativa, nova = _edl_base(), _edl_base(), _edl_base()
    tentativa["duracao"], nova["duracao"] = 10.5, 11.0
    arm.gravar_json("saidas/p1/v1/edl.json", boa)
    arm.gravar_json("saidas/p1/v1/qa.json", _qa())                                   # aprovada
    arm.gravar_json("saidas/p1/v2/edl.json", tentativa)
    arm.gravar_json("saidas/p1/v2/qa.json", _qa(aprovado=False))                     # tentativa interna reprovada
    arm.gravar_json("saidas/p1/v3/edl.json", nova)
    assert J.anterior(arm, "p1", "v3") == "v2"                                       # o de antes: qualquer uma com EDL
    assert J.anterior_aprovada(arm, "p1", "v3") == "v1"                              # o novo: só a que passou
    item = J.aviso_da_conferencia(arm, "p1", "v3", qa=_qa(primeiro=2.0, maior=6.0, buracos=2))
    assert item["id"] == "juri_cego" and item["bloqueia"] is False and item["ok"] is False
    assert item["valor"]["veredito"] == "pior" and item["valor"]["contra"] == "v1" and item["valor"]["pior_em"]
    assert "pior que a anterior aprovada" in item["detalhe"] and "piorou em" in item["detalhe"] and "v1" not in item["detalhe"]
    g = arm.ler_json("saidas/p1/v3/juri_cego.json")
    assert g["anterior"] == "v1" and g["veredito"] == "pior" and g["bloqueia"] is False and g["custo_usd"] == 0.0
    melhor = J.aviso_da_conferencia(arm, "p1", "v3", qa=_qa(primeiro=0.1, maior=1.0), gravar=False)
    assert melhor["ok"] is True and melhor["valor"]["veredito"] in ("melhor", "igual")
    # versão reprovada não é julgada; primeira aprovada do projeto não tem com quem comparar
    assert J.aviso_da_conferencia(arm, "p1", "v3", qa=_qa(aprovado=False)) is None
    assert J.aviso_da_conferencia(arm, "p1", "v1", qa=_qa()) is None


def test_juri_le_o_estado_das_versoes_no_banco(dados):
    """Com o banco: 'tentativa_reprovada' e 'reprovada_qa' ficam de fora mesmo com qa.json antigo dizendo aprovado."""
    from motor import banco, config
    from motor.etapas.qa import juri_cego as J
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado) VALUES ('p1','t',?,?)", (t, t))
    for vid, est in (("v1", "entregue"), ("v2", "tentativa_reprovada"), ("v3", "montada")):
        con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (vid, "p1", est, t))
    arm = _arm_local(dados)
    for vid in ("v1", "v2", "v3"):
        arm.gravar_json(f"saidas/p1/{vid}/edl.json", _edl_base())
        arm.gravar_json(f"saidas/p1/{vid}/qa.json", _qa())               # o arquivo diz aprovado até na tentativa
    assert J.anterior_aprovada(arm, "p1", "v3", con=con) == "v1"
    assert J.anterior_aprovada(arm, "p1", "v3") == "v2"                  # sem o banco: só o qa.json


def _versao_para_qa(dados, n_versoes=2):
    from motor import banco, config
    from motor.etapas.montagem.comum import sha256_arquivo  # noqa: F401
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    t = banco.agora_iso()
    con.execute("INSERT OR IGNORE INTO projetos (id, nome, criado, atualizado) VALUES ('p1','t',?,?)", (t, t))
    arm = _arm_local(dados)
    for k in range(1, n_versoes + 1):
        edl = _edl_base()
        edl["duracao"] = float(edl.get("duracao") or 10) + k * 0.01
        con.execute("INSERT OR IGNORE INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)",
                    (f"v{k}", "p1", "aprovada_qa" if k < n_versoes else "montada", t))
        arm.gravar(f"saidas/p1/v{k}/edl.json", io.BytesIO(json.dumps(edl).encode()))
        arm.gravar(f"saidas/p1/v{k}/final.mp4", io.BytesIO(f"filme {k}".encode()))
        arm.gravar(f"saidas/p1/v{k}/montagem.json", io.BytesIO(b'{"chaves": {}}'))
    arm.gravar_json("saidas/p1/v1/qa.json", {"versao": "1", "projeto": "p1", "video": "v", **_qa()})
    ctx = types.SimpleNamespace(projeto="p1", alvo=f"v{n_versoes}", armazenamento=arm, con=con, cfg=cfg, progresso=lambda *a, **k: None)
    return ctx, arm, con


def test_conferencia_aprovada_roda_o_juri_sozinha_e_ele_so_avisa(dados, monkeypatch):
    """O júri entra no fim da conferência: aviso na coluna da versão, na saída do job e em juri_cego.json. Nunca muda o
    `aprovado`, nunca bloqueia; versão reprovada não é julgada."""
    from motor.etapas import qa
    veredito = {"aprovado": True}

    def conferir_falso(final, edl, cfg, **kw):
        ret = {"id": "retencao", "ok": True, "bloqueia": False,
               "valor": {"primeiro_estimulo_s": 2.5, "maior_trecho": {"t0": 0, "t1": 7.0, "dur": 7.0}, "convite": {"ok": True},
                         "trechos_longos": [], "energia": {"buracos": [{"dur": 1.2}] * 2}, "fecho": {"longo": False}}}
        outras = [{"id": n, "ok": veredito["aprovado"] or n != "lufs", "bloqueia": True} for n in qa.CHECAGENS if n != "retencao"]
        return {"versao": "1", "projeto": "p1", "video": "saidas/p1/v2/final.mp4", "aprovado": veredito["aprovado"],
                "checagens": outras + ([ret] if "retencao" in qa.CHECAGENS else [])}
    monkeypatch.setattr(qa, "conferir", conferir_falso)
    ctx, arm, con = _versao_para_qa(dados)
    r = qa.etapa_qa(ctx)
    assert r["aprovado"] is True                                              # o júri não segura
    assert r["juri_cego"]["veredito"] in ("melhor", "igual", "pior") and r["juri_cego"]["aviso"].startswith("júri cego:")
    assert arm.existe("saidas/p1/v2/juri_cego.json")
    col = json.loads(con.execute("SELECT qa, estado FROM versoes WHERE projeto='p1' AND id='v2'").fetchone()["qa"])
    item = next(x for x in col["checagens"] if x["id"] == "juri_cego")
    assert item["bloqueia"] is False and col["aprovado"] is True
    assert con.execute("SELECT estado FROM versoes WHERE projeto='p1' AND id='v2'").fetchone()["estado"] == "aprovada_qa"
    # o relatório guardado continua dentro do contrato (id novo só entra quando o schema aceitar)
    from validar import erros
    assert not erros("qa", json.loads(pathlib.Path(arm.caminho_local("saidas/p1/v2/qa.json")).read_text(encoding="utf-8")))
    # reaproveitada: o aviso continua aparecendo
    r2 = qa.etapa_qa(ctx)
    assert r2.get("reaproveitado") and r2["juri_cego"]["veredito"] == r["juri_cego"]["veredito"]
    # reprovada: nada de júri, e o júri nunca libera
    veredito["aprovado"] = False
    arm.gravar("saidas/p1/v2/final.mp4", io.BytesIO(b"filme 2 de novo"))
    arm.apagar("saidas/p1/v2/juri_cego.json")
    r3 = qa.etapa_qa(ctx)
    assert r3["aprovado"] is False and "juri_cego" not in r3 and not arm.existe("saidas/p1/v2/juri_cego.json")
    assert con.execute("SELECT estado FROM versoes WHERE projeto='p1' AND id='v2'").fetchone()["estado"] == "reprovada_qa"


def test_juri_desligado_e_juri_que_quebra_nao_mudam_a_conferencia(dados, monkeypatch):
    from motor.etapas import qa
    from motor.etapas.qa import juri_cego as J
    rel = {"versao": "1", "projeto": "p1", "video": "v", "aprovado": True, "checagens": []}
    ctx = types.SimpleNamespace(con=None, cfg=None, projeto="p1")
    monkeypatch.setattr(J, "aviso_da_conferencia", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("quebrou")))
    assert qa.juri_no_fim(ctx, None, "p1", "v2", rel) is None and rel["aprovado"] is True and rel["checagens"] == []
    monkeypatch.setenv("EDITOR_JURI_CEGO", "0")
    assert qa.juri_no_fim(ctx, None, "p1", "v2", rel) is None


@pytest.mark.skipif(not (ONDA7 / "qa_v9.json").exists(), reason="caso real do Super Kal fora do disco")
def test_juri_no_caso_real_do_super_kal_v9_contra_v8(dados):
    """Só leitura do caso real (/tmp/claude-0/onda7): o júri roda nos relatórios de verdade e devolve um veredito legível."""
    from motor.etapas.qa import juri_cego as J
    arm = _arm_local(dados)
    for k in (8, 9):
        arm.gravar_json(f"saidas/pk/v{k}/edl.json", json.loads((ONDA7 / f"edl_v{k}.json").read_text(encoding="utf-8")))
        qa_k = json.loads((ONDA7 / f"qa_v{k}.json").read_text(encoding="utf-8"))
        arm.gravar_json(f"saidas/pk/v{k}/qa.json", {**qa_k, "aprovado": True})       # como se as duas tivessem passado
    item = J.aviso_da_conferencia(arm, "pk", "v9", qa={**json.loads((ONDA7 / "qa_v9.json").read_text(encoding="utf-8")), "aprovado": True})
    assert item and item["valor"]["veredito"] in ("melhor", "igual", "pior") and item["bloqueia"] is False
    assert item["valor"]["comparados"] and item["detalhe"].startswith("júri cego:")


# ================================================================== (c) roteador perguntado pelo fluxo
def _reg(*ferramentas, atual=None):
    return {"funcoes": {"f": {"nome": "F", "atual": atual, "ferramentas": list(ferramentas)}}}


def _f(fid, tipo="local", q=8.0, medida=True, custo=0.0, **kw):
    return {"id": fid, "nome": fid, "tipo": tipo, "qualidade": q, "medida": medida, "custo_usd": custo, "fonte_qualidade": "teste", **kw}


def _todas(f):
    return True, "ok"


def test_no_fluxo_sem_ferramenta_nova_o_padrao_de_hoje_nao_muda(tmp_path, monkeypatch):
    from motor import ferramentas_registro as R
    cfg = _cfg(tmp_path)
    monkeypatch.delenv("EDITOR_FERRAMENTAS_PAGAS", raising=False)
    reg = _reg(_f("de_sempre", q=6.0), _f("nova", q=9.0), atual="de_sempre")
    so_a_de_sempre = lambda f: (f["id"] == "de_sempre", "falta o modelo")  # noqa: E731
    e = R.no_fluxo(cfg, "f", 8.0, padrao="de_sempre", reg=reg, disponivel_fn=so_a_de_sempre)
    assert e["usar"] == "de_sempre" and e["mudou"] is False                   # nada acima do piso roda: fica a atual
    e2 = R.no_fluxo(cfg, "f", 8.0, padrao="de_sempre", reg=reg, disponivel_fn=_todas)
    assert e2["usar"] == "nova" and e2["mudou"] is True                       # a nova está disponível: entra
    # função que não existe, registro ilegível: cai no padrão, sem levantar
    e3 = R.no_fluxo(cfg, "funcao_que_nao_existe", 8.0, padrao="de_sempre")
    assert e3["usar"] == "de_sempre" and e3["erro"]
    monkeypatch.setenv("EDITOR_ROTEADOR", "0")
    assert R.no_fluxo(cfg, "f", 8.0, padrao="de_sempre", reg=reg, disponivel_fn=_todas)["usar"] == "de_sempre"


def test_no_fluxo_paga_so_com_o_pode_saldo_conferido_e_dentro_do_teto(tmp_path, monkeypatch):
    from motor import ferramentas_registro as R
    cfg = _cfg(tmp_path)
    reg = _reg(_f("gratis", q=6.0), _f("paga", tipo="api", q=9.0, medida=True, custo=0.30, saldo={"servico": "fal"}), atual="gratis")
    saldo_bom = lambda s: {"saldo_usd": 10.0}  # noqa: E731
    monkeypatch.delenv("EDITOR_FERRAMENTAS_PAGAS", raising=False)
    e = R.no_fluxo(cfg, "f", 0.0, padrao="gratis", reg=reg, disponivel_fn=_todas, saldo_fn=saldo_bom, projeto="p1", versao="v1")
    assert e["usar"] == "gratis" and e["teto"] is None                       # sem o "pode" na variável, nem com saldo
    monkeypatch.setenv("EDITOR_FERRAMENTAS_PAGAS", "1")
    e = R.no_fluxo(cfg, "f", 0.0, padrao="gratis", reg=reg, disponivel_fn=_todas, saldo_fn=saldo_bom, projeto="p1", versao="v1")
    assert e["usar"] == "paga" and e["saldo_conferido"] is True and e["teto"] == {"teto_usd": 0.5, "gasto_usd": 0.0, "cabe_usd": 0.5}
    assert R.usou(cfg, e, projeto="p1", versao="v1", custo_usd=0.30)          # o uso entra com o custo
    assert R.gasto_da_versao(cfg, "p1", "v1") == 0.30
    e = R.no_fluxo(cfg, "f", 0.0, padrao="gratis", reg=reg, disponivel_fn=_todas, saldo_fn=saldo_bom, projeto="p1", versao="v1")
    assert e["usar"] == "gratis" and any("fora do teto da versão" in a for a in e["avisos"])      # 0,30 + 0,30 > 0,50
    assert R.no_fluxo(cfg, "f", 0.0, padrao="gratis", reg=reg, disponivel_fn=_todas, saldo_fn=saldo_bom, projeto="p1", versao="v2")["usar"] == "paga"
    sem_saldo = lambda s: {"saldo_usd": 0.0}  # noqa: E731
    assert R.no_fluxo(cfg, "f", 0.0, padrao="gratis", reg=reg, disponivel_fn=_todas, saldo_fn=sem_saldo, projeto="p1", versao="v2")["usar"] == "gratis"
    monkeypatch.setenv("EDITOR_FERRAMENTAS_TETO_USD", "0.10")
    assert R.no_fluxo(cfg, "f", 0.0, padrao="gratis", reg=reg, disponivel_fn=_todas, saldo_fn=saldo_bom, projeto="p1", versao="v2")["usar"] == "gratis"
    # preço ainda não conferido nunca entra com teto
    reg2 = _reg(_f("gratis", q=6.0), _f("sem_preco", tipo="api", q=9.0, custo=None, saldo={"servico": "fal"}), atual="gratis")
    assert R.no_fluxo(cfg, "f", 0.0, padrao="gratis", reg=reg2, disponivel_fn=_todas, saldo_fn=saldo_bom)["usar"] == "gratis"


def test_conector_do_dono_nunca_e_chamado_vira_sugestao_registrada(tmp_path):
    from motor import ferramentas_registro as R
    cfg = _cfg(tmp_path)
    reg = _reg(_f("local", q=6.0), _f("conector_top", tipo="conector", q=9.5, plataforma="DaVinci AI"), atual="local")
    e = R.no_fluxo(cfg, "f", 0.0, padrao="local", reg=reg, disponivel_fn=_todas, projeto="p1", versao="v3")
    assert e["usar"] == "local" and e["sugestao"] is True and e["tipo"] == "local"
    sug = R.ler_sugestoes(cfg)
    assert len(sug) == 1 and sug[0]["ferramenta"] == "conector_top" and sug[0]["seguiu_com"] == "local" and sug[0]["projeto"] == "p1"
    assert "fora do servidor" in sug[0]["frase"]
    R.no_fluxo(cfg, "f", 0.0, padrao="local", reg=reg, disponivel_fn=_todas, projeto="p1", versao="v4")
    assert len(R.ler_sugestoes(cfg)) == 1                                    # a remontagem não repete a sugestão


def test_transcricao_pergunta_ao_roteador_e_liga_a_testemunha_so_com_o_modelo(dados, monkeypatch):
    """Antes: a segunda opinião só entrava com EDITOR_TRANSCRICAO=faster-whisper+parakeet. Agora o roteador liga quando o
    onnx-asr e o modelo estão no volume, e sem eles a transcrição é a de sempre."""
    from motor import config, provedores as P
    from motor import ferramentas_registro as R
    monkeypatch.delenv("EDITOR_TRANSCRICAO", raising=False)
    cfg = config.carregar()
    monkeypatch.setattr(R, "disponivel", lambda f, cfg=None: (f.get("id") == "faster_whisper", "falta o modelo"))
    nome, dec = P.transcricao_no_fluxo(cfg)
    assert nome == "faster-whisper" and dec["testemunha"] is False
    monkeypatch.setattr(R, "disponivel", lambda f, cfg=None: (f.get("id") in ("faster_whisper", "parakeet_tdt"), "ok"))
    nome, dec = P.transcricao_no_fluxo(cfg)
    assert nome == "faster-whisper+parakeet" and dec["testemunha"] is True
    monkeypatch.setenv("EDITOR_ROTEADOR", "0")
    assert P.transcricao_no_fluxo(cfg)[0] == "faster-whisper"                # saída de emergência
    monkeypatch.delenv("EDITOR_ROTEADOR")
    monkeypatch.setenv("EDITOR_TRANSCRICAO", "parakeet-onnx")                # o que o dono fixou manda
    nome, dec = P.transcricao_no_fluxo(config.carregar())
    assert nome == "parakeet-onnx" and "fixado pelo dono" in dec["porque"]


def test_transcricao_feita_registra_o_uso_com_custo(dados, monkeypatch):
    from motor import config
    from motor import ferramentas_registro as R
    from motor.etapas import analise as AN
    cfg = config.carregar()
    monkeypatch.setitem(AN._CACHE, "decisao_transcricao", {"nome": "faster-whisper"})
    AN._registrar_transcricao(cfg, object(), "p1", 12.3, 60.0)
    usos = R.ler_usos(cfg)
    assert usos and usos[-1]["ferramenta"] == "faster_whisper" and usos[-1]["projeto"] == "p1" and usos[-1]["custo_usd"] == 0.0
    assert "12.3 s" in usos[-1]["detalhe"]


def _beat_this_falso(tmp_path) -> pathlib.Path:
    exe = tmp_path / "beat_this"
    linhas = "".join(f"{0.5 * i:.3f}\\t{i % 4 + 1}\\n" for i in range(24))
    exe.write_text("#!/bin/sh\nwhile [ $# -gt 0 ]; do if [ \"$1\" = \"-o\" ]; then shift; out=\"$1\"; fi; shift; done\n"
                   f"printf '{linhas}' > \"$out\"\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return exe


def test_batida_pergunta_ao_roteador_e_registra_o_uso(tmp_path, monkeypatch):
    from motor import ferramentas_registro as R
    from motor.ferramentas import batidas as BT
    dados = tmp_path / "dados"
    monkeypatch.setenv("EDITOR_DADOS", str(dados))
    monkeypatch.setenv("EDITOR_BEAT_THIS", str(_beat_this_falso(tmp_path)))
    wav = tmp_path / "faixa.wav"
    wav.write_bytes(b"RIFF")
    assert BT.ferramenta_da_batida()["usar"] == "beat_this"
    g = BT.medir(wav, 12.0)
    assert g and g["bpm"] == 120.0 and g["grade_fonte"] == "beat_this"
    usos = R.ler_usos(_cfg(dados))
    assert usos[-1]["ferramenta"] == "beat_this" and usos[-1]["custo_usd"] == 0.0 and "120.0 bpm" in usos[-1]["detalhe"]
    # desligada à mão no roteador: o detector de antes (None), sem rodar o programa
    monkeypatch.setenv("EDITOR_FERRAMENTAS_DESLIGADAS", "beat_this")
    assert BT.ferramenta_da_batida()["usar"] == "detector_atual" and BT.medir(wav, 12.0) is None
    monkeypatch.delenv("EDITOR_FERRAMENTAS_DESLIGADAS")
    # sem o programa: o padrão de hoje (None = detector de antes), sem erro
    monkeypatch.setenv("EDITOR_BEAT_THIS", str(tmp_path / "nao_existe"))
    monkeypatch.setattr(BT, "PADRAO_EXE", str(tmp_path / "nao_existe_tambem"))
    monkeypatch.setenv("PATH", str(tmp_path / "vazio"))
    assert BT.ferramenta_da_batida()["usar"] == "detector_atual" and BT.medir(wav, 12.0) is None


def test_recorte_de_pessoa_pergunta_ao_roteador(tmp_path, monkeypatch):
    from motor import ferramentas_registro as R
    from motor.etapas import pessoa as PES
    cfg = _cfg(tmp_path / "dados")
    monkeypatch.setattr(PES, "_modelo", lambda cfg: pathlib.Path("/modelo/rvm.onnx"))
    monkeypatch.setenv("EDITOR_BIREFNET", str(tmp_path / "nao_existe.onnx"))
    assert PES.ferramenta_do_recorte(cfg)["usar"] == "rvm"
    assert PES.ferramenta_do_recorte(cfg, uso="quadro_chave")["usar"] == "rvm"          # sem o BiRefNet no disco: o de sempre
    bire = tmp_path / "birefnet.onnx"
    bire.write_bytes(b"x")
    monkeypatch.setenv("EDITOR_BIREFNET", str(bire))
    e = PES.ferramenta_do_recorte(cfg, uso="quadro_chave", projeto="p1", versao="v1")
    assert e["usar"] == "birefnet_lite" and e["mudou"] is True
    assert PES.ferramenta_do_recorte(cfg)["usar"] == "rvm"                              # em vídeo o BiRefNet não concorre
    # Photoshop e Picsart (conectores do dono) nunca são chamados: no máximo viram sugestão
    assert all(s["tipo"] == "conector" for s in R.ler_sugestoes(cfg))
    # o filme que pede máscara registra o uso do RVM
    monkeypatch.setattr(PES, "Recortador", lambda cfg: "recortador")
    edl = {"projeto": "p1", "origem": {"versao": "v1"}, "planos": [{"pessoa": {"pele": 0.5}}], "motion": []}
    assert PES.recortador_para(edl, cfg) == "recortador"
    assert R.ler_usos(cfg)[-1]["ferramenta"] == "rvm" and R.ler_usos(cfg)[-1]["versao"] == "v1"
    assert PES.recortador_para({"planos": [{}], "motion": []}, cfg) is None             # filme sem máscara: nada carrega


def test_upscale_do_master_pergunta_ao_roteador_e_segue_em_lanczos(tmp_path, monkeypatch):
    from motor import ferramentas_registro as R
    from motor.etapas.montagem import master as MA
    cfg = _cfg(tmp_path / "dados")
    monkeypatch.delenv("EDITOR_FERRAMENTAS_PAGAS", raising=False)
    e = MA.ferramenta_do_upscale(cfg, "p1", "v1")
    assert e["usar"] == "lanczos"
    sug = R.ler_sugestoes(cfg)                                                # o conector melhor fica como sugestão ao dono
    assert sug and sug[0]["funcao"] == "upscale" and sug[0]["tipo"] == "conector"


def test_musica_gerada_registra_o_uso_sem_lancar_o_gasto_duas_vezes(tmp_path, monkeypatch):
    from motor import ferramentas_registro as R
    cfg = _cfg(tmp_path / "dados")
    lancados = []
    from motor.cerebro import gastos
    monkeypatch.setattr(gastos, "registrar", lambda *a, **k: lancados.append((a, k)))
    assert R.registrar_uso(cfg, "lyria_3_pro", projeto="p1", versao="v1", custo_usd=0.08, livro=False)
    assert lancados == [] and R.gasto_da_versao(cfg, "p1", "v1") == 0.08         # conta no teto, não entra duas vezes no livro
    assert R.registrar_uso(cfg, "lyria_3_pro", projeto="p1", versao="v1", custo_usd=0.08)
    assert len(lancados) == 1


# ================================================================== (d) fila de geração no fluxo
def test_fila_guarda_custo_estimado_teto_e_estado(dados, monkeypatch):
    from motor.ferramentas import fila_geracao as FG
    monkeypatch.delenv("EDITOR_FERRAMENTAS_TETO_USD", raising=False)
    arm = _arm_local(dados)
    p = FG.gravar(arm, funcao="broll", ferramenta="kling_higgsfield", prompt="mão pegando fruta", formato={"w": 1080, "h": 1920},
                  onde_entra={"bloco": "B2"}, projeto="p1", versao="v7", interna=True)
    assert p["estado"] == "aberto" and p["custo_estimado_usd"] == 0.35 and p["teto_usd"] == 0.5 and p["dentro_do_teto"] is True
    assert p["versao"] is None and p["versao_tecnica"] == "v7"               # tentativa interna: o número não vai para a tela
    caro = FG.gravar(arm, funcao="musica", ferramenta="lyria_3_pro", prompt="trilha", formato=None, onde_entra=None, projeto="p1",
                     versao="v2", custo_estimado_usd=0.80)
    assert caro["dentro_do_teto"] is False and caro["versao"] == "v2"
    sem_preco = FG.gravar(arm, funcao="voz", ferramenta="elevenlabs_voz", prompt="olá", formato=None, onde_entra=None, projeto="p1")
    assert sem_preco["custo_estimado_usd"] is None and sem_preco["preco_a_conferir"] is True and sem_preco["dentro_do_teto"] is None
    r = FG.resumo(arm, "p1")
    assert r["abertos"] == 3 and r["custo_estimado_usd"] == 1.15 and r["preco_a_conferir"] == 1 and r["fora_do_teto"] == [caro["id"]]


def test_pedidos_do_filme_entram_na_fila_sem_gastar(dados, monkeypatch):
    from motor import config
    from motor import ferramentas_registro as R
    from motor.ferramentas import fila_geracao as FG
    monkeypatch.delenv("EDITOR_FERRAMENTAS_PAGAS", raising=False)
    cfg, arm = config.carregar(), _arm_local(dados)
    edl = {"formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 28.0, "trilha": None,
           "origem": {"conceito": "feira animada, alegre",
                      "avisos": ["apoio por frase «mão pegando fruta» no bloco B2: nenhuma imagem do material serve; o item saiu e o bloco segue",
                                 "fala F03.10: sem pausa antes da palavra"]}}
    ps = FG.pedidos_do_filme(cfg, arm, "p1", "v4", edl, interna=True, direcao={"locucao": "Só hoje, tudo pela metade."})
    funcoes = sorted(x["funcao"] for x in ps)
    assert funcoes == ["broll", "musica", "voz"]
    assert all(x["estado"] == "aberto" and "custo_estimado_usd" in x and x["teto_usd"] == 0.5 and x["versao_tecnica"] == "v4" for x in ps)
    broll = next(x for x in ps if x["funcao"] == "broll")
    assert broll["prompt"] == "mão pegando fruta" and broll["onde_entra"]["bloco"] == "B2"
    assert not [u for u in R.ler_usos(cfg) if float(u.get("custo_usd") or 0) > 0]      # nada foi gasto
    # a remontagem não duplica; filme com trilha e pedido "sem música" não pedem música
    assert [x["id"] for x in FG.pedidos_do_filme(cfg, arm, "p1", "v5", edl, direcao={"locucao": "Só hoje, tudo pela metade."})] == [x["id"] for x in ps]
    com_trilha = {**edl, "trilha": {"chave": "biblioteca/trilhas/a.wav"}, "origem": {}}
    assert FG.pedidos_do_filme(cfg, arm, "p2", "v1", com_trilha) == []
    assert FG.pedidos_do_filme(cfg, arm, "p3", "v1", {**edl, "origem": {}}, pedido={"texto": "quero sem música"}) == []
    # lixo no lugar do EDL: lista vazia, sem levantar
    assert FG.pedidos_do_filme(cfg, arm, "p4", "v1", None) == []


def test_ganchos_do_pipeline_nao_travam_nem_derrubam_o_fluxo(dados, monkeypatch):
    """Depois da direção: fila e roteador, fora da transação. Falha de gancho nunca vira falha da etapa."""
    from motor import banco, config, pipeline
    from motor import ferramentas_registro as R
    from motor.ferramentas import fila_geracao as FG
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, criado, atualizado, dados) VALUES ('p1','t',?,?,?)", (t, t, json.dumps({"pedido": {"texto": "reel"}})))
    arm = _arm_local(dados)
    edl = {"projeto": "p1", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 30.0, "trilha": {"chave": "biblioteca/trilhas/feira.wav"},
           "origem": {"avisos": ["C04: rampa a 0,40x pedida, mas a fonte tem 30 fps; vai a 0,95x (câmera lenta de verdade precisa de 71 fps)",
                                 "apoio por frase «caixa registradora» no bloco B3: nenhuma imagem do material serve; o item saiu e o bloco segue"]}}
    arm.gravar_json("saidas/p1/v2/edl.json", edl)
    ctx = types.SimpleNamespace(con=con, cfg=cfg, armazenamento=arm, projeto="p1", job={"projeto": "p1", "etapa": "direcao"})
    feito = pipeline.apos_etapa(ctx, "direcao", {"versao": "v2"})
    assert len(feito["fila"]) == 1 and FG.ler(arm, feito["fila"][0])["funcao"] == "broll"
    assert feito["roteador"]["musica"]["usar"] == "acervo_biblioteca" and feito["roteador"]["camera_lenta"]["usar"] == "mistura_quadros"
    assert any(u["ferramenta"] == "acervo_biblioteca" and u["versao"] == "v2" and u["custo_usd"] == 0.0 for u in R.ler_usos(cfg))
    assert pipeline.apos_etapa(ctx, "direcao", {"sem_versao": True, "versao": "v2"}) == {}
    assert pipeline.apos_etapa(ctx, "montagem", {}) == {}
    # gancho que quebra: o erro fica no retorno, nada levanta
    monkeypatch.setattr(FG, "pedidos_do_filme", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("fila fora do ar")))
    assert "RuntimeError" in pipeline.apos_etapa(ctx, "direcao", {"versao": "v2"})["erro"]
    monkeypatch.setenv("EDITOR_GANCHOS_ONDA8", "0")
    assert pipeline.apos_etapa(ctx, "direcao", {"versao": "v2"}) == {}
    monkeypatch.delenv("EDITOR_GANCHOS_ONDA8")
    con.execute("BEGIN IMMEDIATE")                                           # etapa que deixou transação aberta: o gancho não segura a trava
    assert "pulado" in pipeline.apos_etapa(ctx, "direcao", {"versao": "v2"})
    con.execute("ROLLBACK")


def test_gancho_da_analise_sem_modelo_pula_e_registra(dados, monkeypatch):
    from motor import banco, config, pipeline
    monkeypatch.delenv("EDITOR_SIGLIP", raising=False)
    monkeypatch.delenv("EDITOR_VISAO_PY", raising=False)
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    ctx = types.SimpleNamespace(con=con, cfg=cfg, armazenamento=_arm_local(dados), projeto="p1", job={"projeto": "p1", "etapa": "analise"})
    feito = pipeline.apos_etapa(ctx, "analise", {})
    assert feito["broll"]["feito"] is False and "SigLIP" in feito["broll"]["motivo"]


def test_worker_chama_os_ganchos_depois_da_etapa():
    """O gancho está ligado no worker (dentro do batimento, antes de fechar a etapa), e não só disponível por comando."""
    import inspect

    from motor import worker
    fonte = inspect.getsource(worker.rodar_um)
    assert "pipeline.apos_etapa(ctx_job, et, saida)" in fonte
    assert fonte.index("pipeline.apos_etapa(") < fonte.index("_transacao(con, fechar)")
