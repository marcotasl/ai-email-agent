import json
import os
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class CodexHandlerTest(unittest.TestCase):
    def make_fakes(self, directory):
        root = Path(directory)
        fake_dir = root / "fakes"
        fake_dir.mkdir()
        mail = fake_dir / "mail.py"
        codex = fake_dir / "codex"
        mail.write_text(textwrap.dedent("""\
            #!/usr/bin/env python3
            import json, os, sys
            command, uid = sys.argv[1:3]
            if command == 'message':
                print(json.dumps({'trusted': True, 'message_id': f'<in-{uid}@example.com>', 'subject': f'Task {uid}', 'body': 'Do work'}))
            elif command == 'reply':
                if os.environ.get('FAIL_SMTP'):
                    raise SystemExit(1)
                print(json.dumps({'message_id': f'<out-{uid}@example.com>'}))
            else:
                raise SystemExit(2)
        """))
        codex.write_text(textwrap.dedent("""\
            #!/usr/bin/env python3
            import json, os, subprocess, sys, time
            from pathlib import Path

            root = Path(__file__).resolve().parents[1]
            args = sys.argv[1:]
            if args and args[0] == 'sandbox':
                if (root / 'sandbox-unsafe').exists():
                    command = args[args.index('--') + 1:]
                    cwd = args[args.index('-C') + 1]
                    raise SystemExit(subprocess.run(command, cwd=cwd).returncode)
                raise SystemExit(0)
            if args[:2] == ['login', 'status']:
                raise SystemExit(0)
            if args[:2] == ['mcp', 'list']:
                print('[]')
                raise SystemExit(0)

            prompt = sys.stdin.read()
            sleep_file = root / 'sleep-seconds'
            if sleep_file.exists():
                time.sleep(float(sleep_file.read_text()))
            Path(args[args.index('--output-last-message') + 1]).write_text('Done.\\n')
            resumed = 'resume' in args
            with (root / 'calls.log').open('a') as log:
                log.write('resume\\n' if resumed else 'bootstrap\\n')
            with (root / 'args.log').open('a') as log:
                log.write(json.dumps({
                    'args': args,
                    'cwd': os.getcwd(),
                    'environment': dict(os.environ),
                    'prompt_received': bool(prompt),
                }) + '\\n')
            event = {'type': 'turn.completed'} if resumed else {'type': 'thread.started', 'thread_id': 'thread-test'}
            print(json.dumps(event))
        """))
        os.chmod(mail, 0o700)
        os.chmod(codex, 0o700)
        return mail, codex

    def environment(self, directory, mail, codex):
        root = Path(directory)
        workspace = root / "workspace"
        state = root / "state"
        codex_home = root / "codex-home"
        private = root / "private"
        for path in (workspace, state, codex_home, private):
            path.mkdir()
        os.chmod(state, 0o700)
        os.chmod(codex_home, 0o700)
        os.chmod(private, 0o700)
        subprocess.run(["git", "init", "-q", workspace], check=True)
        password = private / "mail-password"
        command_secret = private / "command-secret"
        password.write_text("mail password")
        command_secret.write_text("a" * 64)
        os.chmod(password, 0o600)
        os.chmod(command_secret, 0o600)
        return {
            **os.environ,
            "BRIDGE_ADDRESS": "agent@example.com",
            "BRIDGE_ALLOWED_SENDER": "operator@example.com",
            "BRIDGE_PASSWORD_FILE": str(password),
            "BRIDGE_COMMAND_SECRET_FILE": str(command_secret),
            "BRIDGE_STATE_DIR": str(state),
            "BRIDGE_MAIL_API": str(mail),
            "BRIDGE_CODEX_BIN": str(codex),
            "BRIDGE_CODEX_HOME": str(codex_home),
            "BRIDGE_WORKSPACE": str(workspace),
        }

    def run_handler(self, directory, env, uid, *handler_args):
        state = Path(env["BRIDGE_STATE_DIR"])
        (state / "triage.out").write_text(f"{uid} <in-{uid}@example.com>\n")
        return subprocess.run(
            [str(ROOT / "handlers" / "codex.sh"), *handler_args],
            cwd=directory,
            env=env,
            text=True,
            capture_output=True,
        )

    def test_bootstrap_resume_send_and_dedupe(self):
        with tempfile.TemporaryDirectory() as directory:
            mail, codex = self.make_fakes(directory)
            env = self.environment(directory, mail, codex)
            state = Path(env["BRIDGE_STATE_DIR"])
            first = self.run_handler(directory, env, "1")
            second = self.run_handler(directory, env, "2")
            self.assertIn("PROCESSED: uid=1", first.stdout)
            self.assertIn("PROCESSED: uid=2", second.stdout)
            self.assertEqual((state / "codex-thread-id").read_text().strip(), "thread-test")
            self.assertEqual(Path(directory, "calls.log").read_text().splitlines(), ["bootstrap", "resume"])
            self.assertEqual((state / "processed-ids").read_text().splitlines(), [
                "<in-1@example.com>", "<out-1@example.com>", "<in-2@example.com>", "<out-2@example.com>",
            ])
            invocation = json.loads(Path(directory, "args.log").read_text().splitlines()[0])
            self.assertEqual(invocation["cwd"], directory)
            self.assertTrue(invocation["prompt_received"])
            args = invocation["args"]
            self.assertLess(args.index("--ask-for-approval"), args.index("exec"))
            self.assertIn("never", args)
            self.assertNotIn("--sandbox", args)
            self.assertIn("--ignore-user-config", args)
            self.assertIn("--ignore-rules", args)
            self.assertIn("-c", args)
            self.assertTrue(any('default_permissions="email_agent"' in value for value in args))
            self.assertTrue(any('web_search="disabled"' in value for value in args))
            self.assertTrue(any("network={enabled=false}" in value for value in args))
            self.assertIn("--cd", args)
            self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", args)
            self.assertNotIn("Task 1", " ".join(args))
            self.assertNotIn("Do work", " ".join(args))

            codex_env = invocation["environment"]
            self.assertEqual(codex_env["CODEX_HOME"], env["BRIDGE_CODEX_HOME"])
            self.assertEqual(codex_env["HOME"], env["BRIDGE_CODEX_HOME"])
            self.assertNotIn("BRIDGE_PASSWORD_FILE", codex_env)
            self.assertNotIn("BRIDGE_COMMAND_SECRET_FILE", codex_env)
            self.assertNotIn("BRIDGE_ADDRESS", codex_env)

    def test_smtp_failure_does_not_dedupe(self):
        with tempfile.TemporaryDirectory() as directory:
            mail, codex = self.make_fakes(directory)
            env = self.environment(directory, mail, codex)
            env["FAIL_SMTP"] = "1"
            self.run_handler(directory, env, "3")
            state = Path(env["BRIDGE_STATE_DIR"], "processed-ids")
            self.assertFalse(state.exists() and state.read_text())

    def test_codex_timeout_does_not_send_or_dedupe(self):
        with tempfile.TemporaryDirectory() as directory:
            mail, codex = self.make_fakes(directory)
            env = self.environment(directory, mail, codex)
            Path(directory, "sleep-seconds").write_text("5")
            env["BRIDGE_CODEX_TIMEOUT_SECS"] = "1"
            result = self.run_handler(directory, env, "4")
            self.assertEqual(result.returncode, 0)
            state = Path(env["BRIDGE_STATE_DIR"], "processed-ids")
            self.assertFalse(state.exists() and state.read_text())

    def test_workspace_must_be_the_worktree_root(self):
        with tempfile.TemporaryDirectory() as directory:
            mail, codex = self.make_fakes(directory)
            env = self.environment(directory, mail, codex)
            nested = Path(env["BRIDGE_WORKSPACE"], "nested")
            nested.mkdir()
            env["BRIDGE_WORKSPACE"] = str(nested)
            result = self.run_handler(directory, env, "5")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("root of its Git worktree", result.stderr)
            self.assertFalse(Path(directory, "calls.log").exists())

    def test_workspace_cannot_contain_runtime_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            mail, codex = self.make_fakes(directory)
            env = self.environment(directory, mail, codex)
            secret = Path(env["BRIDGE_WORKSPACE"], "mail-password")
            secret.write_text("secret")
            os.chmod(secret, 0o600)
            env["BRIDGE_PASSWORD_FILE"] = str(secret)
            result = self.run_handler(directory, env, "6")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("must be outside BRIDGE_WORKSPACE", result.stderr)
            self.assertFalse(Path(directory, "calls.log").exists())

    def test_preflight_does_not_process_pending_mail(self):
        with tempfile.TemporaryDirectory() as directory:
            mail, codex = self.make_fakes(directory)
            env = self.environment(directory, mail, codex)
            result = self.run_handler(directory, env, "7", "--check")
            self.assertEqual(result.returncode, 0)
            self.assertFalse(Path(directory, "calls.log").exists())
            self.assertFalse(Path(env["BRIDGE_STATE_DIR"], "processed-ids").read_text())

    def test_preflight_rejects_an_ineffective_sandbox(self):
        with tempfile.TemporaryDirectory() as directory:
            mail, codex = self.make_fakes(directory)
            env = self.environment(directory, mail, codex)
            Path(directory, "sandbox-unsafe").touch()
            result = self.run_handler(directory, env, "8", "--check")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("least-privilege sandbox preflight failed", result.stderr)
            self.assertFalse(list(Path(env["BRIDGE_CODEX_HOME"]).glob(".bridge-sandbox-check.*")))


if __name__ == "__main__":
    unittest.main()
