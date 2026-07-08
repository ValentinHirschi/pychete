from __future__ import annotations

import json
from pathlib import Path

import pytest

from pychete import canonical_string, evaluate_functional_trace, matching_context
from pychete.loaders import load_python_model


FIXTURE_PATH = Path("tests/fixtures/matchete/vlf_matching_context.json")
SCALED_EFT_ORDER_DEFAULT = 200


def _scaled_order_label(scaled_order: int) -> str:
    if scaled_order % 2 == 0:
        return str(scaled_order // 2)
    return f"{scaled_order}/2"


def _fixture() -> dict[str, object]:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def _context_payload() -> dict[str, object]:
    theory, expressions = load_python_model(Path("assets/models/VLF_toy_model.py"))
    ctx = matching_context(theory, expressions["lagrangian"], eft_order=6)
    return {
        "eft_order": ctx.eft_order,
        "field_dofs": [{"name": dof.name, "class": dof.field_class.value} for dof in ctx.field_dofs],
        "mass_substitutions": [
            {"dof": name, "expression": canonical_string(expression)}
            for name, expression in ctx.mass_substitutions
        ],
        "gauge_substitutions": [
            {"field": name, "expression": canonical_string(expression)}
            for name, expression in ctx.gauge_substitutions
        ],
        "x_order_min_nondefault": [
            {"left": left.value, "right": right.value, "order": _scaled_order_label(order)}
            for (left, right), order in ctx.x_order_min
            if order < SCALED_EFT_ORDER_DEFAULT
        ],
        "x_orders_nondefault": [
            {
                "left": left.value,
                "right": right.value,
                "orders": [[_scaled_order_label(order), loop_momenta] for order, loop_momenta in orders],
            }
            for (left, right), orders in ctx.x_orders
            if not (len(orders) == 1 and orders[0][0] == SCALED_EFT_ORDER_DEFAULT)
        ],
        "power_traces": [trace.name for trace in ctx.power_traces],
        "log_traces": [trace.name for trace in ctx.log_traces],
        "x_term_samples": {
            key: [canonical_string(operator.expression) for operator in ctx.fluctuation_operators_between(*key.split("->"))]
            for key in ("phi->phi", "Psi->A", "Psi->Conj[psi]", "Conj[Psi]->psi")
        },
    }


def test_vlf_matching_context_matches_committed_matchete_fixture() -> None:
    expected = _fixture()
    actual = _context_payload()

    for key in (
        "eft_order",
        "field_dofs",
        "mass_substitutions",
        "gauge_substitutions",
        "x_order_min_nondefault",
        "x_orders_nondefault",
        "power_traces",
        "log_traces",
        "x_term_samples",
    ):
        assert actual[key] == expected[key]


def test_one_loop_vlf_trace_evaluation_still_stops_at_generic_boundary() -> None:
    theory, expressions = load_python_model(Path("assets/models/VLF_toy_model.py"))
    ctx = matching_context(theory, expressions["lagrangian"], eft_order=6)

    with pytest.raises(NotImplementedError, match="generic power-type supertrace"):
        evaluate_functional_trace(ctx, ctx.power_traces[0])


def test_src_contains_no_vlf_specific_one_loop_hooks() -> None:
    forbidden = (
        "VLF_toy_model",
        "_vlf",
        "_charged_fermion_gauge_xterms",
        "_charged_scalar_gauge_xterms",
        "_gauge_connection_fluctuation_operators",
        "required_fields",
        "required_couplings",
        "hFermion-lScalar-lScalar",
    )
    offenders: list[str] = []
    for path in Path("src/pychete").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for needle in forbidden:
            if needle in text:
                offenders.append(f"{path}:{needle}")

    assert offenders == []
