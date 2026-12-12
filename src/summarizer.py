import os
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from src import ollama_client
from google import genai
from google.genai import types

_MODEL = "gemini-2.5-flash"
# ~1M-token context; keep a safety margin (roughly 4 chars per token)
_MAX_TRANSCRIPT_CHARS = 2_500_000

_MAX_OUTPUT_TOKENS = 32_000

GEMINI = "gemini"
OLLAMA_PREFIX = "ollama:"


def ollama_model_id(name: str) -> str:
    return f"{OLLAMA_PREFIX}{name}"


def _is_ollama(model: str) -> bool:
    return model.startswith(OLLAMA_PREFIX)


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n[... truncated because it is too long ...]"


DETAIL_STANDARD = "standard"
DETAIL_EXHAUSTIVE = "exhaustive"

# ~12k characters of transcript is roughly 8–10 minutes of speech
_CHUNK_CHARS = 12_000
_MAX_PARALLEL_CHUNKS = 4

LANGUAGE_AUTO = "auto"
LANGUAGE_EN = "en"
LANGUAGE_PL = "pl"

_LANGUAGE_RULES = {
    LANGUAGE_AUTO: (
        "OUTPUT LANGUAGE: If the transcript is in Polish, write in Polish. "
        "For ANY other language, translate everything into English. "
        "Write the ENTIRE output (section headings, titles, bullets) in that single language — never mix languages."
    ),
    LANGUAGE_EN: (
        "OUTPUT LANGUAGE: Write in English, translating from the transcript language if needed. "
        "Write the ENTIRE output (section headings, titles, bullets) in English — never mix languages."
    ),
    LANGUAGE_PL: (
        "OUTPUT LANGUAGE: Write in Polish, translating from the transcript language if needed. "
        "Translate the section headings too (e.g. Przegląd, Najważniejsze tematy, Kluczowe wnioski). "
        "Write the ENTIRE output in Polish — never mix languages."
    ),
}


def _language_rule(language: str) -> str:
    return _LANGUAGE_RULES.get(language, _LANGUAGE_RULES[LANGUAGE_AUTO])


_PROMPT_TEMPLATE = """\
You are an expert content analyst specializing in YouTube video summaries.
Below is a transcript with [MM:SS] timestamps. Produce a DETAILED, thorough, well-structured summary
that lets the reader fully understand the video without watching it.

Use exactly this structure (translate the headings per the language rule below):

## Overview
A full paragraph (5–8 sentences): the video's theme, purpose, speaker(s), context, who it's for,
and the overall line of argument.

## Key Topics
Cover the ENTIRE video chronologically, from start to end, without skipping parts. Create a section
every time the topic shifts (typically one per 2–5 minutes of video; a long video should have many sections).
For each section use this format:
### [MM:SS] — Section Title
- 4–8 bullets covering the arguments, explanations, reasoning steps, examples, numbers, names,
  quotes, tools, definitions and conclusions given in that part. Keep concrete specifics
  (figures, names, steps, examples) rather than vague generalities.

## Key Takeaways
7–12 bullet points with the most important and actionable insights from the whole video.

Rules:
- {language_rule}
- Be detailed and complete: do not compress or omit substantive content. Length should scale with the video.
- Timestamps must come from the transcript, not invented.
- Do not add information that is not in the transcript.

Transcript:
{transcript}"""


@lru_cache(maxsize=1)
def _get_client() -> genai.Client:
    """Returns a cached Gemini client, created once per process."""
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise ValueError(
            "GOOGLE_API_KEY not set. Add it to your .env file — see .env.example."
        )
    return genai.Client(api_key=api_key)


_CHUNK_PROMPT = """\
You are an expert note-taker producing VERY detailed, near-complete notes on one part of a YouTube video.
Below is a segment of the transcript with [MM:SS] timestamps (it is only part of the video).

Write the notes as consecutive sections, in this exact format, with NO intro, outro or other headings:

### [MM:SS] — Section Title
- 6–12 bullets. Capture every argument, explanation, reasoning step, example, anecdote, number, name,
  quote, tool, definition, comparison and conclusion mentioned. Preserve concrete specifics.
  Write full, informative sentences, not fragments.

Start a new section whenever the subject shifts (roughly every 1–3 minutes of video).

Rules:
- {language_rule}
- Cover the ENTIRE segment from first to last line; do not skip or compress anything substantive.
- Timestamps must come from the transcript, not invented.
- Do not add information that is not in the transcript.

Transcript segment:
{transcript}"""

_FRAME_PROMPT = """\
You are an expert content analyst. Below is the full transcript of a YouTube video with [MM:SS] timestamps.
The detailed section-by-section notes are produced separately; you write ONLY the framing parts.

Use exactly this structure (translate the headings per the language rule):

## Overview
Two full paragraphs (8–12 sentences total): theme, purpose, speaker(s), context, intended audience,
the overall line of argument and how the video is organised.

## Key Topics
{TOPICS}

## Key Takeaways
12–18 bullet points with the most important, specific and actionable insights from the whole video.

Rules:
- {language_rule}
- Keep the literal placeholder line {TOPICS} exactly as written, alone on its own line, under the Key Topics heading.
- Do not add information that is not in the transcript.

Transcript:
{transcript}"""


def _split_transcript(transcript_text: str, chunk_chars: int = _CHUNK_CHARS) -> list[str]:
    """Splits a transcript on line boundaries into chunks of roughly chunk_chars characters."""
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for line in transcript_text.splitlines():
        if current and size + len(line) + 1 > chunk_chars:
            chunks.append("\n".join(current))
            current, size = [], 0
        current.append(line)
        size += len(line) + 1
    if current:
        chunks.append("\n".join(current))
    return chunks


def _generate(prompt: str, model: str = GEMINI) -> str:
    if _is_ollama(model):
        return ollama_client.chat(
            model[len(OLLAMA_PREFIX):], [{"role": "user", "content": prompt}]
        )
    response = _get_client().models.generate_content(
        model=_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(max_output_tokens=_MAX_OUTPUT_TOKENS),
    )
    return response.text


def _fill(template: str, language: str, transcript: str) -> str:
    return template.replace("{language_rule}", _language_rule(language)).replace(
        "{transcript}", transcript
    )


def _generate_exhaustive_summary(transcript_text: str, language: str, model: str) -> str:
    """Summarises the video chunk by chunk for maximum detail.

    Gemini: chunks run in parallel. Ollama: sequentially (one local GPU) and the
    overview/takeaways are written from the chunk notes to fit the smaller context.
    """
    local = _is_ollama(model)
    chunks = _split_transcript(transcript_text)
    if len(chunks) == 1:
        text = _clip(transcript_text, ollama_client.MAX_INPUT_CHARS) if local else transcript_text
        return _generate(_fill(_PROMPT_TEMPLATE, language, text), model)

    chunk_prompts = [_fill(_CHUNK_PROMPT, language, chunk) for chunk in chunks]
    if local:
        topics = "\n\n".join(_generate(p, model).strip() for p in chunk_prompts)
        frame = _generate(
            _fill(_FRAME_PROMPT, language, _clip(topics, ollama_client.MAX_INPUT_CHARS)), model
        )
    else:
        with ThreadPoolExecutor(max_workers=_MAX_PARALLEL_CHUNKS) as pool:
            frame_future = pool.submit(
                _generate, _fill(_FRAME_PROMPT, language, transcript_text), model
            )
            chunk_futures = [pool.submit(_generate, p, model) for p in chunk_prompts]
            topics = "\n\n".join(f.result().strip() for f in chunk_futures)
            frame = frame_future.result()

    if "{TOPICS}" in frame:
        return frame.replace("{TOPICS}", topics)
    return f"{frame}\n\n{topics}"  # model dropped the placeholder: still return everything


def generate_summary(
    transcript_text: str,
    language: str = LANGUAGE_AUTO,
    detail: str = DETAIL_STANDARD,
    model: str = GEMINI,
) -> str:
    """Sends a timestamped transcript to Gemini and returns a detailed Markdown summary.

    language: LANGUAGE_AUTO (Polish stays Polish, everything else -> English),
              LANGUAGE_EN or LANGUAGE_PL to force the output language.
    detail:   DETAIL_STANDARD (one pass) or DETAIL_EXHAUSTIVE (chunked, far longer notes).
    """
    # Local models can't take a long transcript in one request, so they always go chunked.
    if detail == DETAIL_EXHAUSTIVE or _is_ollama(model):
        return _generate_exhaustive_summary(transcript_text, language, model)
    return _generate(_fill(_PROMPT_TEMPLATE, language, transcript_text), model)


def compare_videos(
    videos: list[dict], language: str = LANGUAGE_AUTO, model: str = GEMINI
) -> str:
    """Generates a structured comparative report for multiple videos.

    videos: list of {"title": str, "channel": str, "transcript": str}
    """
    per_video_limit = (
        ollama_client.MAX_INPUT_CHARS // len(videos) if _is_ollama(model) else None
    )
    video_blocks = "\n\n".join(
        f"### Video {i + 1}: {v['title']} — {v['channel']}\n"
        f"{_clip(v['transcript'], per_video_limit) if per_video_limit else v['transcript']}"
        for i, v in enumerate(videos)
    )

    prompt = (
        f"You are an expert analyst comparing {len(videos)} YouTube videos on a related topic.\n"
        "Below are their full transcripts. Produce a structured comparative report.\n\n"
        "Use exactly this structure:\n\n"
        "## Videos Compared\n"
        "One-sentence summary of each video's angle or thesis.\n\n"
        "## Common Ground\n"
        "Key points, facts, or arguments that appear across multiple videos.\n\n"
        "## Key Differences\n"
        "Where the videos disagree, contradict each other, or take different stances. "
        "Be specific — name which video takes which position.\n\n"
        "## Unique Insights\n"
        "Valuable points raised by only one video that the others miss.\n\n"
        "## Verdict\n"
        "Which video is best for which type of viewer, and why.\n\n"
        "Rules:\n"
        f"- {_language_rule(language)} (Translate the section headings too.)\n"
        "- Be detailed and thorough; be specific — quote timestamps and attribute claims to the correct video.\n"
        "- No filler. Every sentence must add information.\n\n"
        f"Transcripts:\n{video_blocks}"
    )

    return _generate(prompt, model)


def chat_with_video(
    transcript_text: str, history: list[dict], model: str = GEMINI
) -> str:
    """Answers the latest question in history using the video transcript as context.

    history: list of {"role": "user"|"assistant", "content": str} dicts,
             with the most recent user message last.

    The transcript is sent as the system instruction, so every request shares an
    identical prefix (which lets Gemini's implicit caching reuse it). Extremely
    long transcripts are truncated to stay within the context window.
    """
    transcript_text = _clip(
        transcript_text,
        ollama_client.MAX_INPUT_CHARS if _is_ollama(model) else _MAX_TRANSCRIPT_CHARS,
    )

    system_instruction = (
        "You are a helpful assistant answering questions about a YouTube video. "
        "Base your answers solely on the transcript below. "
        "Reference specific timestamps when relevant. "
        "If the answer is not in the transcript, say so clearly.\n\n"
        f"Transcript:\n{transcript_text}"
    )

    if _is_ollama(model):
        return ollama_client.chat(
            model[len(OLLAMA_PREFIX):],
            [{"role": "system", "content": system_instruction}]
            + [{"role": m["role"], "content": m["content"]} for m in history],
        )

    client = _get_client()
    contents = [
        {
            "role": "model" if msg["role"] == "assistant" else "user",
            "parts": [{"text": msg["content"]}],
        }
        for msg in history
    ]

    response = client.models.generate_content(
        model=_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(system_instruction=system_instruction),
    )
    return response.text
