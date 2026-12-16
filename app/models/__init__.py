"""ORM models. Import each module so its tables register on the Base metadata."""

from app.models.app_user import AppUser
from app.models.daily_song import DailySongGame, DailySongPlay
from app.models.follow import Follow
from app.models.genre import Genre
from app.models.media import Media
from app.models.moderation_action import ModerationAction
from app.models.notification import Notification
from app.models.push import PushCampaign, PushDevice
from app.models.recorda import Recorda
from app.models.recorda_comment import RecordaComment
from app.models.recorda_like import RecordaLike
from app.models.recorda_mention import RecordaMention
from app.models.recorda_theme import RecordaTheme, RecordaThemeDay
from app.models.report import Report
from app.models.trend import (
    Trend,
    TrendResponse,
    TrendResponseComment,
    TrendResponseItem,
    TrendResponseLike,
    TrendWeek,
)
from app.models.user_favorite_artist import UserFavoriteArtist
from app.models.user_favorite_genre import UserFavoriteGenre

__all__ = [
    "AppUser",
    "DailySongGame",
    "DailySongPlay",
    "Follow",
    "Genre",
    "Media",
    "ModerationAction",
    "Notification",
    "PushCampaign",
    "PushDevice",
    "Recorda",
    "RecordaComment",
    "RecordaLike",
    "RecordaMention",
    "RecordaTheme",
    "RecordaThemeDay",
    "Report",
    "Trend",
    "TrendResponse",
    "TrendResponseComment",
    "TrendResponseItem",
    "TrendResponseLike",
    "TrendWeek",
    "UserFavoriteArtist",
    "UserFavoriteGenre",
]
