"""seed the launch trends

Revision ID: 0015_trend_seed
Revises: 0014_trends
Create Date: 2026-12-02

Trends do lançamento, sem criador. Elas não têm nenhuma marca especial: entram
no mesmo sorteio que as Trends criadas por usuários no futuro.

Os IDs são fixos para que o upgrade seja idempotente e o downgrade apague
apenas estas linhas, e só as que ainda não receberam respostas.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0015_trend_seed"
down_revision: str | None = "0014_trends"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (título, pergunta, tipo, quantidade). A posição na lista define o ID.
LAUNCH_TRENDS: tuple[tuple[str, str, str, int], ...] = (
    ("6 álbuns favoritos", "Os seis álbuns que você mais ama.", "ALBUM", 6),
    ("6 músicas favoritas", "As seis músicas que você mais ama.", "TRACK", 6),
    (
        "6 artistas favoritos",
        "Os seis artistas ou bandas que você mais ama.",
        "ARTIST",
        6,
    ),
    (
        "Um álbum perfeito",
        "O álbum que você ouve do começo ao fim sem pular nenhuma faixa.",
        "ALBUM",
        1,
    ),
    (
        "6 álbuns que mudaram sua vida",
        "Os discos que mudaram o jeito como você ouve música.",
        "ALBUM",
        6,
    ),
    (
        "5 artistas da sua adolescência",
        "Quem você mais ouvia dos 13 aos 18 anos.",
        "ARTIST",
        5,
    ),
    (
        "Uma música favorita inesperada",
        "A música que ninguém imagina que você ama.",
        "TRACK",
        1,
    ),
    (
        "A música de um verão",
        "A música que te lembra um verão que você não esquece.",
        "TRACK",
        1,
    ),
    ("Uma música que você nunca enjoa", "A que você pode ouvir mil vezes.", "TRACK", 1),
    (
        "O artista do seu primeiro show",
        "O primeiro artista ou banda que você viu ao vivo.",
        "ARTIST",
        1,
    ),
    (
        "A música para cantar no carro",
        "A que você canta alto com o vidro aberto.",
        "TRACK",
        1,
    ),
    (
        "A música para cantar num show",
        "A que você quer ouvir junto com milhares de pessoas.",
        "TRACK",
        1,
    ),
    (
        "Um álbum subestimado",
        "O disco que merecia muito mais reconhecimento.",
        "ALBUM",
        1,
    ),
    (
        "4 álbuns para 4 fases da sua vida",
        "Um disco para cada fase da sua vida até aqui.",
        "ALBUM",
        4,
    ),
    (
        "3 músicas da sua infância",
        "As músicas que tocavam em casa quando você era criança.",
        "TRACK",
        3,
    ),
    (
        "A música do seu primeiro amor",
        "A música que lembra o seu primeiro amor.",
        "TRACK",
        1,
    ),
    ("3 músicas para chorar", "As que você ouve nos dias tristes.", "TRACK", 3),
    (
        "3 álbuns para viajar",
        "Os discos que não podem faltar numa viagem de carro.",
        "ALBUM",
        3,
    ),
    (
        "O artista que você mais ouviu este ano",
        "O artista ou a banda que mais tocou no seu fone este ano.",
        "ARTIST",
        1,
    ),
    ("A música para começar o dia", "A música que você ouve de manhã.", "TRACK", 1),
    (
        "3 álbuns que você mais ouviu este ano",
        "Os discos que mais tocaram para você este ano.",
        "ALBUM",
        3,
    ),
    ("A capa de álbum mais bonita", "A capa que você colocaria na parede.", "ALBUM", 1),
    ("3 músicas para dançar", "As músicas que te fazem dançar.", "TRACK", 3),
    (
        "O artista que você quer ver ao vivo",
        "O artista ou a banda que está no topo da sua lista de shows.",
        "ARTIST",
        1,
    ),
    (
        "Uma música de término",
        "A música que você ouve depois de um término.",
        "TRACK",
        1,
    ),
    ("Um álbum para cada estação", "Verão, outono, inverno e primavera.", "ALBUM", 4),
    (
        "A música do seu grupo de amigos",
        "A que todo mundo do grupo canta junto.",
        "TRACK",
        1,
    ),
    (
        "3 artistas que você descobriu este ano",
        "As descobertas que entraram de vez na sua playlist.",
        "ARTIST",
        3,
    ),
    (
        "3 álbuns para estudar ou trabalhar",
        "Os discos que te ajudam a focar.",
        "ALBUM",
        3,
    ),
    (
        "A música que você mais ouviu ultimamente",
        "A que você mais repetiu nas últimas semanas.",
        "TRACK",
        1,
    ),
    (
        "Um álbum para dar de presente",
        "O disco que você gostaria que todo mundo ouvisse.",
        "ALBUM",
        1,
    ),
    (
        "6 artistas do seu festival ideal",
        "Seis artistas no mesmo palco, escolhidos por você.",
        "ARTIST",
        6,
    ),
    (
        "5 músicas que todo mundo deveria ouvir",
        "As cinco que você recomendaria para qualquer pessoa.",
        "TRACK",
        5,
    ),
    ("O melhor feat", "A parceria entre artistas que você mais gosta.", "TRACK", 1),
    ("3 músicas para festa", "As músicas que não podem faltar numa festa.", "TRACK", 3),
    (
        "O melhor álbum de estreia",
        "O primeiro disco de um artista que você mais gosta.",
        "ALBUM",
        1,
    ),
    (
        "4 artistas brasileiros favoritos",
        "Os nomes da música brasileira que você mais ouve.",
        "ARTIST",
        4,
    ),
    (
        "Uma música que você sabe de cor",
        "Do primeiro verso ao último, sem errar uma palavra.",
        "TRACK",
        1,
    ),
    ("Seu dia em 4 músicas", "Manhã, tarde, noite e madrugada.", "TRACK", 4),
    (
        "O artista que seus pais ouviam",
        "O artista ou a banda que você conheceu ouvindo em casa.",
        "ARTIST",
        1,
    ),
    (
        "3 álbuns para um dia de chuva",
        "Os discos certos para um dia cinza em casa.",
        "ALBUM",
        3,
    ),
    ("A música de uma viagem", "A música que te lembra uma viagem.", "TRACK", 1),
    ("5 músicas para treinar", "As que você ouve na academia ou correndo.", "TRACK", 5),
    (
        "Um álbum antigo que você ama",
        "Um disco com mais de 20 anos que você continua ouvindo.",
        "ALBUM",
        1,
    ),
    (
        "Um artista, um álbum e uma música",
        "Um de cada para mostrar o seu gosto.",
        "MIXED",
        3,
    ),
    (
        "Um artista que você ouvia antes da fama",
        "Você já ouvia antes de virar sucesso.",
        "ARTIST",
        1,
    ),
    (
        "A música do seu casamento",
        "A que você escolheria para o grande dia.",
        "TRACK",
        1,
    ),
    (
        "5 álbuns para ouvir inteiros",
        "Discos que só fazem sentido do começo ao fim.",
        "ALBUM",
        5,
    ),
    (
        "A música mais triste que você ama",
        "A que dói, mas você não para de ouvir.",
        "TRACK",
        1,
    ),
    (
        "3 artistas que mudaram seu estilo",
        "Os que mudaram o jeito como você se veste ou pensa.",
        "ARTIST",
        3,
    ),
    (
        "6 músicas que resumem sua vida",
        "As músicas da trilha sonora da sua vida.",
        "TRACK",
        6,
    ),
    (
        "Um álbum para indicar a um amigo",
        "O disco que você usa para apresentar um artista a alguém.",
        "ALBUM",
        1,
    ),
)


def trend_id(position: int) -> str:
    return f"7e4d0000-0000-4000-8000-{position:012d}"


SEED_IDS = tuple(trend_id(i) for i in range(1, len(LAUNCH_TRENDS) + 1))


def upgrade() -> None:
    insert = sa.text(
        "INSERT INTO trend (trend_id, title, prompt, item_type, item_count) "
        "VALUES (CAST(:trend_id AS uuid), :title, :prompt, :item_type, :item_count) "
        "ON CONFLICT (trend_id) DO NOTHING"
    )
    connection = op.get_bind()
    for position, (title, prompt, item_type, item_count) in enumerate(
        LAUNCH_TRENDS, start=1
    ):
        connection.execute(
            insert,
            {
                "trend_id": trend_id(position),
                "title": title,
                "prompt": prompt,
                "item_type": item_type,
                "item_count": item_count,
            },
        )


def downgrade() -> None:
    # Trends com respostas ficam: apagar levaria junto conteúdo de usuários.
    op.get_bind().execute(
        sa.text(
            "DELETE FROM trend WHERE trend_id = ANY(CAST(:ids AS uuid[])) "
            "AND NOT EXISTS ("
            "SELECT 1 FROM trend_response r WHERE r.trend_id = trend.trend_id)"
        ),
        {"ids": list(SEED_IDS)},
    )
