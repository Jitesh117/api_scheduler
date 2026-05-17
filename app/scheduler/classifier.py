import httpx
from app.models import ErrorClass, RunStatus


RETRYABLE_ERRORS = {
    ErrorClass.SERVER_ERROR,
    ErrorClass.TIMEOUT,
    ErrorClass.CONNECTION_ERROR,
}


def classify_exception(exc: Exception) -> ErrorClass:
    if isinstance(exc, (httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout)):
        return ErrorClass.TIMEOUT

    if isinstance(exc, httpx.TimeoutException):
        return ErrorClass.TIMEOUT

    if isinstance(exc, httpx.ConnectError):
        msg = str(exc).lower()
        if any(phrase in msg for phrase in (
            "name or service not known",
            "nodename nor servname provided",
            "failed to resolve",
            "no address associated",
        )):
            return ErrorClass.DNS_ERROR
        return ErrorClass.CONNECTION_ERROR

    if isinstance(exc, httpx.RemoteProtocolError):
        return ErrorClass.CONNECTION_ERROR

    if isinstance(exc, httpx.RequestError):
        return ErrorClass.CONNECTION_ERROR

    return ErrorClass.CONNECTION_ERROR


def classify_status_code(status_code: int) -> ErrorClass | None:
    if status_code == 429:
        return ErrorClass.SERVER_ERROR

    if 400 <= status_code < 500:
        return ErrorClass.CLIENT_ERROR

    if status_code >= 500:
        return ErrorClass.SERVER_ERROR

    return None


def error_class_to_run_status(error_class: ErrorClass) -> RunStatus:
    if error_class == ErrorClass.TIMEOUT:
        return RunStatus.TIMED_OUT
    return RunStatus.FAILED


def is_retryable(error_class: ErrorClass) -> bool:
    return error_class in RETRYABLE_ERRORS