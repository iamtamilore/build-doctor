# Live ci-sandbox run

- Repository: `iamtamilore/ci-sandbox`
- Workflow: `ci`
- Run ID: `46064034447`
- Created: `2026-11-27T20:30:03Z`
- Completed: `2026-11-27T20:30:25Z`
- Conclusion: `failure`
- URL: https://github.com/iamtamilore/ci-sandbox/actions/runs/46064034447
- Commit: `85f02f32ed3ecd2fb5cd52ee678b5b7e25457d94`

The `test` job failed during collection with `ModuleNotFoundError: No module named 'app.helpers'`. The process exited with code 2.

Build Doctor reproduced the failure in an isolated clone, classified it as `missing_module` with confidence `0.93`, proposed `app/helpers.py`, and verified the import path in the isolated copy. The result is in `build_doctor_result.json`. Its audit trace is `run_c27666e1022b.jsonl`.

The raw GitHub Actions trace is `run.log`. The workflow metadata and job steps are in `run.json`. No video was generated or uploaded. The `build-doctor` repository was not pushed.
