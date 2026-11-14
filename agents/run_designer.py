"""Persistent interactive RTL Designer runner."""

import asyncio
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml
from academy.exchange import LocalExchangeFactory
from academy.manager import Manager

from agents.context import load_design_context
from agents.designer import DesignerAgent

# --------------------------------------------------
# Benchmark configuration
# --------------------------------------------------

CONFIG_PATH = Path(__file__).with_name("config.yaml")


def load_designer_kwargs() -> dict:
    """Load Designer initialization settings from YAML."""

    config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))

    designer = config["designer"]

    return {
        "model": designer["model"],
        "provider": designer["provider"],
        "base_url": designer.get("api", {}).get("base_url"),
        "api_key_env": designer.get("api", {}).get("key_env", "OPENAI_API_KEY"),
        "max_model_len": designer["model_settings"]["max_model_len"],
        "gpu_memory_utilization": designer["model_settings"]["gpu_memory_utilization"],
        "temperature": designer["generation"]["temperature"],
        "max_tokens": designer["generation"]["max_tokens"],
        "model_revision": designer["model_settings"]["revision"],
        "seed": designer["generation"]["seed"],
    }


MANIFEST_PATH = Path("benchmarks/open_source/rtllm/counter_12/design.toml")

REPORT_PATH = Path("reports/baselines/rtllm/counter_12/rebuilt/baseline_report.json")

OUTPUT_DIR = Path("experiments/counter_12")


def load_designer_inputs() -> dict[str, str]:
    """Resolve Designer inputs from validated DesignContext."""

    context = load_design_context(
        manifest_path=MANIFEST_PATH,
        baseline_report_path=REPORT_PATH,
    )

    if len(context.golden_rtl_files) != 1:
        raise ValueError("Designer currently requires exactly one reference RTL file")

    if context.specification is None:
        raise ValueError(f"Design {context.design_id} has no specification")

    return {
        "rtl_path": context.golden_rtl_files[0].path,
        "spec_path": context.specification.path,
        "report_path": context.baseline_report.path,
        "output_dir": str(OUTPUT_DIR.resolve()),
    }


# --------------------------------------------------
# Interactive commands
# --------------------------------------------------


def show_help() -> None:
    """Display supported commands."""

    print("\nAvailable commands:")
    print("  Enter       Generate a new RTL candidate")
    print("  show        Display the latest candidate")
    print("  show <id>   Display a candidate by ID")
    print("  help        Show available commands")
    print("  q           Quit and release the model")


def show_candidate(candidate_id: str) -> None:
    """Display a previously generated RTL candidate."""

    if not re.fullmatch(r"[0-9a-f]{12}", candidate_id):
        print("Invalid candidate ID.")
        return

    candidate_path = OUTPUT_DIR / candidate_id / "candidate.v"

    if not candidate_path.is_file():
        print(f"Candidate not found: {candidate_path}")
        return

    print(f"\n--- {candidate_path} ---\n")
    print(candidate_path.read_text(encoding="utf-8"))
    print("\n--- End of candidate ---")


# --------------------------------------------------
# Academy Designer runtime
# --------------------------------------------------


async def main() -> None:
    """Launch and interact with one persistent Designer."""

    with ThreadPoolExecutor() as executor:
        async with await Manager.from_exchange_factory(
            factory=LocalExchangeFactory(),
            executors=executor,
        ) as manager:
            # Launch one Academy Designer instance.
            designer = await manager.launch(DesignerAgent(**load_designer_kwargs()))

            designer_inputs = load_designer_inputs()

            iteration = 0
            latest_candidate_id = None

            print("\nRTLOpt Designer")
            print("Backend:", load_designer_kwargs()["provider"])
            print("Model:", load_designer_kwargs()["model"])

            show_help()

            while True:
                # --------------------------------------
                # Read command
                # --------------------------------------

                try:
                    command = await asyncio.to_thread(
                        input,
                        "\nDesigner> ",
                    )

                except EOFError:
                    print("\nExiting Designer.")
                    break

                except KeyboardInterrupt:
                    print("\nExiting Designer.")
                    break

                command = command.strip()

                # --------------------------------------
                # Exit
                # --------------------------------------

                if command.lower() in {"q", "quit", "exit"}:
                    break

                # --------------------------------------
                # Help
                # --------------------------------------

                if command.lower() == "help":
                    show_help()
                    continue

                # --------------------------------------
                # Show latest candidate
                # --------------------------------------

                if command.lower() == "show":
                    if latest_candidate_id is None:
                        print("No candidate generated in this session.")
                    else:
                        show_candidate(latest_candidate_id)

                    continue

                # --------------------------------------
                # Show candidate by ID
                # --------------------------------------

                if command.lower().startswith("show "):
                    candidate_id = command.split(maxsplit=1)[1].strip()
                    show_candidate(candidate_id)
                    continue

                # --------------------------------------
                # Reject unknown commands
                # --------------------------------------

                if command:
                    print(f"Unknown command: {command}")
                    show_help()
                    continue

                # --------------------------------------
                # Generate candidate
                # --------------------------------------

                iteration += 1

                print(f"\nGenerating candidate {iteration}...")

                try:
                    result = await designer.generate_verilog(**designer_inputs)

                    latest_candidate_id = result["candidate_id"]

                    # ----------------------------------
                    # Report generation results
                    # ----------------------------------

                    print("\nGeneration completed.")

                    print("Candidate:", result["candidate_id"])
                    print("Model:", result["model"])
                    print("Status:", result["status"])
                    print("RTL:", result["rtl_path"])
                    print("Hypothesis:", result["hypothesis"])

                    print(
                        "Preflight:",
                        result.get("preflight_status", "NOT_REPORTED"),
                    )

                    print(
                        "Repair attempts:",
                        result.get("repair_count", 0),
                    )

                    errors = result.get("validation_errors", [])

                    if errors:
                        print("\nValidation errors:")

                        for error in errors:
                            print(f"  - {error}")

                    # Always display generated RTL.
                    show_candidate(latest_candidate_id)

                except Exception as exc:
                    print(f"\nDesigner failed: {type(exc).__name__}: {exc}")

            print("\nClosing Designer and releasing resources.")


if __name__ == "__main__":
    asyncio.run(main())
