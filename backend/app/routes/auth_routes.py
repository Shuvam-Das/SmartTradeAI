"""Real authentication routes with bcrypt + JWT."""

from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel

from backend.app.core.config import settings
from backend.app.core.logger import get_logger
from backend.app.db.crud import get_user_by_username, create_user

logger = get_logger("auth")
router = APIRouter()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


class Token(BaseModel):
    access_token: str
    token_type: str
    expires_in: int
    username: str
    role: str


class RegisterRequest(BaseModel):
    username: str
    password: str
    email: Optional[str] = None


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


async def get_current_user(token: str = Depends(oauth2_scheme)):
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        # Promotion to INFO level for forensic visibility
        logger.info(f"[AUTH] Handshake: Attempting to decode token (len={len(token)})")
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        username: str = payload.get("sub")
        if not username:
            logger.error("[FAIL] Auth Failure: Token payload missing 'sub' claim")
            raise credentials_exc
    except JWTError as e:
        logger.error(f"[FAIL] Auth Failure: JWT Decode Error: {str(e)}")
        raise credentials_exc
    except Exception as e:
        logger.error(f"[FAIL] Auth Failure: Unexpected Error: {str(e)}")
        raise credentials_exc

    user = await get_user_by_username(username)
    if not user:
        logger.error(f"[FAIL] Auth Failure: User '{username}' not found in database")
        raise credentials_exc

    logger.info(f"[OK] Auth Success: User '{username}' verified for /me")
    return user


class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/login", response_model=Token)
async def login(req: Optional[LoginRequest] = None, form_data: OAuth2PasswordRequestForm = Depends()):
    # Try JSON first, then fallback to Form-Data
    username = req.username if req else form_data.username
    password = req.password if req else form_data.password

    user = await get_user_by_username(username)
    if not user or not verify_password(password, user.password_hash):
        logger.warning(f"Failed login attempt for user: {username}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )

    logger.info(f"Successful login for user: {user.username}")
    token = create_access_token({"sub": user.username, "role": user.role})
    return Token(
        access_token=token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        username=user.username,
        role=user.role,
    )


@router.post("/register")
async def register(req: RegisterRequest):
    existing = await get_user_by_username(req.username)
    if existing:
        raise HTTPException(400, "Username already exists")
    user = await create_user(req.username, hash_password(req.password), email=req.email)
    return {"message": "User created", "username": user.username}


@router.get("/me")
async def get_me(user=Depends(get_current_user)):
    return {"username": user.username, "role": user.role, "email": user.email}


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


@router.post("/change-password")
async def change_password(req: ChangePasswordRequest, user=Depends(get_current_user)):
    if not verify_password(req.old_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    if len(req.new_password) < 8:
        raise HTTPException(400, "New password must be at least 8 characters")
    from backend.app.db.models import AsyncSessionLocal
    from sqlalchemy import update as sa_update
    from backend.app.db.models import User

    async with AsyncSessionLocal() as db:
        await db.execute(
            sa_update(User).where(User.username == user.username).values(password_hash=hash_password(req.new_password))
        )
        await db.commit()
    return {"message": "Password changed successfully"}
