import secrets
import string

CODE_LENGTH = 7
BASE62_ALPHABET = string.ascii_letters + string.digits


def generate_short_code() -> str:
    return "".join(secrets.choice(BASE62_ALPHABET) for _ in range(CODE_LENGTH))
