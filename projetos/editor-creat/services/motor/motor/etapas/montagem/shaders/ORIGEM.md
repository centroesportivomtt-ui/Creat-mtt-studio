# Shaders de transição: origem, licença e medição

Pasta usada por `motor/etapas/montagem/gl.py` (FX `gl` do EDL). Trazida em 01/12/2026 a partir do estudo da casa
(`docs/stack-ferramentas-2026.md`, linha 12, "Transições por shader").

## O que veio, de onde e em que versão

| item | valor |
|---|---|
| pacote | `gl-transitions` 3.5.0 (npm, publicado em 2026-12-01T09:32:57Z) |
| repositório | https://github.com/gl-transitions/gl-transitions |
| commit fixado | `993fcf82fd4e47edb018483e645be2aff45f102a` (branch master; é o commit da proveniência SLSA do npm, `resolvedDependencies.digest.gitCommit`) |
| tarball | https://registry.npmjs.org/gl-transitions/-/gl-transitions-3.5.0.tgz |
| integridade (npm) | `sha512-uaLQ/C+R1EGrfJ5SBqyHU4o671tIlJEKM+OJ59KjVxUto6oCGifMo+MmQoCgVsD6z+sjLcuHUJSouEvDJUHnog==` (conferida no download), sha1 `3ea5770e451f17a091e6e485aa329ab471c7c641` |
| copiado | `glsl3/*.glsl` (447 arquivos, GLSL ES 3.00, **sem nenhuma alteração**) e `LICENSE` |
| sha256 da concatenação de `glsl3/*` em ordem alfabética | `18de5a2cad87540a7547ae83a6db7ed89bdf76511313e5b095f79446941a21c8` |
| gerado aqui | `gl-transitions/indice.json`: nome, autor, licença, tipos e padrões dos parâmetros, texturas extras, tags e descrição, tirados de `gl-transitions.json` do mesmo pacote (sem o código GLSL) |

O pacote saiu no mesmo dia da cópia. Aqui só entra texto GLSL (nenhum código JavaScript do pacote roda no motor), lido
inteiro antes de entrar; mesmo assim, atualizar só por este procedimento e conferir a integridade.

`creat/PessoaRevela.glsl` é da casa (Prisma, Creat Nuvem), derivado do `LumaWipe` de gre (MIT), com o mesmo contrato.

## Licenças

- **445 shaders: MIT** (a licença do pacote, abaixo). Quando o cabeçalho do arquivo não diz outra licença, vale esta.
- **2 shaders: BSD, com aviso.** O texto da licença está no cabeçalho de cada arquivo e foi mantido intacto, como as duas
  licenças exigem. Quem redistribuir o motor em binário precisa reproduzir esses avisos na documentação:
  - `InvertedPageCurl.glsl`: BSD 3-Clause, Copyright (c) 2010 Hewlett-Packard Development Company, L.P. A cláusula 3
    proíbe usar o nome da Hewlett-Packard para endossar ou promover o produto: nunca citar "HP" em peça de venda.
  - `StereoViewer.glsl`: BSD 2-Clause, Copyright (c) 2016, Theodore K Schundler.
- Nenhum dos 6 apelidos da casa usa os 2 BSD. Uso em vídeo de cliente: permitido pelas três licenças (o vídeo é saída do
  programa; não carrega a licença). O motor roda só no servidor da casa; nada disso vai ao cliente.

Texto integral da licença MIT do pacote (cópia em `gl-transitions/LICENSE`):

```
MIT License

Copyright (c) 2017-present gl-transitions contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

Note: Individual transitions in the transitions/ directory may have their own
license specified in their file header comments. When no license is specified,
the transition is covered by this MIT license.
```

## Os 6 da casa (Reels de bastidor)

| apelido | shader | dur padrão | o que faz |
|---|---|---|---|
| `chicote` | WhipPan | 0,30 s | chicote por deslocamento: as duas imagens correm juntas com rastro; `dir` ±1 |
| `zoom_blur` | CrossZoom | 0,40 s | dissolve dentro de um zoom com borrão radial |
| `luma` | LumaWipe | 0,45 s | o plano novo "escorre" pelas manchas de luz dele, de cima para baixo |
| `pixelize` | Pixelize | 0,40 s | mosaico quadrado (20 x 36 blocos no 9:16), troca e volta nítido |
| `glitch` | StripDatamoshGlitch | 0,35 s | datamosh: faixas rasgadas, cor separada, linhas e ruído |
| `pessoa` | creat/PessoaRevela | 0,55 s | a pessoa do plano novo entra recortada (máscara RVM) e o resto chega do contorno dela para fora, com aro vermelho Aba 71 |

Qualquer outro dos 447 entra pelo nome (`{"tipo":"gl","nome":"CrossWarp"}`), no motor GL.

## Conferência e medição (01/12/2026, esta máquina: 4 vCPU, sem GPU)

**Porte numpy contra o GLSL original.** Os 6 foram renderizados no WebGL2 do Chromium (ANGLE + SwiftShader, CPU) com o
mesmo invólucro do `gl.py` e os mesmos quadros (1080x1920, quadros reais do bastidor) em p = 0,25 / 0,5 / 0,75, e
comparados com o porte numpy. Critério do próprio gl-transitions: "match" se no máximo 1% dos pixels difere mais de 16/255.

| apelido | pixels > 16/255 (pior dos 3) | diferença média | veredito |
|---|---|---|---|
| chicote | 0,30% | 2,0 / 255 | match (rastro em caixa contínua em vez de 24 amostras com jitter) |
| zoom_blur | 0,01% | 2,5 / 255 | match |
| luma | 0,00% | 0,0 | idêntico |
| pixelize | 0,00% | 0,2 / 255 | match |
| pessoa | 0,01% | 0,05 / 255 | match |
| glitch | ~45% | 19 / 255 | mesma figura, outro sorteio: o hash `fract(sin(x)·43758)` dá números diferentes em CPU e GPU (o gl-transitions marca esse shader com `hashNoise`); o porte roda em meia resolução |

Os 448 shaders (447 + o da casa) compilaram no invólucro do `gl.py` com o cabeçalho GLSL ES 3.00 (0 falhas).

**Custo por quadro a 1080x1920 (ms, média de 5 a 6 quadros no meio da transição):**

| apelido | porte numpy (OpenCV, 4 threads) | GLSL no SwiftShader (CPU, com leitura do quadro) |
|---|---|---|
| chicote | 21 | 564 a 691 |
| zoom_blur | 46 | 1.353 a 2.049 |
| luma | 16 a 21 | 96 a 107 |
| pixelize | 11 | 71 a 130 |
| glitch | 150 (meia resolução; 714 em resolução cheia) | 352 a 438 |
| pessoa | 40 (+ 180 ms uma vez por transição: 4 passadas do RVM no quadro parado e o mapa de distância) | 73 a 115 |

Conclusão: na CPU, o porte é o caminho rápido (os shaders de borrão leem 24 a 82 texturas por pixel). Por isso o modo
`auto` usa o porte quando ele existe e o GL só para os outros 441 shaders. Numa máquina com GPU, `EDITOR_GL=gl`.
Na composição de verdade (7 planos, 6 transições, 210 quadros) o filme levou 16,6 s contra 8,5 s sem as transições:
+8,1 s para ~73 quadros de transição (~110 ms por quadro de transição, com a leitura do quadro vizinho e a máscara).

O caminho GL (moderngl + EGL/llvmpipe) não rodou aqui: `moderngl` não está instalado (só as bibliotecas EGL/Mesa do
sistema). O invólucro dele é o mesmo que compilou e renderizou no WebGL2 acima.

## Como atualizar

1. `npm view gl-transitions version time --json` e a proveniência (`/-/npm/v1/attestations/gl-transitions@<versão>`) para
   achar o commit.
2. Baixar o tarball numa pasta vazia do scratchpad, conferir o `integrity`, ler o `LICENSE` e as licenças por arquivo
   (`gl-transitions.json`, campo `license`).
3. Copiar `glsl3/*.glsl` e `LICENSE` sem editar, regerar `indice.json`, atualizar esta página (versão, commit, hashes,
   contagem de licenças) e rodar `python -m pytest tests -q -k "fx or transicao or gl"`.
