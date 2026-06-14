from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from database import get_db, CertificadoGerado

validacao_router = APIRouter()


@validacao_router.get("/{identificador}")
async def validar(identificador: str, db: Session = Depends(get_db)):
    """
    Valida certificado por hash SHA-256 ou codigo (CERT-2026-000001).
    Acessivel publicamente via /api/validacao/{identificador}
    """
    cert = db.query(CertificadoGerado).filter(
        (CertificadoGerado.hash_validacao == identificador) |
        (CertificadoGerado.codigo         == identificador.upper())
    ).first()

    if not cert:
        return {
            "valido":    False,
            "mensagem":  "Certificado nao encontrado."
        }

    return {
        "valido":            True,
        "nome_participante": cert.participante.nome,
        "evento":            cert.evento.nome_evento,
        "cidade":            cert.evento.cidade,
        "data_emissao":      str(cert.data_geracao),
        "codigo":            cert.codigo,
        "mensagem":          "Certificado valido e autentico."
    }