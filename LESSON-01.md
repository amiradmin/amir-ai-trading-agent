# Lesson 1 · How memory changes the next step

Run `bash learn.sh` from your project folder with the dashboard running. The exercise starts an isolated container from the existing image and mounts just three source files. It uses generated candles, with networking disabled and no agent database. For a native installation use `.venv/bin/python lesson.py`. Add `--show` to see all answers immediately.

## Follow one candle through engine.py

1. **State** carries the input candles, fixed levels and previous decision. In the dashboard, app.py supplies the previous decision from SQLite or the previous replay step. In the exercise, lesson.py passes it explicitly.
2. **Nodes** return partial updates. For example observe adds the current context and starts the path. The graph retains the other state fields.
3. **A conditional edge** calls route after observe. That function returns the name of the next node. It reads the state without changing it.
4. **A normal edge** takes each branch to project. This node computes the estimates after the decision. Forecasts cannot select a branch.

The graph finishes for each candle. The application outside the graph detects the next close and starts another run. The optional language model only explains results.

## Predict the route

| Pending setup | New M15 close | Next node |
|---|---|---|
| Yes | Either | retest |
| No | Yes | breakout |
| No | No | wait |

The replay uses illustrative prices. At 11:15 the lower boundary is crossed. At 11:20 a close back above the level cancels the pending setup. Repeat 11:20 without memory and the same price produces WAIT. A node name describes the check performed. An event describes its outcome.

## Experiment

In lesson.py, just before the second replay, try changing the last synthetic bar to `bars[-1] = [bars[-1][0], 3668.50, 3669.10, 3667.20, 3667.80]`. Predict the node and event before running it again. The candle touches the boundary and closes down below it. The branch is still retest and the event becomes REVIEW SHORT. Restore the example after the experiment. There is no order execution.

Read the [LangGraph conditional edge reference](https://docs.langchain.com/oss/python/langgraph/graph-api#conditional-edges).
