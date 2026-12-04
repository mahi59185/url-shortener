import string

from app.services import short_codes


def test_generate_short_code_uses_secrets_choice_and_base62(monkeypatch) -> None:
    choices: list[str] = []

    def choose(alphabet: str) -> str:
        choices.append(alphabet)
        return alphabet[0]

    monkeypatch.setattr(short_codes.secrets, "choice", choose)

    code = short_codes.generate_short_code()

    assert code == short_codes.BASE62_ALPHABET[0] * 7
    assert len(choices) == 7
    assert all(alphabet == string.ascii_letters + string.digits for alphabet in choices)
    assert len(set(short_codes.BASE62_ALPHABET)) == 62
