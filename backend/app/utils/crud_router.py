from typing import Callable, Type

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import func, inspect, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import Base, get_db
from app.schemas.common import Page


def _referencing_columns(model, id_field: str) -> list[tuple]:
    """Every (table, column) elsewhere in the schema whose foreign key points at this
    model's primary key - read straight off the ORM metadata rather than hand-maintained
    per table, so it stays correct as the schema grows. Used by the delete endpoint below to
    decide, generically, whether a record is safe to actually remove."""
    target_table, target_col = model.__tablename__, id_field
    refs = []
    for table in Base.metadata.sorted_tables:
        for fk in table.foreign_keys:
            if fk.column.table.name == target_table and fk.column.name == target_col:
                refs.append((table, fk.parent.name))
    return refs


def _primary_key_name(model) -> str:
    return inspect(model).primary_key[0].name


def make_crud_router(
    *,
    model,
    id_field: str,
    create_schema: Type[BaseModel],
    update_schema: Type[BaseModel],
    read_schema: Type[BaseModel],
    prefix: str,
    tags: list[str],
    read_role,
    write_role,
    search_field: str | None = None,
    search_fields: list[str] | None = None,
    search_join: tuple[Type, str, str] | None = None,
    filter_fields: list[str] | None = None,
    before_create: Callable[[dict, Session], dict] | None = None,
    before_update: Callable[[dict, object, Session], dict] | None = None,
) -> APIRouter:
    """Shared CRUD for the simple master tables: list (paginated+search), get, create, update, disable.

    Disable (DELETE) flips `status` to False rather than removing the row, since master
    records already referenced by orders must not be hard-deleted.

    `filter_fields` lets the list endpoint also accept an exact-match filter on a parent FK
    column, e.g. platform_accounts filtered by platform_id, models by brand_id, variants by
    model_id. Needed once a table has enough rows that a search box has to be scoped to a
    parent (searching "128GB" across every variant of every model is meaningless) - see
    SearchableSelect.jsx on the frontend, which is what actually calls this.

    `search_fields` (in addition to the single-column `search_field`) OR-matches the search
    term across several columns at once - e.g. variants match on spec, color, or SKU code,
    so typing a code into the same search box that matches product text still finds it.

    `search_join` extends that OR-match onto a parent table's own column via a subquery
    (never a real join, so it can't duplicate rows) - e.g. variants also match the parent
    Model's name, since "search for this variant" naturally includes "by typing the
    product name", not just its own spec/color/code. Takes
    (related_model, this_model's_fk_field_name, related_model's_search_column_name).

    `before_create` lets a specific table fill in a field server-side before insert (e.g.
    auto-generating a variant's SKU when left blank) without every table's router carrying
    that logic. `before_update` is the same idea for edits - it receives the existing item
    too, so e.g. clearing the Code field and saving regenerates one rather than leaving it
    permanently blank.
    """
    router = APIRouter(prefix=prefix, tags=tags)
    all_search_fields = ([search_field] if search_field else []) + (search_fields or [])
    referencing_columns = _referencing_columns(model, id_field)

    @router.get("", response_model=Page[read_schema])
    def list_items(
        request: Request,
        page: int = Query(1, ge=1),
        page_size: int = Query(50, ge=1, le=500),
        search: str | None = None,
        active_only: bool = False,
        db: Session = Depends(get_db),
        _user=Depends(read_role),
    ):
        query = db.query(model)
        if active_only:
            query = query.filter(model.status.is_(True))
        if search and (all_search_fields or search_join):
            conditions = [getattr(model, f).ilike(f"%{search}%") for f in all_search_fields]
            if search_join:
                related_model, fk_field, related_search_field = search_join
                related_pk = getattr(related_model, _primary_key_name(related_model))
                matching_ids = select(related_pk).where(getattr(related_model, related_search_field).ilike(f"%{search}%"))
                conditions.append(getattr(model, fk_field).in_(matching_ids))
            query = query.filter(or_(*conditions))
        for field in filter_fields or []:
            raw_value = request.query_params.get(field)
            if raw_value:
                try:
                    typed_value = int(raw_value)
                except ValueError:
                    raise HTTPException(status_code=422, detail=f"'{field}' must be an integer id")
                query = query.filter(getattr(model, field) == typed_value)
        total = query.count()
        pk = getattr(model, id_field)
        items = query.order_by(pk).offset((page - 1) * page_size).limit(page_size).all()
        pages = max(1, (total + page_size - 1) // page_size)
        return Page(items=items, total=total, page=page, page_size=page_size, pages=pages)

    @router.get("/{item_id}", response_model=read_schema)
    def get_item(item_id: int, db: Session = Depends(get_db), _user=Depends(read_role)):
        item = db.get(model, item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Not found")
        return item

    @router.post("", response_model=read_schema, status_code=201)
    def create_item(payload: create_schema, db: Session = Depends(get_db), _user=Depends(write_role)):
        data = payload.model_dump()
        if before_create:
            data = before_create(data, db)
        item = model(**data)
        db.add(item)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="A record with these values already exists") from exc
        db.refresh(item)
        return item

    @router.put("/{item_id}", response_model=read_schema)
    def update_item(
        item_id: int, payload: update_schema, db: Session = Depends(get_db), _user=Depends(write_role)
    ):
        item = db.get(model, item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Not found")
        data = payload.model_dump(exclude_unset=True)
        if before_update:
            data = before_update(data, item, db)
        for key, value in data.items():
            setattr(item, key, value)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="A record with these values already exists") from exc
        db.refresh(item)
        return item

    @router.delete("/{item_id}")
    def delete_or_disable_item(item_id: int, db: Session = Depends(get_db), _user=Depends(write_role)):
        """Actually deletes the row when nothing else in the schema references it - a mistaken
        or duplicate entry with no orders/variants/etc. against it yet is gone for good, not
        left cluttering the list as "disabled". The moment anything real depends on it,
        deleting would either violate the foreign key or silently orphan that history, so it
        falls back to the old disable-in-place behavior and says exactly why."""
        item = db.get(model, item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Not found")

        blockers = []
        for table, fk_col in referencing_columns:
            count = db.execute(
                select(func.count()).select_from(table).where(table.c[fk_col] == item_id)
            ).scalar()
            if count:
                label = table.name.replace("_", " ")
                blockers.append(f"{count} {label}{'s' if count != 1 else ''}")

        if blockers:
            item.status = False
            db.commit()
            reason = f"Still used by {', '.join(blockers)}, so it can't be deleted without losing that history - disabled instead."
            return {"deleted": False, "disabled": True, "message": reason}

        db.delete(item)
        db.commit()
        return {"deleted": True, "disabled": False, "message": "Deleted."}

    return router
