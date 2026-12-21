import logging

from mealbot.diagnostics import ErrorBuffer, Redactor


def test_redactor_hides_known_and_token_shaped_secrets():
    r = Redactor(["supersecretmealie"])
    text = ("x supersecretmealie Authorization: Bearer abcdefgh12345678 http://u:pw@host/ "
            "eyJhbGciOiJI.eyJzdWIiOiIx.SflKxwRJSMeKKF2QT4")
    out = r(text)
    for bad in ("supersecretmealie", "abcdefgh12345678", "u:pw", "eyJhbGci"):
        assert bad not in out


def test_error_buffer_keeps_redacted_tracebacks():
    buf = ErrorBuffer(Redactor(["hunter22hunter"]))
    log = logging.getLogger("t.diag")
    log.addHandler(buf)
    try:
        raise ValueError("boom hunter22hunter")
    except ValueError:
        log.exception("failed")
    log.info("ignored")
    log.removeHandler(buf)
    assert len(buf.entries) == 1
    assert "ValueError" in buf.entries[0].text and "hunter22hunter" not in buf.entries[0].text
