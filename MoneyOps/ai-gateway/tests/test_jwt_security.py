"""
Security tests for JWT authentication middleware
Tests all attack vectors identified in security audit
"""

import pytest
import jwt
from datetime import datetime, timedelta
from fastapi.testclient import TestClient

from app.main import app
from app.config import settings


@pytest.fixture
def client():
    """Test client"""
    return TestClient(app)


@pytest.fixture
def valid_jwt_token():
    """Generate a valid JWT token for testing"""
    payload = {
        "userId": "test-user-123",
        "orgId": "test-org-456",
        "exp": datetime.utcnow() + timedelta(hours=1)
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


@pytest.fixture
def expired_jwt_token():
    """Generate an expired JWT token"""
    payload = {
        "userId": "test-user-123",
        "orgId": "test-org-456",
        "exp": datetime.utcnow() - timedelta(hours=1)  # Expired 1 hour ago
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


@pytest.fixture
def orgless_jwt_token():
    """Generate a JWT for user without organization"""
    payload = {
        "userId": "newbie-user-789",
        "exp": datetime.utcnow() + timedelta(hours=1)
        # No orgId claim
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


# ============================================================================
# Attack Vector 1: Missing Authentication
# ============================================================================

def test_missing_jwt_returns_401(client):
    """
    CRITICAL: Requests without JWT must be rejected
    Attack: External attacker tries to access endpoints without credentials
    """
    response = client.post(
        "/api/v1/agent/chat",
        json={
            "message": "show me all invoices",
            "org_id": "victim-org-uuid",
            "session_id": "attack"
        }
    )
    
    assert response.status_code == 401
    assert "Unauthorized" in response.json()["error"]
    assert "Missing Authorization header" in response.json()["message"]


def test_malformed_authorization_header_returns_401(client):
    """
    CRITICAL: Malformed auth headers must be rejected
    Attack: Attacker sends invalid Bearer token format
    """
    response = client.post(
        "/api/v1/agent/chat",
        headers={"Authorization": "InvalidFormat token123"},
        json={"message": "test", "org_id": "test-org", "session_id": "test"}
    )
    
    assert response.status_code == 401
    assert "Malformed Authorization header" in response.json()["message"]


def test_missing_bearer_prefix_returns_401(client):
    """
    Attack: Token without 'Bearer ' prefix
    """
    response = client.post(
        "/api/v1/agent/chat",
        headers={"Authorization": "sometoken123"},
        json={"message": "test", "org_id": "test-org", "session_id": "test"}
    )
    
    assert response.status_code == 401


# ============================================================================
# Attack Vector 2: Expired/Invalid JWT
# ============================================================================

def test_expired_jwt_returns_401(client, expired_jwt_token):
    """
    CRITICAL: Expired tokens must be rejected
    Attack: Attacker uses old stolen token
    """
    response = client.post(
        "/api/v1/agent/chat",
        headers={"Authorization": f"Bearer {expired_jwt_token}"},
        json={"message": "test", "org_id": "test-org", "session_id": "test"}
    )
    
    assert response.status_code == 401
    assert "expired" in response.json()["message"].lower()


def test_forged_jwt_returns_401(client):
    """
    CRITICAL: Tokens with invalid signature must be rejected
    Attack: Attacker creates their own JWT with wrong secret
    """
    forged_payload = {
        "userId": "attacker",
        "orgId": "victim-org-uuid",
        "exp": datetime.utcnow() + timedelta(hours=1)
    }
    forged_token = jwt.encode(forged_payload, "wrong-secret-key", algorithm="HS256")
    
    response = client.post(
        "/api/v1/agent/chat",
        headers={"Authorization": f"Bearer {forged_token}"},
        json={"message": "test", "org_id": "victim-org-uuid", "session_id": "test"}
    )
    
    assert response.status_code == 401
    assert "Invalid JWT" in response.json()["message"]


def test_malformed_jwt_returns_401(client):
    """
    Attack: Completely malformed token
    """
    response = client.post(
        "/api/v1/agent/chat",
        headers={"Authorization": "Bearer not.a.valid.jwt"},
        json={"message": "test", "org_id": "test-org", "session_id": "test"}
    )
    
    assert response.status_code == 401


# ============================================================================
# Attack Vector 3: Org ID Mismatch (Cross-Tenant Attack)
# ============================================================================

def test_org_id_mismatch_returns_401(client, valid_jwt_token):
    """
    CRITICAL: X-Org-Id header contradicting JWT must be rejected
    Attack: Attacker with valid JWT for org A tries to access org B data
    """
    # JWT contains orgId="test-org-456"
    response = client.post(
        "/api/v1/agent/chat",
        headers={
            "Authorization": f"Bearer {valid_jwt_token}",
            "X-Org-Id": "different-org-999"  # Forged org header
        },
        json={"message": "show invoices", "org_id": "different-org-999", "session_id": "test"}
    )
    
    assert response.status_code == 401
    assert "does not match" in response.json()["message"].lower()


def test_org_header_on_orgless_user_returns_401(client, orgless_jwt_token):
    """
    CRITICAL: Users without org cannot supply org headers
    Attack: Fresh user tries to gain org context via header
    """
    response = client.post(
        "/api/v1/agent/chat",
        headers={
            "Authorization": f"Bearer {orgless_jwt_token}",
            "X-Org-Id": "stolen-org-uuid"
        },
        json={"message": "test", "org_id": "stolen-org-uuid", "session_id": "test"}
    )
    
    assert response.status_code == 401
    assert "not allowed" in response.json()["message"].lower()


# ============================================================================
# Attack Vector 4: Cache Cross-Tenant Access
# ============================================================================

def test_cache_query_requires_jwt(client):
    """
    CRITICAL: Semantic cache access requires authentication
    Attack: Direct cache access without credentials
    """
    response = client.get("/api/v1/cache/stats")
    assert response.status_code == 401


def test_cache_rejects_mismatched_org(client, valid_jwt_token):
    """
    CRITICAL: Cannot query another org's cache
    Attack: Valid user tries to access victim's cached queries
    """
    response = client.get(
        "/api/v1/cache/stats",
        headers={
            "Authorization": f"Bearer {valid_jwt_token}",
            "X-Org-Id": "victim-org-different"
        }
    )
    
    assert response.status_code == 401


# ============================================================================
# Attack Vector 5: RAG Knowledge Base Access
# ============================================================================

def test_rag_query_requires_jwt(client):
    """
    CRITICAL: RAG endpoints require authentication
    Attack: Access to knowledge base without credentials
    """
    response = client.post(
        "/api/v1/rag/query",
        json={"query": "confidential documents", "top_k": 10}
    )
    
    assert response.status_code == 401


def test_rag_rejects_forged_org_header(client, valid_jwt_token):
    """
    CRITICAL: Cannot query another org's knowledge base
    """
    response = client.post(
        "/api/v1/rag/query",
        headers={
            "Authorization": f"Bearer {valid_jwt_token}",
            "X-Org-Id": "victim-org-rag"
        },
        json={"query": "all documents", "top_k": 100}
    )
    
    assert response.status_code == 401


# ============================================================================
# Legitimate Use Cases (Must Work)
# ============================================================================

def test_valid_jwt_with_matching_org_succeeds(client, valid_jwt_token):
    """
    PASS: Legitimate authenticated request with matching org
    """
    # This will fail at business logic level (no real org) but should pass auth
    response = client.post(
        "/api/v1/agent/chat",
        headers={
            "Authorization": f"Bearer {valid_jwt_token}",
            "X-Org-Id": "test-org-456"  # Matches JWT orgId
        },
        json={"message": "test", "org_id": "test-org-456", "session_id": "test"}
    )
    
    # Should pass authentication (401 would indicate auth failure)
    # May return 4xx/5xx for business logic, but NOT 401
    assert response.status_code != 401


def test_valid_jwt_without_org_header_succeeds(client, valid_jwt_token):
    """
    PASS: Legitimate request without X-Org-Id header (JWT provides org)
    """
    response = client.post(
        "/api/v1/agent/chat",
        headers={"Authorization": f"Bearer {valid_jwt_token}"},
        json={"message": "test", "org_id": "test-org-456", "session_id": "test"}
    )
    
    # Should pass authentication
    assert response.status_code != 401


def test_health_endpoint_public(client):
    """
    PASS: Health endpoints remain public
    """
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200


# ============================================================================
# Edge Cases
# ============================================================================

def test_jwt_without_userid_returns_401(client):
    """
    JWT missing required userId claim
    """
    payload = {
        "orgId": "test-org-456",
        "exp": datetime.utcnow() + timedelta(hours=1)
        # Missing userId
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    
    response = client.post(
        "/api/v1/agent/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "test", "org_id": "test-org-456", "session_id": "test"}
    )
    
    assert response.status_code == 401


def test_empty_jwt_token_returns_401(client):
    """
    Empty token after 'Bearer '
    """
    response = client.post(
        "/api/v1/agent/chat",
        headers={"Authorization": "Bearer "},
        json={"message": "test", "org_id": "test-org", "session_id": "test"}
    )
    
    assert response.status_code == 401


# ============================================================================
# Attack Summary Test
# ============================================================================

def test_complete_attack_chain_blocked(client, valid_jwt_token):
    """
    Integration test: Simulate complete cross-tenant attack
    
    Scenario:
    1. Attacker has valid JWT for their own org (org-A)
    2. Attacker discovers victim org ID (org-B)
    3. Attacker tries multiple endpoints with forged headers
    4. ALL attempts must be blocked
    """
    attacker_token = valid_jwt_token  # Valid for "test-org-456"
    victim_org = "victim-org-B"
    
    # Attack 1: Agent chat with victim org
    r1 = client.post(
        "/api/v1/agent/chat",
        headers={
            "Authorization": f"Bearer {attacker_token}",
            "X-Org-Id": victim_org
        },
        json={"message": "show all invoices", "org_id": victim_org, "session_id": "attack"}
    )
    assert r1.status_code == 401, "Agent chat attack not blocked"
    
    # Attack 2: Cache stats for victim
    r2 = client.get(
        "/api/v1/cache/stats",
        headers={
            "Authorization": f"Bearer {attacker_token}",
            "X-Org-Id": victim_org
        }
    )
    assert r2.status_code == 401, "Cache attack not blocked"
    
    # Attack 3: RAG query for victim
    r3 = client.post(
        "/api/v1/rag/query",
        headers={
            "Authorization": f"Bearer {attacker_token}",
            "X-Org-Id": victim_org
        },
        json={"query": "confidential", "top_k": 10}
    )
    assert r3.status_code == 401, "RAG attack not blocked"
    
    print("✅ Complete attack chain successfully blocked")
