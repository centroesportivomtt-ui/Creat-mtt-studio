export const meta = {
  name: 'ultra-planejar',
  description: 'ULTRA creat.MTT: interpreta o pedido além do literal, lê cada clipe, caça ferramentas com custo-benefício e dirige a peça',
  whenToUse: 'Chamado pela skill creat-ultra:ultra-edicao no começo de toda edição com a barra ULTRA ligada',
  phases: [
    { title: 'Interpretar', detail: '3 leituras do pedido, um juiz e a escuta do que o pedido implica' },
    { title: 'Ler material', detail: 'cada clipe: cena, emoção, AUGE, gancho e defeitos' },
    { title: 'Ferramentas', detail: 'uma caçada por função, com preço conferido e checagem adversarial' },
    { title: 'Dirigir', detail: '3 diretores, 3 juízes e a síntese' },
    { title: 'Perguntas', detail: 'só o que é decisão do dono' },
  ],
}

const A = args || {}
const PEDIDO = String(A.pedido || '')
const CTX = JSON.stringify(A.contexto || {})
const REGRAS = String(A.regras || 'Regras da creat.MTT: pulo do gato, retenção sempre, verdade no conteúdo, melhor ferramenta com custo-benefício.')
const NECESSIDADES = JSON.stringify(A.necessidades || {})
const MATERIAL = (A.material || []).slice(0, 24)
if ((A.material || []).length > 24) log(`Material com ${(A.material || []).length} clipes: leio os 24 primeiros em detalhe e resumo o resto pelo inventário.`)

const BASE = `Você trabalha no mutirão ULTRA da creat.MTT (estúdio de vídeo). O pedido do dono é o piso, não o teto: interprete além do literal.\nREGRAS DA CASA:\n${REGRAS}\nPEDIDO DO DONO: «${PEDIDO}»\nCONTEXTO: ${CTX}\nResponda em português do Brasil.`

const INTERP = { type: 'object', properties: {
  leitura: { type: 'string' }, intencao: { type: 'string' }, versao_ousada: { type: 'string' }, riscos: { type: 'array', items: { type: 'string' } },
}, required: ['leitura', 'intencao', 'versao_ousada'] }
const JUIZ_I = { type: 'object', properties: { escolhida: { type: 'integer' }, sintese: { type: 'string' }, porque: { type: 'string' } }, required: ['escolhida', 'sintese'] }
const CLIPE = { type: 'object', properties: {
  id: { type: 'string' }, resumo: { type: 'string' }, emocao: { type: 'string' }, energia: { type: 'integer' },
  auge: { type: 'array', items: { type: 'object', properties: { s0: { type: 'number' }, s1: { type: 'number' }, porque: { type: 'string' } }, required: ['s0', 's1'] } },
  falas_fortes: { type: 'array', items: { type: 'object', properties: { s0: { type: 'number' }, s1: { type: 'number' }, texto: { type: 'string' } }, required: ['s0', 's1', 'texto'] } },
  gancho_possivel: { type: 'string' }, defeitos: { type: 'array', items: { type: 'string' } }, bastidor_descartar: { type: 'array', items: { type: 'string' } },
}, required: ['id', 'resumo', 'emocao', 'energia'] }
const FERR = { type: 'object', properties: {
  funcao: { type: 'string' }, escolha: { type: 'string' }, alternativa: { type: 'string' }, custo_estimado_usd: { type: 'number' },
  desconto: { type: 'string' }, gratis_possivel: { type: 'boolean' }, fonte: { type: 'string' }, porque: { type: 'string' }, precisa_autorizacao: { type: 'boolean' },
}, required: ['funcao', 'escolha', 'custo_estimado_usd', 'porque'] }
const VEREDITO = { type: 'object', properties: { refutada: { type: 'boolean' }, melhor: { type: 'string' }, motivo: { type: 'string' } }, required: ['refutada', 'motivo'] }
const DIRECAO = { type: 'object', properties: {
  conceito: { type: 'string' }, pulo_do_gato: { type: 'string' }, gancho: { type: 'string' }, duracao_s: { type: 'number' },
  roteiro: { type: 'array', items: { type: 'object', properties: {
    t: { type: 'string' }, clipe: { type: 'string' }, s0: { type: 'number' }, s1: { type: 'number' }, o_que: { type: 'string' },
    legenda: { type: 'string' }, zoom: { type: 'string' }, transicao: { type: 'string' }, som: { type: 'string' }, cor: { type: 'string' },
  }, required: ['clipe', 's0', 's1', 'o_que'] } },
  musica: { type: 'string' }, cor: { type: 'string' }, tipografia: { type: 'string' }, final_cta: { type: 'string' },
}, required: ['conceito', 'pulo_do_gato', 'gancho', 'roteiro'] }
const NOTA = { type: 'object', properties: { nota: { type: 'number' }, forte: { type: 'string' }, fraco: { type: 'string' } }, required: ['nota'] }
const PERG = { type: 'object', properties: { perguntas: { type: 'array', items: { type: 'object', properties: {
  pergunta: { type: 'string' }, recomendada: { type: 'string' }, opcoes: { type: 'array', items: { type: 'string' } },
}, required: ['pergunta', 'recomendada'] } } }, required: ['perguntas'] }

// ---------- 1. interpretar: 3 leituras independentes e um juiz ----------
phase('Interpretar')
const LENTES = [
  'Leia o pedido ao pé da letra e diga o que ele exige no mínimo.',
  'Leia a intenção por trás: o que o dono quer causar em quem assiste e por que essa peça existe para trazer gente para a creat.MTT.',
  'Leia no modo TDAH master: a versão mais ousada e memorável que ainda é verdadeira, a que faz perguntar "como fizeram isso?".',
]
const leituras = (await parallel(LENTES.map((l, i) => () => agent(`${BASE}\n\n${l}`, { label: `leitura ${i + 1}`, phase: 'Interpretar', schema: INTERP })))).filter(Boolean)
const juizI = leituras.length ? await agent(`${BASE}\n\nTrês leituras do pedido:\n${JSON.stringify(leituras)}\n\nEscolha a melhor (índice 0..2) e escreva a síntese que junta o mínimo exigido, a intenção e a ousadia possível.`, { label: 'juiz da interpretação', phase: 'Interpretar', schema: JUIZ_I }) : null
const INTERPRETACAO = juizI ? juizI.sintese : PEDIDO

// escuta além do pedido (áudio é pensamento em voz alta): o que falta buscar ou pedir, e os diferenciais a sugerir
const FALTA = { type: 'object', properties: { itens: { type: 'array', items: { type: 'object', properties: {
  o_que: { type: 'string' }, por_que: { type: 'string' }, onde_buscar: { type: 'string' }, pedir_ao_dono: { type: 'boolean' },
}, required: ['o_que', 'por_que'] } } }, required: ['itens'] }
const DIFER = { type: 'object', properties: {
  transicoes: { type: 'array', items: { type: 'string' } }, tipografia: { type: 'string' }, efeitos_sonoros: { type: 'array', items: { type: 'string' } },
  motion: { type: 'array', items: { type: 'string' } }, elementos: { type: 'array', items: { type: 'string' } }, musica: { type: 'string' }, cor: { type: 'string' },
}, required: ['transicoes', 'tipografia', 'efeitos_sonoros', 'motion', 'elementos'] }
const [FALTANDO, DIFERENCIAIS] = await parallel([
  () => agent(`${BASE}\nINTERPRETAÇÃO: ${INTERPRETACAO}\nFICHA DA ESCUTA: ${NECESSIDADES}\n\nO pedido veio provavelmente por áudio, solto. Liste TUDO que ele implica e que precisa existir para a peça sair no máximo nível: logo em vetor da empresa citada, documento/foto/encarte que prova produto ou preço, nome escrito certo de pessoa, arquivo citado ("aquele vídeo"), dado do cliente. Para cada item: onde buscar (Dropbox, site oficial, kit da marca) e se só o dono pode mandar.`, { label: 'o que falta', phase: 'Interpretar', schema: FALTA }),
  () => agent(`${BASE}\nINTERPRETAÇÃO: ${INTERPRETACAO}\n\nProponha os diferenciais desta peça, já escolhidos e com o porquê: transições que combinam com a vibe, tipografia (família, peso, animação), efeitos sonoros e onde entram, motion graphics, elementos diferenciais (contador, mapa, recorte de pessoa na frente do texto, cartão de dado, grafismo da marca), música e cor. Nada genérico: o que faz perguntar "como fizeram isso?".`, { label: 'diferenciais', phase: 'Interpretar', schema: DIFER }),
])

// ---------- 2. ler material: cada clipe por um leitor e um olho de emoção (pipeline, sem barreira) ----------
phase('Ler material')
const clipes = await pipeline(MATERIAL,
  (c) => agent(`${BASE}\nINTERPRETAÇÃO: ${INTERPRETACAO}\n\nLeia o clipe ${c.id} (${c.caminho}, ${c.duracao_s || '?'} s). Abra o inventário/transcrição em JSON desse clipe se houver ao lado do arquivo, olhe quadros (ffmpeg, um a cada 2 s, e os do AUGE em tamanho cheio). Diga o que acontece, as falas fortes com tempo, defeitos técnicos (tremido, ruído, luz, foco) e o que é bastidor a descartar (câmera balançando, teto, instruções do dono).`, { label: `ler ${c.id}`, phase: 'Ler material', schema: CLIPE }),
  (r, c) => agent(`${BASE}\n\nLeitura do clipe ${c.id}: ${JSON.stringify(r)}\nAgora leia a EMOÇÃO: estado, energia de 1 a 10, o AUGE exato (s0, s1) e o gancho que esse clipe pode dar. Corrija a leitura se ela errou algo; devolva o objeto completo.`, { label: `emoção ${c.id}`, phase: 'Ler material', schema: CLIPE }),
)
const LEITURA = clipes.filter(Boolean)
log(`${LEITURA.length} clipe(s) lido(s)`)

// ---------- 3. ferramentas: uma caçada por função, cada escolha atacada por um cético ----------
phase('Ferramentas')
const FUNCOES = [
  'limpeza de voz natural (sem artefato, sem bombeamento) e realce de fala',
  'transcrição palavra por palavra em pt-BR e legenda animada com tipografia expressiva',
  'correção de cor por cena, pele e LUT cinematográfica',
  'música com licença e ducking; sound design variado (efeitos por transição)',
  'estabilização de plano tremido e reframe 9:16 que segue o rosto',
  'upscale, limpeza de imagem escura e geração por IA quando faltar plano (fal.ai, Higgsfield)',
  'motion graphics, logo animada a partir de vetor e letreiros',
  'cérebro e visão para direção (modelo mais forte com melhor custo)',
]
const ferramentas = await pipeline(FUNCOES,
  (f) => agent(`${BASE}\nINTERPRETAÇÃO: ${INTERPRETACAO}\n\nFunção: ${f}.\nAche a ferramenta que faz MELHOR essa função hoje para esta peça, com custo-benefício: confira o estudo da casa (docs/stack-ferramentas-2026.md e docs/creditos-e-descontos.md, se existirem), pesquise na web (preço por segundo, por imagem ou por minuto, desconto e crédito grátis em vigor; fonte com link). Prefira o que roda grátis ou local com a mesma qualidade. Diga se precisa de autorização do dono (fal.ai e Higgsfield já têm). Não cadastre nem gaste nada.`, { label: `caçar: ${f.slice(0, 28)}`, phase: 'Ferramentas', schema: FERR }),
  (r, f) => r && agent(`${BASE}\n\nFunção: ${f}. Escolha proposta: ${JSON.stringify(r)}\nTente REFUTAR: existe opção melhor em qualidade ou igual com custo menor, o preço está desatualizado, a licença impede uso comercial? Na dúvida, refutada=false só se a escolha se sustenta com fonte.`, { label: `cético: ${f.slice(0, 28)}`, phase: 'Ferramentas', schema: VEREDITO }).then((v) => ({ ...r, cetico: v })),
)
const FERRAMENTAS = ferramentas.filter(Boolean)

// ---------- 4. dirigir: 3 diretores com ângulos diferentes, 3 juízes, síntese ----------
phase('Dirigir')
const MATERIA = `INTERPRETAÇÃO: ${INTERPRETACAO}\nDIFERENCIAIS PROPOSTOS: ${JSON.stringify(DIFERENCIAIS)}\nO QUE FALTA: ${JSON.stringify(FALTANDO)}\nLEITURA DOS CLIPES: ${JSON.stringify(LEITURA)}\nFERRAMENTAS: ${JSON.stringify(FERRAMENTAS.map((x) => ({ funcao: x.funcao, escolha: x.cetico && x.cetico.refutada && x.cetico.melhor ? x.cetico.melhor : x.escolha })))}`
const ANGULOS = [
  'Diretor de retenção: o gancho nos 2 primeiros segundos, nada de ar morto, cada trecho puxa o seguinte, final com convite claro.',
  'Diretor de cinema: o pulo do gato visual (transição, tipografia, cor, zoom no AUGE) que faz perguntar "como fizeram isso?".',
  'Diretor de verdade e emoção: a história pelo conflito e pela fala mais forte do dono, emoção real, nada inventado.',
]
const direcoes = (await parallel(ANGULOS.map((a, i) => () => agent(`${BASE}\n${MATERIA}\n\n${a}\nEscreva a direção completa: roteiro de corte segundo a segundo com clipe e tempos de origem, legenda, zoom, transição, som e cor de cada trecho.`, { label: `diretor ${i + 1}`, phase: 'Dirigir', schema: DIRECAO })))).filter(Boolean)
const JUIZES = ['retenção (quem assiste fica até o fim?)', 'pulo do gato e acabamento premium', 'verdade, marca creat.MTT e convite final']
const notas = await parallel(direcoes.map((d, i) => () => parallel(JUIZES.map((j) => () => agent(`${BASE}\n\nDireção ${i + 1}: ${JSON.stringify(d)}\nJulgue só por ${j}. Nota de 0 a 10, o ponto mais forte e o mais fraco.`, { label: `juiz ${i + 1}: ${j.slice(0, 18)}`, phase: 'Dirigir', schema: NOTA, effort: 'high' }))).then((ns) => ({ i, d, ns: ns.filter(Boolean), media: ns.filter(Boolean).reduce((s, n) => s + n.nota, 0) / Math.max(1, ns.filter(Boolean).length) }))))
const ranking = notas.filter(Boolean).sort((a, b) => b.media - a.media)
const sintese = ranking.length ? await agent(`${BASE}\n${MATERIA}\n\nDireções julgadas (da melhor para a pior): ${JSON.stringify(ranking.map((r) => ({ media: r.media, notas: r.ns, direcao: r.d })))}\nFaça a direção FINAL: parta da vencedora e enxerte as melhores ideias das outras e as correções que os juízes pediram.`, { label: 'síntese da direção', phase: 'Dirigir', schema: DIRECAO, effort: 'high' }) : null
// 09/12 (prova com os 3 clipes do Kal): juízes ou síntese caíram por limite de modelo e a direção voltava vazia.
// Sem síntese, fica a direção mais bem julgada; sem nenhum juiz, a primeira que veio. Nunca devolve direção vazia.
const vencedora = sintese || (ranking[0] && ranking[0].d) || direcoes[0] || null
if (!sintese && vencedora) log('A síntese não voltou: segue a direção ' + (ranking[0] ? 'mais bem julgada' : 'sem julgamento') + '.')

// ---------- 5. perguntas: só o que é decisão do dono ----------
phase('Perguntas')
const perguntas = await agent(`${BASE}\nDIREÇÃO FINAL: ${JSON.stringify(vencedora)}\nFERRAMENTAS: ${JSON.stringify(FERRAMENTAS)}\n\nO QUE FALTA: ${JSON.stringify(FALTANDO)}\n\nListe no máximo 4 perguntas que SÓ o dono pode responder (arquivo que só ele tem, como a logo em vetor ou o documento do cliente; gasto pago fora de fal.ai/Higgsfield, escolha de gosto com duas boas saídas, fato que não está no material). Cada uma com a resposta recomendada. O que dá para decidir sozinho NÃO entra.`, { label: 'perguntas ao dono', phase: 'Perguntas', schema: PERG })

return {
  interpretacao: { sintese: INTERPRETACAO, leituras, juiz: juizI },
  faltando: (FALTANDO && FALTANDO.itens) || [],
  diferenciais: DIFERENCIAIS,
  clipes: LEITURA,
  ferramentas: FERRAMENTAS,
  direcao: vencedora,
  ranking: ranking.map((r) => ({ diretor: r.i + 1, media: r.media })),
  direcoes_sem_sintese: sintese ? undefined : direcoes,
  perguntas: (perguntas && perguntas.perguntas) || [],
}
