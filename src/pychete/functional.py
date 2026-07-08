from __future__ import annotations

from dataclasses import dataclass

from symbolica import Expression, PatternRestriction, Replacement
from symbolica.core import AtomType

from .expr import (
    args,
    bar_field_pattern,
    cd_pattern,
    derivative_indices_expr,
    factors,
    field_derivatives,
    field_label,
    field_pattern,
    field_type,
    field_with_derivatives,
    is_bar_field,
    is_head,
    is_zero,
    list_items,
    lorentz_indices_expr,
    product_expr,
    sum_expr,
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


def background_cd_expr(index: Expression, expr: Expression) -> Expression:
    """Build a protected background covariant derivative for free operators."""

    return s.BackgroundCD(index, expr)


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


@dataclass(frozen=True)
class _HybridFermionTarget:
    kind: str
    field: Expression
    underlying: Expression


@dataclass(frozen=True)
class _IndexedVectorTarget:
    label: Expression
    type_expr: Expression
    index: Expression


def _seq_items(expr: Expression) -> tuple[Expression, ...]:
    if expr.get_type() is AtomType.Fn and expr.get_name() == "symbolica::arg":
        return tuple(expr[i] for i in range(len(expr)))
    return (expr,)


def _indexed_vector_target(target_field: Expression) -> _IndexedVectorTarget | None:
    if not is_head(target_field, s.Field):
        return None
    if not is_head(field_type(target_field), s.Vector):
        return None
    indices = list_items(target_field[2])
    if len(indices) != 1 or len(field_derivatives(target_field)) != 0:
        return None
    return _IndexedVectorTarget(label=field_label(target_field), type_expr=field_type(target_field), index=indices[0])


def _is_transp(expr: Expression) -> bool:
    return is_head(expr, s.Transp) and len(expr) == 1


def _dirac_product_items(expr: Expression) -> tuple[Expression, ...] | None:
    if not is_head(expr, s.DiracProduct):
        return None
    return tuple(expr[i] for i in range(len(expr)))


def _hybrid_fermion_target(target: Expression) -> _HybridFermionTarget | None:
    if not is_head(target, s.NCM) or len(target) != 2:
        return None
    first, second = target[0], target[1]
    first_dirac = _dirac_product_items(first)
    second_dirac = _dirac_product_items(second)

    if first_dirac == (s.GammaCC,) and _is_transp(second) and is_barred_fermion(second[0]):
        field = second[0][0]
        return _HybridFermionTarget(kind="cconj", field=field, underlying=s.Bar(field))

    if _is_transp(first) and is_fermion_field(first[0]) and second_dirac == (s.GammaCC,):
        return _HybridFermionTarget(kind="bar_cconj", field=first[0], underlying=first[0])

    return None


def _transpose_ordered_factor(expr: Expression) -> Expression:
    if is_head(expr, s.DiracProduct):
        return s.DiracProduct(*(_transpose_ordered_factor(expr[index]) for index in range(len(expr) - 1, -1, -1)))
    if is_head(expr, s.Gamma):
        return s.Transp(expr)
    if bool(expr == s.PL) or bool(expr == s.PR) or bool(expr == s.GammaCC) or bool(expr == s.Gamma5):
        return expr
    if _is_transp(expr):
        return expr[0]
    if is_fermion_field(expr) or is_barred_fermion(expr):
        return s.Transp(expr)
    if is_head(expr, s.NCM):
        return ncm_expr(*(_transpose_ordered_factor(expr[index]) for index in range(len(expr) - 1, -1, -1)))
    return expr


def _is_transposed_gamma(expr: Expression) -> bool:
    return _is_transp(expr) and is_head(expr[0], s.Gamma)


def _prepend_gamma_cc_to_first_dirac(items: tuple[Expression, ...]) -> tuple[Expression, ...]:
    out: list[Expression] = []
    inserted = False
    for item in items:
        dirac_items = _dirac_product_items(item)
        if not inserted and dirac_items is not None:
            out.append(s.DiracProduct(s.GammaCC, *dirac_items))
            inserted = True
        else:
            out.append(item)
    if not inserted:
        out.insert(0, s.DiracProduct(s.GammaCC))
    return tuple(out)


def _remove_gamma_cc_from_first_dirac(items: tuple[Expression, ...]) -> tuple[Expression, ...]:
    out: list[Expression] = []
    removed = False
    for item in items:
        dirac_items = _dirac_product_items(item)
        if not removed and dirac_items is not None and dirac_items and bool(dirac_items[0] == s.GammaCC):
            rest = dirac_items[1:]
            if rest:
                out.append(s.DiracProduct(*rest))
            removed = True
        else:
            out.append(item)
    return tuple(out)


def _canonicalize_gamma_cc_transposed_gammas(items: tuple[Expression, ...]) -> tuple[int, tuple[Expression, ...]]:
    out: list[Expression] = []
    sign = 1
    for item in items:
        dirac_items = _dirac_product_items(item)
        if dirac_items is None or not dirac_items or not bool(dirac_items[0] == s.GammaCC):
            out.append(item)
            continue
        new_dirac_items: list[Expression] = [s.GammaCC]
        for dirac_item in dirac_items[1:]:
            if _is_transposed_gamma(dirac_item):
                sign *= -1
                new_dirac_items.append(dirac_item[0])
            else:
                new_dirac_items.append(dirac_item)
        out.append(s.DiracProduct(*new_dirac_items))
    return sign, tuple(out)


def _hybrid_target_variation_items(items: tuple[Expression, ...], index: int, target: _HybridFermionTarget) -> Expression:
    if target.kind == "cconj":
        suffix = tuple(_transpose_ordered_factor(item) for item in reversed(items[index + 1 :]))
        prefix = tuple(_transpose_ordered_factor(item) for item in reversed(items[:index]))
        sign, prepared = _canonicalize_gamma_cc_transposed_gammas(_prepend_gamma_cc_to_first_dirac(suffix + prefix))
        return -sign * ncm_expr(*prepared)

    prefix = tuple(_transpose_ordered_factor(item) for item in reversed(items[:index]))
    suffix = tuple(_transpose_ordered_factor(item) for item in reversed(items[index + 1 :]))
    return ncm_expr(*(_prepend_gamma_cc_to_first_dirac(prefix + suffix)))


def _cconj_transposed_bar_variation_items(items: tuple[Expression, ...], index: int) -> Expression:
    return ncm_expr(*_remove_gamma_cc_from_first_dirac(items[:index] + items[index + 1 :]))


def _partial_hybrid_functional_derivative(lagrangian: Expression, target: _HybridFermionTarget) -> Expression:
    ncm_pat = s.NCM(s.NCMInnerWildcard)
    func_ncm_pat = s.FuncNCM(s.NCMInnerWildcard)
    transposed_underlying = s.Transp(target.underlying) if target.kind == "cconj" else None

    def contains_target(item: Expression) -> bool:
        if bool(item == target.underlying):
            return True
        if transposed_underlying is not None and bool(item == transposed_underlying):
            return True
        if is_head(item, s.NCM) or is_head(item, s.FuncNCM) or is_head(item, s.DiracProduct):
            return any(contains_target(item[index]) for index in range(len(item)))
        return False

    def restriction(match: dict[Expression, Expression]) -> int:
        return 1 if any(contains_target(item) for item in _seq_items(match.get(s.NCMInnerWildcard, Expression.num(0)))) else -1

    def ordered_variation(match: dict[Expression, Expression], *, functional: bool) -> Expression:
        items = _seq_items(match[s.NCMInnerWildcard])
        derivative = Expression.num(0)
        for index, item in enumerate(items):
            if bool(item == target.underlying):
                derivative = derivative + _hybrid_target_variation_items(items, index, target)
            elif target.kind == "cconj" and _is_transp(item) and bool(item[0] == target.underlying):
                derivative = derivative + _cconj_transposed_bar_variation_items(items, index)
        builder = func_ncm_expr if functional else ncm_expr
        return builder(*items) + s.FunctionalVariationParameter * derivative

    replacements = (
        Replacement(func_ncm_pat, lambda match: ordered_variation(match, functional=True), PatternRestriction.req_matches(restriction)),
        Replacement(ncm_pat, lambda match: ordered_variation(match, functional=False), PatternRestriction.req_matches(restriction)),
    )
    varied = normalize_ncm(lagrangian.replace_multiple(replacements))
    return _normalize_functional_expression(
        varied.series(s.FunctionalVariationParameter, 0, 1)
        .to_expression()
        .coefficient(s.FunctionalVariationParameter)
    )


def _single_cd(index: Expression, expr: Expression) -> Expression:
    varied = normalize_ncm(expr.replace_multiple(_cd_variation_replacements(index)))
    return _normalize_functional_expression(varied.series(s.CDVariationParameter, 0, 1).to_expression().coefficient(s.CDVariationParameter))


def _replace_index(expr: Expression, old: Expression, new: Expression) -> Expression:
    return expr.replace(old, new)


def _matching_indexed_vector(expr: Expression, target: _IndexedVectorTarget) -> Expression | None:
    if not is_head(expr, s.Field):
        return None
    if not bool(field_label(expr) == target.label) or not bool(field_type(expr) == target.type_expr):
        return None
    indices = list_items(expr[2])
    if len(indices) != 1 or len(field_derivatives(expr)) != 0:
        return None
    return indices[0]


def _indexed_vector_derivative_hits(expr: Expression, target: _IndexedVectorTarget) -> tuple[tuple[Expression, Expression], ...]:
    matched_index = _matching_indexed_vector(expr, target)
    if matched_index is not None:
        return ((matched_index, Expression.num(1)),)

    kind = expr.get_type()
    if kind is AtomType.Add:
        out: list[tuple[Expression, Expression]] = []
        for term in args(expr):
            out.extend(_indexed_vector_derivative_hits(term, target))
        return tuple(out)

    if kind is AtomType.Mul:
        items = factors(expr)
        out = []
        for index, item in enumerate(items):
            for matched, derivative in _indexed_vector_derivative_hits(item, target):
                replaced_derivative = _replace_index(derivative, matched, target.index)
                rest = tuple(_replace_index(factor, matched, target.index) for factor in items[:index] + items[index + 1 :])
                out.append((matched, product_expr((*rest, replaced_derivative))))
        return tuple(out)

    if is_head(expr, s.NCM) or is_head(expr, s.FuncNCM):
        items = _seq_items(expr[0]) if len(expr) == 1 and expr[0].get_type() is AtomType.Fn and expr[0].get_name() == "symbolica::arg" else tuple(expr[i] for i in range(len(expr)))
        builder = ncm_expr if is_head(expr, s.NCM) else func_ncm_expr
        out = []
        for index, item in enumerate(items):
            for matched, derivative in _indexed_vector_derivative_hits(item, target):
                replaced_items = tuple(_replace_index(part, matched, target.index) for part in items[:index])
                replaced_items += (_replace_index(derivative, matched, target.index),)
                replaced_items += tuple(_replace_index(part, matched, target.index) for part in items[index + 1 :])
                out.append((matched, builder(*replaced_items)))
        return tuple(out)

    if is_head(expr, s.Bar) and len(expr) == 1:
        return tuple((matched, s.Bar(derivative)) for matched, derivative in _indexed_vector_derivative_hits(expr[0], target))

    return ()


def _partial_indexed_vector_functional_derivative(lagrangian: Expression, target: _IndexedVectorTarget) -> Expression:
    derivative = sum_expr(contribution for _, contribution in _indexed_vector_derivative_hits(lagrangian.expand(), target))
    return _normalize_functional_expression(derivative.expand())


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


def _field_definition_for_label(theory: Theory, label: Expression) -> FieldDefinition | None:
    for definition in theory.fields.values():
        if bool(definition.label == label):
            return definition
    return None


def _group_for_vector_target(
    theory: Theory,
    target: _IndexedVectorTarget,
) -> tuple[str, Expression, FieldDefinition] | None:
    for group_name, group in theory.groups.items():
        field_name = str(group["field"])
        if field_name not in theory.fields:
            continue
        vector = theory.fields[field_name]
        if bool(vector.label == target.label):
            return group_name, theory.symbol(group_name, role=SymbolRole.GROUP), vector
    return None


def _charge_value(charge: Expression) -> Expression:
    if charge.get_type() is AtomType.Fn and len(charge) == 1:
        return charge[0]
    return charge


def _charge_for_group(field: FieldDefinition, group_symbol: Expression) -> Expression | None:
    for charge in field.charge_exprs:
        if is_head(charge, group_symbol):
            return _charge_value(charge)
    return None


def _shift_covariant_derivatives(
    *,
    derivatives: tuple[Expression, ...],
    field: Expression,
    charge: Expression,
    vector: FieldDefinition,
    conjugate: bool,
) -> Expression:
    if not derivatives:
        return s.Bar(field) if conjugate else field

    index = derivatives[0]
    inner = _shift_covariant_derivatives(
        derivatives=derivatives[1:],
        field=field,
        charge=charge,
        vector=vector,
        conjugate=conjugate,
    )
    generator = charge
    connection_sign = 1 if conjugate else -1
    return background_cd_expr(index, inner) + connection_sign * Expression.I * generator * vector.expr(index) * inner


def expand_vector_fluctuations(theory: Theory, expr: Expression, vector_target: Expression) -> Expression:
    """Expand covariant derivative slots with respect to a gauge-vector fluctuation."""

    target = _indexed_vector_target(vector_target)
    if target is None:
        return expr
    group_info = _group_for_vector_target(theory, target)
    if group_info is None:
        return expr
    _, group_symbol, vector = group_info

    field_pat = field_pattern()
    bar_pat = bar_field_pattern()

    def shifted_field(match: dict[Expression, Expression], *, conjugate: bool) -> Expression:
        matched = (bar_pat if conjugate else field_pat).replace_wildcards(match)
        derivatives = list_items(match[s.FieldDerivativesWildcard])
        if not derivatives:
            return matched
        definition = _field_definition_for_label(theory, match[s.FieldLabelWildcard])
        if definition is None:
            return matched
        charge = _charge_for_group(definition, group_symbol)
        if charge is None:
            return matched
        base = s.Field(
            match[s.FieldLabelWildcard],
            match[s.FieldTypeWildcard],
            match[s.FieldIndicesWildcard],
            derivative_indices_expr(),
        )
        return _shift_covariant_derivatives(
            derivatives=derivatives,
            field=base,
            charge=charge,
            vector=vector,
            conjugate=conjugate,
        )

    tagged_field = s.FieldLabelWildcard.req_tag(SymbolRole.FIELD.value)
    expanded = expr.replace(bar_pat, lambda match: shifted_field(match, conjugate=True), tagged_field)
    expanded = expanded.replace(field_pat, lambda match: shifted_field(match, conjugate=False), tagged_field)
    return _normalize_functional_expression(expanded.expand())


def _release_background_cds(expr: Expression) -> Expression:
    pattern = s.BackgroundCD(s.CDIndexWildcard, s.CDBodyWildcard)

    def replacement(match: dict[Expression, Expression]) -> Expression:
        index = match[s.CDIndexWildcard]
        body = match[s.CDBodyWildcard]
        if is_head(body, s.Field):
            return field_with_derivatives(body, (*field_derivatives(body), index))
        if is_bar_field(body):
            return s.Bar(field_with_derivatives(body[0], (*field_derivatives(body[0]), index)))
        return s.CD(index, body)

    return _normalize_functional_expression(expr.replace(pattern, replacement, repeat=True, bottom_up=True).expand())


def partial_functional_derivative(lagrangian: Expression, target_field: Expression) -> Expression:
    if (vector_target := _indexed_vector_target(target_field)) is not None:
        return _partial_indexed_vector_functional_derivative(lagrangian, vector_target)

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

    if _indexed_vector_target(target_field) is not None:
        return partial_functional_derivative(lagrangian, target_field)

    if (hybrid_target := _hybrid_fermion_target(target_field)) is not None:
        return _partial_hybrid_functional_derivative(lagrangian, hybrid_target)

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
    *,
    theory: Theory | None = None,
) -> Expression:
    """Take two ordered variational derivatives of ``lagrangian``.

    When ``theory`` is provided, gauge-vector targets first trigger the
    Matchete-style expansion of true covariant derivatives around protected
    background derivatives. The protected derivatives are then released before
    the ordered variations are taken.
    """

    working = lagrangian
    if theory is not None:
        expanded_vector_labels: set[str] = set()
        for target in (left_target, right_target):
            vector_target = _indexed_vector_target(target)
            if vector_target is None:
                continue
            key = canonical_string(vector_target.label)
            if key in expanded_vector_labels:
                continue
            working = expand_vector_fluctuations(theory, working, target)
            expanded_vector_labels.add(key)
    working = _release_background_cds(working)

    first = functional_derivative_operator(working, left_target)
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
            kinetic_field = background_cd_expr(mu, field_expr)
            if definition.is_self_conjugate:
                term = kinetic_field**2 / 2
                if mass is not None:
                    term = term - mass**2 * field_expr**2 / 2
            else:
                term = s.Bar(kinetic_field) * kinetic_field
                if mass is not None:
                    term = term - mass**2 * s.Bar(field_expr) * field_expr
            out = out + term
        elif bool(type_expr == s.Fermion):
            term = Expression.I * ncm_expr(s.Bar(field_expr), s.Gamma(mu), background_cd_expr(mu, field_expr))
            if mass is not None:
                term = term - mass * ncm_expr(s.Bar(field_expr), field_expr)
            out = out + term
        elif is_head(type_expr, s.Vector):
            if field_mass_kind_from_label(definition.label) is FieldMassKind.HEAVY:
                nu = theory.dummy_index(1)
                kinetic = -s.Bar(background_cd_expr(mu, definition.expr(nu))) * background_cd_expr(mu, definition.expr(nu))
                if mass is not None:
                    kinetic = kinetic + mass**2 * s.Bar(definition.expr(mu)) * definition.expr(mu)
                out = out + kinetic
            else:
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
