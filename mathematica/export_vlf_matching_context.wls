#!/usr/bin/env wolframscript
(* Development helper: regenerate the committed VLF MatchingContext fixture.

   This script is intentionally not used by pytest. It reads the read-only
   Matchete checkout, runs SetCurrentLagrangian in matching mode, and exports
   text-form reference data that can be translated into the pychete fixture.
*)

repo = DirectoryName[DirectoryName[$InputFileName]];
matcheteRoot = FileNameJoin[{repo, "Mathematica_reference", "Matchete"}];
modelPath = FileNameJoin[{matcheteRoot, "Models", "VLF_toy_model.m"}];
outPath = FileNameJoin[{repo, "tests", "fixtures", "matchete", "vlf_matching_context_raw.json"}];

Get[FileNameJoin[{matcheteRoot, "Package", "Matchete.m"}]];

lag = Get[modelPath];
SetCurrentLagrangian[lag, 1, 6, Verbose -> False];

toText[expr_] := ToString[Unevaluated[expr], InputForm];
rulesToText[rules_] := ({toText[#[[1]]], toText[#[[2]]]} & /@ Normal[rules]);

payload = <|
  "XFieldDofs" -> toText[$XFieldDofs],
  "XOrdMin" -> rulesToText[$XOrdMin],
  "XOrders" -> rulesToText[$XOrders],
  "Msubs" -> rulesToText[$Msubs],
  "Gsubs" -> rulesToText[$Gsubs],
  "PowerTraces" -> toText[ListPowerTypeTraces[6]]
|>;

Export[outPath, payload, "JSON"];
Print["Exported ", outPath];
