"""Custom exceptions for the RAG Chatbot services."""


class DocumentProcessingError(Exception):
    """Raised when document processing fails.

    Attributes:
        error_code: Machine-readable error code (e.g., NO_READABLE_CONTENT, INVALID_DOCUMENT).
        message: Human-readable error description.
    """

    def __init__(self, error_code: str, message: str) -> None:
        self.error_code = error_code
        self.message = message
        super().__init__(message)
