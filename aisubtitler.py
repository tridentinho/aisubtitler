#!/usr/bin/env python3
"""
aisubtitler - Incremental SRT translator with LLM context awareness.
Translates EN → PT-BR maintaining subtitle timings and scene context.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import json
import urllib.request
import urllib.error
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional

# ── Config ────────────────────────────────────────────────────────────────────

CHUNK_SIZE = 15       # subtitles per translation request
CONTEXT_BACK = 2      # previous chunks kept as context (read-only)
TARGET_LANG = "pt-BR"
SOURCE_LANG = "English"

PROVIDERS = {
    "ollama": {
        "url": "http://localhost:11434/api/chat",
        "default_model": "qwen2.5:3b",
    },
    "openai": {
        "url": "https://api.openai.com/v1/chat/completions",
        "default_model": "gpt-4o-mini",
    },
    "claude": {
        "url": "https://api.anthropic.com/v1/messages",
        "default_model": "claude-sonnet-4-6",
    },
}

# Pricing in USD per 1M tokens (input / output)
MODEL_PRICING: dict[str, dict[str, float]] = {
    "gpt-4o":              {"input": 2.50,  "output": 10.00},
    "gpt-4o-mini":         {"input": 0.15,  "output": 0.60},
    "gpt-4.1":             {"input": 2.00,  "output": 8.00},
    "gpt-4.1-mini":        {"input": 0.40,  "output": 1.60},
    "gpt-4-turbo":         {"input": 10.00, "output": 30.00},
    "gpt-4":               {"input": 30.00, "output": 60.00},
    "claude-opus-4-7":                {"input": 15.00, "output": 75.00},
    "claude-sonnet-4-6":              {"input": 3.00,  "output": 15.00},
    "claude-haiku-4-5":               {"input": 0.80,  "output": 4.00},
    "claude-haiku-4-5-20251001":      {"input": 0.80,  "output": 4.00},
}

# ── Environment / key helpers ─────────────────────────────────────────────────

def load_dotenv() -> None:
    """Load key=value pairs from .env into os.environ (never overrides existing vars)."""
    env_path = Path(".env")
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key not in os.environ:
            os.environ[key] = value


def resolve_api_key(provider: str, explicit_key: Optional[str]) -> Optional[str]:
    if explicit_key:
        return explicit_key
    env_map = {"openai": "OPENAI_API_KEY", "claude": "ANTHROPIC_API_KEY"}
    var = env_map.get(provider)
    return os.environ.get(var) if var else None


def estimate_cost(
    subtitles: list,
    model: str,
    chunk_size: int,
    context_back: int,
) -> dict:
    """Rough token + cost estimate before translation starts."""
    num_chunks = max(1, (len(subtitles) + chunk_size - 1) // chunk_size)
    total_chars = sum(len(s.text()) for s in subtitles)
    avg_chars = total_chars / max(1, len(subtitles))

    # Per chunk: fixed prompt template + context subs + current subs (4 chars ≈ 1 token)
    template_tokens = 200
    ctx_tokens = int(context_back * chunk_size * avg_chars / 4)
    cur_tokens = int(chunk_size * avg_chars / 4)
    input_tokens = num_chunks * (template_tokens + ctx_tokens + cur_tokens)
    output_tokens = int(total_chars / 4 * 1.2)  # translations ≈ same length + 20% buffer

    pricing = MODEL_PRICING.get(model)
    total_usd = None
    if pricing:
        total_usd = (
            input_tokens / 1_000_000 * pricing["input"]
            + output_tokens / 1_000_000 * pricing["output"]
        )
    return {"input_tokens": input_tokens, "output_tokens": output_tokens, "total_usd": total_usd}


def confirm_cost(provider: str, model: str, subtitles: list, chunk_size: int, context_back: int) -> None:
    """Print cost estimate and exit if the user declines."""
    est = estimate_cost(subtitles, model, chunk_size, context_back)
    print(f"\nEstimated tokens : ~{est['input_tokens']:,} input  /  ~{est['output_tokens']:,} output")
    if est["total_usd"] is not None:
        print(f"Estimated cost   : ~${est['total_usd']:.4f} USD")
    elif provider == "ollama":
        print("Estimated cost   : free (local model)")
    else:
        print(f"Estimated cost   : unknown — no pricing data for '{model}'")

    try:
        answer = input("\nProceed with translation? [Y/n]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\nAborted.")
        sys.exit(0)
    if answer not in ("", "y", "yes"):
        print("Aborted.")
        sys.exit(0)
    print()


# ── SRT parsing ───────────────────────────────────────────────────────────────

@dataclass
class Subtitle:
    index: int
    timestamp: str
    lines: list[str]

    def text(self) -> str:
        return " ".join(self.lines)

    def render(self, override_text: Optional[str] = None) -> str:
        body = override_text if override_text is not None else "\n".join(self.lines)
        return f"{self.index}\n{self.timestamp}\n{body}"


def parse_srt(path: Path) -> list[Subtitle]:
    content = path.read_text(encoding="utf-8-sig")
    blocks = re.split(r"\n\s*\n", content.strip())
    subtitles = []
    for block in blocks:
        lines = block.strip().splitlines()
        if len(lines) < 3:
            continue
        try:
            idx = int(lines[0].strip())
        except ValueError:
            continue
        timestamp = lines[1].strip()
        text_lines = [l.strip() for l in lines[2:] if l.strip()]
        subtitles.append(Subtitle(index=idx, timestamp=timestamp, lines=text_lines))
    return subtitles


def chunks(lst: list, size: int) -> Iterator[list]:
    for i in range(0, len(lst), size):
        yield lst[i : i + size]


# ── LLM providers ─────────────────────────────────────────────────────────────

def _post_json(url: str, payload: dict, headers: dict) -> dict:
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        raise RuntimeError(f"HTTP {e.code}: {body}") from e


def _ollama_translate(model: str, prompt: str) -> str:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
    }
    resp = _post_json(
        PROVIDERS["ollama"]["url"],
        payload,
        {"Content-Type": "application/json"},
    )
    return resp["message"]["content"].strip()


def _openai_translate(model: str, api_key: str, prompt: str) -> str:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,
    }
    resp = _post_json(
        PROVIDERS["openai"]["url"],
        payload,
        {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    return resp["choices"][0]["message"]["content"].strip()


def _claude_translate(model: str, api_key: str, prompt: str) -> str:
    payload = {
        "model": model,
        "max_tokens": 4096,
        "messages": [{"role": "user", "content": prompt}],
    }
    resp = _post_json(
        PROVIDERS["claude"]["url"],
        payload,
        {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
    )
    return resp["content"][0]["text"].strip()


def translate_chunk(
    provider: str,
    model: str,
    api_key: Optional[str],
    context_subs: list[Subtitle],
    current_subs: list[Subtitle],
) -> list[str]:
    """Returns translated text lines (one per subtitle in current_subs)."""

    context_block = ""
    if context_subs:
        ctx_lines = [f"#{s.index}: {s.text()}" for s in context_subs]
        context_block = (
            "Previous context (DO NOT translate these — for scene coherence only):\n"
            + "\n".join(ctx_lines)
            + "\n\n"
        )

    current_lines = "\n".join(
        f"#{s.index}: {s.text()}" for s in current_subs
    )

    indices = [str(s.index) for s in current_subs]
    example_fmt = "\n".join(f"#{i}: <translated text here>" for i in indices)

    prompt = f"""\
You are a professional subtitle translator. Translate the {SOURCE_LANG} subtitles below to {TARGET_LANG}.

Rules:
- Natural, colloquial Brazilian Portuguese.
- Keep each subtitle concise and readable on screen.
- Output EXACTLY {len(current_subs)} lines, one per subtitle, using the format: #<index>: <translation>
- Do NOT skip, merge, or add entries.
- Do NOT include any explanation, notes, or extra text.

{context_block}Subtitles to translate:
{current_lines}

Output (follow this format exactly):
{example_fmt}
"""

    if provider == "ollama":
        raw = _ollama_translate(model, prompt)
    elif provider == "openai":
        if not api_key:
            raise RuntimeError("OpenAI API key required (--api-key)")
        raw = _openai_translate(model, api_key, prompt)
    elif provider == "claude":
        if not api_key:
            raise RuntimeError("Anthropic API key required (--api-key)")
        raw = _claude_translate(model, api_key, prompt)
    else:
        raise RuntimeError(f"Unknown provider: {provider}")

    # Parse #index: text format
    index_map: dict[int, str] = {}
    for line in raw.splitlines():
        m = re.match(r"^#(\d+):\s*(.+)$", line.strip())
        if m:
            index_map[int(m.group(1))] = m.group(2).strip()

    # Build result in original order; fall back to source text if missing
    translations = []
    for sub in current_subs:
        translations.append(index_map.get(sub.index, sub.text()))

    return translations


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Translate SRT subtitles incrementally using an LLM."
    )
    parser.add_argument("input", help="Input .srt file")
    parser.add_argument(
        "-o", "--output", help="Output .srt file (default: input_ptbr.srt)"
    )
    parser.add_argument(
        "--provider",
        choices=["ollama", "openai", "claude"],
        default="ollama",
        help="LLM provider (default: ollama)",
    )
    parser.add_argument(
        "--model",
        help="Model name (default: provider's default)",
    )
    parser.add_argument(
        "--api-key",
        help="API key for OpenAI or Claude",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=CHUNK_SIZE,
        help=f"Subtitles per chunk (default: {CHUNK_SIZE})",
    )
    parser.add_argument(
        "--context-back",
        type=int,
        default=CONTEXT_BACK,
        help=f"Previous chunks kept as context (default: {CONTEXT_BACK})",
    )
    args = parser.parse_args()

    load_dotenv()
    api_key = resolve_api_key(args.provider, args.api_key)

    input_path = Path(args.input)
    if not input_path.exists():
        sys.exit(f"Error: file not found: {args.input}")

    output_path = Path(args.output) if args.output else input_path.with_stem(
        input_path.stem + "_ptbr"
    )
    model = args.model or PROVIDERS[args.provider]["default_model"]

    print(f"Provider : {args.provider} / {model}")
    print(f"Input    : {input_path}")
    print(f"Output   : {output_path}")

    subtitles = parse_srt(input_path)
    total = len(subtitles)
    print(f"Subtitles: {total}")

    confirm_cost(args.provider, model, subtitles, args.chunk_size, args.context_back)

    all_chunks = list(chunks(subtitles, args.chunk_size))
    total_chunks = len(all_chunks)

    # Clear / create output file
    output_path.write_text("", encoding="utf-8")

    translated_chunks: list[list[Subtitle]] = []

    for chunk_idx, current_subs in enumerate(all_chunks):
        print(
            f"\n[{chunk_idx + 1}/{total_chunks}] Translating subtitles "
            f"{current_subs[0].index}–{current_subs[-1].index}...",
            end=" ",
            flush=True,
        )

        # Gather context from previous translated chunks
        context_start = max(0, len(translated_chunks) - args.context_back)
        context_subs: list[Subtitle] = []
        for prev_chunk in translated_chunks[context_start:]:
            context_subs.extend(prev_chunk)

        try:
            translations = translate_chunk(
                provider=args.provider,
                model=model,
                api_key=api_key,
                context_subs=context_subs,
                current_subs=current_subs,
            )
        except Exception as e:
            print(f"FAILED — {e}")
            print("  Keeping original text for this chunk.")
            translations = [s.text() for s in current_subs]

        # Build translated subtitle objects for context tracking
        translated_subs = [
            Subtitle(index=s.index, timestamp=s.timestamp, lines=[t])
            for s, t in zip(current_subs, translations)
        ]
        translated_chunks.append(translated_subs)

        # Append ONLY current chunk to output file (incremental)
        with output_path.open("a", encoding="utf-8") as f:
            for sub in translated_subs:
                f.write(sub.render() + "\n\n")

        print("done")

    print(f"\nTranslation complete → {output_path}")


if __name__ == "__main__":
    main()
