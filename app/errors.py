class AppError(Exception):
    """A rule was broken. The message is safe to show to the user or the model."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status
