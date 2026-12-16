import difflib
import io
import json
import os
import re

import regex as _regex  # Regex-Suche mit Zeitlimit (stdlib-re kann per Backtracking den ganzen Prozess blockieren)
import shutil
import smtplib
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from pathlib import Path
from typing import Dict, List, Optional, Union

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse

from .audit import log_action
from .deps import get_current_user, require_role
from .models import UserRole, fake_users_db
from .schemas import RsyslogConfigUpdate

router = APIRouter(prefix="/rsyslog", tags=["rsyslog"])

CONFIG_PATH        = Path("/etc/rsyslog.conf")
CONFIG_BACKUP_PATH = Path("/etc/rsyslog.conf.bak")
HISTORY_DIR        = Path("/etc/rsyslog-manager/history")
MAX_HISTORY        = 10
LOG_SERVICE        = "rsyslog"
SYSLOG_DATA_DIR    = Path("/data/syslog")

_SEV_MAP: Dict[str, int] = {
    "emerg": 0, "emergency": 0,
    "alert": 1,
    "crit": 2, "critical": 2,
    "err": 3, "error": 3,
    "warning": 4, "warn": 4,
    "notice": 5,
    "info": 6, "informational": 6,
    "debug": 7,
}
# Matches unquoted message value at end of JSON object: ..."message": VALUE}
_RE_FIX_MSG = re.compile(r'("message"\s*:\s*)([^"{}\[/][^}]*)\}$')


def run_command(cmd: list[str]) -> str:
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return result.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Command failed: {' '.join(cmd)} - {exc}",
        )


def get_service_status() -> Dict[str, Union[str, bool]]:
    active = run_command(["systemctl", "is-active", LOG_SERVICE]).strip()
    enabled = run_command(["systemctl", "is-enabled", LOG_SERVICE]).strip()
    version_output = run_command(["rsyslogd", "-v"])
    version_line = version_output.splitlines()[0] if version_output else "unknown"
    version = version_line.replace("rsyslogd ", "") if "rsyslogd" in version_line else version_line
    return {
        "service": LOG_SERVICE,
        "status": active,
        "enabled": enabled == "enabled",
        "version": version,
    }


def get_config_summary() -> Dict[str, Union[str, bool]]:
    if not CONFIG_PATH.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="rsyslog configuration file not found")

    last_modified = datetime.utcfromtimestamp(CONFIG_PATH.stat().st_mtime).isoformat() + "Z"
    content = CONFIG_PATH.read_text(encoding="utf-8", errors="ignore")
    summary = content.splitlines()[0] if content else "No configuration content available."
    return {
        "config_path": str(CONFIG_PATH),
        "last_modified": last_modified,
        "summary": summary,
        "content": content,
    }


def _save_history_snapshot() -> None:
    """Copy current rsyslog.conf into HISTORY_DIR, prune oldest if > MAX_HISTORY."""
    if not CONFIG_PATH.exists():
        return
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    shutil.copy2(CONFIG_PATH, HISTORY_DIR / f"rsyslog.conf.{ts}")
    snapshots = sorted(HISTORY_DIR.glob("rsyslog.conf.*"))
    for old in snapshots[:-MAX_HISTORY]:
        old.unlink(missing_ok=True)


def write_config(content: str) -> None:
    if not CONFIG_PATH.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="rsyslog configuration file not found")

    _save_history_snapshot()
    shutil.copy2(CONFIG_PATH, CONFIG_BACKUP_PATH)
    CONFIG_PATH.write_text(content, encoding="utf-8")


def get_logs(lines: int, priority: Optional[str] = None) -> str:
    cmd = ["journalctl", "-u", LOG_SERVICE, "-n", str(lines), "--no-pager"]
    if priority:
        cmd.extend(["-p", priority])
    return run_command(cmd)


@router.get("/status")
def get_rsyslog_status(current_user: dict = Depends(get_current_user)):
    status_data = get_service_status()
    # Extended systemd properties
    props = [
        "ActiveEnterTimestamp", "NRestarts", "ExecMainStatus",
        "ActiveState", "SubState", "MainPID",
    ]
    try:
        raw = subprocess.run(
            ["systemctl", "show", LOG_SERVICE, f"--property={','.join(props)}"],
            capture_output=True, text=True, timeout=5,
        ).stdout
        kv: Dict[str, str] = {}
        for line in raw.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                kv[k.strip()] = v.strip()
        status_data["uptime"]       = kv.get("ActiveEnterTimestamp", "unknown")
        status_data["n_restarts"]   = int(kv.get("NRestarts", "0") or "0")
        status_data["main_pid"]     = kv.get("MainPID", "0")
        status_data["exec_status"]  = kv.get("ExecMainStatus", "0")
        status_data["sub_state"]    = kv.get("SubState", "unknown")
    except Exception:
        status_data["uptime"]      = "unknown"
        status_data["n_restarts"]  = -1
        status_data["main_pid"]    = "0"
        status_data["exec_status"] = "0"
        status_data["sub_state"]   = "unknown"
    return status_data


@router.get("/config")
def get_rsyslog_config(current_user: dict = Depends(get_current_user)):
    config_data = get_config_summary()
    config_data["editable"] = current_user["role"] in [UserRole.admin, UserRole.operator]
    return config_data


@router.put("/config")
def update_rsyslog_config(
    payload: RsyslogConfigUpdate,
    current_user: dict = Depends(require_role([UserRole.admin, UserRole.operator])),
):
    write_config(payload.content)
    log_action(current_user["username"], "config.update", str(CONFIG_PATH))
    return {
        "status": "success",
        "message": "rsyslog configuration updated and backed up.",
    }


@router.post("/config/check")
def check_rsyslog_config(
    payload: RsyslogConfigUpdate,
    current_user: dict = Depends(require_role([UserRole.admin, UserRole.operator])),
):
    """Run rsyslogd -N1 against the supplied config content without writing it to disk."""
    import tempfile, os
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".conf", delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write(payload.content)
        tmp_path = tmp.name
    try:
        result = subprocess.run(
            ["rsyslogd", "-N1", "-f", tmp_path],
            capture_output=True, text=True, timeout=15,
        )
        # rsyslogd -N1 writes diagnostics to stderr, exit code 0 = OK
        output = (result.stderr + result.stdout).strip()
        ok = result.returncode == 0
        return {"ok": ok, "output": output, "returncode": result.returncode}
    except FileNotFoundError:
        return {"ok": None, "output": "rsyslogd nicht gefunden — Prüfung nur auf dem Zielsystem möglich.", "returncode": -1}
    except subprocess.TimeoutExpired:
        return {"ok": False, "output": "Timeout bei der Syntax-Prüfung.", "returncode": -1}
    finally:
        os.unlink(tmp_path)


@router.post("/reload", status_code=status.HTTP_200_OK)
def reload_rsyslog_config(current_user: dict = Depends(require_role([UserRole.admin, UserRole.operator]))):
    run_command(["sudo", "-n", "systemctl", "reload", LOG_SERVICE])
    log_action(current_user["username"], "service.reload", LOG_SERVICE)
    return {"status": "success", "message": "rsyslog configuration reloaded successfully."}


@router.post("/restart", status_code=status.HTTP_200_OK)
def restart_rsyslog(current_user: dict = Depends(require_role([UserRole.admin]))):
    run_command(["sudo", "-n", "systemctl", "restart", LOG_SERVICE])
    log_action(current_user["username"], "service.restart", LOG_SERVICE)
    return {"status": "success", "message": "rsyslog service restarted."}


@router.post("/stop", status_code=status.HTTP_200_OK)
def stop_rsyslog(current_user: dict = Depends(require_role([UserRole.admin]))):
    run_command(["sudo", "-n", "systemctl", "stop", LOG_SERVICE])
    log_action(current_user["username"], "service.stop", LOG_SERVICE)
    return {"status": "success", "message": "rsyslog service stopped."}


@router.post("/start", status_code=status.HTTP_200_OK)
def start_rsyslog(current_user: dict = Depends(require_role([UserRole.admin]))):
    run_command(["sudo", "-n", "systemctl", "start", LOG_SERVICE])
    log_action(current_user["username"], "service.start", LOG_SERVICE)
    return {"status": "success", "message": "rsyslog service started."}


@router.get("/config/history")
def list_config_history(current_user: dict = Depends(get_current_user)):
    """List available config snapshots, newest first."""
    if not HISTORY_DIR.exists():
        return {"snapshots": []}
    snapshots = []
    for f in sorted(HISTORY_DIR.glob("rsyslog.conf.*"), reverse=True):
        ts_str = f.name.replace("rsyslog.conf.", "")
        try:
            ts = datetime.strptime(ts_str, "%Y%m%d_%H%M%S")
            label = ts.strftime("%d.%m.%Y %H:%M:%S")
        except ValueError:
            label = ts_str
        snapshots.append({
            "name": f.name,
            "label": label,
            "size": f.stat().st_size,
        })
    return {"snapshots": snapshots}


@router.get("/config/history/{snapshot_name}")
def get_config_snapshot(
    snapshot_name: str,
    current_user: dict = Depends(get_current_user),
):
    if not re.match(r"^rsyslog\.conf\.\d{8}_\d{6}$", snapshot_name):
        raise HTTPException(status_code=400, detail="Ungültiger Snapshot-Name")
    path = HISTORY_DIR / snapshot_name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Snapshot nicht gefunden")
    snap_content = path.read_text(encoding="utf-8", errors="replace")
    current_content = CONFIG_PATH.read_text(encoding="utf-8", errors="replace") if CONFIG_PATH.exists() else ""
    diff = list(difflib.unified_diff(
        current_content.splitlines(keepends=True),
        snap_content.splitlines(keepends=True),
        fromfile="aktuell",
        tofile=snapshot_name,
        lineterm="",
    ))
    return {
        "name": snapshot_name,
        "content": snap_content,
        "diff": "".join(diff),
        "diff_lines": len(diff),
    }


@router.post("/config/rollback")
def rollback_config(
    payload: dict,
    current_user: dict = Depends(require_role([UserRole.admin])),
):
    snapshot_name = payload.get("snapshot", "")
    if not re.match(r"^rsyslog\.conf\.\d{8}_\d{6}$", snapshot_name):
        raise HTTPException(status_code=400, detail="Ungültiger Snapshot-Name")
    path = HISTORY_DIR / snapshot_name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Snapshot nicht gefunden")
    content = path.read_text(encoding="utf-8", errors="replace")
    write_config(content)
    log_action(current_user["username"], "config.rollback", snapshot_name)
    return {"status": "success", "message": f"Konfiguration auf {snapshot_name} zurückgesetzt."}


@router.get("/config/download")
def download_config(current_user: dict = Depends(get_current_user)):
    """Download current rsyslog.conf as file attachment."""
    if not CONFIG_PATH.exists():
        raise HTTPException(status_code=404, detail="Datei nicht gefunden")
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    return FileResponse(
        path=str(CONFIG_PATH),
        media_type="text/plain",
        filename=f"rsyslog.conf.{ts}",
        headers={"Content-Disposition": f'attachment; filename="rsyslog.conf.{ts}"'},
    )


@router.post("/config/restore")
async def restore_config(
    file: UploadFile = File(...),
    current_user: dict = Depends(require_role([UserRole.admin])),
):
    """Upload a rsyslog.conf to restore (replaces current config after creating snapshot)."""
    content = (await file.read()).decode("utf-8", errors="replace")
    if len(content) > 512_000:
        raise HTTPException(status_code=413, detail="Datei zu groß (max. 512 KB)")
    write_config(content)
    log_action(current_user["username"], "config.restore", file.filename or "upload")
    return {"status": "success", "message": "Konfiguration aus Upload wiederhergestellt."}


@router.get("/logs")
def get_rsyslog_logs(
    lines: int = Query(100, ge=10, le=1000),
    priority: Optional[str] = Query(None),
    current_user: dict = Depends(get_current_user),
):
    logs = get_logs(lines, priority)
    return {"logs": logs}


def _user_allowed_hosts(username: str) -> Optional[List[str]]:
    """Return allowed host list (group-aware), or None meaning unrestricted."""
    from .groups import get_user_effective_hosts
    hosts = get_user_effective_hosts(username)
    # compare host names case-insensitively (log directories/file names are lowercase)
    return [h.strip().lower() for h in hosts] if hosts is not None else None


def _hostname_from_path(log_file: Path) -> str:
    """Extract hostname from log file path.

    Supports two layouts:
      host-based:     /data/syslog/HOSTNAME/YYYY/MM/HOSTNAME_[IP].log
      category-based: /data/syslog/CATEGORY/YYYY/MM/HOSTNAME_[IP].log
    The hostname is always encoded in the filename stem as HOSTNAME_[IP].

    Lowercased: rsyslog's %HOSTNAME% keeps the capitalization of the sending client
    (e.g. "SERVER01_[127.0.0.1].log" for the server itself, mixed with lowercase hosts),
    while host assignments are compared case-insensitively. Normalizing here keeps
    both sides consistent.
    """
    stem = log_file.stem  # e.g. "server01_[192.168.1.10]"
    return (stem.split("_[")[0] if "_[" in stem else stem).lower()


def _parse_log_line(line: str, hostname_fallback: str) -> Dict:
    """Parse one log line: tries JSON first, then fixes unquoted message value."""
    entry = None
    try:
        entry = json.loads(line)
    except json.JSONDecodeError:
        fixed = _RE_FIX_MSG.sub(
            lambda m: m.group(1) + '"'
            + m.group(2).rstrip().replace("\\", "\\\\").replace('"', '\\"')
            + '"}',
            line,
        )
        if fixed != line:
            try:
                entry = json.loads(fixed)
            except json.JSONDecodeError:
                pass

    if entry is None:
        return {"raw": line, "hostname": hostname_fallback}

    # tag → programname (strip trailing colon, strip PID brackets)
    if "tag" in entry and "programname" not in entry:
        tag = str(entry["tag"]).rstrip(": ")
        entry["programname"] = re.sub(r"\[\d+\]$", "", tag)

    # string severity → numeric syslogseverity for badge styling
    if "severity" in entry and "syslogseverity" not in entry:
        sev = str(entry["severity"]).lower().strip()
        if sev in _SEV_MAP:
            entry["syslogseverity"] = _SEV_MAP[sev]

    return entry


def _parse_ts(value: object) -> Optional[datetime]:
    """Parse an RFC3339/ISO timestamp to an aware datetime (naive => UTC); None if unparseable."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# Log-Analyse: pro Datei nur die letzten N Zeilen von hinten lesen (Dateien koennen
# mehrere GB gross werden -- .read_text() auf der ganzen Datei ist ein OOM-Risiko) und
# insgesamt hoechstens _REMOTE_SCAN_TOTAL Zeilen parsen.
_REMOTE_SCAN_PER_FILE = 20000
_REMOTE_SCAN_TOTAL = 400000
_VALID_FACILITY = re.compile(r"^[a-z0-9_\-]{1,20}$")
_REGEX_TIMEOUT_S = 0.05    # pro Zeile; langsamere Muster werden abgelehnt
_REGEX_MAX_MSG = 4000      # laengere Nachrichten werden nur bis hierhin durchsucht


class _RegexTooComplex(Exception):
    """Das Suchmuster war auf einer Zeile langsamer als _REGEX_TIMEOUT_S."""


def _tail_lines_fast(path: Path, n: int) -> List[str]:
    """Letzte n nicht-leere Zeilen einer Datei, blockweise von hinten gelesen."""
    block = 65536
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            pos = fh.tell()
            data = b""
            newlines = 0
            while pos > 0 and newlines <= n:
                step = min(block, pos)
                pos -= step
                fh.seek(pos)
                chunk = fh.read(step)
                newlines += chunk.count(b"\n")
                data = chunk + data
    except OSError:
        return []
    lines = data.split(b"\n")
    if pos > 0:
        lines = lines[1:]  # erste Zeile ist evtl. abgeschnitten
    return [l.decode("utf-8", "replace") for l in lines[-n:] if l.strip()]


def _entry_matches(
    entry: Dict,
    severities: Optional[set],
    facilities: Optional[set],
    program: str,
    query: str,
    rx=None,
) -> bool:
    if severities is not None:
        try:
            sev = int(entry.get("syslogseverity", entry.get("severity")))
        except (TypeError, ValueError):
            return False
        if sev not in severities:
            return False
    if facilities is not None:
        fac = str(entry.get("syslogfacility_text") or entry.get("facility") or "").lower()
        if fac not in facilities:
            return False
    if program:
        prog = str(entry.get("programname") or entry.get("program") or "").lower()
        if program not in prog:
            return False
    if rx is not None:
        msg = str(entry.get("msg") or entry.get("message") or entry.get("raw") or "")[:_REGEX_MAX_MSG]
        try:
            if rx.search(msg, timeout=_REGEX_TIMEOUT_S) is None:
                return False
        except TimeoutError:
            raise _RegexTooComplex()
    if query:
        msg = str(entry.get("msg") or entry.get("message") or entry.get("raw") or "").lower()
        if query not in msg:
            return False
    return True


def _read_remote_logs(
    allowed_hosts: Optional[List[str]],
    host_filter: Optional[str],
    limit: int,
    since: Optional[datetime] = None,
    until: Optional[datetime] = None,
    severities: Optional[set] = None,
    facilities: Optional[set] = None,
    program: str = "",
    query: str = "",
    rx=None,
) -> tuple:
    """Die neuesten passenden Eintraege ueber alle (erlaubten) Log-Dateien, nach Zeit gemischt.

    Alle Filter werden VOR dem Zeilenlimit angewendet. Rueckgabe: (entries, truncated);
    truncated=True, wenn die Suche wegen der Scan-Grenzen nicht alle Zeilen erfasst hat.
    """
    if not SYSLOG_DATA_DIR.exists():
        return [], False

    filtered = (since is not None or until is not None or severities is not None
                or facilities is not None or bool(program) or bool(query) or rx is not None)

    files: List[tuple] = []  # (mtime, path)
    for log_file in SYSLOG_DATA_DIR.rglob("*.log"):
        hostname = _hostname_from_path(log_file)
        if allowed_hosts is not None and hostname not in allowed_hosts:
            continue
        if host_filter and hostname != host_filter:
            continue
        try:
            mtime = log_file.stat().st_mtime
        except OSError:
            continue
        # Dateien, die seit Beginn des Zeitraums nicht mehr geschrieben wurden, ueberspringen
        if since is not None and mtime < since.timestamp():
            continue
        files.append((mtime, log_file))
    files.sort(key=lambda t: t[0], reverse=True)

    results: List[tuple] = []  # (ts_epoch, entry)
    threshold: Optional[float] = None
    scanned = 0
    truncated = False
    since_ts = since.timestamp() if since is not None else None
    until_ts = until.timestamp() if until is not None else None

    for mtime, log_file in files:
        # Eine Datei kann keine Eintraege enthalten, die neuer sind als ihr mtime.
        if threshold is not None and mtime < threshold:
            break
        if scanned >= _REMOTE_SCAN_TOTAL:
            truncated = True
            break
        lines = _tail_lines_fast(log_file, _REMOTE_SCAN_PER_FILE)
        scanned += len(lines)
        if filtered and len(lines) >= _REMOTE_SCAN_PER_FILE:
            truncated = True
        hostname = _hostname_from_path(log_file)
        matched = 0
        for line in reversed(lines):
            entry = _parse_log_line(line.strip(), hostname)
            ts_dt = _parse_ts(entry.get("timereported") or entry.get("timestamp"))
            ts = ts_dt.timestamp() if ts_dt else None
            if since_ts is not None or until_ts is not None:
                if ts is None:
                    continue
                if since_ts is not None and ts < since_ts:
                    break  # Zeilen sind chronologisch: alles Weitere ist aelter
                if until_ts is not None and ts > until_ts:
                    continue
            if not _entry_matches(entry, severities, facilities, program, query, rx):
                continue
            results.append((ts if ts is not None else 0.0, entry))
            matched += 1
            if matched >= limit:
                break
        results.sort(key=lambda t: t[0], reverse=True)
        del results[limit:]
        if len(results) >= limit:
            threshold = results[-1][0]

    return [e for _, e in results], truncated


def _parse_csv_set(value: Optional[str], kind: str) -> Optional[set]:
    """'3,4' -> {3, 4} (kind='int', 0-7) bzw. {'kern','daemon'} (kind='facility'); leer -> None."""
    if not value or not value.strip():
        return None
    parts = [p.strip().lower() for p in value.split(",") if p.strip()]
    if not parts:
        return None
    if kind == "int":
        try:
            nums = {int(p) for p in parts}
        except ValueError:
            raise HTTPException(status_code=400, detail="Ungültiger Schweregrad")
        if any(n < 0 or n > 7 for n in nums):
            raise HTTPException(status_code=400, detail="Schweregrad muss 0-7 sein")
        return nums
    if any(not _VALID_FACILITY.match(p) for p in parts):
        raise HTTPException(status_code=400, detail="Ungültige Facility")
    return set(parts)


@router.get("/remote-logs")
def get_remote_logs(
    limit: int = Query(200, ge=10, le=2000),
    host: Optional[str] = Query(None, description="Filter by hostname"),
    since: Optional[str] = Query(None, description="Lower bound (ISO 8601)"),
    until: Optional[str] = Query(None, description="Upper bound (ISO 8601)"),
    severity: Optional[str] = Query(None, description="Schweregrade 0-7, kommagetrennt"),
    facility: Optional[str] = Query(None, description="Facilities, kommagetrennt"),
    program: Optional[str] = Query(None, max_length=100, description="Programmname enthaelt"),
    q: Optional[str] = Query(None, max_length=200, description="Volltext in der Nachricht"),
    regex: bool = Query(False, description="q als regulaeren Ausdruck auswerten (Gross-/Kleinschreibung egal)"),
    current_user: dict = Depends(get_current_user),
):
    since_dt = _parse_ts(since)
    until_dt = _parse_ts(until)
    if (since and since_dt is None) or (until and until_dt is None):
        raise HTTPException(status_code=400, detail="Invalid time format (ISO 8601 expected)")
    if since_dt and until_dt and since_dt > until_dt:
        raise HTTPException(status_code=400, detail="'since' is after 'until'")
    allowed = _user_allowed_hosts(current_user["username"])
    # Validate requested host against allowed hosts
    if host and allowed is not None and host not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access to host '{host}' not permitted for this user",
        )
    q_clean = (q or "").strip()
    rx = None
    if regex and q_clean:
        try:
            rx = _regex.compile(q_clean, _regex.IGNORECASE)
        except _regex.error as exc:
            raise HTTPException(status_code=400, detail=f"Ungültiger regulärer Ausdruck: {exc}")
    try:
        entries, truncated = _read_remote_logs(
            allowed, host, limit, since_dt, until_dt,
            severities=_parse_csv_set(severity, "int"),
            facilities=_parse_csv_set(facility, "facility"),
            program=(program or "").strip().lower(),
            query="" if rx is not None else q_clean.lower(),
            rx=rx,
        )
    except _RegexTooComplex:
        raise HTTPException(
            status_code=400,
            detail="Der reguläre Ausdruck ist zu komplex (Auswertung zu langsam). Bitte vereinfachen, z. B. verschachtelte Wiederholungen vermeiden.",
        )
    return {"entries": entries, "count": len(entries), "truncated": truncated,
            "allowed_hosts": allowed}


@router.get("/remote-logs/hosts")
def get_available_hosts(current_user: dict = Depends(get_current_user)):
    """Return list of hosts visible to this user (from log files on disk)."""
    allowed = _user_allowed_hosts(current_user["username"])
    found: set[str] = set()
    if SYSLOG_DATA_DIR.exists():
        for log_file in SYSLOG_DATA_DIR.rglob("*.log"):
            hostname = _hostname_from_path(log_file)
            if allowed is None or hostname in allowed:
                found.add(hostname)
    return {"hosts": sorted(found)}


# ── Log-Datei-Explorer ────────────────────────────────────────────────────────

def _safe_log_path(rel_path: str, allowed_hosts: Optional[List[str]]) -> Path:
    """Resolve rel_path under SYSLOG_DATA_DIR and validate access. Raises HTTPException on error."""
    # Strict: no '..' components, no absolute paths (forward or back slash)
    if ".." in rel_path or rel_path.startswith("/") or rel_path.startswith("\\"):
        raise HTTPException(status_code=400, detail="Ungültiger Pfad")
    full = (SYSLOG_DATA_DIR / rel_path).resolve()
    # Must stay inside SYSLOG_DATA_DIR
    try:
        full.relative_to(SYSLOG_DATA_DIR.resolve())
    except ValueError:
        raise HTTPException(status_code=403, detail="Zugriff verweigert")
    # Extract hostname from first path component
    hostname = rel_path.split("/")[0].lower()
    if allowed_hosts is not None and hostname not in allowed_hosts:
        raise HTTPException(status_code=403, detail=f"Kein Zugriff auf Host '{hostname}'")
    return full


@router.get("/files")
def list_log_files(current_user: dict = Depends(get_current_user)):
    """Return hierarchical listing of log files grouped by host → year → month."""
    allowed = _user_allowed_hosts(current_user["username"])
    if not SYSLOG_DATA_DIR.exists():
        return {"tree": [], "total_files": 0, "total_bytes": 0}

    tree: Dict[str, Dict] = {}
    total_files = 0
    total_bytes = 0

    for f in sorted(SYSLOG_DATA_DIR.rglob("*.log*")):
        hostname = _hostname_from_path(f)
        if allowed is not None and hostname not in allowed:
            continue
        # relative path from SYSLOG_DATA_DIR
        rel = f.relative_to(SYSLOG_DATA_DIR)
        parts = rel.parts  # e.g. ("server01", "2026", "06", "server01_[10.0.0.1].log")
        host = parts[0]
        year = parts[1] if len(parts) > 2 else "—"
        month = parts[2] if len(parts) > 3 else "—"
        fname = parts[-1]
        stat = f.stat()
        total_files += 1
        total_bytes += stat.st_size

        tree.setdefault(host, {})
        tree[host].setdefault(year, {})
        tree[host][year].setdefault(month, [])
        tree[host][year][month].append({
            "name": fname,
            "path": str(rel).replace("\\", "/"),
            "size": stat.st_size,
            "modified": datetime.utcfromtimestamp(stat.st_mtime).isoformat() + "Z",
        })

    # Convert to list format for JSON serialisation
    result = []
    for host, years in sorted(tree.items()):
        host_entry = {"host": host, "years": []}
        for year, months in sorted(years.items(), reverse=True):
            year_entry = {"year": year, "months": []}
            for month, files in sorted(months.items(), reverse=True):
                year_entry["months"].append({
                    "month": month,
                    "files": sorted(files, key=lambda x: x["modified"], reverse=True),
                })
            host_entry["years"].append(year_entry)
        result.append(host_entry)

    return {"tree": result, "total_files": total_files, "total_bytes": total_bytes}


@router.get("/files/download")
def download_log_file(
    path: str = Query(..., description="Relative path under /data/syslog"),
    current_user: dict = Depends(get_current_user),
):
    """Stream a single log file to the browser."""
    allowed = _user_allowed_hosts(current_user["username"])
    full_path = _safe_log_path(path, allowed)
    if not full_path.exists() or not full_path.is_file():
        raise HTTPException(status_code=404, detail="Datei nicht gefunden")

    filename = full_path.name
    media_type = "application/gzip" if filename.endswith(".gz") else "text/plain"
    return FileResponse(
        path=str(full_path),
        media_type=media_type,
        filename=filename,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ── /etc/rsyslog.d/ include files ────────────────────────────────────────────

RSYSLOG_D = Path("/etc/rsyslog.d")
# Allow .conf and .json (lookup tables) — no path separators, no ..
_SAFE_NAME = re.compile(r"^[\w\-\.]+\.(conf|json)$")


def _safe_include_path(filename: str) -> Path:
    if not _SAFE_NAME.match(filename):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Ungültiger Dateiname (nur *.conf oder *.json erlaubt)")
    return RSYSLOG_D / filename


@router.get("/includes")
def list_includes(current_user: dict = Depends(get_current_user)):
    """List all .conf and .json files in /etc/rsyslog.d/."""
    if not RSYSLOG_D.exists():
        return {"files": []}
    files = []
    for f in sorted(list(RSYSLOG_D.glob("*.conf")) + list(RSYSLOG_D.glob("*.json"))):
        stat = f.stat()
        is_conf = f.suffix == ".conf"
        files.append({
            "name": f.name,
            "size": stat.st_size,
            "modified": datetime.utcfromtimestamp(stat.st_mtime).isoformat() + "Z",
            "managed": is_conf and f.read_text(encoding="utf-8", errors="replace").startswith(
                "# managed by rsyslog-manager"
            ) if stat.st_size < 4096 else False,
            "type": "json" if not is_conf else "conf",
        })
    return {"files": sorted(files, key=lambda x: x["name"])}


@router.get("/includes/{filename}")
def get_include(
    filename: str,
    current_user: dict = Depends(get_current_user),
):
    path = _safe_include_path(filename)
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Datei nicht gefunden")
    content = path.read_text(encoding="utf-8", errors="replace")
    stat = path.stat()
    return {
        "name": filename,
        "content": content,
        "size": stat.st_size,
        "modified": datetime.utcfromtimestamp(stat.st_mtime).isoformat() + "Z",
        "managed": content.startswith("# managed by rsyslog-manager"),
    }


@router.put("/includes/{filename}")
def put_include(
    filename: str,
    payload: RsyslogConfigUpdate,
    current_user: dict = Depends(require_role([UserRole.admin, UserRole.operator])),
):
    path = _safe_include_path(filename)
    if path.exists():
        # Backup before overwrite
        shutil.copy2(path, path.with_suffix(".conf.bak"))
    RSYSLOG_D.mkdir(parents=True, exist_ok=True)
    path.write_text(payload.content, encoding="utf-8")
    log_action(current_user["username"], "include.update", filename)
    return {"status": "success", "message": f"{filename} gespeichert."}


@router.delete("/includes/{filename}", status_code=status.HTTP_204_NO_CONTENT)
def delete_include(
    filename: str,
    current_user: dict = Depends(require_role([UserRole.admin])),
):
    path = _safe_include_path(filename)
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Datei nicht gefunden")
    content = path.read_text(encoding="utf-8", errors="replace")
    if content.startswith("# managed by rsyslog-manager"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Managed-Datei kann nicht manuell gelöscht werden. Deaktiviere die Funktion in den Einstellungen.",
        )
    path.unlink()
    log_action(current_user["username"], "include.delete", filename)


# ── Lookup-Tables ────────────────────────────────────────────────────────────

_SAFE_LOOKUP = re.compile(r"^lookup_[\w\-]+\.json$")


@router.get("/lookup-tables")
def list_lookup_tables(current_user: dict = Depends(get_current_user)):
    """Return all lookup_*.json files from /etc/rsyslog.d/ with their entries."""
    tables: List[Dict] = []
    for f in sorted(RSYSLOG_D.glob("lookup_*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            tables.append({
                "filename": f.name,
                "name": f.stem.replace("lookup_", "RSYSLOG_TBL_"),
                "entries": data.get("table", []),
            })
        except Exception:
            pass
    return {"tables": tables}


@router.put("/lookup-tables/{filename}")
def update_lookup_table(
    filename: str,
    entries: List[Dict],
    current_user: dict = Depends(require_role([UserRole.admin, UserRole.operator])),
):
    """Replace all entries in a lookup table and signal rsyslog to reload."""
    if not _SAFE_LOOKUP.match(filename):
        raise HTTPException(status_code=400, detail="Ungültiger Dateiname")
    path = RSYSLOG_D / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="Lookup-Tabelle nicht gefunden")
    existing = json.loads(path.read_text(encoding="utf-8"))
    # Validate entries
    for e in entries:
        if "index" not in e or "value" not in e:
            raise HTTPException(status_code=422, detail="Einträge müssen 'index' und 'value' haben")
    existing["table"] = entries
    path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    # Reload rsyslog so it picks up the updated lookup table (reloadOnHUP="on")
    try:
        subprocess.run(["sudo", "-n", "systemctl", "reload", LOG_SERVICE],
                       capture_output=True, timeout=10)
    except Exception:
        pass
    log_action(current_user["username"], "lookup_table.update",
               f"{filename} ({len(entries)} Einträge)")
    return {"status": "success", "message": f"{filename} gespeichert."}


@router.post("/lookup-tables")
def create_lookup_table(
    filename: str,
    current_user: dict = Depends(require_role([UserRole.admin])),
):
    """Create a new empty lookup table JSON file."""
    if not _SAFE_LOOKUP.match(filename):
        raise HTTPException(status_code=400, detail="Ungültiger Dateiname")
    path = RSYSLOG_D / filename
    if path.exists():
        raise HTTPException(status_code=409, detail="Datei existiert bereits")
    template = {"version": 1, "nomatch": "", "type": "string", "table": []}
    RSYSLOG_D.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(template, indent=2), encoding="utf-8")
    log_action(current_user["username"], "lookup_table.create", filename)
    return {"status": "success", "filename": filename}


# ── Heartbeat ────────────────────────────────────────────────────────────────

HEARTBEAT_WARN_S = 900    # 15 min
HEARTBEAT_CRIT_S = 3600   # 1 h

# The frontend polls /heartbeat every 10s (StatsView.vue); without a cache every poll does a
# full rglob()+stat() over all host directories. A short TTL is enough because the warn/crit
# status only changes at minute thresholds.
_HEARTBEAT_CACHE_TTL_S = 15
_heartbeat_cache: dict[str, tuple[float, list]] = {}  # allowed-key -> (ts, hosts)


def _compute_heartbeat(allowed: Optional[List[str]]) -> list:
    now = time.time()
    last_seen: Dict[str, float] = {}
    known_hosts: set = set()

    # List host directories without log files as "unknown" (e.g. just provisioned via
    # "create directory", no logs yet). Do NOT add category folders (e.g. "others", "BigIP")
    # as pseudo hosts: only if the folder is empty (freshly created) or contains at least one
    # file that is named after the folder itself.
    for host_dir in SYSLOG_DATA_DIR.iterdir():
        if not host_dir.is_dir():
            continue
        name = host_dir.name.lower()
        log_files = list(host_dir.rglob("*.log*"))
        if not log_files:
            # Empty folder: if it has subfolders (e.g. BigIP/NODE1, BigIP/NODE2) list them
            # individually so it is visible which group is silent; otherwise the folder itself.
            subdirs = sorted(d.name.lower() for d in host_dir.iterdir() if d.is_dir())
            if subdirs:
                known_hosts.update("%s/%s" % (name, sub) for sub in subdirs)
            else:
                known_hosts.add(name)
        elif any(_hostname_from_path(f) == name for f in log_files):
            known_hosts.add(name)

    # Walk all log files recursively and group by the actual hostname (not by top-level
    # directory) - covers the host-based as well as the category-based layout ("others/...").
    for f in SYSLOG_DATA_DIR.rglob("*.log*"):
        host = _hostname_from_path(f)
        known_hosts.add(host)
        try:
            mtime = f.stat().st_mtime
        except OSError:
            continue
        if host not in last_seen or mtime > last_seen[host]:
            last_seen[host] = mtime

    result = []
    for host in sorted(known_hosts):
        if allowed is not None and host not in allowed:
            continue
        last_ts = last_seen.get(host)
        if last_ts is None:
            result.append({"host": host, "last_seen": None, "age_seconds": None, "status": "unknown"})
        else:
            age = int(now - last_ts)
            result.append({
                "host": host,
                "last_seen": datetime.utcfromtimestamp(last_ts).isoformat() + "Z",
                "age_seconds": age,
                "status": "ok" if age < HEARTBEAT_WARN_S else ("warn" if age < HEARTBEAT_CRIT_S else "crit"),
            })
    return result


@router.get("/heartbeat")
def get_heartbeat(current_user: dict = Depends(get_current_user)):
    allowed = _user_allowed_hosts(current_user["username"])
    if not SYSLOG_DATA_DIR.exists():
        return {"hosts": [], "warn_threshold": HEARTBEAT_WARN_S, "crit_threshold": HEARTBEAT_CRIT_S,
                "unrestricted": allowed is None}

    key = ",".join(sorted(allowed)) if allowed is not None else "*"
    cached = _heartbeat_cache.get(key)
    now = time.time()
    if cached and now - cached[0] < _HEARTBEAT_CACHE_TTL_S:
        hosts = cached[1]
    else:
        hosts = _compute_heartbeat(allowed)
        _heartbeat_cache[key] = (now, hosts)

    return {"hosts": hosts, "warn_threshold": HEARTBEAT_WARN_S, "crit_threshold": HEARTBEAT_CRIT_S,
            "unrestricted": allowed is None}


# ── Event-rate + Anomalie-Erkennung ─────────────────────────────────────────

ANOMALY_ALERTS_JSON = Path("/etc/rsyslog-manager/anomaly_alerts.json")
ANOMALY_THROTTLE_S  = 3600   # min interval between anomaly emails per host
ANOMALY_FACTOR      = 3.0    # current hour > N× rolling average → anomaly


_RE_EVENT_TS = re.compile(rb'"(?:timereported|timestamp)"\s*:\s*"([^"]+)"')

# Incremental counting: read only the bytes appended to each file and remember the number of
# events per minute. Counts are complete (no line limit) without re-reading large files on
# every request or keeping them in memory.
_file_counts: dict[str, dict] = {}   # path -> {"inode", "offset", "minutes": {epoch_min: n}}
_file_counts_lock = threading.Lock()
_READ_CHUNK = 4 * 1024 * 1024


def _update_file_counts(path: Path, st: os.stat_result, ts_memo: dict) -> dict:
    """Read newly completed lines and return {epoch minute: count}."""
    key = str(path)
    state = _file_counts.get(key)
    if state is None or state["inode"] != st.st_ino or st.st_size < state["offset"]:
        state = {"inode": st.st_ino, "offset": 0, "minutes": {}}   # new, replaced or truncated
        _file_counts[key] = state
    if st.st_size == state["offset"]:
        return state["minutes"]

    minutes = state["minutes"]
    with path.open("rb") as fh:
        fh.seek(state["offset"])
        rest = b""
        while True:
            chunk = fh.read(_READ_CHUNK)
            if not chunk:
                break
            lines = (rest + chunk).split(b"\n")
            rest = lines.pop()          # partial line: count once complete
            for line in lines:
                state["offset"] += len(line) + 1
                m = _RE_EVENT_TS.search(line)
                if not m:
                    continue
                raw = m.group(1)
                memo_key = (raw[:16], raw[-6:])     # minute + UTC offset
                minute = ts_memo.get(memo_key)
                if minute is None:
                    ts = _parse_ts(raw.decode("ascii", "ignore"))
                    if ts is None:
                        continue
                    minute = ts_memo[memo_key] = int(ts.timestamp() // 60)
                minutes[minute] = minutes.get(minute, 0) + 1
    return minutes


def _count_events_per_host(allowed: Optional[List[str]], days_back: int = 14
                            ) -> Dict[str, Dict[str, int]]:
    """
    Returns {host: {"hourly": {0..23: count}, "daily": {0..days_back-1: count}}},
    Index 0 = the last 60 minutes or 24 hours.
    """
    if not SYSLOG_DATA_DIR.exists():
        return {}

    now = time.time()
    now_minute = int(now // 60)
    cutoff = now - days_back * 86400
    result: Dict[str, Dict[str, int]] = {}
    ts_memo: dict = {}

    with _file_counts_lock:
        seen = set()
        for f in SYSLOG_DATA_DIR.rglob("*.log"):
            # Group by the actual hostname (not the top-level directory),
            # see _hostname_from_path.
            host = _hostname_from_path(f)
            try:
                st = f.stat()
                if st.st_mtime < cutoff:
                    continue
                seen.add(str(f))
                if allowed is not None and host not in allowed:
                    continue
                minutes = _update_file_counts(f, st, ts_memo)
            except OSError:
                continue

            data = result.setdefault(host, {
                "hourly": {i: 0 for i in range(24)},
                "daily":  {i: 0 for i in range(days_back)},
            })
            for minute, count in minutes.items():
                age = now_minute - minute
                if age < 0:
                    continue
                if age < 24 * 60:
                    data["hourly"][age // 60] += count
                if age < days_back * 1440:
                    data["daily"][age // 1440] += count

        for gone in set(_file_counts) - seen:     # forget rotated or expired files
            del _file_counts[gone]

    return result


_EVENT_RATE_CACHE_TTL_S = 30  # StatsView.vue polls every 10s; a 14-day rescan over all hosts is
# expensive (re-reads every log file). A short cache is enough because the bucket data hardly
# changes within 30s.
_event_rate_cache: dict[str, tuple[float, dict]] = {}  # allowed-key -> (ts, counts)


def _count_events_per_host_cached(allowed: Optional[List[str]], days_back: int = 14) -> dict:
    """Like _count_events_per_host, with a short TTL cache for the aggregation."""
    key = ",".join(sorted(allowed)) if allowed is not None else "*"
    cached = _event_rate_cache.get(key)
    now = time.time()
    if cached and now - cached[0] < _EVENT_RATE_CACHE_TTL_S:
        return cached[1]
    result = _count_events_per_host(allowed, days_back=days_back)
    _event_rate_cache[key] = (now, result)
    return result


def _load_anomaly_times() -> Dict[str, str]:
    if ANOMALY_ALERTS_JSON.exists():
        try:
            return json.loads(ANOMALY_ALERTS_JSON.read_text())
        except Exception:
            pass
    return {}


def _save_anomaly_times(data: Dict[str, str]) -> None:
    ANOMALY_ALERTS_JSON.parent.mkdir(parents=True, exist_ok=True)
    ANOMALY_ALERTS_JSON.write_text(json.dumps(data, indent=2))


def _send_anomaly_email(host: str, current_count: int, avg_count: float,
                        recipients: List[str], smtp_cfg: dict) -> bool:
    if not recipients or not smtp_cfg.get("smtp_server"):
        return False
    body = (
        f"Anomalie erkannt auf Host: {host}\n\n"
        f"Events in der letzten Stunde: {current_count}\n"
        f"Durchschnitt (letzte 7 Tage):  {avg_count:.1f}\n"
        f"Faktor:                        {current_count / avg_count:.1f}×\n\n"
        f"Zeitpunkt: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC\n"
        f"-- RSYSLOG Manager"
    )
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = f"[RSYSLOG] Anomalie auf {host}: {current_count} Events/h"
    msg["From"]    = smtp_cfg.get("mail_from", "rsyslog-manager@localhost")
    msg["To"]      = ", ".join(recipients)
    try:
        with smtplib.SMTP(smtp_cfg["smtp_server"], int(smtp_cfg.get("smtp_port", 25)),
                          timeout=10) as s:
            s.sendmail(msg["From"], recipients, msg.as_string())
        return True
    except Exception:
        return False


@router.get("/event-rate")
def get_event_rate(current_user: dict = Depends(get_current_user)):
    allowed = _user_allowed_hosts(current_user["username"])
    counts  = _count_events_per_host_cached(allowed, days_back=14)

    hourly_out = []
    daily_out  = []
    anomalies  = []

    for host, data in counts.items():
        h_counts = [data["hourly"].get(i, 0) for i in range(24)]
        d_counts = [data["daily"].get(i, 0) for i in range(14)]
        hourly_out.append({"host": host, "counts": h_counts})
        daily_out.append({"host": host, "counts": d_counts})

        # Anomaly: last hour vs rolling 7-day hourly average
        current_h   = h_counts[0]
        rolling_avg = sum(h_counts[1:]) / max(len(h_counts) - 1, 1)
        if rolling_avg > 0 and current_h > ANOMALY_FACTOR * rolling_avg:
            anomalies.append({
                "host": host,
                "current_count": current_h,
                "rolling_avg": round(rolling_avg, 1),
                "factor": round(current_h / rolling_avg, 1),
            })

    # Send anomaly emails (throttled, maintenance-aware) — only for admin/operator
    if anomalies and (current_user.get("role") in ("admin", "operator")):
        from .settings import _read_email, is_maintenance_active
        from .groups import get_alert_recipients_for_host
        if not is_maintenance_active():
            smtp_cfg = _read_email().model_dump()
            if smtp_cfg.get("enabled"):
                alert_times = _load_anomaly_times()
                now_iso = datetime.utcnow().isoformat()
                changed = False
                for an in anomalies:
                    h = an["host"]
                    last = alert_times.get(h)
                    if last:
                        try:
                            elapsed = (datetime.utcnow() - datetime.fromisoformat(last)).total_seconds()
                            if elapsed < ANOMALY_THROTTLE_S:
                                continue
                        except Exception:
                            pass
                    recipients = get_alert_recipients_for_host(h)
                    if _send_anomaly_email(h, an["current_count"], an["rolling_avg"],
                                           recipients, smtp_cfg):
                        alert_times[h] = now_iso
                        changed = True
                        log_action(current_user["username"], "anomaly.alert",
                                   f"host={h} count={an['current_count']} avg={an['rolling_avg']:.1f}")
                if changed:
                    _save_anomaly_times(alert_times)

    return {
        "hourly": hourly_out,
        "daily":  daily_out,
        "anomalies": anomalies,
    }


# ── Receiver-Ports ───────────────────────────────────────────────────────────

def _parse_receiver_ports() -> List[Dict]:
    """
    Parse rsyslog.conf + all /etc/rsyslog.d/*.conf files to find configured
    UDP/TCP input modules and their ports.  Works without host network namespace.

    Handles both RainerScript style:
      module(load="imudp")  input(type="imudp" port="514")
    and legacy $-directive style:
      $ModLoad imudp  $UDPServerRun 514
    """
    conf_files: List[Path] = []
    if CONFIG_PATH.exists():
        conf_files.append(CONFIG_PATH)
    if RSYSLOG_D.exists():
        conf_files.extend(sorted(RSYSLOG_D.glob("*.conf")))

    loaded_modules: set = set()
    ports: List[Dict] = []

    # regex patterns
    re_module_load  = re.compile(r'module\s*\(\s*load\s*=\s*"(im\w+)"', re.IGNORECASE)
    re_input_block  = re.compile(r'input\s*\(\s*type\s*=\s*"(im\w+)"[^)]*port\s*=\s*"(\d+)"', re.IGNORECASE | re.DOTALL)
    re_legacy_load  = re.compile(r'^\s*\$ModLoad\s+(im\w+)', re.IGNORECASE | re.MULTILINE)
    re_udp_run      = re.compile(r'^\s*\$UDPServerRun\s+(\d+)', re.IGNORECASE | re.MULTILINE)
    re_tcp_run      = re.compile(r'^\s*\$InputTCPServerRun\s+(\d+)', re.IGNORECASE | re.MULTILINE)

    for cf in conf_files:
        try:
            text = cf.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue

        for m in re_module_load.finditer(text):
            loaded_modules.add(m.group(1).lower())
        for m in re_legacy_load.finditer(text):
            loaded_modules.add(m.group(1).lower())

        for m in re_input_block.finditer(text):
            mod  = m.group(1).lower()
            port = m.group(2)
            proto = "udp" if "udp" in mod else ("tcp" if "tcp" in mod else mod)
            ports.append({"proto": proto, "local": f"*:{port}", "port": port, "source": cf.name})

        for m in re_udp_run.finditer(text):
            ports.append({"proto": "udp", "local": f"*:{m.group(1)}", "port": m.group(1), "source": cf.name})
        for m in re_tcp_run.finditer(text):
            ports.append({"proto": "tcp", "local": f"*:{m.group(1)}", "port": m.group(1), "source": cf.name})

    # De-duplicate
    seen: set = set()
    unique: List[Dict] = []
    for p in ports:
        key = (p["proto"], p["port"])
        if key not in seen:
            seen.add(key)
            unique.append(p)

    return unique


@router.get("/receiver-ports")
def get_receiver_ports(current_user: dict = Depends(get_current_user)):
    """Return configured UDP/TCP input ports parsed from rsyslog.conf + /etc/rsyslog.d/."""
    return {"ports": _parse_receiver_ports()}


# ── Log-Directories ──────────────────────────────────────────────────────────

@router.get("/log-dirs")
def get_log_dirs(current_user: dict = Depends(get_current_user)):
    """Return /data/syslog/ subdirectories with size, ownership, and permissions."""
    import pwd
    import grp

    dirs: List[Dict] = []
    if not SYSLOG_DATA_DIR.exists():
        return {"base_dir": str(SYSLOG_DATA_DIR), "dirs": dirs}

    for d in sorted(SYSLOG_DATA_DIR.iterdir()):
        if not d.is_dir():
            continue
        try:
            size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
            st = d.stat()
            mode_oct = oct(st.st_mode)[-3:]
            try:
                owner = pwd.getpwuid(st.st_uid).pw_name
            except Exception:
                owner = str(st.st_uid)
            try:
                group = grp.getgrgid(st.st_gid).gr_name
            except Exception:
                group = str(st.st_gid)
            perms_ok = (owner in ("syslog", "rsyslog-mgr")) and (mode_oct in ("755", "750"))
            dirs.append({
                "name": d.name,
                "path": str(d),
                "size_bytes": size,
                "mode": mode_oct,
                "owner": owner,
                "group": group,
                "perms_ok": perms_ok,
            })
        except Exception:
            dirs.append({
                "name": d.name,
                "path": str(d),
                "size_bytes": 0,
                "mode": "???",
                "owner": "?",
                "group": "?",
                "perms_ok": False,
            })

    return {"base_dir": str(SYSLOG_DATA_DIR), "dirs": dirs}


@router.post("/log-dirs/ensure")
def ensure_log_dir(
    payload: dict,
    current_user: dict = Depends(require_role([UserRole.admin, UserRole.operator])),
):
    """Create /data/syslog/<host>/ if absent and set chown syslog:adm chmod 755.

    Uses /usr/local/bin/rsyslog-mklogdir (deployed by deploy script) via sudo so
    the rsyslog-mgr user doesn't need a blanket chown capability.
    """
    host = (payload.get("host") or "").strip()
    if not re.match(r"^[\w][\w\-\.]{0,62}$", host):
        raise HTTPException(status_code=400, detail="Ungültiger Hostname")

    existed = (SYSLOG_DATA_DIR / host).exists()
    result = subprocess.run(
        ["sudo", "-n", "/usr/local/bin/rsyslog-mklogdir", host],
        capture_output=True, text=True, timeout=10,
    )
    if result.returncode != 0:
        err = result.stderr.strip() or result.stdout.strip()
        raise HTTPException(status_code=500, detail=f"Verzeichnis anlegen fehlgeschlagen: {err}")

    log_action(current_user["username"], "log_dir.ensure", str(SYSLOG_DATA_DIR / host))
    action = "Berechtigungen korrigiert" if existed else "Verzeichnis erstellt"
    return {"status": "success", "path": str(SYSLOG_DATA_DIR / host), "message": f"{host}: {action}"}
