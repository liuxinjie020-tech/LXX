import pytest
from dailypm.llm import OpenAICompatibleModel


def test_vision_requires_explicit_vision_model():
    model=object.__new__(OpenAICompatibleModel); model.vision_model=None; model.supports_vision=False
    with pytest.raises(RuntimeError): model.extract("",b"fake")


def test_image_size_and_mime_are_checked_before_provider_call():
    model=object.__new__(OpenAICompatibleModel); model.vision_model="vision"; model.supports_vision=True; model.model="text"
    with pytest.raises(ValueError): model.extract("",b"x", "application/octet-stream")
    with pytest.raises(ValueError): model.extract("",b"x"*10_000_001, "image/jpeg")
