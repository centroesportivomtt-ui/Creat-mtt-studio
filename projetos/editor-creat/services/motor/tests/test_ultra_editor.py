"""09/12: modo ULTRA no editor = 3 diretores com ângulos diferentes; fica o que resolve melhor e as ideias dos outros vão ao crítico."""
import copy

from motor.cerebro import orcamento


class _Cerebro:
    nome = "gemini"

    def __init__(self):
        self.pedidos, self.avisos_critico = [], []

    def dirigir(self, *, pedido_txt, **_):
        from b_sintetico import direcao
        self.pedidos.append(pedido_txt)
        d = direcao()
        d["conceito"] = f"conceito {len(self.pedidos)}"
        return d, orcamento.uso("gemini-4-carbon", entrada=100, saida=100, cerebro="gemini")

    def criticar(self, *, direcao, problemas, **_):
        self.avisos_critico = list(problemas)
        return copy.deepcopy(direcao), orcamento.uso("gemini-4-carbon", entrada=50, saida=50, cerebro="gemini")


def _rodar(pedido):
    from b_sintetico import TRILHAS, analise
    from motor.etapas import catalogo
    from motor.etapas.direcao import dirigir_e_resolver
    from motor.memoria.loja import Loja
    an = analise()
    cat, txt = catalogo.montar([an], pedido, "p_t")
    c = _Cerebro()
    r = dirigir_e_resolver(cerebro=c, loja=Loja(), catalogo=cat, catalogo_txt=txt, pedido=pedido, analises={an["arquivo"]["id"]: an}, trilhas=TRILHAS)
    return c, r


def test_modo_ultra_chama_tres_diretores_com_angulos_e_o_critico_ve_os_rivais(dados):
    c, r = _rodar({"texto": "reel", "modo": "ultra"})
    assert len(c.pedidos) == 3
    assert "retenção" in c.pedidos[0] and "cinema" in c.pedidos[1] and "verdade" in c.pedidos[2]
    assert sum("diretor rival" in a for a in c.avisos_critico) == 2
    assert r["edl"] is not None and len([u for u in r["usos"] if u.get("chamada") == "diretor"]) == 3


def test_modo_normal_continua_com_um_diretor(dados):
    c, _ = _rodar({"texto": "reel"})
    assert len(c.pedidos) == 1 and not any("diretor rival" in a for a in c.avisos_critico)


def test_critico_que_falha_nao_derruba_a_direcao_que_ja_resolveu(dados):
    """09/12 (teste no ar): o crítico ficou pendurado e, se falhasse, levava junto a direção já paga. Agora a direção segue."""
    from b_sintetico import TRILHAS, analise
    from motor.etapas import catalogo
    from motor.etapas.direcao import dirigir_e_resolver
    from motor.memoria.loja import Loja

    class _SemCritico(_Cerebro):
        def criticar(self, **_):
            raise RuntimeError("Gemini não respondeu (gemini-4-carbon, 2 tentativas): timed out")
    an = analise()
    cat, txt = catalogo.montar([an], {"texto": "reel"}, "p_t")
    r = dirigir_e_resolver(cerebro=_SemCritico(), loja=Loja(), catalogo=cat, catalogo_txt=txt, pedido={"texto": "reel"},
                           analises={an["arquivo"]["id"]: an}, trilhas=TRILHAS)
    assert r["edl"] is not None and r["critica"].startswith("não rodou")
    assert [u["chamada"] for u in r["usos"]] == ["diretor"]


def test_custo_pago_antes_da_falha_do_critico_entra_no_livro(dados):
    """Revisão de 09/12: a 1a chamada do crítico é cobrada; se o remendo falha, o custo viajava com a exceção e sumia."""
    from b_sintetico import TRILHAS, analise
    from motor.etapas import catalogo
    from motor.etapas.direcao import dirigir_e_resolver
    from motor.memoria.loja import Loja

    class _CriticoPagoQueFalha(_Cerebro):
        def criticar(self, **_):
            e = RuntimeError("Gemini não respondeu")
            e.uso_pago = {"modelo": "gemini-4-carbon", "custo_usd": 0.11, "entrada": 9000, "saida": 800, "cerebro": "gemini", "falhou": True}
            raise e
    an = analise()
    cat, txt = catalogo.montar([an], {"texto": "reel"}, "p_t")
    vistos = []
    r = dirigir_e_resolver(cerebro=_CriticoPagoQueFalha(), loja=Loja(), catalogo=cat, catalogo_txt=txt, pedido={"texto": "reel"},
                           analises={an["arquivo"]["id"]: an}, trilhas=TRILHAS, ao_usar=lambda u, i: vistos.append(u))
    assert r["critica"].startswith("não rodou")
    assert [u["chamada"] for u in r["usos"]] == ["diretor", "critico"] and r["usos"][1]["custo_usd"] == 0.11
    assert len(vistos) == 2


def test_cerebro_sessao_nao_roda_diretores_rivais(dados):
    class _Sessao(_Cerebro):
        nome = "sessao"
    from b_sintetico import TRILHAS, analise
    from motor.etapas import catalogo
    from motor.etapas.direcao import dirigir_e_resolver
    from motor.memoria.loja import Loja
    an = analise()
    cat, txt = catalogo.montar([an], {"texto": "reel", "modo": "ultra"}, "p_t")
    c = _Sessao()
    dirigir_e_resolver(cerebro=c, loja=Loja(), catalogo=cat, catalogo_txt=txt, pedido={"texto": "reel", "modo": "ultra"},
                       analises={an["arquivo"]["id"]: an}, trilhas=TRILHAS)
    assert len(c.pedidos) == 1
