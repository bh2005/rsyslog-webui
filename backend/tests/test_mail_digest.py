import json
from types import SimpleNamespace

from app import mail_digest
from app.mail_digest import MailDigest

CFG = SimpleNamespace(enabled=True, smtp_server="smtp.example", bulk_interval_min=30, bulk_max_messages=50)


def _setup(tmp_path):
    sent = []
    queue, state = tmp_path / "mail.queue", tmp_path / "state.json"

    def add(host, n, msg="boom"):
        with queue.open("a", encoding="utf-8") as fh:
            for _ in range(n):
                fh.write(json.dumps({"host": host, "severity": "err", "program": "x", "msg": msg}) + "\n")

    def run(now, cfg=CFG, hold=False, send=None):
        MailDigest(queue, state).run_once(   # neue Instanz: prüft auch den gespeicherten Status
            cfg, lambda h: ["admin@example.net"], send or (lambda c, r, m: sent.append(m)),
            hold=hold, now=now)

    return add, run, sent, queue


def _count(msg):
    return msg.get_payload(decode=True).decode().count("x: ")


def test_fifty_messages_send_immediately_rest_waits(tmp_path):
    add, run, sent, _ = _setup(tmp_path)
    add("server01", 49)
    run(1000)
    assert sent == []
    add("server01", 71)
    run(1010)
    assert [_count(m) for m in sent] == [50, 50]
    run(1010 + 1799)
    assert len(sent) == 2
    run(1010 + 1800)
    assert _count(sent[-1]) == 20


def test_interval_is_per_host(tmp_path):
    add, run, sent, _ = _setup(tmp_path)
    add("a", 1)
    run(0)
    add("b", 1)
    run(600)
    run(1800)
    assert [m["Subject"] for m in sent] == ["rsyslog Alert: a (1 Meldungen)"]
    run(2400)
    assert len(sent) == 2


def test_smtp_failure_and_maintenance_keep_messages(tmp_path):
    add, run, sent, _ = _setup(tmp_path)

    def fail(*_):
        raise OSError("down")

    add("a", 50)
    run(0, send=fail)
    run(100, hold=True)
    assert sent == []
    run(200)
    assert _count(sent[0]) == 50


def test_partial_line_is_read_later_and_queue_is_truncated(tmp_path, monkeypatch):
    add, run, sent, queue = _setup(tmp_path)
    queue.write_text('{"host": "a", "msg": "hal', encoding="utf-8")
    run(0)
    with queue.open("a", encoding="utf-8") as fh:
        fh.write('f"}\n')
    monkeypatch.setattr(mail_digest, "TRUNCATE_AT", 1)
    run(10)
    assert queue.stat().st_size == 0
    add("a", 1)
    run(1810)
    assert "half" in sent[0].get_payload(decode=True).decode()


def test_personal_alerts_are_bundled_per_recipient(tmp_path):
    add, run, sent, queue = _setup(tmp_path)
    add("a", 1)
    with queue.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"to": "me@example.net", "host": "a", "msg": "mine"}) + "\n")
    run(0)
    run(1800)
    assert sorted((m["Subject"]) for m in sent) == [
        "rsyslog Alert (persoenlicher Filter): a (1 Meldungen)", "rsyslog Alert: a (1 Meldungen)"]


def test_disabled_discards(tmp_path):
    add, run, sent, _ = _setup(tmp_path)
    add("a", 10)
    run(0)
    run(10, cfg=SimpleNamespace(enabled=False, smtp_server=""))
    run(5000)
    assert sent == []
