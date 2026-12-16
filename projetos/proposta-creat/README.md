# Proposta creat.MTT

Link fixo que o Marcos manda a quem quer contratar a creat.MTT. O cliente abre no celular e passa por quatro momentos:

1. Abertura de cinema com a logo oficial animada a partir do vetor.
2. Quiz por toque em 12 passos, com a equipe (Nimbus, Faísca, Verbo, Paleta, Órbita, Eco) reagindo a cada resposta.
3. Montagem ao vivo da proposta.
4. Resultado: faixa de investimento, plano que cabe no orçamento, 3 ideias de Reels para o ramo, os planos da casa, o botão "Falar com o Marcos no WhatsApp" com o resumo já escrito e o fecho com a logo animada.

## Mesa da equipe (o cliente vê os agentes usando os dados dele)

Dentro do quiz, logo abaixo da fala do agente:
- **Tarefas ao vivo:** a cada resposta, 2 ou 3 agentes pegam o dado e trabalham com ele ("Paleta estudando o perfil @...", "Verbo lendo: ..."), cada um com um indicador girando que vira ✓.
- **Ficha da proposta:** cada resposta vira um cartão que entra carimbado. A partir da escolha dos Reels, a estimativa aparece e se atualiza a cada escolha.

O mapa de cada pergunta para cartão e tarefas está em `MESA`, em `public/app.js`.

## Onde está cada coisa

| arquivo | o quê |
|---|---|
| `public/precos.js` | **a tabela de preços**: o único lugar para o Marcos ajustar valores. Piso de R$ 1.500 garantido em código |
| `public/app.js` | perguntas, falas da equipe, envio ao banco, resultado e mensagem do WhatsApp |
| `public/logo.js` | animação da assinatura a partir de `marca/logo_creatMTT_studio_claro.svg`: creat sobe, ponto bate, MTT segue a caneta pelas guias, STUDIO fecha |
| `public/som.js` | microssons sintetizados (Web Audio), sem arquivo para baixar, com botão de silêncio |
| `public/vercel.json` | cabeçalhos de segurança (CSP e outros) |

## Banco e respostas

- App Base44 **Proposta creat.MTT** (`6b108bad9b6befd9f2fb0f35`), entidade `PedidoProposta`.
- RLS: qualquer visitante cria; só o admin (o Marcos) lê, edita e apaga. Conferido em 02/12: sem login, a leitura volta vazia.
- **Onde o Marcos vê:** Base44, app Proposta creat.MTT, Dashboard, Data, PedidoProposta. Cada linha tem as respostas, a faixa calculada, o resumo e o status (novo, em conversa, fechado, perdido).
- Se o envio falhar, a resposta fica guardada no aparelho do cliente e é reenviada na próxima visita. O botão do WhatsApp leva tudo de qualquer jeito.
- Dados de cliente **nunca** entram neste repositório (ele é público).
- Limite conhecido (teste de 02/12): o Base44 aceita registro anônimo maior que o `maxLength` do esquema, ou seja, não valida tamanho. Quem usa a página fica limitado pelos campos dela; um robô não. Se aparecer spam, o próximo passo é uma função intermediária com limite por IP e Turnstile (grátis). Trate cada registro como não confiável: não clique em link dentro de nome, origem ou resumo.
- Cada proposta tem um `ref` único. Se o envio falha, a resposta fica até 24 h no aparelho e é reenviada; o `ref` permite achar duplicata.

## Tabela de preços (estimativa; o Marcos confirma a proposta final)

| item | valor por mês |
|---|---|
| 4 Reels | R$ 1.500 (piso) |
| 8 Reels | R$ 2.400 |
| 12 Reels | R$ 3.300 |
| 16 ou mais | R$ 4.200 |
| Imersão creat (a equipe grava na empresa) | + R$ 900 |
| Misto (uma imersão por trimestre) | + R$ 450 |
| Vocês gravam, a creat edita | + R$ 0 |
| Gestão do perfil | + R$ 600 |
| Tráfego pago (gestão; verba à parte) | + R$ 700 |
| Fotos de produto | + R$ 400 |
| Logo animada e vinheta | + R$ 300 |

A faixa mostrada vai do total, arredondado e nunca abaixo de R$ 1.500, até esse valor mais 20%.

Planos de referência:

| plano | a partir de | o que inclui |
|---|---|---|
| Essencial | R$ 1.500 | 4 Reels |
| Crescimento | R$ 3.000 | 8 Reels e gestão do perfil |
| Gestão Completa + Imersão | R$ 5.500 | 12 Reels, imersão, gestão e tráfego |

Na pergunta dos Reels há "Não sei, me indiquem": a equipe indica 8 para quem quer vender ou chegar no revendedor (ou já é referência) e 4 para o resto.

Se o orçamento marcado é menor que a estimativa, aparece também o maior plano que cabe nele. O mínimo é o Essencial, a R$ 1.500.

## Publicação

- **No ar (02/12):** https://proposta-creatmtt.vercel.app (projeto Vercel `proposta-creatmtt`). Conferido no endereço público: arquivos iguais ao repositório, cabeçalhos de segurança ativos, fluxo completo no celular e gravação real no Base44 (o registro de teste foi apagado).
- **Como atualizar:** o deploy é feito por arquivos. O `vercel.json` do deploy tem um build que baixa `projetos/proposta-creat/public` do pacote do GitHub (codeload) num commit fixo. Isso contorna o limite da API do GitHub que travou o deploy por Git. Para publicar uma versão nova, gere um deploy igual com o SHA novo.
- **Endereço final proposto:** `proposta.creatmtt.com.br`. Passo do Marcos no Registro.br:
  1. registro.br, Domínios, creatmtt.com.br, Editar zona.
  2. Nova entrada: tipo **CNAME**, nome **proposta**, dados **cname.vercel-dns.com.**
  3. Salvar. A equipe adiciona o domínio no projeto do Vercel e confere o cadeado.
- Nada é publicado no endereço final nem enviado a cliente sem o "pode" do Marcos.

## Painel de objeções (02/12, hipótese simulada, 8 compradores)

Perfil: dono de fábrica de alimentos ou pequena indústria no interior do Nordeste. Os 8 disseram não, 7 deles por confiança. Na ordem:
1. Falta prova: nenhum caso de fábrica parecida com resultado em revendedor.
2. Não sabem se precisam de 4 ou 8 vídeos.
3. Medo de parar a produção para gravar.
4. Preço "a partir de" e mensalidade sem teste.

Gancho preferido, 8 de 8: "Revendedor compra prova de que o produto sai. Vídeo é essa prova."

O que mudou no app: o argumento do revendedor nos ramos de alimentos e indústria, a opção "Não sei, me indiquem", "sem parar a produção" na imersão e o aviso de que o Marcos mostra vídeos já entregues no WhatsApp.

Fica para o Marcos decidir, porque mexe na oferta: primeiro mês sem fidelidade ou um vídeo avulso de teste, e um caso real de fábrica com número.

## Aviso no WhatsApp do Marcos (cada proposta nova)

- `api/aviso.js` (função no Vercel) manda o resumo de cada proposta para o WhatsApp do Marcos pelo CallMeBot. É grátis e só envia para o número do próprio Marcos.
- Variáveis no projeto `proposta-creatmtt`:
  - `CALLMEBOT_PHONE` (+5575981151202): já configurada;
  - `CALLMEBOT_APIKEY`: o Marcos coloca, como "Sensitive". Nunca no repositório nem no chat.
- Ativação, uma vez só:
  1. salvar o contato +34 644 71 81 99;
  2. mandar a ele "I allow callmebot to send me messages";
  3. o bot responde com a apikey.
- Sem a chave, a função responde 503 e o app segue normal.
- Proteção:
  - só aceita resumo do app com `ref` no formato certo;
  - no máximo 3 avisos por minuto por IP;
  - o mesmo `ref` não repete.

### Caminho oficial (Meta WhatsApp Cloud API), já no código

- `api/aviso.js` tenta primeiro a Meta, se `WHATSAPP_TOKEN` e `WHATSAPP_PHONE_ID` existirem, e cai no CallMeBot como reserva.
- Fora de uma janela de 24 horas, a Meta só entrega modelo aprovado. Modelo da casa:
  - nome: `nova_proposta`, categoria Utility, idioma Português (BR);
  - corpo: "Nova proposta pelo app da creat.MTT: {{1}}. Abra o Base44 para ver tudo.";
  - aprovação: até 24 h;
  - custo: **cobrado por mensagem entregue**, pela tabela da Meta (o valor para o Brasil não foi lido em 03/12). Só liga com o "pode" do Marcos.
- Token: permanente, de usuário do sistema (Business Settings > System users), com `whatsapp_business_messaging` e `whatsapp_business_management`. Vai só no Vercel, como Sensitive.

### Aviso no celular que está valendo (03/12): ntfy

- O CallMeBot não respondeu às ativações do Marcos. O e-mail do Base44 exige o plano Builder.
- Ficou o **ntfy**: app gratuito, sem conta e sem chave. Cada proposta nova faz o celular apitar com "nome · empresa · ramo · cidade · faixa". O resto fica no Base44.
- O canal é secreto e está na variável `NTFY_TOPIC` do Vercel, criptografada. Não vai para o repositório. Quem souber o nome do canal lê os avisos; se vazar, troque a variável e publique de novo.
- Conferido em 03/12: aviso de teste enviado pelo endereço público e lido de volta no canal.
- Meta e CallMeBot continuam no código e ligam sozinhos se as variáveis deles forem salvas.

## Domínio proposta.creatmtt.com.br (03/12)

- Já adicionado e verificado no projeto Vercel `proposta-creatmtt`.
- Falta só o registro no DNS, que fica no Registro.br, na conta do Marcos:
  - tipo **CNAME**
  - nome **proposta**
  - valor **9bcb87611f7c9682.vercel-dns-017.com.** (recomendação nº 1 do Vercel; `cname.vercel-dns.com.` também funciona)
- Depois de salvo, o Vercel emite o cadeado sozinho, em minutos.

## Versão 03/12: 5 caminhos e comunicação que não assusta

- Logo depois do nome, o cliente escolhe o projeto:
  - **Conteúdo todo mês**: fluxo completo de Reels;
  - **Vídeo com IA**: tipo, duração e quantidade;
  - **Cobertura de evento**: tipo, duração e entregas extras;
  - **Site**: tipo e extras;
  - **Ainda não sei**: objetivo, visão, dor e momento.
- Cada caminho calcula a **faixa de referência do caso do cliente**. Não é tabela de planos da casa: a tabela de 3 planos saiu do resultado.
- Se o orçamento marcado for menor, aparece **"Uma versão que cabe"**: a proposta do próprio cliente, enxugada. Nunca abaixo de R$ 1.500.
- Projetos avulsos, valor único, em `precos.js` (`IA`, `EVENTO`, `SITE`), para o Marcos aprovar:

| projeto | valor |
|---|---|
| Vídeo com IA, até 15 s / 30 s / 60 s | R$ 1.500 / 2.200 / 3.500 por vídeo |
| Pacote de vídeos com IA | 3 vídeos com 12% de desconto, 5 com 20% |
| Mascote ou personagem da marca | + R$ 800, feito uma vez |
| Evento, até 4 h / dia inteiro / 2 dias ou mais | R$ 2.000 / 3.200 / 5.500, com aftermovie |
| Extras de evento | Reels no mesmo dia + R$ 700; fotos + R$ 600; stories ao vivo + R$ 500 |
| Site: landing / catálogo com WhatsApp / institucional / loja | R$ 2.500 / 3.000 / 3.500 / 6.000 |
| Extras de site | textos e fotos + R$ 800; WhatsApp e agendamento + R$ 400; vídeo de apresentação + R$ 1.200 |

- O resultado fala de "faixa de referência, ponto de partida da conversa" e mostra "Como seguimos, sem compromisso, em 3 passos".
- Instagram:
  - link da bio: `https://proposta-creatmtt.vercel.app/?c=instagram`, para a origem ficar marcada no Base44;
  - prévia de compartilhamento: `og.png`.
- Proteção anti-robô: campo-isca invisível e tempo mínimo de 15 s. O que cair nisso não é gravado nem avisado.

## Versão 03/12, tarde: preço por tipo de contrato

Regra do dono:
- **R$ 1.500 é o piso só da gestão mensal**: contrato com cronograma, Instagram, criação e edição.
- **Projeto avulso tem piso de R$ 300**, sem teto.

Novo caminho: **Vídeo avulso ou edição**. Para projeto avulso, as faixas de orçamento são outras: até 500, 500 a 1.500, 1.500 a 3.000, acima de 3.000.

Valores-base dos avulsos em `precos.js`:
- **Site:** alinhado ao preço que a casa já pratica (Porta Aberta, R$ 497).
- **Vídeo, IA e evento:** são **hipótese de partida** para o Marcos aprovar.

| avulso | valor-base |
|---|---|
| Reels editado com o material do cliente | R$ 300 |
| Reels com gravação da equipe | R$ 650 |
| Logo animada ou vinheta | R$ 350 |
| Anúncio em vídeo com versões | R$ 900 |
| Vídeo institucional de até 2 min | R$ 1.800 |
| Pacote de vídeos | 3 com 10% de desconto; 5 com 18% |
| Vídeo com IA de 15 s / 30 s / 60 s | R$ 600 / 900 / 1.500 por vídeo |
| Pacote de vídeos com IA | 3 com 12%; 5 com 20% |
| Mascote da marca | + R$ 500, feito uma vez |
| Evento de até 4 h / dia inteiro / 2 dias ou mais | R$ 1.200 / 2.000 / 3.500, com aftermovie |
| Extras de evento | Reels no mesmo dia + R$ 400; fotos + R$ 350; stories ao vivo + R$ 300 |
| Site rápido / landing / catálogo com WhatsApp / institucional / loja | R$ 497 / 900 / 1.200 / 1.800 / 3.500 |
| Extras de site | textos e fotos + R$ 400; WhatsApp e agendamento + R$ 200; vídeo + R$ 600 |

Domínio **https://proposta.creatmtt.com.br**: no ar com HTTPS desde 03/12. O CNAME foi criado pelo Marcos e o Vercel confirmou a configuração. O link da bio do Instagram é `https://proposta.creatmtt.com.br/?c=instagram`.

## Ajuste 03/12, noite: valores-base por entrega e o Balcão no quiz

- Avulsos são **valores-base**: o valor final acompanha o tamanho da entrega. O app diz isso no resultado.
- Mudanças nos valores:

| item | antes | agora |
|---|---|---|
| Vídeo institucional (roteiro, gravação, entrevistas e edição) | R$ 1.800 | **R$ 2.800** |
| Mascote da marca (criação, animação e kit de entrega com poses, expressões e arquivos) | + R$ 500 | **+ R$ 1.500**, mais a animação de cada vídeo; mínimo de R$ 2.100 |
| Evento de até 4 h / dia inteiro / 2 dias ou mais | R$ 1.200 / 2.000 / 3.500 | **R$ 1.000** / 1.800 / 3.200 |
| Reels no mesmo dia / fotos / stories ao vivo | + R$ 400 / 350 / 300 | + R$ 450 / 400 / 350 |
| Depoimentos e entrevistas do evento | não havia | **+ R$ 500** (nova entrega) |

- **Balcão (atendimento)** entrou na equipe do app:
  - fala no orçamento, para acolher sem pressionar;
  - fala no fim do quiz;
  - escreve o recado no resultado: acolhe a dor do cliente, tira o medo do valor (com a versão menor como começo) e aponta o botão do WhatsApp.
