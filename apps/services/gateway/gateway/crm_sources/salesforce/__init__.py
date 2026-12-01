"""The Salesforce mirror adapter (WS-MIR MIR-1a, ``crm_connectors.md`` §4).

``client`` holds the adapter, ``soql`` writes each query, and ``objects``
decides which objects and fields the mirror reads.
"""

from gateway.crm_sources.salesforce.client import (
    SalesforceObjectSkipped,
    SalesforceSource,
    SalesforceStop,
)

__all__ = ["SalesforceObjectSkipped", "SalesforceSource", "SalesforceStop"]
