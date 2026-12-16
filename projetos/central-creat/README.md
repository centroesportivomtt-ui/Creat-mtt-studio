# Central creat.MTT

Área da equipe: **Checklists Create** (por cliente, evento, visita, gravação e entrega) e a página **Produtos** com o retrato de tudo que a casa vende ou constrói e o que falta melhorar em cada um.

- Endereço: `central.creatmtt.com.br` (DNS a cargo do dono; enquanto isso, `central-creatmtt.vercel.app`).
- Hospedagem: projeto Vercel `central-creatmtt`. Front estático em `public/`, uma função em `api/d.js`.
- **Acesso:** cada pessoa entra com nome e código. O administrador (código em variável sensível do Vercel, `CENTRAL_ADMIN_CODIGO`) cadastra a equipe na aba Equipe e pode trocar o próprio código no app. Códigos ficam com hash (scrypt) no armazenamento. Sessão assinada (HMAC, `CENTRAL_SEGREDO`), 14 dias. Tentativas erradas: 8 em 10 minutos por origem, depois bloqueia.
- **Dados:** Vercel Blob **privado** (`central/estado.json`, `central/equipe.json`). Nada de cliente entra no repositório, que é público. O `api/_semente.js` só traz os 4 clientes fixos, modelos de checklist genéricos e o retrato dos produtos.
- **Agentes** (`public/agentes.js`): Nimbus monta a lista pelo modelo e pelos prazos, Crivo confere (e o servidor barra a conclusão com obrigatório pendente), Verbo escreve o resumo para o cliente. Rodam por regra, sem custo. Ligar IA de verdade exige chave só no servidor e o "pode" do dono.
- **A casa não envia mensagem a cliente:** o resumo abre o WhatsApp com o texto pronto e a equipe toca em enviar.
- Concorrência: as operações são aplicadas no servidor sobre o estado mais recente (marcar item, anotar, etc.). Duas pessoas gravando no mesmo milissegundo podem se sobrepor; para o tamanho da equipe é aceitável.

## Variáveis (Vercel, Sensitive)
`CENTRAL_SEGREDO`, `CENTRAL_ADMIN_CODIGO`, e `BLOB_READ_WRITE_TOKEN` (criada ao ligar o Blob ao projeto).

## Teste local
`CENTRAL_LOCAL=1 CENTRAL_SEGREDO=x CENTRAL_ADMIN_CODIGO=y` roda a função em memória, sem Blob.

## Publicação
`vercel.json` baixa `projetos/central-creat/public` do repositório no commit fixado (mesmo método da Proposta) e a função vai junto na implantação.
