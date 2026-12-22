"""Um minuto de resposta do Gemini com a leitura rica, do tamanho que se espera de uma gravação de açougue (material inventado).
Serve de exemplo para os testes e para medir quanto a leitura rica acrescenta de saída."""
import json

MOMENTOS = [
    {"t0": 0.5, "t1": 6.0, "tipo": "fala_dono", "desc": "Marcos no açougue fala para a câmera com a picanha na mão", "nota": 5,
     "emocao": "AUGE: empolgação·energia 5·gesto grande e fala acelerada", "acao": "ergue a picanha", "produto": "picanha", "aparece": True,
     "fala_de": "Marcos", "mira": {"x": 0.5, "y": 0.38}, "apoio": 0, "papel": "gancho"},
    {"t0": 6.0, "t1": 12.0, "tipo": "produto", "desc": "mãos do açougueiro cortam a picanha na tábua, gordura à mostra", "nota": 5,
     "emocao": "neutro·energia 3·faca firme", "acao": "corta a picanha na tábua", "produto": "picanha", "aparece": True, "apoio": 3,
     "som": "faca na tábua", "papel": "prova"},
    {"t0": 12.0, "t1": 19.0, "tipo": "fala_dono", "desc": "Marcos explica o preço ao lado do balcão", "nota": 4,
     "emocao": "anúncio·energia 4·aponta a placa", "produto": "picanha", "aparece": True, "texto_tela": "PICANHA R$ 59,90 kg",
     "fala_de": "Marcos", "mira": {"x": 0.72, "y": 0.31}, "apoio": 0},
    {"t0": 19.0, "t1": 26.0, "tipo": "broll", "desc": "balcão refrigerado cheio de carnes, cliente escolhe", "nota": 4,
     "emocao": "neutro·energia 2·movimento calmo", "acao": "cliente aponta a peça", "produto": "carnes no balcão", "aparece": True, "apoio": 3},
    {"t0": 27.0, "t1": 34.0, "tipo": "fala_evento", "desc": "açougueiro ri e responde de lado, fala do carvão", "nota": 3,
     "emocao": "humor·energia 4·ri alto", "produto": "carvão", "aparece": False, "fala_de": "açougueiro", "apoio": 0, "papel": "reacao"},
    {"t0": 36.0, "t1": 43.0, "tipo": "broll", "desc": "picanha chiando na brasa, fumaça subindo", "nota": 5,
     "emocao": "AUGE: surpresa·energia 4·fumaça e chiado forte", "acao": "carne chia na brasa", "produto": "picanha", "aparece": True,
     "apoio": 3, "som": "chiado da brasa", "papel": "transicao"},
    {"t0": 44.0, "t1": 51.0, "tipo": "fala_dono", "desc": "Marcos chama o público olhando para a câmera", "nota": 4,
     "emocao": "alegria·energia 4·sorriso aberto", "fala_de": "Marcos", "mira": {"x": 0.5, "y": 0.4}, "apoio": 0},
    {"t0": 52.0, "t1": 58.0, "tipo": "ambiente", "desc": "fachada do supermercado, carros passando", "nota": 2, "emocao": "neutro·energia 1·rua calma",
     "texto_tela": "SUPERMERCADO", "apoio": 2, "papel": "respiro"},
]
SEGMENTOS = [(1.0, "olha essa picanha aqui rapaz que peça linda"), (13.0, "a picanha hoje sai por cinquenta e nove e noventa o quilo"),
             (27.5, "mas o carvão eu não vendo não"), (44.5, "vem hoje no açougue que a gente corta na hora para você")]
FALAS = [
    {"n": "1", "t0": 1.0, "t1": 4.0, "ideia": "a picanha está linda", "enfase": "picanha", "emocao": "empolgação·energia 5", "funcao": "prova",
     "apoio": [{"pt": "picanha cortada na tábua", "en": "slicing picanha on board", "em": 8.0},
               {"pt": "gordura da picanha de perto", "en": "picanha fat cap close-up"}]},
    {"n": "2", "t0": 13.0, "t1": 17.0, "ideia": "picanha barata só hoje", "enfase": "cinquenta", "emocao": "anúncio·energia 4", "funcao": "preco",
     "apoio": [{"pt": "placa de preço da picanha", "en": "meat price sign"}, {"pt": "balança pesando a carne", "en": "butcher scale weighing meat"}]},
    {"n": "3", "t0": 27.5, "t1": 30.0, "ideia": "o carvão não está à venda", "enfase": "carvão", "emocao": "humor·energia 4",
     "virada": "de seriedade para humor em «vendo»", "funcao": "piada",
     "apoio": [{"pt": "saco de carvão na prateleira", "en": "charcoal bag on shelf"}, {"pt": "picanha chiando na brasa", "en": "picanha sizzling on grill", "em": 38.0}]},
    {"n": "4", "t0": 44.5, "t1": 48.5, "ideia": "corte feito na hora", "enfase": "hora", "emocao": "alegria·energia 4", "funcao": "chamada",
     "apoio": [{"pt": "açougueiro cortando carne", "en": "butcher cutting meat"}, {"pt": "cliente recebendo o pacote", "en": "customer taking meat package"}]},
]
RICOS_M = ("acao", "produto", "aparece", "texto_tela", "fala_de", "mira", "apoio", "som", "papel")


def resposta(rica: bool = True) -> dict:
    d = {"resumo": "Marcos apresenta a picanha no açougue", "pessoas": "Marcos e um açougueiro", "camera": "na mão, plano médio", "serve_para": "oferta"}
    if not rica:
        return {**d, "momentos": [{k: v for k, v in m.items() if k not in RICOS_M} for m in MOMENTOS]}
    return {**d, "musica": {"genero": "pagode instrumental", "instrumentos": "cavaquinho, pandeiro e baixo", "bpm": 108, "clima": "churrasco em família"},
            "momentos": MOMENTOS, "falas": FALAS}


def texto(rica: bool = True) -> str:
    return json.dumps(resposta(rica), ensure_ascii=False, separators=(",", ":"))


def segmentos() -> list[dict]:
    """As falas no mesmo ritmo (0,17 s por sílaba, 0,04 s entre palavras)."""
    from motor.etapas.leitura_fala import silabas
    out = []
    for s0, t in SEGMENTOS:
        pal, x = [], s0
        for w in t.split():
            pal.append([round(x, 2), round(x + 0.17 * silabas(w), 2), w, 0.9])
            x = pal[-1][1] + 0.04
        out.append({"s": s0, "e": pal[-1][1], "texto": t, "falante": None, "conf": 0.9, "palavras": pal})
    return out
