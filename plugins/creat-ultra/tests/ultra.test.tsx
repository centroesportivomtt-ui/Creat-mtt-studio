import { expect, test } from 'claude-code/testing'

const BARRA = { plugin: 'creat-ultra', component: 'AbovePrompt', props: { hasSurvey: false } } as const

test('a barra começa desligada e o botão liga o ULTRA', async ($, on) => {
  on('ui.toast', () => ({ value: undefined }))
  const ui = await $.ui.mount({ ...BARRA, surface: 'desktop' } as never)
  expect((await ui.find({ type: 'Text', text: /ULTRA creat\.MTT/ }))?.text).toContain('ULTRA')
  const botao = await ui.find({ type: 'Button', key: 'ultra' })
  expect(botao?.props.label).toBe('Ativar ULTRA')
  await ui.press({ key: 'ultra' })
  expect((await ui.find({ type: 'Button', key: 'ultra' }))?.props.label).toBe('Desligar')
  await ui.unmount()
})

test('ligado, a ordem ULTRA entra no fim do system prompt; desligado, não', async ($, on) => {
  on('ui.toast', () => ({ value: undefined }))
  on('prompt.compose', () => ({ sections: [{ id: 'base', text: 'x', scope: 'session' }] }))
  on('command.run', () => ({ text: '' }))
  let r = await $.prompt.compose({ model: 'm', promptModel: 'm', surfaces: ['desktop'], tools: [], outputStyle: null, traits: [] } as never)
  expect(r.sections.map((s) => s.id)).toEqual(['base'])
  await $.command.run({ command: 'ultra', args: 'on' } as never)
  r = await $.prompt.compose({ model: 'm', promptModel: 'm', surfaces: ['desktop'], tools: [], outputStyle: null, traits: [] } as never)
  expect(r.sections.map((s) => s.id)).toEqual(['base', 'creat-ultra'])
  expect(r.sections[1]?.text).toContain('creat-ultra:ultra-edicao')
  await $.command.run({ command: 'ultra', args: 'off' } as never)
  r = await $.prompt.compose({ model: 'm', promptModel: 'm', surfaces: ['desktop'], tools: [], outputStyle: null, traits: [] } as never)
  expect(r.sections.map((s) => s.id)).toEqual(['base'])
})
