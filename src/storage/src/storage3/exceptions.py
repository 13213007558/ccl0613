from json import JSONDecodeError
from typing import NoReturn, Optional, TypedDict, Union

from httpx import HTTPStatusError
from pydantic import BaseModel

from .utils import StorageException


class VectorBucketException(Exception):
    def __init__(self, msg: str) -> None:
        self.msg = msg


class VectorBucketErrorMessage(BaseModel):
    statusCode: Union[str, int]
    error: str
    message: str
    code: Optional[str] = None


class StorageApiErrorDict(TypedDict):
    name: str
    message: str
    code: str
    status: Union[int, str]


class StorageApiError(StorageException):
    """Error raised when an operation on the storage API fails."""

    def __init__(self, message: str, code: str, status: Union[int, str]) -> None:
        error_message = (
            f"{{'statusCode': {status}, 'error': {code}, 'message': {message}}}"
        )
        super().__init__(error_message)
        self.name = "StorageApiError"
        self.message = message
        self.code = code
        self.status = status

    def to_dict(self) -> StorageApiErrorDict:
        return {
            "name": self.name,
            "code": self.code,
            "message": self.message,
            "status": self.status,
        }


def handle_storage_api_error(exc: HTTPStatusError) -> NoReturn:
    """Wrap an :class:`httpx.HTTPStatusError` in a clear :class:`StorageApiError`.

    The Storage API normally returns a JSON error body shaped like
    ``{"statusCode": ..., "error": ..., "message": ...}``. When a proxy (e.g.
    nginx) sits in front of the service, an error response can instead be HTML or
    plain text, in which case ``response.json()`` raises an opaque
    ``JSONDecodeError``. This helper guarantees callers always receive a
    ``StorageApiError`` regardless of the error body's content type, while
    leaving the well-formed JSON error case untouched.
    """
    response = exc.response
    try:
        data = response.json()
        message, code, status = data["message"], data["error"], data["statusCode"]
    except (JSONDecodeError, KeyError, TypeError):
        raise StorageApiError(
            "The request failed and the error response could not be parsed as a "
            f"Storage API error (status {response.status_code}): '{response.text}'",
            "InternalError",
            response.status_code,
        ) from exc

    raise StorageApiError(message, code, status) from exc
