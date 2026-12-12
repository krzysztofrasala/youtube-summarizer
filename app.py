import os
import html
import streamlit as st
from datetime import datetime
from dotenv import load_dotenv
from src.extractor import extract_video_id, get_transcript_with_timestamps, get_video_metadata
from src import ollama_client
from src.summarizer import (
    GEMINI,
    DETAIL_EXHAUSTIVE,
    DETAIL_STANDARD,
    LANGUAGE_AUTO,
    LANGUAGE_EN,
    LANGUAGE_PL,
    chat_with_video,
    compare_videos,
    generate_summary,
    ollama_model_id,
)

load_dotenv()

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

html, body, [class*="css"] {
    font-family: 'Inter', sans-serif;
}

/* Hero banner */
.hero {
    background: linear-gradient(135deg, #FF0000 0%, #B00000 100%);
    border-radius: 16px;
    padding: 2.5rem 2rem;
    text-align: center;
    color: white;
    margin-bottom: 2rem;
    box-shadow: 0 6px 28px rgba(200, 0, 0, 0.22);
}
.hero h1 {
    font-size: 2.6rem;
    font-weight: 700;
    letter-spacing: -0.03em;
    margin: 0 0 0.4rem 0;
}
.hero p {
    font-size: 1.05rem;
    opacity: 0.88;
    margin: 0;
}

/* Video metadata card */
.video-meta .v-title {
    font-size: 1.2rem;
    font-weight: 600;
    color: #1a1a1a;
    margin-bottom: 0.2rem;
}
.video-meta .v-channel {
    font-size: 0.88rem;
    color: #6c757d;
}

/* Sidebar history item */
.hist-title {
    font-size: 0.82rem;
    font-weight: 600;
    color: #1a1a1a;
    line-height: 1.3;
    margin-bottom: 2px;
}
.hist-time {
    font-size: 0.75rem;
    color: #888;
    margin-bottom: 6px;
}

/* Primary button */
div[data-testid="stButton"] > button[kind="primary"] {
    background: #FF0000 !important;
    border: none !important;
    border-radius: 10px !important;
    font-weight: 600 !important;
    font-size: 1rem !important;
    padding: 0.65rem 1.5rem !important;
    transition: background 0.2s, transform 0.1s !important;
}
div[data-testid="stButton"] > button[kind="primary"]:hover {
    background: #CC0000 !important;
    transform: translateY(-1px) !important;
}

/* Download button */
div[data-testid="stDownloadButton"] > button {
    background: transparent !important;
    border: 2px solid #FF0000 !important;
    color: #FF0000 !important;
    border-radius: 8px !important;
    font-weight: 500 !important;
    transition: background 0.2s, color 0.2s !important;
}
div[data-testid="stDownloadButton"] > button:hover {
    background: #FF0000 !important;
    color: white !important;
}
</style>
"""


def _truncate(text: str, max_len: int) -> str:
    return text if len(text) <= max_len else text[: max_len - 1] + "…"


_DETAIL_LABELS = {
    DETAIL_STANDARD: "Detailed",
    DETAIL_EXHAUSTIVE: "Exhaustive (much longer, slower — notes every few minutes)",
}

_LANGUAGE_LABELS = {
    LANGUAGE_AUTO: "Auto (Polish stays Polish, other → English)",
    LANGUAGE_EN: "English",
    LANGUAGE_PL: "Polski",
}


def run_web_app():
    st.set_page_config(
        page_title="YouTube Summarizer",
        page_icon="🎬",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(CSS, unsafe_allow_html=True)

    if "history" not in st.session_state:
        st.session_state.history = []
    if "current_summary" not in st.session_state:
        st.session_state.current_summary = None

    # ── Sidebar: model + history ──────────────────────────────────────────────
    with st.sidebar:
        st.markdown("## Model")
        local_models = ollama_client.list_models()
        model_options = [GEMINI] + [ollama_model_id(m) for m in local_models]
        if not os.getenv("GOOGLE_API_KEY") and local_models:
            default_index = 1  # no Gemini key: start on the first local model
        else:
            default_index = 0
        if "gpt-oss:20b" in local_models and not os.getenv("GOOGLE_API_KEY"):
            default_index = model_options.index(ollama_model_id("gpt-oss:20b"))
        model = st.selectbox(
            "Model",
            options=model_options,
            index=default_index,
            format_func=lambda m: "Gemini 2.5 Flash (cloud)" if m == GEMINI else f"Ollama · {m[len('ollama:'):]} (local)",
            label_visibility="collapsed",
        )
        if not local_models:
            st.caption("Ollama not detected — start it to use local models.")
        elif model != GEMINI:
            st.caption("Local models are slower and always summarize chunk by chunk.")
        st.divider()

        st.markdown("## History")
        if not st.session_state.history:
            st.info("No videos summarized yet.")
        else:
            for i, item in enumerate(reversed(st.session_state.history)):
                original_idx = len(st.session_state.history) - 1 - i
                st.image(item["thumbnail"], width="stretch")
                st.markdown(
                    f'<div class="hist-title">{html.escape(_truncate(item["title"], 52))}</div>'
                    f'<div class="hist-time">{html.escape(item["channel"])} · {html.escape(item["time"])}</div>',
                    unsafe_allow_html=True,
                )
                if st.button("View summary", key=f"hist_{original_idx}"):
                    st.session_state.current_summary = item
                st.divider()

    # ── Hero ──────────────────────────────────────────────────────────────────
    st.markdown(
        """
        <div class="hero">
            <h1>🎬 YouTube Summarizer</h1>
            <p>Paste any YouTube link — get an AI-powered summary with timestamps in seconds.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab_summarize, tab_compare = st.tabs(["📄 Summarize", "⚖️ Compare Videos"])

    # ── Tab: Summarize ────────────────────────────────────────────────────────
    with tab_summarize:
        video_url = st.text_input(
            "YouTube URL",
            placeholder="https://www.youtube.com/watch?v=...",
            label_visibility="collapsed",
        )
        language = st.radio(
            "Output language",
            options=[LANGUAGE_AUTO, LANGUAGE_EN, LANGUAGE_PL],
            format_func=_LANGUAGE_LABELS.get,
            horizontal=True,
            key="lang_summary",
        )
        detail = st.radio(
            "Level of detail",
            options=[DETAIL_STANDARD, DETAIL_EXHAUSTIVE],
            format_func=_DETAIL_LABELS.get,
            horizontal=True,
            key="detail_summary",
        )
        submitted = st.button("Generate Summary", type="primary", use_container_width=True)

        if submitted:
            if not video_url.strip():
                st.error("Please enter a YouTube URL before clicking Generate.")
            else:
                failure = None
                with st.status("Analyzing video…", expanded=True) as status:
                    try:
                        st.write("Extracting video ID…")
                        video_id = extract_video_id(video_url)

                        st.write("Fetching video metadata…")
                        metadata = get_video_metadata(video_id)

                        st.write("Downloading transcript…")
                        transcript = get_transcript_with_timestamps(video_id)

                        st.write("Generating AI summary…")
                        summary = generate_summary(transcript, language, detail, model)

                        entry = {
                            "video_id": video_id,
                            "url": video_url,
                            "summary": summary,
                            "transcript": transcript,
                            "chat": [],
                            "time": datetime.now().strftime("%H:%M"),
                            "title": metadata["title"],
                            "channel": metadata["channel"],
                            "thumbnail": metadata["thumbnail"],
                        }
                        st.session_state.history.append(entry)
                        st.session_state.current_summary = entry
                        status.update(label="Summary ready!", state="complete")

                    except Exception as error:
                        status.update(label="Something went wrong", state="error", expanded=False)
                        failure = str(error)
                if failure:
                    st.error(failure)

        # ── Display current summary ───────────────────────────────────────────
        if st.session_state.current_summary:
            current = st.session_state.current_summary
            st.divider()

            col_thumb, col_info = st.columns([1, 3], gap="large")
            with col_thumb:
                st.image(current["thumbnail"], width="stretch")

            with col_info:
                st.markdown(
                    f'<div class="video-meta">'
                    f'<div class="v-title">{html.escape(current["title"])}</div>'
                    f'<div class="v-channel">by {html.escape(current["channel"])}</div>'
                    f"</div>",
                    unsafe_allow_html=True,
                )
                st.write("")
                st.download_button(
                    label="Download Summary (.md)",
                    data=current["summary"],
                    file_name=f"summary_{current['video_id']}.md",
                    mime="text/markdown",
                )

            st.divider()

            with st.container(border=True):
                st.markdown(current["summary"])

            # ── Chat with this video ──────────────────────────────────────────
            st.divider()
            st.markdown("### 💬 Chat with this video")

            for msg in current.get("chat", []):
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])

            if prompt := st.chat_input("Ask anything about this video…"):
                current["chat"].append({"role": "user", "content": prompt})
                with st.chat_message("user"):
                    st.markdown(prompt)
                with st.chat_message("assistant"):
                    with st.spinner("Thinking…"):
                        answer = chat_with_video(current["transcript"], current["chat"], model)
                    st.markdown(answer)
                current["chat"].append({"role": "assistant", "content": answer})

    # ── Tab: Compare Videos ───────────────────────────────────────────────────
    with tab_compare:
        st.markdown("Paste 2–5 YouTube URLs (one per line) to get a side-by-side AI analysis.")
        urls_input = st.text_area(
            "YouTube URLs",
            placeholder=(
                "https://www.youtube.com/watch?v=...\n"
                "https://www.youtube.com/watch?v=...\n"
                "https://www.youtube.com/watch?v=..."
            ),
            height=140,
            label_visibility="collapsed",
        )
        compare_language = st.radio(
            "Output language",
            options=[LANGUAGE_AUTO, LANGUAGE_EN, LANGUAGE_PL],
            format_func=_LANGUAGE_LABELS.get,
            horizontal=True,
            key="lang_compare",
        )
        compare_btn = st.button("Compare Videos", type="primary", use_container_width=True)

        if compare_btn:
            urls = [u.strip() for u in urls_input.splitlines() if u.strip()]
            if len(urls) < 2:
                st.error("Please enter at least 2 URLs to compare.")
            elif len(urls) > 5:
                st.error("Maximum 5 videos at a time.")
            else:
                failure = None
                with st.status(f"Analyzing {len(urls)} videos…", expanded=True) as status:
                    try:
                        videos = []
                        for i, url in enumerate(urls, 1):
                            st.write(f"Processing video {i}/{len(urls)}…")
                            vid_id = extract_video_id(url)
                            meta = get_video_metadata(vid_id)
                            transcript = get_transcript_with_timestamps(vid_id)
                            videos.append({
                                "title": meta["title"],
                                "channel": meta["channel"],
                                "thumbnail": meta["thumbnail"],
                                "transcript": transcript,
                            })

                        st.write("Generating comparative report…")
                        report = compare_videos(videos, compare_language, model)
                        st.session_state.comparison = {"videos": videos, "report": report}
                        status.update(label="Comparison ready!", state="complete")

                    except Exception as error:
                        status.update(label="Something went wrong", state="error", expanded=False)
                        failure = str(error)
                if failure:
                    st.error(failure)

        if st.session_state.get("comparison"):
            comp = st.session_state.comparison
            st.divider()

            thumb_cols = st.columns(len(comp["videos"]))
            for col, v in zip(thumb_cols, comp["videos"]):
                with col:
                    st.image(v["thumbnail"], width="stretch")
                    st.caption(f"**{html.escape(v['title'])}**  \n{html.escape(v['channel'])}")

            st.divider()

            with st.container(border=True):
                st.markdown(comp["report"])

            st.download_button(
                label="Download Report (.md)",
                data=comp["report"],
                file_name="comparison_report.md",
                mime="text/markdown",
            )


if __name__ == "__main__":
    run_web_app()
