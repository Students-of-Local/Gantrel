"""The same text filter applies before rendering any part of a public caption."""
import pytest

from smoothstone import video


@pytest.mark.parametrize("line", [
    "stone find --token synthetic-value",
    "PASS check: api_key=synthetic-value",
    "Request: print /home/private/photo.jpg",
    r"Request: print C:\Users\private\photo.jpg",
    "private@example.org",
])
def test_private_text_stays_out_of_captions(line):
    with pytest.raises(video.VideoProblem) as error:
        video.public_text(line)
    assert line not in str(error.value)


def test_display_command_has_no_folder():
    line = video.redact("stone image /home/private/input.png")
    assert video.public_text(line) == "stone image …/input.png"
