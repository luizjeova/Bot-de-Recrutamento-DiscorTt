# Bot de recrutamento para Discord

Bot em Python com `discord.py` para publicar um painel de recrutamento, coletar candidaturas em privado e registrar decisões da staff.

## 1. Criar e convidar o bot

1. Crie uma aplicação no [Discord Developer Portal](https://discord.com/developers/applications) e adicione um usuário de bot.
2. Copie o token na seção **Bot** e salve-o no Secret `DISCORD_TOKEN` do projeto. Não coloque o token em arquivos ou mensagens.
3. Em **OAuth2 → URL Generator**, marque os escopos `bot` e `applications.commands`.
4. Conceda ao bot permissão para ver canais, ler histórico, enviar mensagens, incorporar links e usar comandos de aplicação.
5. Convide o bot para o servidor e confirme que a staff tem um canal de texto privado. O bot verifica se `@everyone` não pode ver esse canal.

O bot usa apenas a intenção de servidores. Não é necessário habilitar as intenções privilegiadas de membros ou conteúdo de mensagens.

## 2. Iniciar

Instale as dependências e inicie o processo:

```bash
python -m pip install -r requirements.txt
python -m discord_recruitment
```

No Replit, `DISCORD_TOKEN` deve ficar em **Secrets**. O processo do bot pode ser iniciado pelo workflow configurado para `python -m discord_recruitment`.

Variável opcional:

- `GUILD_ID`: ID do servidor onde os comandos serão sincronizados durante a configuração. Isso acelera a disponibilidade dos comandos nesse servidor; sem ele, os comandos são sincronizados globalmente e podem demorar a aparecer.

## 3. Configurar os canais e publicar

Um administrador configura três canais diferentes:

```text
/configurar_inscricoes canal:#recrutamento
/configurar_staff canal:#staff-recrutamento
/configurar_logs canal:#logs-recrutamento
```

O canal de inscrições precisa estar visível aos candidatos; os canais da staff e de logs precisam ser privados para `@everyone`. O bot valida as permissões antes de salvar cada escolha.

Depois, um administrador executa `/painel`. O formulário é publicado no canal de inscrições configurado. Se esse canal ainda não foi definido, o comando mantém o comportamento anterior e usa o canal em que foi executado. O parâmetro antigo `canal_staff` continua aceito para compatibilidade.

### Painel administrativo

Execute `/config painel` com a permissão **Gerenciar Servidor**. O painel é privado e somente quem o abriu pode interagir. Use o menu para alternar entre canais de recrutamento, logs, categorias e cargos autorizados. Cada escolha é salva imediatamente no SQLite e registrada no histórico administrativo.

O painel oferece configurações de inscrições, análise da staff, resultados, logs, punições, remoções de punições e categorias de atendimento/provas. Canais de resultados precisam ser públicos; canais da staff, logs, punições e categorias precisam ser privados para `@everyone`. Os canais de texto administrativos não podem ser reutilizados em duas configurações.

Na seção de cargos, selecione uma permissão, escolha adicionar/remover/substituir, selecione os cargos e aplique. **Limpar todos** pede confirmação e deixa a ação bloqueada para todos, exceto o proprietário, até novos cargos serem definidos. `@everyone` não pode ser autorizado.

Os comandos `/configurar_inscricoes`, `/configurar_staff` e `/configurar_logs` continuam disponíveis. Eles mantêm a configuração direta dos três canais que já possuíam.

O painel também armazena destinos e cargos para os módulos dependentes. As funções de resultados públicos, punições, atendimento, cargos temporários, votações e avaliações serão conectadas nas respectivas etapas de implementação.

## 4. Candidaturas, pesquisa e estatísticas

O botão **Fazer inscrição** abre os campos em duas etapas porque os modais do Discord aceitam no máximo cinco campos de texto:

1. Nickname, nome no Discord, idade, plataforma/função e disponibilidade.
2. Motivo para entrar.

Ao enviar, a candidatura aparece no canal privado com status **🟡 PENDENTE**. A staff escolhe **✅ APROVAR** ou **❌ REPROVAR**. O status é atualizado, os botões são desativados e o candidato recebe uma mensagem privada com o resultado.

Se o candidato tiver mensagens privadas bloqueadas, a decisão continua registrada e a staff verá que o aviso não pôde ser entregue.

Comandos disponíveis para membros com acesso ao canal privado da staff:

- `/buscar_candidato consulta:` pesquisa por nickname ou ID do Discord, mostra inscrições, decisões e entrevistas. O resultado inclui o botão **Agendar entrevista**.
- `/estatisticas` mostra total, aprovados, reprovados e pendentes, calculados a partir das inscrições salvas.
- `/historico limite:` lista inscrições, decisões e entrevistas, com nickname, responsável e data/hora. Os resultados são privados e podem ser paginados.

## 5. Entrevistas e logs

Na pesquisa de um candidato, a staff seleciona **Agendar entrevista** e informa data e hora em ISO 8601 com fuso, por exemplo `2026-12-05T19:30:00-04:00`. O candidato recebe a data no horário local exibido pelo Discord. A mensagem privada da staff inclui um botão para registrar o resultado da entrevista.

O canal privado de logs recebe eventos de novas inscrições, aprovações, reprovações, entrevistas e alterações de configuração. Eventos não publicados ficam na fila persistente do SQLite e são tentados novamente quando o bot reinicia ou quando o canal de logs é configurado. O resultado de uma entrevista é salvo no histórico; o candidato não recebe uma mensagem extra sobre esse resultado.

## Armazenamento

O SQLite local preserva inscrições, nicknames, decisões, histórico, entrevistas e configurações após reinicializações. O bot usa migrações aditivas e não substitui o banco existente. Respostas completas do formulário ficam nas mensagens do canal privado da staff; os logs não duplicam idade, disponibilidade ou motivo. Rascunhos incompletos continuam apenas na memória e expiram após dez minutos.

## Testes

```bash
python -m compileall discord_recruitment
python -m unittest discover -s discord_recruitment/tests -v
```
