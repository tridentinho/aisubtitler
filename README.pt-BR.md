# aisubtitler

> Tradutor incremental de legendas SRT com LLMs — traduza legendas completas de filmes com consciência de contexto de cena, estimativa de custo e zero dependências externas.

[🇺🇸 Read in English](README.md)

---

## O que faz

`aisubtitler` é uma ferramenta de linha de comando que traduz arquivos `.srt` de legendas usando modelos de linguagem (LLMs). O projeto surgiu para resolver um problema real: ferramentas de tradução existentes ou ignoram o contexto narrativo (gerando resultados robóticos) ou dependem de serviços de terceiros sem transparência de custo.

Decisões de design principais:

- **Saída incremental** — os resultados são gravados no disco a cada bloco processado, então você tem um arquivo parcial utilizável mesmo que o processo seja interrompido.
- **Janela de contexto** — cada requisição de tradução inclui os blocos anteriores como contexto somente leitura, dando ao modelo consciência suficiente de cena para manter nomes de personagens, tom e expressões idiomáticas consistentes ao longo do filme.
- **Estimativa de custo antes de confirmar** — para provedores pagos, a ferramenta estima tokens de entrada/saída e mostra o custo esperado em USD antes de fazer qualquer chamada de API.
- **Sem dependências externas** — Python puro (stdlib). Não requer `pip install`.

---

## Provedores suportados

| Provedor | Modelos | Custo | Requisito |
|---|---|---|---|
| **Ollama** | Qualquer modelo local (padrão: `qwen2.5:3b`) | Grátis | Ollama rodando localmente |
| **OpenAI** | `gpt-4o-mini` (padrão), `gpt-4o`, `gpt-4.1`, etc. | Por token | `OPENAI_API_KEY` |
| **Claude** | `claude-sonnet-4-6` (padrão), Opus, Haiku | Por token | `ANTHROPIC_API_KEY` |

---

## Início rápido

**Requisitos:** Python 3.9+

```bash
# Clone o repositório
git clone https://github.com/tridentinho/aisubtitler.git
cd aisubtitler

# Rode com Ollama local (sem chave de API)
python aisubtitler.py filme.srt

# Rode com OpenAI
python aisubtitler.py filme.srt --provider openai

# Rode com Claude
python aisubtitler.py filme.srt --provider claude
```

---

## Configuração da chave de API

Configure sua chave via variável de ambiente ou arquivo `.env` — sem precisar passar como flag toda vez.

**Opção 1 — arquivo `.env`** (recomendado, nunca commite esse arquivo):

```env
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
```

**Opção 2 — variável de ambiente no shell:**

```bash
export OPENAI_API_KEY=sk-...
python aisubtitler.py filme.srt --provider openai
```

**Opção 3 — flag inline:**

```bash
python aisubtitler.py filme.srt --provider openai --api-key sk-...
```

Prioridade: flag `--api-key` > variável de ambiente > arquivo `.env`.

---

## Uso

```
python aisubtitler.py <arquivo.srt> [opções]
```

| Flag | Padrão | Descrição |
|---|---|---|
| `-o`, `--output` | `<arquivo>_ptbr.srt` | Caminho do arquivo de saída |
| `--provider` | `ollama` | Provedor LLM: `ollama`, `openai`, `claude` |
| `--model` | padrão do provedor | Nome do modelo a usar |
| `--api-key` | via env / `.env` | Chave de API para OpenAI ou Claude |
| `--chunk-size` | `15` | Legendas traduzidas por requisição |
| `--context-back` | `2` | Blocos anteriores mantidos como contexto de cena |

### Exemplos

```bash
# Traduzir com Ollama usando um modelo maior
python aisubtitler.py filme.srt --model llama3.1:8b

# Traduzir com GPT-4o e salvar em caminho específico
python aisubtitler.py filme.srt --provider openai --model gpt-4o -o filme_traduzido.srt

# Usar Claude Haiku para resultados mais rápidos e baratos
python aisubtitler.py filme.srt --provider claude --model claude-haiku-4-5

# Aumentar o tamanho do bloco para menos chamadas de API
python aisubtitler.py filme.srt --provider openai --chunk-size 25
```

---

## Estimativa de custo

Antes de qualquer chamada de API, a ferramenta exibe uma estimativa:

```
Provider : openai / gpt-4o-mini
Input    : filme.srt
Output   : filme_ptbr.srt
Subtitles: 1420

Estimated tokens : ~38.400 input  /  ~8.900 output
Estimated cost   : ~$0.0112 USD

Proceed with translation? [Y/n]:
```

As estimativas de token usam a aproximação de 4 caracteres por token e levam em conta o overhead do prompt e a repetição de contexto entre os blocos. Os custos reais podem variar um pouco dependendo do tokenizador do modelo.

Para **Ollama** (modelos locais), a estimativa exibe `free (local model)` e ainda pede confirmação antes de iniciar.

---

## Como funciona

1. O arquivo `.srt` é parseado em uma lista de objetos `Subtitle` (índice, timestamp, texto).
2. As legendas são divididas em blocos de `--chunk-size` (padrão 15).
3. Para cada bloco, a ferramenta monta um prompt contendo:
   - As legendas atuais a traduzir (numeradas pelo índice original).
   - Os últimos `--context-back` blocos já traduzidos (como contexto somente leitura).
4. A resposta do LLM é parseada de volta em pares `#índice: texto` e escrita incrementalmente no arquivo de saída.
5. Se um bloco falhar (erro de rede, resposta malformada), o texto original é mantido e a tradução continua.

---

## Saída

A saída é um arquivo `.srt` válido com os mesmos timecodes do original. As legendas traduzidas mantêm seus números de índice originais, portanto o arquivo é compatível com qualquer player de mídia.

```
1
00:00:10,500 --> 00:00:13,200
Previously on Breaking Bad...

→

1
00:00:10,500 --> 00:00:13,200
Anteriormente em Breaking Bad...
```

---

## Estrutura do projeto

```
aisubtitler/
├── aisubtitler.py   # CLI em arquivo único — sem instalação necessária
├── .env             # Suas chaves de API (ignorado pelo git)
└── *.srt            # Seus arquivos de legenda
```

---

## Licença

MIT — livre para usar, modificar e distribuir.

---

*Feito com Python · Sem dependências · Funciona com qualquer arquivo SRT*
