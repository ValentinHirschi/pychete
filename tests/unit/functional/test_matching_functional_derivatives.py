from __future__ import annotations

from pychete import FieldMassKind, FieldDofClass, Theory, matching_context, s
from pychete.functional import functional_derivative_operator, kinetic_operator_lagrangian, open_cd_expr, second_functional_derivative_operator

from tests.conftest import assert_expr_equal


def test_second_derivative_preserves_ordered_open_cd() -> None:
    theory = Theory("matching_open_cd")
    heavy = theory.define_field("H", s.Scalar, self_conjugate=True, mass=(FieldMassKind.HEAVY, "M"))
    light = theory.define_field("q", s.Scalar, self_conjugate=True, mass=0)
    mu = theory.lorentz_index("mu")

    first = functional_derivative_operator(heavy(derivatives=[mu]) * light(), heavy())
    second = second_functional_derivative_operator(heavy(derivatives=[mu]) * light(), heavy(), light())

    assert_expr_equal(first, -s.FuncNCM(open_cd_expr(mu), light()))
    assert_expr_equal(second, -open_cd_expr(mu))


def test_func_ncm_second_derivative_does_not_emit_backend_derivative_placeholder() -> None:
    theory = Theory("matching_func_ncm")
    fermion = theory.define_field("chi", s.Fermion, mass=0)
    mu = theory.lorentz_index("mu")

    expression = s.FuncNCM(s.Bar(fermion()), s.Gamma(mu), fermion())
    differentiated = second_functional_derivative_operator(expression, s.Bar(fermion()), fermion())

    assert_expr_equal(differentiated, s.Gamma(mu))


def test_kinetic_operator_leaves_light_mass_as_x_term() -> None:
    theory = Theory("matching_light_mass")
    light = theory.define_field("q", s.Scalar, self_conjugate=True, mass=(FieldMassKind.LIGHT, "mq"))

    residual = (theory.free_lag("q") - kinetic_operator_lagrangian(theory)).expand()

    assert_expr_equal(residual, -theory.coupling_handle("mq")() ** 2 * light() ** 2 / 2)


def test_charged_fermion_context_gets_generic_u1_vector_xterms() -> None:
    theory = Theory("matching_u1_cd")
    theory.define_gauge_group("U1x", s.U1, "g", "B")
    charge = theory.gauge_charge("U1x", 1).expr
    fermion = theory.define_field("chi", s.Fermion, charges=[charge], mass=(FieldMassKind.HEAVY, "M"))
    lagrangian = theory.free_lag("B", fermion)

    ctx = matching_context(theory, lagrangian, eft_order=6)
    operator = ctx.fluctuation_operator("chi", "B")

    assert operator.left.field_class is FieldDofClass.H_FERMION
    assert operator.right.field_class is FieldDofClass.L_VECTOR
    assert operator.metadata.scaled_eft_order == 5
    assert_expr_equal(
        operator.expression,
        charge
        * s.FuncNCM(
            s.DiracProduct(s.Gamma(theory.dummy_index(50))),
            fermion(),
        ),
    )
