import pytest

from sn123_mantis_miner.payload.upload_r2 import validate_r2_public_url


def test_valid_r2_dev_url():
    validate_r2_public_url("https://abc.r2.dev/hotkey123", "hotkey123")


def test_valid_r2_cloudflarestorage_url():
    validate_r2_public_url("https://abc.r2.cloudflarestorage.com/hotkey123", "hotkey123")


@pytest.mark.parametrize(
    "url",
    [
        "http://abc.r2.dev/hotkey123",
        "https://abc.example.com/hotkey123",
        "https://abc.r2.dev/folder/hotkey123",
        "https://abc.r2.dev/hotkey123/extra",
        "https://abc.r2.dev/not_hotkey",
        "https://abc.r2.dev/",
    ],
)
def test_invalid_r2_urls(url):
    with pytest.raises(ValueError):
        validate_r2_public_url(url, "hotkey123")
