"""Tests for integration_tests.py (Day 10)."""

import pytest

from integration_tests import (
    ConflictError,
    CycleError,
    ResolutionError,
    Version,
    run_scenarios,
)


class TestIntegrationScenarios:
    def test_all_scenarios_pass(self) -> None:
        """Every integration scenario should pass."""
        results = run_scenarios()
        failed = [r for r in results if not r.passed]
        assert not failed, f"Failed scenarios: {[r.name for r in failed]}"

    def test_scenario_count(self) -> None:
        """Six scenarios are defined."""
        results = run_scenarios()
        assert len(results) == 6


class TestIndividualScenarios:
    def test_simple_diamond(self) -> None:
        results = {r.name: r for r in run_scenarios()}
        assert results["simple_diamond"].passed

    def test_backtrack_on_conflict(self) -> None:
        results = {r.name: r for r in run_scenarios()}
        assert results["backtrack_on_conflict"].passed

    def test_unsatisfiable_conflict(self) -> None:
        results = {r.name: r for r in run_scenarios()}
        assert results["unsatisfiable_conflict"].passed

    def test_cycle_detection(self) -> None:
        results = {r.name: r for r in run_scenarios()}
        assert results["cycle_detection"].passed

    def test_preference_difference(self) -> None:
        results = {r.name: r for r in run_scenarios()}
        assert results["preference_difference"].passed

    def test_realistic_web_stack(self) -> None:
        results = {r.name: r for r in run_scenarios()}
        assert results["realistic_web_stack"].passed
