from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from sqlalchemy.orm import Session
from sqlalchemy import func
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
import pandas as pd, shutil, uuid, os
from database import get_db, Evento, Participante, CertificadoGerado, LogAuditoria
from rotas.auth import obter_admin_atual, Admin

router = APIRouter()
UP_P  = "uploads/planilhas"
UP_T  = "uploads/templates"
EXT_P = {".xlsx", ".xls", ".csv"}
EXT_T = {".png", ".jpg", ".jpeg"}


class EventoIn(BaseModel):
    nome_evento:       str
    cidade:            str
    periodo:           str
    carga_horaria:     str
    texto_certificado: str
    status:            Optional[str] = "ativo"


def _ev(db, eid):
    ev = db.query(Evento).filter(Evento.id == eid).first()
    if not ev:
        raise HTTPException(404, "Evento nao encontrado.")
    return ev

def _log(db, acao, desc, aid=None):
    db.add(LogAuditoria(acao=acao, descricao=desc, admin_id=aid))
    db.commit()

def _fmt(ev, db):
    tp = db.query(func.count(Participante.id)).filter(Participante.evento_id == ev.id).scalar()
    tc = db.query(func.count(CertificadoGerado.id)).filter(CertificadoGerado.evento_id == ev.id).scalar()
    d  = {c.name: getattr(ev, c.name) for c in Evento.__table__.columns}
    d.update(total_participantes=tp, total_certificados=tc)
    return d


@router.get("/eventos")
async def listar(db: Session = Depends(get_db), admin: Admin = Depends(obter_admin_atual)):
    return [_fmt(ev, db) for ev in db.query(Evento).order_by(Evento.criado_em.desc()).all()]


@router.post("/eventos")
async def criar(d: EventoIn, db: Session = Depends(get_db), admin: Admin = Depends(obter_admin_atual)):
    ev = Evento(**d.dict())
    db.add(ev); db.commit(); db.refresh(ev)
    _log(db, "evento_criado", ev.nome_evento, admin.id)
    return _fmt(ev, db)


@router.put("/eventos/{eid}")
async def atualizar(eid: int, d: EventoIn, db: Session = Depends(get_db), admin: Admin = Depends(obter_admin_atual)):
    ev = _ev(db, eid)
    for k, v in d.dict().items():
        setattr(ev, k, v)
    ev.atualizado_em = datetime.utcnow()
    db.commit(); db.refresh(ev)
    return _fmt(ev, db)


@router.delete("/eventos/{eid}")
async def excluir(eid: int, db: Session = Depends(get_db), admin: Admin = Depends(obter_admin_atual)):
    ev = _ev(db, eid)
    nome = ev.nome_evento
    db.delete(ev); db.commit()
    _log(db, "evento_excluido", nome, admin.id)
    return {"ok": True, "msg": "Evento excluido."}


@router.post("/eventos/{eid}/duplicar")
async def duplicar(eid: int, db: Session = Depends(get_db), admin: Admin = Depends(obter_admin_atual)):
    ev  = _ev(db, eid)
    novo = Evento(
        nome_evento       = ev.nome_evento + " (copia)",
        cidade            = ev.cidade,
        periodo           = ev.periodo,
        carga_horaria     = ev.carga_horaria,
        texto_certificado = ev.texto_certificado,
        template_path     = ev.template_path,
        status            = "inativo"
    )
    db.add(novo); db.commit(); db.refresh(novo)
    return _fmt(novo, db)


@router.post("/eventos/{eid}/planilha")
async def up_planilha(
    eid:     int,
    arquivo: UploadFile = File(...),
    db:      Session    = Depends(get_db),
    admin:   Admin      = Depends(obter_admin_atual)
):
    _ev(db, eid)
    ext  = os.path.splitext(arquivo.filename)[1].lower()
    if ext not in EXT_P:
        raise HTTPException(400, "Formato invalido. Use: .xlsx .xls .csv")
    path = os.path.join(UP_P, str(uuid.uuid4()) + ext)
    with open(path, "wb") as f:
        shutil.copyfileobj(arquivo.file, f)
    try:
        df = pd.read_csv(path, dtype=str) if ext == ".csv" else pd.read_excel(path, dtype=str)
    except Exception as e:
        os.remove(path)
        raise HTTPException(400, str(e))
    cols = {c.strip().lower(): c for c in df.columns}
    if "nome" not in cols:
        raise HTTPException(400, "Coluna 'Nome' nao encontrada na planilha.")
    cn = cols["nome"]
    cm = cols.get("municipio") or cols.get("municipio")
    df = df.dropna(subset=[cn])
    df[cn] = df[cn].str.strip()
    if df.empty:
        raise HTTPException(400, "Planilha sem participantes validos.")
    dups = df[df.duplicated(subset=[cn], keep=False)][cn].unique().tolist()
    db.query(Participante).filter(Participante.evento_id == eid).delete()
    for _, row in df.drop_duplicates(subset=[cn]).iterrows():
        db.add(Participante(
            evento_id = eid,
            nome      = row[cn],
            municipio = str(row[cm]).strip() if cm and pd.notna(row.get(cm)) else None
        ))
    db.commit()
    _log(db, "planilha_importada", str(eid), admin.id)
    importados = len(df.drop_duplicates(subset=[cn]))
    return {"ok": True, "importados": importados, "duplicatas": dups,
            "msg": str(importados) + " participantes importados."}


@router.post("/eventos/{eid}/template")
async def up_template(
    eid:     int,
    arquivo: UploadFile = File(...),
    db:      Session    = Depends(get_db),
    admin:   Admin      = Depends(obter_admin_atual)
):
    ev  = _ev(db, eid)
    ext = os.path.splitext(arquivo.filename)[1].lower()
    if ext not in EXT_T:
        raise HTTPException(400, "Formato invalido. Use: .png .jpg .jpeg")
    if ev.template_path and os.path.exists(ev.template_path):
        os.remove(ev.template_path)
    nome = "evento_" + str(eid) + "_" + str(uuid.uuid4()) + ext
    path = os.path.join(UP_T, nome)
    with open(path, "wb") as f:
        shutil.copyfileobj(arquivo.file, f)
    ev.template_path = path
    db.commit()
    return {"ok": True, "caminho": "/uploads/templates/" + nome}


@router.get("/eventos/{eid}/participantes")
async def participantes(eid: int, db: Session = Depends(get_db), admin: Admin = Depends(obter_admin_atual)):
    _ev(db, eid)
    return [{"id": p.id, "nome": p.nome, "municipio": p.municipio}
            for p in db.query(Participante)
            .filter(Participante.evento_id == eid)
            .order_by(Participante.nome).all()]


@router.get("/logs")
async def logs(limite: int = 50, db: Session = Depends(get_db), admin: Admin = Depends(obter_admin_atual)):
    return [{"acao": l.acao, "descricao": l.descricao, "ip": l.ip, "em": str(l.criado_em)}
            for l in db.query(LogAuditoria)
            .order_by(LogAuditoria.criado_em.desc()).limit(limite).all()]