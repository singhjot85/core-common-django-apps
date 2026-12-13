"""
Expose signals for extending the core admin sites.
"""

from django.dispatch import Signal

# Provides the site, request, and context. Receivers can return context overrides.
admin_context_ready = Signal()

# Provides the site. Receivers return URL patterns the site should mount.
admin_urls_ready = Signal()
