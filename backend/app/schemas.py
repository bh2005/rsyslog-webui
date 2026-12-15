from datetime import datetime
from enum import Enum
from pydantic import BaseModel, Field, model_validator
from typing import Literal


class TokenType(str, Enum):
    access = "access"


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"]
    expires_at: datetime
    role: str


class TokenPayload(BaseModel):
    sub: str
    role: str
    exp: int


class LoginRequest(BaseModel):
    username: str
    password: str


class Host(BaseModel):
    name: str
    display_name: str = ""
    ip: str = ""


class User(BaseModel):
    username: str
    role: str
    email: str = ""
    hosts: list[str] = []  # empty = unrestricted (admin); non-empty = restricted to these hosts
    mail_alerts: bool = True


class RsyslogConfigUpdate(BaseModel):
    content: str


class UserCreate(BaseModel):
    username: str
    password: str
    role: str = "viewer"
    email: str = ""
    hosts: list[str] = []
    mail_alerts: bool = True


class UserUpdate(BaseModel):
    password: str | None = None
    role: str | None = None
    email: str | None = None
    hosts: list[str] | None = None
    mail_alerts: bool | None = None


class ForwardingSettings(BaseModel):
    enabled: bool = False
    protocol: str = "tcp"  # "tcp" or "udp"
    host: str = ""
    port: int = 514


class AlertExclusion(BaseModel):
    """Ausnahme: passt eine Meldung auf ALLE gesetzten Felder, wird sie nie
    gemailt (weder allgemein noch persoenlich). Leere Felder zaehlen nicht."""
    program: str = Field("", max_length=64)    # exakter Programmname, z. B. "aide"
    contains: str = Field("", max_length=200)  # Text in der Meldung
    host: str = Field("", max_length=128)      # exakter Hostname (ohne Gross-/Kleinschreibung)
    comment: str = Field("", max_length=200)

    @model_validator(mode="after")
    def _check(self):
        for name in ("program", "contains", "host", "comment"):
            v = getattr(self, name).strip()
            if "\n" in v or "\r" in v:
                raise ValueError("Zeilenumbrueche sind nicht erlaubt")
            setattr(self, name, v)
        if not (self.program or self.contains or self.host):
            raise ValueError("Mindestens Programm, Text oder Host angeben")
        return self


class EmailSettings(BaseModel):
    enabled: bool = False
    smtp_server: str = ""
    smtp_port: int = 25
    mail_from: str = ""
    min_severity: int = 4  # 0=emerg, 1=alert, 2=crit, 3=err, 4=warning, 5=notice, 6=info
    bulk_interval_min: int = Field(30, ge=1, le=1440)    # send a host's digest after N minutes ...
    bulk_max_messages: int = Field(50, ge=1, le=1000)    # ... or N messages, whichever comes first
    exclusions: list[AlertExclusion] = Field(default_factory=list, max_length=100)
    # Recipients derived from user.email + user.hosts assignments


class UserAlert(BaseModel):
    """Persoenlicher Alert eines Users: Freitext-Suche, Mindest-Schweregrad, Facility
    und/oder Programmname, optional auf bestimmte Hosts eingeschraenkt. Unabhaengig
    von den globalen severity-basierten Email-Alerts in EmailSettings (nutzt aber
    deren SMTP-Config). Alle gesetzten Bedingungen werden UND-verknuepft."""
    id: str
    pattern: str = ""                 # Freitext-Contains-Match im Log-Inhalt; "" = kein Text-Filter
    min_severity: int | None = None   # 0=emerg..7=debug, "so schwer oder schwerer"; None = kein Filter
    facility: str = ""                # Exakter Match, z.B. "daemon", "local0"; "" = kein Filter
    program: str = ""                 # Contains-Match auf Programmname, z.B. "sshd"; "" = kein Filter
    hosts: list[str] = []             # leer = alle Hosts, die der User sehen darf


class UserAlertCreate(BaseModel):
    pattern: str = ""
    min_severity: int | None = None
    facility: str = ""
    program: str = ""
    hosts: list[str] = []


class RotationSettings(BaseModel):
    enabled: bool = True
    log_base_dir: str = "/data/syslog"
    rotate_count: int = 12
    rotate_interval: str = "monthly"
    compress: bool = True
    max_size_mb: int = 0
    date_ext: bool = True


class Group(BaseModel):
    name: str
    display_name: str = ""
    members: list[str] = []
    hosts: list[str] = []


class GroupCreate(BaseModel):
    name: str
    display_name: str = ""
    members: list[str] = []
    hosts: list[str] = []


class GroupUpdate(BaseModel):
    display_name: str | None = None
    members: list[str] | None = None
    hosts: list[str] | None = None


class MaintenanceWindow(BaseModel):
    name: str = ""
    start: str = "22:00"           # HH:MM
    end: str = "06:00"             # HH:MM
    days: list[int] = [0, 1, 2, 3, 4, 5, 6]  # 0=Mon … 6=Sun


class MaintenanceSettings(BaseModel):
    enabled: bool = False
    windows: list[MaintenanceWindow] = []
    pause_until: str | None = None  # ISO datetime or null


class PasswordChange(BaseModel):
    current_password: str
    new_password: str


class ProfileUpdate(BaseModel):
    email: str | None = None
