"""
Define the navigation data rendered by the admin dashboard.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class AdminShortcut:
    """
    Link to a destination available on the current admin site.
    """

    admin_url: str
    name: str
    order: int
