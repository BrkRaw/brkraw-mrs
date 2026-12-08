import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import check_release_ref as mod  # noqa: E402


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x"})


@pytest.fixture()
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "f").write_text("0")
    _git(tmp_path, "add", "f")
    _git(tmp_path, "commit", "-q", "-m", "c0")
    _git(tmp_path, "tag", "1.1.0")
    _git(tmp_path, "tag", "1.1.0b1")
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(tmp_path, "checkout", "-q", "-b", "release/1.2.0")
    (tmp_path / "f").write_text("1")
    _git(tmp_path, "commit", "-q", "-am", "c1")
    _git(tmp_path, "tag", "1.2.0b1")
    _git(tmp_path, "tag", "1.2.0")
    _git(tmp_path, "update-ref", "refs/remotes/origin/release/1.2.0", "HEAD")
    _git(tmp_path, "checkout", "-q", "main")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_prerelease_on_release_branch_ok(repo):
    assert "accepted" in mod.check("1.2.0b1")


def test_prerelease_on_main_refused(repo):
    with pytest.raises(SystemExit) as e:
        mod.check("1.1.0b1")
    assert "main keeps only final" in str(e.value)


def test_final_on_release_branch_ok(repo):
    assert "accepted" in mod.check("1.2.0")


def test_final_on_main_ok(repo):
    assert "origin/main" in mod.check("1.1.0")
