import json
import logging
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status

from .audit import log_action
from .deps import get_current_user, require_role
from .mail_digest import QUEUE_FILE
from .models import UserRole, fake_users_db
from .schemas import (EmailSettings, ForwardingSettings, Host,
                      MaintenanceSettings, MaintenanceWindow, RotationSettings)

router = APIRouter(prefix="/settings", tags=["settings"])

FORWARDING_CONF  = Path("/etc/rsyslog.d/99-forwarding.conf")
# Alle Mail-Alarme stehen in EINER Datei mit eigenem Ruleset "manager_alerts".
# Das Empfangs-Ruleset ruft es per `call manager_alerts` auf (Regeln im
# Default-Ruleset saehen die empfangenen Meldungen nie). Die Datei muss vor der
# Empfangs-Config geladen werden (05-) und existiert immer, auch wenn leer.
ALERT_CONF       = Path("/etc/rsyslog.d/05-manager-alerts.conf")
LEGACY_ALERT_CONFS = (Path("/etc/rsyslog.d/99-email-alerts.conf"),
                      Path("/etc/rsyslog.d/99-user-alerts.conf"))
RSYSLOGD         = "/usr/sbin/rsyslogd"
SETTINGS_DIR     = Path("/etc/rsyslog-manager")
EMAIL_JSON       = SETTINGS_DIR / "email_settings.json"
HOSTS_JSON       = SETTINGS_DIR / "hosts.json"
ROTATION_JSON    = SETTINGS_DIR / "rotation_settings.json"
MAINTENANCE_JSON = SETTINGS_DIR / "maintenance.json"
LOGROTATE_CONF   = Path("/etc/logrotate.d/rsyslog-remote")

MANAGED_MARKER  = "# managed by rsyslog-manager — do not edit manually"

SEVERITY_LABELS = {0: "emerg", 1: "alert", 2: "crit", 3: "err",
                   4: "warning", 5: "notice", 6: "info", 7: "debug"}


# ── Hosts ────────────────────────────────────────────────────────────────────

def _load_hosts() -> list[Host]:
    if HOSTS_JSON.exists():
        try:
            return [Host(**h) for h in json.loads(HOSTS_JSON.read_text())]
        except Exception:
            pass
    return []


def _save_hosts(hosts: list[Host]) -> None:
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    HOSTS_JSON.write_text(json.dumps([h.model_dump() for h in hosts], indent=2))


@router.get("/hosts", response_model=list[Host])
async def get_hosts(current_user: dict = Depends(get_current_user)):
    return _load_hosts()


@router.post("/hosts", response_model=Host, status_code=status.HTTP_201_CREATED)
async def add_host(
    host: Host,
    current_user: dict = Depends(require_role([UserRole.admin])),
):
    hosts = _load_hosts()
    if any(h.name == host.name for h in hosts):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"Host '{host.name}' already exists")
    hosts.append(host)
    _save_hosts(hosts)
    log_action(current_user["username"], "settings.host.add", host.name)
    return host


@router.put("/hosts/{name}", response_model=Host)
async def update_host(
    name: str,
    host: Host,
    _: dict = Depends(require_role([UserRole.admin])),
):
    hosts = _load_hosts()
    for i, h in enumerate(hosts):
        if h.name == name:
            hosts[i] = host
            _save_hosts(hosts)
            return host
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Host not found")


@router.delete("/hosts/{name}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_host(
    name: str,
    current_user: dict = Depends(require_role([UserRole.admin])),
):
    hosts = _load_hosts()
    new_hosts = [h for h in hosts if h.name != name]
    if len(new_hosts) == len(hosts):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Host not found")
    _save_hosts(new_hosts)
    log_action(current_user["username"], "settings.host.delete", name)


# ── Forwarding ───────────────────────────────────────────────────────────────

def _read_forwarding() -> ForwardingSettings:
    if FORWARDING_CONF.exists():
        for line in FORWARDING_CONF.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = re.match(r"^\*\.\*\s+(@@|@)([^:]+):(\d+)", line)
            if m:
                return ForwardingSettings(
                    enabled=True,
                    protocol="tcp" if m.group(1) == "@@" else "udp",
                    host=m.group(2),
                    port=int(m.group(3)),
                )
    return ForwardingSettings()


def _write_forwarding(cfg: ForwardingSettings) -> None:
    if not cfg.enabled or not cfg.host:
        FORWARDING_CONF.unlink(missing_ok=True)
        return
    FORWARDING_CONF.parent.mkdir(parents=True, exist_ok=True)
    proto = "@@" if cfg.protocol == "tcp" else "@"
    FORWARDING_CONF.write_text(
        f"{MANAGED_MARKER}\n*.* {proto}{cfg.host}:{cfg.port}\n"
    )


@router.get("/forwarding", response_model=ForwardingSettings)
async def get_forwarding(current_user: dict = Depends(get_current_user)):
    return _read_forwarding()


@router.put("/forwarding")
async def put_forwarding(
    cfg: ForwardingSettings,
    current_user: dict = Depends(require_role([UserRole.admin, UserRole.operator])),
):
    try:
        _write_forwarding(cfg)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
    log_action(current_user["username"], "settings.forwarding",
               f"enabled={cfg.enabled} {cfg.protocol}://{cfg.host}:{cfg.port}")
    return {"status": "success", "message": "Forwarding-Einstellung gespeichert."}


# ── Email alerts ─────────────────────────────────────────────────────────────

def _read_email() -> EmailSettings:
    if EMAIL_JSON.exists():
        try:
            return EmailSettings(**json.loads(EMAIL_JSON.read_text()))
        except Exception:
            pass
    return EmailSettings()


def _write_email(cfg: EmailSettings) -> None:
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    EMAIL_JSON.write_text(json.dumps(cfg.model_dump(), indent=2))
    apply_alert_conf()


def _escape_rainerscript_string(s: str) -> str:
    """Escaping fuer RainerScript-String-Literale. Freitext und Hostnamen sind
    Benutzereingaben und landen in einer von rsyslog als root ausgefuehrten
    Config -- ohne Escaping waere Config-Injection moeglich."""
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def _queue_action(template: str) -> str:
    """rsyslog verschickt nicht selbst: die Meldung geht in die Warteschlange,
    mail_digest.py bündelt und mailt."""
    return (
        f"    action(type=\"omfile\" file=\"{QUEUE_FILE.as_posix()}\" template=\"{template}\"\n"
        f"           fileCreateMode=\"0660\")"
    )


def _host_condition(hosts: list[str]) -> str:
    return "(" + " or ".join(
        f'tolower($hostname) == "{_escape_rainerscript_string(h.lower())}"' for h in hosts
    ) + ")"


def _queue_template(name: str, extra: str = "") -> str:
    """JSON-Zeile je Meldung."""
    fields = [("time", "timereported", ' dateFormat="rfc3339"'), ("host", "hostname", ""),
              ("severity", "syslogseverity-text", ""), ("program", "programname", ""), ("msg", "msg", "")]
    if extra:
        fields.append(("to", extra, ""))
    lines = [f'  property(outname="{out}" name="{prop}"{opt} format="jsonf")' for out, prop, opt in fields]
    return (f'template(name="{name}" type="list") {{\n  constant(value="{{")\n'
            + '\n  constant(value=",")\n'.join(lines)
            + '\n  constant(value="}\\n")\n}\n\n')


def _exclusion_condition(x) -> str:
    parts = []
    if x.program:
        parts.append(f'$programname == "{_escape_rainerscript_string(x.program)}"')
    if x.host:
        parts.append(f'tolower($hostname) == "{_escape_rainerscript_string(x.host.lower())}"')
    if x.contains:
        parts.append(f'$msg contains "{_escape_rainerscript_string(x.contains)}"')
    return "(" + " and ".join(parts) + ")"


def build_alert_conf(cfg: EmailSettings) -> str:
    """Die allgemeine Regel haengt nicht von Benutzern ab (Empfaenger bestimmt
    mail_digest.py beim Versand), die persoenlichen Alarme schon."""
    rules: list[str] = []
    templates = ""
    if cfg.enabled and cfg.smtp_server:
        rules = [f"    if $syslogseverity <= {int(cfg.min_severity)} then {{\n"
                 + _queue_action("T_MANAGER_MAIL_QUEUE") + "\n    }"] + _user_alert_rules()
        templates = (_queue_template("T_MANAGER_MAIL_QUEUE")
                     + _queue_template("T_USER_MAIL_QUEUE", "$.manager_to"))

    body = "    continue\n"
    if rules:
        # Verbindungsmeldungen der Clients (z. B. nach rsyslog-Neustart) nie mailen,
        # dazu die in der Oberflaeche gepflegten Ausnahmen
        skip = ['($programname == "rsyslogd" and ($msg contains "omfwd" '
                'or $msg contains "cannot connect to"))']
        skip += [_exclusion_condition(x) for x in cfg.exclusions]
        body = (
            "  if not (" + "\n      or ".join(skip) + ") then {\n"
            + "\n\n".join(rules) + "\n  }\n"
        )

    return f"{MANAGED_MARKER}\n\n" + templates + 'ruleset(name="manager_alerts") {\n' + body + "}\n"


def _user_alert_rules() -> list[str]:
    """Regeln aus den persoenlichen Alerts
    aller User (user_alerts.json), pro User eigene Freitext-/Schweregrad-
    Bedingungen je Host. Respektiert dabei die Host-Berechtigungen des Users
    (get_user_effective_hosts) -- ein Alert fuer einen Host, den der User gar
    nicht sehen darf, wird stillschweigend nicht generiert."""
    from .groups import get_user_effective_hosts
    from .user_alerts import get_all_user_alerts

    per_address: dict[str, list[tuple[str, str]]] = {}   # email -> [(Kommentar, Bedingung)]
    for username, alerts in get_all_user_alerts().items():
        if not alerts:
            continue
        u = fake_users_db.get(username)
        email_addr = (u or {}).get("email", "").strip()
        if not email_addr or u.get("locked") or not u.get("mail_alerts", True):
            continue
        effective = get_user_effective_hosts(username)  # None=unrestricted, list=restricted

        for a in alerts:
            if a.hosts:
                hosts = [h for h in a.hosts if effective is None or h in effective]
            else:
                hosts = [] if effective is None else effective
            if effective is not None and a.hosts and not hosts:
                continue  # keiner der gewuenschten Hosts ist fuer diesen User erlaubt

            conditions: list[str] = []
            kind_parts: list[str] = []
            if hosts:
                conditions.append(_host_condition(hosts))
            if a.pattern:
                conditions.append(f'$msg contains "{_escape_rainerscript_string(a.pattern)}"')
                kind_parts.append(f'Text "{a.pattern}"')
            if a.min_severity is not None:
                conditions.append(f"$syslogseverity <= {int(a.min_severity)}")
                kind_parts.append(f"ab {SEVERITY_LABELS.get(a.min_severity, a.min_severity)}")
            if a.facility:
                conditions.append(f'$syslogfacility-text == "{_escape_rainerscript_string(a.facility)}"')
                kind_parts.append(f"Facility {a.facility}")
            if a.program:
                conditions.append(f'$programname contains "{_escape_rainerscript_string(a.program)}"')
                kind_parts.append(f'Programm "{a.program}"')
            if not conditions:
                continue

            condition = " and ".join(conditions)
            kind  = " + ".join(kind_parts)
            scope = ", ".join(hosts) if hosts else "alle Hosts"
            comment = f"    # {email_addr}: {kind} @ {scope}".replace("\n", " ")

            per_address.setdefault(email_addr, []).append((comment, condition))

    rules: list[str] = []
    for email_addr, entries in per_address.items():
        comments = "\n".join(comment for comment, _ in entries)
        condition = " or ".join(f"({c})" for _, c in entries)
        rules.append(
            f"{comments}\n"
            f"    if {condition} then {{\n"
            f"    set $.manager_to = \"{_escape_rainerscript_string(email_addr)}\";\n"
            + _queue_action("T_USER_MAIL_QUEUE")
            + "\n    }"
        )

    return rules


def _check_alert_conf(content: str) -> None:
    """Prueft nur die Alarm-Config in einem Minimal-Rahmen. Die Gesamtconfig kann
    der Service-Benutzer nicht pruefen (kein Lesezugriff auf die TLS-Schluessel)."""
    with tempfile.TemporaryDirectory() as tmp:
        candidate = Path(tmp) / "alerts.conf"
        candidate.write_text(content)
        main = Path(tmp) / "main.conf"
        main.write_text(
            f'include(file="{candidate}")\n'
            'ruleset(name="check") { call manager_alerts }\n'
            'action(type="omfile" file="/dev/null")\n'
        )
        result = subprocess.run([RSYSLOGD, "-N1", "-f", str(main)],
                                capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(f"rsyslog-Konfigurationspruefung fehlgeschlagen: {result.stderr.strip()[-500:]}")


def apply_alert_conf() -> bool:
    """Prueft die Alarm-Config, schreibt sie und startet rsyslog neu, wenn sich
    etwas geaendert hat. Bei fehlgeschlagener Pruefung bleibt der alte Stand."""
    content = build_alert_conf(_read_email())
    old = ALERT_CONF.read_text() if ALERT_CONF.exists() else None
    for legacy in LEGACY_ALERT_CONFS:
        legacy.unlink(missing_ok=True)
    if content == old:
        return False

    if not Path(RSYSLOGD).exists():
        # Development system without rsyslog: write the file, nothing to check or restart
        ALERT_CONF.parent.mkdir(parents=True, exist_ok=True)
        ALERT_CONF.write_text(content)
        return True

    _check_alert_conf(content)
    ALERT_CONF.parent.mkdir(parents=True, exist_ok=True)
    ALERT_CONF.write_text(content)
    ALERT_CONF.chmod(0o644)
    restart = subprocess.run(["sudo", "-n", "systemctl", "restart", "rsyslog"],
                             capture_output=True, text=True, timeout=30)
    if restart.returncode != 0:
        raise RuntimeError(f"rsyslog-Neustart fehlgeschlagen: {restart.stderr.strip()[-300:]}")
    return True


def refresh_alerts() -> None:
    """Beim Start aufrufen: bringt die Alarm-Config auf den aktuellen Stand.
    Fehler werden nur protokolliert."""
    try:
        apply_alert_conf()
    except Exception:
        logging.getLogger(__name__).exception("Alarm-Konfiguration konnte nicht angewendet werden")


@router.get("/email", response_model=EmailSettings)
async def get_email(current_user: dict = Depends(get_current_user)):
    return _read_email()


@router.put("/email")
async def put_email(
    cfg: EmailSettings,
    current_user: dict = Depends(require_role([UserRole.admin, UserRole.operator])),
):
    try:
        _write_email(cfg)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
    log_action(current_user["username"], "settings.email",
               f"enabled={cfg.enabled} smtp={cfg.smtp_server}:{cfg.smtp_port} min_sev={cfg.min_severity} ausnahmen={len(cfg.exclusions)}")
    return {"status": "success", "message": "E-Mail-Alert-Einstellung gespeichert."}


@router.post("/email/regenerate")
async def regenerate_email(current_user: dict = Depends(require_role([UserRole.admin]))):
    """Re-generate the email conf after user assignments changed."""
    cfg = _read_email()
    try:
        _write_email(cfg)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
    log_action(current_user["username"], "settings.email.regenerate", "")
    return {"status": "success", "message": "E-Mail-Konfiguration neu generiert."}


# ── Rotation / Archivierung ──────────────────────────────────────────────────

def _read_rotation() -> RotationSettings:
    if ROTATION_JSON.exists():
        try:
            return RotationSettings(**json.loads(ROTATION_JSON.read_text()))
        except Exception:
            pass
    return RotationSettings()


def _write_rotation(cfg: RotationSettings) -> None:
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    ROTATION_JSON.write_text(json.dumps(cfg.model_dump(), indent=2))

    if not cfg.enabled:
        LOGROTATE_CONF.unlink(missing_ok=True)
        return

    base = cfg.log_base_dir.rstrip("/")
    size_line = f"    size {cfg.max_size_mb}M\n" if cfg.max_size_mb > 0 else ""
    dateext_line = "    dateext\n    dateformat -%Y%m%d\n" if cfg.date_ext else ""
    compress_lines = "    compress\n    delaycompress\n" if cfg.compress else ""

    content = (
        f"# managed by rsyslog-manager — do not edit manually\n"
        f"{base}/*/*/*/*.log {base}/*/*/*.log {base}/*/*/*.log {base}/*/*.log {{\n"
        f"    {cfg.rotate_interval}\n"
        f"    rotate {cfg.rotate_count}\n"
        f"    missingok\n"
        f"    notifempty\n"
        f"    sharedscripts\n"
        f"{size_line}"
        f"{dateext_line}"
        f"{compress_lines}"
        f"    postrotate\n"
        f"        /usr/lib/rsyslog/rsyslog-rotate 2>/dev/null || true\n"
        f"    endscript\n"
        f"}}\n"
    )
    LOGROTATE_CONF.parent.mkdir(parents=True, exist_ok=True)
    LOGROTATE_CONF.write_text(content)


@router.get("/rotation", response_model=RotationSettings)
async def get_rotation(current_user: dict = Depends(get_current_user)):
    return _read_rotation()


@router.put("/rotation")
async def put_rotation(
    cfg: RotationSettings,
    current_user: dict = Depends(require_role([UserRole.admin])),
):
    try:
        _write_rotation(cfg)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
    log_action(current_user["username"], "settings.rotation",
               f"enabled={cfg.enabled} interval={cfg.rotate_interval} keep={cfg.rotate_count}")
    return {"status": "success", "message": "Rotation-Einstellungen gespeichert."}


# ── Maintenance window ──────────────────────────────────────────────────────

def _read_maintenance() -> MaintenanceSettings:
    if MAINTENANCE_JSON.exists():
        try:
            return MaintenanceSettings(**json.loads(MAINTENANCE_JSON.read_text()))
        except Exception:
            pass
    return MaintenanceSettings()


def _save_maintenance(cfg: MaintenanceSettings) -> None:
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    MAINTENANCE_JSON.write_text(json.dumps(cfg.model_dump(), indent=2))


def is_maintenance_active() -> bool:
    m = _read_maintenance()
    if not m.enabled:
        return False
    now = datetime.now()
    if m.pause_until:
        try:
            if now < datetime.fromisoformat(m.pause_until):
                return True
        except Exception:
            pass
    current_time = now.strftime("%H:%M")
    current_day  = now.weekday()
    for w in m.windows:
        if current_day not in w.days:
            continue
        if w.start <= w.end:
            if w.start <= current_time <= w.end:
                return True
        else:  # overnight window e.g. 22:00–06:00
            if current_time >= w.start or current_time <= w.end:
                return True
    return False


@router.get("/maintenance", response_model=MaintenanceSettings)
async def get_maintenance(current_user: dict = Depends(get_current_user)):
    return _read_maintenance()


@router.put("/maintenance")
async def put_maintenance(
    cfg: MaintenanceSettings,
    current_user: dict = Depends(require_role([UserRole.admin, UserRole.operator])),
):
    _save_maintenance(cfg)
    log_action(current_user["username"], "settings.maintenance",
               f"enabled={cfg.enabled} windows={len(cfg.windows)} pause_until={cfg.pause_until}")
    return {"status": "success", "message": "Wartungsfenster gespeichert."}


@router.post("/maintenance/pause")
async def pause_alerts(
    payload: dict,
    current_user: dict = Depends(require_role([UserRole.admin, UserRole.operator])),
):
    """Pause alerts for N hours. payload: {"hours": int}"""
    hours = int(payload.get("hours", 2))
    from datetime import timedelta
    cfg = _read_maintenance()
    cfg.enabled = True
    cfg.pause_until = (datetime.now() + timedelta(hours=hours)).isoformat()
    _save_maintenance(cfg)
    log_action(current_user["username"], "settings.maintenance.pause", f"{hours}h")
    return {"status": "success", "pause_until": cfg.pause_until}


@router.post("/maintenance/resume")
async def resume_alerts(
    current_user: dict = Depends(require_role([UserRole.admin, UserRole.operator])),
):
    cfg = _read_maintenance()
    cfg.pause_until = None
    _save_maintenance(cfg)
    log_action(current_user["username"], "settings.maintenance.resume", "")
    return {"status": "success", "message": "Pause beendet."}


@router.get("/maintenance/active")
async def maintenance_active_check(_: dict = Depends(get_current_user)):
    return {"active": is_maintenance_active()}


# ── rsyslog template ────────────────────────────────────────────────────────

@router.get("/rsyslog-template")
async def get_rsyslog_template(current_user: dict = Depends(get_current_user)):
    """Return the recommended rsyslog template snippet for host-based log directories."""
    cfg = _read_rotation()
    base = cfg.log_base_dir.rstrip("/")
    snippet = (
        '# --- Remote-Log-Eingang (einfügen in /etc/rsyslog.conf auf dem Log-Server) ---\n'
        'module(load="imtcp")\n'
        'input(type="imtcp" port="514")\n\n'
        '# Host-basiertes Verzeichnis-Schema: BASE/HOSTNAME/YYYY/MM/HOSTNAME_[IP].log\n'
        'template(name="T_REMOTE_HOST_PATH" type="string"\n'
        f'  string="{base}/%HOSTNAME%/%$YEAR%/%$MONTH%/%HOSTNAME%_[%fromhost-ip%].log")\n\n'
        'template(name="T_JSON" type="string"\n'
        '  string="{\\"timereported\\":\\"%timereported:::date-rfc3339%\\",'
        '\\"hostname\\":\\"%HOSTNAME%\\",\\"fromhost-ip\\":\\"%fromhost-ip%\\",'
        '\\"syslogfacility-text\\":\\"%syslogfacility-text%\\",'
        '\\"syslogseverity\\":\\"%syslogseverity%\\",'
        '\\"syslogfacility_text\\":\\"%syslogfacility-text%\\",'
        '\\"programname\\":\\"%programname%\\",\\"msg\\":\\"%msg:::json%\\"}\\n")\n\n'
        'if $fromhost-ip != "127.0.0.1" then {\n'
        '  action(type="omfile"\n'
        '         DynaFile="T_REMOTE_HOST_PATH"\n'
        '         template="T_JSON"\n'
        '         dirCreateMode="0755"\n'
        '         fileCreateMode="0640"\n'
        '         asyncWriting="on")\n'
        '  stop\n'
        '}\n'
        '# --- Ende ---\n'
    )
    return {"template": snippet, "base_dir": base}
