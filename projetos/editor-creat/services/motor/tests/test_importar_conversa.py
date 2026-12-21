"""21/12 (Super Kal do dia): a conversa importa o link que o dono manda, e a segunda pasta traz só o que falta."""
import json

from motor import banco, config, importar
from motor.api import projetos as rota
from motor.conversa import ferramentas

PASTA = "https://drive.google.com/drive/folders/19llRjrn1jFmG0MLtfIJ3rADY2-Ex_Pal?usp=sharing"
ITENS = [{"id": f"novo{n:06d}", "nome": f"IMG_{n}.MOV", "subpasta": "", "tipo": "video"} for n in range(7070, 7074)]


def _preparo(monkeypatch, estado="lendo", texto=f"{PASTA}   faltou alguns videos que estao nessa pasta"):
    monkeypatch.setenv("EDITOR_SONDAR_LINK", "1")
    cfg = config.carregar()
    con = banco.conectar(cfg.banco)
    t = banco.agora_iso()
    con.execute("INSERT INTO projetos (id, nome, estado, criado, atualizado, dados) VALUES ('p1','kal',?,?,?,'{}')", (estado, t, t))
    for k, n in enumerate((7070, 7071), 1):                         # já no projeto, vindos de outra pasta (outros ids)
        con.execute("INSERT INTO arquivos (id, projeto, nome, chave, bytes, criado) VALUES (?,?,?,?,?,?)", (f"a{k:03d}", "p1", f"IMG_{n}.MOV", f"c{k}", n, t))
    if texto:
        banco.emitir(con, "p1", "fala_dono", dados={"turno": "t_1", "texto": texto})
    monkeypatch.setattr(importar, "tamanhos_drive", lambda ids, **k: {i: int(i[4:]) for i in ids})
    monkeypatch.setattr(importar, "sondar_pasta", lambda d, **k: ({"nome": "Loja", "itens": ITENS, "ignorados": 0, "subpastas": 0}, None))
    return cfg, con


def test_a_conversa_importa_so_o_que_falta(dados, monkeypatch):
    cfg, con = _preparo(monkeypatch)
    # o modelo costuma cortar o "?usp=sharing": continua sendo o mesmo link
    r, resumo, _ = ferramentas.executar(cfg, "p1", "t_1", "importar_link", {"url": PASTA.split("?")[0]})
    assert r["ok"] and r["entraram"] == 2 and resumo == "Colocou 2 vídeos na fila"
    e = [json.loads(x["entrada"]) for x in con.execute("SELECT entrada FROM jobs WHERE etapa='ingest'")]
    assert [x["url"] for x in e] == [PASTA.split("?")[0]]


def test_link_que_o_dono_nao_mandou_nao_entra(dados, monkeypatch):
    cfg, con = _preparo(monkeypatch, texto="oi")
    r, _, _ = ferramentas.executar(cfg, "p1", "t_1", "importar_link", {"url": PASTA})
    assert r["ok"] is False and con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0


def test_edicao_ja_comecou_diz_o_motivo(dados, monkeypatch):
    cfg, _ = _preparo(monkeypatch, estado="dirigindo")
    r, _, _ = ferramentas.executar(cfg, "p1", "t_1", "importar_link", {"url": PASTA})
    assert r["ok"] is False and "direção/montagem" in r["motivo"]["de_fora"]


def test_copia_e_nome_mais_tamanho(dados, monkeypatch):
    _, con = _preparo(monkeypatch)
    assert importar.ja_no_projeto(con, "p1", ITENS) == {"novo007070", "novo007071"}
    monkeypatch.setattr(importar, "tamanhos_drive", lambda ids, **k: {i: 5 for i in ids})      # mesmo nome, outro vídeo: entra
    assert importar.ja_no_projeto(con, "p1", ITENS) == set()
    assert rota.ESTADOS_ABERTOS == ("recebendo", "lendo")
