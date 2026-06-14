from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from datetime import datetime
import unicodedata, hashlib, uuid, re, os, base64
from database import get_db, Evento, Participante, CertificadoGerado

router = APIRouter()


def normalizar(t):
    if not t: return ""
    t = t.strip().lower()
    t = unicodedata.normalize("NFD", t)
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t)


def similaridade(a, b):
    a, b = normalizar(a), normalizar(b)
    if a == b: return 1.0
    if a in b or b in a: return 0.9
    pa, pb = set(a.split()), set(b.split())
    comuns  = pa & pb
    return len(comuns) / max(len(pa), len(pb)) if comuns else 0.0


def gerar_codigo(db):
    ano   = datetime.utcnow().year
    total = db.query(CertificadoGerado).count()
    return "CERT-" + str(ano) + "-" + str(total + 1).zfill(6)


def gerar_hash(pid, eid):
    raw = str(pid) + "-" + str(eid) + "-" + str(uuid.uuid4())
    return hashlib.sha256(raw.encode()).hexdigest()


def preencher(tmpl, dados):
    for k, v in dados.items():
        tmpl = tmpl.replace("{" + k + "}", v or "")
    return tmpl


def imagem_para_base64(caminho: str) -> str:
    """Lê imagem do disco e retorna string base64 com data URL."""
    if not caminho or not os.path.exists(caminho):
        return None
    ext = os.path.splitext(caminho)[1].lower().replace(".", "")
    if ext == "jpg": ext = "jpeg"
    with open(caminho, "rb") as f:
        dados = base64.b64encode(f.read()).decode("utf-8")
    return f"data:image/{ext};base64,{dados}"


@router.get("/eventos")
async def eventos_publicos(db: Session = Depends(get_db)):
    evs = db.query(Evento).filter(Evento.status == "ativo").order_by(Evento.nome_evento).all()
    return [{"id": ev.id, "nome_evento": ev.nome_evento,
             "cidade": ev.cidade, "periodo": ev.periodo} for ev in evs]


@router.post("/buscar")
async def buscar(dados: dict, db: Session = Depends(get_db)):
    nome = dados.get("nome", "")
    eid  = dados.get("evento_id")

    evento = db.query(Evento).filter(Evento.id == eid, Evento.status == "ativo").first()
    if not evento:
        raise HTTPException(404, "Evento nao encontrado.")

    parts = db.query(Participante).filter(Participante.evento_id == eid).all()
    if not parts:
        return {"encontrado": False, "mensagem": "Evento sem participantes cadastrados."}

    nb  = normalizar(nome)
    enc = next((p for p in parts if normalizar(p.nome) == nb), None)

    if not enc:
        best, score = None, 0.0
        for p in parts:
            s = similaridade(nome, p.nome)
            if s > score:
                score, best = s, p
        if score >= 0.85:
            enc = best

    if not enc:
        return {
            "encontrado": False,
            "mensagem": "Nome nao encontrado. Verifique a grafia ou entre em contato com a organizacao."
        }

    cert = db.query(CertificadoGerado).filter(
        CertificadoGerado.participante_id == enc.id,
        CertificadoGerado.evento_id       == evento.id
    ).first()

    if not cert:
        cert = CertificadoGerado(
            participante_id = enc.id,
            evento_id       = evento.id,
            codigo          = gerar_codigo(db),
            hash_validacao  = gerar_hash(enc.id, evento.id)
        )
        db.add(cert)
        db.commit()

    texto = preencher(evento.texto_certificado, {
        "Nome":          enc.nome,
        "Municipio":     enc.municipio or "",
        "Cidade":        evento.cidade,
        "Data":          evento.periodo,
        "Carga_Horaria": evento.carga_horaria,
        "Carga Horaria": evento.carga_horaria,
    })

    # Envia imagem como base64 — elimina problema de CORS no canvas
    template_b64 = imagem_para_base64(evento.template_path)

    return {
        "encontrado":        True,
        "nome_participante": enc.nome,
        "municipio":         enc.municipio,
        "evento":            evento.nome_evento,
        "texto_gerado":      texto,
        "template_b64":      template_b64,      # base64 em vez de URL
        "template_url":      None,
        "codigo":            cert.codigo,
        "hash_validacao":    cert.hash_validacao
    }