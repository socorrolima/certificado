from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from passlib.context import CryptContext
from jose import JWTError, jwt
from datetime import datetime, timedelta
from pydantic import BaseModel
from database import get_db, Admin, LogAuditoria

router     = APIRouter()
SECRET_KEY = "certificados-snas-mds-2026-secret"  # troque em producao
ALGORITHM  = "HS256"
EXPIRA_EM  = 8  # horas
pwd_ctx    = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2     = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


class TokenSchema(BaseModel):
    access_token: str
    token_type:   str
    admin_nome:   str


def verificar_senha(plain, hashed):
    return pwd_ctx.verify(plain, hashed)

def criar_token(data):
    p = data.copy()
    p["exp"] = datetime.utcnow() + timedelta(hours=EXPIRA_EM)
    return jwt.encode(p, SECRET_KEY, algorithm=ALGORITHM)

def obter_admin_atual(token: str = Depends(oauth2), db: Session = Depends(get_db)):
    exc = HTTPException(status_code=401, detail="Token invalido.",
                        headers={"WWW-Authenticate": "Bearer"})
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        aid = payload.get("sub")
        if not aid:
            raise exc
    except JWTError:
        raise exc
    admin = db.query(Admin).filter(Admin.id == int(aid), Admin.ativo == True).first()
    if not admin:
        raise exc
    return admin


@router.post("/login", response_model=TokenSchema)
async def login(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
    db:   Session                   = Depends(get_db)
):
    admin = db.query(Admin).filter(Admin.email == form.username).first()
    if not admin or not verificar_senha(form.password, admin.senha_hash):
        db.add(LogAuditoria(acao="login_falhou", descricao=form.username, ip=request.client.host))
        db.commit()
        raise HTTPException(401, "E-mail ou senha incorretos.")
    admin.ultimo_acesso = datetime.utcnow()
    db.add(LogAuditoria(acao="login_sucesso", descricao=admin.nome,
                        ip=request.client.host, admin_id=admin.id))
    db.commit()
    return TokenSchema(
        access_token = criar_token({"sub": str(admin.id)}),
        token_type   = "bearer",
        admin_nome   = admin.nome
    )


@router.get("/me")
async def me(admin: Admin = Depends(obter_admin_atual)):
    return {"id": admin.id, "nome": admin.nome, "email": admin.email}


@router.post("/trocar-senha")
async def trocar_senha(
    dados: dict,
    admin: Admin   = Depends(obter_admin_atual),
    db:    Session = Depends(get_db)
):
    if not verificar_senha(dados.get("senha_atual", ""), admin.senha_hash):
        raise HTTPException(400, "Senha atual incorreta.")
    nova = dados.get("nova_senha", "")
    if len(nova) < 6:
        raise HTTPException(400, "A nova senha deve ter pelo menos 6 caracteres.")
    admin.senha_hash = pwd_ctx.hash(nova)
    db.commit()
    return {"ok": True, "msg": "Senha alterada com sucesso."}