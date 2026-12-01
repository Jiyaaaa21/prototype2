
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from config.settings import DATA_DIR, REPORT_DIR

from src.scenarios.multi_parameter_scenario import (
    MultiParameterScenarioEngine
)

from src.scenarios.scenario_report_generator import (
    ScenarioReportGenerator
)


def load_datasets():
    files = {
        "products": "olist_products_dataset.csv",
        "order_items": "olist_order_items_dataset.csv",
        "orders": "olist_orders_dataset.csv",
        "customers": "olist_customers_dataset.csv",
        "category_translation": "product_category_name_translation.csv"
    }

    return {
        name: pd.read_csv(DATA_DIR / filename)
        for name, filename in files.items()
    }


def validate_generated_files(paths):
    print("\nVALIDATING GENERATED FILES")

    excel_path = Path(paths["excel"])
    pdf_path = Path(paths["pdf"])

    assert excel_path.exists(), "Excel report was not generated."
    assert pdf_path.exists(), "PDF report was not generated."

    assert excel_path.stat().st_size > 0
    assert pdf_path.stat().st_size > 0

    print("Excel file exists.")
    print("PDF file exists.")

    # Validate Excel workbook structure.
    print("\nVALIDATING EXCEL WORKBOOK")

    workbook = load_workbook(
        excel_path,
        read_only=True,
        data_only=True
    )

    expected_sheets = {
        "Executive Summary",
        "Scenario Configuration",
        "KPI Comparison",
        "Product Impact",
        "Category Impact",
        "Seller Impact",
        "Customer Impact",
        "Order Impact",
        "Monthly Impact",
        "Validation",
        "Methodology & Limits"
    }

    actual_sheets = set(workbook.sheetnames)

    missing_sheets = expected_sheets - actual_sheets

    assert not missing_sheets, (
        f"Missing Excel worksheets: {missing_sheets}"
    )

    print("All 11 expected worksheets exist.")

    executive_sheet = workbook["Executive Summary"]

    # The generator no longer writes a scenario ID; check the real contract.
    summary = {
        row[0].value: row[1].value
        for row in executive_sheet.iter_rows(min_row=2, max_col=2)
        if row[0].value is not None
    }

    assert str(summary["Execution Status"]).lower() == "success", summary
    assert summary["Validation Status"] == "PASSED", summary
    assert summary["Historical Transactions Unchanged"] in (True, "True"), summary

    print("Execution and validation status validated.")

    kpi_sheet = workbook["KPI Comparison"]

    assert kpi_sheet.max_row >= 4

    print("KPI comparison data validated.")

    workbook.close()

    # Validate PDF structure.
    print("\nVALIDATING PDF REPORT")

    with open(pdf_path, "rb") as file:
        pdf_header = file.read(5)

    assert pdf_header == b"%PDF-", (
        "Generated file is not a valid PDF document."
    )

    print("PDF file signature validated.")

    print("\nGENERATED REPORT LOCATIONS")
    print(f"Excel: {excel_path.resolve()}")
    print(f"PDF:   {pdf_path.resolve()}")

    print("\nALL REPORT VALIDATION TESTS PASSED.")


def main():
    print("LOADING OLIST DATASETS")

    data = load_datasets()

    print("Datasets loaded.")

    print("\nINITIALIZING MULTI-PARAMETER SCENARIO")

    # Neutral technical parameters (not business assumptions); the scenario
    # changes product price by +5% only, as the original test did.
    baseline_parameters = {
        "product_price_adjustment": 0.0,
        "discount_rate": 0.0,
        "seller_cost_rate": 0.0,
        "commission_rate": 0.0,
        "freight_adjustment": 0.0,
    }
    scenario_parameters = dict(baseline_parameters, product_price_adjustment=0.05)

    scenario_engine = MultiParameterScenarioEngine(
        products=data["products"],
        order_items=data["order_items"],
        orders=data["orders"],
        customers=data["customers"],
        category_translation=data["category_translation"],
        baseline_parameters=baseline_parameters,
        scenario_parameters=scenario_parameters,
    )

    print("Executing scenario.")

    results = scenario_engine.run()

    print("Scenario executed.")

    print("\nGENERATING EXCEL AND PDF REPORTS")

    report_generator = ScenarioReportGenerator(
        output_dir=REPORT_DIR
    )

    generated_paths = report_generator.generate(results)

    print("Both reports generated.")

    validate_generated_files(generated_paths)


if __name__ == "__main__":
    main()
