"""R3 DPAPI（F04）探针：加密往返、旧明文迁移、篡改 / 非本账户密文的失败路径不泄漏 token、1000 次往返无异常。

运行（在 fc2-organizer 目录）：
  set PYTHONUTF8=1
  python -m pytest -c pyproject.toml --rootdir . <本文件> -q -s -p no:cacheprovider
"""

from __future__ import annotations

import base64
import os

import pytest

from fc2_organizer_app import settings as s

pytestmark = pytest.mark.skipif(os.name != "nt", reason="DPAPI")

SECRET = "SuperSecretToken-ABC123"


def test_roundtrip_and_no_plaintext_on_disk(tmp_path):
    s.write_token(SECRET, tmp_path)
    raw = (tmp_path / s.TOKEN_FILE).read_bytes()
    assert raw.startswith(b"ffcc-dpapi-v1:") and SECRET.encode() not in raw
    assert s.read_token(tmp_path) == SECRET
    assert not (tmp_path / (s.TOKEN_FILE + ".tmp")).exists()


def test_legacy_plaintext_migrated(tmp_path):
    (tmp_path / s.TOKEN_FILE).write_text(SECRET, encoding="ascii")
    assert s.read_token(tmp_path) == SECRET
    assert (tmp_path / s.TOKEN_FILE).read_text(encoding="ascii").startswith(s.DPAPI_PREFIX)
    assert s.read_token(tmp_path) == SECRET


def test_tampered_ciphertext_error_does_not_leak(tmp_path):
    s.write_token(SECRET, tmp_path)
    text = (tmp_path / s.TOKEN_FILE).read_text(encoding="ascii")
    blob = bytearray(base64.b64decode(text[len(s.DPAPI_PREFIX):]))
    blob[-5] ^= 0xFF
    (tmp_path / s.TOKEN_FILE).write_text(s.DPAPI_PREFIX + base64.b64encode(bytes(blob)).decode(), encoding="ascii")
    with pytest.raises(s.SettingsError) as info:
        s.read_token(tmp_path)
    assert SECRET not in str(info.value) and info.value.__cause__ is None
    # 另一种熵（模拟其它软件 / 账户写的 DPAPI 数据）
    original = s._DPAPI_ENTROPY
    try:
        s._DPAPI_ENTROPY = b"other"
        s.write_token(SECRET, tmp_path)
    finally:
        s._DPAPI_ENTROPY = original
    with pytest.raises(s.SettingsError):
        s.read_token(tmp_path)


def test_many_roundtrips(tmp_path):
    for i in range(1000):
        token = f"t{i}-" + "x" * (i % 400)
        assert s._dpapi(s._dpapi(token.encode(), protect=True), protect=False) == token.encode()
