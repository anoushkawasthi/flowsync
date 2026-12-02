"""Tells whether a statement or a code change goes against a decision."""

from .judge import SpokenConflict, StatementResult, judge_change, judge_statement

__all__ = ["SpokenConflict", "StatementResult", "judge_change", "judge_statement"]
