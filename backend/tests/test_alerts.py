"""Tests for the generated mail alert config (run from ./backend: pytest)."""
import shutil
from pathlib import Path

import pytest

from app import groups, settings
from app.models import UserRole, fake_users_db
from app.schemas import EmailSettings, Group

CFG = EmailSettings(enabled=True, smtp_server="mail.example.com", mail_from="syslog@example.com", min_severity=3)


def user(name, role=UserRole.viewer, email="", hosts=(), **extra):
    return {"username": name, "hashed_password": "x", "role": role, "email": email, "hosts": list(hosts), **extra}


@pytest.fixture()
def users(monkeypatch, tmp_path):
    saved = dict(fake_users_db)
    fake_users_db.clear()
    monkeypatch.setattr(groups, "GROUPS_JSON", tmp_path / "groups.json")
    monkeypatch.setattr(groups, "SETTINGS_DIR", tmp_path)
    fake_users_db["boss"] = user("boss", UserRole.admin, "boss@example.com")
    fake_users_db["ann"] = user("ann", email="ann@example.com", hosts=["server01"])
    fake_users_db["bob"] = user("bob", email="bob@example.com", hosts=["server02"], mail_alerts=False)
    yield fake_users_db
    fake_users_db.clear()
    fake_users_db.update(saved)


def test_only_assigned_hosts_and_opt_out(users):
    assert groups.collect_email_recipients() == [("ann@example.com", ["server01"])]


def test_group_hosts_count(users):
    groups._save_groups({"web": Group(name="web", display_name="Web", members=["ann"], hosts=["Server03"])})
    assert groups.collect_email_recipients() == [("ann@example.com", ["server01", "server03"])]


def test_unassigned_hosts_go_to_admins(users):
    assert groups.get_alert_recipients_for_host("server01") == ["ann@example.com"]
    assert groups.get_alert_recipients_for_host("server99") == ["boss@example.com"]


def test_config_queues_matching_messages(users):
    conf = settings.build_alert_conf(CFG)
    assert 'ruleset(name="manager_alerts")' in conf
    assert 'action(type="omfile"' in conf and "$syslogseverity <= 3" in conf
    assert "ommail" not in conf and "@example.com" not in conf


def test_personal_alerts_respect_permissions_and_opt_out(users, monkeypatch):
    from app import user_alerts
    from app.schemas import UserAlert
    alert = UserAlert(id="1", pattern='x" or 1', hosts=["server01", "server02"])
    monkeypatch.setattr(user_alerts, "get_all_user_alerts", lambda: {"ann": [alert], "bob": [alert]})
    conf = settings.build_alert_conf(CFG)
    assert 'set $.manager_to = "ann@example.com";' in conf and "bob@example.com" not in conf
    assert '$msg contains "x\\" or 1"' in conf and 'tolower($hostname) == "server02"' not in conf


def test_disabled_config_is_still_valid(users):
    conf = settings.build_alert_conf(EmailSettings())
    assert "continue" in conf and "action(" not in conf


@pytest.mark.skipif(not (shutil.which("rsyslogd") or Path(settings.RSYSLOGD).exists()), reason="rsyslogd not installed")
def test_rsyslogd_accepts_config(users):
    settings._check_alert_conf(settings.build_alert_conf(CFG))
    settings._check_alert_conf(settings.build_alert_conf(EmailSettings()))
