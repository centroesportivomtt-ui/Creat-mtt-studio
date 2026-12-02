# Ouvido GPU (transcrição na GPU)

Serviço do Cloud Run com 1 NVIDIA L4 no projeto `editor-creat`, região `us-east4`, escala a zero (só cobra enquanto ouve).
Publicar (Cloud Shell, já logado na conta do dono):

    git clone -b claude/skill-video-pro --depth 1 https://github.com/centroesportivomtt-ui/Creat-mtt-studio ~/cms
    cd ~/cms/projetos/editor-creat/services/ouvido-gpu && bash publicar.sh

O token fica no Secret Manager (`ouvido-token`), nunca no repositório. No Railway: `EDITOR_TRANSCRICAO=gpu`,
`OUVIDO_GPU_URL=<url do serviço>` e `OUVIDO_GPU_TOKEN=<valor do segredo>` (o dono cola o valor). Se o serviço falhar,
o editor volta sozinho para o faster-whisper local.
