from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class RecordaThemeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    theme_id: UUID
    title: str


class DailyTheme(RecordaThemeRead):
    """Tema de um dia; o app usa a lista dos próximos dias para agendar os avisos."""

    day: date
