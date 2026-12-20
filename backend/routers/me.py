
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from database.connection import get_db
from models.profile import Profile

router = APIRouter(tags=["Authentication"])

security = HTTPBearer(auto_error=False)

ROLE_MAPPING = {
    "clerk": "order_clerk",
    "manager": "inventory_manager",
}


def get_supabase_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
):
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")

    supabase_url = os.getenv("SUPABASE_URL")
    supabase_key = os.getenv("SUPABASE_ANON_KEY")

    if not supabase_url or not supabase_key:
        raise HTTPException(
            status_code=500,
            detail="Supabase authentication is not configured",
        )

    request = Request(
        f"{supabase_url.rstrip('/')}/auth/v1/user",
        headers={
            "apikey": supabase_key,
            "Authorization": f"Bearer {credentials.credentials}",
        },
    )

    try:
        with urlopen(request, timeout=10) as response:
            user = json.loads(response.read().decode("utf-8"))

    except HTTPError as exc:
        if exc.code in (401, 403):
            raise HTTPException(
                status_code=401,
                detail="Invalid or expired access token",
            )
        raise HTTPException(status_code=502, detail="Supabase authentication failed")

    except (URLError, TimeoutError):
        raise HTTPException(
            status_code=502,
            detail="Unable to connect to Supabase authentication",
        )

    return user


@router.get("/api/me")
@router.get("/api/v1/me")
def get_me(
    supabase_user: dict = Depends(get_supabase_user),
    db: Session = Depends(get_db),
):
    user_id = supabase_user.get("id")

    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid user information")

    profile = db.get(Profile, user_id)

    if profile is None:
        raise HTTPException(status_code=404, detail="Staff profile not found")

    frontend_role = ROLE_MAPPING.get(profile.role)

    if frontend_role is None:
        raise HTTPException(
            status_code=403,
            detail="This account does not have staff dashboard access",
        )

    return {
        "id": str(profile.id),
        "fullName": profile.name,
        "email": supabase_user.get("email"),
        "role": frontend_role,
    }
