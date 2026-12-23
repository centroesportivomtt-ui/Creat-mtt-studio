"""APOIO DE FALA DE FORA DO PROJETO (22/12): imagem e vídeo de banco com licença comercial, ilustrando a frase.

Ordem do dono (22/12): "o editor precisa de um banco de recursos rico (apoio de fala, imagens, elementos...)". Até aqui a fala
só era coberta com o que foi gravado no projeto; "churrasco no fundo de casa", "casal", "ceia" ficavam sem imagem nenhuma.

O caminho de uma frase (quem chama é etapas/broll_frase.py, só para o que o material do projeto não mostra):
1. `regras`: o pedido do dono proíbe cena de fora? Então nada daqui roda.
   Depois, `prateleira`: as imagens da casa (CC0, só metadado no repositório), que respondem sem chave, sem rede e sem modelo.
2. `consultas`: a frase vira 2 a 3 buscas curtas em inglês.
3. `provedores`: Pixabay e Pexels (com chave); se nenhum serve, Wikimedia Commons e Openverse (sem chave, só CC0 e domínio
   público). `licencas` é o filtro duro: licença fora da lista branca nem chega à escolha.
4. `servico.Apoio.achar`: as PRÉVIAS (miniaturas) são comparadas com a frase pelo SigLIP 2 que o motor já usa; nota mínima,
   vertical na frente, sem texto nem marca d'água. Só a escolhida vira ficha. Nada é baixado inteiro aqui.
5. `servico.Apoio.materializar`: só o que ficou no filme final é baixado (termos dos bancos: não espelhar catálogo), vira um
   clipe mudo (`preparo`) e é copiado para o armazenamento do projeto, para o filme remontar igual.
   O vídeo entra pelo melhor pedaço (movimento e nitidez), com a luz perto da do filme.
6. `completar` (23/12): com o filme já encaixado, mede quanto tempo ele fica só com gente falando e completa com o material do cliente e a
   prateleira até a cobertura do filme aprovado. A medida vai para `origem.apoio_medida`. `juntar` põe fichas novas na prateleira.
7. `geracao`: imagem por IA, desligada por padrão; ligada, só quando um banco com chave respondeu e não tinha a cena.

Nada aqui derruba um filme: rede fora, cota estourada ou arquivo ruim viram aviso e a tela volta para quem fala.

Variáveis (todas opcionais):
  EDITOR_APOIO_EXTERNO=0        desliga tudo o que vem de fora
  EDITOR_PRATELEIRA=0           desliga só a prateleira da casa (volta a ser só banco de fora)
  PIXABAY_API_KEY, PEXELS_API_KEY   ou a rota PUT /v1/bancos/chaves (<dados>/segredos/bancos.json)
  EDITOR_APOIO_ABERTOS=0        não consulta Commons e Openverse
  EDITOR_APOIO_NOTA=0.10        nota mínima da prévia (probabilidade do SigLIP)
  EDITOR_APOIO_CACHE_MB=300     teto do cache em <dados>/cache/apoio
  EDITOR_APOIO_LIVRE_GB=2.0     com menos que isto livre, nada é baixado (nunca menos que o mínimo da montagem + 0,5 GB)
  EDITOR_APOIO_FILME_MAX=45, EDITOR_APOIO_FILME_MB=350   teto de arquivos e de tamanho por projeto (a versão entregue e a nova: 10 a 14 cada)
  EDITOR_APOIO_PRAZO_S=90       tempo máximo de uma busca (todas as frases de uma direção)
  EDITOR_APOIO_BAIXAR_S=240     tempo máximo para baixar os arquivos de um filme (dois por vez)
  EDITOR_APOIO_IA=1             liga a imagem por IA (precisa também de EDITOR_VERTEX_KEY); sem a variável: desligada
  EDITOR_APOIO_IA_MAX=6, EDITOR_APOIO_IA_USD=0.40   teto por filme
  EDITOR_APOIO_IA_MODELO        fixa o modelo de imagem
"""
from __future__ import annotations

import os


def num(nome: str, padrao: float) -> float:
    """Número do ambiente; vazio, inválido ou negativo vale o padrão."""
    try:
        v = float(os.environ.get(nome, "").strip().replace(",", ".") or padrao)
    except ValueError:
        return padrao
    return v if v >= 0 else padrao


def ligado() -> bool:
    return os.environ.get("EDITOR_APOIO_EXTERNO", "1").strip() != "0"


def pasta_cache(cfg):
    import pathlib
    return pathlib.Path(cfg.dados) / "cache" / "apoio"
