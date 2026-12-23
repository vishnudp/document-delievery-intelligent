"""Requirement Intelligence: the product end of the agile cycle, before Delivery Intelligence.

A requirements run (PipelineRun.kind "requirements") takes features through the documentation pipeline without code: Jira, Confluence,
files and meetings become an approved requirement inventory (Gate B) and the requirement documents BRD, PRD and FRS. Approved
requirements become the Delivery backlog only through the Decision register (action requirements.to_backlog): app/requirements/backlog.py.
Meeting notes are a source of requirements: app/requirements/meetings.py.
"""
