"""Fehler mit einem Code, damit die Oberfläche sie in der gewählten Sprache anzeigen kann.

Der Text selbst ist die deutsche Fassung und dient als Rückfall und für die Logs.
"""


class CodedError(Exception):
    def __init__(self, message: str, code: str = "unknown", params: dict | None = None):
        super().__init__(message)
        self.code = code
        self.params = params or {}
