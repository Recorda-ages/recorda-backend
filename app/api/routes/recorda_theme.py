"""Tema do dia dos recordas."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.schemas.recorda_theme import DailyTheme
from app.services import recorda_theme_service

router = APIRouter(
    prefix="/themes", tags=["themes"], dependencies=[Depends(get_current_user)]
)

NO_THEME_MESSAGE = "Nenhum tema disponível."


@router.get("/today", response_model=DailyTheme)
def get_today_theme(db: Session = Depends(get_db)) -> DailyTheme:
    """Tema de hoje, igual para todos os usuários."""
    try:
        return recorda_theme_service.today(db)
    except recorda_theme_service.ThemeUnavailableError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NO_THEME_MESSAGE) from exc


@router.get("/upcoming", response_model=list[DailyTheme])
def list_upcoming_themes(
    days: int = Query(default=7, ge=1, le=recorda_theme_service.MAX_UPCOMING_DAYS),
    db: Session = Depends(get_db),
) -> list[DailyTheme]:
    """Hoje e os próximos dias, para o app agendar a notificação diária no aparelho."""
    try:
        return recorda_theme_service.upcoming(db, days)
    except recorda_theme_service.ThemeUnavailableError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NO_THEME_MESSAGE) from exc
