"""What the documentation pipeline, Delivery Intelligence and the assistant share (decision D2).

* settings.py: inherited settings (platform → organisation → business unit → project → period …) with origin and locks;
* register.py: the Decision and Approval Register: actions, proposals, decisions, execution after approval;
* load.py: the breaker and the bounded queue in front of local model calls;
* checks.py: checks of text written by a model against the figures of the records.

The old names (app/delivery/config.py, app/delivery/governance.py, app/assistant/load.py) are aliases of these modules.
Correlation ids are in app/correlation.py.
"""
