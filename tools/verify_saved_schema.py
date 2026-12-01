#!/usr/bin/env python3
"""Hook script to verify a saved .ksy schema against appropriate samples.

Reads hook JSON event from stdin, finds the saved schema path, determines
the appropriate sample directories, and runs verification.

Always exits 0 so a failing schema never blocks a save.
"""

import json
import subprocess
import sys
from pathlib import Path


def find_ksy_path(event):
    """Extract the saved file path from the hook event JSON.
    
    The field name isn't documented, so search all string values for a .ksy path.
    """
    def search(obj):
        if isinstance(obj, dict):
            for value in obj.values():
                result = search(value)
                if result:
                    return result
        elif isinstance(obj, list):
            for item in obj:
                result = search(item)
                if result:
                    return result
        elif isinstance(obj, str) and obj.endswith('.ksy'):
            return obj
        return None
    
    return search(event)


def determine_samples(schema_path):
    """Determine train and held-out directories from schema path.
    
    Returns (train_dir, heldout_dir) or (None, None) if no samples are known.
    """
    path = Path(schema_path)
    parts = path.parts
    
    # Check for tests/fixtures/<name>/
    if 'tests' in parts and 'fixtures' in parts:
        try:
            fixtures_idx = parts.index('fixtures')
            if fixtures_idx + 1 < len(parts):
                fixture_name = parts[fixtures_idx + 1]
                fixture_root = Path('tests') / 'fixtures' / fixture_name
                train = fixture_root / 'train'
                heldout = fixture_root / 'heldout'
                if train.is_dir():
                    return str(train), str(heldout) if heldout.is_dir() else None
        except (ValueError, IndexError):
            pass
    
    # Check for sessions/<name>/
    if 'sessions' in parts:
        try:
            sessions_idx = parts.index('sessions')
            if sessions_idx + 1 < len(parts):
                session_name = parts[sessions_idx + 1]
                session_root = Path('sessions') / session_name
                train = session_root / 'train'
                # Never use held-out files from sessions
                if train.is_dir():
                    return str(train), None
        except (ValueError, IndexError):
            pass
    
    return None, None


def main():
    # Read hook event from stdin
    try:
        event = json.loads(sys.stdin.read())
    except json.JSONDecodeError as e:
        print(f"Error: Failed to parse hook event JSON: {e}", file=sys.stderr)
        return 0
    
    # Find the schema path
    schema_path = find_ksy_path(event)
    if not schema_path:
        print("Error: No .ksy file path found in hook event", file=sys.stderr)
        return 0
    
    print(f"Schema saved: {schema_path}")
    # An independent record that the hook ran, kept next to the hook definitions.
    try:
        import datetime
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(Path(".kiro") / "hook-runs.log", "a", encoding="utf-8") as log:
            log.write(f"{stamp}\t{event.get('hook_event_name') or event.get('trigger') or '?'}\t{schema_path}\n")
    except OSError:
        pass
    
    # Determine sample directories
    train_dir, heldout_dir = determine_samples(schema_path)
    
    if not train_dir:
        print(f"No known samples for {schema_path}")
        return 0
    
    # Build verification command
    cmd = ['python', '-m', 'necro', 'verify', schema_path, '--train', train_dir]
    if heldout_dir:
        cmd.extend(['--heldout', heldout_dir])
    
    print(f"Running: {' '.join(cmd)}")
    print("-" * 70, flush=True)  # flush so these lines come before the child's output
    
    # Run verification. Kiro does not show a file hook's output to the agent, so the
    # result is also written next to the schema and logged.
    verdicts = {0: "ACCEPT", 1: "REJECT", 2: "UNTESTABLE"}
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        verdict = verdicts.get(result.returncode, "ERROR")
        output = result.stdout + result.stderr
    except subprocess.TimeoutExpired:
        verdict, output = "ERROR", "Verification timed out after 900 seconds\n"
    except Exception as e:
        verdict, output = "ERROR", f"Failed to run verification: {e}\n"
    print(output, end="")
    print("-" * 70)
    print(f"Verdict: {verdict}")
    try:
        Path(schema_path + ".verdict.txt").write_text(
            f"{' '.join(cmd)}\n{output}Verdict: {verdict}\n", encoding="utf-8")
        with open(Path(".kiro") / "hook-runs.log", "a", encoding="utf-8") as log:
            log.write(f"\t\tverdict {verdict} for {schema_path}\n")
    except OSError:
        pass

    # Always exit 0 so save is never blocked
    return 0


if __name__ == '__main__':
    sys.exit(main())
