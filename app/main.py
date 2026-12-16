from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    admin,
    auth,
    calendar,
    comment,
    daily_song,
    feed,
    follow,
    follow_request,
    general_feed,
    health,
    media,
    metrics,
    music,
    notification,
    push_device,
    ranking,
    recorda,
    recorda_theme,
    report,
    retrospectives,
    trend,
    user,
)
from app.core.config import settings
from app.core.errors import register_exception_handlers


@asynccontextmanager
async def lifespan(app: FastAPI):
    print(f"ENVIRONMENT = {settings.environment}")
    yield


tags_metadata = [
    {"name": "auth", "description": "Autenticação e sessão do usuário."},
    {
        "name": "admin",
        "description": (
            "Moderação: denúncias, usuários e auditoria. Somente administradores."
        ),
    },
    {
        "name": "users",
        "description": "Gerenciamento de usuários (acesso administrativo).",
    },
    {
        "name": "calendar",
        "description": "Calendário mensal de memórias do usuário autenticado.",
    },
    {
        "name": "follows",
        "description": (
            "Listas de Seguidores/Seguindo, remoção de um seguidor e "
            "solicitações para seguir."
        ),
    },
    {"name": "comments", "description": "Comentários em Recordas."},
    {"name": "health", "description": "Verificação de saúde da aplicação."},
    {
        "name": "notifications",
        "description": "Central de Notificações do usuário autenticado.",
    },
    {
        "name": "reports",
        "description": "Denúncias de conteúdo enviadas pelos usuários.",
    },
    {
        "name": "push",
        "description": "Registro do aparelho para notificações push.",
    },
    {
        "name": "themes",
        "description": "Tema do dia dos recordas, igual para todos os usuários.",
    },
    {
        "name": "trends",
        "description": (
            "Trends: sorteio, respostas, curtidas e comentários. "
            "Respondem 404 com TRENDS_ENABLED desligado."
        ),
    },
    {
        "name": "games",
        "description": "Adivinha o som: a música do dia em até 6 tentativas.",
    },
    {
        "name": "retrospectives",
        "description": "Retrospectivas de Recordas.",
    },
]

app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    debug=settings.debug,
    lifespan=lifespan,
    openapi_tags=tags_metadata,
)
register_exception_handlers(app)
# Allowed frontend origins, parsed from comma-separated CORS_ORIGINS setting.
allowed_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Registry for feature routers. Each new module under app/api/routes/
# should be included here, e.g. from app.api.routes import user; app.include_router(user.router).
app.include_router(auth.router, prefix="/api/v1")
app.include_router(admin.router, prefix="/api/v1")
app.include_router(health.router, prefix="/api/v1")
app.include_router(user.router, prefix="/api/v1")
app.include_router(music.router, prefix="/api/v1")
app.include_router(recorda.router, prefix="/api/v1")
app.include_router(media.router, prefix="/api/v1")
app.include_router(feed.router, prefix="/api/v1")
app.include_router(notification.router, prefix="/api/v1")
app.include_router(follow.router, prefix="/api/v1")
app.include_router(general_feed.router, prefix="/api/v1")
app.include_router(follow_request.router, prefix="/api/v1")
app.include_router(comment.router, prefix="/api/v1")
app.include_router(report.router, prefix="/api/v1")
app.include_router(calendar.router, prefix="/api/v1")
app.include_router(calendar.user_calendar_router, prefix="/api/v1")
app.include_router(retrospectives.router, prefix="/api/v1")
app.include_router(recorda_theme.router, prefix="/api/v1")
app.include_router(push_device.router, prefix="/api/v1")
app.include_router(trend.router, prefix="/api/v1")
app.include_router(trend.responses_router, prefix="/api/v1")
app.include_router(trend.user_responses_router, prefix="/api/v1")
app.include_router(trend.timeline_router, prefix="/api/v1")


@app.get("/api/v1")
def root() -> dict:
    return {"status": "ok"}


app.include_router(metrics.router, prefix="/api/v1")
app.include_router(metrics.user_metrics_router, prefix="/api/v1")
app.include_router(ranking.router, prefix="/api/v1")
app.include_router(daily_song.router, prefix="/api/v1")
