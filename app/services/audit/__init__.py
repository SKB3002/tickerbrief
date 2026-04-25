"""Audit persistence package for the Equity Research Agent.

Re-exports the public API so callers can write:
    from app.services.audit import AuditPersistence
"""

from app.services.audit.audit_persistence import AuditPersistence

__all__ = ["AuditPersistence"]
