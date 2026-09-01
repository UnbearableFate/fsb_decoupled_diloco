# Evidence Index

## Authority and revisions

- Final authoritative Spec: `plans/DONE/model-retention-cleanup/spec.md`
- Starting revision: `1372c20803cbb82529a456a57232d53193e4a350`
- Formal candidate `C1`: `2dbdb947f5a087965884a70ddf7b65066f1c7863`
- Final successor candidate `C`: `778cf0009abb1c4c1af07bb6e97bb3a3958c24a7`
- Record commit `R`: `bc0b6cff3ccb9418e299075a389d37f1832c261f`
- Finalization commit `F`: cited externally after creation to avoid a recursive
  successor commit

## Records and validation

- `requirements.csv`: all five requirements and exact closing evidence
- `execution.md`: scope, candidate history, acceptance contract, and gates
- `progress.md`: milestones and the post-run analysis consequence
- `failures.md`: website validation limitation and corrected readback assertion
- `jobs.csv`: both interactive jobs and the formal allocation, all terminal
- `g1/validation.log`: 69 affected tests, static validator, and shell syntax
- `g1/format-check.log`: changed Python formatting check
- `g1/website-lint.log`: manual documentation lint
- `preflight/candidate-validation.json`: formal C1 detached preflight
- `preflight/candidate-v2-validation.json`: final C detached preflight

## Formal evidence and readback

- `formal/20260902_020221_e1_normal.json`: immutable valid product-PASS normal
  evidence, including final artifact inventory and authority metadata count
- `formal/readback.log`: retained first failed readback assertion
- `formal/readback-2.log`: corrected production metric and summary readback
- `experiment-report.md`: implementation, validation, result, reuse decision, and
  known risks
- `relocation.csv`: execution-time to final locator mapping
