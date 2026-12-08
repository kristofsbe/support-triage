from email.message import EmailMessage

from app.mail.imap_poller import fetch_unseen, mark_seen, parse_message


def raw_email() -> bytes:
    m = EmailMessage()
    m["From"] = "=?utf-8?q?Fran=C3=A7oise_Dubois?= <francoise@courrier.example>"
    m["To"] = "support@calora.example"
    m["Subject"] = "Garantie chaudière"
    m["Message-ID"] = "<abc123@courrier.example>"
    m["Date"] = "Tue, 08 Dec 2026 09:00:00 +0100"
    m["Auto-Submitted"] = "no"
    m.set_content("Bonjour, ma chaudière est en panne.")
    m.add_attachment(b"\x89PNG....", maintype="image", subtype="png", filename="plaque.png")
    return m.as_bytes()


def test_parse_message() -> None:
    e = parse_message(raw_email())
    assert e.message_id == "<abc123@courrier.example>"
    assert e.from_email == "francoise@courrier.example" and e.from_name == "Françoise Dubois"
    assert "en panne" in e.body and e.subject == "Garantie chaudière"
    assert [a.filename for a in e.attachments] == ["plaque.png"]
    assert e.headers.get("Auto-Submitted") == "no"
    assert e.received_at.utcoffset() is not None


class FakeImap:
    def __init__(self, messages: dict[str, bytes]) -> None:
        self.messages = messages
        self.seen: set[str] = set()

    def select(self, mailbox: str = "INBOX") -> tuple[str, list[bytes | None]]:
        return "OK", [str(len(self.messages)).encode()]

    def uid(self, command: str, *args: object) -> tuple[str, list[object]]:
        if command == "SEARCH":
            return "OK", [" ".join(k for k in self.messages if k not in self.seen).encode()]
        if command == "FETCH":
            uid = str(args[0])
            return "OK", [(f"{uid} (UID {uid} BODY[] {{1}}".encode(), self.messages[uid]), b")"]
        if command == "STORE":
            self.seen.add(str(args[0]))
            return "OK", [None]
        raise AssertionError(command)


def test_fetch_unseen_and_mark_seen() -> None:
    client = FakeImap({"1": raw_email(), "2": raw_email().replace(b"abc123", b"def456")})
    got = fetch_unseen(client)
    assert [uid for uid, _ in got] == ["1", "2"]
    assert {e.message_id for _, e in got} == {"<abc123@courrier.example>", "<def456@courrier.example>"}
    mark_seen(client, "1")
    assert [uid for uid, _ in fetch_unseen(client)] == ["2"]


def test_unknown_charset_and_missing_message_id() -> None:
    raw = b"From: a@b.example\r\nSubject: x\r\nContent-Type: text/plain; charset=x-unknown-9\r\n\r\nHallo"
    e1, e2 = parse_message(raw), parse_message(raw)
    assert e1.body == "Hallo" and e1.message_id == e2.message_id and e1.message_id.startswith("<imap-")
