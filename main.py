from contextlib import asynccontextmanager
from typing import Annotated
from datetime import datetime

from pydantic import BaseModel, ConfigDict
from fastapi import FastAPI, HTTPException, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from database import Base, engine, get_db
from models import Application, Status, Event
from classifier import RANK, classify_email, find_matching_application

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield
 
app = FastAPI(lifespan=lifespan)

DbSession = Annotated[Session, Depends(get_db)]

class ApplicationCreate(BaseModel):
    company: str
    role: str
    job_url: str | None = None
    status: Status = Status.applied

class ApplicationUpdate(BaseModel):
    company: str | None = None
    role: str | None = None
    job_url: str | None = None
    status: Status | None = None

class ApplicationRead(ApplicationCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int

class EventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    type: str
    content: str
    created_at: datetime

class EmailIn(BaseModel):
    sender: str
    subject: str
    body: str

class EmailResult(BaseModel):
    application_id: int
    company: str
    detected_status: Status | None
    previous_status: Status
    new_status: Status
    changed: bool


def get_or_404(db: Session, application_id: int) -> Application:
    application = db.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return application

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/applications", response_model=ApplicationRead, status_code=201)
def create_application(data: ApplicationCreate, db: DbSession):
    application = Application(**data.model_dump())
    db.add(application)
    db.commit()
    db.refresh(application)
    return application

@app.get("/applications", response_model=list[ApplicationRead])
def list_applications(db: DbSession, status: Status | None = None):
    query = select(Application)
    if status is not None:
        query = query.where(Application.status == status)
    return db.scalars(query.order_by(Application.id)).all()

@app.get("/applications/{application_id}", response_model=ApplicationRead)
def get_application(application_id: int, db: DbSession):
    return get_or_404(db, application_id)

@app.patch("/applications/{application_id}", response_model=ApplicationRead)
def update_application(application_id: int, data: ApplicationUpdate, db: DbSession):
    application = get_or_404(db, application_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(application, field, value)
    db.commit()
    db.refresh(application)
    return application

@app.delete("/applications/{application_id}", status_code=204)
def delete_application(application_id: int, db: DbSession):
    application = get_or_404(db, application_id)
    db.delete(application)
    db.commit

@app.get("/applications/{application_id}/events", response_model=list[EventRead])
def list_events(application_id: int, db: DbSession):
    get_or_404(db, application_id)
    query = (
        select(Event)
        .where(Event.application_id == application_id)
        .order_by(Event.id)
    )
    return db.scalars(query).all()

@app.post("/emails", response_model=EmailResult)
def ingest_email(email: EmailIn, db: DbSession):
    applications = db.scalars(select(Application)).all()
    application = find_matching_application(
        applications, f"{email.sender} {email.subject} {email.body}"
    )
    if application is None:
        raise HTTPException(status_code=404, detail= "No matching application found")

    previous = application.status
    detected = classify_email(f"{email.subject} {email.body}")

    db.add(
        Event(
            application_id=application.id,
            type="email",
            content=f"{email.subject}\n\n{email.body}",
        )
    )

    if detected is not None and RANK[detected] > RANK[previous]:
        application.status = detected
        db.add(
            Event(
                application_id=application.id,
                type="status_change",
                content=f"{previous.value} -> {detected.value}",
            )
        )

    db.commit()
    db.refresh(application)

    return EmailResult(
        application_id=application.id,
        company=application.company,
        detected_status=detected,
        previous_status=previous,
        new_status=application.status,
        changed=application.status != previous,
    )