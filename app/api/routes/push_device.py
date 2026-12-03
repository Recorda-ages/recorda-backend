"""Registro do aparelho para receber push (tema do dia e Trend da semana)."""

from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import AppUser
from app.services import push_service

router = APIRouter(prefix="/push-devices", tags=["push"])

EXPO_TOKEN_PATTERN = r"^(ExponentPushToken|ExpoPushToken)\[[A-Za-z0-9_\-]+\]$"


class PushDeviceCreate(BaseModel):
    token: str = Field(max_length=255, pattern=EXPO_TOKEN_PATTERN)
    platform: Literal["ios", "android"]


@router.post("", status_code=status.HTTP_204_NO_CONTENT)
def register_push_device(
    body: PushDeviceCreate,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Idempotente: chamar a cada abertura do app mantém o token atualizado."""
    push_service.register_device(db, current_user, body.token, body.platform)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def unregister_push_device(
    token: str = Query(max_length=255),
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    """Chamado no logout, para o aparelho parar de receber avisos desta conta."""
    push_service.unregister_device(db, current_user, token)
