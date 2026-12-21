import gc
import json
import sys
import typing

import stormpy
from helpers.helper import get_example_path
import pytest


def _write_bounded_constant_model(path):
    """A DTMC with an undefined constant K in [0, 3] and a defined constant D in [1, 2]."""
    s_type = {"kind": "bounded", "base": "int", "lower-bound": 0, "upper-bound": 2}
    probability = {"op": "/", "left": 1, "right": {"op": "+", "left": "K", "right": 2}}
    model = {
        "jani-version": 1,
        "name": "coin",
        "type": "dtmc",
        "constants": [
            {"name": "K", "type": {"kind": "bounded", "base": "int", "lower-bound": 0, "upper-bound": 3}},
            {"name": "D", "type": {"kind": "bounded", "base": "int", "lower-bound": 1, "upper-bound": 2}, "value": 1},
        ],
        "variables": [{"name": "s", "type": s_type, "initial-value": 0}],
        "actions": [],
        "automata": [
            {
                "name": "m",
                "locations": [{"name": "l"}],
                "initial-locations": ["l"],
                "edges": [
                    {
                        "location": "l",
                        "guard": {"exp": {"op": "=", "left": "s", "right": 0}},
                        "destinations": [
                            {"location": "l", "probability": {"exp": probability}, "assignments": [{"ref": "s", "value": 1}]},
                            {
                                "location": "l",
                                "probability": {"exp": {"op": "-", "left": 1, "right": probability}},
                                "assignments": [{"ref": "s", "value": "D"}],
                            },
                        ],
                    }
                ],
            }
        ],
        "system": {"elements": [{"automaton": "m"}]},
        "properties": [],
    }
    path.write_text(json.dumps(model))
    return str(path)


class TestJani:
    def test_information_collection(self):
        model, properties = stormpy.parse_jani_model(get_example_path("dtmc", "brp.jani"))
        information = stormpy.developer.storage.collect_model_information(model)
        assert information.nr_automata == 5
        assert information.nr_edges == 31
        assert information.nr_variables == 18

    def test_variables(self):
        model, properties = stormpy.parse_jani_model(get_example_path("dtmc", "brp.jani"))
        var_s = model.global_variables.get_variable_by_name("s")
        assert var_s.type.is_bounded_type
        assert var_s.type.lower_bound.evaluate_as_int() == 0
        assert var_s.type.upper_bound.evaluate_as_int() == 6

    def test_location_assignments(self):
        model, properties = stormpy.parse_jani_model(get_example_path("dtmc", "brp.jani"))
        location = model.automata[0].locations[0]
        assert location.assignments is not None
        assert len(list(location.assignments)) >= 0

    def test_flatten_composition(self):
        model, properties = stormpy.parse_jani_model(get_example_path("dtmc", "brp.jani"))
        assert len(model.automata) > 1
        assert len(model.flatten_composition().automata) == 1
        # Flattening declares a new variable in the expression manager, so use a fresh model
        model, properties = stormpy.parse_jani_model(get_example_path("dtmc", "brp.jani"))
        assert len(model.flatten_composition(smt_solver_factory=stormpy.developer.Z3SmtSolverFactory()).automata) == 1

    def test_export_annotations(self):
        hints = typing.get_type_hints(stormpy.io.export_jani_to_file)
        assert stormpy.logic.Property in typing.get_args(typing.get_args(hints["properties"])[0])

    def test_variables_lifetime(self):
        model, properties = stormpy.parse_jani_model(get_example_path("dtmc", "brp.jani"))
        refs = sys.getrefcount(model)
        expander = stormpy.developer.storage.JaniLocationExpander(model)
        assert sys.getrefcount(model) == refs + 1
        del expander
        assert sys.getrefcount(model) == refs
        variables = model.global_variables
        var_s = variables.get_variable_by_name("s")
        del model, properties, variables
        gc.collect()
        assert var_s.type.upper_bound.evaluate_as_int() == 6

    def test_constant_constraints(self, tmp_path):
        model, properties = stormpy.parse_jani_model(_write_bounded_constant_model(tmp_path / "coin.jani"))
        manager = model.expression_manager
        for name, defined, low, high in [("K", False, 0, 3), ("D", True, 1, 2)]:
            constant = model.get_constant(name)
            assert constant.defined == defined
            assert constant.has_constraint
            constraint = constant.constraint_expression
            assert constraint.has_boolean_type()
            assert constraint.get_variables() == {constant.expression_variable}
            # The constraint holds exactly for the values within the bounds
            for value in range(low - 2, high + 3):
                holds = constraint.substitute({constant.expression_variable: manager.integer(value)}).evaluate_as_bool()
                assert holds == (low <= value <= high)

    def test_constant_without_constraint(self):
        model, properties = stormpy.parse_jani_model(get_example_path("dtmc", "brp.jani"))
        constant = model.get_constant("N")
        assert not constant.defined
        assert not constant.has_constraint
        assert constant.constraint_expression is None

    def test_constant_set_constraint(self):
        model, properties = stormpy.parse_jani_model(get_example_path("dtmc", "brp.jani"))
        manager = model.expression_manager
        variable = manager.declare_integer_variable("L")
        constant = stormpy.io.JaniConstant("L", variable)
        assert not constant.has_constraint
        constant.constraint_expression = stormpy.expressions.Expression.Geq(variable.get_expression(), manager.integer(1))
        assert constant.has_constraint
        assert str(constant.constraint_expression) == str(stormpy.expressions.Expression.Geq(variable.get_expression(), manager.integer(1)))
        model.add_constant(constant)
        assert model.get_constant("L").has_constraint
