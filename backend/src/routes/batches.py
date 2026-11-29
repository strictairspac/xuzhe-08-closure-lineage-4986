from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from src.repositories.batches import archive_batch, create_batch, list_batches, read_batch
from src.schemas.jobs import BatchCreate
from src.security.access import Actor, actor, can_write, is_admin


router = APIRouter(prefix="/api/batches", tags=["inputs"])


@router.get("", dependencies=[Depends(actor)])
def batches(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    return {"items": list_batches(limit, offset), "limit": limit, "offset": offset}


@router.get("/{batch_id}", dependencies=[Depends(actor)])
def batch(batch_id: UUID):
    value = read_batch(str(batch_id))
    if value is None:
        raise HTTPException(404, "Input batch not found")
    return value


@router.post("", status_code=201)
def create(body: BatchCreate, current: Actor = Depends(can_write)):
    return create_batch(body.label, body.data.model_dump(mode="json"), current.email)


@router.post("/{batch_id}/archive")
def archive(batch_id: UUID, current: Actor = Depends(is_admin)):
    state = archive_batch(str(batch_id), current.email)
    if state is None:
        raise HTTPException(404, "Input batch not found")
    return state
