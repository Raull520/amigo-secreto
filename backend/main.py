"""
Gift Exchange (Amigo Secreto) - API.

Responsabilidades:
  1. Encontrar UN ciclo hamiltoniano (una sola cadena cerrada de regalos) que
     respete todas las restricciones: blacklist (aristas prohibidas) y
     whitelist (aristas forzadas).
  2. Enviar las asignaciones por email (SMTP).

El motor de sorteo es NP-completo en su forma general (ciclo hamiltoniano),
por eso se resuelve con backtracking dirigido por restricciones, barajando el
orden de candidatos para que cada sorteo sea distinto pero siempre válido.
"""

from __future__ import annotations

import os
import random
import smtplib
import time
from email.message import EmailMessage as MIMEMessage
from typing import List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

MAX_SEARCH_STEPS = 5_000_000

# Límite defensivo de participantes (la búsqueda es exponencial en el peor caso).
MAX_PARTICIPANTS = 60


# --------------------------------------------------------------------------- #
# Esquemas (contratos de la API)
# --------------------------------------------------------------------------- #
class Participant(BaseModel):
    name: str = Field(..., min_length=1)
    email: str = Field(..., min_length=3)
    intro: Optional[str] = ""
    descriptor: Optional[str] = ""


class Rule(BaseModel):
    giver: str
    receiver: str


class DrawRequest(BaseModel):
    participants: List[Participant]
    blacklist: List[Rule] = Field(default_factory=list)
    whitelist: List[Rule] = Field(default_factory=list)
    seed: Optional[int] = None


class Assignment(BaseModel):
    giver: str
    email: str
    receiver: str
    message: str = ""


class DrawResponse(BaseModel):
    assignments: List[Assignment]
    message_template: str


# --------------------------------------------------------------------------- #
# Contratos de la API de envío
# --------------------------------------------------------------------------- #
class EmailAccount(BaseModel):
    """Credenciales SMTP. Para Gmail: smtp.gmail.com:587 + contraseña de aplicación."""

    host: str = Field(..., min_length=1)
    port: int = 587
    username: str = Field(..., min_length=1)  # casilla desde la que se envía
    password: str = Field(..., min_length=1)  # contraseña de aplicación
    from_name: str = "Gift Exchange"


class EmailTarget(BaseModel):
    """Un correo concreto: destinatario, asunto y cuerpo."""

    label: str = Field(..., min_length=1)
    email: str = Field(..., min_length=3)
    subject: str = "🎄 Tu amigo secreto"
    body: str = Field(..., min_length=1)


class EmailSendRequest(BaseModel):
    account: EmailAccount
    messages: List[EmailTarget]
    # El plan B del líder viaja en un correo APARTE, nunca mezclado con el sorteo.
    backup_message: Optional[EmailTarget] = None


class EmailSendResult(BaseModel):
    label: str
    email: str
    kind: str = "assignment"  # assignment | backup
    ok: bool
    detail: str


class EmailSendResponse(BaseModel):
    sent: int
    failed: int
    results: List[EmailSendResult]


# --------------------------------------------------------------------------- #
# Motor de sorteo
# --------------------------------------------------------------------------- #
def _build_graph(
    names: List[str],
    blacklist: List[Rule],
    whitelist: List[Rule],
):
    """Construye el grafo dirigido con aristas forzadas y prohibidas."""
    n = len(names)
    index = {name: i for i, name in enumerate(names)}
    forced: List[Optional[int]] = [None] * n          # arista de salida forzada
    forced_incoming: List[Optional[int]] = [None] * n  # arista de entrada forzada
    forbidden = [[False] * n for _ in range(n)]

    def resolve(name: str, label: str) -> int:
        if name not in index:
            raise ValueError(
                f"Regla inválida ({label}): '{name}' no es un participante registrado."
            )
        return index[name]

    # Blacklist -> aristas prohibidas (el auto-regalo ya está prohibido siempre).
    for rule in blacklist:
        g = resolve(rule.giver, "blacklist")
        r = resolve(rule.receiver, "blacklist")
        if g != r:
            forbidden[g][r] = True

    # Whitelist -> aristas forzadas. Debe ser un matching (grado 1 en ambos sentidos).
    for rule in whitelist:
        g = resolve(rule.giver, "whitelist")
        r = resolve(rule.receiver, "whitelist")
        if g == r:
            raise ValueError(
                f"Whitelist inválida: '{rule.giver}' no puede regalarse a sí mismo."
            )
        if forced[g] is not None and forced[g] != r:
            raise ValueError(
                f"Whitelist contradictoria: '{rule.giver}' ya tiene otra asignación fija."
            )
        if forced_incoming[r] is not None and forced_incoming[r] != g:
            raise ValueError(
                f"Whitelist contradictoria: '{rule.receiver}' ya recibe de otra persona fija."
            )
        forced[g] = r
        forced_incoming[r] = g

    # Una relación no puede ser forzada y prohibida a la vez.
    for g in range(n):
        target = forced[g]
        if target is not None and forbidden[g][target]:
            raise ValueError(
                f"Conflicto: '{names[g]}' tiene asignación fija a '{names[target]}' "
                f"pero esa misma relación está en la blacklist."
            )

    return n, forced, forbidden


def find_hamiltonian_cycle(
    names: List[str],
    blacklist: List[Rule],
    whitelist: List[Rule],
    seed: Optional[int] = None,
) -> List[int]:
    """Devuelve un orden [i0, i1, ..., ik] que forma UN ciclo cerrado único.

    Las aristas usadas son i0->i1, i1->i2, ..., ik->i0. Cada participante da
    exactamente un regalo y recibe exactamente uno, en una sola cadena.
    """
    n, forced, forbidden = _build_graph(names, blacklist, whitelist)
    if n < 2:
        raise ValueError("Se necesitan al menos 2 participantes para el sorteo.")
    if n > MAX_PARTICIPANTS:
        raise ValueError(f"Demasiados participantes (máximo {MAX_PARTICIPANTS}).")

    allowed = [[not forbidden[x][y] for y in range(n)] for x in range(n)]

    rng = random.Random(seed)
    start = 0
    path: List[int] = [start]
    visited = [False] * n
    visited[start] = True
    steps = 0

    def backtrack(current: int) -> bool:
        nonlocal steps
        steps += 1
        if steps > MAX_SEARCH_STEPS:
            raise RuntimeError("search_limit")

        if len(path) == n:
            # Cierre del ciclo: current -> start, respetando arista forzada.
            if forced[current] is not None and forced[current] != start:
                return False
            return allowed[current][start]

        forced_next = forced[current]
        if forced_next is not None:
            candidates = [forced_next]
        else:
            candidates = [y for y in range(n) if not visited[y] and allowed[current][y]]
            rng.shuffle(candidates)

        for nxt in candidates:
            if visited[nxt]:
                # Arista forzada que vuelve a un nodo ya usado => subciclo, no sirve.
                continue
            path.append(nxt)
            visited[nxt] = True
            if backtrack(nxt):
                return True
            visited[nxt] = False
            path.pop()
        return False

    if not backtrack(start):
        raise ValueError(
            "No existe una cadena cerrada válida con las reglas ingresadas. "
            "Revisá la blacklist/whitelist: probablemente bloqueaste todas las alternativas."
        )
    return path


DEFAULT_INTRO = (
    "¡Hola {name}! 🎄 Ya se ha realizado el sorteo. "
    "En el intercambio de este año, te toca regalarle a:"
)
DEFAULT_DESCRIPTOR = "{name}"


def build_message(giver: Participant, receiver: Participant) -> str:
    """Arma el mensaje final como:

        [Inicio de mensaje del que regala] + [Mensaje para quien le regala del receptor]

    Ej: "Epale Juancho, adivina que, te toco..." + "el sensacional Pedrito".
    Si algún campo queda vacío, se usa un texto por defecto.
    """
    intro = (giver.intro or "").strip() or DEFAULT_INTRO.format(name=giver.name)
    descriptor = (receiver.descriptor or "").strip() or DEFAULT_DESCRIPTOR.format(
        name=receiver.name
    )
    return f"{intro} {descriptor}"


# --------------------------------------------------------------------------- #
# Aplicación
# --------------------------------------------------------------------------- #
app = FastAPI(title="Gift Exchange API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {"service": "gift-exchange", "docs": "/docs"}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/draw", response_model=DrawResponse)
def draw(request: DrawRequest):
    names = [p.name.strip() for p in request.participants]
    if any(not name for name in names):
        raise HTTPException(status_code=400, detail="Todos los participantes deben tener nombre.")
    if len(set(names)) != len(names):
        raise HTTPException(
            status_code=400,
            detail="Los nombres de los participantes deben ser únicos.",
        )

    by_name = {p.name.strip(): p for p in request.participants}

    try:
        order = find_hamiltonian_cycle(
            names, request.blacklist, request.whitelist, request.seed
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError:
        raise HTTPException(
            status_code=422,
            detail=(
                "La búsqueda del sorteo superó el límite de intentos. "
                "Probá con menos reglas o revisá que no haya una combinación imposible."
            ),
        )

    assignments: List[Assignment] = []
    for position, giver_index in enumerate(order):
        receiver_index = order[(position + 1) % len(order)]
        giver = by_name[names[giver_index]]
        receiver = by_name[names[receiver_index]]
        assignments.append(
            Assignment(
                giver=giver.name,
                email=giver.email.strip(),
                receiver=receiver.name,
                message=build_message(giver, receiver),
            )
        )

    return DrawResponse(
        assignments=assignments,
        message_template="[Inicio de mensaje del que regala] + "
        "[Mensaje para quien le regala del receptor]",
    )


# --------------------------------------------------------------------------- #
# Envío por email (SMTP)
# --------------------------------------------------------------------------- #
def _close_quietly(server: Optional[smtplib.SMTP]) -> None:
    """Cierra la conexión ignorando errores; siempre devuelve None."""
    if server is None:
        return
    try:
        server.quit()
    except Exception:  # noqa: BLE001 - cerrar nunca debe romper el envío
        pass


def _open_smtp(account: EmailAccount) -> smtplib.SMTP:
    """Abre y autentica una conexión SMTP.

    Puerto 465 usa TLS directo (SMTP_SSL); cualquier otro puerto usa STARTTLS
    (587 y 25 son los habituales).
    """
    if account.port == 465:
        server: smtplib.SMTP = smtplib.SMTP_SSL(account.host, account.port, timeout=20)
    else:
        server = smtplib.SMTP(account.host, account.port, timeout=20)
    try:
        if account.port != 465:
            server.ehlo()
            server.starttls()
            server.ehlo()
        server.login(account.username.strip(), account.password)
    except Exception:
        _close_quietly(server)
        raise
    return server


def _build_email(account: EmailAccount, target: EmailTarget) -> MIMEMessage:
    sender = account.username.strip()
    message = MIMEMessage()
    message["From"] = (
        f"{account.from_name.strip()} <{sender}>" if account.from_name.strip() else sender
    )
    message["To"] = target.email.strip()
    message["Subject"] = target.subject
    message.set_content(target.body)
    return message


@app.post("/api/send-email", response_model=EmailSendResponse)
def send_email(request: EmailSendRequest):
    if not request.messages:
        raise HTTPException(status_code=400, detail="No hay mensajes para enviar.")

    # El plan B va primero y en su propio correo: si algo falla después,
    # el organizador ya tiene el mapeo completo como respaldo.
    queue: List[tuple] = []
    if request.backup_message is not None:
        queue.append((request.backup_message, "backup"))
    queue.extend((message, "assignment") for message in request.messages)

    results: List[EmailSendResult] = []
    sent = 0
    failed = 0
    server: Optional[smtplib.SMTP] = None
    fatal_detail = ""

    try:
        for target, kind in queue:
            if fatal_detail:
                # Ya sabemos que las credenciales no sirven: no reintentamos
                # la conexión una vez por cada destinatario.
                results.append(
                    EmailSendResult(
                        label=target.label,
                        email=target.email.strip(),
                        kind=kind,
                        ok=False,
                        detail=fatal_detail,
                    )
                )
                failed += 1
                continue

            ok = False
            detail = ""

            for _attempt in range(2):
                try:
                    if server is None:
                        server = _open_smtp(request.account)
                    server.send_message(_build_email(request.account, target))
                    ok, detail = True, "Enviado"
                    break
                except smtplib.SMTPAuthenticationError as exc:
                    server = _close_quietly(server)
                    fatal_detail = f"Autenticación rechazada: {exc}"
                    detail = fatal_detail
                    break
                except (smtplib.SMTPException, OSError) as exc:
                    # Conexión caída: se reintenta una vez reconectando.
                    server = _close_quietly(server)
                    detail = f"Error al enviar: {exc}"

            sent += 1 if ok else 0
            failed += 0 if ok else 1
            results.append(
                EmailSendResult(
                    label=target.label,
                    email=target.email.strip(),
                    kind=kind,
                    ok=ok,
                    detail=detail,
                )
            )
            time.sleep(0.5)  # ser amable con el proveedor de correo
    finally:
        _close_quietly(server)

    return EmailSendResponse(sent=sent, failed=failed, results=results)


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("main:app", host="127.0.0.1", port=port, reload=True)
