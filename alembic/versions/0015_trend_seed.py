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
    (
        "Álbum no-skip",
        "Aquele que você ouve do começo ao fim sem pular nenhuma faixa.",
        "ALBUM",
        1,
    ),
    (
        "3 álbuns que mudaram tudo",
        "Os discos que mudaram o jeito como você ouve música.",
        "ALBUM",
        3,
    ),
    (
        "Pódio dos artistas da adolescência",
        "Quem tocava sem parar no seu fone dos 13 aos 18.",
        "ARTIST",
        3,
    ),
    (
        "Guilty pleasure inconfessável",
        "A música que você ama e não admite em voz alta.",
        "TRACK",
        1,
    ),
    (
        "O verão inesquecível",
        "A música que te leva de volta para o melhor verão da sua vida.",
        "TRACK",
        1,
    ),
    (
        "Chiclete incurável",
        "Aquela que não sai da sua cabeça de jeito nenhum.",
        "TRACK",
        1,
    ),
    (
        "O primeiro show da vida",
        "O artista do primeiro show que você foi ver ao vivo.",
        "ARTIST",
        1,
    ),
    (
        "Para gritar com o vidro aberto",
        "A música que você canta alto no carro, sem vergonha nenhuma.",
        "TRACK",
        1,
    ),
    (
        "Refrão de estádio",
        "Aquele refrão feito para milhares de pessoas cantarem juntas.",
        "TRACK",
        1,
    ),
    (
        "O álbum herdado",
        "O disco que chegou até você por alguém da família.",
        "ALBUM",
        1,
    ),
    (
        "4 álbuns que contam sua história",
        "Um disco para cada fase da sua vida até aqui.",
        "ALBUM",
        4,
    ),
    (
        "Trilha sonora da sua infância",
        "As músicas que tocavam em casa quando você era criança.",
        "TRACK",
        3,
    ),
    (
        "A música do primeiro amor",
        "A que toca na sua cabeça quando você lembra do primeiro amor.",
        "TRACK",
        1,
    ),
    (
        "Para chorar no banho",
        "As músicas certas para os dias em que só um banho longo resolve.",
        "TRACK",
        3,
    ),
    (
        "Discos para ouvir na estrada",
        "Os álbuns que não podem faltar numa viagem longa de carro.",
        "ALBUM",
        3,
    ),
    (
        "O artista que você defende em qualquer discussão",
        "Pode falar mal de qualquer um, menos dele.",
        "ARTIST",
        1,
    ),
    (
        "Top 5 artistas de sempre",
        "Os cinco artistas que você levaria para a vida toda.",
        "ARTIST",
        5,
    ),
    (
        "A música que te acorda de bom humor",
        "A que faz qualquer manhã ficar melhor.",
        "TRACK",
        1,
    ),
    (
        "6 álbuns da sua vida",
        "Os seis discos que melhor contam quem você é.",
        "ALBUM",
        6,
    ),
    (
        "A capa de álbum mais bonita",
        "Aquela capa que você penduraria na parede.",
        "ALBUM",
        1,
    ),
    (
        "Para dançar sozinho em casa",
        "As músicas que fazem você dançar pela casa quando ninguém está vendo.",
        "TRACK",
        3,
    ),
    (
        "O show que você ainda vai ver",
        "O artista que está no topo da sua lista de shows.",
        "ARTIST",
        1,
    ),
    (
        "A música para mandar para o ex",
        "Aquela que diz tudo sem você precisar dizer nada.",
        "TRACK",
        1,
    ),
    (
        "Um álbum para cada estação",
        "Verão, outono, inverno e primavera: um disco para cada uma.",
        "ALBUM",
        4,
    ),
    (
        "O hino do seu grupo de amigos",
        "A música que todo mundo do grupo canta junto.",
        "TRACK",
        1,
    ),
    (
        "Artistas que você descobriu este ano",
        "As descobertas que entraram de vez na sua playlist.",
        "ARTIST",
        3,
    ),
    (
        "Para estudar ou trabalhar concentrado",
        "Os discos que te ajudam a focar.",
        "ALBUM",
        3,
    ),
    (
        "A música mais tocada no seu fone",
        "Seja sincero: qual você mais repetiu ultimamente?",
        "TRACK",
        1,
    ),
    (
        "O álbum que você daria de presente",
        "O disco que você gostaria que todo mundo ouvisse.",
        "ALBUM",
        1,
    ),
    (
        "Seu line-up de festival dos sonhos",
        "Seis artistas no mesmo palco, escolhidos por você.",
        "ARTIST",
        6,
    ),
    (
        "Músicas que todo mundo deveria ouvir uma vez",
        "As cinco que você recomendaria para qualquer pessoa.",
        "TRACK",
        5,
    ),
    (
        "O feat perfeito",
        "A parceria que deu mais certo do que qualquer um esperava.",
        "TRACK",
        1,
    ),
    (
        "Para o fim de uma festa",
        "As músicas para quando a festa está acabando e ninguém quer ir embora.",
        "TRACK",
        3,
    ),
    (
        "O álbum de estreia favorito",
        "O primeiro disco de um artista que já chegou perfeito.",
        "ALBUM",
        1,
    ),
    (
        "Artistas brasileiros que você leva para qualquer lugar",
        "Os quatro nomes da música brasileira que nunca saem da sua playlist.",
        "ARTIST",
        4,
    ),
    (
        "A música que você sabe a letra inteira",
        "Do primeiro verso ao último, sem errar uma palavra.",
        "TRACK",
        1,
    ),
    ("Seu dia em 4 músicas", "Manhã, tarde, noite e madrugada.", "TRACK", 4),
    (
        "O artista que seus pais te apresentaram",
        "Aquele que você conheceu ouvindo em casa.",
        "ARTIST",
        1,
    ),
    (
        "Álbuns para um domingo chuvoso",
        "Os discos certos para um dia cinza em casa.",
        "ALBUM",
        3,
    ),
    (
        "A música que te lembra uma viagem",
        "Aquela que te leva de volta para um lugar.",
        "TRACK",
        1,
    ),
    ("5 músicas para treinar", "As que fazem você ir além no treino.", "TRACK", 5),
    (
        "O álbum que envelheceu bem",
        "O disco que fica melhor a cada ano que passa.",
        "ALBUM",
        1,
    ),
    (
        "Sua trilha: um artista, um álbum e uma música",
        "Um de cada para mostrar o seu gosto.",
        "MIXED",
        3,
    ),
    (
        "O artista que você ouviu antes de todo mundo",
        "Você já ouvia antes de virar sucesso.",
        "ARTIST",
        1,
    ),
    (
        "A música para tocar no seu casamento",
        "A que você escolheria para o grande dia.",
        "TRACK",
        1,
    ),
    (
        "Discos para ouvir do começo ao fim",
        "Álbuns que só fazem sentido inteiros, na ordem.",
        "ALBUM",
        5,
    ),
    (
        "A música mais triste que você ama",
        "Dói, mas você não para de ouvir.",
        "TRACK",
        1,
    ),
    (
        "Artistas que mudaram seu estilo",
        "Os que mudaram o jeito como você se veste, fala ou pensa.",
        "ARTIST",
        3,
    ),
    (
        "6 músicas que resumem sua vida",
        "Se a sua vida fosse um filme, esta seria a trilha.",
        "TRACK",
        6,
    ),
    (
        "O álbum para apresentar a um amigo",
        "O disco que você usa para convencer alguém a ouvir um artista.",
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
