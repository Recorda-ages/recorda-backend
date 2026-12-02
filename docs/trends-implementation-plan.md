# Plano de implementação: Trends

Plano para levar as Trends do protótipo de UI para o backend, sem afetar o que já está em produção. Cobre o que é salvo no banco, as migrations, os endpoints, o Feed com os dois tipos de post, as notificações, a compatibilidade com versões antigas do app e a ordem de deploy.

Referência visual: protótipo do refactor de UI (frontend, `docs/prototype/`).

## 1. O que é uma Trend no produto

- **Trend**: um desafio com título, pergunta, tipo de item (álbum, artista, música ou misto) e quantidade de itens (1, 3, 4, 5 ou 6). Ex.: "Álbum no-skip", 1 álbum; "Pódio dos artistas da adolescência", 3 artistas.
- **Resposta**: o post de um usuário para uma Trend. São as escolhas dele, na ordem, com um fundo e um layout. No Feed ela aparece como um template no formato story (9:16), no lugar da mídia de um recorda.
- **Fazer a minha**: a partir do post de outra pessoa, o usuário abre a mesma Trend, com título, tipo e quantidade fixos e escolhas vazias. O editor começa com o fundo e o layout do post de origem. Ao postar, quem postou a origem é avisado.
- **Primeira Trend**: no cadastro, o servidor sorteia uma Trend e o app leva direto para a criação. No lançamento, o banco já vem com pelo menos 50 Trends cadastradas pelo time.
- **Todas as Trends são iguais.** Não há Trend "oficial": as cadastradas no lançamento e as criadas por usuários têm o mesmo formato, aparecem do mesmo jeito e entram no mesmo sorteio.
- **Nada é pago nem bloqueado.** Os três fundos (capa esmaecida, branco e escuro) ficam liberados para todos.
- **Página da Trend**: a pergunta, quantas pessoas fizeram, o botão "Fazer a minha" e as respostas de quem o usuário segue.

## 2. Princípios

1. **Só adicionar.** Tabelas novas; nas existentes, apenas colunas que aceitam nulo e troca de check constraint. Nada é renomeado ou apagado.
2. **Versões antigas do app continuam iguais.** Nenhum endpoint existente muda de formato. Conteúdo novo só aparece para quem pede (endpoint novo ou parâmetro opcional).
3. **Desligável.** Uma variável `TRENDS_ENABLED` liga e desliga as rotas novas sem novo deploy de schema.
4. **Cada fase vai para produção sozinha.** O plano é dividido em PRs que podem ser publicados e revertidos um a um (seção 11).

## 3. Decisão central: salvar dados, não imagens

**O template não é salvo como imagem.** Salvamos as escolhas como dados estruturados (uma linha por item) e o app desenha o template a partir deles. Só existe imagem quando o usuário compartilha nos Stories ou salva na galeria, e ela é gerada no aparelho e não sobe para o servidor.

Por quê:

| Critério | Imagem pronta | Dados estruturados (escolhido) |
| --- | --- | --- |
| Armazenamento | Um PNG por resposta. Hoje as mídias ficam no próprio Postgres (tabela `media`), então cada resposta aumentaria o banco. | Poucas linhas de texto por resposta. |
| Evolução do visual | Respostas antigas ficam presas ao design da época. | Mudou o design, todas as respostas antigas são redesenhadas. |
| Idioma e tamanho de tela | Fixos na imagem. | O app adapta ao aparelho e ao idioma. |
| Funcionalidades | Nenhuma consulta é possível. | "Quantas pessoas fizeram", respostas de quem você segue, "fazer a minha" com o mesmo visual, futuras estatísticas ("o álbum mais escolhido"). |
| Moderação e privacidade | Não dá para saber o que tem na imagem. | Itens vêm do Deezer e são validados no servidor. |

**Um item por linha, e não um JSON com a lista.** Linhas permitem validar no banco (posição única, quantidade), indexar por `deezer_id` e fazer as consultas acima. Um JSON seria mais simples de gravar, mas tiraria essas garantias.

**Cópia dos dados do Deezer em cada item.** Igual ao recorda, que já guarda `song_title`, `song_artist_name` e `song_cover_url`: na hora de postar, o servidor busca o item no Deezer e grava título, subtítulo e URL da imagem. O post continua igual mesmo se o Deezer mudar algo. Não criamos um catálogo próprio de músicas agora; dá para extrair depois, se houver necessidade.

**O que não salvar:**

- A imagem do template (gerada no aparelho só para compartilhar).
- URL de prévia de áudio: as do Deezer expiram em cerca de 15 minutos. Guardamos o `deezer_id` da música e usamos o endpoint que já existe, `GET /music/tracks/{track_id}/preview`.
- Contadores (respostas, curtidas): calculados com `COUNT` sobre índices, como já é feito com as curtidas de recorda. Evita contador dessincronizado.
- O resultado do sorteio da primeira Trend: o servidor sorteia na hora e não guarda nada; o que fica salvo é a resposta, se o usuário postar.
- Estado do editor e rascunhos: ficam no aparelho até postar.

## 4. Modelo de dados

### 4.1 `trend`

A definição do desafio. Fica imutável depois da primeira resposta, para que todas as respostas sejam comparáveis. Não há coluna de origem nem de destaque: as Trends do lançamento e as criadas por usuários são iguais.

| Coluna | Tipo | Regra |
| --- | --- | --- |
| `trend_id` | UUID PK | |
| `title` | String | obrigatório, até 80 caracteres |
| `prompt` | Text | obrigatório, até 160 caracteres |
| `item_type` | String | `ALBUM`, `ARTIST`, `TRACK` ou `MIXED` (check) |
| `item_count` | SmallInteger | `IN (1, 3, 4, 5, 6)` (check) |
| `creator_id` | UUID FK `app_user`, nulo | `ON DELETE SET NULL`; nulo nas Trends cadastradas pelo time no lançamento e quando a conta do criador é excluída |
| `scope_deezer_artist_id` | String, nulo | Trend restrita a um artista ("Meu top 5 Taylor Swift") |
| `scope_artist_name` | String, nulo | cópia do nome, para exibir |
| `created_at` | DateTime tz | |
| `deleted_at` | DateTime tz, nulo | exclusão lógica, como em `recorda` |

Índice: parcial em `created_at` onde `deleted_at IS NULL`, para listagem e sorteio.

### 4.2 `trend_response`

O post. Uma resposta ativa por usuário por Trend.

| Coluna | Tipo | Regra |
| --- | --- | --- |
| `response_id` | UUID PK | |
| `trend_id` | UUID FK `trend` | |
| `user_id` | UUID FK `app_user` | |
| `theme` | String | `COVER` (capa esmaecida), `PAPER` (branco), `DARK` (escuro) (check); todos liberados, sem desbloqueio |
| `layout` | String | `HERO`, `LIST` ou `GRID` (check); compatibilidade com a quantidade validada no serviço |
| `via_response_id` | UUID FK `trend_response`, nulo | resposta a partir da qual o usuário fez a sua ("Fazer a minha"); `ON DELETE SET NULL` |
| `created_at` | DateTime tz | |
| `deleted_at` | DateTime tz, nulo | exclusão lógica |

Índices:

- único parcial `(user_id, trend_id) WHERE deleted_at IS NULL`: uma resposta ativa por pessoa;
- `(trend_id, created_at DESC)`: página da Trend e contagem;
- `(user_id, created_at DESC)`: perfil e Feed.

### 4.3 `trend_response_item`

Cada escolha, na ordem.

| Coluna | Tipo | Regra |
| --- | --- | --- |
| `response_id` | UUID FK `trend_response` | `ON DELETE CASCADE`; PK composta com `position` |
| `position` | SmallInteger | 1 a 6 |
| `item_type` | String | `ALBUM`, `ARTIST` ou `TRACK` (check) |
| `deezer_id` | String | |
| `title` | String | nome do álbum, artista ou música |
| `subtitle` | String, nulo | "Artista · ano" para álbum, artista para música, nulo para artista |
| `image_url` | String | capa ou foto, cópia do Deezer |

Índice `(item_type, deezer_id)`, para estatísticas futuras. Único `(response_id, item_type, deezer_id)`: o mesmo item não se repete numa resposta.

### 4.4 Curtidas e comentários

`trend_response_like` e `trend_response_comment` espelham `recorda_like` e `recorda_comment` (mesmas colunas, trocando `recorda_id` por `response_id`).

Não unificamos recordas e respostas numa tabela genérica de "post": isso mexeria em tabelas com dados reais e em todos os endpoints atuais. A unificação pode ser um projeto futuro, se fizer sentido.

### 4.5 Mudanças em tabelas existentes

| Tabela | Mudança | Risco |
| --- | --- | --- |
| `notification` | coluna nova `trend_response_id` (UUID FK, nula, `ON DELETE SET NULL`); recriar `ck_notification_type` com `TREND_RESPONSE`, `TREND_LIKE` e `TREND_COMMENT` | Baixo: coluna nula não reescreve a tabela; a troca da check é instantânea. |
| `report` (fase 5) | coluna `trend_response_id`; recriar `ck_report_single_target` incluindo a nova coluna | Baixo, mesmo motivo. |

Nenhuma outra tabela existente muda.

## 5. Regras de negócio (no serviço)

- Uma Trend só aceita respostas com exatamente `item_count` itens, posições 1 a N sem buracos e sem item repetido.
- Em Trend com tipo definido, todos os itens são desse tipo; em `MIXED`, cada item informa o seu.
- Em Trend com artista definido, os itens precisam ser desse artista (conferido nos dados do Deezer).
- Layout permitido por quantidade: 1 → `HERO`; 3 e 5 → `LIST`; 4 e 6 → `GRID` ou `LIST`.
- `via_response_id`, quando enviado, precisa ser de uma resposta ativa da mesma Trend e visível para quem está postando. Não pode ser do próprio usuário.
- O servidor busca cada item no Deezer (`/album/{id}`, `/artist/{id}` ou `/track/{id}`, até 6 chamadas, com o cliente HTTP do Deezer que já existe) e grava a cópia. Os textos enviados pelo app não são confiáveis.
- Para trocar as escolhas, o usuário apaga a resposta e posta de novo. Sem edição na primeira versão: curtidas e comentários continuam ligados ao que foi postado.
- Conta excluída ou suspensa: as respostas somem pelos mesmos filtros de autor ativo que o Feed já usa (`only_active_users`, `deleted_at`, `status`).
- Privacidade: resposta de conta privada só aparece para seguidores aceitos, com a mesma condição de `general_feed_repository`.

## 6. Endpoints novos

Todos exigem autenticação e respondem 404 quando `TRENDS_ENABLED=false`.

### Trends

| Método e rota | Uso no app |
| --- | --- |
| `GET /trends/draw?exclude={trend_id}` | sorteio do cadastro e "Sortear outra": uma Trend ativa ao acaso, diferente de `exclude` e das que o usuário já respondeu |
| `GET /trends/{trend_id}` | página da Trend: definição, `responses_count`, `my_response_id` (ou nulo) e até 10 respostas de quem o usuário segue |
| `GET /trends/{trend_id}/responses?cursor&limit&scope=following\|all` | lista paginada de respostas |

### Respostas

| Método e rota | Uso no app |
| --- | --- |
| `POST /trends/{trend_id}/responses` | postar |
| `GET /trend-responses/{response_id}` | abrir um post (notificação, link) |
| `DELETE /trend-responses/{response_id}` | apagar a própria resposta (exclusão lógica) |
| `GET /users/{user_id}/trend-responses?cursor&limit` | aba "Trends" do perfil: respostas da pessoa, da mais recente para a mais antiga, com a mesma regra de privacidade de `GET /users/{user_id}/recordas` (conta privada só para seguidores aceitos) |
| `POST` / `DELETE /trend-responses/{response_id}/like` | curtir |
| `GET` / `POST /trend-responses/{response_id}/comments`, `DELETE /trend-responses/{response_id}/comments/{comment_id}` | comentários |

Corpo do `POST /trends/{trend_id}/responses`:

```json
{
  "items": [
    { "item_type": "ALBUM", "deezer_id": "302127" },
    { "item_type": "ALBUM", "deezer_id": "6575789" },
    { "item_type": "ALBUM", "deezer_id": "119606" }
  ],
  "theme": "COVER",
  "layout": "LIST",
  "via_response_id": "9f1c2a4e-0000-0000-0000-000000000000"
}
```

Resposta (`TrendResponseRead`, também usada no Feed):

```json
{
  "response_id": "…",
  "trend": { "trend_id": "…", "title": "3 álbuns que mudaram tudo", "prompt": "…", "item_type": "ALBUM", "item_count": 3 },
  "author": { "user_id": "…", "username": "ana.souza", "profile_picture_url": "…" },
  "theme": "COVER",
  "layout": "LIST",
  "items": [
    { "position": 1, "item_type": "ALBUM", "deezer_id": "302127", "title": "Discovery", "subtitle": "Daft Punk · 2001", "image_url": "…" }
  ],
  "via": { "response_id": "…", "username": "brunokato" },
  "likes_count": 0,
  "is_liked": false,
  "comments_count": 0,
  "created_at": "2026-12-02T16:07:00Z"
}
```

Erros: 422 para quantidade, tipo, layout ou artista inválidos; 409 se o usuário já tem resposta ativa para a Trend; 502 se o Deezer não responder (nada é gravado).

### Música

`GET /music/albums/search?q=` (Deezer `/search/album`), no mesmo padrão de `/music/artists/search`. Hoje não existe busca de álbum, e as Trends de álbum precisam dela.

## 7. Feed com recordas e Trends

`GET /feed/following` e `GET /feed/general` **não mudam**: versões antigas do app esperam só recordas, com `media_url` obrigatório.

Endpoint novo: `GET /feed/timeline?scope=following|general&cursor&limit`.

```json
{
  "items": [
    { "kind": "RECORDA", "recorda": { "…": "mesmo FeedItem de hoje" } },
    { "kind": "TREND_RESPONSE", "trend_response": { "…": "TrendResponseRead" } }
  ],
  "next_cursor": "…"
}
```

Implementação:

- **Duas consultas, uma por fonte.** As regras de visibilidade e de autor ativo são as mesmas que já existem. Cada consulta busca `limit + 1` itens a partir do cursor.
- **Junção em Python.** Os resultados são intercalados por `(created_at, id)` decrescente, e a página fica com os `limit` primeiros. Não usamos `UNION` porque as duas tabelas têm colunas diferentes e isso duplicaria a lógica de visibilidade.
- **Cursor.** Continua sendo `(created_at, id)`, como hoje. A comparação por tupla vale para as duas fontes, então a paginação não pula nem repete itens.
- **Desligado.** Com `TRENDS_ENABLED=false`, o endpoint devolve só recordas, no formato novo. O app novo pode usá-lo desde o primeiro dia.

## 8. Notificações

| Tipo | Quando | Para quem |
| --- | --- | --- |
| `TREND_RESPONSE` | alguém posta usando "Fazer a minha" | autor da resposta em `via_response_id` |
| `TREND_LIKE` | curtida numa resposta | autor da resposta |
| `TREND_COMMENT` | comentário numa resposta | autor da resposta |

As três usam a coluna nova `notification.trend_response_id`. Quem criou a Trend não é notificado quando alguém responde.

**Versões antigas do app:**

- **O problema:** o app atual monta o texto da notificação como `t("notifications.types.<TYPE>")`. Com um tipo desconhecido, ele mostra a chave crua, e esses tipos ainda entrariam no contador de não lidas.
- **A solução:** `GET /notifications` ganha `include_trends: bool = false`. Sem o parâmetro, os tipos novos são filtrados da lista e da contagem. O app novo envia `include_trends=true`.

## 9. Compatibilidade e estabilidade

- Nenhum endpoint existente muda de resposta. Tudo que é novo fica em rota nova ou atrás de parâmetro opcional.
- Ordem de lançamento:
  1. backend em produção com `TRENDS_ENABLED=false`;
  2. teste em produção com a variável ligada só no ambiente de quem testa;
  3. liga em produção;
  4. app novo nas lojas.

  Se o app sair antes, ele esconde as Trends quando `/trends/draw` responde 404.
- Desfazer uma fase: voltar a imagem anterior. O código antigo ignora as tabelas novas, então não é preciso rodar `downgrade` nem restaurar banco. Restaurar snapshot só se houver dado corrompido.

## 10. Migrations

| Migration | Conteúdo | Fase |
| --- | --- | --- |
| `0014_trends` | `trend`, `trend_response`, `trend_response_item` e índices | 1 |
| `0015_trend_seed` | inserção das Trends do lançamento (pelo menos 50), com UUIDs fixos e `creator_id` nulo (idempotente; o `downgrade` apaga só esses IDs, e só se ainda não tiverem respostas) | 1 |
| `0016_trend_social` | `trend_response_like`, `trend_response_comment`; `notification.trend_response_id` e nova `ck_notification_type` | 3 |
| `0017_report_trend_response` | `report.trend_response_id` e nova `ck_report_single_target` | 5 |

Trends do lançamento: proposta de 50, com as 10 do protótipo nas primeiras linhas. Títulos, perguntas e quantidades são para o time validar antes da migration.

| # | Título | Tipo | Itens |
| --- | --- | --- | --- |
| 1 | Álbum no-skip | álbum | 1 |
| 2 | 3 álbuns que mudaram tudo | álbum | 3 |
| 3 | Pódio dos artistas da adolescência | artista | 3 |
| 4 | Guilty pleasure inconfessável | música | 1 |
| 5 | O verão inesquecível | música | 1 |
| 6 | Chiclete incurável | música | 1 |
| 7 | O primeiro show da vida | artista | 1 |
| 8 | Para gritar com o vidro aberto | música | 1 |
| 9 | Refrão de estádio | música | 1 |
| 10 | O álbum herdado | álbum | 1 |
| 11 | 4 álbuns que contam sua história | álbum | 4 |
| 12 | Trilha sonora da sua infância | música | 3 |
| 13 | A música do primeiro amor | música | 1 |
| 14 | Para chorar no banho | música | 3 |
| 15 | Discos para ouvir na estrada | álbum | 3 |
| 16 | O artista que você defende em qualquer discussão | artista | 1 |
| 17 | Top 5 artistas de sempre | artista | 5 |
| 18 | A música que te acorda de bom humor | música | 1 |
| 19 | 6 álbuns da sua vida | álbum | 6 |
| 20 | A capa de álbum mais bonita | álbum | 1 |
| 21 | Para dançar sozinho em casa | música | 3 |
| 22 | O show que você ainda vai ver | artista | 1 |
| 23 | A música para mandar para o ex | música | 1 |
| 24 | Um álbum para cada estação | álbum | 4 |
| 25 | O hino do seu grupo de amigos | música | 1 |
| 26 | Artistas que você descobriu este ano | artista | 3 |
| 27 | Para estudar ou trabalhar concentrado | álbum | 3 |
| 28 | A música mais tocada no seu fone | música | 1 |
| 29 | O álbum que você daria de presente | álbum | 1 |
| 30 | Seu line-up de festival dos sonhos | artista | 6 |
| 31 | Músicas que todo mundo deveria ouvir uma vez | música | 5 |
| 32 | O feat perfeito | música | 1 |
| 33 | Para o fim de uma festa | música | 3 |
| 34 | O álbum de estreia favorito | álbum | 1 |
| 35 | Artistas brasileiros que você leva para qualquer lugar | artista | 4 |
| 36 | A música que você sabe a letra inteira | música | 1 |
| 37 | Seu dia em 4 músicas | música | 4 |
| 38 | O artista que seus pais te apresentaram | artista | 1 |
| 39 | Álbuns para um domingo chuvoso | álbum | 3 |
| 40 | A música que te lembra uma viagem | música | 1 |
| 41 | 5 músicas para treinar | música | 5 |
| 42 | O álbum que envelheceu bem | álbum | 1 |
| 43 | Sua trilha: um artista, um álbum e uma música | misto | 3 |
| 44 | O artista que você ouviu antes de todo mundo | artista | 1 |
| 45 | A música para tocar no seu casamento | música | 1 |
| 46 | Discos para ouvir do começo ao fim | álbum | 5 |
| 47 | A música mais triste que você ama | música | 1 |
| 48 | Artistas que mudaram seu estilo | artista | 3 |
| 49 | 6 músicas que resumem sua vida | música | 6 |
| 50 | O álbum para apresentar a um amigo | álbum | 1 |

Regras para cada migration (já previstas no README):

- `downgrade` completo;
- teste no padrão de `tests/test_content_removed_migration.py`, cobrindo `upgrade` e `downgrade`;
- `alembic check` limpo;
- nunca editar uma migration que já foi mesclada.

**Ensaio com dados reais antes de cada deploy com migration:**

1. Restaurar o snapshot mais recente do RDS numa instância temporária.
2. Rodar `alembic upgrade head`.
3. Conferir as contagens das tabelas existentes antes e depois (devem ser iguais).
4. Rodar `alembic downgrade` até a revisão anterior e repetir a conferência.
5. Apagar a instância temporária.

## 11. Fases (um PR cada)

| Fase | Entrega | Depende de |
| --- | --- | --- |
| 1 | Models, migrations `0014` e `0015`, `TRENDS_ENABLED`, `GET /trends/draw`, `GET /trends/{id}` | |
| 2 | `GET /music/albums/search`, `POST /trends/{id}/responses`, `GET`/`DELETE /trend-responses/{id}`, lista de respostas, aba "Trends" do perfil (`GET /users/{id}/trend-responses`) | 1 |
| 3 | Curtidas, comentários, notificações (`0016`, `include_trends`) | 2 |
| 4 | `GET /feed/timeline` | 2 |
| 5 | Criação de Trends por usuários (`POST /trends`) e denúncia e moderação de respostas e Trends (`0017`, painel admin) | 3 |

A fase 5 fica por último de propósito: até lá só existem as Trends cadastradas pelo time, e as respostas não têm texto livre (os itens vêm do Deezer). Por isso o risco de moderação nas fases 1 a 4 é baixo. Quando usuários puderem criar, a Trend criada é igual às do lançamento e entra no mesmo sorteio; título e pergunta passam a precisar de denúncia e moderação.

## 12. Deploy de cada fase

1. PR com testes (cobertura de 80% ou mais, como pede o `CONTRIBUTING.md`) e CI verde.
2. Ensaio da migration com o snapshot (seção 10), quando a fase tiver migration.
3. Merge na branch de publicação; a imagem é gerada pelo workflow `Docker image`.
4. Snapshot manual do RDS e anotação do SHA da imagem em execução.
5. Na EC2: `pull`, `up -d`, logs da migration, `alembic current`, `/api/v1/health`.
6. Testes rápidos dos endpoints novos com `TRENDS_ENABLED=true` só no ambiente de teste.

Melhorias recomendadas, fora deste plano:

- **Fixar a imagem pelo SHA.** Usar o SHA em `deploy/compose.prod.yaml`, no lugar de `:latest`.
- **Rodar a migration num passo separado da subida da API.** Hoje uma migration com falha deixa o container reiniciando em loop.

## 13. Testes por fase

- Regras de validação (quantidade, tipo, layout, artista, repetição, `via_response_id`).
- Visibilidade: conta privada, autor suspenso ou excluído, resposta apagada.
- Uma resposta ativa por Trend (409) e nova resposta depois de apagar.
- Aba "Trends" do perfil: conta privada, ordem e cursor; a grade de recordas continua igual.
- Feed misturado: ordem, cursor entre páginas com os dois tipos, empate de `created_at`.
- Notificações: filtradas sem `include_trends`, presentes com ele, sem autonotificação.
- Deezer fora do ar: nada é gravado.
- Migrations: `upgrade` e `downgrade` com dados existentes.

## 14. Decisões

Tomadas:

1. Só três fundos (`COVER`, `PAPER`, `DARK`), todos liberados. Nada é pago nem desbloqueado.
2. Não existe diferença entre Trends cadastradas pelo time e criadas por usuários. O lançamento vem com pelo menos 50 Trends, inseridas por migration, e o sorteio usa todas as Trends ativas.
3. Quem criou a Trend não é notificado quando alguém responde.
4. As respostas aparecem no perfil numa aba própria, "Trends", ao lado da grade de recordas, via `GET /users/{user_id}/trend-responses` (seção 6). A grade atual (`GET /users/{user_id}/recordas`) não muda, e quem usa a versão antiga do app não é afetado.

Não há decisões em aberto.
