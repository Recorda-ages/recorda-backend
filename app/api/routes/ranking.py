from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.app_user import AppUser
from app.schemas.ranking import RankingPeriod, RankingResponse, RankingScope
from app.services import ranking_service

router = APIRouter(prefix="/rankings", tags=["rankings"])


@router.get("", response_model=RankingResponse)
def get_ranking(
    period: RankingPeriod = RankingPeriod.WEEK,
    scope: RankingScope = RankingScope.FRIENDS,
    limit: int = Query(default=10, ge=1, le=50),
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RankingResponse:
    """Quem mais publicou Recordas no período, com a posição de quem pergunta."""
    return ranking_service.get_ranking(
        db=db,
        current_user_id=current_user.user_id,
        period=period,
        scope=scope,
        limit=limit,
    )
