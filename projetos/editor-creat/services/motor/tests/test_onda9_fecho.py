"""16/12 (fecho da onda 9): os achados dos revisores das duas frentes, cada um com o caso que falhava no código da frente e passa
agora. Super Kal p_89aa45e10e, "filme do Léo" (relatórios, EDLs, análises e áudio reais em /tmp/claude-0; pulam fora daqui).

Conserto e cota:
- a exceção «só o dono decide» (o diretor já trocou o trecho da fala cortada e ele voltou) não some mais no ramo «nenhuma pausa»: a
  versão sai com o apoio mudo pela regra fixa e o portão para e pergunta, em vez de ceder a volta ao diretor pago (que repetia até
  o teto total);
- a regra fixa (apoio com conversa entra mudo) atravessa o diretor pelo TRECHO DA FONTE medido (a direção nova renumera os planos);
- a barrada no portão não gasta a vaga da 3a montagem (v16 e v17 montadas e reprovadas, v18 barrada: a v19 ainda monta);
- a regra fixa ganha no máximo UMA montagem a mais, nunca quando já falhou no mesmo ponto nem com o cérebro fixture;
- a frase ao dono só promete «confiro de novo sozinho» quando a volta acontece;
- partir o take na emenda não duplica flash/tremor nem faz o fundo da pessoa recortada voltar ao começo.
Antes do render:
- o fecho tipográfico com a parte menor longa fica na zona segura (o checar do kit reprovava em x 962), e o cartão longo continua
  mexendo (velocidade fixa, vai e volta);
- a régua da legenda é a mesma nos três lugares (nomes do vocabulário no EDL, léxico das fontes da voz no conserto), pune a
  incerta e não a rara (piso da palavra comum, segunda transcrição para a confiança média);
- o rosto pela análise só conta dentro do recorte do filme, e sem rosto medido o portão não segura (fica para a conferência)."""
from __future__ import annotations

import copy
import json
import pathlib
import shutil
import subprocess

import pytest
from test_onda7_portao import (
    FALA_B6,
    Esteira,
    _estado,
    _portao_falha,
    _projeto,
    _versoes,
)

from motor import banco, config, pipeline
from motor.api import motivos_qa
from motor.etapas import conserto_local as CL
from motor.etapas.qa import cobertura_sintonia as CS
from motor.etapas.qa import legenda_palavras as LP

SK = pathlib.Path("/tmp/claude-0/sk")
REAL = pathlib.Path("/tmp/claude-0/onda7")
KIT = pathlib.Path(__file__).resolve().parents[3] / "packages" / "kit"


def _json(arq: pathlib.Path) -> dict:
    if not arq.exists():
        pytest.skip(f"sem {arq}: dado real do Super Kal fora desta máquina")
    return json.loads(arq.read_text(encoding="utf-8"))


def _fontes_reais(tmp_path: pathlib.Path, edl: dict) -> dict:
    edl = copy.deepcopy(edl)
    for fid, f in edl["fontes"].items():
        n = fid[1:].zfill(3)
        wav, ana = REAL / "fontes" / f"a{n}.wav", REAL / "analises" / f"a{n}_analise.json"
        if not wav.exists() or not ana.exists():
            pytest.skip(f"sem o áudio ou a análise real de {fid}")
        d = tmp_path / "fontes" / fid
        d.mkdir(parents=True, exist_ok=True)
        (d / "audio.wav").symlink_to(wav)
        (d / "analise.json").write_bytes(ana.read_bytes())
        f["audio"] = f["chave"] = str(d / "audio.wav")
    return edl


def _palavras_reais() -> dict:
    from motor.etapas.resolvedor import palavras_do_arquivo
    out = {}
    for i in range(1, 5):
        out[f"C0{i}"] = palavras_do_arquivo(_json(REAL / "analises" / f"a00{i}_analise.json"))
    return out


def _ve_v19() -> dict:
    return next(c for c in _json(SK / "v19qa.json")["checagens"] if c["id"] == "voz_externa")


# ================================================================== conserto: a exceção do dono e a regra fixa
def test_fala_que_so_o_dono_decide_nao_cede_ao_diretor_e_o_apoio_mudo_fica(tmp_path):
    """O caso do revisor, com o EDL real da v16, o áudio real e o relatório real da v19: P29 (C04 33,01 s) com conversa no som direto
    e a fala cortada de B2.1.0 (C01 56,77 s) cujo trecho o diretor JÁ trocou e não dá para tirar (memória: todas as saídas locais,
    o diretor e o tirar já tentados). Antes: o ramo «nenhuma pausa achada» apagava a exceção, o conserto cedia a volta inteira ao
    diretor (feitos [], DIAGNOSTICO cede_ao_diretor) e o apoio mudo se perdia. Agora a versão sai com o apoio mudo e só a fala
    (decisão do dono) continua barrando: o portão para e pergunta numa frase."""
    from motor.etapas import audio_vales as AV
    from motor.etapas.montagem.comum import Fontes
    edl = _fontes_reais(tmp_path, _json(SK / "v16" / "edl.json"))
    p29 = next(p for p in edl["planos"] if p["id"] == "P29")
    p29.update({"fonte": "C04", "s0": 33.01, "t0": 62.07, "t1": 63.57, "vel": 1.0, "som_direto_db": -20})
    v = next(x for x in edl["voz"] if x["id"] == "B2.1.0")
    x = {"id": v["id"], "onde": "fim", "s": round(float(v["s1"]), 2), "fonte": v["fonte"], "palavra": "x"}
    a = CL.alvo_fala(x)
    edl.setdefault("origem", {})[CL.MEMORIA] = {"alvos": [], "repetidos": [], "esgotados": [],
                                                "tentou": {a: list(CL.SAIDAS_LOCAIS) + [CL.SAIDA_DIRETOR, CL.SAIDA_TIRAR]}}
    qa = {"regua": AV.REGUA_AUDIO,
          "checagens": [_ve_v19(), {"id": "fala_cortada", "ok": False, "bloqueia": True, "valor": {"problemas": [x]}}]}
    novo, feitos, rest = CL.consertar(edl, qa, fontes=Fontes(edl, None, None), cfg=config.carregar())
    assert "cede_ao_diretor" not in CL.DIAGNOSTICO, CL.DIAGNOSTICO.get("cede_ao_diretor")
    assert rest == ["fala_cortada"] and len(feitos) == 1 and "apoio P29 entra mudo" in feitos[0]
    assert next(p for p in novo["planos"] if p["id"] == "P29")["som_direto_db"] is None
    assert "o diretor já trocou e o trecho voltou" in CL.DIAGNOSTICO["fala_cortada_regua"]


def test_regra_fixa_atravessa_o_diretor_pelo_trecho_da_fonte():
    """A direção nova renumera os planos (o mudo por número de plano se perdia quando o conserto cedia a volta). Com o relatório
    real da v19 (C04 33,01-33,51 e 33,57-34,05 s), o plano NOVO que toca esse trecho da C04 entra mudo, qualquer que seja o número;
    o plano da C04 em outro trecho e o da C03 nos mesmos segundos ficam como estavam."""
    edl = copy.deepcopy(_json(SK / "v16" / "edl.json"))
    base = {"t0": 10.0, "t1": 11.5, "vel": 1.0, "som_direto_db": -20}
    edl["planos"] = [dict(base, id="P41", fonte="C04", s0=32.8), dict(base, id="P42", fonte="C04", s0=10.0, t0=11.5, t1=13.0),
                     dict(base, id="P43", fonte="C03", s0=33.0, t0=13.0, t1=14.5)]
    notas = CL.regra_fixa_no_edl(edl, {"checagens": [_ve_v19()]})
    assert [p["som_direto_db"] for p in edl["planos"]] == [None, -20, -20]
    assert notas and "apoio P41 entra mudo" in notas[0] and "regra do dono" in notas[0]
    assert CL.regra_fixa_no_edl(edl, {"checagens": [FALA_B6]}) == []            # nada de regra fixa: nada muda


def test_a_direcao_de_correcao_aplica_a_regra_fixa(monkeypatch):
    """O gancho na direção paga (etapas/direcao.py, depois de herdar a memória): lê o relatório da tentativa anterior (qa.json, ou o
    portao.json quando ela foi barrada no portão) e chama `regra_fixa_no_edl`. Conferido pelo código-fonte: a direção real precisa
    do cérebro pago."""
    fonte = (pathlib.Path(CL.__file__).parent / "direcao.py").read_text(encoding="utf-8")
    i = fonte.index("conserto_local.herdar_memoria(r[\"edl\"]")
    trecho = fonte[i:i + 1600]
    assert "portao.json" in trecho and "conserto_local.regra_fixa_no_edl(r[\"edl\"], rel_fixa)" in trecho


# ================================================================== cota
class _EsteiraSeq(Esteira):
    """Portão e conferência com respostas por chamada (o Super Kal: v16 e v17 montadas e reprovadas, v18 barrada no portão)."""

    def __init__(self, portoes: list[dict], qas: list[bool]):
        super().__init__(portoes)
        self.qas = list(qas)

    def portao(self, ctx):
        r = self.portoes.pop(0) if self.portoes else None
        return r or {"aprovado": True, "portao": True}

    def qa(self, ctx):
        ok = self.qas.pop(0) if self.qas else True
        self.conferencias.append(ctx.alvo)
        ctx.con.execute("UPDATE versoes SET estado=? WHERE projeto=? AND id=?", ("aprovada_qa" if ok else "reprovada_qa", ctx.projeto, ctx.alvo))
        return {"aprovado": ok, "checagens": [] if ok else [FALA_B6]}


def test_barrada_no_portao_depois_de_duas_montagens_nao_gasta_a_terceira(dados, monkeypatch):
    """Conferência reprova v1 e v2, o portão barra v3: a 3a montagem prometida acontece na v4 e é entregue. Antes: a rodada parava
    na v3 («Parei antes de gastar mais (3 tentativas internas...)»), com 2 montagens só."""
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con)
    e = _EsteiraSeq([None, None, _portao_falha(FALA_B6)], [False, False, True])
    e.rodar(monkeypatch, cfg, con)
    est, d = _estado(con)
    assert [v for v, _ in e.direcoes] == ["v1", "v2", "v3", "v4"] and e.montagens == ["v1", "v2", "v4"] and est == "entregue"
    assert _versoes(con)["v3"] == "tentativa_reprovada" and pipeline.PORTAO_AUTO not in d


def test_terceira_montagem_reprovada_para_mesmo_com_portao_antes(dados, monkeypatch):
    """O teto de montagens continua: v1 e v2 reprovadas, v3 barrada no portão, v4 montada e reprovada -> para (3 montagens)."""
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con)
    e = _EsteiraSeq([None, None, _portao_falha(FALA_B6)], [False, False, False])
    e.rodar(monkeypatch, cfg, con)
    est, d = _estado(con)
    assert e.montagens == ["v1", "v2", "v4"] and est == "reprovado_qa"
    assert d["precisa_de_voce"]["frase"].startswith("Parei antes de gastar mais: ")   # 17/12 (onda 10): sem contar tentativas


def test_regra_fixa_ganha_uma_montagem_a_mais_e_so_uma(dados):
    """Depois de 2 montagens reprovadas, a reprovação que é só regra fixa (o P29 real da v19) volta UMA vez (a 3a montagem extra);
    na seguinte para. E não volta quando já falhou no mesmo ponto, nem com o cérebro fixture. Antes ela voltava até o teto total
    (4 montagens a mais) e passava por cima da guarda do fixture."""
    ve = _ve_v19()
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)

    def reprovar(pid, alvo, **dados_):
        _projeto(con, pid=pid, internas=[alvo], **dados_)
        con.execute("INSERT OR REPLACE INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (alvo, pid, "montada", banco.agora_iso()))
        pipeline.reprovou(con, {"projeto": pid, "alvo": alvo}, {"aprovado": False, "checagens": [ve]}, onde="qa")
        return _estado(con, pid)
    est, d = reprovar("a", "v8", correcoes_auto=2)
    assert est == "dirigindo" and d["correcoes_auto"] == 3
    est, d = reprovar("b", "v9", correcoes_auto=3)
    assert est == "reprovado_qa"
    falha = {"versao": "v7", "onde": "qa", "falhas": pipeline.falhas_da_conferencia({"checagens": [ve]})}   # o mesmo apoio, mesmo ponto
    est, d = reprovar("c", "v8", correcoes_auto=2, laco={"tentativas": [falha]})
    assert est == "reprovado_qa" and d["laco"]["repetida"] == ["voz_externa"], d["laco"]
    est, d = reprovar("e", "v8", correcoes_auto=1, cerebro_ultimo="fixture")
    assert est == "reprovado_qa"
    assert pipeline.cota_da_volta(2, 0, so_regra_fixa=True) is True and pipeline.cota_da_volta(3, 0, so_regra_fixa=True) is False


def test_frase_com_o_editor_parado_nao_promete_conferir_sozinho(dados):
    """A frase da regra fixa diz «eu confiro de novo sozinho» só quando a volta acontece. Parado (teto), diz que parou e pergunta
    se monta de novo; no EDL mandado de fora, diz o que mudar no EDL. Antes a mesma promessa ia nos três casos."""
    ve = _ve_v19()
    assert motivos_qa.frase_do_que_falta([ve]).endswith("e eu confiro de novo sozinho")
    parado = motivos_qa.frase_do_que_falta([ve], parou=True)
    assert "sozinho" not in parado and parado.endswith("mas parei antes de gastar mais tentativas: monto de novo com ele mudo?")
    assert motivos_qa.frase_do_que_falta([ve], externo=True).endswith("mande o EDL de novo com o som direto dele desligado")
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con, internas=["v9"], correcoes_auto=3)
    con.execute("INSERT OR REPLACE INTO versoes (id, projeto, estado, criado) VALUES ('v9','p1','montada',?)", (banco.agora_iso(),))
    pipeline.reprovou(con, {"projeto": "p1", "alvo": "v9"}, {"aprovado": False, "checagens": [ve]}, onde="qa")
    est, d = _estado(con)
    assert est == "reprovado_qa" and d["precisa_de_voce"]["falta"] == parado and d["laco"]["falta"] == parado


def test_refazer_tambem_zera_a_cota_do_portao_na_rodada_nova_do_dono():
    """A rodada nova pedida pelo dono (api/direcao.py) começa com a cota inteira, também a do portão (refazer.py esgota a do portão
    para parar na 1a reprovação)."""
    fonte = (pathlib.Path(pipeline.__file__).parent / "api" / "direcao.py").read_text(encoding="utf-8")
    assert fonte.count('correcoes_auto"] = 0') == fonte.count('.pop("barradas_portao", None)') == 4


# ================================================================== partir na emenda sem duplicar eventos
def test_partir_na_emenda_nao_repete_flash_nem_volta_o_fundo(tmp_path):
    """P24 real da v16 (C03 sobre B4.1.0|B4.1.1, emenda em 43,127 s), com um flash no começo, um tremor no fim e a pessoa recortada
    sobre um fundo da C01 a 10 s: cada evento fica só na parte em que começa (u refeito para a parte) e o fundo da 2a parte continua
    de onde a 1a parou. Antes as duas partes levavam os dois eventos (um flash a mais no meio do take) e o fundo voltava a 10 s."""
    edl = copy.deepcopy(_json(SK / "v16" / "edl.json"))
    p = next(q for q in edl["planos"] if q["id"] == "P24")
    t0, t1 = float(p["t0"]), float(p["t1"])
    D = t1 - t0
    p["flash"] = [[0.1, 0.12, 0.8]]
    p["tremor"] = [[0.95, 0.1, 0.5]]
    p["cena"] = {"fundo": {"fonte": "C01", "s0": 10.0, "vel": 1.0}}
    notas = CL.partir_na_emenda(edl, "P24")
    assert notas, "o P24 real atravessa a emenda e deveria partir"
    p0, p1 = (next(q for q in edl["planos"] if q["id"] == i) for i in ("P24p0", "P24p1"))
    emenda = float(p0["t1"])
    assert abs(emenda - 43.1271) < 1e-3
    assert p0["flash"] == [[round(0.1 * D / (emenda - t0), 4), 0.12, 0.8]] and p1["flash"] == []
    assert p0["tremor"] == [] and p1["tremor"] == [[round((0.95 * D - (emenda - t0)) / (t1 - emenda), 4), 0.1, 0.5]]
    assert p0["cena"]["fundo"]["s0"] == 10.0 and abs(p1["cena"]["fundo"]["s0"] - (10.0 + emenda - t0)) < 1e-3
    import validar
    assert validar.erros("edl", edl) == []


# ================================================================== fecho tipográfico
def _node_ok():
    if shutil.which("node") is None or not pathlib.Path("/opt/pw-browsers").exists():
        pytest.skip("sem node ou o Chromium do kit nesta máquina")


@pytest.mark.parametrize("partes,alinhar", [
    (["*VEM*", "DAR UM ALÔ NO SUPER KAL HOJE"], "centro"),
    (["QUEM FAZ A DIFERENÇA", "*É VOCÊ*", "TODOS OS DIAS DO ANO"], "centro"),
    (["QUEM FAZ A DIFERENÇA", "*É VOCÊ*", "TODOS OS DIAS DO ANO"], "esquerda"),
])
def test_fecho_com_parte_menor_longa_fica_na_zona_segura(tmp_path, partes, alinhar):
    """As cenas do revisor: com o movimento da frente, o checar do kit reprovava em 2,333 s (caixa [90,1009,962,1097]) e 2,433 s
    ([59,550,931,678]); à esquerda a caixa ia até x 966. Agora o empurrão e a deriva são limitados pela zona de cada linha."""
    _node_ok()
    comp = {"nome": "fecho-longo", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 3.0, "cor": "#0B0B0C",
            "camadas": [{"id": "fecho", "modelo": "cartao_tipo", "de": 1.0, "ate": 2.9996,
                         "props": {"partes": partes, "tempos": [1.05, 1.4, 1.6][:len(partes)], "cor": "preto", "alinhar": alinhar}}]}
    arq = tmp_path / "comp.json"
    arq.write_text(json.dumps(comp), encoding="utf-8")
    r = subprocess.run(["node", "ferramentas/checar.cjs", str(arq)], cwd=KIT, capture_output=True, text=True, timeout=300, check=False)
    assert r.returncode == 0 and "tudo dentro das regras" in r.stdout, r.stdout[-800:] + r.stderr[-300:]


def test_fecho_longo_continua_mexendo_ate_o_fim(tmp_path):
    """O nit do revisor: o movimento era proporcional à duração (5 s davam parado_s 2,5 na régua da retenção). Agora a velocidade é
    a do fecho de 2 s e o cartão vai e volta: nenhuma sequência parada de mais de 0,25 s num cartão de 5 s."""
    _node_ok()
    from motor.etapas.qa import retencao as R
    comp = {"nome": "fecho-5s", "formato": {"w": 1080, "h": 1920, "fps": 30}, "duracao": 6.0, "cor": "#0B0B0C",
            "camadas": [{"id": "fecho", "modelo": "cartao_tipo", "de": 1.0, "ate": 5.9996,
                         "props": {"partes": ["VEM DAR UM", "*ALÔ NO SUPER KAL*"], "tempos": [1.05, 1.4], "cor": "preto", "saida": "corte"}}]}
    arq = tmp_path / "comp.json"
    arq.write_text(json.dumps(comp), encoding="utf-8")
    out = tmp_path / "saida.mp4"
    r = subprocess.run(["node", "ferramentas/render.cjs", str(arq), "--out", str(out)], cwd=KIT, capture_output=True, text=True,
                       timeout=600, check=False)
    if r.returncode != 0:
        pytest.skip(f"render do kit não rodou aqui: {r.stderr[-300:]}")
    d = R.diferencas_imagem(out, ini=1.0)
    m = R.medir_fecho({"duracao": 6.0, "motion": [{"id": "fecho", "modelo": "cartao_tipo", "de": 1.0, "ate": 6.0}]}, d)
    assert m["parado"] is False and m["parado_s"] <= 0.25, (m, [round(float(x), 4) for x in d])


# ================================================================== a régua da legenda, igual nos três lugares
def _edl_uma_palavra(fonte: str, s: float, txt: str, **origem) -> dict:
    return {"origem": dict(origem), "voz": [{"id": "V1", "fonte": fonte, "s0": s - 0.5, "s1": s + 1.0, "t0": 10.0, "t1": 11.5, "vel": 1.0}],
            "legendas": {"palavras": [[10.5, 10.8, txt, 0]]}}


def test_nome_do_vocabulario_vale_na_conferencia_pelo_edl():
    """«Leo» C03 16,157 s com 0,22 (o filme é o do Léo): o resolvedor o aceita pelo vocabulário/perfil, e agora grava a grafia em
    origem.legenda_nomes; a conferência (`problemas`, sem nomes passados) lê o EDL e não manda o conserto tirar. Antes:
    reprovado (falso positivo e uma tentativa gasta num ponto que o resolvedor tinha aprovado)."""
    pp = _palavras_reais()
    sem = LP.problemas(_edl_uma_palavra("C03", 16.157, "Leo"), pp)
    assert [p["texto"] for p in sem] == ["Leo"] and sem[0]["conf"] == 0.22
    assert LP.problemas(_edl_uma_palavra("C03", 16.157, "Leo", legenda_nomes=["Léo"]), pp) == []
    assert LP.nomes_do_vocabulario([{"de": "leo", "para": "Léo"}], ["Super Kal"]) == {"leo", "super", "kal"}


def test_resolvedor_grava_os_nomes_da_regua_no_edl():
    fonte = (pathlib.Path(CL.__file__).parent / "resolvedor.py").read_text(encoding="utf-8")
    assert '"legenda_nomes": self._legenda_nomes' in fonte and "LP.nomes_do_vocabulario(self.voc" in fonte


def test_conserto_usa_o_mesmo_lexico_da_conferencia():
    """«estando» C03 2,09 s com 0,32 foi ouvida com certeza em outro ponto das análises: a conferência a aceita; o conserto
    (`_legenda_da_peca`) a tirava porque não recebia o léxico. Agora recebe o mesmo (as fontes da voz)."""
    pp = _palavras_reais()
    lex = LP.corpus(pp)
    assert LP.julgar("estando", 0.32, fonte="C03", s=2.09, lex=lex, nomes=set())[0] is True
    edl = {"origem": {}, "voz": [], "legendas": {"palavras": []}}
    v = {"id": "V1", "fonte": "C03", "s0": 1.5, "s1": 3.0, "t0": 10.0, "t1": 11.5, "vel": 1.0}
    CL._legenda_da_peca(edl, v, [[2.09, 2.4, "estando", 0.32]], trocar=False, lex=lex)
    assert [w[2] for w in edl["legendas"]["palavras"]] == ["estando"]
    edl2 = {"origem": {}, "voz": [], "legendas": {"palavras": []}}
    CL._legenda_da_peca(edl2, v, [[2.09, 2.4, "estando", 0.32]], trocar=False)
    assert edl2["legendas"]["palavras"] == []                      # sem o léxico não há prova (a régua continua a mesma)


def test_palavra_comum_com_confianca_quase_nula_precisa_de_prova():
    """«Quer» C03 12,44 s com 0,00: ser comum não prova nada quando a transcrição chutou; ninguém a ouviu com certeza em outro ponto
    -> sai. «Deus» C04 54,38 s com 0,01 fica porque foi ouvida com 0,94 em 55,44 s. Antes as duas ficavam por serem comuns."""
    lex = LP.corpus(_palavras_reais())
    assert LP.julgar("Quer", 0.0, fonte="C03", s=12.44, lex=lex, nomes=set())[0] is False
    assert LP.julgar("Deus", 0.01, fonte="C04", s=54.38, lex=lex, nomes=set())[0] is True
    assert LP.julgar("que", 0.23, fonte="C03", s=1.0, lex=lex, nomes=set())[0] is True      # comum acima do piso: como antes


def test_confianca_media_que_pode_nao_existir_vai_a_segunda_transcricao():
    """«rapaziara» C04 37,15 s com 0,68 e «ossas,» C01 25,41 s com 0,55 passavam sem olhar (>= 0,5). Agora, sem serem comuns nem
    ouvidas com certeza em outro ponto, a conferência pergunta à segunda transcrição: ela ouviu outra palavra com certeza no mesmo
    ponto -> sai ou vira a forma confirmada. Se ela ouvir a mesma, ou nada com certeza, ou não houver segunda: fica."""
    pp = _palavras_reais()
    edl = _edl_uma_palavra("C04", 37.15, "rapaziara")
    s = next(p for p in pp["C04"] if p[2] == "rapaziara")
    sem_seg = LP.problemas(edl, pp)
    assert sem_seg == []
    outra = lambda fid, a, b: [[float(s[0]), float(s[1]), "rapaziada", 0.93]]
    pr = LP.problemas(edl, pp, segunda=outra)
    assert len(pr) == 1 and pr[0]["forma"] == "rapaziada" and pr[0]["conf"] == 0.68 and "«rapaziada»" in pr[0]["motivo"]
    mesma = lambda fid, a, b: [[float(s[0]), float(s[1]), "rapaziara", 0.7]]
    assert LP.problemas(edl, pp, segunda=mesma) == []
    duvida = lambda fid, a, b: [[float(s[0]), float(s[1]), "rapaziada", 0.3]]
    assert LP.problemas(edl, pp, segunda=duvida) == []
    o = next(p for p in pp["C01"] if p[2] == "ossas,")
    edl2 = _edl_uma_palavra("C01", float(o[0]) + 0.05, "ossas,")
    pr2 = LP.problemas(edl2, pp, segunda=lambda fid, a, b: [[float(o[0]), float(o[1]), "nossas", 0.88]])
    assert len(pr2) == 1 and pr2[0]["forma"] == "nossas"
    novo, notas = LP.corrigir_legenda(edl, pr)
    assert novo["legendas"]["palavras"][0][2] == "rapaziada" and notas


def test_versoes_aprovadas_continuam_sem_falso_positivo():
    """A régua nova na v23 aprovada: 0 reprovadas; na v22: as mesmas três da frente («ervam», «esportar», «copo»)."""
    pp = _palavras_reais()
    nomes = LP.nomes_do_projeto(_json(SK / "v23" / "edl.json"))
    assert LP.problemas(_json(SK / "v23" / "edl.json"), pp, nomes=nomes) == []
    assert sorted(p["texto"] for p in LP.problemas(_json(SK / "v22" / "edl.json"), pp)) == ["copo", "ervam", "esportar"]


# ================================================================== sincronia no portão
def test_rosto_fora_do_recorte_nao_conta_como_pessoa_na_tela():
    """Fonte deitada (3840 x 2160) num filme 9:16: só a faixa central de ~32% da largura aparece. Um rosto grande na ponta esquerda
    da fonte (x 0,05) contava como pessoa na tela (o portão segurava o que a conferência aprovaria). Agora só conta o que cai no
    recorte (e no centro do enquadre); com o enquadre centrado nele, conta."""
    an = {"midia": {"w": 3840, "h": 2160}, "derivados": {"quadros_chave": [{"t": 5.0}, {"t": 5.5}, {"t": 6.0}]},
          "sinais": {"rostos": [{"t": t, "caixas": [[0.05, 0.3, 0.1, 0.18, 0.9]]} for t in (5.0, 5.5, 6.0)]}}
    p = {"id": "P1", "fonte": "C09", "t0": 0.0, "t1": 1.0, "s0": 5.0, "vel": 1.0}
    ts = [0.1, 0.5, 0.9]
    assert CS.rosto_pela_analise(p, ts, an, 1080, 1920)["fracao"] == 0.0
    p2 = dict(p, enquadre=[[0.0, 1.0, 0.1, 0.5], [1.0, 1.0, 0.1, 0.5]])
    assert CS.rosto_pela_analise(p2, ts, an, 1080, 1920)["fracao"] == 1.0


def test_sem_rosto_medido_o_portao_nao_segura_e_diz_o_deslocamento_certo():
    """v16 real com as análises SEM o rosto: antes o portão segurava P24 e P38 «pelo trecho da própria fala deslocado» sem saber se
    a pessoa aparecia (a conferência, com o rosto medido no filme, podia aprovar; cada volta gastava uma tentativa). Agora fica em
    `nao_verificados`, com o deslocamento do mesmo cruzamento (+0,39 s e -0,62 s), e a conferência julga."""
    an = {}
    for i in range(1, 5):
        a = copy.deepcopy(_json(REAL / "analises" / f"a00{i}_analise.json"))
        (a.get("sinais") or {}).pop("rostos", None)
        (a.get("derivados") or {}).pop("quadros_chave", None)
        an[f"C0{i}"] = a

    class C:
        fontes = None
        W, H = 1080, 1920
    c = C()
    c.edl = _json(SK / "v16" / "edl.json")
    r = CS.checar_antes_do_render(c, analises=an)
    assert r["ok"] is True and r["valor"]["reprovados"] == []
    nv = {x["id"]: x["motivo"] for x in r["valor"]["nao_verificados"]}
    assert "P24" in nv and "+0,39 s" in nv["P24"] and "P38" in nv and "-0,62 s" in nv["P38"]
