"""Errors whose message is written for the user."""


class UserFacingError(Exception):
    """A failure the worker shows the user as is.

    `note` is plain language for the progress card; `detail` is technical
    context that goes to the backend log only.
    """

    def __init__(self, note: str, detail: str = "") -> None:
        super().__init__(detail or note)
        self.note = note
        self.detail = detail
