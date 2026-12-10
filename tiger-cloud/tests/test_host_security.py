import re

import pytest

from tiger_cloud.host_security import (
    hash_host_credential,
    issue_host_credential,
    verify_host_credential,
)


def test_issued_host_credential_is_random_and_persisted_as_digest_only():
    first = issue_host_credential()
    second = issue_host_credential()
    assert first.token.startswith("tch_")
    assert first.token != second.token
    assert first.token_hash == hash_host_credential(first.token)
    assert re.fullmatch(r"[0-9a-f]{64}", first.token_hash)
    assert first.token not in first.token_hash


def test_host_credential_verification_fails_closed():
    issued = issue_host_credential()
    assert verify_host_credential(issued.token, issued.token_hash)
    assert not verify_host_credential("tch_wrong-token-value-xxxxxxxx", issued.token_hash)
    assert not verify_host_credential(issued.token, "not-a-digest")
    assert not verify_host_credential("", issued.token_hash)


@pytest.mark.parametrize("token", ["", "plain-secret", "tch_short", None])
def test_hash_rejects_invalid_token_format(token):
    with pytest.raises(ValueError):
        hash_host_credential(token)
