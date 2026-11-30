# Bot de recrutamento para Discord

Bot em Python com `discord.py` para publicar um painel de recrutamento, coletar candidaturas em privado e registrar decisões da staff.

## 1. Criar e convidar o bot

1. Crie uma aplicação no [Discord Developer Portal](https://discord.com/developers/applications) e adicione um usuário de bot.
2. Copie o token na seção **Bot** e salve-o no Secret `DISCORD_TOKEN` do projeto. Não coloque o token em arquivos ou mensagens.
3. Em **OAuth2 → URL Generator**, marque os escopos `bot` e `applications.commands`.
4. Conceda ao bot as permissões necessárias para ler e enviar mensagens, incorporar links e usar comandos de aplicação.
5. Convide o bot para o servidor e confirme que a staff tem um canal de texto privado. O bot verifica se `@everyone` não pode ver esse canal.

O bot usa apenas a intenção de servidores. Não é necessário habilitar as intenções privilegiadas de membros ou conteúdo de mensagens.

## 2. Iniciar

Instale as dependências e inicie o processo:

```bash
python -m pip install -r requirements.txt
python -m discord_recruitment
```

No Replit, `DISCORD_TOKEN` deve ficar em **Secrets**. O processo do bot pode ser iniciado pelo workflow configurado para `python -m discord_recruitment`.

Variáveis opcionais:

- `STAFF_CHANNEL_ID`: ID do canal privado que receberá candidaturas. Se não for definido, escolha o canal na primeira execução de `/painel`.
- `GUILD_ID`: ID do servidor onde os comandos serão sincronizados durante a configuração. Isso acelera a disponibilidade do comando nesse servidor; sem ele, `/painel` é sincronizado globalmente e pode demorar a aparecer.

## 3. Publicar o painel

Em um canal de texto onde o bot possa enviar mensagens e embeds, um administrador executa:

```text
/painel canal_staff:#canal-privado-da-staff
```

O painel é publicado no canal em que `/painel` foi executado. O canal privado escolhido fica salvo para as próximas candidaturas e publicações.

## 4. Fluxo da candidatura

O botão **Fazer inscrição** abre os campos em duas etapas porque os modais do Discord aceitam no máximo cinco campos de texto:

1. Nickname, nome no Discord, idade, plataforma/função e disponibilidade.
2. Motivo para entrar.

Ao enviar, a candidatura aparece no canal privado com status **🟡 PENDENTE**. A staff escolhe **✅ APROVAR** ou **❌ REPROVAR**. O status é atualizado, os botões são desativados e o candidato recebe uma mensagem privada com o resultado.

Se o candidato tiver mensagens privadas bloqueadas, a decisão continua registrada e a staff verá que o aviso não pôde ser entregue.

## Armazenamento

O SQLite local salva somente o servidor, o canal, o usuário, o status, as datas e os IDs das mensagens de candidatura para manter os botões funcionando após reinicializações. As respostas do formulário ficam na mensagem do canal da staff, não são duplicadas no banco. Rascunhos incompletos ficam apenas na memória e expiram após dez minutos.

## Verificação rápida

```bash
python -m compileall discord_recruitment
```
