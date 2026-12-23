class CommerceError(Exception):
    def __init__(self, code: str, message: str, status: int = 409, **details):
        super().__init__(message)
        self.code = code
        self.status = status
        self.details = details


def missing(resource: str) -> CommerceError:
    return CommerceError("NOT_FOUND", f"{resource} not found", 404)
