from sqlalchemy import Select, and_

from app.models.app_user import STATUS_ACTIVE, AppUser


def only_live(stmt: Select, model) -> Select:
    return stmt.where(model.deleted_at.is_(None))


def active_user_condition(user_model=AppUser):
    """Conta não excluída e ACTIVE. Aceita aliases de AppUser.

    Existe separada de `only_active_users` para caber dentro de um OR,
    como nas notificações de sistema, que não têm remetente.
    """
    return and_(user_model.deleted_at.is_(None), user_model.status == STATUS_ACTIVE)


def only_active_users(stmt: Select, user_model=AppUser) -> Select:
    """Filtra contas suspensas e excluídas. Não cria o JOIN com `user_model`."""
    return stmt.where(active_user_condition(user_model))


def insert_ignoring_conflicts(
    db, model, values: dict, conflict_columns: list[str]
) -> bool:
    """INSERT ... ON CONFLICT DO NOTHING no PostgreSQL e no SQLite dos testes.

    Devolve se a linha foi inserida.
    """
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        raise RuntimeError(f"Unsupported database dialect: {dialect}")
    result = db.execute(
        insert(model)
        .values(**values)
        .on_conflict_do_nothing(index_elements=conflict_columns)
    )
    return result.rowcount > 0
