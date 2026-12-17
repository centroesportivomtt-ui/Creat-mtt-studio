"""16/12 (onda 7, ordem do dono, a mais grave: "Quando os vídeos saem, acontecem essas versões de erros, tipo V8, V9: sai a versão e
depois olham os quadros para ver o defeito depois que já saiu. Isso não deve acontecer de forma nenhuma.")

O caso real é o Super Kal 15-12 (p_89aa45e10e): v1, v4, v7, v8 e v9 reprovadas pelos MESMOS bloqueios de áudio (fala_cortada,
voz_externa, tom_sala_sem_voz), cada uma depois de um render de vídeo (~127 s dos 128 s da montagem da v9) e da conferência inteira,
e todas viraram versão na tela do dono. Aqui:
- o portão (etapas/prevoo.py) entre a direção e a montagem: só o áudio, as checagens de áudio da conferência pelas MESMAS funções;
- tentativa interna invisível: versão só aparece quando passa em tudo que bloqueia;
- memória de tentativa no conserto (o mesmo alvo que volta troca de estratégia) e a mesma régua da conferência no ponto novo;
- teto de 3 tentativas por pedido: no fim, "precisa de você" com UMA frase, sem mostrar nem entregar a versão;
- versões antigas reprovadas continuam como estavam.
Os testes com dado real (EDL, qa e áudio das fontes do Super Kal em /tmp/claude-0/onda7) pulam onde o material não está."""
from __future__ import annotations

import copy
import json
import pathlib

import pytest

from conversa_util import app_conversa, con  # noqa: F401
from motor import banco, config, etapas, pipeline, worker
from motor.api import motivos_qa
from motor.api import versoes as API_V
from motor.etapas import conserto_local as CL
from motor.etapas import prevoo as PV

REAL = pathlib.Path("/tmp/claude-0/onda7")

# a fala cortada real que segurou a v9 (qa_v9.json do Super Kal), como o portão e a conferência gravam
FALA_B6 = {"id": "fala_cortada", "ok": False, "bloqueia": True,
           "detalhe": "1 peça(s) com a fala cortada: B6.0.0 corta o fim em 25.53 s do filme (fonte C03 44.46 s, «muito»): a voz "
                      "está ativa no corte e a última palavra não é ouvida no mix final",
           "valor": {"pecas": 10, "reprovadas": ["B6.0.0"],
                     "problemas": [{"id": "B6.0.0", "onde": "fim", "t": 25.53, "fonte": "C03", "s": 44.46, "palavra": "muito",
                                    "motivo": "a voz está ativa no corte e a última palavra não é ouvida no mix final", "reguas": ["mix"]}]}}
FRASE_B6 = "o trecho C03 44 s não tem pausa para cortar «muito» sem cortar a fala: tiro esse trecho?"


def _real_json(nome: str) -> dict:
    arq = REAL / nome
    if not arq.exists():
        pytest.skip(f"sem {arq}: dado real do Super Kal fora desta máquina")
    return json.loads(arq.read_text(encoding="utf-8"))


def _fontes_reais(tmp_path: pathlib.Path, edl: dict) -> dict:
    """O EDL real apontando para o áudio real das fontes, cada uma numa pasta com a análise ao lado (onde Fontes/palavras procuram)."""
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


# ------------------------------------------------------------------ fila com etapas falsas
def _projeto(con, pid="p1", **dados):
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, estado, criado, atualizado, dados) VALUES (?,?,?,?,?,?)",
                (pid, "Super Kal", "dirigindo", t, t, json.dumps(dados)))


class Esteira:
    """Direção que cria uma versão nova a cada volta (como a de verdade: INSERT 'montando'), portão com as respostas dadas, e
    montagem, conferência e entrega que só anotam. Conta quantos renders (montagens) e direções aconteceram."""

    def __init__(self, portoes: list[dict], qa_aprova: bool = True):
        self.portoes, self.qa_aprova = list(portoes), qa_aprova
        self.direcoes, self.montagens, self.conferencias = [], [], []

    def direcao(self, ctx):
        v = f"v{len(self.direcoes) + 1}"
        self.direcoes.append((v, (ctx.job.get("entrada") or {})))
        ctx.con.execute("INSERT OR REPLACE INTO versoes (id, projeto, estado, criado) VALUES (?,?,?,?)", (v, ctx.projeto, "montando", banco.agora_iso()))
        return {"versao": v}

    def portao(self, ctx):
        return self.portoes.pop(0) if self.portoes else {"aprovado": True, "portao": True}

    def montagem(self, ctx):
        self.montagens.append(ctx.alvo)
        ctx.con.execute("UPDATE versoes SET estado='montada' WHERE projeto=? AND id=?", (ctx.projeto, ctx.alvo))
        return {"versao": ctx.alvo}

    def qa(self, ctx):
        self.conferencias.append(ctx.alvo)
        ctx.con.execute("UPDATE versoes SET estado=? WHERE projeto=? AND id=?", ("aprovada_qa" if self.qa_aprova else "reprovada_qa", ctx.projeto, ctx.alvo))
        return {"aprovado": self.qa_aprova, "checagens": [] if self.qa_aprova else [FALA_B6]}

    def entrega(self, ctx):
        ctx.con.execute("UPDATE versoes SET estado='entregue' WHERE projeto=? AND id=?", (ctx.projeto, ctx.alvo))
        return {}

    def rodar(self, monkeypatch, cfg, con, limite: int = 80):
        falsas = {n: (lambda ctx: {}) for n in etapas.ORDEM}
        falsas.update(direcao=self.direcao, portao=self.portao, montagem=self.montagem, qa=self.qa, entrega=self.entrega)
        monkeypatch.setattr(etapas, "_REGISTRO", falsas)
        monkeypatch.setattr(worker, "carregar_todas", lambda: falsas)
        banco.enfileirar(con, "direcao", "p1", entrada={})
        n = 0
        while worker.rodar_um(con, cfg, None, "w") and n < limite:
            n += 1


def _portao_falha(*checagens, **extra) -> dict:
    return {"aprovado": False, "portao": True, "resumo": "segurado no portão", "checagens": [dict(c) for c in checagens], **extra}


def _estado(con, pid="p1"):
    r = con.execute("SELECT estado, dados FROM projetos WHERE id=?", (pid,)).fetchone()
    return r["estado"], json.loads(r["dados"] or "{}")


def _versoes(con, pid="p1") -> dict:
    return {r["id"]: r["estado"] for r in con.execute("SELECT id, estado FROM versoes WHERE projeto=?", (pid,))}


def test_portao_segura_antes_do_render_e_a_tentativa_nao_aparece(dados, monkeypatch):
    """A 1a tentativa é segurada no portão (a fala cortada real da v9): NADA é renderizado para ela, ela não aparece na lista de
    versões, nenhum evento diz "V1" ao dono, e o conserto recebe o motivo exato. A 2a passa e é a única que o dono vê.
    No código antigo a direção ia direto para a montagem: a v1 era renderizada, conferida e mostrada como reprovada."""
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con)
    e = Esteira([_portao_falha(FALA_B6)])
    e.rodar(monkeypatch, cfg, con)
    assert e.montagens == ["v2"] and e.conferencias == ["v2"]          # a v1 nunca foi renderizada nem conferida
    assert _versoes(con) == {"v1": "tentativa_reprovada", "v2": "entregue"}
    est, d = _estado(con)
    assert est == "entregue" and d["internas"] == ["v1"]
    assert e.direcoes[1][1]["corrigir_qa"]["checagens"][0]["valor"]["problemas"][0]["s"] == 44.46   # o motivo exato, com o ponto real
    assert e.direcoes[1][1]["versao_anterior"] == "v1"
    assert [t["onde"] for t in d["tentativas"] if t.get("versao") == "v1"] == ["portao"]               # histórico técnico guardado
    lista = API_V.listar("p1")["versoes"]
    assert [v["id"] for v in lista] == ["v2"]                         # a tela só mostra o que passou em tudo que bloqueia
    textos = " ".join(str(r["mensagem"] or "") for r in con.execute("SELECT mensagem FROM eventos WHERE projeto='p1'"))
    assert "V1" not in textos and "v1" not in textos                  # nenhum "V1 não passou" na mesa nem na faixa
    assert "Ajuste interno antes de mostrar (fala cortada)" in textos


def test_teto_de_tentativas_para_antes_de_gastar_e_pergunta_numa_frase(dados, monkeypatch):
    """O mesmo bloqueio real (B6.0.0 «muito», C03 44,46 s) segurando TODAS as tentativas: nenhum render, nenhuma versão na tela, o
    projeto fica "precisa de você" com a frase do que falta e do que o editor faz se o dono disser sim. As voltas seguintes repetem
    o mesmo ponto: contam como falha do conserto (o código antigo parava na 1a repetição e marcava a "melhor versão" para o dono).
    16/12 (onda 9, cota por custo): a barrada no portão (~20 s, nada renderizado) não gasta a vaga de montagem; o teto é o total de
    MAX_TENTATIVAS_TOTAL (6) tentativas. Antes desta regra, 3 barradas baratas no portão paravam a rodada sem nenhuma montagem."""
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con)
    e = Esteira([_portao_falha(FALA_B6) for _ in range(pipeline.MAX_TENTATIVAS_TOTAL + 2)])
    e.rodar(monkeypatch, cfg, con)
    assert len(e.direcoes) == pipeline.MAX_TENTATIVAS_TOTAL == 6 and e.montagens == [] and e.conferencias == []
    est, d = _estado(con)
    assert est == "reprovado_qa"
    assert d["precisa_de_voce"]["falta"] == FRASE_B6
    assert d["precisa_de_voce"]["frase"].startswith("Parei antes de gastar mais: ")     # 17/12 (onda 10): sem contar tentativas
    assert "melhor_versao" not in d                                   # nada de "a melhor versão ficou marcada para você"
    assert d["laco"]["falhas_do_conserto"] == 5 and d["laco"]["repetida"] == ["fala_cortada"]
    assert _versoes(con) == {**{f"v{i}": "tentativa_reprovada" for i in range(1, 6)}, "v6": "reprovada_qa"}
    assert API_V.listar("p1")["versoes"] == []                        # nada aparece
    with pytest.raises(API_V.HTTPException) as ex:                    # e a tentativa com defeito não toca como "segurada"
        API_V._segurada(con, None, "p1", "v6")
    assert ex.value.status_code == 409 and "tentativa interna" in ex.value.detail
    msg = con.execute("SELECT mensagem FROM eventos WHERE projeto='p1' AND tipo='estado' ORDER BY id DESC LIMIT 1").fetchone()["mensagem"]
    assert msg.endswith(FRASE_B6) and "V6" not in msg


def test_sem_estrategia_nova_para_na_hora_sem_chamar_o_diretor(dados, monkeypatch):
    """O portão leu na memória do conserto que o único alvo que barra já esgotou as estratégias (o C03 44 s do caso real não tem
    ponto que passe em todas as réguas): mais uma volta chamaria o diretor pago para dar o mesmo filme. Para na hora."""
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con)
    e = Esteira([_portao_falha(FALA_B6, sem_estrategia=["fala_cortada:C03@44:fim"])])
    e.rodar(monkeypatch, cfg, con)
    assert len(e.direcoes) == 1 and e.montagens == []
    est, d = _estado(con)
    assert est == "reprovado_qa" and d["precisa_de_voce"]["falta"] == FRASE_B6


def test_correcao_que_nao_muda_o_filme_nao_mostra_a_tentativa(dados):
    """A direção de correção de uma tentativa interna sai igual (sem_versao, "a V1 fica para você olhar" no código antigo): a
    tentativa com defeito não é oferecida ao dono; o projeto para com a frase do que falta da última tentativa."""
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con, internas=["v1"], laco={"tentativas": [{"versao": "v1", "falhas": [{"id": "fala_cortada", "t": [25.53]}]}], "falta": FRASE_B6})
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v1','p1','tentativa_reprovada',?)", (banco.agora_iso(),))
    pipeline.depois(con, {"etapa": "direcao", "projeto": "p1", "alvo": None},
                    {"versao": None, "sem_versao": True, "de": "v1", "motivo": "a direção nova saiu igual à V1", "estado_projeto": "reprovado_qa",
                     "mensagem": "Nada montado: a direção nova saiu igual à V1. A V1 fica para você olhar."})
    est, d = _estado(con)
    assert est == "reprovado_qa" and d["precisa_de_voce"]["falta"] == FRASE_B6
    msg = con.execute("SELECT mensagem FROM eventos WHERE projeto='p1' AND tipo='estado' ORDER BY id DESC LIMIT 1").fetchone()["mensagem"]
    assert "V1" not in msg and "para você olhar" not in msg
    assert _versoes(con) == {"v1": "reprovada_qa"} and API_V.listar("p1")["versoes"] == []


def test_versao_antiga_reprovada_continua_como_estava(dados, monkeypatch):
    """Compatível: versão de antes da onda 7 (fora de "internas") segue visível e segurada, e a reprovação da conferência dela
    continua dizendo o número na mesa, como sempre."""
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    _projeto(con)
    con.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v5','p1','montada',?)", (banco.agora_iso(),))
    assert API_V.interna({}, "v5", "reprovada_qa") is False
    job = {"etapa": "qa", "projeto": "p1", "alvo": "v5"}
    con.execute("UPDATE versoes SET estado='reprovada_qa' WHERE id='v5'")
    pipeline.depois(con, job, {"aprovado": False, "checagens": [FALA_B6]})
    assert _versoes(con)["v5"] == "reprovada_qa"
    ev = con.execute("SELECT mensagem FROM eventos WHERE projeto='p1' AND tipo='qa_reprovado'").fetchone()["mensagem"]
    assert ev.startswith("V5 não passou")
    assert [v["id"] for v in API_V.listar("p1")["versoes"]] == ["v5"]


# ------------------------------------------------------------------ a frase do dono (dado real)
def test_frase_do_que_falta_no_qa_real_da_v9():
    q = _real_json("qa_v9.json")
    seguram = [c for c in q["checagens"] if not c["ok"] and c["bloqueia"]]
    assert [c["id"] for c in seguram] == ["fala_cortada", "voz_externa", "tom_sala_sem_voz"]
    assert motivos_qa.frase_do_que_falta(seguram) == FRASE_B6.replace("trecho?", "trecho (e mais 2 pontos)?")
    # 16/12 (onda 9): apoio com conversa no som direto é regra fixa do dono (entra mudo sozinho): a frase nunca pergunta isso; com
    # o editor parado, ela diz que parou e pergunta só se monta de novo (nunca se "deixa mudo")
    so_apoio = motivos_qa.frase_do_que_falta(seguram[1:2])
    assert so_apoio.startswith("o som do lugar no apoio P00, P05, P11 em 0 s tem conversa de fundo: pela sua regra") and "?" not in so_apoio
    assert motivos_qa.frase_do_que_falta(seguram[1:2], parou=True).endswith("monto de novo com eles mudos?")


# ------------------------------------------------------------------ portão: o preto sem plano pelo EDL (dado real)
def test_portao_ve_o_preto_do_comeco_da_v7_pelo_edl():
    """v1 a v7 abriram com 0,77 a 0,83 s de preto (a conferência achou depois do render: qa_v7 `sem_plano` [0,00-0,77], voz por
    baixo). O portão acha o mesmo trecho no EDL, pela mesma função da conferência, antes de montar; a v9 (sem o buraco) passa."""
    e7, q7 = _real_json("edl_v7.json"), _real_json("qa_v7.json")
    it = PV.pretos_do_edl(e7)
    qa7 = next(c for c in q7["checagens"] if c["id"] == "quadros_pretos")
    assert qa7["valor"]["sem_plano"] == [{"t": [0.0, 0.77], "voz_por_baixo": True}]
    sp = it["valor"]["sem_plano"]
    assert it["ok"] is False and len(sp) == 1 and sp[0]["voz_por_baixo"] is True and sp[0]["t"][0] == 0.0
    assert abs(sp[0]["t"][1] - 0.77) <= 1 / 30                       # o EDL diz 0,78 s; o blackdetect do filme, 0,77 (um quadro)
    assert "o filme abre no preto" in it["detalhe"]
    assert PV.pretos_do_edl(_real_json("edl_v9.json"))["ok"] is True


# ------------------------------------------------------------------ memória de tentativa e a mesma régua (dado real)
def test_memoria_troca_de_estrategia_quando_o_mesmo_alvo_volta():
    """Os alvos reais que barraram a v9 e que a volta anterior tinha mirado voltam com a estratégia seguinte. Fecho de 16/12: o
    alvo da fala cortada é o TRECHO (C03 44 s, fim), não o id da peça (o diretor renumera), e a escalada tem o passo do diretor."""
    q9 = _real_json("qa_v9.json")
    edl = {"origem": {CL.MEMORIA: {"alvos": ["fala_cortada:C03@44:fim", "tom_sala_sem_voz", "voz_externa:P00", "voz_externa:P05"],
                                   "tentou": {"fala_cortada:C03@44:fim": ["pausa"], "tom_sala_sem_voz": ["trocar_trecho"],
                                              "voz_externa:P00": ["diretor"], "voz_externa:P05": ["diretor", "diretor"]}}}}
    mem = CL.memoria_de(edl, CL.checagens_que_barram(q9))
    assert mem["estrategia"]["fala_cortada:C03@44:fim"] == "recuo_limpo"
    assert mem["estrategia"]["tom_sala_sem_voz"] == "sem_tom_sala"
    # "diretor" anotado duas vezes (conserto e herança do diretor) não pula o passo seguinte: conta por conjunto
    assert mem["estrategia"]["voz_externa:P00"] == mem["estrategia"]["voz_externa:P05"] == "mutar_apoio"
    assert mem["estrategia"]["voz_externa:P11"] == "diretor"        # alvo novo começa do começo
    assert set(mem["repetidos"]) == {"fala_cortada:C03@44:fim", "tom_sala_sem_voz", "voz_externa:P00", "voz_externa:P05"}
    edl["origem"][CL.MEMORIA]["tentou"]["fala_cortada:C03@44:fim"] = ["pausa", "recuo_limpo"]
    assert CL.memoria_de(edl, CL.checagens_que_barram(q9))["estrategia"]["fala_cortada:C03@44:fim"] == "trocar_trecho_diretor"


def test_alvo_da_fala_cortada_e_o_trecho_e_sobrevive_ao_diretor():
    """O diretor pago devolve a mesma fala com outro id (V4/V7/V8 do Super Kal: o «muito» de C03 44 s em peças diferentes). A
    memória herdada (conserto_local.herdar_memoria, chamada pela direção de correção) anota o passo do diretor no TRECHO; se ele
    volta, o portão para e pergunta ao dono em vez de pagar outra direção. Código antigo: a memória sumia no diretor (origem nova)."""
    fala_v8 = copy.deepcopy(FALA_B6)
    fala_v8["valor"]["problemas"][0]["id"] = "B5.1.0"                 # o mesmo trecho com o id da v7
    assert CL.alvos_da_checagem("fala_cortada", fala_v8) == CL.alvos_da_checagem("fala_cortada", FALA_B6) == ["fala_cortada:C03@44:fim"]
    ant = {"origem": {CL.MEMORIA: {"alvos": ["fala_cortada:C03@44:fim"], "tentou": {"fala_cortada:C03@44:fim": ["pausa", "recuo_limpo"]}}}}
    assert PV.sem_estrategia_nova(ant, [FALA_B6]) == []               # o diretor ainda pode trocar o trecho
    do_diretor = {"origem": {"versao": "v10", "cerebro": "anthropic"}}
    mem = CL.herdar_memoria(do_diretor, ant, {"checagens": [FALA_B6]})
    assert mem["tentou"]["fala_cortada:C03@44:fim"] == ["pausa", "recuo_limpo", "trocar_trecho_diretor"]
    assert PV.sem_estrategia_nova(do_diretor, [fala_v8]) == ["fala_cortada:C03@44:fim"]
    assert motivos_qa.frase_do_que_falta([fala_v8]) == FRASE_B6


def test_c03_44s_passa_nas_reguas_com_a_regua_2_consertada(tmp_path):
    """Fecho de 16/12: o fim da B6.0.0 (C03, «muito» até 44,28 s; «e» só em 44,87 s) em 44,46 s. Antes: a régua 2 via voz ativa na
    pausa da loja (-4,5 dB, o número do qa_v9) e a régua 4 reprovava sem a palavra no mix; nenhum ponto passava (recuo_limpo None).
    Com o piso da fonte inteira (-37,1 dBFS) o corte é calmo e passa nas 4 réguas; o recuo limpo acha ponto."""
    from motor import audio_fala as AF
    from motor.etapas import audio_vales as AV
    from motor.etapas.montagem.comum import ler_audio
    from motor.etapas.resolvedor import palavras_do_arquivo
    if not (REAL / "fontes" / "a003.wav").exists():
        pytest.skip("sem o áudio real da C03")
    env = AV.envelope(ler_audio(REAL / "fontes" / "a003.wav", sr=AV.SR), AV.SR)
    pal = palavras_do_arquivo(_real_json("analises/a003_analise.json"))
    assert AF.corte_final_ok(env, 44.46)[0] is True
    m = AV.medir_corte(env, 44.46)
    assert m["ativo"] is False and m["no_corte_db"] == -4.5 and m["piso_fonte_db"] == -37.1
    assert AV.fim_passa(env, 44.46, pal)[0]
    assert CL.fim_limpo(env, 44.46, 40.21, pal, 0.0, None) is not None


def test_conserto_real_v8_v9_mira_com_a_regua_da_conferencia_e_escala(tmp_path):
    """A cadeia real: conserto da v8 (qa_v8 real) e conserto da v9 (qa_v9 real), com o áudio real das fontes.
    16/12 (fecho da onda 8): o que este teste travava na onda 7 mudou de propósito, e é isso que ele trava agora.
    - conserto da v8: o qa_v8 é de régua antiga (sem carimbo). O fim «muito» da B6.0.0 passa na régua de hoje e NÃO é mexido (na
      onda 7 ia para 44,46 s); o começo dela não tem ponto limpo que não leve «deixa eu ver aqui, já baixa» (fala de outra
      pessoa): o conserto não gasta a tentativa e cede a volta ao diretor. O EDL volta como entrou;
    - conserto da v9 (qa_v9 real, também de régua antiga): só a conversa nos 4 apoios se confirma; eles entram mudos já nesta
      volta, sem diretor (na onda 7 isso só acontecia na 2a vez);
    - a fala cortada do relatório ainda tem saída: o portão NÃO para à toa (sem_estrategia vazio)."""
    from motor.etapas.montagem.comum import Fontes
    cfg = config.carregar()
    e8 = _fontes_reais(tmp_path, _real_json("edl_v8.json"))
    v9, feitos, rest = CL.consertar(e8, _real_json("qa_v8.json"), fontes=Fontes(e8, None, None), cfg=cfg)
    b6 = next(v for v in v9["voz"] if v["id"] == "B6.0.0")
    assert (b6["s0"], b6["s1"]) == (41.5, 44.37) and feitos == [] and rest == ["fala_cortada"], (b6, rest, CL.DIAGNOSTICO)
    assert "cede_ao_diretor" in CL.DIAGNOSTICO and v9["voz"] == e8["voz"] and v9["tom_sala"] == e8["tom_sala"]
    e9 = _fontes_reais(tmp_path / "v9", _real_json("edl_v9.json"))
    v10, feitos10, rest10 = CL.consertar(e9, _real_json("qa_v9.json"), fontes=Fontes(e9, None, None), cfg=cfg)
    antes = {p["id"]: p.get("som_direto_db") for p in e9["planos"]}
    mudos = sorted(p["id"] for p in v10["planos"] if p.get("som_direto_db") is None and antes.get(p["id"]) is not None)
    # 17/12 (onda 12): os avisos de imagem e som de fundo do mesmo relatório entram na mesma volta (nota_de_imagem)
    assert mudos == ["P00", "P05", "P11", "P16"] and rest10 == [] and len([f for f in feitos10 if not CL.nota_de_imagem(f)]) == 1
    assert v10["origem"][CL.MEMORIA]["tentou"]["voz_externa:P00"] == ["mutar_apoio"]
    assert next(v for v in v10["voz"] if v["id"] == "B6.0.0")["s1"] == 44.46          # o fim que a régua de hoje aprova fica
    assert PV.sem_estrategia_nova(v10, [FALA_B6]) == []


# ------------------------------------------------------------------ fecho de 16/12: nada com número de tentativa na mesa
def test_banco_tira_o_numero_da_tentativa_interna_de_qualquer_evento(dados):
    """Revisão: a direção, o conserto e a montagem emitem eventos com alvo "v9" e textos "V9: conserto rápido do que falhou na V8";
    a mesa do site rotula a linha pelo alvo. O único ponto por onde todos passam (banco.emitir) tira o número da tentativa interna
    (e da versão que a direção acabou de criar), guarda em dados.versao_tecnica, e deixa a versão de antes da onda 7 como era."""
    cfg = config.carregar()
    k = banco.conectar(cfg.banco)
    _projeto(k, internas=["v8"])
    k.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v9','p1','montando',?)", (banco.agora_iso(),))
    k.execute("INSERT INTO versoes (id, projeto, estado, criado) VALUES ('v5','p1','entregue',?)", (banco.agora_iso(),))
    banco.emitir(k, "p1", "etapa_progresso", etapa="direcao", alvo="v9", mensagem="V9: conserto rápido do que falhou na V8 (3 ajuste(s)). Sem custo.")
    banco.emitir(k, "p1", "decisao", etapa="direcao", alvo="v10", dados={"conceito": "x"})            # a decisão sai antes do INSERT
    banco.emitir(k, "p1", "etapa_progresso", etapa="montagem", alvo="v8", mensagem="Montando a versão v8.")
    banco.emitir(k, "p1", "etapa_progresso", etapa="montagem", alvo="v5", mensagem="Montando a V5 de novo.")
    ev = [dict(r) for r in k.execute("SELECT alvo, mensagem, dados FROM eventos WHERE projeto='p1' ORDER BY id")]
    assert ev[0]["alvo"] is None and ev[0]["mensagem"] == "Tentativa interna: conserto rápido do que falhou na tentativa interna (3 ajuste(s)). Sem custo."
    assert json.loads(ev[0]["dados"])["versao_tecnica"] == "v9"
    assert ev[1]["alvo"] is None and json.loads(ev[1]["dados"]) == {"conceito": "x"}       # decisão: schema fechado, só o alvo sai
    assert ev[2]["alvo"] is None and ev[2]["mensagem"] == "Montando a versão."
    assert ev[3]["alvo"] == "v5" and ev[3]["mensagem"] == "Montando a V5 de novo."   # versão que o dono vê: como sempre


def test_edl_de_fora_passa_pelo_portao_e_nao_aparece(app_conversa):
    """Revisão: POST .../versoes/{v}/edl criava a versão e ia DIRETO para a montagem, fora do portão e visível; reprovada, ficava
    'reprovada_qa' na tela com «A conferência reprovou a V2». Agora nasce tentativa interna e vai ao portão; reprovada, fica
    escondida e a mesa não diz o número (quem mandou tem o número na resposta)."""
    from conversa_util import novo_projeto
    from motor.api.direcao import _armazem
    exemplo = pathlib.Path(__file__).resolve().parents[3] / "packages" / "schemas" / "exemplos" / "edl.json"
    with app_conversa() as c:
        pid = novo_projeto(c, estado="reprovado_qa", versoes=[("v1", "reprovada_qa")])
        edl = json.loads(exemplo.read_text(encoding="utf-8"))
        edl["projeto"] = pid
        arm = _armazem(config.carregar())
        arm.gravar_json(f"projetos/{pid}/direcao_1.json", {"versao": "1"})
        arm.gravar_json(f"saidas/{pid}/v1/edl.json", edl)
        k = con()
        k.execute("DELETE FROM jobs WHERE projeto=?", (pid,))
        k.close()
        r = c.post(f"/v1/projetos/{pid}/versoes/v1/edl", json={"edl": edl}).json()
        assert r["versao"] == "v2" and r["tentativa_interna"] is True
        k = con()
        assert [x["etapa"] for x in k.execute("SELECT etapa FROM jobs WHERE projeto=? AND estado='pendente'", (pid,))] == ["portao"]
        assert "v2" in json.loads(k.execute("SELECT dados FROM projetos WHERE id=?", (pid,)).fetchone()["dados"])["internas"]
        assert "v2" not in [v["id"] for v in c.get(f"/v1/projetos/{pid}/versoes").json()["versoes"]]
        k.execute("DELETE FROM jobs WHERE projeto=?", (pid,))
        pipeline.depois(k, {"etapa": "portao", "projeto": pid, "alvo": "v2"},
                        {"aprovado": False, "portao": True, "checagens": [FALA_B6], "edl_externo": {"de": "v1"}})
        assert k.execute("SELECT estado FROM versoes WHERE projeto=? AND id='v2'", (pid,)).fetchone()["estado"] == "reprovada_qa"
        assert k.execute("SELECT etapa FROM jobs WHERE projeto=? AND estado='pendente'", (pid,)).fetchall() == []   # sem laço
        txt = " ".join(str(x["mensagem"] or "") for x in k.execute("SELECT mensagem FROM eventos WHERE projeto=? AND tipo IN ('qa_reprovado','estado')", (pid,)))
        assert "O portão do áudio segurou o EDL mandado de fora" in txt and "V2" not in txt
        k.close()
        assert "v2" not in [v["id"] for v in c.get(f"/v1/projetos/{pid}/versoes").json()["versoes"]]


def test_portao_entra_nas_listas_de_editor_ocupado(dados):
    """Revisão: a etapa nova ficou fora das listas de "editor ocupado" e da exclusividade por projeto (podia nascer uma direção ou
    um EDL novo com um portão pendente, e o portão corria junto da conferência de outra versão do mesmo projeto)."""
    from motor.conversa import acoes
    assert "portao" in acoes.ETAPAS_EDICAO
    cfg = config.carregar()
    k = banco.conectar(cfg.banco)
    _projeto(k)
    banco.enfileirar(k, "portao", "p1", "v2", prioridade=2)
    banco.enfileirar(k, "qa", "p1", "v1", prioridade=1)
    j1 = banco.pegar(k, "w1")
    j2 = banco.pegar(k, "w2")
    assert j1 is not None and j2 is None                              # uma de cada vez no mesmo projeto
    import inspect
    from motor.api import direcao as API_D
    src = inspect.getsource(API_D)
    assert src.count("'direcao','portao','montagem','qa','entrega'") >= 3


def test_portao_anota_o_trecho_que_o_resolvedor_ja_mediu_sem_corte():
    """Revisão: `origem.cortes_vale.reprovaveis` (a ponta colada que nenhum ponto perto faz passar) não tinha leitor. O portão anota a
    fala cortada que segura a MESMA ponta (mesma fonte e ponta, até 0,3 s): o detalhe vai ao prompt do diretor na correção."""
    itens = [copy.deepcopy(FALA_B6)]
    itens[0]["valor"]["problemas"][0].update(onde="inicio", s=41.5, palavra="uma")
    rep = [{"fala": "F03.7", "ponta": "inicio", "fonte": "C03", "s": 41.44, "motivo": "começo colado [a conferência reprova: régua 1]"},
           {"fala": "F01.2", "ponta": "fim", "fonte": "C01", "s": 63.1, "motivo": "outra"}]
    out = PV.anotar_reprovaveis(itens, rep)
    assert out == [{"fonte": "C03", "s": 41.5, "ponta": "inicio", "palavra": "uma"}]
    assert itens[0]["valor"]["problemas"][0]["medido_antes"].startswith("começo colado")
    assert "C03 42 s («uma», inicio) não tem ponto de corte que passe" in itens[0]["detalhe"] or \
           "C03 41 s («uma», inicio) não tem ponto de corte que passe" in itens[0]["detalhe"]
    assert PV.anotar_reprovaveis([dict(FALA_B6, ok=True)], rep) == []


# ------------------------------------------------------------------ o portão de verdade, áudio sintético
def test_portao_monta_so_o_audio_e_roda_as_checagens_da_conferencia(dados, tmp_path, monkeypatch):
    """O portão inteiro num EDL pequeno (gerador de áudio da onda 4): a peça V1 corta no meio da palavra. Sem render de vídeo, ele
    devolve os itens no formato da conferência e a fala cortada pela régua dela (a mesma `fala_cortada.checar`)."""
    from motor.etapas.montagem.comum import Fontes
    from tests.test_onda4_cortes import _edl, _fonte, _voz2
    monkeypatch.setenv("EDITOR_TRANSCRICAO", "nenhum")          # sem Whisper na suíte: as réguas de ouvido ficam NÃO VERIFICADO
    fonte = _fonte(tmp_path, [(1.0, 0.6), (1.76, 0.5), (3.0, 0.6)])
    edl = _edl(fonte, _voz2())
    edl["origem"]["cortes_audio"] = {"algo": "x", "voz": "x"}   # nada a ajustar pela montagem: o corte fica onde a direção pôs
    cfg = config.carregar()
    from motor.etapas.montagem import cortes as C
    edl["origem"]["cortes_audio"] = {"algo": C.ALGO, "voz": C.hash_voz(edl["voz"])}
    rel = PV.portao(edl, Fontes(edl), cfg, tmp_path / "portao")
    # 16/12 (onda 9): legenda_palavras entrou no contrato (qa.schema.json) e roda no portão (CHECAGENS_AUDIO)
    assert [x["id"] for x in rel["checagens"]] == ["quadros_pretos", "legenda_x_fala", "fala_cortada", "voz_externa", "tom_sala_sem_voz",
                                                   "legenda_palavras"]
    fc = next(x for x in rel["checagens"] if x["id"] == "fala_cortada")
    assert fc["ok"] is False and fc["valor"]["reprovadas"] == ["V1"]
    assert rel["aprovado"] is False and not list((tmp_path / "portao").rglob("*.mp4"))   # nenhum vídeo montado
    rq = PV.relatorio_portao("p", "v1", rel)
    import validar
    assert validar.erros("qa", rq) == [] and rq["portao"] is True
