# Storm support matrix

Automatically derives which properties Storm supports for which model types, engines and value types.

## Usage

```bash
python resources/support_matrix/generate.py --output <dir> [--jobs N] [--timeout seconds]
```

The script writes three files to the output directory:

- `support_matrix.md`: overview with one table per model type (rows: property categories, columns: engines, cells: supported value types),
  once for all value types and once per group of value types (float/exact, parametric, interval/exact interval).
- `support_matrix.csv`: all results in long form (model type, value type, property, engine, static, empirical, message).
- `mismatches.csv`: all cases in which Storm's static check disagrees with the empirical result.
  These typically indicate imprecise `canHandle` implementations in Storm.

Storm should be built with all optional libraries (e.g., Spot for LTL); otherwise, the corresponding checks are reported as unknown.

## How it works

The input is given in `inputs.toml`: a list of engines, a list of small models (in `models/`) and a list of property templates.
Each property is checked on each model for each value type (float, exact, parametric, interval, exact interval) and each engine.
Two checks are performed:

- **static**: Storm's own check `storm::utility::canHandle` (via `stormpy.developer.can_handle`.
- **empirical**: the model is built and the property is model checked via `stormpy.model_checking`.

Each check runs in a separate process, so crashes and timeouts do not affect other checks.

The outcomes are:

| Outcome | Meaning |
|---|---|
| `yes` | A result was computed. |
| `no` | Storm reports that the combination is not supported (e.g., `NotSupportedException`, `NotImplementedException`, or no result). |
| `unknown` | The check is not possible in this setup (engine or binding not available in stormpy, optional library missing, POMDPs). Shown as `?` in the overview. |
| `error` | Unexpected exception or crash. These are bugs and should be investigated. |
| `timeout` | The check exceeded the timeout. |

In the overview (`support_matrix.md`), a combination which could not be checked via stormpy is shown as unsupported (`–*`) if Storm's static check rejects it (because the static check over-approximates the supported combinations). POMDPs are an exception, because they are handled in storm-pomdp.
Cells marked with `†` contain a value type for which Storm's static check disagrees with model checking (see `mismatches.csv`).
This is mostly the case if the static check accepts an actually unsupported combination.
The reverse (the static check rejects a supported combination) should not happen, because the static check should over-approximate the supported combinations.

## Extending
Extend the checks by changing `inputs.toml`:
- Engines: add an engine (by Storm's name, e.g. `expl`) in the `engines` list.
- New model type or value type: add a model to `models/` and a `[[models]]` entry to `inputs.toml`.
  All models use the labels `goal` and `bad`, and the reward model `r`.
- New property: add a `[[properties]]` entry to `inputs.toml`.
  Use the placeholders `{prefix}` and `{opt}` so the formula fits all model types.
