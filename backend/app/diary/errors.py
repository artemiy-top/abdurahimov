class DiaryError(Exception):
    """Ожидаемая ошибка дневника, безопасная для ответа клиенту."""

    def __init__(self, status: int, code: str, message: str, field: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.field = field
