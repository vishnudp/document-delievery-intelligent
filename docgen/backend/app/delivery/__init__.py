"""Delivery Intelligence: a module beside the documentation pipeline (docs/delivery-intelligence/00-assessment-and-plan.md).

Boundary rules, checked by tests/test_delivery_boundary.py:
* nothing in app/pipeline imports from app/delivery; the pipeline does not know this package exists;
* every table here starts with di_ and carries tenant_id; tables about a project also carry project_id (= workspaces.id);
* agents read the Project Data Hub only, never a connector, and never write to another system;
* every consequential change is an action of app/delivery/governance.py: proposed, decided by a person when the policy says so,
  and carried out by its executor only.
"""
