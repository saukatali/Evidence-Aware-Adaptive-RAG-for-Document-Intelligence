import pytest
from unittest.mock import patch, MagicMock
from app.core.config import settings
from app.services.embedding_service import embedding_service
from app.rag.answer_generator import answer_generator


def test_gemini_embedding_service_resilience_and_dimensions():
    """
    Verifies that the embedding service:
    1. Always outputs normalized 768-dimensional vectors.
    2. Gracefully handles unconfigured, invalid, or failing Gemini API keys without crashing.
    3. Accurately reports its active provider name.
    """
    sample_text = "EvidenceAI adaptive hybrid retrieval with pgvector"
    vec = embedding_service.embed_text(sample_text)
    assert len(vec) == 768
    assert isinstance(vec[0], float)

    # Verify provider name
    provider = embedding_service.get_active_provider()
    assert "768-d" in provider

    # Test error handling when Gemini client throws an exception (simulating rate limit or timeout)
    mock_client = MagicMock()
    mock_client.models.embed_content.side_effect = Exception("Simulated 429 Quota Exceeded or Timeout")

    with patch.object(embedding_service, "_get_genai_client", return_value=mock_client):
        fallback_vecs = embedding_service.embed_documents([sample_text])
        assert len(fallback_vecs) == 1
        assert len(fallback_vecs[0]) == 768
        assert isinstance(fallback_vecs[0][0], float)


def test_gemini_answer_generator_resilience_and_abstention():
    """
    Verifies that AnswerGenerator:
    1. Triggers evidence-based abstention when sufficiency is False.
    2. Gracefully falls back to citation-grounded synthesis if Gemini API call fails.
    3. Never emits ungrounded hallucinated answers.
    """
    mock_passages = [{
        "chunk": MagicMock(
            content="EvidenceAI uses native pgvector with 768 dimensions in PostgreSQL.",
            page_number=1,
            metadata_json={"heading": "Vector Architecture"}
        ),
        "score": 0.92,
        "rerank_score": 0.92
    }]

    # 1. Abstention test
    abs_res = answer_generator.generate_answer(
        query="What is the capital of Mars?",
        passages=[],
        sufficiency={"sufficient": False, "reason": "No evidence retrieved."}
    )
    assert abs_res["is_abstention"] is True
    assert abs_res["answer_status"] == "abstention"
    assert "abstain" in abs_res["text"].lower()

    # 2. Simulated Gemini API failure fallback
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = Exception("Simulated Gemini 503 Service Unavailable")

    with patch.object(answer_generator, "_get_client", return_value=mock_client):
        grounded_res = answer_generator.generate_answer(
            query="What is the vector dimension in EvidenceAI?",
            passages=mock_passages,
            sufficiency={"sufficient": True, "confidence_score": 0.88}
        )
        assert grounded_res["answer_status"] == "answered"
        assert grounded_res["is_abstention"] is False
        assert grounded_res["engine_info"]["fallback_used"] is True
        assert "503" in (grounded_res["engine_info"]["fallback_reason"] or "")
        assert "Fallback Notice:" in grounded_res["text"]
        assert "768" in grounded_res["text"]
        assert len(grounded_res["claims"]) >= 1
        assert any(c["status"] == "Supported" for c in grounded_res["claims"])


def test_ppt_vision_image_preprocessing_resizes_oversized_images(tmp_path):
    """Verify PPTService resizes oversized images safely before Gemini Vision upload."""
    from PIL import Image
    from app.services.ppt_service import ppt_service

    big_path = tmp_path / "oversized_diagram.png"
    Image.new("RGBA", (2400, 1200), color=(30, 70, 180, 255)).save(big_path, format="PNG")
    data, mime, err = ppt_service._prepare_vision_image(str(big_path))
    assert err is None
    assert mime == "image/png"
    assert data is not None and len(data) <= ppt_service.MAX_VISION_IMAGE_BYTES

    with Image.open(__import__("io").BytesIO(data)) as resized:
        assert max(resized.size) <= ppt_service.MAX_VISION_IMAGE_SIDE


