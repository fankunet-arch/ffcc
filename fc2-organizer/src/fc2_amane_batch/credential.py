"""``AmaneHostCredential``（原合同 §8.3）：redacted、不可序列化 / 复制、身份相等；token 只在构造 Authorization 头时读取。

入口模板：``__init__`` = T2；``__repr__`` / ``__str__`` / ``__format__`` = L-REDACT；``__reduce__`` / ``__reduce_ex__`` /
``__getstate__`` / ``__copy__`` / ``__deepcopy__`` = L-REFUSE；``__eq__`` / ``__hash__`` = L-IDENTITY。
校验只用不抛异常的纯谓词（C3）；非法令牌立即重绑为 ``None`` 并得到一个不可用的空凭据，构造本身不抛出（C4；R6.3 §6），
由 ``AmaneHostConfig`` 以固定文本拒绝空凭据。
已知窄限定（L6-31 / R6.1 §5）：致命异常恰好落在 ``__init__`` 的入口 ``RESUME`` 时，traceback 的该帧持有调用方传入的 token。
"""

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
        # R6.3 §6（EL-017）：校验失败时**不抛出**——任何经过 T2 跳板帧的异常都会让该帧的形参 ``token``（调用方的原始
        # 令牌）进入异常图（违反 C4 / P2）。非法令牌在这里立即丢弃，得到一个“空”凭据；AmaneHostConfig 以固定文本拒绝它。
        valid = type(token) is str and 0 < len(token) <= MAX_TOKEN_LENGTH
        if valid:
            for character in token:
                if not 0x21 <= ord(character) <= 0x7E:
                    valid = False
                    break
        character = None
        if not valid:
            token = None
        self._token = token
        token = None

    def _bearer(self):
        return self._token

    def _usable(self):
        return self._token is not None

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
