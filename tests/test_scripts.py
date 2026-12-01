"""
pytest entry points for the script-style tests in scripts/.
Each script runs in its own process (they build large in-memory datasets).
Run fast ones:  pytest -m "not slow"      Run everything:  pytest
"""
import pytest

pytestmark = pytest.mark.needs_data

SCRIPTS = [
    pytest.param("test_all_components.py", 900, marks=[pytest.mark.slow], id="test_all_components"),
    pytest.param("test_base_component.py", 120, id="test_base_component"),
    pytest.param("test_customer_component.py", 900, marks=[pytest.mark.slow], id="test_customer_component"),
    pytest.param("test_customer_management.py", 120, id="test_customer_management"),
    pytest.param("test_customer_monthly_state.py", 120, id="test_customer_monthly_state"),
    pytest.param("test_delivery_component.py", 900, marks=[pytest.mark.slow], id="test_delivery_component"),
    pytest.param("test_delivery_customer_experience.py", 120, id="test_delivery_customer_experience"),
    pytest.param("test_demand_response.py", 120, id="test_demand_response"),
    pytest.param("test_dependency_manager.py", 120, id="test_dependency_manager"),
    pytest.param("test_dynamic_plant.py", 120, id="test_dynamic_plant"),
    pytest.param("test_dynamic_twin.py", 900, marks=[pytest.mark.slow], id="test_dynamic_twin"),
    pytest.param("test_effect_propagation.py", 120, id="test_effect_propagation"),
    pytest.param("test_impact_calculator.py", 120, id="test_impact_calculator"),
    pytest.param("test_monthly_replay_failure_recovery.py", 900, marks=[pytest.mark.slow], id="test_monthly_replay_failure_recovery"),
    pytest.param("test_monthly_replay_integration.py", 900, marks=[pytest.mark.slow], id="test_monthly_replay_integration"),
    pytest.param("test_monthly_state_aligner.py", 120, id="test_monthly_state_aligner"),
    pytest.param("test_monthly_state_alignment_integration.py", 900, marks=[pytest.mark.slow], id="test_monthly_state_alignment_integration"),
    pytest.param("test_monthly_state_audit.py", 900, marks=[pytest.mark.slow], id="test_monthly_state_audit"),
    pytest.param("test_monthly_state_payload_builder.py", 120, id="test_monthly_state_payload_builder"),
    pytest.param("test_multi_parameter_olist.py", 120, id="test_multi_parameter_olist"),
    pytest.param("test_multi_parameter_scenario.py", 120, id="test_multi_parameter_scenario"),
    pytest.param("test_order_sales_component.py", 900, marks=[pytest.mark.slow], id="test_order_sales_component"),
    pytest.param("test_order_sales_management.py", 120, id="test_order_sales_management"),
    pytest.param("test_overview_metrics.py", 120, id="test_overview_metrics"),
    pytest.param("test_payment_component.py", 900, marks=[pytest.mark.slow], id="test_payment_component"),
    pytest.param("test_payment_revenue_management.py", 120, id="test_payment_revenue_management"),
    pytest.param("test_product_analysis.py", 120, id="test_product_analysis"),
    pytest.param("test_product_component.py", 120, id="test_product_component"),
    pytest.param("test_product_focus.py", 120, id="test_product_focus"),
    pytest.param("test_product_management.py", 120, id="test_product_management"),
    pytest.param("test_product_monthly_state.py", 120, id="test_product_monthly_state"),
    pytest.param("test_product_price_impact_integration.py", 120, id="test_product_price_impact_integration"),
    pytest.param("test_product_price_scenario.py", 120, id="test_product_price_scenario"),
    pytest.param("test_real_simulation.py", 900, marks=[pytest.mark.slow], id="test_real_simulation"),
    pytest.param("test_relationship_manager.py", 120, id="test_relationship_manager"),
    pytest.param("test_scenario_definition.py", 120, id="test_scenario_definition"),
    pytest.param("test_scenario_execution_engine.py", 120, id="test_scenario_execution_engine"),
    pytest.param("test_scenario_orchestration.py", 900, marks=[pytest.mark.slow], id="test_scenario_orchestration"),
    pytest.param("test_scenario_orchestrator.py", 900, marks=[pytest.mark.slow], id="test_scenario_orchestrator"),
    pytest.param("test_scenario_report_generator.py", 900, marks=[pytest.mark.slow], id="test_scenario_report_generator"),
    pytest.param("test_seller_component.py", 120, id="test_seller_component"),
    pytest.param("test_seller_component_integrity.py", 120, id="test_seller_component_integrity"),
    pytest.param("test_seller_management.py", 120, id="test_seller_management"),
    pytest.param("test_seller_monthly_state.py", 120, id="test_seller_monthly_state"),
    pytest.param("test_seller_scenario_engine.py", 120, id="test_seller_scenario_engine"),
    pytest.param("test_simulation_engine.py", 120, id="test_simulation_engine"),
    pytest.param("test_state_manager.py", 120, id="test_state_manager"),
    pytest.param("test_state_manager_monthly_update.py", 120, id="test_state_manager_monthly_update"),
    pytest.param("test_time_manager.py", 120, id="test_time_manager"),
]


@pytest.mark.parametrize("script,timeout", SCRIPTS)
def test_script(run_script, script, timeout):
    run_script(script, timeout)
