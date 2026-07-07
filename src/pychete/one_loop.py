from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from html import escape

from symbolica import Expression, Replacement
from symbolica.core import AtomType

from .eft import operator_dimension, series_eft
from .expr import (
    bar_field_pattern,
    derivative_indices_expr,
    field_pattern,
    field_strength_pattern,
    internal_indices_expr,
    is_head,
    is_zero,
    list_expr,
    list_items,
    lorentz_indices_expr,
    terms,
)
from .functional import apply_cd, func_ncm_expr, kinetic_operator_lagrangian, open_cd_expr, second_functional_derivative_operator
from .printing import latex_string
from .serialization import canonical_string
from .spinor import dirac_trace, ncm_expr, normalize_ncm, refine_dirac_products
from .symbols import SymbolRole, s
from .theory import FieldDefinition, FieldMassKind, Theory, field_mass_kind_from_label


class FieldDofClass(StrEnum):
    """Matchete-style heavy/light field class for one-loop trace bookkeeping."""

    H_SCALAR = "hScalar"
    L_SCALAR = "lScalar"
    H_FERMION = "hFermion"
    L_FERMION = "lFermion"
    H_VECTOR = "hVector"
    L_VECTOR = "lVector"
    H_GHOST = "hGhost"
    L_GHOST = "lGhost"
    H_ANTIGHOST = "hAntiGhost"
    L_ANTIGHOST = "lAntiGhost"


class FunctionalTraceKind(StrEnum):
    """Kind of one-loop functional trace represented in a matching context."""

    POWER = "power"
    LOG = "log"


_FIELD_CLASS_EXPR: dict[FieldDofClass, Expression] = {
    FieldDofClass.H_SCALAR: s.hScalar,
    FieldDofClass.L_SCALAR: s.lScalar,
    FieldDofClass.H_FERMION: s.hFermion,
    FieldDofClass.L_FERMION: s.lFermion,
    FieldDofClass.H_VECTOR: s.hVector,
    FieldDofClass.L_VECTOR: s.lVector,
    FieldDofClass.H_GHOST: s.hGhost,
    FieldDofClass.L_GHOST: s.lGhost,
    FieldDofClass.H_ANTIGHOST: s.hAntiGhost,
    FieldDofClass.L_ANTIGHOST: s.lAntiGhost,
}

_FIELD_CLASS_ORDER: dict[FieldDofClass, int] = {
    FieldDofClass.H_SCALAR: 0,
    FieldDofClass.L_SCALAR: 1,
    FieldDofClass.H_FERMION: 2,
    FieldDofClass.L_FERMION: 3,
    FieldDofClass.H_VECTOR: 4,
    FieldDofClass.L_VECTOR: 5,
    FieldDofClass.H_GHOST: 6,
    FieldDofClass.L_GHOST: 7,
    FieldDofClass.H_ANTIGHOST: 8,
    FieldDofClass.L_ANTIGHOST: 9,
}

_SCALED_EFT_ORDER_DEFAULT = 200


def _scaled_eft_order_expr(scaled_order: int) -> Expression:
    return Expression.num(scaled_order) / 2


@dataclass(frozen=True)
class FieldDegreeOfFreedom:
    """A fluctuation variable, with complex fields split into field/bar dofs."""

    field: FieldDefinition
    field_class: FieldDofClass
    conjugate: bool = False

    @property
    def name(self) -> str:
        """Return a stable human-readable degree-of-freedom name."""

        return f"Conj[{self.field.name}]" if self.conjugate else self.field.name

    def expr(self) -> Expression:
        """Build the Symbolica expression varied for this degree of freedom."""

        field_expr = self.field.expr()
        return s.Bar(field_expr) if self.conjugate else field_expr

    def _repr_latex_(self) -> str:
        return f"${latex_string(self.expr())}$"

    def _repr_html_(self) -> str:
        return f"<code>{escape(self.name)}: {escape(self.field_class.value)}</code>"


@dataclass(frozen=True)
class XTermMetadata:
    """EFT and derivative metadata attached to a fluctuation operator."""

    scaled_eft_order: int
    loop_momenta: int = 0
    open_derivatives: int = 0

    def order_expr(self) -> Expression:
        """Return the EFT order as a Symbolica rational expression."""

        return _scaled_eft_order_expr(self.scaled_eft_order)


@dataclass(frozen=True)
class FluctuationOperator:
    """A second functional derivative entering a one-loop supertrace."""

    left: FieldDegreeOfFreedom
    right: FieldDegreeOfFreedom
    expression: Expression
    metadata: XTermMetadata

    @property
    def class_pair(self) -> tuple[FieldDofClass, FieldDofClass]:
        """Return the Matchete field-class pair connected by this X term."""

        return (self.left.field_class, self.right.field_class)

    def xterm_expr(self) -> Expression:
        """Return this operator wrapped in the central ``XTerm`` head."""

        return s.XTerm(
            self.left.expr(),
            self.right.expr(),
            self.metadata.order_expr(),
            Expression.num(self.metadata.loop_momenta),
            Expression.num(self.metadata.open_derivatives),
            self.expression,
        )


@dataclass(frozen=True)
class FunctionalTrace:
    """A concrete functional-trace template selected for matching."""

    kind: FunctionalTraceKind
    field_classes: tuple[FieldDofClass, ...]

    @property
    def name(self) -> str:
        """Return the Matchete-style trace label, such as ``hFermion-lScalar``."""

        return "-".join(field_class.value for field_class in self.field_classes)

    def expr(self) -> Expression:
        """Return this trace template as a Symbolica placeholder."""

        head = s.PowerTypeSTr if self.kind is FunctionalTraceKind.POWER else s.LogTypeSTr
        return head(list_expr(*(_FIELD_CLASS_EXPR[field_class] for field_class in self.field_classes)))


@dataclass(frozen=True)
class FunctionalTraceEvaluation:
    """Evaluated trace contribution together with its trace template."""

    trace: FunctionalTrace
    template: Expression
    instantiated_template: Expression
    expression: Expression

    def evaluated(self) -> Expression:
        """Return this trace after currently supported loop-function handling."""

        return evaluate_loop_functions(self.expression)


@dataclass(frozen=True)
class MatchingContext:
    """Immutable one-loop matching data derived from one theory and Lagrangian."""

    theory: Theory
    lagrangian: Expression
    eft_order: int
    field_dofs: tuple[FieldDegreeOfFreedom, ...]
    masses: tuple[tuple[str, Expression], ...]
    gauge_couplings: tuple[tuple[str, Expression], ...]
    fluctuation_operators: tuple[FluctuationOperator, ...]
    x_orders: tuple[tuple[tuple[FieldDofClass, FieldDofClass], tuple[tuple[int, int], ...]], ...]
    x_order_min: tuple[tuple[tuple[FieldDofClass, FieldDofClass], int], ...]
    power_traces: tuple[FunctionalTrace, ...]
    log_traces: tuple[FunctionalTrace, ...]

    @property
    def x_terms(self) -> tuple[FluctuationOperator, ...]:
        """Return fluctuation operators as Matchete-style X-term entries."""

        return self.fluctuation_operators

    @property
    def mass_substitutions(self) -> tuple[tuple[str, Expression], ...]:
        """Return heavy-field mass substitutions equivalent to Matchete ``$Msubs``."""

        return self.masses

    @property
    def gauge_substitutions(self) -> tuple[tuple[str, Expression], ...]:
        """Return light-gauge-field coupling substitutions equivalent to ``$Gsubs``."""

        return self.gauge_couplings

    @property
    def trace_inventory(self) -> tuple[FunctionalTrace, ...]:
        """Return log and power trace templates selected for this context."""

        return self.log_traces + self.power_traces

    def dofs_by_class(self, field_class: FieldDofClass) -> tuple[FieldDegreeOfFreedom, ...]:
        """Return fluctuation degrees of freedom belonging to ``field_class``."""

        return tuple(dof for dof in self.field_dofs if dof.field_class is field_class)

    def fluctuation_operator(self, left: str, right: str) -> FluctuationOperator:
        """Look up a fluctuation operator by degree-of-freedom names."""

        for operator in self.fluctuation_operators:
            if operator.left.name == left and operator.right.name == right:
                return operator
        raise KeyError(f"No fluctuation operator {left!r}->{right!r}")

    def fluctuation_operators_between(self, left: str, right: str) -> tuple[FluctuationOperator, ...]:
        """Return all fluctuation operators between two dof names."""

        return tuple(
            operator
            for operator in self.fluctuation_operators
            if operator.left.name == left and operator.right.name == right
        )

    def x_orders_for(self, left: FieldDofClass, right: FieldDofClass) -> tuple[tuple[int, int], ...]:
        """Return ``(2 * EFT order, loop-momentum count)`` entries for a class pair."""

        for key, orders in self.x_orders:
            if key == (left, right):
                return orders
        return ((_SCALED_EFT_ORDER_DEFAULT, 0),)

    def x_order_min_for(self, left: FieldDofClass, right: FieldDofClass) -> int:
        """Return the minimum scaled EFT order for a class pair, or ``200`` if absent."""

        for key, order in self.x_order_min:
            if key == (left, right):
                return order
        return _SCALED_EFT_ORDER_DEFAULT

    def _repr_latex_(self) -> str:
        return rf"$\mathrm{{MatchingContext}}\left({self.theory.name}, d\le {self.eft_order}\right)$"

    def _repr_html_(self) -> str:
        return f"<code>MatchingContext({escape(self.theory.name)}, eft_order={self.eft_order})</code>"


def _field_dof_class(field: FieldDefinition) -> FieldDofClass:
    heavy = field_mass_kind_from_label(field.label) is FieldMassKind.HEAVY
    type_expr = field.type_expr
    if bool(type_expr == s.Scalar):
        return FieldDofClass.H_SCALAR if heavy else FieldDofClass.L_SCALAR
    if bool(type_expr == s.Fermion):
        return FieldDofClass.H_FERMION if heavy else FieldDofClass.L_FERMION
    if is_head(type_expr, s.Vector):
        return FieldDofClass.H_VECTOR if heavy else FieldDofClass.L_VECTOR
    if bool(type_expr == s.Ghost):
        return FieldDofClass.H_GHOST if heavy else FieldDofClass.L_GHOST
    if bool(type_expr == s.AntiGhost):
        return FieldDofClass.H_ANTIGHOST if heavy else FieldDofClass.L_ANTIGHOST
    return FieldDofClass.H_SCALAR if heavy else FieldDofClass.L_SCALAR


def _occurring_field_names(theory: Theory, lagrangian: Expression) -> tuple[str, ...]:
    labels: set[str] = set()
    field_pat = field_pattern()
    bar_pat = bar_field_pattern()
    strength_pat = field_strength_pattern()
    label_to_name = {canonical_string(definition.label): name for name, definition in theory.fields.items()}

    for match in lagrangian.match(field_pat, s.FieldLabelWildcard.req_tag(SymbolRole.FIELD.value)):
        name = label_to_name.get(canonical_string(match[s.FieldLabelWildcard]))
        if name is not None:
            labels.add(name)
    for match in lagrangian.match(bar_pat, s.FieldLabelWildcard.req_tag(SymbolRole.FIELD.value)):
        name = label_to_name.get(canonical_string(match[s.FieldLabelWildcard]))
        if name is not None:
            labels.add(name)
    for match in lagrangian.match(strength_pat, s.FieldStrengthLabelWildcard.req_tag(SymbolRole.FIELD.value)):
        name = label_to_name.get(canonical_string(match[s.FieldStrengthLabelWildcard]))
        if name is not None:
            labels.add(name)
    return tuple(name for name in theory.fields if name in labels)


def _field_dofs(theory: Theory, lagrangian: Expression | None = None) -> tuple[FieldDegreeOfFreedom, ...]:
    selected = tuple(theory.fields) if lagrangian is None else _occurring_field_names(theory, lagrangian)
    dofs: list[FieldDegreeOfFreedom] = []
    for name in selected:
        field = theory.fields[name]
        field_class = _field_dof_class(field)
        dofs.append(FieldDegreeOfFreedom(field=field, field_class=field_class, conjugate=False))
        if not field.is_self_conjugate and bool(field.type_expr == s.Fermion):
            dofs.append(FieldDegreeOfFreedom(field=field, field_class=field_class, conjugate=True))
        elif not field.is_self_conjugate and bool(field.type_expr == s.Scalar):
            dofs.append(FieldDegreeOfFreedom(field=field, field_class=field_class, conjugate=True))
    return tuple(sorted(dofs, key=lambda dof: (_FIELD_CLASS_ORDER[dof.field_class], dof.field.name, int(dof.conjugate))))


def _mass_substitutions(dofs: tuple[FieldDegreeOfFreedom, ...]) -> tuple[tuple[str, Expression], ...]:
    out: list[tuple[str, Expression]] = []
    for dof in dofs:
        if field_mass_kind_from_label(dof.field.label) is not FieldMassKind.HEAVY:
            continue
        mass = dof.field.mass_expr()
        if mass is not None:
            out.append((dof.name, mass))
    return tuple(out)


def _gauge_coupling_substitutions(theory: Theory) -> tuple[tuple[str, Expression], ...]:
    out: list[tuple[str, Expression]] = []
    for group in theory.groups.values():
        field_name = str(group["field"])
        coupling_name = str(group["coupling"])
        if field_name in theory.fields and coupling_name in theory.couplings:
            out.append((field_name, theory.coupling_handle(coupling_name)() ** 2))
    return tuple(out)


_HEAVY_FIELD_CLASSES = frozenset(
    {
        FieldDofClass.H_SCALAR,
        FieldDofClass.H_FERMION,
        FieldDofClass.H_VECTOR,
        FieldDofClass.H_GHOST,
        FieldDofClass.H_ANTIGHOST,
    }
)


def _present_classes(dofs: tuple[FieldDegreeOfFreedom, ...]) -> tuple[FieldDofClass, ...]:
    return tuple(
        sorted(
            {dof.field_class for dof in dofs},
            key=lambda field_class: _FIELD_CLASS_ORDER[field_class],
        )
    )


def _log_traces_for_context(dofs: tuple[FieldDegreeOfFreedom, ...]) -> tuple[FunctionalTrace, ...]:
    heavy_classes: list[FieldDofClass] = []
    for dof in dofs:
        if dof.field_class in _HEAVY_FIELD_CLASSES and dof.field_class not in heavy_classes:
            heavy_classes.append(dof.field_class)
    return tuple(FunctionalTrace(FunctionalTraceKind.LOG, (field_class,)) for field_class in heavy_classes)


def _x_order_lookup(
    x_order_min: tuple[tuple[tuple[FieldDofClass, FieldDofClass], int], ...],
) -> dict[tuple[FieldDofClass, FieldDofClass], int]:
    return {key: order for key, order in x_order_min}


def _cyclic_key(classes: tuple[FieldDofClass, ...]) -> tuple[int, ...]:
    rotations = [classes[index:] + classes[:index] for index in range(len(classes))]
    return min(tuple(_FIELD_CLASS_ORDER[field_class] for field_class in rotation) for rotation in rotations)


def _list_power_type_traces(
    dofs: tuple[FieldDegreeOfFreedom, ...],
    x_order_min: tuple[tuple[tuple[FieldDofClass, FieldDofClass], int], ...],
    *,
    eft_order: int,
) -> tuple[FunctionalTrace, ...]:
    present = _present_classes(dofs)
    heavy_seeds = tuple(field_class for field_class in present if field_class in _HEAVY_FIELD_CLASSES)
    order_lookup = _x_order_lookup(x_order_min)
    scaled_eft_order = 2 * eft_order

    def pair_min(left: FieldDofClass, right: FieldDofClass) -> int:
        return order_lookup.get((left, right), _SCALED_EFT_ORDER_DEFAULT)

    def adjacent_order(path: tuple[FieldDofClass, ...]) -> int:
        return sum(pair_min(left, right) for left, right in zip(path, path[1:]))

    possibilities: list[tuple[FieldDofClass, ...]] = []
    frontier: tuple[tuple[FieldDofClass, ...], ...] = tuple((field_class,) for field_class in heavy_seeds)
    while frontier:
        possibilities.extend(frontier)
        next_frontier: list[tuple[FieldDofClass, ...]] = []
        for path in frontier:
            for field_class in present:
                candidate = path + (field_class,)
                if len(candidate) <= eft_order and adjacent_order(candidate) < scaled_eft_order:
                    next_frontier.append(candidate)
        frontier = tuple(next_frontier)

    selected: list[tuple[FieldDofClass, ...]] = []
    for path in possibilities:
        if len(path) > eft_order:
            continue
        total_order = adjacent_order(path) + pair_min(path[-1], path[0])
        if total_order <= scaled_eft_order:
            selected.append(path)

    unique: dict[tuple[int, ...], tuple[FieldDofClass, ...]] = {}
    for path in selected:
        unique.setdefault(_cyclic_key(path), path)
    return tuple(FunctionalTrace(FunctionalTraceKind.POWER, path) for path in unique.values())


def _seq_items(expr: Expression) -> tuple[Expression, ...]:
    if expr.get_type() is AtomType.Fn and expr.get_name() == "symbolica::arg":
        return tuple(expr[i] for i in range(len(expr)))
    return (expr,)


def _scaled_eft_order_from_dimension(value: int | float) -> int:
    scaled = round(2 * float(value))
    if abs(2 * float(value) - scaled) > 1e-9:
        raise ValueError(f"EFT order {value!r} is not integer or half-integer")
    return int(scaled)


def _count_open_derivatives(expr: Expression) -> int:
    count = 0
    pattern = s.OpenCD(s.FieldStrengthLorentzWildcard)
    for match in expr.match(pattern):
        count += len(list_items(match[s.FieldStrengthLorentzWildcard]))
    return count


def _count_loop_momenta(expr: Expression) -> int:
    pattern = s.LoopMom(s.NCMGammaIndexWildcard)
    return sum(1 for _ in expr.match(pattern))


def _operator_metadata(expr: Expression, theory: Theory) -> XTermMetadata:
    return XTermMetadata(
        scaled_eft_order=_scaled_eft_order_from_dimension(operator_dimension(expr, theory, heavy_field_dimension=True)),
        loop_momenta=_count_loop_momenta(expr),
        open_derivatives=_count_open_derivatives(expr),
    )


def _expand_open_cds_to_momentum_space(expr: Expression) -> Expression:
    pattern = s.OpenCD(s.FieldStrengthLorentzWildcard)

    def replacement(match: dict[Expression, Expression]) -> Expression:
        return func_ncm_expr(
            *(
                open_cd_expr(index) - Expression.I * s.LoopMom(index)
                for index in list_items(match[s.FieldStrengthLorentzWildcard])
            )
        )

    return expr.replace(pattern, replacement).expand()


def _fluctuation_sign_for_second_field(right: FieldDegreeOfFreedom) -> int:
    if _is_fermionic_or_ghost_class(right.field_class):
        return -1
    return 1


def _is_fermionic_or_ghost_class(field_class: FieldDofClass) -> bool:
    return field_class in {
        FieldDofClass.H_FERMION,
        FieldDofClass.L_FERMION,
        FieldDofClass.H_GHOST,
        FieldDofClass.L_GHOST,
        FieldDofClass.H_ANTIGHOST,
        FieldDofClass.L_ANTIGHOST,
    }


def _fluctuation_pair_sign(left: FieldDegreeOfFreedom, right: FieldDegreeOfFreedom) -> int:
    if _is_fermionic_or_ghost_class(left.field_class) and _is_fermionic_or_ghost_class(right.field_class):
        return -1
    return 1


def _fermion_cconj_expr(field_expr: Expression) -> Expression:
    return ncm_expr(s.DiracProduct(s.GammaCC), s.Transp(s.Bar(field_expr)))


def _fermion_bar_cconj_expr(field_expr: Expression) -> Expression:
    return ncm_expr(s.Transp(field_expr), s.DiracProduct(s.GammaCC))


def _right_fluctuation_target(dof: FieldDegreeOfFreedom) -> Expression:
    field_expr = dof.field.expr()
    if dof.conjugate and bool(dof.field.type_expr == s.Fermion):
        return _fermion_cconj_expr(field_expr)
    if dof.conjugate:
        return s.Bar(field_expr)
    return field_expr


def _left_fluctuation_target(dof: FieldDegreeOfFreedom) -> Expression:
    field_expr = dof.field.expr()
    if dof.conjugate and bool(dof.field.type_expr == s.Fermion):
        return _fermion_bar_cconj_expr(field_expr)
    if dof.conjugate:
        return field_expr
    if bool(dof.field.type_expr == s.Fermion):
        return s.Bar(field_expr)
    return s.Bar(field_expr) if not dof.field.is_self_conjugate else field_expr


def _split_fluctuation_terms(
    theory: Theory,
    left: FieldDegreeOfFreedom,
    right: FieldDegreeOfFreedom,
    expression: Expression,
) -> tuple[FluctuationOperator, ...]:
    operators: list[FluctuationOperator] = []
    for term in terms(expression.expand()):
        if is_zero(term):
            continue
        operators.append(
            FluctuationOperator(
                left=left,
                right=right,
                expression=term,
                metadata=_operator_metadata(term, theory),
            )
        )
    return tuple(operators)


def _dof_by_field(dofs: tuple[FieldDegreeOfFreedom, ...]) -> dict[tuple[str, bool], FieldDegreeOfFreedom]:
    return {(dof.field.name, dof.conjugate): dof for dof in dofs}


def _charge_for_group(theory: Theory, field: FieldDefinition, group_name: str) -> Expression | None:
    group_symbol = theory.symbol(group_name, role=SymbolRole.GROUP)
    for charge in field.charge_exprs:
        if is_head(charge, group_symbol):
            return _charge_value(charge)
    return None


def _charge_value(charge: Expression) -> Expression:
    if charge.get_type() is AtomType.Fn and len(charge) == 1:
        return charge[0]
    return charge


def _charged_fermion_gauge_xterms(
    theory: Theory,
    matter: FieldDegreeOfFreedom,
    vector: FieldDegreeOfFreedom,
    charge: Expression,
) -> tuple[FluctuationOperator, ...]:
    left_mu = theory.dummy_index(0)
    right_mu = theory.dummy_index(1)
    left_gamma = s.Gamma(left_mu)
    right_gamma = s.Gamma(right_mu)
    field = matter.field.expr()
    if matter.conjugate:
        matter_to_vector = -charge * ncm_expr(
            s.DiracProduct(s.GammaCC, s.Transp(right_gamma)),
            s.Transp(s.Bar(field)),
        )
        vector_to_matter = charge * ncm_expr(
            s.Transp(field),
            s.DiracProduct(s.GammaCC, left_gamma),
        )
    else:
        matter_to_vector = -charge * ncm_expr(s.DiracProduct(right_gamma), field)
        vector_to_matter = -charge * ncm_expr(s.Bar(field), s.DiracProduct(left_gamma))
    return (
        FluctuationOperator(
            left=matter,
            right=vector,
            expression=matter_to_vector,
            metadata=_operator_metadata(matter_to_vector, theory),
        ),
        FluctuationOperator(
            left=vector,
            right=matter,
            expression=vector_to_matter,
            metadata=_operator_metadata(vector_to_matter, theory),
        ),
    )


def _charged_scalar_gauge_xterms(
    theory: Theory,
    matter: FieldDegreeOfFreedom,
    vector: FieldDegreeOfFreedom,
    charge: Expression,
) -> tuple[FluctuationOperator, ...]:
    mu = theory.dummy_index(50)
    derivative = matter.field.expr(derivatives=[mu])
    if matter.conjugate:
        matter_to_vector = Expression.I * charge * s.Bar(derivative)
        vector_to_matter = -Expression.I * charge * derivative
    else:
        matter_to_vector = -Expression.I * charge * derivative
        vector_to_matter = Expression.I * charge * s.Bar(derivative)
    return (
        FluctuationOperator(
            left=matter,
            right=vector,
            expression=matter_to_vector,
            metadata=_operator_metadata(matter_to_vector, theory),
        ),
        FluctuationOperator(
            left=vector,
            right=matter,
            expression=vector_to_matter,
            metadata=_operator_metadata(vector_to_matter, theory),
        ),
    )


def _gauge_connection_fluctuation_operators(theory: Theory, dofs: tuple[FieldDegreeOfFreedom, ...]) -> tuple[FluctuationOperator, ...]:
    by_field = _dof_by_field(dofs)
    operators: list[FluctuationOperator] = []
    for group_name, group in theory.groups.items():
        vector = by_field.get((str(group["field"]), False))
        if vector is None:
            continue
        for matter in dofs:
            if matter.field_class in {FieldDofClass.H_VECTOR, FieldDofClass.L_VECTOR}:
                continue
            charge = _charge_for_group(theory, matter.field, group_name)
            if charge is None:
                continue
            if bool(matter.field.type_expr == s.Fermion):
                operators.extend(_charged_fermion_gauge_xterms(theory, matter, vector, charge))
            elif bool(matter.field.type_expr == s.Scalar) and not matter.field.is_self_conjugate:
                operators.extend(_charged_scalar_gauge_xterms(theory, matter, vector, charge))
    return tuple(operators)


def _generic_fluctuation_operators(theory: Theory, lagrangian: Expression, dofs: tuple[FieldDegreeOfFreedom, ...]) -> tuple[FluctuationOperator, ...]:
    selected_fields = tuple(dict.fromkeys(dof.field.name for dof in dofs))
    interaction_lagrangian = lagrangian - kinetic_operator_lagrangian(theory, selected_fields)
    operators: list[FluctuationOperator] = []
    for left in dofs:
        for right in dofs:
            sign = _fluctuation_sign_for_second_field(right)
            expression = (
                -sign
                * second_functional_derivative_operator(
                    interaction_lagrangian,
                    _left_fluctuation_target(left),
                    _right_fluctuation_target(right),
                )
            ).expand()
            expression = (_fluctuation_pair_sign(left, right) * expression).expand()
            expression = _expand_open_cds_to_momentum_space(expression)
            if is_zero(expression):
                continue
            operators.extend(_split_fluctuation_terms(theory, left, right, expression))
    operators.extend(_gauge_connection_fluctuation_operators(theory, dofs))
    return tuple(operators)


def _x_order_inventories(
    dofs: tuple[FieldDegreeOfFreedom, ...],
    operators: tuple[FluctuationOperator, ...],
) -> tuple[
    tuple[tuple[tuple[FieldDofClass, FieldDofClass], tuple[tuple[int, int], ...]], ...],
    tuple[tuple[tuple[FieldDofClass, FieldDofClass], int], ...],
]:
    classes = _present_classes(dofs)
    x_orders: list[tuple[tuple[FieldDofClass, FieldDofClass], tuple[tuple[int, int], ...]]] = []
    x_order_min: list[tuple[tuple[FieldDofClass, FieldDofClass], int]] = []
    for left in classes:
        for right in classes:
            pair_terms = tuple(operator for operator in operators if operator.class_pair == (left, right))
            key = (left, right)
            if not pair_terms:
                x_orders.append((key, ((_SCALED_EFT_ORDER_DEFAULT, 0),)))
                x_order_min.append((key, _SCALED_EFT_ORDER_DEFAULT))
                continue
            orders = tuple(
                sorted(
                    {
                        (operator.metadata.scaled_eft_order, operator.metadata.loop_momenta)
                        for operator in pair_terms
                    },
                    key=lambda item: (item[0], item[1]),
                )
            )
            x_orders.append((key, orders))
            x_order_min.append((key, min(operator.metadata.scaled_eft_order for operator in pair_terms)))
    return tuple(x_orders), tuple(x_order_min)


def matching_context(theory: Theory, lagrangian: Expression, *, eft_order: int = 6) -> MatchingContext:
    """Build an immutable one-loop matching context for a Lagrangian."""

    theory._validate_registered_expression(lagrangian)
    dofs = _field_dofs(theory, lagrangian)
    fluctuation_operators = _generic_fluctuation_operators(theory, lagrangian, dofs)
    x_orders, x_order_min = _x_order_inventories(dofs, fluctuation_operators)
    log_traces = _log_traces_for_context(dofs)
    power_traces = _list_power_type_traces(dofs, x_order_min, eft_order=eft_order)
    return MatchingContext(
        theory=theory,
        lagrangian=lagrangian,
        eft_order=eft_order,
        field_dofs=dofs,
        masses=_mass_substitutions(dofs),
        gauge_couplings=_gauge_coupling_substitutions(theory),
        fluctuation_operators=fluctuation_operators,
        x_orders=x_orders,
        x_order_min=x_order_min,
        power_traces=power_traces,
        log_traces=log_traces,
    )


def bosonic_propagator_expansion(mass: Expression, *, max_order: int, momentum_index: Expression | None = None) -> Expression:
    """Return a hard-region bosonic propagator expansion template."""

    mu = momentum_index if momentum_index is not None else s.Index(s.dummy_index(0), s.Lorentz)
    delta = 2 * func_ncm_expr(s.LoopMom(mu), open_cd_expr(mu)) + func_ncm_expr(open_cd_expr(mu), open_cd_expr(mu))
    out = Expression.num(0)
    for order in range(max_order + 1):
        out = out + ((-1) ** order) * s.Prop(mass) ** (order + 1) * delta**order
    return out.expand()


def bosonic_log_expansion(mass: Expression, *, max_order: int, momentum_index: Expression | None = None) -> Expression:
    """Return a hard-region bosonic log expansion template."""

    mu = momentum_index if momentum_index is not None else s.Index(s.dummy_index(0), s.Lorentz)
    delta = 2 * func_ncm_expr(s.LoopMom(mu), open_cd_expr(mu)) + func_ncm_expr(open_cd_expr(mu), open_cd_expr(mu))
    out = Expression.num(0)
    for order in range(1, max_order + 1):
        out = out + ((-1) ** (order + 1)) * s.Prop(mass) ** order * delta**order / order
    return out.expand()


def fermionic_propagator_expansion(mass: Expression, *, max_order: int, momentum_index: Expression | None = None) -> Expression:
    """Return a hard-region Dirac propagator expansion template."""

    mu = momentum_index if momentum_index is not None else s.Index(s.dummy_index(0), s.Lorentz)
    numerator = s.DiracProduct(s.Gamma(mu)) * s.LoopMom(mu) + mass + Expression.I * func_ncm_expr(s.DiracProduct(s.Gamma(mu)), open_cd_expr(mu))
    return func_ncm_expr(numerator, bosonic_propagator_expansion(mass, max_order=max_order, momentum_index=mu))


def _mass_for_trace_class(context: MatchingContext, field_class: FieldDofClass) -> Expression:
    if field_class in {FieldDofClass.H_SCALAR, FieldDofClass.H_FERMION, FieldDofClass.H_VECTOR, FieldDofClass.H_GHOST, FieldDofClass.H_ANTIGHOST}:
        for dof in context.dofs_by_class(field_class):
            mass = dof.field.mass_expr()
            if mass is not None:
                return mass
    return Expression.num(0)


def fluctuation_operator_sum(context: MatchingContext, left: FieldDofClass, right: FieldDofClass) -> Expression:
    """Sum fluctuation operators connecting two field classes."""

    out = Expression.num(0)
    for operator in context.fluctuation_operators:
        if operator.left.field_class is left and operator.right.field_class is right:
            out = out + operator.expression
    return normalize_ncm(out.expand())


def functional_trace_template(context: MatchingContext, trace: FunctionalTrace | str) -> Expression:
    """Build a Prop/XTerm skeleton for a selected functional trace.

    The template is intentionally not integrated or simplified. It is the
    inspectable bridge between trace inventory selection and later trace
    evaluation, with one propagator and one X insertion per edge of the
    cyclic field-class trace.
    """

    selected = _trace_from_name(context, trace)
    if selected.kind is FunctionalTraceKind.LOG:
        field_class = selected.field_classes[0]
        return s.LogTypeSTr(list_expr(_FIELD_CLASS_EXPR[field_class]), s.Prop(_mass_for_trace_class(context, field_class)))

    factors: list[Expression] = []
    classes = selected.field_classes
    for index, left in enumerate(classes):
        right = classes[(index + 1) % len(classes)]
        factors.append(s.Prop(_mass_for_trace_class(context, left)))
        factors.append(s.XTerm(_FIELD_CLASS_EXPR[left], _FIELD_CLASS_EXPR[right]))
    return s.PowerTypeSTr(list_expr(*(_FIELD_CLASS_EXPR[field_class] for field_class in classes)), func_ncm_expr(*factors))


def instantiate_functional_trace_template(context: MatchingContext, trace: FunctionalTrace | str) -> Expression:
    """Substitute context fluctuation operators into a trace template."""

    template = functional_trace_template(context, trace)
    replacements: list[Replacement] = []
    for left in FieldDofClass:
        for right in FieldDofClass:
            insertion = fluctuation_operator_sum(context, left, right)
            replacements.append(Replacement(s.XTerm(_FIELD_CLASS_EXPR[left], _FIELD_CLASS_EXPR[right]), insertion))
    return normalize_ncm(template.replace_multiple(replacements).expand())


def _trace_from_name(context: MatchingContext, trace: FunctionalTrace | str) -> FunctionalTrace:
    if isinstance(trace, FunctionalTrace):
        return trace
    for candidate in context.trace_inventory:
        if candidate.name == trace:
            return candidate
    raise KeyError(f"Unknown functional trace {trace!r}")


def wilson_line_derivative(theory: Theory, field: FieldDefinition, derivatives: tuple[Expression, ...]) -> Expression:
    """Return the U(1) Wilson-line derivative in the coincidence limit."""

    if len(derivatives) == 0:
        return Expression.num(1)
    if len(derivatives) == 1:
        return Expression.num(0)
    if len(derivatives) == 2 and field.charge_exprs:
        mu, nu = derivatives
        gauge_field = next(iter(theory.groups.values()))["field"] if theory.groups else None
        if isinstance(gauge_field, str) and gauge_field in theory.fields:
            label = theory.fields[gauge_field].label
            return -Expression.I * _charge_value(field.charge_exprs[0]) * s.FieldStrength(label, lorentz_indices_expr(mu, nu), internal_indices_expr(), derivative_indices_expr()) / 2
    return s.WilsonTerm(field.label, lorentz_indices_expr(*derivatives))


def _field_from_wilson_arg(theory: Theory, arg: Expression) -> FieldDefinition | None:
    label = arg[0] if is_head(arg, s.Field) else arg
    for field in theory.fields.values():
        if bool(field.label == label):
            return field
    return None


def _apply_open_cd_to_factor(theory: Theory, factor: Expression, index: Expression) -> Expression:
    if is_head(factor, s.WilsonLine) and len(factor) >= 1:
        field = _field_from_wilson_arg(theory, factor[0])
        if field is not None:
            return wilson_line_derivative(theory, field, (index,))
    if is_head(factor, s.WilsonTerm) and len(factor) >= 2:
        field = _field_from_wilson_arg(theory, factor[0])
        if field is not None:
            return wilson_line_derivative(theory, field, (*list_items(factor[1]), index))
    return apply_cd((index,), factor)


def _apply_open_cds_to_factor(theory: Theory, factor: Expression, indices: tuple[Expression, ...]) -> Expression:
    if is_head(factor, s.WilsonLine) and len(factor) >= 1:
        field = _field_from_wilson_arg(theory, factor[0])
        if field is not None:
            return wilson_line_derivative(theory, field, indices)
    if is_head(factor, s.WilsonTerm) and len(factor) >= 2:
        field = _field_from_wilson_arg(theory, factor[0])
        if field is not None:
            return wilson_line_derivative(theory, field, (*list_items(factor[1]), *indices))
    return apply_cd(indices, factor)


def _split_open_cd_factor(factor: Expression) -> tuple[Expression, ...] | None:
    if not is_head(factor, s.OpenCD) or len(factor) != 1:
        return None
    indices = list_items(factor[0])
    if len(indices) <= 1:
        return None
    return tuple(open_cd_expr(index) for index in indices)


def _func_ncm_has_open_cd(items: tuple[Expression, ...]) -> bool:
    return any(is_head(item, s.OpenCD) for item in items)


def _act_on_func_ncm(theory: Theory, items: tuple[Expression, ...]) -> Expression:
    expanded_items: list[Expression] = []
    for item in items:
        split = _split_open_cd_factor(item)
        if split is None:
            expanded_items.append(item)
        else:
            expanded_items.extend(split)
    items = tuple(expanded_items)

    open_position: int | None = None
    for index in range(len(items) - 1, -1, -1):
        if is_head(items[index], s.OpenCD):
            open_position = index
            break
    if open_position is None:
        return func_ncm_expr(*items)
    if open_position == len(items) - 1:
        return Expression.num(0)

    block_start = open_position
    while block_start > 0 and is_head(items[block_start - 1], s.OpenCD):
        block_start -= 1
    block_indices = tuple(index for open_cd in items[block_start : open_position + 1] for index in list_items(open_cd[0]))
    suffix = items[open_position + 1 :]
    if len(block_indices) > 1 and suffix and (is_head(suffix[0], s.WilsonLine) or is_head(suffix[0], s.WilsonTerm)):
        derivative = _apply_open_cds_to_factor(theory, suffix[0], block_indices)
        if bool(derivative.expand() == Expression.num(0)):
            return Expression.num(0)
        return func_ncm_expr(*(items[:block_start] + (derivative,) + suffix[1:]))

    derivative_indices = list_items(items[open_position][0])
    if len(derivative_indices) != 1:
        return func_ncm_expr(*items)
    derivative_index = derivative_indices[0]
    prefix = items[:open_position]
    out = Expression.num(0)
    for target_position, target in enumerate(suffix):
        derivative = _apply_open_cd_to_factor(theory, target, derivative_index)
        if bool(derivative.expand() == Expression.num(0)):
            continue
        out = out + func_ncm_expr(*(prefix + suffix[:target_position] + (derivative,) + suffix[target_position + 1 :]))
    return out.expand()


def act_with_open_cds(theory: Theory, expr: Expression) -> Expression:
    """Commute and apply open covariant derivatives in ``FuncNCM`` products.

    Open derivatives act on every factor to their right by the product rule.
    Derivatives that reach an explicit ``WilsonLine`` are evaluated with
    :func:`wilson_line_derivative`; terminal open derivatives vanish.
    """

    pattern = s.FuncNCM(s.NCMInnerWildcard)

    def replacement(match: dict[Expression, Expression]) -> Expression:
        items = _seq_items(match[s.NCMInnerWildcard])
        if not _func_ncm_has_open_cd(items):
            return func_ncm_expr(*items)
        return _act_on_func_ncm(theory, items)

    out = expr
    for _ in range(20):
        new = out.replace(pattern, replacement).expand()
        if bool(new == out):
            return normalize_ncm(new)
        out = new
    return normalize_ncm(out)


def _reverse_ordered_spinor_body(body: Expression) -> Expression:
    if is_head(body, s.DiracProduct):
        return s.DiracProduct(*(body[index] for index in range(len(body) - 1, -1, -1)))
    if is_head(body, s.NCM):
        return ncm_expr(*(body[index] for index in range(len(body) - 1, -1, -1)))
    if is_head(body, s.FuncNCM):
        return func_ncm_expr(*(body[index] for index in range(len(body) - 1, -1, -1)))
    return body


def normalize_hybrid_spinor_wrappers(expr: Expression) -> Expression:
    """Normalize Matchete-compatible hybrid spinor wrappers for trace work."""

    body = s.NCMInnerWildcard

    def transpose(match: dict[Expression, Expression]) -> Expression:
        return _reverse_ordered_spinor_body(match[body])

    replacements = (
        Replacement(s.Transp(body), transpose),
        Replacement(s.GammaCC(body), body),
        Replacement(s.CConj(body), body),
    )
    out = expr
    for _ in range(10):
        new = out.replace_multiple(replacements).expand()
        if bool(new == out):
            return new
        out = new
    return out


def close_fermion_loop(expr: Expression, *, dimension: Expression | int | None = None) -> Expression:
    """Close a matrix-only fermion loop and evaluate its Dirac trace."""

    normalized = normalize_hybrid_spinor_wrappers(expr)
    return dirac_trace(refine_dirac_products(normalize_ncm(normalized)), dimension=dimension)


def power_trace_expression(context: MatchingContext, trace: FunctionalTrace | str) -> Expression:
    """Evaluate one selected power-type supertrace.

    Generic power-type trace evaluation is not implemented yet. The function
    validates the requested trace and then raises instead of returning
    model-specific matching coefficients.
    """

    _trace_from_name(context, trace)
    raise NotImplementedError("generic power-type supertrace evaluation is not implemented yet")


def log_trace_expression(context: MatchingContext, trace: FunctionalTrace | str | None = None) -> Expression:
    """Evaluate one selected log-type supertrace.

    Generic log-type trace evaluation is not implemented yet. The function
    validates the requested trace and then raises instead of returning
    model-specific matching coefficients.
    """

    if trace is not None:
        _trace_from_name(context, trace)
    raise NotImplementedError("generic log-type supertrace evaluation is not implemented yet")


def evaluate_functional_trace(context: MatchingContext, trace: FunctionalTrace | str) -> FunctionalTraceEvaluation:
    """Evaluate one selected functional trace with its template attached."""

    selected = _trace_from_name(context, trace)
    expression = (
        log_trace_expression(context, selected)
        if selected.kind is FunctionalTraceKind.LOG
        else power_trace_expression(context, selected)
    )
    return FunctionalTraceEvaluation(
        trace=selected,
        template=functional_trace_template(context, selected),
        instantiated_template=instantiate_functional_trace_template(context, selected),
        expression=expression,
    )


def covariant_loop(theory: Theory, lagrangian: Expression, *, eft_order: int = 6, trace: str | FunctionalTrace | None = None) -> Expression:
    """Return generic one-loop functional matching contributions.

    The context, fluctuation operators, and trace templates can be built, but
    generic trace evaluation is not complete. Calls that require evaluating a
    trace raise ``NotImplementedError`` rather than returning model-specific
    matching coefficients.
    """

    context = matching_context(theory, lagrangian, eft_order=eft_order)
    if trace is not None:
        evaluation = evaluate_functional_trace(context, trace)
        return series_eft(evaluation.expression, theory, eft_order=eft_order, heavy_field_dimension=False)

    raise NotImplementedError("generic one-loop functional trace evaluation is not implemented yet")


def evaluate_loop_functions(expr: Expression) -> Expression:
    """Apply currently supported loop-function handling to ``expr``.

    General Matchete-style ``LF`` evaluation is not implemented yet; this is
    currently an expansion-only placeholder.
    """

    return expr.expand()


def loop_integrate_tadpoles(expr: Expression) -> Expression:
    """Replace one-scale propagator powers by internal ``LFFull`` objects.

    This covers the scalar one-loop tadpole monomials produced by the current
    hard-region templates, ``Prop(M)`` and ``Prop(M)^n``. The placeholder shape
    follows Matchete, ``LFFull[{M}, {n, 0}]``, where the final integer is the
    power of the massless ``k^2`` denominator. Multi-scale partial fractions
    and tensor reductions are intentionally left to the later vakint bridge.
    """

    mass_wildcard = s.PowBaseWildcard
    exponent_wildcard = s.PowExponentWildcard

    def prop_power(match: dict[Expression, Expression]) -> Expression:
        return Expression.I * s.LFFull(list_expr(match[mass_wildcard]), list_expr(match[exponent_wildcard], Expression.num(0)))

    def prop_single(match: dict[Expression, Expression]) -> Expression:
        return Expression.I * s.LFFull(list_expr(match[mass_wildcard]), list_expr(Expression.num(1), Expression.num(0)))

    return expr.replace_multiple(
        (
            Replacement(s.Prop(mass_wildcard) ** exponent_wildcard, prop_power),
            Replacement(s.Prop(mass_wildcard), prop_single),
        )
    ).expand()
