import os
from functools import lru_cache
from google import genai
from google.genai import types

_MODEL = "gemini-2.5-flash"
# ~1M-token context; keep a safety margin (roughly 4 chars per token)
_MAX_TRANSCRIPT_CHARS = 2_500_000

_PROMPT_TEMPLATE = """\
You are an expert content analyst specializing in YouTube video summaries.
Below is a transcript with [MM:SS] timestamps. Produce a professional, well-structured summary.

Use exactly this structure:

## Overview
2–3 sentences describing the video's main theme, purpose, and who it's for.

## Key Topics
For each major section use this format:
### [MM:SS] — Section Title
- Key idea or argument
- Supporting detail or example
- Additional point (if relevant)

## Key Takeaways
3–5 concise bullet points with the most actionable or important insights from the whole video.

Rules:
- Match the summary language to the transcript language.
- Be concise but substantive — no filler phrases.
- Timestamps must come from the transcript, not invented.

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


def generate_summary(transcript_text: str) -> str:
    """Sends a timestamped transcript to Gemini and returns a structured Markdown summary."""
    client = _get_client()
    prompt = _PROMPT_TEMPLATE.format(transcript=transcript_text)
    response = client.models.generate_content(model=_MODEL, contents=prompt)
    return response.text


def compare_videos(videos: list[dict]) -> str:
    """Generates a structured comparative report for multiple videos.

    videos: list of {"title": str, "channel": str, "transcript": str}
    """
    client = _get_client()

    video_blocks = "\n\n".join(
        f"### Video {i + 1}: {v['title']} — {v['channel']}\n{v['transcript']}"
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
        "- Match the report language to the transcripts' language.\n"
        "- Be specific — quote timestamps and attribute claims to the correct video.\n"
        "- No filler. Every sentence must add information.\n\n"
        f"Transcripts:\n{video_blocks}"
    )

    response = client.models.generate_content(model=_MODEL, contents=prompt)
    return response.text


def chat_with_video(transcript_text: str, history: list[dict]) -> str:
    """Answers the latest question in history using the video transcript as context.

    history: list of {"role": "user"|"assistant", "content": str} dicts,
             with the most recent user message last.

    The transcript is sent as the system instruction, so every request shares an
    identical prefix (which lets Gemini's implicit caching reuse it). Extremely
    long transcripts are truncated to stay within the context window.
    """
    client = _get_client()

    if len(transcript_text) > _MAX_TRANSCRIPT_CHARS:
        transcript_text = (
            transcript_text[:_MAX_TRANSCRIPT_CHARS]
            + "\n[... transcript truncated because it is too long ...]"
        )

    system_instruction = (
        "You are a helpful assistant answering questions about a YouTube video. "
        "Base your answers solely on the transcript below. "
        "Reference specific timestamps when relevant. "
        "If the answer is not in the transcript, say so clearly.\n\n"
        f"Transcript:\n{transcript_text}"
    )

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
