from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.guard import check_guard
from app.mail.parse import html_to_text, language_hint, mask_pii, normalise, normalise_email


def test_strips_quoted_reply_nl() -> None:
    body = "Beste,\n\nDe ketel doet het weer niet.\n\nGroeten,\nAn\n\nOp 3 dec. 2026 om 10:12 schreef Calora <support@calora.example>:\n> Beste An,\n> bedankt"
    n = normalise_email(body)
    assert "bedankt" not in n.text and "doet het weer niet" in n.text and n.removed_quote


def test_strips_quoted_reply_fr_and_en() -> None:
    assert "ancien" not in normalise(
        "Bonjour\n\nToujours en panne.\n\nLe 2 déc. 2026, Calora a écrit :\nancien message"
    )
    assert "old" not in normalise(
        "Hi\n\nStill broken.\n\nOn Tue, Dec 2, 2026 at 9:00 Calora wrote:\nold text"
    )


def test_strips_mobile_footer_and_sig_delimiter() -> None:
    n = normalise_email("Hallo\n\nVraagje.\n\nVerzonden vanaf mijn iPhone\n-- \nJan Peeters\nCEO")
    assert "iPhone" not in n.text and "CEO" not in n.text and n.removed_signature


def test_keeps_forwarded_content() -> None:
    body = "FYI zie hieronder\n\n---------- Forwarded message ---------\nVan: Buurman <b@x.example>\nOnderwerp: lek\n\nEr lekt water uit de buitenunit."
    n = normalise_email(body)
    assert n.forwarded and "lekt water" in n.text


def test_html_body() -> None:
    assert "Hallo" in html_to_text("<p>Hallo<br>wereld</p><style>x{}</style>")
    assert normalise_email("", "<div>Bonjour</div><div>Facture</div>").text == "Bonjour\nFacture"


def test_language_hint() -> None:
    assert language_hint("Beste, onze warmtepomp werkt niet meer. Kunt u helpen?") == "nl"
    assert language_hint("Bonjour, notre chaudière ne fonctionne pas depuis hier.") == "fr"
    assert language_hint("Hello, the heat pump is not working since this morning.") == "en"


def test_mask_pii() -> None:
    out = mask_pii("Bel 0475 12 34 56 of +32 9 123 45 67. IBAN BE68 5390 0754 7034.")
    assert "0475" not in out and "BE68" not in out and out.count("[PHONE]") == 2 and "[IBAN]" in out


@settings(max_examples=300)
@given(st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=400))
def test_normaliser_idempotent(s: str) -> None:
    once = normalise(s)
    assert normalise(once) == once


LINES = st.sampled_from(
    [
        "Hallo",
        "",
        "> quoted",
        "Op 3 dec. 2026 schreef X <x@y>:",
        "-- ",
        "Sent from my iPhone",
        "Envoyé de mon iPhone",
        "---------- Forwarded message ---------",
        "Bonjour",
        "  spaced  ",
        "From: someone",
    ]
)


@settings(max_examples=300)
@given(st.lists(LINES, max_size=20))
def test_normaliser_idempotent_structured(lines: list[str]) -> None:
    once = normalise("\n".join(lines))
    assert normalise(once) == once


def test_guard() -> None:
    own = {"support@calora.example"}
    assert (
        check_guard(from_email="support@calora.example", subject="x", headers={}, own_addresses=own).kind
        == "own_mail"
    )
    assert (
        check_guard(
            from_email="a@b.example", subject="Automatisch antwoord: afwezig", headers={}, own_addresses=own
        ).kind
        == "auto_reply"
    )
    assert (
        check_guard(
            from_email="a@b.example",
            subject="x",
            headers={"Auto-Submitted": "auto-replied"},
            own_addresses=own,
        ).kind
        == "auto_reply"
    )
    assert (
        check_guard(
            from_email="MAILER-DAEMON@mx.example", subject="Undeliverable", headers={}, own_addresses=own
        ).kind
        == "bounce"
    )
    assert (
        check_guard(
            from_email="a@b.example", subject="Nieuws", headers={"List-Unsubscribe": "<x>"}, own_addresses=own
        ).kind
        == "newsletter"
    )
    assert (
        check_guard(
            from_email="a@b.example", subject="Vraag", headers={"Auto-Submitted": "no"}, own_addresses=own
        ).kind
        == "none"
    )


def test_mask_pii_lowercase_iban_and_international_phone() -> None:
    out = mask_pii("iban be68 5390 0754 7034, bel +33 6 12 34 56 78 of 0031 6 12345678")
    assert "be68" not in out and "+33" not in out and "0031" not in out


def test_inbound_email_unfolds_headers() -> None:
    from datetime import UTC, datetime

    from app.domain.models import InboundEmail

    e = InboundEmail(
        message_id="<a@b>",
        from_email="x@y.example",
        subject="Urgent gas smell\r\n in the basement",
        received_at=datetime.now(UTC),
    )
    assert e.subject == "Urgent gas smell in the basement"


def test_outbound_headers_never_contain_newlines() -> None:
    from uuid import uuid4

    from app.core.settings import Settings
    from app.mail.smtp import OutboundMessage, build_email

    msg = OutboundMessage(
        ticket_id=uuid4(),
        idempotency_key="k",
        kind="safety",
        to_email="a@b.example",
        subject="Re: a\r\n b",
        body="x",
        in_reply_to="<m@x>\n",
    )
    em = build_email(msg, Settings(_env_file=None), "<id@calora.example>")  # type: ignore[call-arg]
    assert em["Subject"] == "Re: a b"
