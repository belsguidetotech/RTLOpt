"""Persistent interactive RTL Designer runner."""

import asyncio
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from academy.exchange import LocalExchangeFactory
from academy.manager import Manager

from agents.designer import DesignerAgent

# --------------------------------------------------
# Benchmark configuration
# --------------------------------------------------

RTL_PATH = "benchmarks/open_source/rtllm/counter_12/verified_counter_12.v"

SPEC_PATH = "benchmarks/open_source/rtllm/counter_12/design_description.txt"

REPORT_PATH = "reports/baselines/rtllm/counter_12/rebuilt/baseline_report.json"

OUTPUT_DIR = Path("experiments/counter_12")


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
            designer = await manager.launch(DesignerAgent())

            iteration = 0
            latest_candidate_id = None

            print("\nRTLOpt Designer")
            print("Qwen loads on the first generation.")
            print("Subsequent generations reuse the loaded model.")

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
                    result = await designer.generate_verilog(
                        rtl_path=RTL_PATH,
                        spec_path=SPEC_PATH,
                        report_path=REPORT_PATH,
                        output_dir=str(OUTPUT_DIR),
                    )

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
