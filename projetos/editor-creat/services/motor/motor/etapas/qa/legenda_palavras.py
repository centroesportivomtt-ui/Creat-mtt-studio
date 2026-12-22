"""legenda_palavras (16/12, onda 9): nenhuma legenda com palavra que não exista; sem certeza da transcrição, a palavra sai.

Regra nova da produção (Super Kal, "filme do Léo", p_89aa45e10e, v22): a versão passou com «as pessoas ervam em vida» e «o copo
Deus abençoe» na legenda. As duas vinham da análise da fonte C04 (a004): «ervam» 17,42 s com confiança 0,49 e «copo» 54,119 s com
0,45. O resolvedor guardava qualquer palavra acima de 0,15 (`resolvedor._legendas`: `min(0,5, EDITOR_LEGENDA_CONF_MIN=0,15)`,
regra de 30/11 para não perder nome próprio), o que desmentia a regra da casa `r_so_dito` ("palavra incerta fica fora"); e a
confiança se perde no EDL (a palavra da legenda é [t0, t1, texto, destaque]), então a conferência não tinha como ver.

A régua (uma função só, `julgar`, usada pelo resolvedor, pelo conserto e pela conferência/portão):
- palavra com confiança da transcrição >= CONF_CERTA (0,5, a de `r_so_dito`) fica;
- abaixo disso fica só a palavra CONFIRMADA: nome do projeto ou da casa (vocabulário, termos da casa, marca do cliente), uma
  das ~1000 palavras mais comuns do português (`COMUNS`, + `FALA_ORAL`), ou a mesma palavra ouvida COM CERTEZA (>= 0,5) em outro
  ponto das análises do projeto (`corpus`);
- a que sobra sai da legenda. Nome próprio incerto (maiúscula no meio da frase) sai também e vai para `qa.riscos`, para alguém
  pôr a grafia no vocabulário do projeto.
Fecho da onda 9 (revisão: "a régua pune a palavra rara, não a incerta"): ser comum só confirma de CONF_PISO_COMUM (0,1) para
cima, e a palavra com confiança entre 0,5 e CONF_ALTA (0,8) que nem é comum nem foi ouvida com certeza em outro ponto vai à
segunda transcrição na conferência: se ela ouvir OUTRA palavra com certeza no mesmo ponto, a da legenda sai («ossas,» 0,55,
«rapaziara» 0,68). A palavra real e rara com confiança abaixo de 0,5 continua saindo quando nada a confirma: é a regra da
produção ("sem certeza da transcrição, a palavra sai"), não um falso positivo. Os nomes que só o resolvedor conhece
(vocabulário, perfil) vão no EDL (`origem.legenda_nomes`) e o léxico é sempre o das fontes da voz: a régua é a mesma no
resolvedor, no conserto, no pré-voo, no portão e na conferência.
Medido no dado real (a001..a004 + EDLs v12, v16, v22, v23): das 88 palavras abaixo de 0,5 da a004, a régua tira só as que nem
são comuns nem foram confirmadas: «ervam», «copo», «esportar», «desiança», «engrapa», «tecno» e «manual» (este último a v22 já
tinha trocado à mão por «ele»: "Será que ele é cliente do Super Kal"). Na v23 (aprovada com as duas legendas corrigidas): 0
reprovadas. Na v12: só «copo» (o mesmo erro da v22, que estava lá e ninguém tinha visto).
Uma segunda transcrição sozinha NÃO confirma: medido com o mesmo Whisper small da conferência, na janela da fonte, ela repete
«copo» (0,37) e deixa de repetir «acho», «vamos», «quanto» e «me»; por isso ela só confirma quando ouve a palavra COM certeza
(>= 0,5) e só serve para trocar a palavra pela forma que ela ouviu quando essa forma é confirmada pela mesma régua.

Origem da lista `COMUNS`: as palavras com frequência Zipf >= 5,0 do português no wordfreq 3.1.1 (Robyn Speer; dados CC BY-SA
4.0, https://github.com/rspeer/wordfreq), sem acento, como a régua compara. Embutida aqui para não depender de pacote novo
na imagem. A lista `COMUNS` (só ela, não o resto deste arquivo) é obra derivada desses dados e segue sob a mesma licença,
CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/), com o crédito acima.

A checagem (`checar`, BLOQUEIA): para cada palavra da legenda, acha a peça de voz que toca nela, leva o tempo do filme para o
tempo da fonte (`s = v.s0 + (t - v.t0) * vel`) e lê a confiança na análise da fonte (`montagem.cortes.palavras`, analise.json ao
lado do áudio). Palavra que não vem da transcrição (corrigida pelo vocabulário, escrita pelo diretor) e EDL sem as análises não
são julgadas aqui (a régua do resolvedor já valeu). O conserto na raiz é `corrigir_legenda`: a palavra duvidosa SAI da lista
(ou vira a forma confirmada), sem mexer no tempo de nenhuma outra."""
from __future__ import annotations

import os
import re
import unicodedata

ID, BLOQUEIA = "legenda_palavras", True
REGUA = "ouvido-1+texto-na-hora"             # 22/12: relatório de antes do segundo ouvido não vale mais
CONF_CERTA = 0.5               # a mesma de r_so_dito ("palavra incerta fica fora")
# 16/12 (fecho da onda 9, achado do revisor: "a régua pune a palavra rara, não a incerta"). Dois limites a mais, medidos no dado
# real (a001..a004; v12, v16, v22, v23):
# - CONF_PISO_COMUM: a palavra comum só se confirma por ser comum até aqui; abaixo disso a transcrição praticamente chutou (C04
#   54,38 s «Deus» 0,01, C03 12,44 s «Quer» 0,00) e ela precisa da mesma prova de qualquer outra (ouvida com certeza em outro ponto,
#   nome do projeto). Nas legendas reais isso não tira nada: todas as comuns abaixo de 0,1 (É 0,06, o 0,02...) foram ouvidas com
#   certeza em outro ponto;
# - CONF_ALTA: palavra com 0,5 <= confiança < 0,8 que não é comum, nem nome, nem ouvida com certeza em outro ponto é a que pode não
#   existir com confiança "boa" (C01 25,41 s «ossas,» 0,55; C04 37,15 s «rapaziara» 0,68). A conferência pergunta à segunda
#   transcrição: se ela ouve OUTRA palavra com certeza no mesmo ponto, a da legenda sai (ou vira a forma confirmada). Sem a segunda
#   transcrição, ou se ela ouve a mesma palavra (ou nada com certeza), fica: 0,5 é a certeza da casa (`r_so_dito`).
CONF_PISO_COMUM = 0.1
CONF_ALTA = 0.8
PAR_FOLGA_S = 0.12             # tempo da fonte da palavra da legenda x palavra da análise
VOZ_FOLGA_S = 0.08             # a palavra da legenda pertence à peça de voz que a cobre (com esta folga nas pontas)
SEGUNDA_JANELA_S = 1.5         # a segunda transcrição ouve a palavra com 1,5 s de contexto de cada lado
SEGUNDA_FOLGA_S = 0.25
LISTA_MAX = 40

# fala oral que o Whisper ouve com confiança baixa e que a lista escrita não tem
FALA_ORAL = frozenset(("ne", "mano", "to", "ta", "po", "ce", "ces", "uai", "opa", "beleza", "galera", "bora", "pro", "pros", "pras",
                       "tava", "tavam", "tamo", "dai", "aham", "uhum", "hein", "oxe", "oxente", "vixe", "eita", "rapaz", "moca",
                       "moco", "irmaos"))

_COMUNS = """
a abaixo abril acabar acabou acao acesso acha achei acho acima acoes acontece acontecer aconteceu acordo acredito agora
agosto agua ah ai ainda ajuda ajudar alem algo alguem algum alguma algumas alguns ali alta alto altura amanha ambiente ambos
america americano amigo amigos amo amor and animais ano anos antes ao aos apenas apesar apoio apos aprender aquela aquele
aqueles aqui aquilo ar area areas armas arte artigo as assim associacao assunto ataque ate atencao atividades atras atraves
atual atualmente aumento autor b bairro baixo banco banda base bastante bem blog boa boas boca bom branco brasil brasileira
brasileiro brasileiros busca c cabeca cabelo cada cafe cama camara caminho campanha campo canal capital cara carlos carro
casa casamento caso casos causa central centro cerca certa certeza certo chama chamada chamado chamar chefe chega chegar
chegou cidade cidades cima cinco civil claro clube codigo coisa coisas colocar com comeca comecar comecou comer comida
comigo comissao como companhia comprar comum comunicacao comunidade condicoes conhecer conhecido conhecimento consegue
conseguir conseguiu conselho consigo construcao conta contar conteudo continua continuar contra controle copa coracao corpo
costa criacao crianca criancas criar crime cultura cultural curso d da dados dando daqui dar das data de decisao defesa
deixa deixar deixou dela dele deles demais dentro depois desculpa desde desenvolvimento dessa dessas desse desses desta
deste deu deus deve devem deveria devido dez dezembro dia dias diferenca diferente diferentes dificil digital dinheiro
direcao direito direitos diretor disse disso diversas diversos diz dizem dizendo dizer do dois domingo dor dormir dos duas
durante e economia edicao educacao ela elas ele eles em embora empresa empresas encontra encontrar encontro energia enquanto
ensino entanto entao entender entrada entrar entre epoca equipe era eram errado escola escolha espaco especial especialmente
espera esperar espero essa essas esse esses esta estado estados estamos estao estar estas estava estavam este estes estilo
estou estudo estudos etc eu eua europa evento eventos ex exemplo exercito existe existem experiencia faca facebook facil
faco faculdade fala falando falar falou falta familia fase fato favor faz fazem fazendo fazer federal feira feita feito
feliz festa fevereiro fez fica ficar ficou filha filho filhos filme filmes fim final finalmente fiquei fiz fizeram fogo foi
fonte for fora foram forca forcas forma formacao forte fosse foto fotos frente fui fundo futebol futuro ganhar gente geral
globo gosta gostaria gosto governo gracas grande grandes grupo grupos guerra ha havia historia hoje homem homens hora horas
hospital houve http humano humanos i ia idade ideia igreja imagem imagens importa importante importantes in incluindo indo
informacao informacoes ingles inicio instituto interesse interior internacional internet ir ira irma irmao isso isto ja
janeiro jeito jesus joao jogar jogo jogos john jornal jose jovem jovens julho junho junto juntos justica la lado las legal
lei lembra ler leva levar levou lhe liberdade licenca lider liga linda lingua linha lista livre livro livros lo locais local
logo longe longo los lugar luta luz m mae maio maior maiores maioria mais mal maneira manha manter mao maos mar marco maria
mas massa me media medico medio medo meio melhor melhores membros menos mensagem mente mercado merda mes meses mesma mesmo
meu meus mil milhoes militar mim minha minhas ministerio ministro minutos missao modelo modo momento monte morrer morreu
morte mortos mostra mostrar motivo movimento mudanca mudar muita muitas muito muitos mulher mulheres mundial mundo municipal
municipio musica n na nacional nada nao nas natal negocio negocios nem nenhum nenhuma nessa nesse nesta neste ninguem nivel
no noite nome normal norte nos nossa nossas nosso nossos nota noticias nova novamente novas novembro novo novos num numa
numero nunca o objetivo obra obras obrigada obrigado of oficial oi olha olhar olhos on onde online ontem opiniao
oportunidade ordem organizacao original os ou ouro outra outras outro outros outubro ouvir p pagar pagina pai pais paises
palavra palavras papel para parar parece parte partes participacao partido partir passa passado passar passo passou paulo
paz pe pedir pedro pegar pela pelas pelo pelos pena pensa pensando pensar pequena pequeno perder pergunta periodo perto
pesquisa pessoa pessoal pessoas pior plano pode podem podemos poder poderia podia pois policia politica politico ponto
pontos populacao popular por porem porque porta portanto porto portugal portugues posicao possa possivel posso possui pouco
poucos povo pra praia precisa preciso preco premio presenca presente presidente primeira primeiro primeiros principais
principal principalmente prisao problema problemas processo producao professor profissional programa projeto projetos
propria proprio prova proxima proximo publica publico quais qual qualidade qualquer quando quanto quarta quarto quase quatro
que quem quer querem queria quero questao quiser r radio rapido razao reais real realidade realmente receber recebeu
recursos rede redes regiao rei relacao relacoes republica respeito responsavel resposta resto resultado resultados revista
rio rua s sabado sabe sabem saber sabia sai sair sala santa santos sao saude se seguinte seguir segunda segundo seguranca
sei seis seja sejam selecao sem semana semanas sempre sendo senhor senhora sentido sentir ser sera serao serem seria serie
serio servico servicos sete setembro seu seus sexo sexta show si sido significa silva sim simples simplesmente sinto sistema
site situacao so sob sobre sociais social sociedade sol somente somos sorte sou sua suas sucesso sul super superior ta tais
tal talvez tambem tanto tao tarde te tecnologia televisao tem tema temos tempo tempos tendo tenha tenho tentando tentar ter
tera teria termos terra teu teve texto the ti time tinha tinham tipo tirar titulo tive tivesse to toda todas todo todos
tomar tornar tornou total trabalhar trabalho traducao tras trata tres tribunal tu tua tudo tv twitter ultima ultimo ultimos
um uma umas uniao unica unico unidos universidade uns us usando usar uso vai vale valor vamos vao varias varios ve veio veja
vejo velho vem ver verdade verde versao vez vezes vi via viagem vida video vir visita vista visto vitoria viu viver vivo
voce voces volta voltar vontade votos vou voz x you zona
"""
COMUNS = frozenset(_COMUNS.split()) | FALA_ORAL


# ------------------------------------------------------------------ a régua (pura)
def fichas(txt) -> list[str]:
    """Minúsculas, sem acento, pontuação vira espaço (a mesma conta de `qa.normalizar`)."""
    t = unicodedata.normalize("NFKD", str(txt or "").lower())
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    return "".join(ch if ch.isalnum() else " " for ch in t).split()


def corpus(palavras_por_fonte: dict) -> dict[str, list[tuple[str, float, float]]]:
    """{ficha: [(fonte, s, conf)]} de todas as palavras das análises do projeto (o léxico do que a transcrição ouviu)."""
    out: dict[str, list] = {}
    for fid, pal in (palavras_por_fonte or {}).items():
        for p in pal or []:
            if len(p) < 3:
                continue
            c = float(p[3]) if len(p) > 3 and p[3] is not None else 1.0
            for f in fichas(p[2]):
                out.setdefault(f, []).append((fid, float(p[0]), c))
    return out


def ouvida_com_certeza(ficha: str, lex: dict | None, fonte=None, s: float | None = None) -> bool:
    """A mesma ficha ouvida com confiança >= CONF_CERTA em OUTRO ponto das análises (não a própria ocorrência)."""
    for fid, t, c in (lex or {}).get(ficha) or []:
        if c >= CONF_CERTA and not (fid == fonte and s is not None and abs(t - s) < 0.05):
            return True
    return False


def nomes_do_vocabulario(vocabulario: list | None = None, extra=()) -> set[str]:
    """As fichas que só quem resolve conhece (a grafia `para` do vocabulário do projeto e o nome do perfil): o resolvedor as grava
    em `origem.legenda_nomes` para a conferência, o portão e o conserto usarem a mesma régua (fecho da onda 9)."""
    out: set[str] = set()
    for v in vocabulario or []:
        if isinstance(v, dict) and v.get("para"):
            out |= set(fichas(v["para"]))
    for x in extra or ():
        out |= set(fichas(x))
    return out


def nomes_do_projeto(edl: dict | None = None, vocabulario: list | None = None, extra=()) -> set[str]:
    """Fichas dos nomes que a legenda pode escrever mesmo com confiança baixa: os da casa (resolvedor.NOMES_DA_CASA, que já soma
    os termos da casa), a grafia do vocabulário do projeto (`para`), o nome e o slug da marca do cliente (`origem.marca`) e os que
    o resolvedor gravou no EDL (`origem.legenda_nomes`: vocabulário e perfil; fecho da onda 9, a régua é a mesma nos três
    lugares)."""
    out: set[str] = set()
    try:
        from motor.etapas.resolvedor import NOMES_DA_CASA
        for n in NOMES_DA_CASA:
            out |= set(fichas(n))
    except Exception:  # noqa: BLE001, S110 - sem o resolvedor, valem os nomes do projeto
        pass
    out |= nomes_do_vocabulario(vocabulario, extra)
    origem = (edl or {}).get("origem") or {}
    marca = origem.get("marca") or {}
    if isinstance(marca, dict):
        for k in ("nome", "slug", "arroba"):
            out |= set(fichas(marca.get(k) or ""))
    for x in origem.get("legenda_nomes") or []:
        out |= set(fichas(x))
    return out


PARECIDA_MIN = 0.75


def escrevivel(txt, lex: dict | None, nomes: set | None = None, no_lugar_de: str = "") -> bool:
    """21/12 (Super Kal do dia: «creme» ia virar «crâmica»): para ESCREVER outra palavra no lugar não basta a segunda transcrição ter
    certeza. A palavra precisa existir (comum, nome do projeto ou ouvida com certeza na análise) ou ser quase a mesma («rapaziara» ->
    «rapaziada», «ossas» -> «nossas»). Senão a duvidosa só sai."""
    from difflib import SequenceMatcher
    fs = fichas(txt)
    if not fs:
        return False
    if all(f in COMUNS or f in (nomes or set()) or ouvida_com_certeza(f, lex) for f in fs):
        return True
    return SequenceMatcher(None, " ".join(fs), " ".join(fichas(no_lugar_de)), autojunk=False).ratio() >= PARECIDA_MIN


def julgar(txt, conf, *, fonte=None, s: float | None = None, lex: dict | None = None, nomes: set | None = None) -> tuple[bool, str]:
    """(fica, por quê). A régua inteira, para o resolvedor, o conserto e a conferência."""
    fs = fichas(txt)
    if not fs:
        return True, "sem letra"
    if conf is None:
        return True, "não veio da transcrição (vocabulário ou diretor)"
    c = float(conf)
    if c >= CONF_CERTA:
        return True, "transcrição com certeza"
    nomes = nomes or set()
    comum_vale = c >= CONF_PISO_COMUM          # fecho da onda 9: abaixo do piso, ser comum não confirma (a transcrição chutou)
    faltam = [f for f in fs if f not in nomes and not (comum_vale and f in COMUNS) and not ouvida_com_certeza(f, lex, fonte, s)]
    if not faltam:
        return True, "confirmada (nome do projeto, palavra comum ou ouvida com certeza em outro ponto)"
    return False, (f"confiança {c:.2f} da transcrição e «{' '.join(faltam)}» sem confirmação (não é nome do projeto, nem palavra "
                   f"comum do português, nem foi ouvida com certeza em outro ponto)").replace("0.", "0,")


def a_conferir(txt, conf, *, fonte=None, s: float | None = None, lex: dict | None = None, nomes: set | None = None) -> bool:
    """Fecho da onda 9: a palavra que fica pela régua mas que pode não existir (CONF_CERTA <= confiança < CONF_ALTA, nem comum,
    nem nome do projeto, nem ouvida com certeza em outro ponto). A conferência pergunta à segunda transcrição (ver `problemas`)."""
    if conf is None:
        return False
    c = float(conf)
    if not CONF_CERTA <= c < CONF_ALTA:
        return False
    nomes = nomes or set()
    return any(f not in nomes and f not in COMUNS and not ouvida_com_certeza(f, lex, fonte, s) for f in fichas(txt))


def parece_nome(txt: str, anterior: str | None) -> bool:
    """Maiúscula no meio da frase (não depois de ponto): nome próprio, que vai para `qa.riscos` quando sai."""
    t = str(txt or "").strip()
    if not t or not t[0].isupper() or anterior is None:
        return False
    return not re.search(r"[.!?…]\W*$", str(anterior).strip())


def filtrar_peca(pal: list, *, fonte=None, lex: dict | None = None, nomes: set | None = None) -> tuple[list, list[dict]]:
    """Palavras de uma peça de voz ([s, e, texto, conf, ...], tempo da fonte) -> (as que ficam, na mesma ordem e sem mexer em
    nada; as que saem, {"s", "e", "texto", "conf", "motivo", "nome"}). Para o resolvedor e o conserto: tirar a palavra da
    lista não move o tempo de nenhuma outra."""
    fica, sai = [], []
    ant = None
    for p in pal or []:
        conf = p[3] if len(p) > 3 else None
        ok, porque = julgar(p[2], conf, fonte=fonte, s=float(p[0]), lex=lex, nomes=nomes)
        if ok:
            fica.append(p)
        else:
            sai.append({"s": round(float(p[0]), 3), "e": round(float(p[1]), 3), "texto": str(p[2]), "conf": conf,
                        "motivo": porque, "nome": parece_nome(p[2], ant)})
        ant = p[2]
    return fica, sai


def avisos(sai: list[dict], fonte=None) -> list[str]:
    """Frases para `qa.riscos`: o que saiu da legenda e o nome próprio incerto (para a grafia ir para o vocabulário)."""
    out = []
    for x in sai:
        onde = (f"{fonte} {x['s']:.2f} s" if fonte else f"{x['s']:.2f} s").replace(".", ",")
        c = "" if x.get("conf") is None else f", confiança {float(x['conf']):.2f}".replace(".", ",")
        if x.get("nome"):
            out.append(f"legenda: nome próprio incerto «{x['texto']}» ({onde}{c}) saiu da legenda; se é nome do projeto, "
                       f"ponha a grafia no vocabulário")
        else:
            out.append(f"legenda: «{x['texto']}» ({onde}{c}) saiu: sem certeza da transcrição")
    return out


# ------------------------------------------------------------------ a legenda do EDL
def _par(pal: list, s: float, txt) -> list | None:
    """A palavra da análise que é esta palavra da legenda: mesmo texto (fichas), com o tempo da fonte dentro dela (com folga)."""
    alvo = fichas(txt)
    cand = [p for p in pal or [] if float(p[0]) - PAR_FOLGA_S <= s <= float(p[1]) + PAR_FOLGA_S and fichas(p[2]) == alvo]
    return min(cand, key=lambda p: abs((float(p[0]) + float(p[1])) / 2 - s)) if cand else None


def mapear(edl: dict, palavras_por_fonte: dict) -> list[dict]:
    """Cada palavra de `legendas.palavras` com a peça de voz que toca nela, o tempo da fonte e a palavra da análise (conf)."""
    voz = sorted(edl.get("voz") or [], key=lambda v: float(v["t0"]))
    out = []
    for i, w in enumerate((edl.get("legendas") or {}).get("palavras") or []):
        if not isinstance(w, (list, tuple)) or len(w) < 3:
            continue
        m = (float(w[0]) + float(w[1])) / 2
        v = next((v for v in voz if float(v["t0"]) - VOZ_FOLGA_S <= m <= float(v["t1"]) + VOZ_FOLGA_S), None)
        item = {"i": i, "t0": float(w[0]), "t1": float(w[1]), "texto": str(w[2]), "voz": None, "fonte": None, "s": None, "conf": None}
        if v is not None:
            s = float(v["s0"]) + (m - float(v["t0"])) * float(v.get("vel", 1.0) or 1.0)
            p = _par(palavras_por_fonte.get(v.get("fonte")) or [], s, w[2])
            item.update(voz=v["id"], fonte=v.get("fonte"), s=round(s, 3))
            if p is not None:
                item.update(conf=float(p[3]) if len(p) > 3 and p[3] is not None else None, s_par=round(float(p[0]), 3),
                            e_par=round(float(p[1]), 3))
        out.append(item)
    return out


def _junto(a: float, b: float, s: float, e: float) -> bool:
    """A palavra [a, b] da segunda transcrição é a mesma posição da palavra [s, e] da análise: metade (ou mais) da menor das duas
    em comum; palavra de duração zero (o Whisper às vezes dá) conta se cai dentro da outra, com SEGUNDA_FOLGA_S."""
    comum = min(b, e) - max(a, s)
    menor = min(b - a, e - s)
    if menor <= 1e-6:
        return s - SEGUNDA_FOLGA_S <= a <= e + SEGUNDA_FOLGA_S
    return comum >= 0.5 * menor


def problemas(edl: dict, palavras_por_fonte: dict, *, nomes: set | None = None, segunda=None) -> list[dict]:
    """Função pura (com `segunda` injetável): as palavras da legenda que a régua tira. `segunda(fonte, a, b)` -> palavras
    [s, e, texto, conf] em tempo da FONTE (uma segunda transcrição da janela) ou None. Cada problema: {"i", "t0", "t1", "texto",
    "fonte", "s", "conf", "motivo", "forma"}; forma = a palavra que a segunda transcrição ouviu com certeza no mesmo ponto e que
    passa na régua (o conserto troca); None = a palavra sai."""
    lex = corpus(palavras_por_fonte)
    if nomes is None:
        nomes = nomes_do_projeto(edl)
    out = []
    for it in mapear(edl, palavras_por_fonte):
        if it["conf"] is None:
            continue
        s = it.get("s_par", it["s"])
        ok, porque = julgar(it["texto"], it["conf"], fonte=it["fonte"], s=s, lex=lex, nomes=nomes)
        suspeita = ok and segunda is not None and a_conferir(it["texto"], it["conf"], fonte=it["fonte"], s=s, lex=lex, nomes=nomes)
        if ok and not suspeita:
            continue
        if suspeita:
            # fecho da onda 9: confiança "boa" mas palavra que nem é comum nem foi ouvida com certeza em outro ponto: só sai se a
            # segunda transcrição ouvir OUTRA palavra com certeza no mesmo ponto (prova de que a primeira errou)
            try:
                ouv = segunda(it["fonte"], s - SEGUNDA_JANELA_S, s + SEGUNDA_JANELA_S) or []
            except Exception:  # noqa: BLE001 - sem a segunda transcrição vale a régua (fica)
                ouv = []
            e = it.get("e_par", s)
            certas = [o for o in ouv if len(o) >= 3 and _junto(float(o[0]), float(o[1]), s, e)
                      and (float(o[3]) if len(o) > 3 and o[3] is not None else 0.0) >= CONF_CERTA and fichas(o[2])]
            if not certas or any(fichas(o[2]) == fichas(it["texto"]) for o in certas):
                continue
            boas = [o for o in certas if escrevivel(o[2], lex, nomes, it["texto"])]
            melhor = max(boas, key=lambda o: min(float(o[1]), e) - max(float(o[0]), s)) if boas else None
            forma = re.sub(r"^[^\w]+|[^\w]+$", "", str(melhor[2])) if melhor is not None else None
            outra = re.sub(r"^[^\w]+|[^\w]+$", "", str(max(certas, key=lambda o: min(float(o[1]), e) - max(float(o[0]), s))[2]))
            porque = (f"confiança {float(it['conf']):.2f}, palavra que nem é comum nem foi ouvida com certeza em outro ponto, e a "
                      f"segunda transcrição ouviu «{outra}» com certeza no mesmo ponto").replace("0.", "0,")
            out.append({"i": it["i"], "t0": round(it["t0"], 3), "t1": round(it["t1"], 3), "texto": it["texto"], "fonte": it["fonte"],
                        "s": round(s, 3), "conf": round(float(it["conf"]), 2), "motivo": porque, "forma": forma or None})
            continue
        forma = None
        if segunda is not None:
            try:
                ouv = segunda(it["fonte"], s - SEGUNDA_JANELA_S, s + SEGUNDA_JANELA_S) or []
            except Exception:  # noqa: BLE001 - sem a segunda transcrição vale a régua
                ouv = []
            e = it.get("e_par", s)
            perto = [o for o in ouv if len(o) >= 3 and _junto(float(o[0]), float(o[1]), s, e)]
            certas = [o for o in perto if (float(o[3]) if len(o) > 3 and o[3] is not None else 0.0) >= CONF_CERTA]
            if any(fichas(o[2]) == fichas(it["texto"]) for o in certas):
                continue                                   # a segunda transcrição ouviu a mesma palavra com certeza
            boas = [o for o in certas if escrevivel(o[2], lex, nomes, it["texto"])]
            if boas:
                melhor = max(boas, key=lambda o: min(float(o[1]), e) - max(float(o[0]), s))
                forma = re.sub(r"^[^\w]+|[^\w]+$", "", str(melhor[2]))
                porque += f"; a segunda transcrição ouviu «{forma}» com certeza no mesmo ponto"
        out.append({"i": it["i"], "t0": round(it["t0"], 3), "t1": round(it["t1"], 3), "texto": it["texto"], "fonte": it["fonte"],
                    "s": round(s, 3), "conf": round(float(it["conf"]), 2), "motivo": porque, "forma": forma or None})
    return out


_CENTAVOS = re.compile(r"^[,.](\d{1,3})\s*(kg|g|l|ml|cm|m|%)?[^\w%]*$", re.I)
_INTEIRO = re.compile(r"^\W*(?:r\$\s*)?\d{1,4}$", re.I)
_CENTAVOS_SOLTOS = re.compile(r"^(\d{2})(kg|g|l|ml)?$", re.I)
JUNTA_NUMERO_S = 0.6


# 22/12 (batida de loja, filme 1: «sem», «quatro» e «reais» gigantes em amarelo): palavra de ligação, número por extenso e a moeda
# sozinha não vendem nada; nunca são a palavra grande da legenda
SEM_DESTAQUE = frozenset("""a o as os um uma uns umas de da do das dos em no na nos nas num numa por pra para pro pras pros com sem que e ou
mas se ja ai ne ta to viu tem temos ter tinha foi vai vao eu ele ela eles elas voce voces isso esse essa este esta aqui la ali meu minha
seu sua mais bem muito entao tambem assim como quando onde porque bom boa ser estar esta estao sao era zero dois duas tres quatro cinco seis
sete oito nove dez onze doze treze quatorze quinze vinte trinta quarenta cinquenta sessenta setenta oitenta noventa cem cento mil real
reais centavo centavos quilo quilos grama gramas ml litro litros""".split())


def pode_destacar(txt) -> bool:
    if any(ch.isdigit() for ch in str(txt or "")):
        return True
    fs = fichas(txt)
    return bool(fs) and not all(f in SEM_DESTAQUE for f in fs)


_UNIDADE_DO_PRECO = frozenset(("reais", "real", "centavo", "centavos", "quilo", "quilos", "grama", "gramas", "ml", "litro", "litros"))


def podar_destaques(pal: list) -> None:
    """NO LUGAR: a palavra que não vende nada perde o destaque. «reais» colado no número é parte do preço («9,99 reais») e fica."""
    for i, w in enumerate(pal or []):
        if len(w) < 4 or not w[3] or pode_destacar(w[2]):
            continue
        antes = pal[i - 1] if i else None
        if (antes is not None and "".join(fichas(w[2])) in _UNIDADE_DO_PRECO and any(ch.isdigit() for ch in str(antes[2]))
                and float(w[0]) - float(antes[1]) <= JUNTA_NUMERO_S):
            continue
        w[3] = 0


def _numero_inteiro(a: str, dec: str, un: str | None) -> str:
    """«34» + «99» + «kg» -> «34,99/kg» (preço por quilo); «2» + «5» + «kg» -> «2,5kg» (peso)."""
    return f"{a.strip()},{dec}" + ((f"/{un}" if len(dec) == 2 and un.lower() in ("kg", "l") else un) if un else "")


def juntar_numeros(pal: list) -> list:
    """21/12 (Super Kal do açougue: «por 34» e depois «99kg»): a transcrição parte o número falado em «34» e «,99kg». Na legenda
    cada pedaço virava uma palavra, a conferência tirava o segundo e sobrava preço errado na tela. Aqui os pedaços viram uma
    palavra só, com o tempo dos dois e a menor confiança. O resto da lista não muda."""
    out: list = []
    for p in pal or []:
        m = _CENTAVOS.match(str(p[2]).strip()) if len(p) > 2 else None
        if m and out and _INTEIRO.match(str(out[-1][2]).strip()) and float(p[0]) - float(out[-1][1]) <= JUNTA_NUMERO_S:
            a = list(out[-1])
            a[1], a[2] = p[1], _numero_inteiro(str(a[2]), m.group(1), m.group(2))
            if len(a) > 3 and len(p) > 3 and a[3] is not None and p[3] is not None:
                a[3] = min(float(a[3]), float(p[3]))
            out[-1] = a
        else:
            out.append(p)
    return out


_R_SOLTO = re.compile(r"^r\$?$", re.I)
_PRECO_PRONTO = re.compile(r"^\d{1,4}(?:[.,]\d{2})?(?:/(?:kg|l))?\W*$", re.I)
_REAIS = re.compile(r"^rea(?:l|is)\b", re.I)
CENTAVOS_DE_PRECO = frozenset(("99", "98", "95", "90", "89", "79", "69", "59", "50", "49", "39", "29", "19"))


def _tempo_da_junta(a: list, b: list, voz: list | None) -> tuple[float, float]:
    """O tempo da palavra que junta `a` e `b` (em ordem). A conferência legenda_x_fala pede a palavra INTEIRA dentro de uma peça de voz:
    quando os dois pedaços caem em peças diferentes (batida de loja, filme 1: «2» no fim de uma e «99» no começo da outra, a palavra
    juntada ia de 35,1 a 36,8 s e foi dada como «fora de qualquer fala»), vale o tempo do pedaço que cabe numa peça, o segundo primeiro
    (é quando o preço termina de ser dito). Sem a lista de voz, pedaços separados por mais de 0,05 s usam o tempo do segundo."""
    uniao = (float(a[0]), float(b[1]))
    if voz is None:
        return uniao if float(b[0]) - float(a[1]) <= 0.05 else (float(b[0]), float(b[1]))

    def cabe(t0, t1):
        return any(float(v["t0"]) - 0.1 <= t0 and t1 <= float(v["t1"]) + 0.1 for v in voz)
    for t0, t1 in (uniao, (float(b[0]), float(b[1])), (float(a[0]), float(a[1]))):
        if cabe(t0, t1):
            return t0, t1
    return float(b[0]), float(b[1])


def acertar_precos(pal: list, voz: list | None = None) -> list:
    """21/12 (batida de loja do Super Kal, filme 1: a legenda saiu «R» sozinho numa página, «R 2,99» e «2 99 reais», que se lê 99
    reais num milho de R$ 2,99). Sobre a legenda INTEIRA do filme ([t0, t1, texto, chave]), porque o preço às vezes cai partido
    entre duas peças de voz:
    1. inteiro + dois algarismos colados no tempo viram o preço («2» + «99» -> «2,99»), só com marca de preço: «reais» depois,
       «R»/«R$» antes ou centavos de etiqueta (99, 90, 49...);
    2. «R» ou «R$» solto antes do preço entra nele («R» + «49,00» -> «R$ 49,00»).
    O resto da lista não muda. Devolve uma lista nova."""
    seq = [list(p) for p in pal or []]
    out: list = []
    i = 0
    while i < len(seq):
        p = seq[i]
        txt = str(p[2]).strip() if len(p) > 2 else ""
        nx = seq[i + 1] if i + 1 < len(seq) else None
        m = _CENTAVOS_SOLTOS.match(str(nx[2]).strip()) if nx is not None and len(nx) > 2 else None
        if m and _INTEIRO.match(txt) and float(nx[0]) - float(p[1]) <= JUNTA_NUMERO_S:
            depois = seq[i + 2] if i + 2 < len(seq) else None
            antes = out[-1] if out else None
            marca = ((depois is not None and _REAIS.match(str(depois[2]).strip())) or (antes is not None and _R_SOLTO.match(str(antes[2]).strip()))
                     or txt.lower().startswith("r$") or m.group(1) in CENTAVOS_DE_PRECO)
            if marca:
                a = list(p)
                a[0], a[1] = _tempo_da_junta(p, nx, voz)
                a[2] = _numero_inteiro(txt, m.group(1), m.group(2))
                if len(a) > 3 and len(nx) > 3:
                    a[3] = max(int(bool(a[3])), int(bool(nx[3])))
                out.append(a)
                i += 2
                continue
        out.append(p)
        i += 1
    fim: list = []
    for p in out:
        ant = fim[-1] if fim else None
        if (ant is not None and _R_SOLTO.match(str(ant[2]).strip()) and _PRECO_PRONTO.match(str(p[2]).strip())
                and float(p[0]) - float(ant[1]) <= JUNTA_NUMERO_S):
            a = list(p)
            a[0], a[1] = _tempo_da_junta(ant, p, voz)
            a[2] = "R$ " + str(p[2]).strip()
            if len(a) > 3 and len(ant) > 3:
                a[3] = max(int(bool(a[3])), int(bool(ant[3])))
            if len(a) > 4 and len(ant) > 4:                # 22/12: a pontuação presa à palavra (5º campo) é a de antes do «R»
                a[4] = max(int(a[4] or 0), int(ant[4] or 0))
            fim[-1] = a
        else:
            fim.append(p)
    return fim


def acertar_precos_no_edl(edl: dict) -> list[str]:
    """A mesma regra na legenda já gravada (o conserto parte de edições de antes dela). NO LUGAR. -> notas."""
    lg = edl.get("legendas") or {}
    pal = lg.get("palavras")
    if not isinstance(pal, list) or not pal:
        return []
    novo = acertar_precos(pal, [v for v in edl.get("voz") or [] if isinstance(v, dict) and "t0" in v and "t1" in v])
    if len(novo) == len(pal) and all(list(a) == list(b) for a, b in zip(novo, pal)):
        return []
    antes = {(round(float(p[0]), 3), str(p[2])) for p in pal}
    mudou = [p for p in novo if (round(float(p[0]), 3), str(p[2])) not in antes]
    lg["palavras"] = novo
    return [f"legenda: preço escrito inteiro «{p[2]}» em {float(p[0]):.1f} s".replace(".", ",") for p in mudou[:8]]


_FIM_FRASE = re.compile(r"[.,!?;:…]\W*$")
GRUDADA_S = 0.12
SEGUE_S = 0.4


def sem_sobra_da_ponta(pal: list, fonte: list) -> list:
    """21/12 (Super Kal do açougue: legenda «filé», «Boy» e «uma» soltos): o corte procura a pausa e às vezes leva o rabo da frase
    de antes («contra | filé. Contra filé é...») ou a cabeça da de depois («top, uma | linha que...»). A palavra de sobra não vai para a
    legenda. `pal`: as palavras da peça; `fonte`: todas as da fonte. Só a ponta, uma palavra de cada lado; a peça nunca fica vazia."""
    out = list(pal or [])
    if len(out) < 2 or not fonte:
        return out
    seq = sorted((w for w in fonte if len(w) > 2 and str(w[2]).strip()), key=lambda w: float(w[0]))
    a, z = out[0], out[-1]
    antes = next((w for w in reversed(seq) if float(w[0]) < float(a[0]) - 1e-3), None)
    depois = next((w for w in seq if float(w[0]) > float(z[0]) + 1e-3), None)
    if len(out) >= 3 and antes is not None and _FIM_FRASE.search(str(a[2])) and not _FIM_FRASE.search(str(antes[2])) \
            and float(a[0]) - float(antes[1]) <= GRUDADA_S:
        out = out[1:]
    if len(out) >= 2 and depois is not None and _FIM_FRASE.search(str(out[-2][2])) and not _FIM_FRASE.search(str(z[2])) \
            and float(depois[0]) - float(z[1]) <= SEGUE_S:
        out = out[:-1]
    return out


def limpar_sobras(edl: dict, palavras_por_fonte: dict) -> list[str]:
    """A mesma regra na legenda já gravada (o conserto parte de edições de antes dela). NO LUGAR. -> notas."""
    pal = (edl.get("legendas") or {}).get("palavras")
    if not isinstance(pal, list):
        return []
    notas = []
    for v in edl.get("voz") or []:
        fonte = palavras_por_fonte.get(v.get("fonte")) or []
        s0, s1, vel = float(v["s0"]), float(v["s1"]), float(v.get("vel", 1.0) or 1.0)
        dela = [w for w in fonte if s0 <= (float(w[0]) + float(w[1])) / 2 < s1]
        ficam = {id(w) for w in sem_sobra_da_ponta(dela, fonte)}
        for w in dela:
            if id(w) in ficam:
                continue
            m = float(v["t0"]) + ((float(w[0]) + float(w[1])) / 2 - s0) / vel
            i = next((k for k, x in enumerate(pal) if _norm_txt(x[2]) == _norm_txt(w[2]) and float(x[0]) - 0.08 <= m <= float(x[1]) + 0.08), None)
            if i is not None:
                notas.append(f"legenda: «{pal[i][2]}» em {float(pal[i][0]):.2f} s saiu (sobra da frase vizinha)".replace(".", ",", 1))
                del pal[i]
    return notas


def _norm_txt(t) -> str:
    import unicodedata as _u
    t = _u.normalize("NFKD", str(t or "").lower())
    return "".join(c for c in t if c.isalnum())


def corrigir_legenda(edl: dict, probs: list[dict]) -> tuple[dict, list[str]]:
    """O conserto na raiz (puro): cada palavra duvidosa sai de `legendas.palavras` (ou vira a `forma` confirmada), achada pelo
    índice E pelo tempo e texto (o índice velho não apaga a palavra errada). Nenhuma outra palavra muda de tempo.
    -> (EDL novo, notas)."""
    import copy
    novo = copy.deepcopy(edl)
    pal = (novo.get("legendas") or {}).get("palavras")
    if not isinstance(pal, list) or not probs:
        return novo, []
    notas, tirar = [], set()
    for pr in probs:
        i = pr.get("i")
        # 17/12 (prova 4 do filme 1, v41): a conferência arredonda o tempo (65,679 x 65,68 no EDL) e a tolerância de 1 ms deixava
        # a palavra sem achar; o conserto não mudava nada, a volta ia ao diretor e o editor parava perguntando. Agora: mesmo texto
        # (sem pontuação nem caixa) a até 60 ms; senão o mais perto a até 0,5 s.
        alvo_txt = _norm_txt(pr.get("texto"))
        t_pr = float(pr.get("t0", -9))
        ok = isinstance(i, int) and 0 <= i < len(pal) and _norm_txt(pal[i][2]) == alvo_txt and abs(float(pal[i][0]) - t_pr) < 0.06
        if not ok:
            cand = [(abs(float(w[0]) - t_pr), k) for k, w in enumerate(pal) if _norm_txt(w[2]) == alvo_txt and abs(float(w[0]) - t_pr) < 0.5]
            i = min(cand)[1] if cand else None
        if i is None:
            continue
        onde = f"{float(pal[i][0]):.2f} s".replace(".", ",")
        # 21/12: metade de um número nunca sai sozinha («por 34» no lugar de «por 34,99/kg» é preço errado na tela)
        cent = _CENTAVOS_SOLTOS.match(str(pal[i][2]).strip())
        if cent and i > 0 and i - 1 not in tirar and _INTEIRO.match(str(pal[i - 1][2]).strip()) \
                and float(pal[i][0]) - float(pal[i - 1][1]) <= JUNTA_NUMERO_S:
            junto = _numero_inteiro(str(pal[i - 1][2]), cent.group(1), cent.group(2))
            notas.append(f"legenda: «{pal[i - 1][2]}» e «{pr['texto']}» em {onde} viraram «{junto}» (é um número só)")
            pal[i - 1] = [pal[i - 1][0], pal[i][1], junto] + list(pal[i - 1][3:])
            tirar.add(i)
        elif pr.get("forma"):
            pal[i] = [pal[i][0], pal[i][1], pr["forma"]] + list(pal[i][3:])
            notas.append(f"legenda: «{pr['texto']}» em {onde} virou «{pr['forma']}» (a segunda transcrição ouviu com certeza)")
        else:
            tirar.add(i)
            notas.append(f"legenda: «{pr['texto']}» em {onde} saiu (sem certeza da transcrição)")
    if tirar:
        from motor.etapas.montagem.sentido import sem_palavras   # 22/12: a marca de fim de frase da palavra tirada passa para a seguinte
        novo["legendas"]["palavras"] = sem_palavras(pal, tirar)
    return novo, notas


# ------------------------------------------------------------------ a checagem
def palavras_das_fontes(edl: dict, fontes) -> dict:
    """{fonte: palavras da análise} das fontes que a voz usa (`montagem.cortes.palavras`: analise.json ao lado do áudio)."""
    from motor.etapas.montagem import cortes as C
    out = {}
    for fid in sorted({v.get("fonte") for v in edl.get("voz") or [] if v.get("fonte")}):
        try:
            out[fid] = C.palavras(fontes, fid)
        except Exception:  # noqa: BLE001 - fonte sem análise: as palavras dela não são julgadas aqui
            out[fid] = []
    return out


def _segunda_da_conferencia(c):
    """A segunda transcrição pela conferência (o mesmo transcritor dela, janela da fonte, com cache): palavras em tempo da fonte.
    EDITOR_LEGENDA_SEGUNDA=0 desliga (só a régua)."""
    if os.environ.get("EDITOR_LEGENDA_SEGUNDA", "1").strip() == "0" or not hasattr(c, "transcrever_janela"):
        return None

    def ouvir(fid, a, b):
        a = max(0.0, float(a))
        tr = c.transcrever_janela(fid, a, float(b))
        if not tr or tr.get("erro"):
            return None
        return [[float(w[0]) + a, float(w[1]) + a, w[2], w[3] if len(w) > 3 else None]
                for s in tr.get("segmentos") or [] for w in s.get("palavras") or []]
    return ouvir


def checar(c):
    edl = c.edl
    pal = (edl.get("legendas") or {}).get("palavras") or []
    if not pal:
        return {"ok": True, "detalhe": "sem legenda palavra a palavra no EDL"}
    if getattr(c, "fontes", None) is None:
        return {"ok": True, "detalhe": "sem as fontes: a confiança das palavras não se recupera aqui (vale a régua do resolvedor)"}
    pecas: list[dict] = []
    sit: dict = {}                                              # quantas gravações da voz foram ouvidas por inteiro
    try:        # 22/12: o filme passou com «sonduria» e «temos bom garoto» porque ninguém tinha OUVIDO a gravação além da transcrição
        from motor.etapas import legenda_ouvido as LO, ouvido_cerebro as OC
        from motor.etapas.escuta import dicas_do_pedido
        ped = " ".join(str(x.get("texto") or "") for x in (getattr(c, "contexto", None) or {}).get("pedidos") or [] if isinstance(x, dict))
        OC.garantir(edl, getattr(c, "cfg", None), dicas=dicas_do_pedido({"texto": ped}) if ped.strip() else None, contexto=ped)
        sit = LO.situacao(edl, c.fontes)
        ouv, ditas = LO.ouvidos(edl, c.fontes), palavras_das_fontes(edl, c.fontes)
        pecas = LO.velhas(edl, ouv, ditas)
        pecas += LO.mudas(edl, ouv, ditas) if pecas else []
    except Exception:  # noqa: BLE001 - sem o segundo ouvido vale a régua de sempre
        pecas = []
    pp = palavras_das_fontes(edl, c.fontes)
    if not any(pp.values()):
        return {"ok": True, "detalhe": "as fontes não têm análise com palavras (clipe pronto): nada a julgar"}
    mp = mapear(edl, pp)
    julgadas = sum(1 for x in mp if x["conf"] is not None)
    probs = problemas(edl, pp, segunda=_segunda_da_conferencia(c))
    det = f"{julgadas} de {len(pal)} palavra(s) da legenda com a confiança da transcrição"
    if sit.get("ouvidas", 0) < sit.get("fontes", 0):
        det += f"; o Gemini ouviu por inteiro {sit['ouvidas']} de {sit['fontes']} gravação(ões) da voz"
    if pecas:
        errada = "; ".join(f"«{x['de']}» em {x['t0']:.1f} s é «{x['para']}»".replace(".", ",") if x["para"] else f"«{x['de']}» não foi dito" for x in pecas[:8])
        return {"ok": False, "valor": {"julgadas": julgadas, "problemas": probs[:LISTA_MAX], "pecas": pecas[:LISTA_MAX], "ouvido": sit},
                "detalhe": f"{det}; {len(pecas)} trecho(s) da legenda diferente(s) do que o Gemini ouviu na gravação: {errada}"}
    from motor.etapas.camadas import textos_fora_da_hora
    textos = textos_fora_da_hora(edl)
    if textos and not probs:
        return {"ok": False, "valor": {"julgadas": julgadas, "problemas": [], "textos": textos[:LISTA_MAX], "ouvido": sit},
                "detalhe": det + "; texto na tela longe da palavra dele: " + "; ".join(f"«{x['texto']}» em {x['de']:.1f} s, dito em {x['t']:.1f} s".replace(".", ",") for x in textos[:6])}
    if not probs:
        return {"ok": True, "valor": {"julgadas": julgadas, "problemas": [], "ouvido": sit}, "detalhe": det + "; nenhuma sem certeza"}
    lista = "; ".join(f"«{p['texto']}» em {p['t0']:.2f} s (fonte {p['fonte']} {p['s']:.2f} s, confiança {p['conf']:.2f})".replace(".", ",")
                      for p in probs[:8])
    return {"ok": False, "valor": {"julgadas": julgadas, "problemas": probs[:LISTA_MAX], "ouvido": sit},
            "detalhe": f"{det}; {len(probs)} palavra(s) que não existem ou sem certeza da transcrição na legenda: {lista} "
                       f"(sem certeza, a palavra sai da legenda)"}
