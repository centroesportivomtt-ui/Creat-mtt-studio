export type Momento = number | null

declare module 'claude-code' {
  interface PluginState {
    'creat-ultra': { ligado: boolean; desde: Momento }
  }
}
