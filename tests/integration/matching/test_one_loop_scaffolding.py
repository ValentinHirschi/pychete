from __future__ import annotations

import pytest
from symbolica import Expression

from pychete import (
    FieldDofClass,
    FieldMassKind,
    FunctionalTrace,
    FunctionalTraceKind,
    Theory,
    act_with_open_cds,
    bosonic_log_expansion,
    bosonic_propagator_expansion,
    canonical_string,
    close_fermion_loop,
    covariant_loop,
    evaluate_functional_trace,
    evaluate_loop_functions,
    fermionic_propagator_expansion,
    fluctuation_operator_sum,
    functional_trace_template,
    instantiate_functional_trace_template,
    loop_integrate_tadpoles,
    matching_context,
    normalize_hybrid_spinor_wrappers,
    s,
)
from pychete.expr import derivative_indices_expr, internal_indices_expr, list_expr, lorentz_indices_expr
from pychete.functional import open_cd_expr

from tests.conftest import assert_expr_equal


def _scalar_context():
    theory = Theory("generic_loop_scaffold")
    heavy = theory.define_field("H", s.Scalar, self_conjugate=True, mass=(FieldMassKind.HEAVY, "MH"))
    light = theory.define_field("q", s.Scalar, self_conjugate=True, mass=(FieldMassKind.LIGHT, "mq"))
    coupling = theory.define_coupling("g")
    lagrangian = theory.free_lag("H", "q") - coupling() * heavy() * light() ** 2
    return theory, lagrangian, heavy, light, coupling


def test_matching_context_extracts_general_dofs_masses_and_xterms() -> None:
    theory, lagrangian, _heavy, light, coupling = _scalar_context()
    ctx = matching_context(theory, lagrangian, eft_order=6)

    assert [dof.name for dof in ctx.dofs_by_class(FieldDofClass.H_SCALAR)] == ["H"]
    assert [dof.name for dof in ctx.dofs_by_class(FieldDofClass.L_SCALAR)] == ["q"]
    assert ctx.masses == (("H", theory.coupling_handle("MH")()),)
    assert [trace.name for trace in ctx.log_traces] == ["hScalar"]
    assert [trace.name for trace in ctx.power_traces] == [
        "hScalar-lScalar",
        "hScalar-lScalar-lScalar",
        "hScalar-lScalar-hScalar-lScalar",
        "hScalar-lScalar-lScalar-lScalar",
        "hScalar-lScalar-hScalar-lScalar-lScalar",
        "hScalar-lScalar-hScalar-lScalar-hScalar-lScalar",
    ]
    assert ctx.x_order_min_for(FieldDofClass.H_SCALAR, FieldDofClass.L_SCALAR) == 2
    assert ctx.x_order_min_for(FieldDofClass.L_SCALAR, FieldDofClass.L_SCALAR) == 4

    assert_expr_equal(ctx.fluctuation_operator("H", "q").expression, 2 * coupling() * light())
    assert_expr_equal(ctx.fluctuation_operator("q", "H").expression, 2 * coupling() * light())
    q_q_terms = [operator.expression for operator in ctx.fluctuation_operators_between("q", "q")]
    assert any(bool(term == 2 * coupling() * theory.field_handle("H")()) for term in q_q_terms)
    assert any(bool(term == theory.coupling_handle("mq")() ** 2) for term in q_q_terms)


def test_generic_trace_templates_are_inspectable_without_evaluating_them() -> None:
    theory, lagrangian, _heavy, light, coupling = _scalar_context()
    ctx = matching_context(theory, lagrangian, eft_order=6)
    mass = theory.coupling_handle("MH")()

    log_template = functional_trace_template(ctx, "hScalar")
    power_trace = FunctionalTrace(FunctionalTraceKind.POWER, (FieldDofClass.H_SCALAR, FieldDofClass.L_SCALAR))
    power_template = functional_trace_template(ctx, power_trace)
    instantiated = instantiate_functional_trace_template(ctx, power_trace)

    assert_expr_equal(log_template, s.LogTypeSTr(list_expr(s.hScalar), s.Prop(mass)))
    assert_expr_equal(
        power_template,
        s.PowerTypeSTr(
            list_expr(s.hScalar, s.lScalar),
            s.FuncNCM(
                s.Prop(mass),
                s.XTerm(s.hScalar, s.lScalar),
                s.Prop(Expression.num(0)),
                s.XTerm(s.lScalar, s.hScalar),
            ),
        ),
    )
    assert_expr_equal(
        instantiated,
        s.PowerTypeSTr(
            list_expr(s.hScalar, s.lScalar),
            s.FuncNCM(
                s.Prop(mass),
                2 * coupling() * light(),
                s.Prop(Expression.num(0)),
                2 * coupling() * light(),
            ),
        ),
    )


def test_one_loop_trace_evaluation_raises_until_generic_engine_exists() -> None:
    theory, lagrangian, _heavy, _light, _coupling = _scalar_context()
    ctx = matching_context(theory, lagrangian, eft_order=6)
    power_trace = FunctionalTrace(FunctionalTraceKind.POWER, (FieldDofClass.H_SCALAR, FieldDofClass.L_SCALAR))

    with pytest.raises(NotImplementedError, match="generic log-type supertrace"):
        evaluate_functional_trace(ctx, "hScalar")
    with pytest.raises(NotImplementedError, match="generic power-type supertrace"):
        evaluate_functional_trace(ctx, power_trace)
    with pytest.raises(NotImplementedError, match="generic one-loop functional trace"):
        covariant_loop(theory, lagrangian, eft_order=6)
    with pytest.raises(NotImplementedError, match="generic one-loop functional trace"):
        theory.match(lagrangian, eft_order=6, loop_order=(1,))


def test_hard_region_expansion_templates_match_low_order_formulas() -> None:
    theory, _lagrangian, _heavy, _light, _coupling = _scalar_context()
    mass = theory.coupling_handle("MH")()
    mu = theory.lorentz_index("mu")
    delta = 2 * s.FuncNCM(s.LoopMom(mu), open_cd_expr(mu)) + s.FuncNCM(open_cd_expr(mu), open_cd_expr(mu))

    assert_expr_equal(
        bosonic_propagator_expansion(mass, max_order=1, momentum_index=mu),
        s.Prop(mass) - s.Prop(mass) ** 2 * delta,
    )
    assert_expr_equal(
        bosonic_log_expansion(mass, max_order=2, momentum_index=mu),
        s.Prop(mass) * delta - s.Prop(mass) ** 2 * delta**2 / 2,
    )
    assert_expr_equal(
        fermionic_propagator_expansion(mass, max_order=0, momentum_index=mu),
        s.FuncNCM(
            s.DiracProduct(s.Gamma(mu)) * s.LoopMom(mu)
            + mass
            + Expression.I * s.FuncNCM(s.DiracProduct(s.Gamma(mu)), open_cd_expr(mu)),
            s.Prop(mass),
        ),
    )


def test_loop_integrate_tadpoles_produces_internal_lffull() -> None:
    theory, _lagrangian, _heavy, _light, _coupling = _scalar_context()
    mass = theory.coupling_handle("MH")()

    integrated = loop_integrate_tadpoles(3 * s.Prop(mass) ** 2)

    assert_expr_equal(integrated, 3 * Expression.I * s.LFFull(list_expr(mass), list_expr(Expression.num(2), Expression.num(0))))


def test_evaluate_loop_functions_is_currently_identity_expansion() -> None:
    theory, _lagrangian, _heavy, _light, _coupling = _scalar_context()
    mass = theory.coupling_handle("MH")()
    expr = s.LF(list_expr(mass), list_expr(Expression.num(1), Expression.num(0))) + Expression.num(1)

    assert_expr_equal(evaluate_loop_functions(expr), expr)


def test_open_cds_act_on_fields_and_terminal_open_cds_vanish() -> None:
    theory, _lagrangian, _heavy, light, _coupling = _scalar_context()
    mu = theory.lorentz_index("mu")

    acted = act_with_open_cds(theory, s.FuncNCM(light(), open_cd_expr(mu), light()))
    terminal = act_with_open_cds(theory, s.FuncNCM(light(), open_cd_expr(mu)))

    assert canonical_string(acted) == canonical_string(s.FuncNCM(light(), light(derivatives=[mu])))
    assert_expr_equal(terminal, Expression.num(0))


def test_open_cds_evaluate_u1_wilson_line_second_derivative() -> None:
    theory = Theory("generic_u1_wilson")
    theory.define_gauge_group("U1x", s.U1, "gX", "B")
    charge = theory.gauge_charge("U1x", 1)
    matter = theory.define_field("chi", s.Fermion, charges=[charge.expr], mass=0)
    vector = theory.fields["B"]
    mu = theory.lorentz_index("mu")
    nu = theory.lorentz_index("nu")

    acted = act_with_open_cds(theory, s.FuncNCM(open_cd_expr(mu), open_cd_expr(nu), s.WilsonLine(matter.label)))
    expected = -Expression.I * matter.definition.charge_exprs[0] * s.FieldStrength(
        vector.label,
        lorentz_indices_expr(mu, nu),
        internal_indices_expr(),
        derivative_indices_expr(),
    ) / 2

    assert_expr_equal(acted, expected)


def test_close_fermion_loop_accepts_hybrid_spinor_wrappers() -> None:
    theory, _lagrangian, _heavy, _light, _coupling = _scalar_context()
    mu = theory.lorentz_index("mu")
    nu = theory.lorentz_index("nu")

    traced = close_fermion_loop(s.GammaCC(s.DiracProduct(s.Gamma(mu), s.Gamma(nu))))
    transposed = normalize_hybrid_spinor_wrappers(s.Transp(s.DiracProduct(s.Gamma(mu), s.Gamma(nu))))

    assert canonical_string(transposed) == canonical_string(s.DiracProduct(s.Gamma(nu), s.Gamma(mu)))
    assert_expr_equal(traced, 4 * s.Metric(mu, nu))
