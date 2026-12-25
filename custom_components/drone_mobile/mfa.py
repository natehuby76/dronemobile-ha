"""Sign-in that answers the two-factor challenge it was actually sent.

A texted code only works for the login that sent it. The library starts a new login
(and sends a new text) each time it runs, so this keeps the first challenge and
answers that one.
"""
from __future__ import annotations

from pathlib import Path

from drone_mobile import DroneMobileClient
from drone_mobile.auth import AuthenticationManager
from drone_mobile.exceptions import AuthenticationError


class WrongCode(AuthenticationError):
    """The code was wrong. The same challenge can still be answered."""


class ChallengeEnded(AuthenticationError):
    """The challenge can no longer be answered. A new login is needed."""


class ResumableAuth(AuthenticationManager):
    """AuthenticationManager that can stop at the challenge and carry on later."""

    pending: dict | None = None

    def _respond_to_mfa_challenge(self, challenge_response: dict):
        if self.mfa_callback is None:
            self.pending = challenge_response
        return super()._respond_to_mfa_challenge(challenge_response)

    def submit_code(self, code: str) -> None:
        """Answer the pending challenge. Never starts a new login."""
        if self.pending is None:
            raise ChallengeEnded("There is no sign-in waiting for a code")
        code = "".join(code.split())
        if not (code.isascii() and code.isdigit() and len(code) == 6):
            raise WrongCode("The code must be 6 digits")
        with self._lock:
            self.mfa_callback = lambda _challenge: code
            try:
                super()._respond_to_mfa_challenge(self.pending)
            except AuthenticationError as err:
                if "Incorrect MFA code" in str(err):
                    raise WrongCode("Incorrect code") from err
                self.pending = None
                raise ChallengeEnded(str(err)) from err
            finally:
                self.mfa_callback = None
            self.pending = None


def make_client(username: str, password: str, token_dir: Path) -> DroneMobileClient:
    """Return a client whose sign-in can be finished with ``client.auth.submit_code``."""
    client = DroneMobileClient(username, password, token_dir=token_dir)
    client.auth = ResumableAuth(username, password, token_dir)
    return client
