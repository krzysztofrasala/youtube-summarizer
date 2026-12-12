from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from youtube_transcript_api import NoTranscriptFound

from src import extractor
from src.extractor import (
    _format_timestamp,
    extract_video_id,
    get_transcript_with_timestamps,
)

VID = "dQw4w9WgXcQ"


@pytest.mark.parametrize("url", [
    f"https://www.youtube.com/watch?v={VID}",
    f"https://www.youtube.com/watch?v={VID}&t=10s",
    f"https://youtu.be/{VID}",
    f"https://youtu.be/{VID}?si=abc",
])
def test_extract_video_id_valid(url):
    assert extract_video_id(url) == VID


@pytest.mark.parametrize("url", ["", "https://example.com", "https://youtu.be/short", "v=bad!id"])
def test_extract_video_id_invalid(url):
    with pytest.raises(ValueError):
        extract_video_id(url)


def test_format_timestamp():
    assert _format_timestamp(65) == "[01:05]"
    assert _format_timestamp(3725) == "[1:02:05]"


def _fake_transcript(text, generated=False):
    t = MagicMock()
    t.is_generated = generated
    t.fetch.return_value = [SimpleNamespace(start=65.4, text=text)]
    return t


def _patch_api(transcript_list):
    api = MagicMock()
    api.list.return_value = transcript_list
    return patch.object(extractor, "YouTubeTranscriptApi", return_value=api)


def test_transcript_preferred_language():
    tl = MagicMock()
    tl.find_transcript.return_value = _fake_transcript("cześć")
    with _patch_api(tl):
        assert get_transcript_with_timestamps(VID) == "[01:05] cześć"


def test_transcript_falls_back_to_manual_before_generated():
    generated = _fake_transcript("auto", generated=True)
    manual = _fake_transcript("manual", generated=False)
    tl = MagicMock()
    tl.find_transcript.side_effect = NoTranscriptFound(VID, ["pl", "en"], tl)
    tl.__iter__.return_value = iter([generated, manual])
    with _patch_api(tl):
        assert get_transcript_with_timestamps(VID) == "[01:05] manual"


def test_transcript_none_available_raises():
    tl = MagicMock()
    tl.find_transcript.side_effect = NoTranscriptFound(VID, ["pl", "en"], tl)
    tl.__iter__.return_value = iter([])
    with _patch_api(tl), pytest.raises(RuntimeError):
        get_transcript_with_timestamps(VID)
