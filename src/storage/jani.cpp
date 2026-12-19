#include "jani.h"

#include <storm/expressions/ExpressionManager.h>
#include <storm/languages/jani/JaniLocationExpander.h>
#include <storm/languages/jani/JaniScopeChanger.h>
#include <storm/languages/jani/Model.h>
#include <storm/languages/jani/traverser/InformationCollector.h>
#include <storm/languages/jani/types/AllJaniTypes.h>
#include <storm/languages/jani/visitor/JSONExporter.h>
#include <storm/logic/RewardAccumulationEliminationVisitor.h>

#include "src/helpers.h"

using namespace storm::jani;

std::string janiToString(Model const& m) {
    std::stringstream str;
    JsonExporter::toStream(m, {}, str);
    return str.str();
}

void define_jani(py::module& m) {
    py::classh<Model> md(m, "JaniModel", "A Jani Model");
    md.def(py::init<Model>(), "other_model"_a)
        .def_property_readonly("name", &Model::getName, "model name")
        .def_property_readonly("model_type", &storm::jani::Model::getModelType, "Model type")
        .def("set_model_type", &Model::setModelType, "Sets (only) the model type")
        .def_property_readonly(
            "automata", [](const Model& model) -> auto& { return model.getAutomata(); }, "get automata")
        .def_property_readonly(
            "global_variables", [](const Model& model) -> auto& { return model.getGlobalVariables(); }, "get global variables")
        .def_property_readonly(
            "constants", [](const Model& model) -> auto& { return model.getConstants(); }, "get constants")
        .def("get_constant", &Model::getConstant, "name"_a, "get constant by name")
        .def("restrict_edges", &Model::restrictEdges, "restrict model to edges given by set", py::arg("edge_set"))
        .def_property_readonly("expression_manager", &Model::getExpressionManager, "get expression manager")
        .def_property_readonly("has_undefined_constants", &Model::hasUndefinedConstants, "Flag if program has undefined constants")
        .def_property_readonly("undefined_constants_are_graph_preserving", &Model::undefinedConstantsAreGraphPreserving,
                               "Flag if the undefined constants do not change the graph structure")
        .def("__str__", &janiToString)
        .def_property("initial_states_restriction", &Model::getInitialStatesRestriction, &Model::setInitialStatesRestriction, "initial states restriction")
        .def("add_constant", &Model::addConstant, "adds constant to model", py::arg("constant"))
        .def("define_undefined_constants", &Model::defineUndefinedConstants,
             "define constants with a mapping from the corresponding expression variables to expressions", py::arg("constant_definitions"))
        .def("substitute_constants", &Model::substituteConstants, "substitute constants")
        .def("remove_constant", &Model::removeConstant, "remove a constant. Make sure the constant does not appear in the model.", "constant_name"_a)
        .def(
            "get_automaton", [](Model const& model, std::string const& name) { return model.getAutomaton(name); }, "name"_a)
        .def("get_automaton_index", &Model::getAutomatonIndex, "name"_a, "get index for automaton name")
        .def("add_automaton", &Model::addAutomaton, "automaton"_a, "add an automaton (with a unique name)")
        .def("set_standard_system_composition", &Model::setStandardSystemComposition, "sets the composition to the standard composition")
        .def("replace_automaton", &Model::replaceAutomaton, "index"_a, "new_automaton"_a, "replace automaton at index")
        .def("check_valid", &Model::checkValid, "Some basic checks to ensure validity")
        .def(
            "substitute_functions", [](Model& model) { model.substituteFunctions(); }, "substitute functions")
        .def_static("encode_automaton_and_edge_index", &Model::encodeAutomatonAndEdgeIndices, "get edge/automaton-index")
        .def_static("decode_automaton_and_edge_index", &Model::decodeAutomatonAndEdgeIndices, "get edge and automaton from edge/automaton index")
        .def("make_standard_jani_compliant", &Model::makeStandardJaniCompliant, "make standard JANI compliant")
        .def("has_standard_composition", &Model::hasStandardComposition, "is the composition the standard composition")
        .def(
            "flatten_composition",
            [](Model const& model, std::shared_ptr<storm::utility::solver::SmtSolverFactory> const& smtSolverFactory) {
                return smtSolverFactory ? model.flattenComposition(smtSolverFactory) : model.flattenComposition();
            },
            py::arg("smt_solver_factory") = py::none())
        .def("finalize", &Model::finalize, "finalizes the model. After this action, be careful changing the data structure.")
        .def("to_dot", [](Model& model) {
            std::stringstream ss;
            model.writeDotToStream(ss);
            return ss.str();
        });

    py::classh<Automaton> automaton(m, "JaniAutomaton", "A Jani Automation");
    automaton.def(py::init<std::string, storm::expressions::Variable>())
        .def_property_readonly(
            "edges", [](const Automaton& a) -> auto& { return a.getEdges(); }, "get edges")
        .def_property_readonly("name", &Automaton::getName)
        .def_property_readonly("location_variable", &Automaton::getLocationExpressionVariable)
        .def_property_readonly(
            "variables", [](Automaton& aut) -> VariableSet& { return aut.getVariables(); }, "variables of the automaton")
        .def_property_readonly("locations", [](Automaton& aut) -> auto& { return aut.getLocations(); })
        .def("add_location", &Automaton::addLocation, "location"_a, "adds a new location, returns the index")
        .def(
            "add_initial_location", [](Automaton& aut, uint64_t index) { aut.addInitialLocation(index); }, "index"_a)
        .def_property_readonly("initial_location_indices", &Automaton::getInitialLocationIndices)
        .def_property(
            "initial_states_restriction", [](Automaton& aut) { aut.getInitialStatesExpression(); }, &Automaton::setInitialStatesRestriction,
            "initial state restriction")
        .def("add_edge", &Automaton::addEdge, "edge"_a)
        .def("get_location_index", &Automaton::getLocationIndex, "name"_a);

    py::classh<Edge> edge(m, "JaniEdge", "A Jani Edge");
    edge.def(py::init<uint64_t, uint64_t, boost::optional<storm::expressions::Expression>, std::shared_ptr<TemplateEdge>,
                      std::vector<std::pair<uint64_t, storm::expressions::Expression>>>(),
             "source_location_index"_a, "action_index"_a, "rate"_a, "template_edge"_a, "destinations_with_probabilities"_a)
        .def_property_readonly("source_location_index", &Edge::getSourceLocationIndex, "index for source location")
        .def_property_readonly(
            "destinations", [](Edge const& e) -> auto& { return e.getDestinations(); }, "edge destinations")
        .def_property_readonly("action_index", &Edge::getActionIndex, "action index")
        .def_property_readonly("template_edge", &Edge::getTemplateEdge, "template edge")
        .def_property_readonly("rate", &Edge::getOptionalRate, "edge rate")
        .def_property_readonly("nr_destinations", &Edge::getNumberOfDestinations, "nr edge destinations")
        .def_property_readonly("guard", &Edge::getGuard, "edge guard")
        .def_property("color", &Edge::getColor, &Edge::setColor, "color for the edge")
        .def("substitute", &Edge::substitute, py::arg("mapping"), py::arg("substitute_transcendental_numbers"))
        .def("has_silent_action", &Edge::hasSilentAction, "Is the edge labelled with the silent action");

    py::classh<TemplateEdge> templateEdge(m, "JaniTemplateEdge", "Template edge, internal data structure for edges");
    templateEdge.def(py::init<storm::expressions::Expression>())
        .def_property_readonly("assignments", [](TemplateEdge& te) -> auto& { return te.getAssignments(); })
        .def_property("guard", &TemplateEdge::getGuard, &TemplateEdge::setGuard)
        .def_property_readonly("destinations", [](TemplateEdge& te) -> auto& { return te.getDestinations(); })
        .def("add_destination", &TemplateEdge::addDestination);

    py::classh<EdgeDestination> edgeDestination(m, "JaniEdgeDestination", "Destination in Jani");
    edgeDestination.def_property_readonly("target_location_index", &EdgeDestination::getLocationIndex)
        .def_property_readonly("probability", &EdgeDestination::getProbability)
        .def_property_readonly("assignments", &EdgeDestination::getOrderedAssignments);

    py::classh<TemplateEdgeDestination> templateEdgeDestination(m, "JaniTemplateEdgeDestination",
                                                                "Template edge destination, internal data structure for edge destinations");
    templateEdgeDestination.def(py::init<OrderedAssignments>(), "ordered_assignments"_a)
        .def_property_readonly("assignments", [](TemplateEdgeDestination& ted) -> auto& { return ted.getOrderedAssignments(); });

    py::classh<OrderedAssignments> orderedAssignments(m, "JaniOrderedAssignments", "Set of assignments");
    orderedAssignments
        .def(
            "__iter__", [](OrderedAssignments& v) { return py::make_iterator(v.begin(), v.end()); },
            py::keep_alive<0, 1>()) /* Keep vector alive while iterator is used */
        .def(py::init<std::vector<Assignment> const&>(), "assignments")
        .def("__str__", &streamToString<OrderedAssignments>)
        .def("clone", &OrderedAssignments::clone, "clone assignments (performs a deep copy)")
        .def("substitute", &OrderedAssignments::substitute, "substitute in rhs according to given substitution map", "substitution_map"_a,
             "substitute_transcendental_numbers"_a)
        .def(
            "add", [](OrderedAssignments& oa, Assignment const& newAssignment, bool addToExisting) { return oa.add(newAssignment, addToExisting); },
            "new_assignment"_a, "add_to_existing"_a = false);

    py::classh<Assignment> assignment(m, "JaniAssignment", "Jani Assignment");
    assignment.def(py::init<Variable const&, storm::expressions::Expression const&, int64_t>(), "lhs"_a, "rhs"_a, "lvl"_a = 0)
        .def("__str__", &streamToString<Assignment>)
        .def_property("expression", &Assignment::getAssignedExpression, &Assignment::setAssignedExpression)
        .def_property_readonly("variable", &Assignment::getVariable, "variable that is assigned to, if any");

    py::classh<Location> location(m, "JaniLocation", "A Location in JANI");
    location.def(py::init<std::string const&, OrderedAssignments const&>(), "name"_a, "assignments"_a)
        .def_property_readonly("name", &Location::getName, "name of the location")
        .def_property_readonly("assignments", [](Location& loc) -> auto& { return loc.getAssignments(); }, "location assignments");

    py::classh<VariableSet> variableSet(m, "JaniVariableSet", "Jani Set of Variables");
    variableSet.def(py::init<>())
        .def(
            "__iter__", [](VariableSet& v) { return py::make_iterator(v.begin(), v.end()); }, py::keep_alive<0, 1>())
        .def("add_variable", [](VariableSet& vs, Variable& v) -> void { vs.addVariable(v); })
        .def("empty", &VariableSet::empty, "is there a variable in the set?")
        .def(
            "get_variable_by_name", [](VariableSet& v, std::string const& name) -> auto& { return v.getVariable(name); },
            py::return_value_policy::reference_internal)
        .def(
            "get_variable_by_expr_variable", [](VariableSet& v, storm::expressions::Variable const& var) -> auto& { return v.getVariable(var); },
            py::return_value_policy::reference_internal)
        .def("erase_variable", &VariableSet::eraseVariable, "variable");

    py::classh<JaniType> janiType(m, "JaniType", "A Variable Type in JANI");
    janiType.def_property_readonly("is_array_type", &JaniType::isArrayType)
        .def_property_readonly("is_bounded_type", &JaniType::isBoundedType)
        .def_property_readonly("is_clock_type", &JaniType::isClockType)
        .def_property_readonly("is_basic_type", &JaniType::isBasicType)
        .def_property_readonly("is_continuous_type", &JaniType::isContinuousType)
        .def("__str__", &JaniType::getStringRepresentation);
    py::classh<BasicType> basicType(m, "BasicType", "A basic type in JANI", janiType);
    basicType.def_property_readonly("inner_type", &BasicType::get, "the inner type");
    py::classh<BoundedType> boundedType(m, "BoundedType", "A bounded type in JANI", janiType);
    boundedType.def_property_readonly("base_type", &BoundedType::getBaseType, "the base type")
        .def_property_readonly(
            "lower_bound", [](const BoundedType& tp) -> storm::expressions::Expression const& { return tp.getLowerBound(); }, "the lower bound")
        .def_property_readonly(
            "upper_bound", [](const BoundedType& tp) -> storm::expressions::Expression const& { return tp.getUpperBound(); }, "the upper bound");
    py::classh<ClockType> clockType(m, "ClockType", "A clock type in JANI", janiType);
    py::classh<ArrayType> arrayType(m, "ArrayType", "An array type in JANI", janiType);
    arrayType.def_property_readonly("base_type", [](const ArrayType& tp) -> JaniType const& { return tp.getBaseType(); }, "the base type");
    py::classh<ContinuousType> continuousType(m, "ContinuousType", "A continuous type in JANI", janiType);

    py::classh<Variable> variable(m, "JaniVariable", "A Variable in JANI");
    variable.def_property_readonly("name", &Variable::getName, "name of constant")
        .def_property_readonly(
            "type", [](Variable& v) -> JaniType const& { return v.getType(); }, "type of the variable")
        .def_property_readonly("expression_variable", &Variable::getExpressionVariable, "expression variable for this variable")
        .def_property_readonly("init_expression", &Variable::getInitExpression)
        .def_property_readonly("is_transient", &Variable::isTransient);

    py::classh<Constant> constant(m, "JaniConstant", "A Constant in JANI");
    constant.def(py::init<std::string, storm::expressions::Variable>())
        .def_property_readonly("defined", &Constant::isDefined, "is constant defined by some expression")
        .def_property_readonly("name", &Constant::getName, "name of constant")
        .def_property_readonly("type", &Constant::getType, "type of constant")
        .def_property_readonly("expression_variable", &Constant::getExpressionVariable, "expression variable for this constant")
        .def_property_readonly("has_constraint", &Constant::hasConstraint, "is there a constraint on the possible values of the constant")
        .def_property(
            "constraint_expression",
            [](Constant const& c) -> std::optional<storm::expressions::Expression> {
                if (c.hasConstraint()) {
                    return c.getConstraintExpression();
                }
                return std::nullopt;
            },
            &Constant::setConstraintExpression,
            "expression constraining the possible values of the constant (e.g., the bounds of a bounded type), or None if there is no constraint");

    using RewardVisitor = storm::logic::RewardAccumulationEliminationVisitor;
    py::classh<RewardVisitor>(m, "RewardAccumulationEliminationVisitor", "Eliminate reward accumulations from formulas and properties")
        .def(py::init<Model const&>(), py::arg("model"), py::keep_alive<1, 2>())
        .def("eliminate_reward_accumulations", py::overload_cast<storm::logic::Formula const&>(&RewardVisitor::eliminateRewardAccumulations, py::const_),
             py::arg("formula"))
        .def(
            "eliminate_reward_accumulations",
            [](RewardVisitor const& visitor, std::vector<Property> properties) {
                visitor.eliminateRewardAccumulations(properties);
                return properties;
            },
            py::arg("properties"), "Return the properties updated by Storm's in-place visitor");

    py::classh<InformationObject> informationObject(m, "JaniInformationObject", "An object holding information about a JANI model");
    informationObject.def_readwrite("model_type", &InformationObject::modelType)
        .def_readwrite("nr_automata", &InformationObject::nrAutomata)
        .def_readwrite("nr_edges", &InformationObject::nrEdges)
        .def_readwrite("nr_variables", &InformationObject::nrVariables)
        .def_readwrite("state_domain_size", &InformationObject::stateDomainSize)
        .def_readwrite("avg_var_domain_size", &InformationObject::avgVarDomainSize);

    m.def("collect_model_information", &storm::jani::collectModelInformation, py::arg("model"), "Collect structural model information");

    py::classh<JsonExporter>(m, "JsonExporter", "Export JANI models to JSON")
        .def_static("to_file", &JsonExporter::toFile, py::arg("model"), py::arg("properties"), py::arg("filepath"), py::arg("check_valid") = true,
                    py::arg("compact") = false, "Write a JANI model and properties to a file");
}

void define_jani_transformers(py::module& m) {
    py::classh<JaniLocationExpander>(m, "JaniLocationExpander", "A transformer for Jani expanding variables into locations")
        .def(py::init<Model const&>(), py::arg("model"), py::keep_alive<1, 2>())
        .def("transform", &JaniLocationExpander::transform, py::arg("automaton_name"), py::arg("variable_name"));

    py::classh<JaniScopeChanger>(m, "JaniScopeChanger", "A transformer for Jani changing variables from local to global and vice versa")
        .def(py::init<>())
        .def(
            "make_variables_local",
            [](JaniScopeChanger const& sc, Model& model, std::optional<std::vector<Property>> const& props) {
                if (props) {
                    sc.makeVariablesLocal(model, *props);
                } else {
                    sc.makeVariablesLocal(model);
                }
            },
            py::arg("model"), py::arg("properties") = std::nullopt);
}
