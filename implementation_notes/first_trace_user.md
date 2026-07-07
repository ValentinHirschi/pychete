# First Trace User Prompt Trail

## Initial Request

We will now proceed with the next major step for pytchete: we want to be calculate the one-loop matching contributions for the VLF toy model.

For this part of the implementation store my prompts in `./implementation_notes/first_trace_user.md` and keep all your progress up to data at all times in `./implementation_notes/first_trace_implementation.md`.

The general outline of what we need is to be able to determine functional fluctuation operators from the UV Lagrangian, construct the relevant logarithmic and power-type functional traces, expand out propagators in the hard-region, and act with covariant derivatives through the resulting functional expression. This also requires being able to evaluate derivatives acting on Wilson lines.

As a starting point, do a **Very deep dive** into the Matchete source material. The majority of this machinery is found in Package/Matching.m, Package/SuperTrace.m, but also look for dependencies to other package files. Some of the machinery, e.g., that for determining loop momenta counting in the fluctuation operators and supertraces are not really needed for matching the toy model, but keep in mind that we will aim for parity of capability in the medium term. In this deep dive, you will pay particular attention to architecture questions, and you will ask the user clarifying questions to guide the implementation. Generally speaking, we will wish to avoid the global variables used in the original Matchete and prefer passing the information around with bespoke (class) objects.

## Clarification Prompt

Please elaborate on the meaning of "Introduce an explicit immutable matching context that replaces Matchete globals: field degrees of freedom, heavy/light type classes, inferred masses, gauge couplings, fluctuation operators, X-term EFT/order metadata, and trace inventory."

## Goal Statement Prompt

OK before you implement the plan, give me a "goal statement" that details all milestones and which I can assign you as goal after you started the implementation of the plan.

## Implementation Request

PLEASE IMPLEMENT THIS PLAN:

# VLF One-Loop Functional Matching

## Summary

Implement full off-shell one-loop matching for the VLF toy model through EFT dimension 6, with machinery parameterized by `eft_order` for higher orders. The result should include log-type and power-type traces, explicit pole terms, and finite `LF` loop-function placeholders, without on-shell reduction or Greens-style output simplification.

At implementation start, create and maintain:
- `implementation_notes/first_trace_user.md`
- `implementation_notes/first_trace_implementation.md`

## Key Changes

- Add central loop/matching symbols in `SymbolStore`: ordered functional product, open covariant derivatives, propagators, loop momenta, `LFFull`, finite `LF`, epsilon, hbar, Wilson-line terms, X/M/gauge insertion heads, plus hybrid spinor helpers `Transp`, `GammaCC`, and `CConj`.
- Introduce an explicit immutable matching context that replaces Matchete globals: field degrees of freedom, heavy/light type classes, inferred masses, gauge couplings, fluctuation operators, X-term EFT/order metadata, and trace inventory.
- Extend functional derivatives to support second variational derivatives with ordered open differential operators:
  - subtract kinetic/free propagator terms before X-term extraction;
  - preserve open `CD`s in `FuncNCM`;
  - decompose X-terms by EFT order, loop-momentum power, and remaining open-CD count.
- Implement generic supertrace construction:
  - Matchete-style field-type trace enumeration with cyclic de-duplication;
  - bosonic/fermionic hard-region propagator expansions;
  - log-type traces for charged heavy fields;
  - power-type traces for the VLF trace list.
- Implement trace evaluation:
  - substitute X/M/gauge/Wilson insertions;
  - commute open CDs rightward and act on Wilson lines;
  - close fermion loops using the hybrid spinor basis;
  - carry out Dirac traces/refinement through idenso where applicable, with existing Symbolica fallbacks only where needed.
- Implement loop integration:
  - internal `LFFull` represents the full tadpole integral;
  - user-facing `LF` represents only the finite part;
  - provide `evaluate_loop_functions(...)` to expand finite `LF`s to poles/logs when comparing with Matchete-style evaluated output.
- Public API:
  - keep `Theory.match(..., loop_order=0)` unchanged;
  - add `loop_order=1` for tree plus one-loop off-shell matching;
  - add `loop_order=(1,)` or an equivalent function for one-loop-only output;
  - add a low-level `covariant_loop(...)`/trace API for individual VLF supertrace validation.

## Validation Plan

- Unit-test new symbols, printing, serialization, and public API docstring exports.
- Add functional-operator tests for scalar and fermion second derivatives, including open-CD ordering.
- Add VLF context tests for field dofs, X-order minima, X-term samples, mass substitutions, gauge substitutions, and exact trace inventory.
- Add propagator/log expansion tests at low orders against Matchete formulas.
- Add Wilson-line derivative tests for U(1) coincidence-limit terms through the orders needed by VLF dimension 6.
- Port relevant `LoopIntegration.wl` tests for `LFFull`, `LF`, pole separation, and finite evaluation.
- Add individual VLF supertrace tests and one full off-shell dimension-6 test, using pychete-native expected expressions derived from Matchete outputs; tests must not depend on reading executable Matchete source at runtime.
- Verify with:
  `source "$HOME/.bashrc" && dependencies/.venv/bin/python -m pytest tests`

## Assumptions

- Scope is full off-shell VLF dimension-6 one-loop output; on-shell EOM reduction, basis simplification, Greens simplification, counterterms, dimensional reduction, evanescent-only traces, ghosts, and heavy vectors are out of this slice.
- The default internal/user result keeps explicit poles plus finite `LF` placeholders; evaluated logs are available through `evaluate_loop_functions`.
- The public pychete model remains field/bar oriented, while internal fermion trace validation may use Matchete-compatible charge-conjugate spinor objects.
- General Lie-group abstractions remain group-agnostic; U(1) is fully supported for VLF, and non-Abelian/color-specific shortcuts are not introduced.

## Notebook Follow-Up

Add the one-loop matching to the VLF section of the jupyter example notebook.

## Loop-Function Convention Clarification

I don't like this. We should have exactly the LF's of Matchete, specified exclusively by and a tuple of integers and a tuple of masses.

Stop! Don't try to reverse engineer the log. Determine what loop function gave the log in the first place, and keep that as an LF.

Matchete's default evaluation of single-mass LFs is good. Keep using that, but then write the result with those logs. Understood?

## LaTeX Gamma Follow-Up

We need to add Latex output for Gamma with multiple indices.

## VLF One-Loop Trust Check

I don't trust the result from the one-loop VLF contribution. Was this ever compared against the Matchete result?

## Model-Specific Implementation Rejection

ARE YOU KIDDING ME?! This is incredibly inept.

Go back to the original prompt in first_trace_user.md. This is still the plan, but let me be clear: **ABSOLUTELY NOTHING MODEL-SPECIFIC SHOULD EVER BE IMPLEMENTED** in /src; we are building a general tool. Make sure this is prominent in AGENT.md.

When I said the goal was to be able to match the VLF model, I meant that the entire implementation should be made general, but not yet feature complete; hence aiming to do VLF matching as an achievable first benchmark.

Track down all VLF-model spefics in your implementations in /src. This is to be purged outright. There's nothing of any worth in that.  Then compare the state of the code with the original task and the general, original Matchete implementation how far have we actually got.

## Clarification On Partial Progress

What do you mean by "done paritally"?

## Generic MatchingContext And Functional Derivatives

PLEASE IMPLEMENT THIS PLAN:

# Generic MatchingContext And Functional Derivatives

## Summary

Build a model-agnostic `MatchingContext` equivalent to Matchete’s `SetSubstitutions` for `Mode -> Matching`, with enough general functional-derivative machinery to reproduce the VLF toy-model context from first principles. No VLF-specific code, field names, trace lists, or coefficients may appear in `src/pychete`.

Defaults locked in:
- Implement `Matching` mode only.
- Use committed Matchete-derived fixtures for validation; normal pytest must not require Matchete or `wolframscript`.

## Key Changes

- Generalize functional derivatives to mirror Matchete’s `FluctuationOperator`:
  - Accept `Field`, `Bar[Field]`, and internal hybrid spinor forms needed for fermionic/barred dofs.
  - Preserve ordered open derivatives in `FuncNCM`.
  - Apply the Matchete fermion/ghost sign rule for the second differentiated field.
  - Support variations of `CD[field]` with respect to gauge fields through group-agnostic charge/generator insertions; U(1) must fully work for VLF.
  - Add a `SortNCProduct`-style normalization using existing spin-chain predicates, keeping closed spin chains and open spinor-line ordering consistent.
- Replace current free-term subtraction with a generic `kinetic_operator_lagrangian(...)` matching Matchete’s `KinOpLagrangian`:
  - Heavy fields: subtract kinetic plus heavy mass terms used in propagators.
  - Light fields: subtract kinetic terms with light masses set to zero, leaving light masses as X-term interactions.
  - Gauge vectors: use the current gauge kinetic normalization so `GaugeCTerm(A)` becomes the inverse propagator coupling, e.g. `e^2` for `-F^2/(4 e^2)`.
- Expand `MatchingContext` data from simple operators into Matchete-like substitution inventories:
  - Field dofs by `FieldDofClass`, including complex field/bar dofs.
  - `x_terms`: entries keyed by left/right dof, class pair, EFT order, loop-momentum count, open-CD count, and expression.
  - `x_orders`: class-pair/order metadata equivalent to `$XOrders`.
  - `x_order_min`: class-pair minima equivalent to `$XOrdMin`.
  - `mass_substitutions`: heavy-field `MTerm` data equivalent to `$Msubs`.
  - `gauge_substitutions`: light-vector `GaugeCTerm` data equivalent to `$Gsubs`.
  - `power_traces`: generic `ListPowerTypeTraces(eft_order)` using `x_order_min` and cyclic de-duplication.
- Keep public APIs model-agnostic:
  - `matching_context(theory, lagrangian, eft_order=6)` returns the completed context.
  - `functional_trace_template(...)` may consume generated `power_traces`, but trace evaluation remains `NotImplementedError`.
  - No code in `src/pychete` may inspect model names or benchmark field/coupling names.

## Matchete Reference Validation

- Add a development-only Wolfram export script to generate committed fixtures from Matchete.
- Commit the generated VLF context fixture under tests/fixtures.
- Runtime tests compare pychete output to the committed fixture only.

## Test Plan

- Unit tests for functional derivatives:
  - real scalar, complex scalar field/bar, fermion field/bar, and mixed scalar-fermion Yukawa terms.
  - derivative terms with open `CD` ordering.
  - fermionic second-derivative signs.
  - variation of charged-field `CD` with respect to a U(1) gauge vector.
  - light mass retained as an X-term after kinetic subtraction.
- Context tests:
  - generic scalar toy context with generated dofs, masses, X terms, X-order minima, and trace inventory.
  - VLF context compared against committed Matchete fixture for dofs, X orders/minima, representative X-term expressions, mass/gauge substitutions, and exact power-trace inventory.
  - assertion that `src/pychete` contains no VLF-specific implementation hooks.
- Regression tests:
  - existing tree-level VLF matching remains unchanged.
  - one-loop trace evaluation still raises `NotImplementedError` until the later trace-evaluation milestone.

## Assumptions

- This subgoal stops at a correct generic `MatchingContext`; it does not evaluate log or power supertraces.
- Heavy vectors, ghosts, divergence mode, dimensional reduction, evanescent traces, and counterterms remain out of this subgoal except where metadata structures need to be future-compatible.
- Non-Abelian gauge variation should use group-agnostic symbolic generator insertions; only the U(1) behavior needed by VLF must be fully validated now.

## Scaled EFT-Order Metadata Follow-Up

In the class `XTermMetadata` you use a `Fraction` (from `fractions`) and then later convert it into a Symbolica expression... `fractions` is a completely separate package isn't it?

Do we use it directly anywhere on the python side. Clearly we need the symbolica expression at some point.

Let's do that.

## Gauge X-Term Specificity Concern

A much more alarming find: `_charged_fermion_gauge_xterms`: this looks very specific, rather than generic.

## Test Request

Run the tests again.

## Symbolica License Conflict

I'm getting this: `Cannot start new unlicensed Symbolica instance since there is already another one running on the machine.`

I'm getting this: `Cannot start new unlicensed Symbolica instance since there is already another one running on the machine.`

## Notebook Cleanup Request

Clean up the VLF example in jupyter notebook to reflect the actual progress towards loop matching.

## Full VLF Xsubs Validation Goal

Implement full VLF fluctuation-operator validation against Matchete's split `$Xsubs` reference.

The goal is to add a committed raw Matchete fixture for every nonzero VLF `$Xsubs` fluctuation operator, build a test-only translator from that raw Matchete output into pychete expressions, and fix only generic pychete matching-context/functional-derivative machinery until the full pychete `MatchingContext.fluctuation_operators` inventory matches Matchete 1:1 by key and expression.

Success criteria:
- A development Wolfram exporter regenerates `tests/fixtures/matchete/vlf_xsubs_raw.json` from Matchete and aborts if `$Xsubs` is empty or undecodable.
- Runtime pytest does not call Matchete or `wolframscript`; it only reads the committed raw fixture.
- Tests compare the full nonzero fluctuation inventory by `(left_dof, right_dof, scaled_eft_order, loop_momenta, open_cds)`.
- Tests assert exact equality of translated Matchete expressions and pychete expressions after deterministic normalization.
- Any needed fixes are generic: no VLF-specific field names, coefficients, trace lists, or model hooks in `src/pychete`.
- Existing context tests, tree-level VLF matching, and the `NotImplementedError` boundary for one-loop trace evaluation remain intact.
- Final verification passes with:
  `source "$HOME/.bashrc" && dependencies/.venv/bin/python -m pytest tests`
