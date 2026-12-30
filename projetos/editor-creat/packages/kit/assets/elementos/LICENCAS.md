# Elementos na tela: origem e licença (instalados em 22/12/2026)

Os arquivos desta pasta são de terceiros e podem ser redistribuídos com este aviso. O índice em português (`indice.json`) é da casa.

| pasta | origem | versão | licença |
|---|---|---|---|
| `emojis/` (campo `fonte: "fluent"` no índice) | Fluent Emoji, estilo Color, da Microsoft (https://github.com/microsoft/fluentui-emoji), pelo pacote npm `@iconify-json/fluent-emoji` | 1.2.7 | MIT |
| `emojis/` (campo `fonte: "noto"`: carne, fogo, coracao) | Noto Emoji, da Google (https://github.com/googlefonts/noto-emoji), pelo pacote npm `@iconify-json/noto` | 1.2.10 | Apache 2.0 |
| `icones/` | Tabler Icons, contorno (https://github.com/tabler/tabler-icons), pacote npm `@tabler/icons` | 3.61.0 | MIT |

Modificações: os SVG passaram pelo SVGO (casas decimais, sem mudar o desenho); `familia`, `casal` e `pessoas` juntam figuras do próprio
Fluent Emoji num arquivo só (os originais desses três são silhuetas); `apontar_direita` foi espelhado; dos ícones ficou só o traço.
Logos em ícone (`brand-whatsapp`, `brand-instagram`, `brand-tiktok`, `brand-youtube`, `brand-facebook`) são marcas dos donos delas: use só para dizer "chama no WhatsApp", "segue lá" e afins.
A seta, o círculo, o sublinhado e o risco são desenhados por código da casa (`kit/elementos_comum.js`), sem o código do rough.js.

O texto da Apache 2.0 está em `assets/fonts/LICENSE-Apache-2.0.txt`.

## Fluent Emoji

MIT License

Copyright (c) Microsoft Corporation.

## Tabler Icons

MIT License

Copyright (c) 2020-2026 Paweł Kuna

## Texto da licença MIT (vale para os dois acima)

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
