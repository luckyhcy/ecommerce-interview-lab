class BizError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        self.code = code
        self.message = message
        self.status = status
        super().__init__(message)


class IllegalTransition(BizError):
    def __init__(self, src: str, dst: str):
        super().__init__("illegal_state", f"不允许从 {src} 迁移到 {dst}", 409)
        self.src = src
        self.dst = dst
