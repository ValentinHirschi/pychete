#!/usr/bin/env wolframscript
(* Development helper: regenerate the raw Matchete VLF Xsubs fixture.

   This script is intentionally not used by pytest. It loads the read-only
   Matchete checkout, asks Matchete to construct the split matching X-term
   replacements, and exports the raw rule data needed by pychete tests.
*)

repo = DirectoryName[DirectoryName[$InputFileName]];
matcheteRoot = FileNameJoin[{repo, "Mathematica_reference", "Matchete"}];
outPath = FileNameJoin[{repo, "tests", "fixtures", "matchete", "vlf_xsubs_raw.json"}];

SetDirectory[matcheteRoot];
Get["Package/Matchete.m"];

lag = Matchete`LoadModel["VLF_toy_model"];
Matchete`PackageScope`SetCurrentLagrangian[
  lag,
  1,
  6,
  Matchete`PackageScope`Verbose -> False
];

toText[expr_] := ToString[Unevaluated[expr], InputForm];

decodeRule[rule_, position_] := Module[
  {lhs, rhs, labels, indices, order, loopMomenta, openCDs},
  lhs = rule[[1]];
  If[Head[lhs] =!= Matchete`PackageScope`Xterm,
    Print["Unexpected Xsubs lhs at position ", position, ": ", toText[lhs]];
    Exit[1];
  ];

  rhs = lhs /. {rule};
  labels = lhs[[1]];
  indices = lhs[[2]];
  order = lhs[[3]];
  loopMomenta = lhs[[4]];
  openCDs = lhs[[5]];

  <|
    "position" -> position,
    "left" -> toText[labels[[1]]],
    "right" -> toText[labels[[2]]],
    "index_patterns" -> (toText /@ indices),
    "eft_order" -> toText[order],
    "scaled_eft_order" -> 2 order,
    "loop_momenta" -> loopMomenta,
    "open_cds" -> openCDs,
    "lhs" -> toText[lhs],
    "rhs" -> toText[rhs],
    "rule" -> toText[rule]
  |>
];

xsubs = Matchete`PackageScope`$Xsubs;
If[Length[xsubs] == 0,
  Print["Matchete produced an empty $Xsubs inventory; refusing to export."];
  Exit[1];
];

fieldDofs = KeyValueMap[
  <|"class" -> toText[#1], "dofs" -> (toText /@ #2)|> &,
  Matchete`PackageScope`$XFieldDofs
];

payload = <|
  "source" -> "Matchete PackageScope $Xsubs after SetCurrentLagrangian[LoadModel[\"VLF_toy_model\"], 1, 6, Mode -> Matching]",
  "model" -> "VLF_toy_model",
  "eft_order" -> 6,
  "field_dofs" -> fieldDofs,
  "xsubs_count" -> Length[xsubs],
  "xsubs" -> MapIndexed[decodeRule[#1, First[#2]] &, xsubs]
|>;

Export[outPath, payload, "JSON"];
Print["Exported ", Length[xsubs], " Xsubs entries to ", outPath];
