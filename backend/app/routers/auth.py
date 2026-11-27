from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import (ADMIN, COORDINATOR, CLINICIAN, create_token, current_user, hash_password, oauth2,
                               require_roles, verify_password)
from app.models.core import Department, RevokedToken, Role, User
from app.services.common import audit
from app.services.serialize import user_dict

router = APIRouter(prefix="/api", tags=["auth & admin"])


class LoginIn(BaseModel):
    email: EmailStr
    password: str


@router.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.query(User).filter(User.email == body.email.lower()).first()
    if not u or not u.is_active or not verify_password(body.password, u.password_hash):
        audit(db, None, "auth.login_failed", "user", None, {"email": body.email})
        db.commit()
        raise HTTPException(401, "Incorrect email or password")
    audit(db, u, "auth.login", "user", u.id)
    db.commit()
    return {"access_token": create_token(u.id, u.role.name), "token_type": "bearer", "user": user_dict(u)}


@router.post("/auth/logout")
def logout(token: str = Depends(oauth2), user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.add(RevokedToken(token=token))
    audit(db, user, "auth.logout", "user", user.id)
    db.commit()
    return {"ok": True}


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    return user_dict(user)


# ---- administration: users & departments ----
@router.get("/departments")
def departments(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return [{"id": d.id, "name": d.name} for d in db.query(Department).order_by(Department.name)]


class DeptIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)


@router.post("/departments", status_code=201)
def add_department(body: DeptIn, db: Session = Depends(get_db), user: User = Depends(require_roles(ADMIN))):
    if db.query(Department).filter_by(name=body.name).first():
        raise HTTPException(409, "Department already exists")
    d = Department(name=body.name)
    db.add(d)
    audit(db, user, "department.create", "department", body.name)
    db.commit()
    return {"id": d.id, "name": d.name}


@router.get("/users")
def users(role: str | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = db.query(User).join(Role)
    if user.role.name != ADMIN:   # non-admins only need a directory of coordinators/clinicians for assignment
        q = q.filter(User.is_active)
    if role:
        q = q.filter(Role.name == role)
    return [user_dict(u) for u in q.order_by(User.full_name)]


class UserIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=10)
    role: str
    department_id: int | None = None


@router.post("/users", status_code=201)
def create_user(body: UserIn, db: Session = Depends(get_db), admin: User = Depends(require_roles(ADMIN))):
    role = db.query(Role).filter_by(name=body.role).first()
    if not role:
        raise HTTPException(422, "Unknown role")
    if db.query(User).filter_by(email=body.email.lower()).first():
        raise HTTPException(409, "Email already registered")
    u = User(email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(body.password),
             role_id=role.id, department_id=body.department_id)
    db.add(u)
    db.flush()
    audit(db, admin, "user.create", "user", u.id, {"role": body.role})
    db.commit()
    db.refresh(u)
    return user_dict(u)


class UserPatch(BaseModel):
    is_active: bool | None = None
    department_id: int | None = None
    role: str | None = None


@router.put("/users/{uid}")
def update_user(uid: int, body: UserPatch, db: Session = Depends(get_db), admin: User = Depends(require_roles(ADMIN))):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "User not found")
    if body.is_active is not None:
        if u.id == admin.id and not body.is_active:
            raise HTTPException(409, "You cannot deactivate yourself")
        u.is_active = body.is_active
    if body.department_id is not None:
        u.department_id = body.department_id
    if body.role:
        r = db.query(Role).filter_by(name=body.role).first()
        if not r:
            raise HTTPException(422, "Unknown role")
        u.role_id = r.id
    audit(db, admin, "user.update", "user", u.id, body.model_dump(exclude_none=True))
    db.commit()
    db.refresh(u)
    return user_dict(u)
