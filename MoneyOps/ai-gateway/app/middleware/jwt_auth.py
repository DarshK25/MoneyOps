"""
JWT Authentication Middleware for AI Gateway
Validates JWT tokens and establishes authenticated organization context.
"""

import jwt
from typing import Optional
from fastapi import Request, HTTPException, status
from fastapi.responses import JSONResponse

from app.config import settings
from app.utils.logger import get_logger
from app.utils.tracing import set_org_id, set_user_id

logger = get_logger(__name__)


class JWTAuthenticationError(Exception):
    """Raised when JWT authentication fails"""
    pass


def extract_token_from_header(authorization: Optional[str]) -> Optional[str]:
    """Extract JWT token from Authorization header"""
    if not authorization:
        return None
    
    if not authorization.startswith("Bearer "):
        return None
    
    return authorization[7:].strip()  # Remove "Bearer " prefix


def validate_jwt_and_extract_claims(token: str) -> dict:
    """
    Validate JWT signature and expiry, return claims.
    
    Raises:
        JWTAuthenticationError: If token is invalid, expired, or malformed
    """
    if not settings.JWT_SECRET_KEY:
        logger.error("jwt_secret_not_configured")
        raise JWTAuthenticationError("JWT authentication not configured")
    
    # Check for default/insecure secret in production
    if settings.ENVIRONMENT == "production":
        default_secrets = [
            "your-secret-key-change-in-production",
            "secret",
            "changeme",
            "default"
        ]
        if settings.JWT_SECRET_KEY in default_secrets:
            logger.error("insecure_jwt_secret_in_production")
            raise JWTAuthenticationError("Insecure JWT configuration")
    
    try:
        # Decode and verify JWT
        # Accept the whole HMAC family. The backend used to let JJWT pick
        # HS512 for long secrets; pinning only HS256 here invalidated every
        # production token and caused the dashboard to sign users out.
        claims = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=["HS256", "HS384", "HS512"],
            options={
                "verify_signature": True,
                "verify_exp": True,
                "require": ["userId"]  # userId is required claim
            }
        )
        
        logger.debug("jwt_validated", user_id=claims.get("userId"))
        return claims
        
    except jwt.ExpiredSignatureError:
        logger.warning("jwt_expired")
        raise JWTAuthenticationError("JWT token has expired")
    
    except jwt.InvalidTokenError as e:
        logger.warning("jwt_invalid", error=str(e))
        raise JWTAuthenticationError(f"Invalid JWT token: {str(e)}")
    
    except Exception as e:
        logger.error("jwt_validation_unexpected_error", error=str(e))
        raise JWTAuthenticationError("JWT validation failed")


def verify_org_context(claims: dict, request_org_id: Optional[str]) -> str:
    """
    Verify that request organization context matches authenticated identity.
    
    Returns the authoritative org_id from JWT claims.
    Raises JWTAuthenticationError if org_id mismatch detected.
    """
    # Extract org_id from JWT claims
    jwt_org_id = claims.get("orgId") or claims.get("org_id")
    
    if not jwt_org_id:
        # User has no organization yet (fresh signup, mid-onboarding)
        # Requests with org headers should be rejected
        if request_org_id:
            logger.warning(
                "org_header_on_orgless_user",
                user_id=claims.get("userId"),
                header_org=request_org_id
            )
            raise JWTAuthenticationError(
                "Organization header not allowed for users without organization"
            )
        return None  # No org context
    
    # If request supplies X-Org-Id, it must match JWT claim
    if request_org_id and request_org_id != jwt_org_id:
        logger.warning(
            "org_id_mismatch",
            jwt_org=jwt_org_id,
            header_org=request_org_id,
            user_id=claims.get("userId")
        )
        raise JWTAuthenticationError(
            "X-Org-Id header does not match authenticated organization"
        )
    
    return jwt_org_id


async def jwt_auth_middleware(request: Request, call_next):
    """
    JWT Authentication Middleware
    
    Validates JWT token on all protected routes and establishes
    authenticated organization context. Runs BEFORE request_middleware.
    
    Public endpoints (health checks, auth endpoints) bypass validation.
    """
    # Public endpoints that don't require authentication
    public_paths = [
        "/api/v1/health",
        "/api/v1/health/live",
        "/api/v1/health/ready",
        "/metrics",
        "/docs",
        "/openapi.json",
        "/redoc"
    ]
    
    path = request.url.path
    
    # Skip auth for public endpoints and CORS preflight
    if request.method == "OPTIONS" or path == "/" or any(path.startswith(pub) for pub in public_paths):
        return await call_next(request)
    
    # Extract authorization header
    authorization = request.headers.get("Authorization")
    
    if not authorization:
        logger.warning("missing_authorization_header", path=path)
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={
                "error": "Unauthorized",
                "message": "Missing Authorization header. Please provide a valid JWT token."
            }
        )
    
    # Extract token
    token = extract_token_from_header(authorization)
    if not token:
        logger.warning("malformed_authorization_header", path=path)
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={
                "error": "Unauthorized",
                "message": "Malformed Authorization header. Expected: 'Bearer <token>'"
            }
        )
    
    try:
        # Validate JWT and extract claims
        claims = validate_jwt_and_extract_claims(token)
        
        # Extract user ID from claims
        user_id = claims.get("userId") or claims.get("user_id")
        if not user_id:
            raise JWTAuthenticationError("JWT missing required userId claim")
        
        # Get X-Org-Id header if present
        request_org_id = request.headers.get("X-Org-Id")
        
        # Verify org context and get authoritative org_id
        org_id = verify_org_context(claims, request_org_id)
        
        # Store authenticated context in request state
        request.state.authenticated_user_id = user_id
        request.state.authenticated_org_id = org_id
        request.state.jwt_claims = claims
        
        # Set context variables for downstream use
        set_user_id(user_id)
        if org_id:
            set_org_id(org_id)
        
        logger.info(
            "request_authenticated",
            user_id=user_id,
            org_id=org_id,
            path=path,
            method=request.method
        )
        
        # Continue to next middleware/endpoint
        response = await call_next(request)
        return response
        
    except JWTAuthenticationError as e:
        logger.warning("jwt_authentication_failed", error=str(e), path=path)
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={
                "error": "Unauthorized",
                "message": str(e)
            }
        )
    
    except HTTPException:
        raise  # Re-raise HTTP exceptions
    
    except Exception as e:
        logger.error("jwt_auth_middleware_error", error=str(e), path=path, exc_info=True)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "Internal Server Error",
                "message": "Authentication system error"
            }
        )


async def jwt_auth_required(request: Request) -> dict:
    """
    Dependency function to enforce JWT authentication on specific endpoints.
    
    Usage:
        @router.post("/protected")
        async def protected_endpoint(auth: dict = Depends(jwt_auth_required)):
            user_id = auth["user_id"]
            org_id = auth["org_id"]
    
    Returns:
        dict: {"user_id": str, "org_id": Optional[str], "claims": dict}
    
    Raises:
        HTTPException: 401 if not authenticated
    """
    if not hasattr(request.state, "authenticated_user_id"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required"
        )
    
    return {
        "user_id": request.state.authenticated_user_id,
        "org_id": getattr(request.state, "authenticated_org_id", None),
        "claims": getattr(request.state, "jwt_claims", {})
    }
