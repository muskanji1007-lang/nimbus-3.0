import os
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase


BACKEND_DIRECTORY = Path(__file__).resolve().parents[2]
SETTINGS_PROBE = r"""
import os
from pathlib import Path
from unittest.mock import patch

import environ

os.environ.update({
    "DJANGO_SECRET_KEY": "dotenv-test-key",
    "DATABASE_URL": "postgresql://test:test@127.0.0.1:5432/test_db",
    "DEBUG": "True",
    "EMAIL_BACKEND": "django.core.mail.backends.console.EmailBackend",
})

dotenv_exists_calls = []
dotenv_read_calls = []
original_exists = Path.exists

def tracked_exists(path):
    if path.name == ".env" and path.parent == Path.cwd():
        dotenv_exists_calls.append(path)
        return True
    return original_exists(path)

def tracked_read_env(path, *args, **kwargs):
    dotenv_read_calls.append(path)

with (
    patch.object(Path, "exists", tracked_exists),
    patch.object(environ.Env, "read_env", side_effect=tracked_read_env),
):
    import config.settings

expected_calls = 0 if os.environ.get("NIMBUS_SKIP_DOTENV") == "1" else 1
assert len(dotenv_exists_calls) == expected_calls
assert len(dotenv_read_calls) == expected_calls
if dotenv_read_calls:
    assert dotenv_read_calls[0] == config.settings.ENV_FILE
"""


class DotenvSettingsTests(SimpleTestCase):
    def _assert_settings_dotenv_behavior(self, *, skip_dotenv):
        environment = os.environ.copy()
        environment.update(
            {
                "DJANGO_SECRET_KEY": "dotenv-test-key",
                "DATABASE_URL": (
                    "postgresql://test:test@127.0.0.1:5432/test_db"
                ),
                "DEBUG": "True",
                "EMAIL_BACKEND": (
                    "django.core.mail.backends.console.EmailBackend"
                ),
            }
        )
        if skip_dotenv:
            environment["NIMBUS_SKIP_DOTENV"] = "1"
        else:
            environment.pop("NIMBUS_SKIP_DOTENV", None)

        result = subprocess.run(
            [sys.executable, "-c", SETTINGS_PROBE],
            cwd=BACKEND_DIRECTORY,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_normal_settings_load_dotenv_when_file_exists(self):
        self._assert_settings_dotenv_behavior(skip_dotenv=False)

    def test_skip_dotenv_switch_skips_file_check_and_loading(self):
        self._assert_settings_dotenv_behavior(skip_dotenv=True)

    def test_production_script_sets_skip_switch_before_django_invocation(self):
        script_path = (
            BACKEND_DIRECTORY
            / "scripts"
            / "activate_nimbus_production.ps1"
        )
        script = script_path.read_text(encoding="utf-8")
        switch_assignment = "$env:NIMBUS_SKIP_DOTENV = '1'"
        django_invocation = (
            "& $python $managePy activate_nimbus_production --plan-only"
        )

        self.assertIn(switch_assignment, script)
        self.assertEqual(script.count(django_invocation), 1)
        self.assertLess(
            script.index(switch_assignment),
            script.index(django_invocation),
        )
