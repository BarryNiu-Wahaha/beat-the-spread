# Portfolio closeout · 2026-12-14 (New York)

## Follow-up on the public presentation

The two views are now **Trader Console** and **Intelligence Hub**. These labels supersede the earlier names in current navigation. Existing screenshots, course media, historical handoffs and internal paths such as `web/game-desk` retain the original names. Commit `ebe1ce9` added team credit and clarified KNN retrieval in the Spark studies. Commit `5b68b58` corrected the two links and added the clickable thumbnail. YouTube metadata showed [2:55 for the demo](https://youtu.be/AG9GakbZD-4) and [9:41 for the walkthrough](https://youtu.be/T-GDx4Bg4DA), rounded to three and ten minutes in the README. The naming change leaves the default simulation service unchanged. Additional prediction work is isolated on `feature/context-knn-study`.

## Original closeout

Documentation and recorded screenshot only. The [architecture guide](../architecture.md) connects batch ETL, the two warehouse consumers and the forecast request flow. The dated warehouse, pilot and validation records remain historical evidence. No test, build, forecast, benchmark, model validation or AWS operation was run for this closeout.

## Interview route

The business goal is to bring human judgment into the prediction loop. A trader can express an observation as a temporary change in sampling weights, compare forecasts from the same state and revisit that judgment as play advances. The engineering challenge is keeping the underlying history auditable and the two forecasts comparable. Whether human input improves accuracy remains an open question.

1. Lead with the [Data Engineer portfolio](../../README.md) and [warehouse guide](../../scripts/warehouse/README.md). The strongest interview example is retaining 2,987,411 possessions from partial games while preserving the exclusions for audit. Use the first Dallas row from the local replay cache to explain the distinction between observed outcomes and pregame history.
2. Explain why an ambiguous rebound can invalidate a possession. Walk through [gap recovery and reconciliation](../../scripts/warehouse/possession_reconstruction.py#L116-L222), then the [Spark readback](../../scripts/warehouse/run_emr_regular_season_warehouse.py#L65-L85). The [100-game comparison](2026-11-29-full-regular-season-warehouse.md) establishes agreement with a reference, with no guarantee that every basketball decision is correct.
3. Follow the [pregame filter](../../scripts/simulation/build_emr_simulation_model.py) into [weighted draws](../../scripts/simulation/emr_simulation_engine.py) and [response checks](../../scripts/game_monitor/web_api.py#L125-L137). This connects a warehouse design decision to a visible product outcome. The [demo guide](../game-desk-demo.md) consolidates startup instructions previously mixed with older Streamlit paths in the [script map](../../scripts/README.md).

Finish with the [recorded Dallas comparison](../dashboard_previews/game-desk-replay.png). The screenshot is a copy of the existing local report image. It shows the 1.25× UI example. The 1.2× timing fixture is separate.

## Attribution and scope

Barry Niu authored the warehouse implementation (`57313dc`), EMR simulation and service (`45ec5f2`, `2235456`), bridge (`6a8067c`) and React/API integration (`9b2400a`). The [work split](2026-11-28-parallel-historical-warehouse-and-oltp.md) and original SQL commit `f2cdb55` credit Trader Ops to a teammate. The [integration](2026-12-03-ui-main-and-trader-ops-oltp.md) selected core DDL only. Confirm teammate names, any shared implementation credit and individual ownership of research, validation and presentation work before expanding first-person claims.

## Deferred checks and approvals

- **Local checks** — Run `python -m unittest discover -s tests -v` and `npm --prefix web/game-desk run build`. Check Java/PySpark availability for [Spark fixtures](../../tests/test_emr_simulation_model.py). Review [engine tests](../../tests/test_emr_simulation_engine.py) for fixed-seed repeatability, exact path counts, fallback and achieved-rate denominators. Add regression fixtures for the [three boundary cases](2026-11-29-possession-boundary-cases.md), including time and score reconciliation.
- **With AWS approval** — Follow the [demo guide](../game-desk-demo.md). With the API running and Edge installed (`EDGE_PATH` if needed), run `npm --prefix web/game-desk run test:browser`. Use `$env:LIVE_FORECAST = '1'` for the explicit forecast check. Opening the UI can already send requests. Check 500 paths per side, both distributions and stale replies after advancing. The [prior pilot](2026-12-03-game-desk-react-ui.md) did not establish the [178/222 timing target](../../scripts/README.md#replay-timing-trial).
- **Model evaluation** — Freeze the conditional baseline and use date-ordered, game-disjoint splits. Compare margin and total MAE, interval coverage, win calibration and Brier score by game. Repeat seeds to separate sampling variation from forecast error. The [KNN holdout](2026-12-07-validation-run-ledger.md) used hindsight-assisted calls in one test game.
- **Publication scope** — The user authorized pushing the portfolio documentation and recorded screenshot. Confirm video availability and credit separately. Leave pre-existing planning/proposal deletions and untracked course materials outside this commit. Deployment and resource lifecycle changes require separate authorization.
- **Later refactor** — Move the fixed warehouse, model, game and S3 session paths from the loader and launcher into one validated configuration. Check that game and model versions match before submitting a Step.
