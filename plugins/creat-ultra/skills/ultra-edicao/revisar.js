export const meta = {
  name: 'ultra-revisar',
  description: 'ULTRA creat.MTT: painel de 9 olhos procura defeito no vídeo renderizado e cada defeito passa por refutação adversarial',
  whenToUse: 'Chamado pela skill creat-ultra:ultra-edicao depois de cada render, até aprovar (no máximo 3 rodadas)',
  phases: [
    { title: 'Painel', detail: '9 olhos independentes procuram defeito' },
    { title: 'Refutar', detail: '3 céticos por defeito; só sobrevive o que a maioria confirma' },
    { title: 'Veredito', detail: 'aprova ou devolve a lista de correções em ordem' },
  ],
}

const A = args || {}
const BASE = `Você revisa um vídeo da creat.MTT no mutirão ULTRA (rodada ${A.rodada || 1}).\nVÍDEO: ${A.video}\nQUADROS: ${A.quadros_dir || '(extraia você com ffmpeg: 1 por segundo e os do gancho em tamanho cheio)'}\nRELATÓRIO DE ÁUDIO: ${A.audio_relatorio || '(meça você: ebur128, true peak, silêncios)'}\nPEDIDO: «${A.pedido || ''}»\nDIREÇÃO: ${JSON.stringify(A.direcao || {})}\nPadrão: pulo do gato, retenção sempre, verdade no conteúdo. Abra os arquivos e olhe/ouça de verdade; nada de opinião sem prova (segundo exato, quadro, medida). Português do Brasil.`

const DEFEITOS = { type: 'object', properties: { defeitos: { type: 'array', items: { type: 'object', properties: {
  t: { type: 'number' }, olho: { type: 'string' }, o_que: { type: 'string' }, prova: { type: 'string' }, gravidade: { type: 'string', enum: ['bloqueia', 'importante', 'detalhe'] }, correcao: { type: 'string' },
}, required: ['t', 'o_que', 'prova', 'gravidade', 'correcao'] } } }, required: ['defeitos'] }
const VOTO = { type: 'object', properties: { refutado: { type: 'boolean' }, motivo: { type: 'string' } }, required: ['refutado', 'motivo'] }

const OLHOS = [
  'retenção: onde alguém rolaria a tela (ar morto, trecho sem novidade por mais de 3 s, final sem convite)',
  'gancho: os 2 primeiros segundos param o dedo? a primeira frase e a primeira imagem são as mais fortes?',
  'áudio: -14 LUFS, pico abaixo de -1 dBTP, voz natural sem artefato nem bombeamento, música com ducking, tom de sala constante, sem corte de ruído',
  'cor e pele: cor por cena consistente, pele natural, nada estourado nem lavado',
  'legenda e tipografia: legenda batendo com a fala, palavra certa (creat.MTT, Super Kal, nomes), zona segura do 9:16, leitura fácil',
  'marca e logo: logo animada a partir do vetor, nunca em caixa ou pílula, nítida a 100%; nome "creat.MTT" escrito certo',
  'verdade: nada afirmado que não aconteceu, nenhum número ou fato inventado, nenhum personagem deformado',
  'ritmo e transições: cortes no tempo da fala e da batida, transições pela vibe, zoom no AUGE, sem repetir o mesmo efeito seguido',
  'pulo do gato: existe um momento que faz perguntar "como fizeram isso?"? se não, qual seria o mais barato de colocar',
]

phase('Painel')
const achados = (await parallel(OLHOS.map((o, i) => () => agent(`${BASE}\n\nVocê é o olho de ${o}. Liste só defeitos desse olho, cada um com o segundo, a prova e a correção concreta.`, { label: `olho ${i + 1}: ${o.split(':')[0]}`, phase: 'Painel', schema: DEFEITOS })))).filter(Boolean).flatMap((r) => r.defeitos)
const vistos = new Set()
const unicos = achados.filter((d) => { const k = `${Math.round(d.t)}|${d.o_que.slice(0, 40).toLowerCase()}`; if (vistos.has(k)) return false; vistos.add(k); return true })
log(`${achados.length} defeito(s) levantado(s), ${unicos.length} único(s)`)

phase('Refutar')
const julgados = await parallel(unicos.map((d, i) => () => parallel([0, 1, 2].map((n) => () => agent(`${BASE}\n\nDefeito apontado no segundo ${d.t}: ${d.o_que}. Prova: ${d.prova}.\nTente REFUTAR: confira o quadro e o áudio nesse ponto. Refutado=true se não existe, se é gosto sem prova ou se corrigir pioraria a peça.`, { label: `cético ${n + 1} · defeito ${i + 1}`, phase: 'Refutar', schema: VOTO }))).then((vs) => ({ d, vale: vs.filter(Boolean).filter((v) => !v.refutado).length >= 2 }))))
const confirmados = julgados.filter(Boolean).filter((j) => j.vale).map((j) => j.d)

phase('Veredito')
const ordem = { bloqueia: 0, importante: 1, detalhe: 2 }
confirmados.sort((a, b) => ordem[a.gravidade] - ordem[b.gravidade] || a.t - b.t)
const aprovado = !confirmados.some((d) => d.gravidade !== 'detalhe')
log(aprovado ? 'Painel aprovou a peça.' : `${confirmados.length} correção(ões) confirmada(s).`)
return { aprovado, correcoes: confirmados, descartados: unicos.length - confirmados.length }
