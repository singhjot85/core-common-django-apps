"""
Expose the signal for extending the core admin sites' template context.
"""

from django.dispatch import Signal

# Provides the site, request, and context. Receivers can return context overrides.
admin_context_ready = Signal()
