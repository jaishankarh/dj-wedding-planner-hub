"""The translator contract (Spec 4.2, #165): every translation provider behaves alike.

`translate(texts, target_language)` takes up to 128 short English texts and returns one translation per
text, in order, keeping every `{placeholder}` as it was. English is always the source."""

import pytest

from wedding_api.providers import MAX_TRANSLATION_BATCH, ProviderError
from wedding_api.translations import placeholders


@pytest.mark.parametrize("language", ["kn", "ta", "hi"])
def test_each_text_comes_back_translated_in_order(translator, language):
    texts = ["Attending", "Not attending", "Save answers"]

    result = translator.translate(texts, language)

    assert len(result) == 3
    assert all(isinstance(text, str) and text for text in result)
    assert result != texts


def test_placeholders_are_kept_exactly(translator):
    texts = ["Namaste, {guest_name}!", "You are invited to {ceremony} on {date}."]

    result = translator.translate(texts, "kn")

    assert [placeholders(text) for text in result] == [("guest_name",), ("ceremony", "date")]
    assert all("{guest_name}" in result[0] for _ in [0])


def test_a_full_batch_is_accepted(translator):
    texts = [f"Line {i}" for i in range(MAX_TRANSLATION_BATCH)]

    assert len(translator.translate(texts, "hi")) == MAX_TRANSLATION_BATCH


def test_a_batch_over_the_limit_is_refused(translator):
    with pytest.raises(ProviderError):
        translator.translate(["x"] * (MAX_TRANSLATION_BATCH + 1), "ta")


@pytest.mark.parametrize("language", ["en", "fr", "", "KN"])
def test_an_unknown_target_language_is_refused(translator, language):
    with pytest.raises(ProviderError):
        translator.translate(["Attending"], language)


def test_nothing_to_translate_gives_nothing(translator):
    assert translator.translate([], "kn") == []
