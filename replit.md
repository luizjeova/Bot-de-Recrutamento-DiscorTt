# Bot de Recrutamento Discord

Bot em Python com `discord.py` para receber candidaturas, encaminhá-las à staff e registrar decisões de aprovação ou reprovação.

## Run & Operate

- `python -m discord_recruitment` — iniciar o bot do Discord
- `DISCORD_TOKEN` — Secret obrigatório com o token do bot
- `STAFF_CHANNEL_ID` — opcional; canal privado padrão para candidaturas
- `GUILD_ID` — opcional; sincroniza comandos rapidamente em um servidor durante a configuração
- `/painel canal_staff:#canal` — publicar o painel e definir o canal privado da staff
- `python -m compileall discord_recruitment` — verificar a sintaxe Python
- Consulte `discord_recruitment/README.md` para configurar o bot no Discord
- `pnpm --filter @workspace/api-server run dev` — run the API server (port 5000)
- `pnpm run typecheck` — full typecheck across all packages
- `pnpm run build` — typecheck + build all packages
- `pnpm --filter @workspace/api-spec run codegen` — regenerate API hooks and Zod schemas from the OpenAPI spec
- `pnpm --filter @workspace/db run push` — push DB schema changes (dev only)
- Required env: `DATABASE_URL` — Postgres connection string

## Stack

- pnpm workspaces, Node.js 24, TypeScript 5.9
- API: Express 5
- DB: PostgreSQL + Drizzle ORM
- Validation: Zod (`zod/v4`), `drizzle-zod`
- API codegen: Orval (from OpenAPI spec)
- Build: esbuild (CJS bundle)

## Where things live

_Populate as you build — short repo map plus pointers to the source-of-truth file for DB schema, API contracts, theme files, etc._

## Architecture decisions

_Populate as you build — non-obvious choices a reader couldn't infer from the code (3-5 bullets)._

## Product

O bot apresenta um painel roxo com botão de inscrição, coleta os seis dados solicitados em duas etapas, publica os pedidos em um canal privado e permite à staff aprovar ou reprovar. O status e o vínculo entre cada mensagem e sua candidatura sobrevivem a reinicializações.

As respostas completas permanecem na mensagem do canal da staff. O banco SQLite local guarda somente IDs, status, horários e configurações de canal.

## User preferences

_Populate as you build — explicit user instructions worth remembering across sessions._

## Gotchas

_Populate as you build — sharp edges, "always run X before Y" rules._

## Pointers

- See the `pnpm-workspace` skill for workspace structure, TypeScript setup, and package details
