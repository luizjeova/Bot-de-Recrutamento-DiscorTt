# Bot de Recrutamento Discord

Bot em Python com `discord.py` para receber candidaturas, encaminhá-las à staff e registrar decisões de aprovação ou reprovação.

## Run & Operate

- `python -m discord_recruitment` — iniciar o bot do Discord
- `DISCORD_TOKEN` — Secret obrigatório com o token do bot
- `GUILD_ID` — opcional; sincroniza comandos rapidamente em um servidor durante a configuração
- `/painel` — publicar o recrutamento no canal público configurado
- `/config painel` — abrir o painel privado de configuração; exige Gerenciar Servidor
- `/configurar_inscricoes`, `/configurar_staff`, `/configurar_logs` — separar os canais do fluxo
- `/buscar_candidato`, `/estatisticas`, `/historico` — consultar dados da staff
- `python -m compileall discord_recruitment` — verificar a sintaxe Python
- `python -m unittest discover -s discord_recruitment/tests -v` — executar os testes do bot
- Consulte `discord_recruitment/README.md` para configurar o bot no Discord
- `pnpm --filter @workspace/api-server run dev` — run the API server (port 5000)
- `pnpm run typecheck` — full typecheck across all packages
- `pnpm run build` — typecheck + build all packages
- `pnpm --filter @workspace/api-spec run codegen` — regenerate API hooks and Zod schemas from the OpenAPI spec
- `pnpm --filter @workspace/db run push` — push DB schema changes (dev only)
- Required env: `DATABASE_URL` — Postgres connection string

## Stack

- Bot: Python 3.12, `discord.py` 2.7
- pnpm workspaces, Node.js 24, TypeScript 5.9
- API: Express 5
- DB: PostgreSQL + Drizzle ORM
- Validation: Zod (`zod/v4`), `drizzle-zod`
- API codegen: Orval (from OpenAPI spec)
- Build: esbuild (CJS bundle)

## Where things live

- `discord_recruitment/bot.py` — comandos slash, sincronização e recuperação de nicknames antigos
- `discord_recruitment/views.py` — painel, inscrição em duas etapas e revisão da staff
- `discord_recruitment/interviews.py` — agendamento, DM e registro de resultado da entrevista
- `discord_recruitment/database.py` — SQLite, migrações aditivas, estatísticas e histórico
- `discord_recruitment/audit.py` — eventos no canal privado de logs
- `discord_recruitment/channels.py` — validação de permissões e separação de canais
- `discord_recruitment/admin_panel.py` — seletores privados de canais, categorias e cargos
- `discord_recruitment/permissions.py` — permissões por cargo e compatibilidade com o acesso atual da staff
- `discord_recruitment/tests/` — testes automatizados com banco temporário

## Architecture decisions

- Estatísticas são calculadas a partir das candidaturas salvas, sem contadores paralelos.
- Decisões e ações administrativas são registradas como eventos duráveis no SQLite.
- O painel administrativo é privado, com salvamento imediato; listas vazias configuradas não reabrem acesso legado.
- Os resultados de entrevistas são registrados pela mensagem persistente da staff; isso evita criar comandos slash além da lista do produto.
- O histórico antigo recebe nickname do embed original quando a mensagem ainda está acessível; uma decisão antiga nunca é removida se não for possível recuperá-lo.

## Product

O bot apresenta um painel roxo com botão de inscrição, coleta os seis dados solicitados em duas etapas, publica os pedidos em um canal privado e permite à staff aprovar ou reprovar. Também tem estatísticas, histórico, busca por nickname ou ID, agendamento de entrevistas, DM ao candidato, configuração de três canais e logs de auditoria.

O SQLite local preserva candidaturas, nicknames, decisões, entrevistas, resultados, canais e fila de logs. As respostas completas do formulário permanecem na mensagem privada da staff; os logs não copiam esses dados.

## User preferences

_Populate as you build — explicit user instructions worth remembering across sessions._

## Gotchas

_Populate as you build — sharp edges, "always run X before Y" rules._

## Pointers

- See the `pnpm-workspace` skill for workspace structure, TypeScript setup, and package details
