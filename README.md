# aisubtitler

> Incremental SRT subtitle translator powered by LLMs — translate full movie subtitles with scene-context awareness, cost estimation, and zero external dependencies.

[🇧🇷 Leia em Português](README.pt-BR.md)

---

## What it does

`aisubtitler` is a command-line tool that translates `.srt` subtitle files using large language models. It was built to solve a real problem: existing translation tools either ignore sentence context (producing robotic results) or require expensive third-party services with no cost transparency.

Key design decisions:

- **Incremental output** — results are written to disk chunk-by-chunk, so you get a usable partial file even if the process is interrupted.
- **Context window** — each translation request includes the previous chunks as read-only context, giving the model enough scene awareness to keep character names, tone, and idioms consistent throughout the film.
- **Cost estimate before commit** — for paid providers, the tool estimates input/output tokens and shows the expected USD cost before making a single API call.
- **No external dependencies** — pure Python standard library. No pip install required.

---

## Supported providers

| Provider | Models | Cost | Requires |
|---|---|---|---|
| **Ollama** | Any local model (default: `qwen2.5:3b`) | Free | Ollama running locally |
| **OpenAI** | `gpt-4o-mini` (default), `gpt-4o`, `gpt-4.1`, etc. | Per token | `OPENAI_API_KEY` |
| **Claude** | `claude-sonnet-4-6` (default), Opus, Haiku | Per token | `ANTHROPIC_API_KEY` |

---

## Quick start

**Requirements:** Python 3.9+

```bash
# Clone
git clone https://github.com/tridentinho/aisubtitler.git
cd aisubtitler

# Run (local Ollama, no API key needed)
python aisubtitler.py movie.srt

# Run with OpenAI
python aisubtitler.py movie.srt --provider openai

# Run with Claude
python aisubtitler.py movie.srt --provider claude
```

---

## API key setup

Set your API key via environment variable or a `.env` file — no need to pass it as a flag every time.

**Option 1 — `.env` file** (recommended, never commit this file):

```env
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
```

**Option 2 — shell environment:**

```bash
export OPENAI_API_KEY=sk-...
python aisubtitler.py movie.srt --provider openai
```

**Option 3 — inline flag:**

```bash
python aisubtitler.py movie.srt --provider openai --api-key sk-...
```

Priority: `--api-key` flag > environment variable > `.env` file.

---

## Usage

```
python aisubtitler.py <input.srt> [options]
```

| Flag | Default | Description |
|---|---|---|
| `-o`, `--output` | `<input>_ptbr.srt` | Output file path |
| `--provider` | `ollama` | LLM provider: `ollama`, `openai`, `claude` |
| `--model` | provider default | Model name to use |
| `--api-key` | from env / `.env` | API key for OpenAI or Claude |
| `--chunk-size` | `15` | Subtitles translated per request |
| `--context-back` | `2` | Previous chunks kept as scene context |

### Examples

```bash
# Translate with Ollama using a larger model
python aisubtitler.py movie.srt --model llama3.1:8b

# Translate with GPT-4o and save to a specific path
python aisubtitler.py movie.srt --provider openai --model gpt-4o -o movie_translated.srt

# Use Claude Haiku for faster, cheaper results
python aisubtitler.py movie.srt --provider claude --model claude-haiku-4-5

# Increase chunk size for fewer API calls (more context per request)
python aisubtitler.py movie.srt --provider openai --chunk-size 25
```

---

## Cost estimation

Before any API call is made, the tool shows an estimate:

```
Provider : openai / gpt-4o-mini
Input    : movie.srt
Output   : movie_ptbr.srt
Subtitles: 1420

Estimated tokens : ~38,400 input  /  ~8,900 output
Estimated cost   : ~$0.0112 USD

Proceed with translation? [Y/n]:
```

Token estimates use a 4-chars-per-token approximation and account for prompt overhead and context repetition across chunks. Actual costs may vary slightly depending on model tokenizer.

For **Ollama** (local models), the estimate shows `free (local model)` and still asks for confirmation before starting.

---

## How it works

1. The `.srt` file is parsed into a list of `Subtitle` objects (index, timestamp, text).
2. Subtitles are split into chunks of `--chunk-size` (default 15).
3. For each chunk, the tool builds a prompt containing:
   - The current subtitles to translate (numbered by their original index).
   - The last `--context-back` chunks already translated (as read-only context).
4. The LLM response is parsed back into `#index: text` pairs and written incrementally to the output file.
5. If a chunk fails (network error, malformed response), the original text is kept and translation continues.

---

## Output

The output is a valid `.srt` file with the same timecodes as the original. Translated subtitles maintain their original index numbers, so the file is compatible with any media player.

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

## Project structure

```
aisubtitler/
├── aisubtitler.py   # Single-file CLI — no install needed
├── .env             # Your API keys (git-ignored)
└── *.srt            # Your subtitle files
```

---

## License

MIT — free to use, modify, and distribute.

---

*Built with Python · No dependencies · Works with any SRT file*
