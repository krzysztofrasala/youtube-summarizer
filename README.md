# YouTube Summarizer

An AI-powered tool that generates structured, timestamped summaries of any YouTube video — available as both a web app and a command-line tool.

Paste a link, get a clean summary broken into chapters with key takeaways, in the language you choose.

![YouTube Summarizer screenshot](docs/screenshot.png)

---

## Features

- **Timestamped chapters** — each section is anchored to the exact moment in the video
- **Structured output** — Overview, Key Topics, and Key Takeaways sections
- **Output language control** — one language for the whole output, headings included (see [Output language](#output-language))
- **Two detail levels** — *Detailed* (single pass) or *Exhaustive* (chunked, much longer notes)
- **Cloud or local AI** — Gemini, or any local model through [Ollama](#using-local-models-with-ollama)
- **Chat and comparison** — ask questions about a video, or compare 2–5 videos side by side
- **Search history** — sidebar keeps track of all previously summarized videos with thumbnails
- **Downloadable** — export any summary as a Markdown file
- **CLI mode** — run headlessly from the terminal without the web UI

---

## Tech stack

| Layer | Technology |
|---|---|
| Web UI | [Streamlit](https://streamlit.io/) |
| AI model | Google Gemini 2.5 Flash via `google-genai`, or local models via [Ollama](https://ollama.com/) |
| Transcript | `youtube-transcript-api` |
| Metadata | YouTube oEmbed API (no API key required) |

---

## Setup

### 1. Clone the repository

```bash
git clone https://github.com/your-username/youtube-summarizer.git
cd youtube-summarizer
```

### 2. Create and activate a virtual environment

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure your API key

```bash
cp .env.example .env
```

Open `.env` and replace `your_gemini_api_key_here` with your actual key.  
Get a free API key at [Google AI Studio](https://aistudio.google.com/app/apikey).

---

## Usage

### Web app

```bash
streamlit run app.py
```

Open `http://localhost:8501` in your browser, paste a YouTube URL, and click **Generate Summary**.

### Command-line

```bash
python main.py "https://www.youtube.com/watch?v=VIDEO_ID"
```

The summary is printed to stdout. Both standard (`?v=`) and short (`youtu.be/`) URLs are supported.

### Output language

Choose it under the URL field (also on the Compare tab). The whole result, including section headings, is written in a single language:

| Option | Behaviour |
|---|---|
| **Auto** (default) | Polish videos are summarized in Polish; any other language is translated to English |
| **English** | Always English |
| **Polski** | Always Polish (translates videos in other languages) |

### Level of detail

| Mode | How it works | Typical use |
|---|---|---|
| **Detailed** (default) | One pass over the whole transcript; a full overview, several bullets per section, 7–12 takeaways | Quick but thorough summary |
| **Exhaustive** | The transcript is split into ~8–10 minute chunks, each summarized separately (in parallel on Gemini), then combined with an overview and 12–18 takeaways. Roughly 2–3x more text, slower | Lectures, long talks, when you want near-complete notes |

### Using local models with Ollama

You can run everything locally instead of calling Gemini.

1. Install [Ollama](https://ollama.com/) and pull a model, e.g. `ollama pull gpt-oss:20b`.
2. Start `streamlit run app.py`. Installed models appear in the **Model** dropdown in the sidebar; pick one.
3. Summary, comparison and chat all work with the selected model.

Notes:
- Without `GOOGLE_API_KEY`, the app starts on a local model (`gpt-oss:20b` if installed). You do not need a Gemini key to use Ollama.
- Local models always summarize chunk by chunk (sequentially) because of their smaller context window, and are slower than Gemini.
- At most ~80k characters of transcript are sent in one request to a local model; longer text in chat and comparison is truncated.
- Models of about 9B parameters or more (e.g. `gpt-oss:20b`, `qwen3.5:9b`) work well; very small models (1–3B) give noticeably worse summaries.
- If Ollama runs on another address, set `OLLAMA_HOST` (default `http://localhost:11434`).

---

### Tests

```bash
pip install -r requirements-dev.txt
pytest
```

---

## Project structure

```
youtube-summarizer/
├── app.py              # Streamlit web application
├── main.py             # CLI entry point
├── src/
│   ├── __init__.py
│   ├── extractor.py    # Video ID parsing, metadata fetch, transcript download
│   ├── summarizer.py   # Prompts, language/detail modes, Gemini and Ollama dispatch
│   └── ollama_client.py # Minimal Ollama REST client
├── tests/              # pytest suite
├── .env.example        # Template — copy to .env and add your API key
└── requirements.txt
```

---

## Requirements

- Python 3.10+
- A Google Gemini API key (free tier is sufficient for personal use) — or a local [Ollama](https://ollama.com/) install instead
- The video must have captions available (auto-generated or manual); Polish and English are preferred, any other language is used as a fallback
