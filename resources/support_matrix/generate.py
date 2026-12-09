"""
Generate the support matrix of Storm: which properties are supported for which model types, engines and value types.

For each model, property, value type and engine of the inputs (inputs.toml), two checks are performed:
- static: Storm's own check (storm::utility::canHandle) via stormpy.
- empirical: the model is built and the property is model checked via stormpy.

Each check runs in a separate process, so that crashes and timeouts do not abort the whole run.
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import datetime
import enum
import html
import multiprocessing
import multiprocessing.connection
import os
import pathlib
import time
import tomllib

import stormpy
import stormpy.developer
import stormpy.info
from stormpy.developer import Engine
from stormpy.exceptions import StormError

# Define configurations
VALUE_TYPES = {
    "float": float,
    "exact": stormpy.Rational,
    "parametric": stormpy.RationalFunction,
    "interval": stormpy.Interval,
    "exact interval": stormpy.RationalInterval,
}
# Abbreviations of the value types in the overview
VALUE_TYPE_ABBREVIATIONS = {
    "float": "F",
    "exact": "E",
    "parametric": "P",
    "interval": "I",
    "exact interval": "EI",
}
# Groups of value types with separate overview tables
VALUE_TYPE_GROUPS = {
    "All value types": list(VALUE_TYPES),
    "Float and exact": ["float", "exact"],
    "Parametric": ["parametric"],
    "Interval and exact interval": ["interval", "exact interval"],
}
# Engines which can be run via stormpy
EMPIRICAL_ENGINES = {Engine.SPARSE, Engine.HYBRID, Engine.DD, Engine.DD_SPARSE}


class Outcome(enum.StrEnum):
    """Outcome of a single check."""

    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"
    ERROR = "error"
    TIMEOUT = "timeout"


# Messages of Storm exceptions indicating that a feature is not supported by Storm (as opposed to an unexpected error)
_UNSUPPORTED_MARKERS = (
    "NotSupportedException",
    "NotImplementedException",
    "InvalidPropertyException",
    "InvalidOperationException",
    "not supported",
    "is not able to check",
    "Cannot translate model of this type",
)
# Messages of stormpy model checking errors indicating that a combination is not supported by Storm
_STORMPY_UNSUPPORTED_MARKERS = (
    "does not support the property",
    "Lexicographic multi-objective model checking is only supported",
)
# Messages indicating that the check is not possible in this setup, e.g., missing stormpy bindings or optional libraries
_UNKNOWN_MARKERS = (
    "MissingLibraryException",
    "incompatible function arguments",
    "has no instantiation",
)


@dataclasses.dataclass(frozen=True)
class Task:
    model_type: str
    model_file: str
    constants: str | None
    uncertainty_resolution_mode: str | None
    value_type: str
    category: str
    formula: str
    engine: str


@dataclasses.dataclass
class TaskResult:
    static: Outcome
    empirical: Outcome
    message: str = ""


def load_tasks(inputs_file: pathlib.Path) -> list[Task]:
    """Create all tasks from inputs.toml."""
    with open(inputs_file, "rb") as f:
        inputs = tomllib.load(f)
    tasks = []
    for model in inputs["models"]:
        for value_type in model["value_types"]:
            for prop in inputs["properties"]:
                formula = prop["formula"].replace("{prefix}", model.get("prefix", "")).replace("{opt}", model.get("opt", ""))
                for engine in inputs["engines"]:
                    tasks.append(
                        Task(
                            model_type=model["type"],
                            model_file=str((inputs_file.parent / model["file"]).resolve()),
                            constants=model.get("constants") if value_type != "parametric" else None,
                            uncertainty_resolution_mode=model.get("uncertainty_resolution_mode"),
                            value_type=value_type,
                            category=prop["category"],
                            formula=formula,
                            # Normalize the engine name, raises an error for unknown engines
                            engine=str(stormpy.developer.engine_from_string(engine)),
                        )
                    )
    return tasks


def _classify(exception: BaseException) -> tuple[Outcome, str]:
    """Classify an exception as NO, UNKNOWN or ERROR and return the outcome with a short message."""
    if isinstance(exception, StormError):
        if any(marker in exception.message for marker in _STORMPY_UNSUPPORTED_MARKERS):
            # Raised by stormpy for combinations which Storm does not support
            return Outcome.NO, exception.message
        # Raised by stormpy for combinations which stormpy does not support (but Storm might)
        return Outcome.UNKNOWN, exception.message
    text = str(exception).strip()
    message = f"{type(exception).__name__}: {text.splitlines()[0] if text else ''}"
    if any(marker in text for marker in _UNSUPPORTED_MARKERS):
        return Outcome.NO, message
    if any(marker in text for marker in _UNKNOWN_MARKERS):
        return Outcome.UNKNOWN, message
    return Outcome.ERROR, message


def _check_static(task: Task, program, properties) -> Outcome:
    """Perform static check via canHandle"""
    engine = stormpy.developer.engine_from_string(task.engine)
    supported = stormpy.developer.can_handle[VALUE_TYPES[task.value_type]](engine, properties, program)
    return Outcome.YES if supported else Outcome.NO


def _check_empirical(task: Task, program, properties) -> None:
    """Build the model and check the property. Raises an exception if this is not possible."""
    engine = stormpy.developer.engine_from_string(task.engine)
    value_type = VALUE_TYPES[task.value_type]
    prop = properties[0]
    if engine == Engine.DD_SPARSE:
        symbolic_model = stormpy.build_model[value_type](program, properties, engine=Engine.DD)
        model = stormpy.transformations.transform_to_sparse_model(symbolic_model, properties)
        engine = Engine.SPARSE
    else:
        model = stormpy.build_model[value_type](program, properties, engine=engine)
    kwargs = {}
    if task.uncertainty_resolution_mode is not None:
        kwargs["uncertainty_resolution_mode"] = stormpy.developer.UncertaintyResolutionMode[task.uncertainty_resolution_mode]
    stormpy.model_checking(model, prop, engine=engine, only_initial_states=True, **kwargs)


def run_task(task: Task) -> TaskResult:
    """Perform the static and empirical check of a task."""
    try:
        program = stormpy.parse_prism_program(task.model_file)
    except Exception as e:
        # The model of the inputs is broken
        return TaskResult(Outcome.ERROR, Outcome.ERROR, f"Parsing model: {type(e).__name__}: {e}")
    try:
        properties = stormpy.parse_properties(task.formula, program)
    except Exception as e:
        # The property is not valid for this model type, so neither check applies
        _, message = _classify(e)
        return TaskResult(Outcome.NO, Outcome.NO, f"Parsing property: {message}")
    if task.constants:
        program, properties = stormpy.instantiate_constants(program, task.constants, properties)

    # Workaround for symbolic builder on MA: Prism does not support it, so first convert to Jani and build from there
    # Interval models are not converted: the symbolic builders do not support them
    if (
        program.model_type == stormpy.io.PrismModelType.MA
        and task.value_type not in ("interval", "exact interval")
        and stormpy.developer.engine_from_string(task.engine) in {Engine.HYBRID, Engine.DD, Engine.DD_SPARSE, Engine.ABSTRACTION_REFINEMENT}
    ):
        program, jani_properties = program.to_jani(properties)
        properties = jani_properties if jani_properties else properties

    try:
        static = _check_static(task, program, properties)
    except Exception as e:
        static, _ = _classify(e)

    engine = stormpy.developer.engine_from_string(task.engine)
    if engine not in EMPIRICAL_ENGINES:
        return TaskResult(static, Outcome.UNKNOWN, "Engine is not available in stormpy")
    if task.model_type == "POMDP":
        return TaskResult(static, Outcome.UNKNOWN, "POMDPs are analyzed via stormpy.pomdp, which is not covered yet")
    # Catch any StormError which model_checking might throw for unsupported properties
    try:
        _check_empirical(task, program, properties)
        return TaskResult(static, Outcome.YES)
    except Exception as e:
        empirical, message = _classify(e)
        return TaskResult(static, empirical, message)


def _run_child(connection, task: Task) -> None:
    # Storm logs unsupported features as errors; the outcome is recorded instead
    stormpy.developer.set_log_level(stormpy.developer.LogLevel.OFF)
    try:
        result = run_task(task)
    except BaseException as e:  # Should not happen, but ensure that the parent gets an answer
        result = TaskResult(Outcome.ERROR, Outcome.ERROR, f"{type(e).__name__}: {e}")
    connection.send(result)
    connection.close()


def run_isolated(tasks: list[Task], jobs: int, timeout: float) -> dict[Task, TaskResult]:
    """Run each task in a separate process with at most `jobs` processes in parallel."""
    context = multiprocessing.get_context("forkserver")
    context.set_forkserver_preload(["stormpy", "stormpy.developer"])
    pending = list(tasks)
    running = {}  # connection -> (process, task, start time)
    results = {}
    reported = 0
    while pending or running:
        while pending and len(running) < jobs:
            task = pending.pop(0)
            receiver, sender = context.Pipe(duplex=False)
            process = context.Process(target=_run_child, args=(sender, task))
            process.start()
            sender.close()
            running[receiver] = (process, task, time.monotonic())

        for connection in multiprocessing.connection.wait(list(running), timeout=0.5):
            process, task, _ = running.pop(connection)
            try:
                results[task] = connection.recv()
            except EOFError:
                process.join()
                results[task] = TaskResult(Outcome.ERROR, Outcome.ERROR, f"Process crashed with exit code {process.exitcode}")
            process.join()
            connection.close()

        now = time.monotonic()
        for connection, (process, task, start) in list(running.items()):
            if now - start > timeout:
                process.kill()
                process.join()
                connection.close()
                del running[connection]
                results[task] = TaskResult(Outcome.TIMEOUT, Outcome.TIMEOUT, f"Timeout after {timeout}s")
        if len(results) - reported >= 250 or (len(results) == len(tasks) and reported < len(results)):
            reported = len(results)
            print(f"{reported}/{len(tasks)} checks done", flush=True)
    return results


def write_csv(results: dict[Task, TaskResult], file: pathlib.Path) -> None:
    with open(file, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["model_type", "value_type", "category", "formula", "engine", "static", "empirical", "message"])
        for task, result in results.items():
            writer.writerow([task.model_type, task.value_type, task.category, task.formula, task.engine, result.static, result.empirical, result.message])


def _is_mismatch(result: TaskResult) -> bool:
    """
    Whether Storm's static check disagrees with model checking.
    This covers both directions: the static check accepts an unsupported combination (over-approximation)
    or rejects a supported combination (which should not happen).
    """
    return result.static in (Outcome.YES, Outcome.NO) and result.empirical in (Outcome.YES, Outcome.NO) and result.static != result.empirical


def _is_unknown(task: Task, result: TaskResult) -> bool:
    """
    Whether the support is unknown: the engine is available in stormpy, but the check was not possible.
    If Storm's static check rejects the combination, it is considered unsupported, because the static check only over-approximates.
    POMDPs are an exception: Storm's static check rejects them because they are handled in storm-pomdp.
    """
    if result.empirical == Outcome.UNKNOWN and stormpy.developer.engine_from_string(task.engine) in EMPIRICAL_ENGINES:
        if result.static != Outcome.NO or task.model_type == "POMDP":
            return True
    return False


def _cell(task_results: list[tuple[Task, TaskResult]]) -> str:
    """Summarize the outcomes of one engine over all value types of a model type."""
    supported = []
    static_only = False
    for task, result in task_results:
        if result.empirical == Outcome.YES:
            supported.append(VALUE_TYPE_ABBREVIATIONS[task.value_type])
        elif result.empirical == Outcome.UNKNOWN and result.static == Outcome.YES:
            # No empirical check possible -> rely on Storm's static check
            supported.append(VALUE_TYPE_ABBREVIATIONS[task.value_type] + "*")
            static_only = True
    errors = any(result.empirical in (Outcome.ERROR, Outcome.TIMEOUT) for _, result in task_results)
    # Storm's static check disagrees with model checking in either direction
    mismatch = any(_is_mismatch(result) for _, result in task_results)
    unknown = all(_is_unknown(task, result) for task, result in task_results)
    if supported:
        if len(supported) == len(task_results):
            # All value types of the model type are supported
            text = "✓*" if static_only else "✓"
        else:
            text = " ".join(supported)
    elif unknown:
        text = "?"
    elif any(result.empirical == Outcome.NO for _, result in task_results):
        text = "–"
    else:
        # No value type was model checked -> rely on Storm's static check
        text = "–*"
    return text + (" †" if mismatch else "") + (" ⚠" if errors else "")


def _html_code(text: str) -> str:
    """
    Format text as inline HTML code for a Markdown table.
    Prevents issues with pipes '|' on different renderers and brackets '[...]' being interpreted as link labels.
    """
    escaped = html.escape(text).replace("|", "&#124;").replace("[", "&#91;").replace("]", "&#93;")
    return "<code>" + escaped + "</code>"


def _tables(results: dict[Task, TaskResult]) -> list[str]:
    """Create one overview table per model type, with the property categories as rows and the engines as columns."""
    lines = []
    model_types = list(dict.fromkeys(task.model_type for task in results))
    categories = list(dict.fromkeys(task.category for task in results))
    engines = list(dict.fromkeys(task.engine for task in results))
    # Create table per model type
    for model_type in model_types:
        value_types = list(dict.fromkeys(task.value_type for task in results if task.model_type == model_type))
        # List value types which were considered
        tested = ", ".join(f"{value_type} (`{VALUE_TYPE_ABBREVIATIONS[value_type]}`)" for value_type in value_types)
        lines += [f"### {model_type}", "", f"Considered value types: {tested}.", ""]
        # Create row per property
        rows = {}
        for category in categories:
            rows[category] = []
            for engine in engines:
                outcomes = [(t, o) for t, o in results.items() if t.model_type == model_type and t.category == category and t.engine == engine]
                rows[category].append(_cell(outcomes))
        columns = {engine: [row[index] for row in rows.values()] for index, engine in enumerate(engines)}
        # Engines which support nothing are not shown as columns but listed in a note
        unsupported = []
        for engine, cells in columns.items():
            if all(cell.startswith("–") and "⚠" not in cell for cell in cells):
                unsupported.append(engine)
        shown_engines = [engine for engine in engines if engine not in unsupported]
        if not shown_engines:
            # No table is displayed
            table_cells = [cell for row in rows.values() for cell in row]
            if all(cell.startswith("–*") for cell in table_cells):
                note = "Not supported by any engine according to Storm's static check (not checked via stormpy)."
            else:
                assert all(cell.startswith("–") for cell in table_cells), "Expected only unsupported cells."
                note = "Not supported by any engine."
            if any("†" in cell for cell in table_cells):
                note += " Storm's static check accepts some combinations (see mismatches.csv)."
            lines += [note, ""]
            continue
        # Formula checked for each property on this model type
        example_formulas = {task.category: _html_code(task.formula) for task in results if task.model_type == model_type}
        # Write table header
        lines += ["| Property | Example | " + " | ".join(shown_engines) + " |", "|---" * (len(shown_engines) + 2) + "|"]
        # Write row per property
        for index, category in enumerate(rows):
            lines.append(f"| {category} | {example_formulas[category]} | " + " | ".join(columns[engine][index] for engine in shown_engines) + " |")
        lines.append("")
        # Add note on unsupported engines
        if unsupported:
            names = []
            for engine in unsupported:
                static_only = all(cell.startswith("–*") for cell in columns[engine])
                mismatch = any("†" in cell for cell in columns[engine])
                names.append(engine + ("*" if static_only else "") + (" †" if mismatch else ""))
            lines += [f"Engines without support for any property: {', '.join(names)}.", ""]
    return lines


def write_markdown(results: dict[Task, TaskResult], file: pathlib.Path, versions: dict[str, str]) -> None:
    # Write introduction
    lines = [
        "# Storm support matrix",
        "",
        f"Generated on {versions['date']} with Storm {versions['storm']} and stormpy {versions['stormpy']}.",
        "",
        "The overview is given once for all value types and once per group of value types. "
        "Each cell shows for which value types the property is supported: "
        "`✓` for all value types of the table, otherwise the supported ones: "
        "`F` float, `E` exact (rational numbers), `P` parametric (rational functions), `I` interval and `EI` exact interval (intervals with rational bounds).",
        "",
        "Additional information:",
        "- `*`: support is based on Storm's static check only, but not checked via stormpy (because e.g., engine or binding not available in stormpy).",
        "- `†`: Storm's static check disagrees with model checking for at least one value type (see mismatches.csv).",
        "- `⚠`: an unexpected error or timeout occurred for at least one value type (see support_matrix.csv).",
        "- `–`: not supported according to model checking (`–*`: according to Storm's static check only).",
        "- `?`: unknown, because the check was not possible (e.g., for POMDPs).",
        "",
        "Engines without support for any property are omitted from a table and listed below it. "
        "Model types without support for any engine are listed without a table.",
        "",
    ]

    # Write for each group of value types
    for group, value_types in VALUE_TYPE_GROUPS.items():
        group_results = {task: result for task, result in results.items() if task.value_type in value_types}
        if group_results:
            lines += [f"## {group}", ""]
            lines += _tables(group_results)
    file.write_text("\n".join(lines))


def write_mismatches(results: dict[Task, TaskResult], file: pathlib.Path) -> tuple[int, int]:
    """
    Write all cases in which Storm's static check disagrees with the empirical result.

    :return: The number of over-approximations (static check accepts, but not supported)
        and under-approximations (static check rejects, but supported).
    """
    mismatches = [(task, result) for task, result in results.items() if _is_mismatch(result)]
    with open(file, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["model_type", "value_type", "formula", "engine", "static", "empirical", "message"])
        for task, result in mismatches:
            writer.writerow([task.model_type, task.value_type, task.formula, task.engine, result.static, result.empirical, result.message])
    nr_over = sum(result.static == Outcome.YES for _, result in mismatches)
    return nr_over, len(mismatches) - nr_over


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--inputs", type=pathlib.Path, default=pathlib.Path(__file__).parent / "inputs.toml", help="Input models and properties")
    parser.add_argument("--output", type=pathlib.Path, required=True, help="Output directory")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="Number of parallel checks")
    parser.add_argument("--timeout", type=float, default=60, help="Timeout per check in seconds")
    args = parser.parse_args()

    tasks = load_tasks(args.inputs)
    results = run_isolated(tasks, args.jobs, args.timeout)
    # Keep the order of the inputs
    results = {task: results[task] for task in tasks}

    versions = {
        "storm": stormpy.info.storm_full_version(),
        "stormpy": stormpy.__version__,
        "date": datetime.date.today().isoformat(),
    }

    args.output.mkdir(parents=True, exist_ok=True)
    write_csv(results, args.output / "support_matrix.csv")
    write_markdown(results, args.output / "support_matrix.md", versions)
    nr_over, nr_under = write_mismatches(results, args.output / "mismatches.csv")
    nr_errors = sum(result.empirical in (Outcome.ERROR, Outcome.TIMEOUT) for result in results.values())
    print(f"{len(results)} checks, {nr_errors} errors/timeouts.")
    print(
        f"Mismatches between static and empirical check: {nr_over} where the static check accepts unsupported combinations, "
        f"{nr_under} where the static check rejects supported combinations."
    )
    print(f"Results written to {args.output}")


if __name__ == "__main__":
    main()
