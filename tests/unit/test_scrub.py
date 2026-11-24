from cegep_mcp.scraper.record import scrub


def test_scrubber_discards_secrets_and_personal_data():
    html = """<div id="student-1234567" data-person="Real Name">Real Name<!-- secret --><a href="https://site.test/a?SID=private" onclick="secret()">Private grade 95%</a><input value="password"><script>secret()</script></div>"""
    result = scrub(html)
    for value in ("Real Name", "1234567", "private", "secret", "password", "95%"):
        assert value not in result
