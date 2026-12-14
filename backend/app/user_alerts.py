"""Persoenliche Freitext-/Schweregrad-Alerts pro User (Self-Service + Admin-Verwaltung).

Getrennt von den globalen severity-basierten Email-Alerts in settings.py: jeder
eingeloggte User kann sich hier eigene Regeln anlegen ("Mail an mich, wenn im
Log von Host X der Text Y auftaucht" bzw. "... wenn dort mind. Severity crit
auftritt", optional zusaetzlich auf Facility/Programmname eingeschraenkt),
unabhaengig davon, ob der globale Schwellenwert in EmailSettings das abdecken
wuerde. Admins sehen zusaetzlich alle Alerts aller User und koennen sie fuer
andere anlegen/loeschen (z.B. auf Wunsch eines Users, der sich nicht selbst
einloggen will/kann). settings.py generiert daraus die rsyslog-Regeln, mail_digest.py
verschickt die Treffer als Sammelmail.
"""
import json
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status

from .audit import log_action
from .deps import get_current_user, require_role
from .models import UserRole, fake_users_db
from .schemas import UserAlert, UserAlertCreate

router       = APIRouter(prefix="/users/me/alerts", tags=["user-alerts"])
admin_router = APIRouter(prefix="/user-alerts", tags=["user-alerts-admin"])

SETTINGS_DIR     = Path("/etc/rsyslog-manager")
USER_ALERTS_JSON = SETTINGS_DIR / "user_alerts.json"

MAX_PATTERN_LEN      = 200
MAX_ALERTS_PER_USER  = 20


class AdminUserAlert(UserAlert):
    username: str


def _load_all() -> dict[str, list[dict]]:
    if USER_ALERTS_JSON.exists():
        try:
            return json.loads(USER_ALERTS_JSON.read_text())
        except Exception:
            pass
    return {}


def _save_all(data: dict[str, list[dict]]) -> None:
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    USER_ALERTS_JSON.write_text(json.dumps(data, indent=2))


def get_all_user_alerts() -> dict[str, list[UserAlert]]:
    """Fuer die Config-Generierung in settings.py."""
    return {u: [UserAlert(**a) for a in alerts] for u, alerts in _load_all().items()}


def _regenerate_conf() -> None:
    # Lazy Import, um einen Zirkelimport mit settings.py zu vermeiden
    # (settings.py importiert umgekehrt get_all_user_alerts() aus diesem Modul).
    from .settings import _write_user_alerts
    _write_user_alerts()


def _create_alert(username: str, data: UserAlertCreate) -> UserAlert:
    """Validiert, legt einen Alert fuer `username` an und regeneriert die rsyslog-Config.
    Gemeinsam genutzt von Self-Service- und Admin-Endpoints."""
    pattern  = data.pattern.strip()
    facility = data.facility.strip().lower()
    program  = data.program.strip()

    if not pattern and data.min_severity is None and not facility and not program:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Mindestens eines von Freitext, Schweregrad, Facility oder Programm angeben.")
    if len(pattern) > MAX_PATTERN_LEN:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Freitext zu lang (max. {MAX_PATTERN_LEN} Zeichen).")
    if len(program) > MAX_PATTERN_LEN:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Programmname zu lang (max. {MAX_PATTERN_LEN} Zeichen).")
    if len(facility) > 32:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Facility zu lang.")
    for field, value in (("Freitext", pattern), ("Programm", program), ("Facility", facility)):
        if "\n" in value or "\r" in value:
            # Verhindert, dass ein Zeilenumbruch spaeter aus der generierten
            # Kommentar-/Bedingungszeile in der rsyslog-Config ausbricht.
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail=f"{field} darf keine Zeilenumbrüche enthalten.")
    if data.min_severity is not None and not (0 <= data.min_severity <= 7):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Schweregrad muss zwischen 0 und 7 liegen.")

    all_alerts = _load_all()
    existing = all_alerts.setdefault(username, [])
    if len(existing) >= MAX_ALERTS_PER_USER:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Maximal {MAX_ALERTS_PER_USER} Alerts pro User erlaubt.")

    alert = UserAlert(
        id=uuid.uuid4().hex,
        pattern=pattern,
        min_severity=data.min_severity,
        facility=facility,
        program=program,
        hosts=[h.strip().lower() for h in data.hosts if h.strip()],
    )
    existing.append(alert.model_dump())
    _save_all(all_alerts)
    _regenerate_conf()
    return alert


def _delete_alert(username: str, alert_id: str) -> None:
    all_alerts = _load_all()
    existing = all_alerts.get(username, [])
    new_list = [a for a in existing if a.get("id") != alert_id]
    if len(new_list) == len(existing):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert nicht gefunden.")
    all_alerts[username] = new_list
    _save_all(all_alerts)
    _regenerate_conf()


# ── Self-Service (jeder eingeloggte User, nur eigene Alerts) ───────────────────

@router.get("", response_model=list[UserAlert])
def list_my_alerts(current_user: dict = Depends(get_current_user)):
    return [UserAlert(**a) for a in _load_all().get(current_user["username"], [])]


@router.post("", response_model=UserAlert, status_code=status.HTTP_201_CREATED)
def create_my_alert(
    data: UserAlertCreate,
    current_user: dict = Depends(get_current_user),
):
    username = current_user["username"]
    alert = _create_alert(username, data)
    log_action(username, "user_alert.create",
               f"pattern={alert.pattern!r} min_severity={alert.min_severity} "
               f"facility={alert.facility!r} program={alert.program!r} hosts={alert.hosts}")
    return alert


@router.delete("/{alert_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_alert(
    alert_id: str,
    current_user: dict = Depends(get_current_user),
):
    username = current_user["username"]
    _delete_alert(username, alert_id)
    log_action(username, "user_alert.delete", alert_id)


# ── Admin: Übersicht + Verwaltung über alle User-Alerts ─────────────────────────

@admin_router.get("", response_model=list[AdminUserAlert])
def list_all_alerts(_: dict = Depends(require_role([UserRole.admin]))):
    return [
        AdminUserAlert(**a, username=username)
        for username, alerts in _load_all().items()
        for a in alerts
    ]


@admin_router.post("/{username}", response_model=UserAlert, status_code=status.HTTP_201_CREATED)
def admin_create_alert(
    username: str,
    data: UserAlertCreate,
    current_user: dict = Depends(require_role([UserRole.admin])),
):
    if username not in fake_users_db:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Benutzer nicht gefunden.")
    alert = _create_alert(username, data)
    log_action(current_user["username"], "user_alert.admin_create",
               f"for={username} pattern={alert.pattern!r} min_severity={alert.min_severity} "
               f"facility={alert.facility!r} program={alert.program!r} hosts={alert.hosts}")
    return alert


@admin_router.delete("/{username}/{alert_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_alert(
    username: str,
    alert_id: str,
    current_user: dict = Depends(require_role([UserRole.admin])),
):
    _delete_alert(username, alert_id)
    log_action(current_user["username"], "user_alert.admin_delete", f"for={username} id={alert_id}")
