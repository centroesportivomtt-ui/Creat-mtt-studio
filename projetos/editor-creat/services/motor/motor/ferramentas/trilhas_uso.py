"""Preenche o livro de uso das trilhas a partir dos filmes já gravados (15/12, revisão da onda 2). Roda NO SERVIDOR do motor.

Por quê: a regra «Mude a música: trilha diferente da anterior e das 3 últimas do mesmo cliente» lê o livro
`<EDITOR_DADOS>/biblioteca/uso_trilhas.json`. A direção anota cada versão nova desde 15/12, mas o livro nasceu vazio: sem
isto, os 3 primeiros filmes de cada cliente depois da subida não teriam histórico e a regra não agiria. Lê todos os
`saidas/<projeto>/<versão>/edl.json`, a dona de cada projeto (o cliente do pedido.json; sem ele, o perfil gravado no EDL ou o
palpite pelos textos de tela) e a data da versão no banco. Rodar de novo é seguro (projeto+versão já anotado fica como está).

Como rodar (de services/motor, com as mesmas variáveis do motor):
    python -m motor.ferramentas.trilhas_uso            # prova a seco: conta o que entraria
    python -m motor.ferramentas.trilhas_uso --valer    # grava
Rodar DEPOIS de `acervo_subir --valer` (o id do acervo sai da ficha da trilha; sem a ficha, do nome do arquivo).
"""
from __future__ import annotations

import argparse
import json

from motor import biblioteca as B


def main(argv=None):
    ap = argparse.ArgumentParser(description="Preenche o livro de uso das trilhas com os EDLs já gravados (rodar no servidor).")
    ap.add_argument("--valer", action="store_true", help="grava de verdade (sem isto: só conta)")
    a = ap.parse_args(argv)
    from motor import banco, config
    from motor.etapas import armazem_b
    from motor.provedores import armazenamento_de
    cfg = config.carregar()
    arm = armazem_b.Armazem(provedor=armazenamento_de(cfg), dados=cfg.dados)
    con = banco.conectar_leitura(cfg.banco)
    criado = {(r["projeto"], r["id"]): r["criado"] for r in con.execute("SELECT id, projeto, criado FROM versoes")}

    def cliente_de(p, _edl):
        c = (arm.pedido(p) or {}).get("cliente")
        return c or None

    r = B.preencher_uso_dos_edls(cfg, arm, cliente_de=cliente_de, criado_de=lambda p, v: criado.get((p, v)), valer=a.valer)
    print(json.dumps(r, ensure_ascii=False))
    if not a.valer:
        print("prova a seco: nada gravado (use --valer para gravar)")


if __name__ == "__main__":
    main()
