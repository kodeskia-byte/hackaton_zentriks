"""Lightweight local SDK. Install with `pip install -e ./sdk`. This package is not on PyPI."""

from zentriks_sdk.client import ZentriksClient, span

__all__ = ["ZentriksClient", "span"]
