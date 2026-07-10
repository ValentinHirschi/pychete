from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from symbolica import Expression, S
from symbolica.core import AtomType

from pychete import canonical_string, matching_context, relabel_dummy_indices, s
from pychete.expr import args, derivative_indices_expr, internal_indices_expr, is_head, lorentz_indices_expr, sum_expr
from pychete.functional import func_ncm_expr, open_cd_expr
from pychete.loaders import load_python_model
from pychete.spinor import bar_expr, ncm_expr, normalize_ncm, transpose_expr


FIXTURE_PATH = Path("tests/fixtures/matchete/vlf_xsubs_raw.json")


def _fixture() -> dict[str, Any]:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def _clean_name(name: str) -> str:
    return (
        name.split("`")[-1]
        .replace("ϕ", "phi")
        .replace("Φ", "Phi")
        .replace("Ψ", "Psi")
        .replace("ψ", "psi")
    )


def _clean_label(text: str) -> str:
    text = re.sub(r"\b(?:Matchete|Global)`(?:[A-Za-z]+`)*", "", text)
    text = text.replace("ϕ", "phi").replace("Φ", "Phi").replace("Ψ", "Psi").replace("ψ", "psi")
    text = text.strip()
    conj = re.fullmatch(r"Conj\[(.+)\]", text)
    if conj:
        return f"Conj[{_clean_label(conj.group(1))}]"
    return _clean_name(text)


def _mathematica_lists_to_calls(text: str) -> str:
    while True:
        new = re.sub(r"\{([^{}]*)\}", r"List[\1]", text)
        if new == text:
            return new
        text = new


def _normalize_raw_expression_text(text: str) -> str:
    text = re.sub(r"\b(?:Matchete|Global)`(?:[A-Za-z]+`)*", "", text)
    text = text.replace("ϕ", "phi").replace("Φ", "Phi").replace("Ψ", "Psi").replace("ψ", "psi")
    text = re.sub(r"([A-Za-z]+)\$[0-9]+_", r"\1Pattern", text)
    text = re.sub(r"([A-Za-z]+)\$[0-9]+", r"\1Pattern", text)
    return _mathematica_lists_to_calls(text)


def _plain_name(expr: Expression) -> str:
    return expr.get_name().split("::")[-1]


def _list_items(expr: Expression) -> tuple[Expression, ...]:
    if expr.get_type() is AtomType.Fn and _plain_name(expr) == "List":
        return tuple(expr[i] for i in range(len(expr)))
    raise ValueError(f"Expected parsed Matchete List, got {expr.format_plain()}")


def _convert_index_label(theory, expr: Expression) -> Expression:
    name = _plain_name(expr)
    if name == "iPattern":
        return theory.dummy_index(0)
    if name == "jPattern":
        return theory.dummy_index(1)
    return theory.index(name)


def _convert_matchete_expr(expr: Expression, theory) -> Expression:
    kind = expr.get_type()
    if kind is AtomType.Num:
        return expr
    if kind is AtomType.Var:
        name = _plain_name(expr)
        if name == "Fermion":
            return s.Fermion
        if name == "Scalar":
            return s.Scalar
        if name == "Lorentz":
            return s.Lorentz
        if name == "GammaCC":
            return s.GammaCC
        if name == "Gamma5":
            return s.Gamma5
        if name in theory.fields:
            return theory.field_handle(name)()
        if name in theory.couplings:
            return theory.coupling_handle(name)()
        return theory.symbol(name)
    if kind is AtomType.Add:
        return sum_expr(_convert_matchete_expr(child, theory) for child in args(expr))
    if kind is AtomType.Mul:
        out = Expression.num(1)
        for child in args(expr):
            out = out * _convert_matchete_expr(child, theory)
        return out
    if kind is AtomType.Pow:
        return _convert_matchete_expr(expr[0], theory) ** _convert_matchete_expr(expr[1], theory)
    if kind is AtomType.Fn:
        name = _plain_name(expr)
        if name == "List":
            return s.List(*(_convert_matchete_expr(child, theory) for child in args(expr)))
        if name == "Coupling":
            coupling_name = _clean_name(_plain_name(expr[0]))
            indices = tuple(_convert_matchete_expr(child, theory) for child in _list_items(expr[1]))
            return theory.coupling_handle(coupling_name)(*indices)
        if name == "Field":
            field_name = _clean_name(_plain_name(expr[0]))
            derivatives = tuple(_convert_matchete_expr(child, theory) for child in _list_items(expr[3]))
            indices = tuple(_convert_matchete_expr(child, theory) for child in _list_items(expr[2]))
            return theory.field_handle(field_name)(*indices, derivatives=derivatives)
        if name == "Index":
            return _convert_index_label(theory, expr[0])
        if name == "Bar":
            return bar_expr(_convert_matchete_expr(expr[0], theory))
        if name == "Transp":
            return transpose_expr(_convert_matchete_expr(expr[0], theory))
        if name == "NCM":
            return ncm_expr(*(_convert_matchete_expr(child, theory) for child in args(expr)))
        if name == "FuncNCM":
            return func_ncm_expr(*(_convert_matchete_expr(child, theory) for child in args(expr)))
        if name == "DiracProduct":
            return s.DiracProduct(*(_convert_matchete_expr(child, theory) for child in args(expr)))
        if name == "GammaM":
            return s.Gamma(*(_convert_matchete_expr(child, theory) for child in args(expr)))
        if name == "Proj":
            value = int(expr[0])
            if value == 1:
                return s.PR
            if value == -1:
                return s.PL
            raise ValueError(f"Unsupported Matchete projector Proj[{value}]")
        if name == "LoopMom":
            return s.LoopMom(_convert_matchete_expr(expr[0], theory))
        if name == "OpenCD":
            return open_cd_expr(*(_convert_matchete_expr(child, theory) for child in _list_items(expr[0])))
        if name == "CD":
            return s.CD(_convert_matchete_expr(expr[0], theory), _convert_matchete_expr(expr[1], theory))
        if name == "FieldStrength":
            field_name = _clean_name(_plain_name(expr[0]))
            return s.FieldStrength(
                theory.fields[field_name].label,
                lorentz_indices_expr(*(_convert_matchete_expr(child, theory) for child in _list_items(expr[1]))),
                internal_indices_expr(*(_convert_matchete_expr(child, theory) for child in _list_items(expr[2]))),
                derivative_indices_expr(*(_convert_matchete_expr(child, theory) for child in _list_items(expr[3]))),
            )
    raise NotImplementedError(f"Unsupported parsed Matchete expression: {expr.format_plain()}")


def _translate_rhs(raw_rhs: str, theory) -> Expression:
    parsed = Expression.parse(_normalize_raw_expression_text(raw_rhs))
    return _normalize_for_comparison(_convert_matchete_expr(parsed, theory))


def _normalize_for_comparison(expr: Expression) -> Expression:
    func_ncm_pat = s.FuncNCM(s.NCMInnerWildcard)

    def collapse_func_ncm(match: dict[Expression, Expression]) -> Expression:
        matched = match[s.NCMInnerWildcard]
        items = tuple(matched[i] for i in range(len(matched))) if matched.get_type() is AtomType.Fn and matched.get_name() == "symbolica::arg" else (matched,)
        if any(is_head(item, s.OpenCD) for item in items):
            return func_ncm_expr(*items)
        return ncm_expr(*items)

    collapsed = expr.replace(func_ncm_pat, collapse_func_ncm)
    return relabel_dummy_indices(normalize_ncm(collapsed.expand()).expand())


def _matchete_payload() -> dict[tuple[str, str, int, int, int], Expression]:
    theory, _expressions = load_python_model(Path("assets/models/VLF_toy_model.py"))
    grouped: dict[tuple[str, str, int, int, int], list[Expression]] = defaultdict(list)
    for entry in _fixture()["xsubs"]:
        key = (
            _clean_label(str(entry["left"])),
            _clean_label(str(entry["right"])),
            int(entry["scaled_eft_order"]),
            int(entry["loop_momenta"]),
            int(entry["open_cds"]),
        )
        grouped[key].append(_translate_rhs(str(entry["rhs"]), theory))
    return {key: _normalize_for_comparison(sum_expr(expressions)) for key, expressions in grouped.items()}


def _pychete_payload() -> dict[tuple[str, str, int, int, int], Expression]:
    theory, expressions = load_python_model(Path("assets/models/VLF_toy_model.py"))
    ctx = matching_context(theory, expressions["lagrangian"], eft_order=6)
    grouped: dict[tuple[str, str, int, int, int], list[Expression]] = defaultdict(list)
    for operator in ctx.fluctuation_operators:
        key = (
            operator.left.name,
            operator.right.name,
            operator.metadata.scaled_eft_order,
            operator.metadata.loop_momenta,
            operator.metadata.open_derivatives,
        )
        grouped[key].append(_normalize_for_comparison(operator.expression))
    return {key: _normalize_for_comparison(sum_expr(expressions)) for key, expressions in grouped.items()}


def test_raw_vlf_xsubs_fixture_schema_is_complete() -> None:
    fixture = _fixture()

    assert fixture["model"] == "VLF_toy_model"
    assert fixture["eft_order"] == 6
    assert fixture["xsubs_count"] == 21
    assert len(fixture["xsubs"]) == fixture["xsubs_count"]
    assert all(entry["rhs"] for entry in fixture["xsubs"])


def test_vlf_fluctuation_operator_inventory_matches_matchete_xsubs() -> None:
    expected = _matchete_payload()
    actual = _pychete_payload()

    assert set(actual) == set(expected)
    for key in sorted(expected):
        assert canonical_string(actual[key]) == canonical_string(expected[key])
