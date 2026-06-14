from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, Boolean, ForeignKey
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship
from datetime import datetime
import os

DATABASE_URL = "sqlite:///./banco/certificados.db"
os.makedirs("banco", exist_ok=True)

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Admin(Base):
    __tablename__ = "admins"
    id            = Column(Integer, primary_key=True)
    nome          = Column(String(100), nullable=False)
    email         = Column(String(150), unique=True, nullable=False, index=True)
    senha_hash    = Column(String(255), nullable=False)
    ativo         = Column(Boolean, default=True)
    criado_em     = Column(DateTime, default=datetime.utcnow)
    ultimo_acesso = Column(DateTime, nullable=True)


class Evento(Base):
    __tablename__ = "eventos"
    id                = Column(Integer, primary_key=True)
    nome_evento       = Column(String(200), nullable=False)
    cidade            = Column(String(100), nullable=False)
    periodo           = Column(String(100), nullable=False)
    carga_horaria     = Column(String(50),  nullable=False)
    texto_certificado = Column(Text,        nullable=False)
    template_path     = Column(String(500), nullable=True)
    status            = Column(String(20),  default="ativo")
    criado_em         = Column(DateTime,    default=datetime.utcnow)
    atualizado_em     = Column(DateTime,    default=datetime.utcnow, onupdate=datetime.utcnow)
    participantes     = relationship("Participante",      back_populates="evento", cascade="all, delete")
    certificados      = relationship("CertificadoGerado", back_populates="evento", cascade="all, delete")


class Participante(Base):
    __tablename__ = "participantes"
    id           = Column(Integer, primary_key=True)
    evento_id    = Column(Integer, ForeignKey("eventos.id", ondelete="CASCADE"), nullable=False)
    nome         = Column(String(200), nullable=False)
    municipio    = Column(String(150), nullable=True)
    importado_em = Column(DateTime, default=datetime.utcnow)
    evento       = relationship("Evento",            back_populates="participantes")
    certificados = relationship("CertificadoGerado", back_populates="participante")


class CertificadoGerado(Base):
    __tablename__   = "certificados_gerados"
    id              = Column(Integer, primary_key=True)
    participante_id = Column(Integer, ForeignKey("participantes.id"), nullable=False)
    evento_id       = Column(Integer, ForeignKey("eventos.id"),       nullable=False)
    codigo          = Column(String(30), unique=True, nullable=False)
    hash_validacao  = Column(String(64), unique=True, nullable=False)
    data_geracao    = Column(DateTime, default=datetime.utcnow)
    participante    = relationship("Participante", back_populates="certificados")
    evento          = relationship("Evento",       back_populates="certificados")


class LogAuditoria(Base):
    __tablename__ = "logs_auditoria"
    id        = Column(Integer, primary_key=True)
    acao      = Column(String(100), nullable=False)
    descricao = Column(Text,        nullable=True)
    ip        = Column(String(50),  nullable=True)
    admin_id  = Column(Integer,     nullable=True)
    criado_em = Column(DateTime,    default=datetime.utcnow)


def criar_banco():
    Base.metadata.create_all(bind=engine)
    _criar_admin_padrao()

def _criar_admin_padrao():
    from passlib.context import CryptContext
    pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
    db = SessionLocal()
    try:
        if not db.query(Admin).filter(Admin.email == "admin@mds.gov.br").first():
            db.add(Admin(
                nome       = "Administrador",
                email      = "admin@mds.gov.br",
                senha_hash = pwd.hash("admin123")
            ))
            db.commit()
            print("Admin criado: admin@mds.gov.br / admin123")
    finally:
        db.close()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()