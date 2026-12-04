# Agenda no Zap 📅➡️💬

Lembretes dos meus compromissos do **Google Agenda** e do **Calendário do iPhone (iCloud)** direto no WhatsApp, com um resumo do dia de manhã.

Automação feita com **n8n + Python**: o n8n cuida dos gatilhos e das integrações, e um motor em Python aplica as regras, evita avisos repetidos e monta as mensagens.

---

## 1. Sobre o projeto e o problema resolvido

Meus compromissos ficam espalhados: aulas, reuniões do TCC e entrevistas no Google Agenda; consultas e coisas pessoais no Calendário do iPhone (iCloud). As notificações ficam perdidas no meio de tantas outras no celular. O lugar que eu realmente olho o dia todo é o WhatsApp.

Antes, eu abria as duas agendas de manhã, conferia o dia e às vezes ainda mandava lembretes para mim mesma. Era uma tarefa manual, repetitiva e fácil de esquecer.

O **Agenda no Zap** resolve isso sozinho:

- **Lembrete antes de cada compromisso** (por padrão 60 e 15 minutos antes), com horário, local e link do Meet.
- **Resumo do dia** às 7h, um para cada agenda (Google e iCloud).
- **Destaque *IMPORTANTE*** para eventos importantes (prova, entrega, entrevista, TCC).
- **Horário silencioso** (23h às 7h): só passam avisos importantes.
- **Nunca avisa duas vezes** o mesmo compromisso. Se o evento for remarcado, avisa de novo.
- **Junta duas fontes**: Google (OAuth2, pelo n8n) e iCloud (CalDAV, pelo Python).
- **Ignora** eventos cancelados, convites que recusei e títulos marcados com `[sem aviso]`.

Todas as regras ficam em um arquivo YAML que pode ser alterado com a automação rodando.

---

## 2. Arquitetura e fluxo

**Gatilho → Processamento → Saída**

```mermaid
flowchart LR
    subgraph Gatilhos
        A[⏱️ Schedule<br/>a cada 5 min]
        B[🔗 Webhook<br/>token no header]
    end
    subgraph n8n
        C[Definir modo]
        D[Google Agenda<br/>OAuth2]
        E[Juntar eventos]
        F{Tem aviso?}
        G[Separar avisos]
        H[WhatsApp<br/>WAHA]
        J[Confirmar envio]
        K[⛔ Stop and Error]
    end
    subgraph Motor Python
        M[/POST /processar<br/>regras.yaml/]
        IC[(iCloud<br/>CalDAV)]
        N[/POST /confirmar/]
        DB[(SQLite<br/>histórico)]
    end
    subgraph Fluxo de erro
        X[Error Trigger] --> Y[Registrar erro no motor]
        X --> Z[Alerta no WhatsApp]
    end
    A --> C
    B --> C
    C --> D --> E --> M --> F
    F -- sim --> G --> H
    H -- 2xx --> J --> N --> DB
    M -. consulta .-> DB
    M -- busca eventos --> IC
    H -- erro --> K
    K -. dispara .-> X
```

**Passo a passo do que acontece:**

1. **Gatilho**: o *Schedule Trigger* roda a cada 5 minutos. O *Webhook* permite disparar na hora (usado na demo) e exige o header `X-Webhook-Token`.
2. **Definir modo**: decide se é um ciclo normal (`automatico`), só `lembrete` ou só `resumo`.
3. **Google Agenda (OAuth2)**: busca os eventos de hoje até 24h à frente, com eventos recorrentes expandidos.
4. **Motor Python** (`POST /processar`, autenticado com `X-API-Key`):
   - busca os eventos do **iCloud** por **CalDAV** (XML) com senha de app e converte para o mesmo formato do Google;
   - trata o **JSON** do Google (fuso horário, dia inteiro, cancelados, recusados);
   - aplica as regras do **YAML** com `if/else` (janelas de lembrete, prioridade, horário silencioso, resumo);
   - consulta o **SQLite** para não repetir aviso;
   - devolve as mensagens prontas.
5. **WhatsApp (WAHA)**: o WAHA roda no próprio Docker e fica conectado ao meu WhatsApp por QR Code, como o WhatsApp Web. O n8n chama `POST /api/sendText`, uma mensagem a cada 3 segundos. A chave do WAHA e o número de destino ficam na credencial do n8n, e as mensagens chegam no chat "Você" (mensagens para mim mesma). Status HTTP fora da faixa 2xx (ex.: 422 com o WhatsApp desconectado) vai para a saída de erro.
6. **Confirmação**: só quando o WhatsApp aceita, o n8n chama `POST /confirmar` e o aviso entra no histórico. Se o envio falhar, o aviso **não** é confirmado e volta no próximo ciclo.
7. **Fluxo de erro**: qualquer falha não tratada dispara o fluxo *Alerta de erro*, que registra o erro no motor **e** avisa no WhatsApp. Usar dois canais evita que um erro suma: se o WhatsApp cair, fica o registro; se o motor cair, chega o alerta.
8. **iCloud fora do ar não derruba nada**: os lembretes do Google seguem, o erro é registrado e chega um aviso "⚠️ Problema no iCloud" (no máximo um por hora). O resumo do iCloud não é enviado nessa hora, para não dizer "Nenhum compromisso" sem ter conseguido ler a agenda.

### Prints dos fluxos

Fluxo principal:

![Fluxo principal no n8n](docs/img/fluxo-lembretes.png)

Fluxo de alerta de erro:

![Fluxo de erro no n8n](docs/img/fluxo-alerta-erro.png)

### Estrutura do repositório

```
agenda-no-zap/
├── motor/
│   ├── app.py         # API Flask: rotas, autenticação, tratamento de erros
│   ├── regras.py      # lógica pura: tratamento do JSON, regras, mensagens
│   ├── banco.py       # SQLite: histórico de envios e erros
│   ├── icloud.py      # leitura do iCloud via CalDAV
│   └── config.py      # leitura e validação do .env e do YAML
├── config/regras.yaml # regras de negócio (dá para mudar ao vivo)
├── n8n/
│   ├── workflow-lembretes.json     # fluxo principal (exportado sem senhas)
│   └── workflow-alerta-erro.json   # fluxo de erro
├── scripts/disparar.py # dispara a automação pelo webhook (demo)
├── docs/img/           # prints dos fluxos
├── docker-compose.yml  # sobe n8n + motor + WAHA juntos
├── Dockerfile
├── requirements.txt
└── .env.example
```

---

## 3. Tecnologias e APIs usadas

| Camada | Tecnologia | Para quê |
|---|---|---|
| Orquestração | **n8n** 2.50 | gatilhos, integrações, retentativas e fluxo de erro |
| Processamento | **Python** 3.13 (no Docker), Flask, Waitress | API do motor de regras |
| Configuração | **YAML** (PyYAML com `safe_load`) | regras de negócio |
| Dados | **XML / iCalendar** (CalDAV) | eventos do iCloud |
| Dados | **JSON** (Google Agenda e API do motor) | troca de dados entre os sistemas |
| Persistência | **SQLite** | histórico de avisos enviados e log de erros |
| Integração 1 | **Google Calendar API** via **OAuth2** | ler os compromissos |
| Integração 2 | **iCloud CalDAV** via **senha de app** (lib `caldav`) | ler o Calendário do iPhone |
| Integração 3 | **WAHA** (WhatsApp HTTP API, self-hosted) via **X-Api-Key** | enviar as mensagens |
| Integração 4 | **API REST própria** via header **X-API-Key** | n8n ↔ motor Python |
| Infra | Docker Compose | subir tudo com um comando |

### Requisitos da atividade

| Requisito | Onde está |
|---|---|
| Motor Python **e** n8n | `motor/` + `n8n/` |
| 2+ integrações de rede | Google Calendar (OAuth2), iCloud (CalDAV), WAHA (REST), API do motor (REST) |
| Tratamento de JSON/XML/YAML com lógica | `motor/icloud.py` (iCalendar → JSON), `motor/regras.py` (filtros, `if/else`, transformação) e `config/regras.yaml` |
| Segurança sem segredo no código | `.env` + gerenciador de credenciais do n8n; `.env` no `.gitignore` |
| Gatilho automático + saída concreta | Schedule a cada 5 min + Webhook → mensagem no WhatsApp + registro no SQLite |
| Resiliência | `retryOnFail` (3x, 5 s), saída de erro no nó do WhatsApp, checagem do status HTTP, Error Trigger, `try/except` e validação no Python, respostas de erro em JSON |

### Rotas do motor

| Rota | Auth | Função |
|---|---|---|
| `GET /saude` | não | health check (usado pelo Docker) |
| `POST /processar` | `X-API-Key` | recebe `{tipo, forcar, eventos}` e devolve `{notificacoes, total_eventos}` |
| `POST /confirmar` | `X-API-Key` | grava um aviso como enviado (idempotente) |
| `POST /erros` | `X-API-Key` | registra uma falha vinda do n8n |
| `GET /historico` | `X-API-Key` | últimos envios e erros |

Erros sempre voltam em JSON, no formato `{"erro": "codigo", "mensagem": "texto"}`, com o status HTTP certo (400 entrada inválida, 401 sem chave, 413 corpo grande, 500 erro interno sem expor detalhes).

---

## 4. Como instalar e rodar

### 4.1 Pré-requisitos

- [Docker Desktop](https://www.docker.com/products/docker-desktop/)
- Python 3.10+ (só para o script da demo: `pip install -r requirements.txt`)
- Conta Google e, se quiser o iPhone, conta Apple
- WhatsApp no celular

### 4.2 Clonar e criar o `.env`

```bash
git clone https://github.com/luisarabassa/agenda-no-zap.git
cd agenda-no-zap
cp .env.example .env
```

Gere cinco chaves, uma diferente para cada variável (`MOTOR_API_KEY`, `N8N_ENCRYPTION_KEY`, `WEBHOOK_TOKEN`, `WAHA_API_KEY` e `WAHA_DASHBOARD_PASSWORD`), e cole no `.env`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 4.3 Criar o acesso OAuth2 do Google Agenda

1. No [Google Cloud Console](https://console.cloud.google.com/), crie um projeto e ative a **Google Calendar API**.
2. Em **APIs e serviços → Tela de consentimento OAuth**, escolha "Externo" e adicione seu e-mail como usuário de teste.
3. Em **Credenciais → Criar credenciais → ID do cliente OAuth**, tipo "Aplicativo da Web", com o URI de redirecionamento:
   `http://localhost:5678/rest/oauth2-credential/callback`
4. Guarde o **Client ID** e o **Client Secret** (eles vão no n8n, não no código).

A API precisa estar ativada no **mesmo projeto** em que você criou o Client ID.

### 4.4 (Opcional) Ligar o iCloud

1. Em [appleid.apple.com](https://appleid.apple.com), vá em **Iniciar sessão e segurança → Senhas de app** e gere uma senha (ex.: "Agenda no Zap"). Ela só vale para isso e pode ser revogada quando quiser.
2. No `.env`, preencha `ICLOUD_USUARIO` (seu e-mail do Apple ID) e `ICLOUD_SENHA_APP`.

Sem essas variáveis, o projeto funciona só com o Google.

### 4.5 Subir tudo

```bash
docker compose up -d --build
```

- n8n: http://localhost:5678 (crie seu usuário no primeiro acesso; use sempre `localhost`, e não `127.0.0.1` nem o n8n Cloud)
- WAHA: http://localhost:3000/dashboard (usuário `admin`, senha `WAHA_DASHBOARD_PASSWORD`)
- motor: http://localhost:8000/saude deve responder `{"status":"ok"}`

### 4.6 Conectar o seu WhatsApp ao WAHA

1. Abra http://localhost:3000/dashboard. Na primeira vez, cadastre o servidor `http://localhost:3000` com a `WAHA_API_KEY`.
2. Em **Sessions**, clique em **Start New** para criar uma sessão.
3. Quando aparecer o QR Code, no celular abra **WhatsApp → Configurações → Dispositivos conectados → Conectar dispositivo** e leia o código.
4. Quando o status ficar **WORKING**, está pronto. A sessão fica salva e sobrevive a reinícios.
5. Anote o **nome da sessão** exatamente como aparece na lista. O painel pode criar um nome automático, como `session_01m8zj...`, em vez de `default`.
6. Confira o seu `chatId` no campo **me** (ou na coluna **Account**). Ele tem o formato `5553XXXXXXXX@c.us`. Use exatamente esse valor: alguns números brasileiros aparecem **sem o 9** depois do DDD. Se o envio der o erro `No LID for user`, use o outro identificador que aparece ali, no formato `NUMERO@lid`.

### 4.7 Criar as 4 credenciais no n8n

Em **Credentials → Add credential**, crie com **exatamente estes nomes** (assim os fluxos importados as encontram):

| Nome | Tipo | Valor |
|---|---|---|
| `Agenda no Zap - Google Agenda` | Google Calendar OAuth2 API | Client ID e Secret do passo 4.3, depois clique em *Sign in with Google* |
| `Agenda no Zap - WAHA (chave + destino)` | Custom Auth | `{"headers": {"X-Api-Key": "SUA_WAHA_API_KEY"}, "body": {"session": "NOME_DA_SESSAO", "chatId": "5553XXXXXXXX@c.us"}}` |
| `Agenda no Zap - chave do motor` | Header Auth | Name `X-API-Key`, Value = `MOTOR_API_KEY` do `.env` |
| `Agenda no Zap - token do webhook` | Header Auth | Name `X-Webhook-Token`, Value = `WEBHOOK_TOKEN` do `.env` |

### 4.8 Importar e publicar os fluxos

1. Crie um fluxo **novo e vazio** (Create workflow), clique em **⋯ → Import from file** e importe `n8n/workflow-alerta-erro.json`. Confira as credenciais e clique em **Publish**.
2. Em outro fluxo **novo e vazio**, importe `n8n/workflow-lembretes.json` e confira a credencial de cada nó.
3. No fluxo **Lembretes**, abra **⋯ → Settings**: em **Error Workflow** escolha "Agenda no Zap - Alerta de erro" e em **Timezone** escolha `America/Sao_Paulo`. Salve.
4. Clique em **Publish** no fluxo Lembretes.

### 4.9 Testar

```bash
# disparo imediato (lembretes + resumo se for o horário)
python scripts/disparar.py

# resumo do dia agora, mesmo fora do horário
python scripts/disparar.py --resumo --forcar

# ver o que foi enviado e os erros registrados (espere uns 30 s depois do disparo)
python scripts/disparar.py --historico
```

Depois de mudar o código do motor, recrie o container com `docker compose up -d --build motor`.

### Ajustando as regras

Edite `config/regras.yaml` (por exemplo `lembretes_minutos: [30, 5]`). O motor relê o arquivo a cada ciclo, então a mudança vale sem reiniciar nada. Se o YAML ficar inválido, o motor responde erro `config_invalida` com a explicação, o n8n falha e o fluxo de erro avisa.

---

## 5. Resultado funcionando

**Mensagens que chegam no WhatsApp:**

```
*IMPORTANTE*
*Em 15 min:* Reunião TCC com orientadora
Horário: 14:00 (qui, 04/12)
Local: UniSenac
Link: https://meet.google.com/abc-defg-hij
```

```
*Agenda de hoje · Google* (qui, 04/12)
• 09:00 Aula de Redes
• 14:00 Reunião TCC com orientadora *(importante)*
```

```
*Agenda de hoje · iCloud* (qui, 04/12)
• Dia todo Aniversário da Ana
• 16:30 Dentista
```

```
⚠️ *Problema no iCloud:* login recusado pelo iCloud (confira o e-mail e a senha de app).
Os lembretes do Google continuam normais.
```

```
⚠️ *Agenda no Zap falhou*
Nó: Processar no motor Python
Erro: The service refused the connection - perhaps it is offline
Execução: 7
```

**Resumo do dia recebido no WhatsApp** (um por agenda, com o evento importante destacado):

![Resumo do dia no WhatsApp](docs/img/whatsapp.png)

**Resiliência na prática**: com o motor desligado, o nó falha (vermelho), o n8n tenta 3 vezes e o fluxo de erro manda o alerta acima:

![Execução com o motor fora do ar](docs/img/resiliencia-motor-fora.png)

**Histórico gravado pelo motor** (`python scripts/disparar.py --historico`):

```json
{
  "enviadas": [
    { "chave": "lembrete|ev-tcc|2026-12-04T14:00:00-03:00|15", "tipo": "lembrete", "enviado_em": "2026-12-04T16:45:02+00:00" }
  ],
  "erros": [
    { "origem": "n8n: Agenda no Zap - Lembretes", "no": "Falha no envio do WhatsApp", "mensagem": "Falha ao enviar no WhatsApp: 422 - Session status is not as expected" }
  ]
}
```

---

## 6. Melhorias futuras

1. **Responder pelo WhatsApp**: comandos como "adiar 10 min" ou "agenda de amanhã", usando a API oficial do WhatsApp (Meta Cloud API) com webhook de entrada.
2. **Mais destinatários**: escolher no YAML quem recebe o aviso de cada agenda (ex.: agenda da faculdade para o grupo do TCC).
3. **Resumo inteligente com IA**: usar um LLM (via OpenRouter) para montar o resumo do dia com tempo de deslocamento e sugestões de preparação para cada compromisso.

---

## Problemas comuns na instalação

| Sintoma | Causa e solução |
|---|---|
| `disparar.py` responde 404 "webhook not registered" | Os fluxos foram criados em outro n8n. Confira se a **Production URL** do nó Webhook começa com `http://localhost:5678` (e não `...n8n.cloud`). |
| Os dois fluxos ficaram misturados num só | Importe cada arquivo em um fluxo **novo e vazio** (Create workflow → ⋯ → Import from file). |
| Error Workflow aparece cinza nas Settings | Publique primeiro o fluxo "Alerta de erro" e recarregue a página. |
| Google: "Unable to sign without access token" | A credencial não foi conectada. Clique em **Sign in with Google** até aparecer "Account connected". |
| Google: "Unauthorized" na janelinha do login | Você está no n8n por `127.0.0.1`. Use `localhost:5678`, o mesmo endereço da Redirect URL. |
| Google: "403 Forbidden", "API has not been used in project" | Ative a **Google Calendar API** no **mesmo projeto** do Client ID e espere alguns minutos. |
| WAHA: `Session "default" does not exist` | O nome da sessão na credencial está diferente do painel do WAHA. |
| WAHA: `No LID for user` | O `chatId` está errado: tire o 9 do número ou use o identificador `@lid`. |

## Limitações conhecidas

- **Entrega "pelo menos uma vez"**: se o WhatsApp aceitar a mensagem mas o motor cair antes da confirmação, o aviso pode chegar duas vezes. Preferi isso a correr o risco de perder um lembrete.
- O WAHA não é a API oficial da Meta: ele usa o mesmo protocolo do WhatsApp Web. Para um volume pequeno de mensagens para o próprio número o risco é baixo, mas um uso comercial deveria usar a WhatsApp Cloud API oficial.
- **Notificação:** mensagens para o seu próprio número caem no chat "Você" e podem chegar **sem tocar notificação**, porque o WhatsApp entende que foi você quem mandou. Se precisar do alerta sonoro, use um segundo número (ex.: WhatsApp Business num chip extra) para conectar no WAHA e mande para o seu número principal.
- Se o celular ficar muito tempo sem internet, a sessão pode cair; o WAHA responde 422, o n8n registra o erro e é só ler o QR Code de novo no painel.

## Segurança (resumo)

- Nenhum segredo no código: `.env` (no `.gitignore`) e credenciais criptografadas no n8n.
- Fluxos exportados **sem** senhas (só o nome da credencial).
- API do motor protegida por chave de 32+ caracteres, comparada em tempo constante (`hmac.compare_digest`).
- Webhook protegido por token no header.
- iCloud com **senha de app** (não a senha do Apple ID), só por HTTPS; a mensagem de erro nunca inclui a senha nem a URL.
- Validação de todo JSON recebido (tipos, tamanhos, limite de 1 MB e de 500 eventos).
- SQL só com parâmetros (`?`), sem concatenação.
- `yaml.safe_load` em vez de `yaml.load`.
- Portas publicadas só em `127.0.0.1`; container do motor roda sem root.
- Erros internos são logados no servidor e não vazam para quem chamou.
- Cabeçalhos `X-Content-Type-Options` e `Cache-Control: no-store` em todas as respostas.
- Histórico apagado automaticamente após 30 dias, porque títulos de eventos são dados pessoais (LGPD).

---

Feito por **Luísa Rabassa** · Análise e Desenvolvimento de Sistemas · UniSenac Pelotas
