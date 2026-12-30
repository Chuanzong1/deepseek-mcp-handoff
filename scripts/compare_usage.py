"""Manual allowance snapshots + DeepSeek metadata; no auth/key access."""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('begin', 'end'):
        command = commands.add_parser(name)
        command.add_argument('--pair', required=True)
        command.add_argument('--mode', choices=['alone', 'collab'], required=True)
        command.add_argument('--used', type=float, required=True, help='Five-hour USED percent, not remaining.')
        command.add_argument('--reset', required=True, help='Same reset timestamp at begin/end.')
        if name == 'begin':
            command.add_argument('--model', required=True)
            command.add_argument('--effort', required=True)
        else:
            command.add_argument('--passed', choices=['yes', 'no'], required=True)
            command.add_argument('--rework', type=int, default=0)
    report = commands.add_parser('report')
    report.add_argument('--pair', required=True)
    args = parser.parse_args(argv)
    if not args.pair or len(args.pair) > 60 or not all(c.isalnum() or c in '-_.' for c in args.pair):
        parser.error('pair must be a short label of letters, digits, dot, underscore or dash.')
    path = DATA / 'experiments.json'
    trials = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    now = datetime.now(timezone.utc).isoformat()
    if args.command == 'report':
        rows = [trials.get(args.pair + '-' + mode) for mode in ('alone', 'collab')]
        if any(not row or 'ended_utc' not in row for row in rows):
            parser.error('Complete both alone and collab trials first.')
        alone, collab = rows
        print('mode | allowance percentage points | minutes | passed | rework')
        for mode, row in zip(('alone', 'collab'), rows):
            print(f"{mode} | {row['delta']:.3f} | {row['minutes']:.1f} | {row['passed']} | {row['rework']}")
        comparable = alone['passed'] == collab['passed'] == 'yes' and all(
            alone[key] == collab[key] for key in ('model', 'effort'))
        if comparable and alone['delta'] > 0:
            print(f"Estimated allowance saving: {(1 - collab['delta']/alone['delta'])*100:.1f}%")
        else:
            print('Saving not calculated: require matching model/effort, passing acceptance and nonzero baseline.')
        usage_path = DATA / 'usage.jsonl'
        usage = []
        if usage_path.exists():
            for line in usage_path.read_text(encoding='utf-8').splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get('experiment_id') == args.pair + '-collab' and collab['started_utc'] <= row.get('started_utc', '') <= collab['ended_utc']:
                    usage.append(row)
        print('DeepSeek logged attempts: ' + str(sum(r.get('completion_attempts', 0) for r in usage)))
        print('DeepSeek input/output tokens: ' + str(sum(r.get('prompt_tokens', 0) for r in usage)) + '/' + str(sum(r.get('completion_tokens', 0) for r in usage)))
        print(f"DeepSeek peak-rate estimate USD: {sum(r.get('estimated_usd_peak', 0) for r in usage):.6f}")
        if any(r.get('completion_attempts') and 'prompt_tokens' not in r for r in usage):
            print('Some attempts have unknown billed usage; estimate is incomplete.')
        print('Account-wide coarse measurement; avoid other activity, resets and unequal acceptance.')
        return
    if not math.isfinite(args.used) or not 0 <= args.used <= 100:
        parser.error('used must be between 0 and 100.')
    run_id = args.pair + '-' + args.mode
    if args.command == 'begin':
        if run_id in trials:
            parser.error('Trial exists; choose a new pair ID instead of overwriting.')
        trials[run_id] = {'started_utc': now, 'start_used': args.used, 'reset': args.reset,
                          'model': args.model, 'effort': args.effort}
        print('Run ID (use as MCP experiment_id for collaboration): ' + run_id)
    else:
        row = trials.get(run_id)
        if not row or 'ended_utc' in row:
            parser.error('Trial must be started and not already finished.')
        if row['reset'] != args.reset or args.used < row['start_used']:
            parser.error('Allowance window changed; use a new trial ID.')
        if args.rework < 0:
            parser.error('rework cannot be negative.')
        minutes = (datetime.fromisoformat(now) - datetime.fromisoformat(row['started_utc'])).total_seconds()/60
        row.update(ended_utc=now, end_used=args.used, delta=args.used-row['start_used'],
                   minutes=round(minutes, 3), passed=args.passed, rework=args.rework)
        print(f"Recorded {run_id}: {row['delta']:.3f} allowance percentage points.")
    DATA.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(trials, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
