from __future__ import annotations

import argparse

from app.graph import ShoppingAssistant


from pathlib import Path

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Student scaffold CLI.")
    parser.add_argument("--question", help="Run one question through the graph.")
    parser.add_argument("--test-file", default="data/test.json")
    parser.add_argument("--trace-file", default=None)
    parser.add_argument("--batch", action="store_true")
    return parser


import sys

def main() -> None:
    sys.stdout.reconfigure(encoding='utf-8')
    args = build_parser().parse_args()
    assistant = ShoppingAssistant()

    if args.batch:
        test_file = Path(args.test_file)
        output_dir = assistant.settings.traces_dir
        print(f"Running batch tests from {test_file}...")
        summary = assistant.run_batch(test_file=test_file, output_dir=output_dir)
        print("\n=== BATCH SUMMARY ===")
        print(f"Total Cases: {summary['total_cases']}")
        print(f"Correct Routes: {summary['correct_routes']} ({summary['route_accuracy']:.2%})")
        print(f"Correct Statuses: {summary['correct_statuses']} ({summary['status_accuracy']:.2%})")
        print(f"Traces saved to: {output_dir}")
        print("=====================")
    elif args.question:
        trace_file = Path(args.trace_file) if args.trace_file else None
        print(f"Running question: {args.question}")
        res = assistant.ask(args.question, trace_file=trace_file)
        print("\n=== FINAL ANSWER ===")
        print(res.get("final_answer", ""))
        print("====================")
        if trace_file:
            print(f"Trace saved to: {trace_file}")
    else:
        print("Please provide either --question or --batch. Use --help for usage details.")


if __name__ == "__main__":
    main()

