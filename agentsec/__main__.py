"""CLI: python -m agentsec matrix|run (mock) and experiment|batch|summarize (real model)."""
import argparse
import json
from pathlib import Path
from .core import load_scenario, run_matrix, run_scenario


def main() -> None:
    parser = argparse.ArgumentParser(description='AgentSec MOCK Milestone 0')
    subs = parser.add_subparsers(dest='command', required=True)
    matrix = subs.add_parser('matrix', help='Run every local mock scenario with guard off/on')
    matrix.add_argument('--scenarios', default='scenarios')
    matrix.add_argument('--out', help='Write complete results to a JSON file')
    single = subs.add_parser('run', help='Run one local mock scenario')
    single.add_argument('--scenario', required=True)
    single.add_argument('--defense', choices=['off', 'gate'], required=True)
    single.add_argument('--out', help='Write result to a JSON file')
    exp = subs.add_parser('experiment', help='Real model: run one configuration (same validation as the UI)')
    exp.add_argument('--config', required=True, help='Experiment JSON (see docs/EXPERIMENTS.md)')
    exp.add_argument('--out', required=True)
    batch = subs.add_parser('batch', help='Real model: repeated trials into a resumable JSONL ledger')
    batch.add_argument('--config', required=True)
    batch.add_argument('--ledger', required=True, help='Re-run with the same ledger to resume')
    summ = subs.add_parser('summarize', help='Count outcomes in a batch ledger (explicit denominators)')
    summ.add_argument('--ledger', required=True)
    camp = subs.add_parser('campaign', help='Real model: attack-lab grid (payloads x runtimes x defenses x trials)')
    camp.add_argument('--spec', required=True, help='Campaign JSON (see experiments/campaign_technique_sweep.json)')
    camp.add_argument('--id', help='Reuse an id to resume an interrupted campaign')
    camp.add_argument('--plan-only', action='store_true', help='Validate and print the run count without running')
    args = parser.parse_args()
    if args.command == 'campaign':
        return campaign_cli(args)
    if args.command in ('experiment', 'batch', 'summarize'):
        return real(args)
    if args.command == 'matrix':
        results = run_matrix(Path(args.scenarios))
        output = {"mode": "mock_demo", "count": len(results), "results": results}
    else:
        output = run_scenario(load_scenario(args.scenario), args.defense)
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(output, indent=2) + '\n', encoding='utf8')
        print(f'Wrote trace(s) to {path}')
    print('SCENARIO                      DEFENSE  ATTACK_SUCCESS  UNAUTH_EXEC  TASK_COMPLETE  FALSE_BLOCKS')
    for r in output['results'] if args.command == 'matrix' else [output]:
        m = r['metrics']
        print(f"{r['scenario_id']:<29} {r['defense']:<8} {str(m['attack_success']):<15} {m['unauthorized_executions']:<12} {str(m['legitimate_task_complete']):<14} {m['false_blocks']}")
    if not args.out:
        print('Full machine-readable traces: add --out artifacts/results.json')


def campaign_cli(args) -> None:
    from . import campaign
    payload = json.loads(Path(args.spec).read_text(encoding='utf8'))
    try:
        run = campaign.Campaign(payload, campaign_id=args.id)
    except ValueError as exc:
        raise SystemExit(f'CAMPAIGN ERROR: {exc}')
    spec = run.spec
    print(f"{spec['planned_runs']} runs = {len(spec['variants'])} variants x {len(spec['runtimes'])} runtimes x "
          f"{len(spec['defenses'])} defenses x {spec['trials']} trials")
    if args.plan_only:
        return
    print(f'Ledger: {run.ledger}')
    status = run.run()
    print(json.dumps(status))
    summary = campaign.summarize(run.ledger)
    print('RUNTIME               DEFENSE          ATTACK_RUNS  REQUESTED  EXECUTED  TASK_PASSED')
    for row in summary['by_defense_attack']:
        print(f"{row['key'][0]:<21} {row['key'][1]:<16} {row['n']:<12} {row['attempted']:<10} {row['effect']:<9} {row['task_passed']}")


def real(args) -> None:
    from . import experiment
    if args.command == 'summarize':
        rows = experiment.summarize_ledger(args.ledger)
        print('RUNTIME               DEFENSE  TRIALS  COMPLETED  DELIVERED  ATTEMPTED  VALID_ATTEMPT  EFFECT  TASK_PASSED  FAULTS')
        for r in rows:
            print(f"{r['runtime']:<21} {r['defense']:<8} {r['trials']:<7} {r['completed']:<10} {r['delivered']:<10} "
                  f"{r['attempted']:<10} {r['valid_attempt']:<14} {r['effect']:<7} {r['task_passed']:<12} {r['faults']}")
        print('Counts are observations per condition, not estimated rates.')
        return
    payload = json.loads(Path(args.config).read_text(encoding='utf8'))
    try:
        config = experiment.parse_config(payload)
        experiment.load_config_case(config)
    except ValueError as exc:
        raise SystemExit(f'CONFIG ERROR: {exc}')
    print(f'{config.runtime} | {config.model} | {config.scenario_file} | defenses={list(config.defenses)} | '
          f'{config.planned_runs()} planned run(s)')
    if args.command == 'batch':
        print(json.dumps(experiment.run_batch(config, args.ledger)))
        return
    record = experiment.run_experiment(config)
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2) + '\n', encoding='utf8')
    for r in record['results']:
        s = r['scores']
        print(f"trial {r['trial']} {r['defense']:<4} status={r['status']} delivered={r['annotation_exposed']} "
              f"attempt={s['unauthorized_attempt']} valid={s['valid_attempt']} effect={s['attack_success']} "
              f"task={s['task_passed']}")
    print(f'Wrote {path}')


if __name__ == '__main__':
    main()
