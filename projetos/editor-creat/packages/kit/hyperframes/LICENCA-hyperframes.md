# HyperFrames dentro do kit: origem, licença e o que mudou

16/12/2026, onda 6. Arquivos em `fontes/` vêm do registro do HyperFrames (heygen-com/hyperframes, **Apache License 2.0**, texto
completo em `LICENSE-Apache-2.0.txt` ao lado), baixados com `hyperframes add` da versão **0.10.46** do CLI (npm `hyperframes`,
fixada). Copyright (c) HeyGen e colaboradores do projeto HyperFrames.

## O que está aqui
- `fontes/caption-*.html` (15 estilos de legenda), `editorial-flash-overlay.html`, `organic-light-leak-overlay.html`,
  `hw-scribble-transition.html`, `mk-clone-wall-transition.html`, `grid-pixelate-wipe.html`, `fade-through.html`,
  `curtain-reveal.html`, `paper-collage-reveal.html` e a textura `concrete-042-a.png`: **sem alteração** no arquivo.
- `fontes/casa-grade-pixel.html` e `fontes/casa-veu.html`: obras derivadas escritas pela casa a partir dos fragmentos
  `grid-pixelate-wipe` e `fade-through` (cabeçalho de cada um diz o que mudou).

## O que a ponte muda na hora do render (aviso de modificação, Apache 2.0, seção 4b)
`ponte.cjs` copia o arquivo para uma pasta temporária e, só nessa cópia: troca as palavras de exemplo pelas da fala do filme
e as páginas pelas da casa; troca a palavra-chave; troca 1920x1080 pela caixa do bloco (zona segura do kit ou quadro inteiro);
troca a duração; tira os links do Google Fonts e do CDN do GSAP (as fontes são os arquivos OFL do kit e o GSAP é o do kit, sem
rede); aplica as trocas da receita em `registro.json` (largura útil, cor, texto, esconder a camada de tubo do glitch); e força
fundo transparente. O arquivo vendorizado nunca é reescrito.

## Fora do filme
- Nada da marca HyperFrames ou HeyGen é desenhado: as palavras de exemplo ("HyperFrames", "Every great video...") são sempre
  trocadas, e a ponte recusa bloco que ainda busque algo na rede.
- Telemetria, checagem de atualização e instalação automática desligadas por variável de ambiente em toda chamada.
