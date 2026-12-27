class TmsError(Exception):
    """Base class for everything that can go wrong with the TMS."""


class TmsUnavailable(TmsError):
    """Still failing after every retry. A write may or may not have been saved."""


class TmsAuthError(TmsError):
    """The API key was refused."""


class TmsRejected(TmsError):
    """The TMS understood the request and said no, so retrying cannot help."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
