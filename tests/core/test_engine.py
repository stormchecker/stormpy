import pytest
import stormpy
from stormpy.exceptions import StormError
from stormpy.developer import Engine, can_handle

from helpers.helper import get_example_path


@pytest.mark.parametrize(
    "engine, name",
    [
        (Engine.SPARSE, "sparse"),
        (Engine.HYBRID, "hybrid"),
        (Engine.DD, "dd"),
        (Engine.DD_SPARSE, "dd-to-sparse"),
        (Engine.EXPLORATION, "expl"),
        (Engine.ABSTRACTION_REFINEMENT, "abs"),
        (Engine.AUTOMATIC, "automatic"),
    ],
)
def test_engine_string_representation(engine, name):
    assert str(engine) == name
    assert f"{engine}" == name
    assert stormpy.developer.engine_from_string(name) is engine


def test_engine_from_unknown_string():
    with pytest.raises(ValueError, match="Unknown engine 'foo'"):
        stormpy.developer.engine_from_string("foo")


@pytest.mark.parametrize("engine", [Engine.SPARSE, Engine.HYBRID, Engine.DD, Engine.EXPLORATION])
def test_can_handle_dtmc_reachability(engine):
    program = stormpy.parse_prism_program(get_example_path("dtmc", "die.pm"))
    properties = stormpy.parse_properties('P=? [F "one"]', program)
    assert can_handle(engine, properties, program)
    assert can_handle[float](engine, properties, program)


def test_can_handle_ctmc():
    program = stormpy.parse_prism_program(get_example_path("ctmc", "polling2.sm"), prism_compatibility=True)
    properties = stormpy.parse_properties('P=? [F<=1 "target"]', program)
    assert can_handle(Engine.SPARSE, properties, program)
    assert can_handle(Engine.HYBRID, properties, program)
    assert not can_handle(Engine.DD, properties, program)
    assert not can_handle(Engine.EXPLORATION, properties, program)


@pytest.mark.parametrize("value_type", [float, stormpy.Rational, stormpy.RationalFunction])
def test_can_handle_value_types(value_type):
    program = stormpy.parse_prism_program(get_example_path("mdp", "coin2-2.nm"))
    properties = stormpy.parse_properties('Pmin=? [F "finished"]', program)
    assert can_handle[value_type](Engine.SPARSE, properties, program) == (value_type is not stormpy.RationalFunction)
    assert can_handle[value_type](Engine.ABSTRACTION_REFINEMENT, properties, program) == (value_type is float)


@pytest.mark.parametrize("value_type", [stormpy.Interval, stormpy.RationalInterval])
def test_can_handle_interval(value_type):
    program = stormpy.parse_prism_program(get_example_path("idtmc", "die-intervals.pm"))
    properties = stormpy.parse_properties('P=? [F "one"]', program)
    assert can_handle[value_type](Engine.SPARSE, properties, program)
    # Interval models can only be built by the explicit model builder
    for engine in [Engine.HYBRID, Engine.DD, Engine.DD_SPARSE]:
        assert not can_handle[value_type](engine, properties, program)
    # Interval updates require an interval value type
    assert not can_handle[float](Engine.SPARSE, properties, program)


def test_can_handle_prism_ma():
    program = stormpy.parse_prism_program(get_example_path("ma", "stream2.ma"))
    properties = stormpy.parse_properties('Tmin=? [F "done"]', program)
    assert can_handle(Engine.SPARSE, properties, program)
    # The symbolic builder only supports Markov automata given in Jani
    assert not can_handle(Engine.HYBRID, properties, program)
    jani_model, jani_properties = program.to_jani(properties)
    assert can_handle(Engine.HYBRID, jani_properties if jani_properties else properties, jani_model)


@pytest.mark.parametrize("engine", [Engine.DD_SPARSE, Engine.EXPLORATION, Engine.ABSTRACTION_REFINEMENT, Engine.AUTOMATIC])
def test_unsupported_engines_are_rejected(engine):
    program = stormpy.parse_prism_program(get_example_path("dtmc", "die.pm"))
    properties = stormpy.parse_properties('P=? [F "one"]', program)
    with pytest.raises(StormError, match=f"The {engine} engine is not supported for building models"):
        stormpy.build_model(program, properties, engine=engine)
    model = stormpy.build_model(program, properties)
    with pytest.raises(StormError, match=f"The {engine} engine is not supported for model checking"):
        stormpy.model_checking(model, properties[0], engine=engine)
