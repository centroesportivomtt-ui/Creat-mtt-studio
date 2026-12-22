"""A frase em português vira 2 a 3 buscas curtas em inglês (22/12), sem chamada paga.

O próprio diretor escreve `busca_en`. Sem ela, vale o dicionário abaixo (o vocabulário dos clientes da casa: mercado, açougue,
comida, família, festa, trabalho). Frase sem nenhuma palavra conhecida é procurada em português mesmo (Pixabay e Pexels aceitam
o idioma no pedido). O SigLIP 2, que escolhe a prévia, entende as duas línguas."""
from __future__ import annotations

from motor.etapas.catalogo import norm

PT_EN = {
    "churrasco": "barbecue", "churrasqueira": "barbecue grill", "brasa": "charcoal fire", "carvao": "charcoal", "grelha": "grill",
    "picanha": "grilled steak", "carne": "meat", "carnes": "meat", "bife": "steak", "costela": "ribs", "linguica": "sausage",
    "frango": "chicken", "peru": "roast turkey", "peixe": "fish", "bacalhau": "cod fish", "acougue": "butcher shop",
    "acougueiro": "butcher", "ceia": "christmas dinner", "natal": "christmas", "reveillon": "new year party", "familia": "family",
    "casal": "couple", "amigos": "friends", "amigo": "friends", "crianca": "child", "criancas": "children", "filho": "child", "filhos": "children",
    "mae": "mother", "pai": "father", "avo": "grandmother", "idoso": "senior", "bebe": "baby", "mulher": "woman", "homem": "man",
    "quintal": "backyard", "casa": "home", "cozinha": "kitchen", "cozinhando": "cooking", "cozinhar": "cooking", "mesa": "table",
    "almoco": "lunch", "jantar": "dinner", "cafe": "coffee", "pao": "bread", "padaria": "bakery", "bolo": "cake", "fruta": "fruit",
    "frutas": "fruits", "verdura": "vegetables", "verduras": "vegetables", "legumes": "vegetables", "salada": "salad", "arroz": "rice",
    "feijao": "beans", "queijo": "cheese", "leite": "milk", "ovos": "eggs", "cerveja": "beer", "vinho": "wine", "suco": "juice",
    "supermercado": "supermarket", "mercado": "supermarket", "carrinho": "shopping cart", "compras": "grocery shopping", "caixa": "checkout",
    "festa": "party", "brinde": "toast glasses", "comemorando": "celebrating", "abraco": "hug", "abracando": "hugging", "sorriso": "smile",
    "sorrindo": "smiling", "rindo": "laughing", "chuva": "rain", "sol": "sunshine", "praia": "beach", "estrada": "road", "carro": "car",
    "caminhao": "truck", "entrega": "delivery", "cidade": "city", "rua": "street", "loja": "store", "dinheiro": "money", "celular": "smartphone",
    "computador": "computer", "escritorio": "office", "reuniao": "meeting", "trabalho": "work", "trabalhando": "working", "obra": "construction",
    "academia": "gym", "treino": "workout", "corrida": "running", "salao": "beauty salon", "cabelo": "hair", "barbearia": "barbershop",
    "barba": "beard", "unha": "nails", "medico": "doctor", "dentista": "dentist", "hospital": "hospital", "escola": "school", "cachorro": "dog",
    "gato": "cat", "roca": "farm", "fazenda": "farm", "plantacao": "crop field", "vaca": "cattle", "boi": "cattle", "faca": "knife",
    "fogo": "fire", "fumaca": "smoke", "gelo": "ice", "agua": "water", "musica": "music", "futebol": "soccer", "jogo": "game",
    "presente": "gift", "presentes": "gifts", "noite": "night", "manha": "morning", "madrugada": "night", "fila": "queue", "relogio": "clock",
    "tempo": "clock", "pressa": "rush", "cansado": "tired", "cansada": "tired", "feliz": "happy", "triste": "sad", "preocupado": "worried",
}
# palavra boa para achar imagem sozinha, a partir da FALA (o conserto usa: ali não há frase do diretor)
FRACAS = {"casa", "homem", "mulher", "tempo", "agua", "noite", "manha", "trabalho", "rua", "cidade", "sol", "jogo", "mesa", "caixa", "loja",
          "mercado", "supermercado", "acougue", "feliz", "triste", "pai", "mae", "dinheiro", "obra", "fogo"}


def traduzir(frase: str, maximo: int = 4) -> str:
    from motor.apoio_externo import prateleira
    out = []
    for lingua, w in prateleira.leitura(frase):             # «coração de boi» não é «cattle», «pão de queijo» não é «bread cheese»
        en = PT_EN.get(w) if lingua == "pt" else w
        if en and en not in out:
            out.append(en)
    return " ".join(out[:maximo])


def para(busca: str, busca_en: str | None = None) -> list[tuple[str, str]]:
    """[(consulta, idioma)], da mais fiel para a mais ampla; no máximo 3, sem repetir."""
    out: list[tuple[str, str]] = []

    def por(q: str, lang: str = "en"):
        q = " ".join(str(q or "").split())[:100]
        if len(q) >= 3 and all(q.lower() != x[0].lower() for x in out):
            out.append((q, lang))
    por(busca_en or "")
    dic = traduzir(busca)
    por(dic)
    base = (busca_en or dic).split()
    if len(base) > 3:                                     # a ampla: sem os detalhes do fim («family barbecue backyard sunset»)
        por(" ".join(base[:2]))
    if not out:
        por(busca, "pt")
    return out[:3]


def da_fala(texto: str) -> dict | None:
    """A frase falada pede que imagem? {"busca", "busca_en"} com as palavras de imagem forte da fala, ou None."""
    from motor.apoio_externo import ligado, prateleira
    fortes = [w for w in dict.fromkeys(w for lingua, w in prateleira.leitura(texto) if lingua == "pt") if w in PT_EN and w not in FRACAS]
    if not fortes:                                          # 22/12: «batata», «alho», «sal grosso»: a prateleira da casa conhece mais palavras
        return prateleira.busca_na_fala(texto) if ligado() and prateleira.ligada() else None
    return {"busca": " ".join(fortes[:3])[:80], "busca_en": " ".join(dict.fromkeys(PT_EN[w] for w in fortes[:2]))[:80]}
