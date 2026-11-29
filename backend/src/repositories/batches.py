from sqlalchemy import func, null, select

from src.constants import Action, Status
from src.database import engine
from src.encoding import checksum, new_id, now_ms
from src.models import inputs, runs
from src.repositories.audit import record
from src.services.archive import ArchiveError, store


def create_batch(label: str, payload: dict, owner: str):
    row = {
        "id": new_id(), "label": label, "owner": owner, "payload": payload,
        "checksum": checksum(payload), "is_demo": False, "created_at_ms": now_ms(),
    }
    with engine.begin() as connection:
        connection.execute(inputs.insert().values(**row))
        record(connection, owner, Action.NEW_INPUT, row["id"])
    return row


def read_batch(batch_id: str):
    with engine.connect() as connection:
        row = connection.execute(select(inputs).where(inputs.c.id == batch_id)).mappings().first()
        if row is None:
            return None
        batch = dict(row)
    if batch["payload"] is None:
        document = store.get(batch_id)
        if document["checksum"] != batch["checksum"]:
            raise ArchiveError(f"Archive copy for {batch_id} does not match the online checksum")
        batch["payload"] = document["payload"]
    return batch


def list_batches(limit: int, offset: int):
    columns = [column for column in inputs.c if column.name != "payload"]
    query = select(*columns).order_by(inputs.c.created_at_ms.desc(), inputs.c.id.desc())
    with engine.connect() as connection:
        return [dict(row) for row in connection.execute(query.limit(limit).offset(offset)).mappings()]


def release_payload_if_idle(connection, batch_id: str) -> None:
    """Free the online payload once archived and no accepted run still needs it."""
    connection.execute(select(inputs.c.id).where(inputs.c.id == batch_id).with_for_update())
    waiting = select(func.count()).select_from(runs).where(
        runs.c.input_id == batch_id, runs.c.status.in_([Status.QUEUED, Status.RUNNING]),
    )
    if connection.execute(waiting).scalar_one() == 0:
        connection.execute(
            inputs.update().where(inputs.c.id == batch_id, inputs.c.archived_at_ms.is_not(None))
            .values(payload=null())
        )


def archive_batch(batch_id: str, actor: str):
    with engine.connect() as connection:
        row = connection.execute(select(inputs).where(inputs.c.id == batch_id)).mappings().first()
    if row is None:
        return None
    if row["payload"] is not None:
        store.put({
            "id": row["id"], "label": row["label"], "owner": row["owner"],
            "checksum": row["checksum"], "payload": row["payload"],
            "is_demo": row["is_demo"], "created_at_ms": row["created_at_ms"],
        })
    else:
        store.get(batch_id)  # payload already released; the copy must still verify
    archived_at_ms = row["archived_at_ms"]
    with engine.begin() as connection:
        sealed = connection.execute(
            select(inputs.c.archived_at_ms).where(inputs.c.id == batch_id).with_for_update()
        ).mappings().one()
        if sealed["archived_at_ms"] is None:
            archived_at_ms = now_ms()
            connection.execute(
                inputs.update().where(inputs.c.id == batch_id).values(archived_at_ms=archived_at_ms)
            )
            record(connection, actor, Action.ARCHIVE, batch_id)
        release_payload_if_idle(connection, batch_id)
        payload_online = connection.execute(
            select(inputs.c.payload).where(inputs.c.id == batch_id)
        ).scalar_one() is not None
    return {"id": batch_id, "archived_at_ms": archived_at_ms, "payload_online": payload_online}
