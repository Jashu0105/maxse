"""Optional OAuth connectors (in-memory tokens only)."""

from maxse.connectors.google import GOOGLE_SCOPES, GoogleError, GoogleSession, google_tools
from maxse.connectors.oauth import (
    CALLBACK_PATH,
    DONE_PAGE,
    OAuthError,
    make_pkce,
    parse_callback,
    pkce_challenge,
    receive_redirect,
)
from maxse.connectors.outlook import OUTLOOK_SCOPES, OutlookError, OutlookSession, outlook_tools

__all__ = [
    "CALLBACK_PATH",
    "DONE_PAGE",
    "GOOGLE_SCOPES",
    "GoogleError",
    "GoogleSession",
    "OAuthError",
    "OUTLOOK_SCOPES",
    "OutlookError",
    "OutlookSession",
    "google_tools",
    "make_pkce",
    "outlook_tools",
    "parse_callback",
    "pkce_challenge",
    "receive_redirect",
]
