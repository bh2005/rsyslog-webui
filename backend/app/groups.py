import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status

from .audit import log_action
from .deps import get_current_user, require_role
from .models import UserRole, fake_users_db
from .schemas import Group, GroupCreate, GroupUpdate

router = APIRouter(prefix="/groups", tags=["groups"])

SETTINGS_DIR = Path("/etc/rsyslog-manager")
GROUPS_JSON  = SETTINGS_DIR / "groups.json"


# ── Storage helpers ───────────────────────────────────────────────────────────

def _load_groups() -> dict[str, Group]:
    if GROUPS_JSON.exists():
        try:
            return {k: Group(**v) for k, v in json.loads(GROUPS_JSON.read_text()).items()}
        except Exception:
            pass
    return {}


def _save_groups(groups: dict[str, Group]) -> None:
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    GROUPS_JSON.write_text(json.dumps({k: v.model_dump() for k, v in groups.items()}, indent=2))


# ── Public helpers used by other modules ─────────────────────────────────────

def get_user_effective_hosts(username: str) -> list[str] | None:
    """None = unrestricted, list = restricted to these hosts."""
    u = fake_users_db.get(username)
    if not u:
        return []
    # Admins always have full access regardless of host/group settings
    if u.get("role") == UserRole.admin:
        return None
    user_hosts: list[str] = list(u.get("hosts", []))
    groups = _load_groups()

    if not user_hosts:
        # No direct restriction → check group membership
        group_hosts: list[str] = []
        for g in groups.values():
            if username in g.members:
                group_hosts.extend(g.hosts)
        if not group_hosts:
            return None   # unrestricted
        return list(set(group_hosts))

    # Has direct restriction → add group hosts on top
    for g in groups.values():
        if username in g.members:
            user_hosts.extend(g.hosts)
    return list(set(user_hosts))


def get_alert_recipients_for_host(host: str) -> list[str]:
    """Returns email addresses that should receive alerts for this host.
    Ist niemand zustaendig, bekommen sie die Admins (Fallback)."""
    host = host.strip().lower()
    assigned = [email for email, hosts in collect_email_recipients() if host in hosts]
    return assigned or collect_fallback_recipients()


def collect_email_recipients() -> list[tuple[str, list[str]]]:
    """[(email, hosts)] fuer Mail-Alarme. Es zaehlen nur ausdruecklich zugewiesene
    Hosts (direkt oder ueber Gruppen) -- auch bei Admins, die zwar alles sehen,
    aber nicht ungefragt Mails zu allem bekommen sollen. Mehrere Konten mit
    derselben Adresse werden zusammengefasst. Gesperrte Konten und Konten mit
    abgeschalteten E-Mail-Alarmen werden uebersprungen."""
    merged: dict[str, tuple[str, set[str]]] = {}
    groups = _load_groups()

    for u in fake_users_db.values():
        email = u.get("email", "").strip()
        if not email or u.get("locked") or not u.get("mail_alerts", True):
            continue
        hosts = {h.strip().lower() for h in u.get("hosts", [])}
        for g in groups.values():
            if u["username"] in g.members:
                hosts.update(h.strip().lower() for h in g.hosts)
        hosts.discard("")
        if not hosts:
            continue
        merged.setdefault(email.lower(), (email, set()))[1].update(hosts)

    return sorted((email, sorted(hosts)) for email, hosts in merged.values())


def collect_fallback_recipients() -> list[str]:
    """Admins (mit Adresse und aktiven E-Mail-Alarmen) fuer Hosts, fuer die
    sonst niemand eine Mail bekaeme."""
    emails: dict[str, str] = {}
    for u in fake_users_db.values():
        email = u.get("email", "").strip()
        if (u.get("role") == UserRole.admin and email
                and not u.get("locked") and u.get("mail_alerts", True)):
            emails.setdefault(email.lower(), email)
    return sorted(emails.values())


def _refresh_alerts() -> None:
    # Lazy Import, settings.py importiert umgekehrt aus diesem Modul
    from .settings import refresh_alerts
    refresh_alerts()


# ── CRUD endpoints ────────────────────────────────────────────────────────────

@router.get("", response_model=list[Group])
async def list_groups(_: dict = Depends(require_role([UserRole.admin]))):
    return list(_load_groups().values())


@router.post("", response_model=Group, status_code=status.HTTP_201_CREATED)
async def create_group(
    data: GroupCreate,
    current_user: dict = Depends(require_role([UserRole.admin])),
):
    groups = _load_groups()
    if data.name in groups:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"Gruppe '{data.name}' existiert bereits.")
    g = Group(**data.model_dump())
    groups[data.name] = g
    _save_groups(groups)
    log_action(current_user["username"], "group.create", data.name)
    _refresh_alerts()
    return g


@router.put("/{name}", response_model=Group)
async def update_group(
    name: str,
    data: GroupUpdate,
    current_user: dict = Depends(require_role([UserRole.admin])),
):
    groups = _load_groups()
    if name not in groups:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gruppe nicht gefunden.")
    g = groups[name]
    if data.display_name is not None:
        g.display_name = data.display_name
    if data.members is not None:
        g.members = data.members
    if data.hosts is not None:
        g.hosts = data.hosts
    groups[name] = g
    _save_groups(groups)
    log_action(current_user["username"], "group.update",
               f"name={name} members={len(g.members)} hosts={len(g.hosts)}")
    _refresh_alerts()
    return g


@router.delete("/{name}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_group(
    name: str,
    current_user: dict = Depends(require_role([UserRole.admin])),
):
    groups = _load_groups()
    if name not in groups:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gruppe nicht gefunden.")
    del groups[name]
    _save_groups(groups)
    log_action(current_user["username"], "group.delete", name)
    _refresh_alerts()
