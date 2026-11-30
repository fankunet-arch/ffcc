"""``AmaneHostCredential``（原合同 §8.3）：redacted、不可序列化 / 复制、身份相等；token 只在构造 Authorization 头时读取。

入口模板：``__init__`` = T2；``__repr__`` / ``__str__`` / ``__format__`` = L-REDACT；``__reduce__`` / ``__reduce_ex__`` /
``__getstate__`` / ``__copy__`` / ``__deepcopy__`` = L-REFUSE；``__eq__`` / ``__hash__`` = L-IDENTITY。
校验只用不抛异常的纯谓词（C3）；失败路径先把持有 token 的局部重绑为 ``None`` 再抛出（C4）。
已知窄限定（L6-31 / R6.1 §5）：致命异常恰好落在 ``__init__`` 的入口 ``RESUME`` 时，traceback 的该帧持有调用方传入的 token。
"""

from fc2_amane_batch.errors import AmaneBatchConfigError

__all__ = ["AmaneHostCredential", "MAX_TOKEN_LENGTH"]

MAX_TOKEN_LENGTH = 512


class AmaneHostCredential:
    __slots__ = ("_token",)

    def __init__(self, token):
        try:
            return self._init(token)
        except (KeyboardInterrupt, SystemExit, GeneratorExit) as _fe:
            _fe.__traceback__ = None
            _fe.__context__ = None
            _fe.__cause__ = None
            raise

    def _init(self, token):
        valid = type(token) is str and 0 < len(token) <= MAX_TOKEN_LENGTH
        if valid:
            for character in token:
                if not 0x21 <= ord(character) <= 0x7E:
                    valid = False
                    break
        character = None
        if not valid:
            token = None
            raise AmaneBatchConfigError("invalid amane host credential")
        self._token = token
        token = None

    def _bearer(self):
        return self._token

    def __repr__(self):
        return "AmaneHostCredential(<redacted>)"

    def __str__(self):
        return "AmaneHostCredential(<redacted>)"

    def __format__(self, format_spec):
        return "AmaneHostCredential(<redacted>)"

    def __reduce__(self):
        raise TypeError("AmaneHostCredential cannot be serialized or copied")

    def __reduce_ex__(self, protocol):
        raise TypeError("AmaneHostCredential cannot be serialized or copied")

    def __getstate__(self):
        raise TypeError("AmaneHostCredential cannot be serialized or copied")

    def __copy__(self):
        raise TypeError("AmaneHostCredential cannot be serialized or copied")

    def __deepcopy__(self, memo):
        raise TypeError("AmaneHostCredential cannot be serialized or copied")

    def __eq__(self, other):
        return self is other

    def __hash__(self):
        return id(self)
