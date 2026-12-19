from agentops_guard.console.auth import hash_password, verify_password


def test_password_hashing_is_salted_and_verifiable():
    h1, h2 = hash_password("correct horse"), hash_password("correct horse")
    assert h1 != h2 and h1.startswith("scrypt$")
    assert verify_password("correct horse", h1)
    assert not verify_password("wrong", h1)
    assert not verify_password("correct horse", "garbage")
