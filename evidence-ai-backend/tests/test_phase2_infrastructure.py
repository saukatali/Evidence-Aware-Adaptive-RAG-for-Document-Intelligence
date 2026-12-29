import uuid
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.redis_client import RedisService
from app.core.security import create_access_token
from app.database.connection import SessionLocal
from app.main import app
from app.models.document_chunk import DocumentChunk
from app.models.user import User
from app.rag.answer_generator import AnswerGenerator
from app.rag.semantic_retriever import semantic_retriever
from app.services.embedding_service import EmbeddingService, EmbeddingServiceError, embedding_service
from tests.auth_helpers import register_verify_and_login

client = TestClient(app)


def test_embedding_consistency_dimensions_and_metadata():
    emb_q = embedding_service.embed_query("What is ACID compliance in RDBMS?")
    emb_p = embedding_service.embed_documents(["RDBMS enforces ACID properties for transactions."], input_type="passage")[0]
    assert len(emb_q) == 768
    assert len(emb_p) == 768
    meta = embedding_service.get_metadata()
    assert meta["provider"] == "onnx"
    assert meta["dimension"] == 768
    assert meta["model"] == "Xenova/multilingual-e5-base"
    assert meta["version"] == "1.0.0"

    db = SessionLocal()
    try:
        consistency = semantic_retriever.check_model_consistency(db)
        assert consistency["consistent"] is True
        assert consistency["mismatched_chunks"] == 0
    finally:
        db.close()


def test_embedding_failure_raises_without_silent_incompatible_fallback():
    svc = EmbeddingService()
    with patch("app.services.embedding_service.settings.EMBEDDING_PROVIDER", "onnx"), patch.object(
        svc, "_get_onnx_embedder"
    ) as mock_emb:
        bad = MagicMock()
        bad.encode.return_value = (None, "ONNX file corrupted")
        mock_emb.return_value = bad
        with pytest.raises(EmbeddingServiceError):
            svc.embed_documents(["test chunk"])


def test_semantic_retriever_excludes_mismatched_embedding_models():
    good_chunk = DocumentChunk(
        id="good-1",
        document_id="d1",
        chunk_index=0,
        page_number=1,
        content="PostgreSQL MVCC supports snapshot isolation.",
        embedding=embedding_service.embed_documents(["PostgreSQL MVCC supports snapshot isolation."])[0],
        embedding_model=embedding_service.model_name,
        embedding_version=embedding_service.model_version,
        embedding_dimension=768,
    )
    bad_chunk = DocumentChunk(
        id="bad-1",
        document_id="d1",
        chunk_index=1,
        page_number=2,
        content="Mismatched legacy Gemini embedding chunk.",
        embedding=[0.01] * 768,
        embedding_model="legacy-incompatible-model",
        embedding_version="0.0.1",
        embedding_dimension=768,
    )
    res = semantic_retriever.retrieve("MVCC snapshot isolation", [good_chunk, bad_chunk], top_k=5)
    got_ids = [r["chunk"].id for r in res]
    assert got_ids == ["good-1"]
    assert "bad-1" not in got_ids


def test_redis_service_rate_limit_revocation_and_cache_with_mock_and_fallback():
    # 1. Explicit fallback mode when Redis URL is empty
    local_redis = RedisService(redis_url="", client=None)
    st = local_redis.get_status()
    assert st["available"] is False
    assert st["backend"] == "in_memory_fallback"

    ok1, _ = local_redis.check_rate_limit("k1", limit=2, window_seconds=60)
    ok2, _ = local_redis.check_rate_limit("k1", limit=2, window_seconds=60)
    ok3, retry = local_redis.check_rate_limit("k1", limit=2, window_seconds=60)
    assert (ok1, ok2, ok3) == (True, True, False)
    assert retry >= 1

    tok = "eyJ.sample.jwt.token"
    assert local_redis.is_token_revoked(tok) is False
    assert local_redis.revoke_token(tok, ttl_seconds=60) is True
    assert local_redis.is_token_revoked(tok) is True

    assert local_redis.get_json("missing") is None
    assert local_redis.set_json("emb:1", [0.1, 0.2], ttl_seconds=60) is True
    assert local_redis.get_json("emb:1") == [0.1, 0.2]

    # 2. Multi-worker Redis client path via mock Redis protocol
    store = {}
    zsets = {}

    class FakePipe:
        def __init__(self):
            self.ops = []

        def zremrangebyscore(self, k, min_s, max_s):
            self.ops.append(("zrem", k, max_s))

        def zcard(self, k):
            self.ops.append(("zcard", k))

        def zadd(self, k, mapping):
            self.ops.append(("zadd", k, mapping))

        def expire(self, k, ttl):
            self.ops.append(("expire", k, ttl))

        def execute(self):
            out = []
            for op in self.ops:
                if op[0] == "zrem":
                    zsets[op[1]] = {m: s for m, s in zsets.get(op[1], {}).items() if s > op[2]}
                    out.append(1)
                elif op[0] == "zcard":
                    out.append(len(zsets.get(op[1], {})))
                elif op[0] == "zadd":
                    zsets.setdefault(op[1], {}).update(op[2])
                    out.append(1)
                else:
                    out.append(True)
            return out

    mock_client = MagicMock()
    mock_client.ping.return_value = True
    mock_client.pipeline.side_effect = lambda transaction=True: FakePipe()
    mock_client.zrange.side_effect = lambda k, s, e, withscores=False: list(zsets.get(k, {}).items())[:1]
    mock_client.setex.side_effect = lambda k, t, v: store.__setitem__(k, v) or True
    mock_client.exists.side_effect = lambda k: 1 if k in store else 0
    mock_client.get.side_effect = lambda k: store.get(k)

    rsvc = RedisService(redis_url="redis://fake:6379/0", client=mock_client)
    assert rsvc.get_status()["available"] is True
    assert rsvc.get_status()["backend"] == "redis"
    assert rsvc.check_rate_limit("u1", limit=1, window_seconds=60)[0] is True
    assert rsvc.check_rate_limit("u1", limit=1, window_seconds=60)[0] is False
    rsvc.revoke_token("jwt-abc", ttl_seconds=60)
    assert rsvc.is_token_revoked("jwt-abc") is True
    rsvc.set_json("shared:k", {"v": 42}, ttl_seconds=60)
    assert rsvc.get_json("shared:k") == {"v": 42}


def test_logout_revokes_bearer_token_immediately():
    rand = uuid.uuid4().hex[:8]
    email = f"logout_test_{rand}@example.com"
    auth = register_verify_and_login(client, name="Logout Tester", email=email, password="StrongPassword!1")
    token = auth["token"]
    headers = {"Authorization": f"Bearer {token}"}
    user_id = auth["user"]["id"]

    try:
        assert client.get("/api/auth/me", headers=headers).status_code == 200
        lo = client.post("/api/auth/logout", headers=headers)
        assert lo.status_code == 200
        # Revoked token must be rejected immediately with 401
        after = client.get("/api/auth/me", headers=headers)
        assert after.status_code == 401
    finally:
        db = SessionLocal()
        try:
            u = db.get(User, user_id)
            if u:
                db.delete(u)
                db.commit()
        finally:
            db.close()


def test_gemini_daily_quota_circuit_breaker_and_no_unnecessary_retries():
    gen = AnswerGenerator()
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError(
        "429 RESOURCE_EXHAUSTED: quota exceeded for metric requests per_day"
    )
    with patch.object(gen, "_get_client", return_value=mock_client), patch(
        "app.rag.answer_generator.settings.GEMINI_MAX_RETRIES", 3
    ):
        res1 = gen.generate_with_retry("hello")
        assert res1["ok"] is False
        # Should stop without 3 retries per model (1 call per model = 2 total)
        assert mock_client.models.generate_content.call_count <= 2
        assert gen.get_provider_health()["quota_circuit_open"] is True
        # Subsequent call short-circuits immediately without hitting Gemini
        calls_before = mock_client.models.generate_content.call_count
        res2 = gen.generate_with_retry("hello again")
        assert res2["ok"] is False
        assert "cooldown" in (res2["error"] or "").lower()
        assert mock_client.models.generate_content.call_count == calls_before


def test_production_startup_rejects_dev_secret_and_debug():
    with patch("app.main.settings.APP_ENV", "production"), patch(
        "app.main.settings.JWT_SECRET_KEY", "evidenceai_secure_development_secret_key_2026_mca_rag"
    ), patch("app.main.settings.DEBUG", True), patch("app.main.settings.STRICT_PRODUCTION_CHECKS", True):
        with pytest.raises(RuntimeError):
            with TestClient(app):
                pass


def test_metrics_endpoint_structured_and_redacts_secrets():
    r_json = client.get("/metrics")
    assert r_json.status_code == 200
    body = r_json.json()["data"]
    assert body["embedding"]["model"] == "Xenova/multilingual-e5-base"
    assert body["embedding"]["dimension"] == 768
    assert "redis" in body and "caches" in body and "gemini" in body
    raw = r_json.text.lower()
    assert "jwt_secret" not in raw
    assert "smtp_password" not in raw

    r_prom = client.get("/metrics?format=prom")
    assert r_prom.status_code == 200
    assert "evidenceai_redis_available" in r_prom.text
    assert "evidenceai_embedding_cache_hit_rate" in r_prom.text

