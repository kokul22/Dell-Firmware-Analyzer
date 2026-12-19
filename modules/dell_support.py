"""Safe, browser-assisted links to Dell's public Support portal.

This module deliberately does not authenticate, scrape pages, or send asset
identifiers to undocumented endpoints. The operator enters the Service Tag
inside Dell's own browser UI after choosing to open the portal.
"""
from __future__ import annotations

import re


def support_home_url(country_code: str = "in") -> str:
    """Return Dell's public Support home URL for a two-letter country code."""
    country = str(country_code or "").strip().lower()
    if not re.fullmatch(r"[a-z]{2}", country):
        raise ValueError("country_code must be a two-letter ISO country code")
    return f"https://www.dell.com/support/home/en-{country}"


def support_drivers_url(country_code: str = "in") -> str:
    """Return Dell's public drivers/support entry point for the selected region."""
    return support_home_url(country_code)
