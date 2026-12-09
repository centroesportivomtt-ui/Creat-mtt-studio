// Barra ULTRA da creat.MTT. Um toque (ou /ultra) liga o "ultra poder": enquanto ligado, todo pedido de vídeo ou edição
// nesta conversa passa pela skill creat-ultra:ultra-edicao (direção ultra criativa, caça de ferramentas com custo-benefício,
// memória e regras do dono, mutirão de agentes, perguntas na hora certa). Desligado, a conversa segue normal.
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

const ligado = atom({ plugin: 'creat-ultra', key: 'ligado' } as const, false)
const desde = atom({ plugin: 'creat-ultra', key: 'desde' } as const, null)

const ORDEM_ULTRA = [
  'ULTRA creat.MTT LIGADO (barra do dono).',
  'Para TODO pedido de vídeo, edição, corte, legenda, cor, som, roteiro, anúncio ou peça visual nesta conversa, por texto ou por áudio:',
  '1. Antes de qualquer outra ação, invoque a skill `creat-ultra:ultra-edicao` pelo Skill tool e siga o que ela manda, do começo ao fim.',
  '2. O pedido do dono é o piso, não o teto: interprete além do literal e entregue a versão mais ousada e verdadeira.',
  '3. Nunca entregue "limitação": resolva, ou traga a decisão pronta com a recomendação.',
  'Fora de pedidos criativos (dúvida rápida, status), responda normal e curto.',
].join('\n')

async function alternar($: EngineInterface, para?: boolean): Promise<boolean> {
  const atual = await read($, ligado)
  const novo = para ?? !atual
  await update($, ligado, () => novo)
  await update($, desde, () => (novo ? Date.now() : null))
  $.ui.toast(novo ? 'ULTRA creat.MTT ligado: edição completa em todo pedido' : 'ULTRA desligado')
  return novo
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'ultra', description: 'Liga ou desliga o ULTRA creat.MTT (edição completa com o mutirão de agentes)' })
    return next(e)
  })

  on('command.run', { command: 'ultra' }, async ($, e) => {
    const arg = (e.args || '').trim().toLowerCase()
    const para = arg === 'on' || arg === 'liga' || arg === 'ligar' ? true : arg === 'off' || arg === 'desliga' || arg === 'desligar' ? false : undefined
    const novo = await alternar($, para)
    return { text: novo ? '⚡ ULTRA creat.MTT ligado. Mande o pedido (texto ou áudio): a skill de edição completa assume.' : 'ULTRA desligado.' }
  })

  // enquanto ligado, a ordem entra no fim do system prompt (seção da sessão, nunca a compartilhada)
  on('prompt.compose', async ($, e, next) => {
    const r = await next(e)
    if (!(await read($, ligado))) return r
    return { ...r, sections: [...r.sections, { id: 'creat-ultra', text: ORDEM_ULTRA, scope: 'session' as const }] }
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)
    const on_ = await read($, ligado)
    const { Box, Button, Text } = $.ui.resolve(e)
    return (
      <Box>
        <Text bold color={on_ ? 'yellow' : undefined}>{on_ ? '⚡ ULTRA ligado ' : '⚡ ULTRA creat.MTT '}</Text>
        <Text dimColor>{on_ ? 'edição completa em todo pedido ' : 'desligado '}</Text>
        <Button key="ultra" label={on_ ? 'Desligar' : 'Ativar ULTRA'} onPress={() => void alternar($)} />
      </Box>
    )
  })
}
