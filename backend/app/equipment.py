from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import Principal, actor, admin, audit
from .db import Equipment, Maintenance, session
from .schemas import EquipmentCode, EquipmentInput, MaintenanceInput

router = APIRouter(prefix="/equipment", tags=["equipment"])


def equipment_summary(equipment: Equipment) -> dict:
    return {"code": equipment.code, "name": equipment.name, "description": equipment.description}


def maintenance_summary(record: Maintenance) -> dict:
    return {"id": record.id, "serviced_on": record.serviced_on, "description": record.description}


def load_equipment(db: Session, principal: Principal, code: str) -> Equipment | None:
    return db.get(Equipment, (principal.tenant, code))


def load_maintenance(db: Session, principal: Principal, code: str) -> list[Maintenance]:
    return list(
        db.scalars(
            select(Maintenance)
            .where(Maintenance.tenant == principal.tenant, Maintenance.equipment_code == code)
            .order_by(Maintenance.serviced_on.desc(), Maintenance.id)
            .limit(100)
        )
    )


@router.get("")
def equipment(principal: Principal = Depends(actor), db: Session = Depends(session)):
    return [
        equipment_summary(row)
        for row in db.scalars(
            select(Equipment).where(Equipment.tenant == principal.tenant).order_by(Equipment.code)
        )
    ]


@router.post("", status_code=201)
def add_equipment(
    body: EquipmentInput, principal: Principal = Depends(admin), db: Session = Depends(session)
):
    row = Equipment(tenant=principal.tenant, **body.model_dump(exclude={"confirmed"}))
    db.add(row)
    audit(db, principal, "equipment.create", row.code)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Equipment code already exists") from exc
    return equipment_summary(row)


@router.get("/{code}")
def get_equipment(code: EquipmentCode, principal: Principal = Depends(actor), db: Session = Depends(session)):
    row = load_equipment(db, principal, code)
    if row is None:
        raise HTTPException(404, "Equipment not found")
    return equipment_summary(row)


@router.get("/{code}/maintenance")
def maintenance(code: EquipmentCode, principal: Principal = Depends(actor), db: Session = Depends(session)):
    if load_equipment(db, principal, code) is None:
        raise HTTPException(404, "Equipment not found")
    return [maintenance_summary(row) for row in load_maintenance(db, principal, code)]


@router.post("/{code}/maintenance", status_code=201)
def add_maintenance(
    code: EquipmentCode,
    body: MaintenanceInput,
    principal: Principal = Depends(admin),
    db: Session = Depends(session),
):
    if load_equipment(db, principal, code) is None:
        raise HTTPException(404, "Equipment not found")
    row = Maintenance(tenant=principal.tenant, equipment_code=code, **body.model_dump(exclude={"confirmed"}))
    db.add(row)
    audit(db, principal, "maintenance.create", code)
    db.commit()
    return maintenance_summary(row)
