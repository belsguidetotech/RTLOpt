"""Persistent interactive RTL Designer runner."""

import asyncio
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from agents.context import load_design_context
from agents.inference.policy import InferencePolicy, load_inference_policy

# --------------------------------------------------
# Benchmark configuration
# --------------------------------------------------

CONFIG_PATH = Path(__file__).with_name("config.yaml")


def _token_budget(env_name: str, default: int) -> int:
    """Parse bounded token budgets; fail before starting a costly inference call."""
    raw = os.environ.get(env_name, str(default))
    if not raw.isdecimal() or not 128 <= int(raw) <= 65536:
        raise ValueError(f"{env_name} must be an integer between 128 and 65536")
    return int(raw)


def load_configured_inference_policy(provider: str) -> InferencePolicy | None:
    """Opt into a validated retry profile without changing legacy token defaults."""
    profile = os.environ.get("RTLOPT_INFERENCE_POLICY")
    if profile is None:
        return None
    if provider not in {"vllm", "openai_compatible"}:
        raise ValueError(f"Unsupported Designer provider: {provider}")
    policy = load_inference_policy(profile)
    for stage, variable in {
        "rtl_generation": "RTLOPT_LLM_MAX_TOKENS",
        "hypothesis": "RTLOPT_LLM_HYPOTHESIS_MAX_TOKENS",
        "rtl_repair": "RTLOPT_LLM_REPAIR_MAX_TOKENS",
    }.items():
        if variable in os.environ:
            policy = policy.override_initial(stage, _token_budget(variable, 2048))
    return policy


def load_designer_kwargs() -> dict:
    """Load YAML defaults with explicit environment overrides; never read keys into logs."""
    config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    designer = config["designer"]
    provider = os.environ.get("RTLOPT_DESIGNER_PROVIDER", designer["provider"])
    if provider not in {"vllm", "openai_compatible"}:
        raise ValueError(f"Unsupported Designer provider: {provider}")
    model = os.environ.get("RTLOPT_LLM_MODEL", designer["model"])
    settings = designer["model_settings"]
    generation = designer["generation"]
    # One project-wide output budget. The hypothesis budget may override it
    # for efficiency without changing RTL generation or repair budgets.
    global_max_tokens = _token_budget("RTLOPT_LLM_MAX_TOKENS", generation["max_tokens"])
    # Research trials must not silently reuse config.yaml's seed=0.
    raw_seed = os.environ.get("RTLOPT_LLM_SEED", str(generation["seed"]))
    if not raw_seed.isdecimal() or not 0 <= int(raw_seed) < 2**32:
        raise ValueError("RTLOPT_LLM_SEED must be a non-negative 32-bit integer")
    kwargs = {
        "provider": provider,
        "model": model,
        "max_model_len": settings["max_model_len"],
        "gpu_memory_utilization": settings["gpu_memory_utilization"],
        "temperature": generation["temperature"],
        "max_tokens": global_max_tokens,
        "hypothesis_max_tokens": _token_budget(
            "RTLOPT_LLM_HYPOTHESIS_MAX_TOKENS", global_max_tokens
        ),
        "model_revision": (
            settings["revision"]
            if provider == "vllm"
            else os.environ.get("RTLOPT_LLM_MODEL_REVISION")
        ),
        "seed": int(raw_seed),
    }
    inference_policy = load_configured_inference_policy(provider)
    if inference_policy is not None:
        kwargs.update(
            inference_policy=inference_policy,
            max_tokens=inference_policy.budgets_for("rtl_generation")[0],
            hypothesis_max_tokens=inference_policy.budgets_for("hypothesis")[0],
        )
    if provider == "openai_compatible":
        send_seed = os.environ.get("RTLOPT_LLM_SEND_SEED", "1")
        if send_seed not in {"0", "1"}:
            raise ValueError("RTLOPT_LLM_SEND_SEED must be 0 or 1")
        endpoint = os.environ.get("RTLOPT_LLM_BASE_URL")
        if not endpoint:
            raise ValueError("Set RTLOPT_LLM_BASE_URL to the concrete /v1 API endpoint")
        kwargs.update(
            base_url=endpoint,
            api_key_env="RTLOPT_LLM_API_KEY",
            openrouter_provider=os.environ.get("RTLOPT_OPENROUTER_PROVIDER"),
            api_timeout_seconds=float(os.environ.get("RTLOPT_LLM_TIMEOUT", "180")),
            send_seed=send_seed == "1",
        )
        # Validate routing security and endpoint at configuration load time.
        from agents.inference.client import ChatSettings

        ChatSettings(
            model=model,
            base_url=endpoint,
            openrouter_provider=kwargs["openrouter_provider"],
            temperature=kwargs["temperature"],
            seed=kwargs["seed"],
            timeout_seconds=kwargs["api_timeout_seconds"],
            send_seed=kwargs["send_seed"],
        )
    return kwargs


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
    from academy.exchange import LocalExchangeFactory
    from academy.manager import Manager

    from agents.designer import DesignerAgent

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
            print("Configured Designer backend:", load_designer_kwargs()["provider"])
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

                    if result.get("status") == "INFERENCE_FAILED":
                        print(
                            f"Inference failed: {result['candidate_id']}, "
                            f"stage={result['stage']}, reason={result['error_code']}"
                        )
                        continue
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
