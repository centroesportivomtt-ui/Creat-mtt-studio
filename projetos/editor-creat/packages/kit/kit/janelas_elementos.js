// JANELAS DOS ELEMENTOS NA TELA (22/12/2026, achado da revisão): quantos segundos cada um leva para pousar (`entra`) e para ir
// embora (`sai`). Um lugar só: os modelos animam e medem o «seguro» por estes números, e a conferência do motor
// (services/motor/motor/etapas/qa/zona_segura.py, por texto_caixas.janelas_elementos) lê este mesmo arquivo. Antes o kit
// perdoava a entrada e a conferência não: toda foto que entrava pela borda reprovava o filme.
// O miolo entre as chaves é JSON puro, porque o motor o lê como texto. Nada de comentário nem de vírgula sobrando lá dentro.
export const JANELAS = {
  "emoji": {"entra": 0.5, "sai": 0.18},
  "adesivo": {"entra": 0.5, "sai": 0.18},
  "icone_linha": {"entra": 0.5, "sai": 0.18},
  "foto_flutuante": {"entra": 0.7, "sai": 0.24},
  "lista_mao": {"entra": 0.4, "sai": 0.18},
  "seta": {"entra": 0.45, "sai": 0.18},
  "destaque": {"entra": 0, "sai": 0.18},
  "coracao": {"entra": 0, "sai": 0.18},
  "texto_balcao": {"entra": 0.7, "sai": 0.2},
  "mascara_coracao": {"entra": 0.42, "sai": 0.26}
};
