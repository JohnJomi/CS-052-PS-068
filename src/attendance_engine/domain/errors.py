"""Command rejection codes (architecture §8)."""
from enum import Enum


class ErrorCode(str, Enum):
    FREEZE = "E-FREEZE"
    LATE_MED = "E-LATE-MED"
    NO_CERT = "E-NO-CERT"
    LATE_BRV = "E-LATE-BRV"
    BRV_ONCE = "E-BRV-ONCE"
    BRV_LEN = "E-BRV-LEN"
    NO_OD = "E-NO-OD"
    CAP_DUTY = "E-CAP-DUTY"
    NOT_CONDONABLE = "E-NOT-CONDONABLE"
    CONDONE_MAX = "E-CONDONE-MAX"
    NO_STUDENT = "E-NO-STUDENT"
    NO_COURSE = "E-NO-COURSE"
    PRINCIPAL_REQ = "E-PRINCIPAL-REQ"
    BAD_CMD = "E-BAD-CMD"


class InputFileError(Exception):
    """Raised only for unreadable/invalid input files (CLI exits non-zero)."""


class CommandError(Exception):
    """A command was rejected; carries an ErrorCode. Never aborts the run."""

    def __init__(self, code: ErrorCode, message: str = ""):
        super().__init__(f"{code.value}: {message}" if message else code.value)
        self.code = code
        self.message = message
