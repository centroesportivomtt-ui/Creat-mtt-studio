# Origem da skill `producao-de-video-pro` (02/12/2026)

Pedido do dono (02/12): buscar no GitHub as skills de edição superiores, novas e em alta, e trazer para o editor.

Lidas inteiras em clone de leitura (`--depth 1`), sem rodar nada de dentro delas. Só texto adaptado entrou; nenhum script.

| fonte | commit lido | licença | estrelas (02/12) | o que entrou |
|---|---|---|---|---|
| browser-use/video-use, `SKILL.md` | 43cfc56 | MIT, Copyright (c) 2026 Browser Use | ~31,4 mil | 12 regras duras, ofício do corte, som, autoavaliação com crítico e teto de 3 passadas, fontes que falham caladas |
| heygen-com/hyperframes, `.claude/skills/motion-doctrine/SKILL.md` | de1cff1 | Apache-2.0 (HeyGen) | ~79 mil | lei do vetor, a corrente, portador, movimento causal, sem balanço parado, silêncio antes do auge, tempos e eases |
| remotion-dev/skills | 10b5cd0 | licença própria da Remotion | ~6,4 mil | só a indicação de quando usar (sem texto copiado) |

Texto da Apache-2.0: https://www.apache.org/licenses/LICENSE-2.0 (adaptação e tradução; mudanças: tradução, corte das partes de
cursor/ledger/scripts próprios do HyperFrames, ligação com o editor da casa).

Ficou de fora, com motivo:
- Instalar o video-use inteiro: ele exige a chave do ElevenLabs num `.env` e roda Whisper/Scribe próprio; o editor já tem pipeline,
  cache e QA. Levar só as regras.
- Scripts `seam-gate.mjs`/`seam-stamp.mjs` do HyperFrames: funcionam só em composição HyperFrames; o kit da casa é outro.
- Conselho "não rode Whisper na CPU" do video-use: o editor roda faster-whisper local por custo; a correção de qualidade foi o
  ouvido fino em `large-v3` (variável `EDITOR_WHISPER_MODELO_FINO`, 02/12). Scribe (palavra a palavra, com "éé" e eventos de áudio)
  fica como opção paga, pelo crédito do ElevenLabs do dono.

Outras em alta vistas na mesma busca (para a próxima rodada): calesthio/OpenMontage (~77 mil), hypit-ai/hypit (~28 mil),
lemomo-ai/lemo-opuscar (~12,6 mil), zaddy99999/video-editing-skills, social-media-skills/video-editing-skill, agarg21/ffmpeg-skill
(42 ferramentas FFmpeg com MCP). Índice: zhuyansen/awesome-claude-video-skills.
