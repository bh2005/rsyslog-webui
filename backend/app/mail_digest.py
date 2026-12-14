"""Sammelmails pro Host.

rsyslog schreibt alarmwürdige Meldungen als JSON-Zeilen in QUEUE_FILE (siehe
settings.build_alert_conf). Ein Hintergrund-Thread puffert sie je Host und verschickt
eine Mail, sobald `bulk_max_messages` erreicht sind oder die älteste Meldung
`bulk_interval_min` Minuten wartet. Zeilen mit "to" stammen aus persönlichen
Alarmen und werden je Empfänger und Host gebündelt.
"""
import json
import logging
import smtplib
import threading
import time
from email.mime.text import MIMEText
from pathlib import Path

logger = logging.getLogger(__name__)

QUEUE_FILE = Path("/var/spool/rsyslog/rsyslog-manager-mail.queue")
STATE_FILE = Path("/etc/rsyslog-manager/mail_digest_state.json")

POLL_S           = 10
RETRY_S          = 60                # Pause nach einem SMTP-Fehler
MAX_PENDING      = 1000              # je Host, falls SMTP ausfällt oder Wartung läuft
READ_CHUNK       = 5 * 1024 * 1024   # je Durchlauf
TRUNCATE_AT      = 5 * 1024 * 1024
MAX_MSG_CHARS    = 2000


class MailDigest:
    def __init__(self, queue_file: Path = QUEUE_FILE, state_file: Path = STATE_FILE):
        self.queue_file = queue_file
        self.state_file = state_file
        self.retry_after = 0.0
        self.offset = 0
        self.hosts: dict[str, dict] = {}   # "to\thost" -> {"items": [...], "dropped": n}
        try:
            data = json.loads(state_file.read_text(encoding="utf-8"))
            self.offset, self.hosts = data["offset"], data["hosts"]
        except FileNotFoundError:
            pass
        except Exception:
            logger.exception("Mail-Digest: Status unlesbar, starte leer")

    def _save(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"offset": self.offset, "hosts": self.hosts}), encoding="utf-8")
        tmp.replace(self.state_file)

    def _read_queue(self, now: float) -> bool:
        try:
            size = self.queue_file.stat().st_size
        except FileNotFoundError:
            return False
        if size < self.offset:           # Datei wurde gekürzt oder neu angelegt
            self.offset = 0
        with self.queue_file.open("rb") as fh:
            fh.seek(self.offset)
            chunk = fh.read(READ_CHUNK)
        end = chunk.rfind(b"\n") + 1     # nur vollständige Zeilen
        if not end:
            if len(chunk) == READ_CHUNK:  # überlange Zeile überspringen
                self.offset += len(chunk)
                return True
            return False
        for line in chunk[:end].split(b"\n"):
            try:
                item = json.loads(line.decode("utf-8", errors="replace"))
                host = item["host"]
            except Exception:
                continue
            item["msg"] = str(item.get("msg", ""))[:MAX_MSG_CHARS]
            item["recv"] = now
            key = f"{item.pop('to', '')}\t{host}"
            buf = self.hosts.setdefault(key, {"items": [], "dropped": 0})
            buf["items"].append(item)
            if len(buf["items"]) > MAX_PENDING:
                del buf["items"][0]
                buf["dropped"] += 1
        self.offset += end
        return True

    def _compact_queue(self) -> None:
        """Vollständig gelesene, groß gewordene Queue leeren (omfile hängt nur an)."""
        try:
            size = self.queue_file.stat().st_size
            if size >= TRUNCATE_AT and size == self.offset:
                with self.queue_file.open("r+b") as fh:
                    fh.truncate(0)
                self.offset = 0
                self._save()
        except FileNotFoundError:
            pass
        except OSError as exc:
            logger.warning("Mail-Digest: Queue kann nicht geleert werden: %s", exc)

    def run_once(self, cfg, recipients_for, send, hold: bool = False, now: float | None = None) -> None:
        now = time.time() if now is None else now

        if not cfg.enabled or not cfg.smtp_server:
            # Deaktiviert: Puffer verwerfen, neue Zeilen überspringen
            size = self.queue_file.stat().st_size if self.queue_file.exists() else 0
            if self.hosts or size != self.offset:
                self.hosts, self.offset = {}, size
                self._save()
            return

        if self._read_queue(now):
            self._save()
        self._compact_queue()

        if hold or now < self.retry_after:
            return

        interval = cfg.bulk_interval_min * 60
        for key in list(self.hosts):
            to, _, host = key.partition("\t")
            buf = self.hosts[key]
            while buf["items"] and (len(buf["items"]) >= cfg.bulk_max_messages
                                    or now - buf["items"][0]["recv"] >= interval):
                batch = buf["items"][:cfg.bulk_max_messages]
                recipients = [to] if to else recipients_for(host)
                if recipients:
                    try:
                        send(cfg, recipients, build_mail(host, batch, buf["dropped"], personal=bool(to)))
                    except Exception as exc:
                        logger.warning("Mail-Digest: Versand für %s fehlgeschlagen: %s", host, exc)
                        self.retry_after = now + RETRY_S
                        return
                del buf["items"][:len(batch)]
                buf["dropped"] = 0
                if not buf["items"]:
                    del self.hosts[key]
                self._save()


def build_mail(host: str, batch: list[dict], dropped: int = 0, personal: bool = False) -> MIMEText:
    lines = [f"Host: {host}", f"Meldungen: {len(batch)}"]
    if dropped:
        lines.append(f"Verworfen (Puffer voll): {dropped}")
    lines.append("")
    lines += [f"{i.get('time', '')}  {i.get('severity', '')}  {i.get('program', '')}: {i['msg'].strip()}"
              for i in batch]
    msg = MIMEText("\n".join(lines) + "\n", "plain", "utf-8")
    safe_host = " ".join(host.split())
    kind = " (persoenlicher Filter)" if personal else ""
    msg["Subject"] = f"rsyslog Alert{kind}: {safe_host} ({len(batch)} Meldungen)"
    return msg


def send_smtp(cfg, recipients: list[str], msg: MIMEText) -> None:
    msg["From"] = cfg.mail_from or "rsyslog-manager@localhost"
    msg["To"] = ", ".join(recipients)
    with smtplib.SMTP(cfg.smtp_server, cfg.smtp_port, timeout=10) as smtp:
        smtp.sendmail(msg["From"], recipients, msg.as_string())


def _loop() -> None:
    from .groups import get_alert_recipients_for_host
    from .settings import _read_email, is_maintenance_active

    digest = MailDigest()
    while True:
        try:
            digest.run_once(_read_email(), get_alert_recipients_for_host, send_smtp,
                            hold=is_maintenance_active())
        except Exception:
            logger.exception("Mail-Digest: Durchlauf fehlgeschlagen")
        time.sleep(POLL_S)


def start() -> None:
    threading.Thread(target=_loop, name="mail-digest", daemon=True).start()
