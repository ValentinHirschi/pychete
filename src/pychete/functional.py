from __future__ import annotations

from symbolica import Expression, Replacement
from symbolica.core import AtomType

from .expr import (
    bar_field_pattern,
    cd_pattern,
    derivative_indices_expr,
    field_pattern,
    field_with_derivatives,
    is_bar_field,
    is_head,
    is_zero,
    list_items,
    lorentz_indices_expr,
)
from .serialization import canonical_string
from .symbols import SymbolRole, s
from .spinor import is_barred_fermion, is_fermion_field, ncm_expr, ncm_target_restriction, normalize_ncm
from .theory import FieldDefinition, FieldHandle, FieldMassKind, FieldVariation, Theory, field_mass_kind_from_label


def _normalize_functional_expression(expr: Expression) -> Expression:
    return normalize_ncm(expr)


def apply_cd(indices: tuple[Expression, ...] | list[Expression], expr: Expression) -> Expression:
    out = expr
    for index in indices:
        out = _normalize_functional_expression(_single_cd(index, out))
    return out


def open_cd_expr(*indices: Expression) -> Expression:
    """Build an open covariant-derivative operator acting to the right.

    ``OpenCD`` is the functional-matching analogue of ``CD``: it records the
    derivative operator itself rather than immediately applying it to a field.
    Multiple indices are stored as an ordered Lorentz-index list.
    """

    return s.OpenCD(lorentz_indices_expr(*indices))


def func_ncm_expr(*items: Expression) -> Expression:
    """Build the ordered product used by functional fluctuation operators."""

    flattened: list[Expression] = []
    for item in items:
        if bool(item == Expression.num(1)):
            continue
        if is_head(item, s.FuncNCM):
            flattened.extend(item[i] for i in range(len(item)))
            continue
        flattened.append(item)
    if not flattened:
        return Expression.num(1)
    if len(flattened) == 1:
        return flattened[0]
    return s.FuncNCM(*flattened)


def _single_cd(index: Expression, expr: Expression) -> Expression:
    varied = normalize_ncm(expr.replace_multiple(_cd_variation_replacements(index)))
    return _normalize_functional_expression(varied.series(s.CDVariationParameter, 0, 1).to_expression().coefficient(s.CDVariationParameter))


def _cd_variation_replacements(index: Expression) -> tuple[Replacement, ...]:
    field_pat = field_pattern()
    bar_pat = bar_field_pattern()
    cd_pat = cd_pattern()

    def field_variation(match: dict[Expression, Expression]) -> Expression:
        matched = field_pat.replace_wildcards(match)
        derivative = s.Field(
            match[s.FieldLabelWildcard],
            match[s.FieldTypeWildcard],
            match[s.FieldIndicesWildcard],
            derivative_indices_expr(*list_items(match[s.FieldDerivativesWildcard]), index),
        )
        return matched + s.CDVariationParameter * derivative

    def bar_variation(match: dict[Expression, Expression]) -> Expression:
        matched = bar_pat.replace_wildcards(match)
        derivative = s.Bar(
            s.Field(
                match[s.FieldLabelWildcard],
                match[s.FieldTypeWildcard],
                match[s.FieldIndicesWildcard],
                derivative_indices_expr(*list_items(match[s.FieldDerivativesWildcard]), index),
            )
        )
        return matched + s.CDVariationParameter * derivative

    def cd_variation(match: dict[Expression, Expression]) -> Expression:
        matched = cd_pat.replace_wildcards(match)
        body_derivative = _single_cd(index, match[s.CDBodyWildcard])
        derivative = Expression.num(0) if is_zero(body_derivative) else s.CD(match[s.CDIndexWildcard], body_derivative)
        return matched + s.CDVariationParameter * derivative

    field_label_is_tagged = s.FieldLabelWildcard.req_tag(SymbolRole.FIELD.value)
    return (
        Replacement(cd_pat, cd_variation),
        Replacement(bar_pat, bar_variation, field_label_is_tagged),
        Replacement(field_pat, field_variation, field_label_is_tagged),
    )


def partial_functional_derivative(lagrangian: Expression, target_field: Expression) -> Expression:
    ncm_pat = s.NCM(s.NCMInnerWildcard)
    func_ncm_pat = s.FuncNCM(s.NCMInnerWildcard)

    def is_fermionic_target(expr: Expression) -> bool:
        return is_fermion_field(expr) or is_barred_fermion(expr)

    def ordered_items(match: dict[Expression, Expression]) -> tuple[Expression, ...]:
        matched = match[s.NCMInnerWildcard]
        if matched.get_type() is AtomType.Fn and matched.get_name() == "symbolica::arg":
            return tuple(matched[i] for i in range(len(matched)))
        return (matched,)

    def ordered_variation(match: dict[Expression, Expression], *, functional: bool) -> Expression:
        items = ordered_items(match)
        derivative = Expression.num(0)
        for index, item in enumerate(items):
            if not bool(item == target_field):
                continue
            preceding_fermions = sum(
                1
                for previous in items[:index]
                if is_fermion_field(previous) or is_barred_fermion(previous)
            )
            sign = -1 if preceding_fermions % 2 else 1
            builder = func_ncm_expr if functional else ncm_expr
            derivative = derivative + sign * builder(*(items[:index] + items[index + 1 :]))
        builder = func_ncm_expr if functional else ncm_expr
        return builder(*items) + s.FunctionalVariationParameter * derivative

    def ncm_variation(match: dict[Expression, Expression]) -> Expression:
        return ordered_variation(match, functional=False)

    def func_ncm_variation(match: dict[Expression, Expression]) -> Expression:
        return ordered_variation(match, functional=True)

    target_replacement = Replacement(target_field, target_field + s.FunctionalVariationParameter)
    bar_protector = Replacement(
        bar_field_pattern(),
        bar_field_pattern(),
        s.FieldLabelWildcard.req_tag(SymbolRole.FIELD.value),
    )
    ncm_replacement = Replacement(ncm_pat, ncm_variation, ncm_target_restriction(target_field))
    func_ncm_replacement = Replacement(func_ncm_pat, func_ncm_variation, ncm_target_restriction(target_field))
    replacements = (
        [func_ncm_replacement, ncm_replacement, target_replacement, bar_protector]
        if bool(target_field.matches(bar_field_pattern(), partial=False))
        else [func_ncm_replacement, ncm_replacement, bar_protector, target_replacement]
        if is_fermionic_target(target_field)
        else [func_ncm_replacement, ncm_replacement, bar_protector, target_replacement]
    )
    varied = normalize_ncm(lagrangian.replace_multiple(replacements))
    return _normalize_functional_expression(
        varied.series(s.FunctionalVariationParameter, 0, 1)
        .to_expression()
        .coefficient(s.FunctionalVariationParameter)
    )


def _field_derivative_sets(lagrangian: Expression, label: Expression, *, barred: bool) -> set[tuple[Expression, ...]]:
    pattern = bar_field_pattern(label) if barred else field_pattern(label)
    return {list_items(match[s.FieldDerivativesWildcard]) for match in lagrangian.match(pattern)}


def _target_field_and_barred(target_field: Expression) -> tuple[Expression, bool]:
    if is_bar_field(target_field):
        return target_field[0], True
    if is_head(target_field, s.Field):
        return target_field, False
    raise ValueError(f"Expected field or barred field target, got {canonical_string(target_field)}")


def functional_derivative_operator(lagrangian: Expression, target_field: Expression) -> Expression:
    """Return a variational derivative while preserving open derivatives.

    This is the ordered-operator companion to :func:`partial_functional_derivative`.
    When a variation hits a derivative of the target field, integration by
    parts is represented by an ``OpenCD`` inside ``FuncNCM`` instead of being
    applied immediately to the remaining expression.
    """

    base, barred = _target_field_and_barred(target_field)
    derivative_sets = _field_derivative_sets(lagrangian, base[0], barred=barred)
    derivative_sets.add(())

    residual = Expression.num(0)
    for derivatives in sorted(derivative_sets, key=lambda d: (len(d), tuple(canonical_string(x) for x in d))):
        target = field_with_derivatives(base, derivatives)
        if barred:
            target = s.Bar(target)
        partial = partial_functional_derivative(lagrangian, target)
        if is_zero(partial):
            continue
        if len(derivatives) == 0:
            residual = residual + partial
            continue
        residual = residual + ((-1) ** len(derivatives)) * func_ncm_expr(open_cd_expr(*tuple(reversed(derivatives))), partial)
    return _normalize_functional_expression(residual)


def second_functional_derivative_operator(
    lagrangian: Expression,
    left_target: Expression,
    right_target: Expression,
) -> Expression:
    """Take two ordered variational derivatives of ``lagrangian``."""

    first = functional_derivative_operator(lagrangian, left_target)
    return functional_derivative_operator(first, right_target)


def kinetic_operator_lagrangian(
    theory: Theory,
    field_names: tuple[str, ...] | None = None,
) -> Expression:
    """Return the inverse-propagator part subtracted for matching.

    This mirrors Matchete's ``KinOpLagrangian`` convention for matching mode:
    heavy fields contribute kinetic and heavy-mass terms, while light fields
    contribute only their kinetic terms so light masses remain interaction
    X-terms. Gauge vectors use pychete's registered gauge kinetic
    normalization.
    """

    selected = tuple(theory.fields) if field_names is None else field_names
    out = Expression.num(0)
    for name in selected:
        definition = theory.fields[name]
        handle = theory.field_handle(name)
        type_expr = definition.type_expr
        mu = theory.dummy_index(0)
        field_expr = handle()
        mass = definition.mass_expr() if field_mass_kind_from_label(definition.label) is FieldMassKind.HEAVY else None

        if bool(type_expr == s.Scalar):
            if definition.is_self_conjugate:
                term = handle(derivatives=[mu]) ** 2 / 2
                if mass is not None:
                    term = term - mass**2 * field_expr**2 / 2
            else:
                term = s.Bar(handle(derivatives=[mu])) * handle(derivatives=[mu])
                if mass is not None:
                    term = term - mass**2 * s.Bar(field_expr) * field_expr
            out = out + term
        elif bool(type_expr == s.Fermion):
            term = Expression.I * ncm_expr(s.Bar(field_expr), s.Gamma(mu), handle(derivatives=[mu]))
            if mass is not None:
                term = term - mass * ncm_expr(s.Bar(field_expr), field_expr)
            out = out + term
        elif is_head(type_expr, s.Vector):
            out = out + theory.free_lag(name)
        else:
            out = out + theory.free_lag(name)
    return _normalize_functional_expression(out.expand())


def strip_free_lagrangian(theory: Theory, lagrangian: Expression, field_names: tuple[str, ...] | None = None) -> Expression:
    """Subtract pychete's registered free Lagrangian terms from ``lagrangian``."""

    selected = tuple(theory.fields) if field_names is None else field_names
    return _normalize_functional_expression(lagrangian - theory.free_lag(*selected))


def derive_eom(
    theory: Theory,
    lagrangian: Expression,
    field: FieldHandle | FieldDefinition | str,
    *,
    eft_order: int = 6,
    variation: FieldVariation | str = FieldVariation.AUTO,
) -> Expression:
    theory._validate_registered_expression(lagrangian)
    if isinstance(field, str):
        definition = theory.fields[field]
    elif isinstance(field, FieldHandle):
        definition = field.definition
    else:
        definition = field

    variation_mode = FieldVariation.from_user(variation)
    if variation_mode is FieldVariation.AUTO:
        variation_mode = FieldVariation.FIELD if definition.is_self_conjugate else FieldVariation.BAR

    if variation_mode is FieldVariation.BAR:
        derivative_sets = _field_derivative_sets(lagrangian, definition.label, barred=True)
    else:
        derivative_sets = _field_derivative_sets(lagrangian, definition.label, barred=False)
    derivative_sets.add(())

    residual = Expression.num(0)
    base = definition.expr()
    for derivatives in sorted(derivative_sets, key=lambda d: (len(d), tuple(canonical_string(x) for x in d))):
        target = field_with_derivatives(base, derivatives)
        if variation_mode is FieldVariation.BAR:
            target = s.Bar(target)
        partial = partial_functional_derivative(lagrangian, target)
        if len(derivatives) == 0:
            residual = residual + partial
        else:
            contribution = apply_cd(tuple(reversed(derivatives)), partial)
            residual = residual + ((-1) ** len(derivatives)) * contribution

    return _normalize_functional_expression(residual)


def eom_expression(theory: Theory, lagrangian: Expression, field: FieldHandle | FieldDefinition | str, *, eft_order: int = 6) -> Expression:
    definition = theory.fields[field] if isinstance(field, str) else field.definition if isinstance(field, FieldHandle) else field
    return s.EOM(definition.expr(), derive_eom(theory, lagrangian, definition, eft_order=eft_order))
