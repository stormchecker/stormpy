# Storm support matrix

Automatically derives which properties Storm supports for which model types, engines and value types.

## Usage

```bash
python resources/support_matrix/generate.py --output <dir> [--jobs N] [--timeout seconds]
```

The script writes three files to the output directory:

- `support_matrix.md`: overview with one table per model type (rows: property categories, columns: engines, cells: supported value types).
- `support_matrix.csv`: all results in long form (model type, value type, property, engine, static, empirical, message).
- `mismatches.csv`: all cases in which Storm's static check disagrees with the empirical result.
  These typically indicate imprecise `canHandle` implementations in Storm.

Storm should be built with all optional libraries (e.g., Spot for LTL); otherwise, the corresponding checks are reported as not available.

## How it works

The input is given in `inputs.toml`: a list of small models (in `models/`) and a list of property templates.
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
| `n/a` | The check is not possible in this setup (engine or binding not available in stormpy, optional library missing, POMDPs). |
| `error` | Unexpected exception or crash. These are bugs and should be investigated. |
| `timeout` | The check exceeded the timeout. |

## Extending

- New property: add a `[[properties]]` entry to `inputs.toml`.
  Use the placeholders `{prefix}` and `{opt}` so the formula fits all model types.
- New model type or value type: add a model to `models/` and a `[[models]]` entry to `inputs.toml`.
  All models use the labels `goal` and `bad` and the reward model `r`.
