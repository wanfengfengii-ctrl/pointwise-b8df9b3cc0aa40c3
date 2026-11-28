"""Discovery entry point for the section sealing scenarios in tests.sections_scenario.

The contract specifies `python3 -m tests.sections_scenario` as its own entry point;
this wrapper lets the full regression runner in check_project.py cover the same cases.
"""
from tests.sections_scenario import SectionScenarios

__all__ = ['SectionScenarios']
