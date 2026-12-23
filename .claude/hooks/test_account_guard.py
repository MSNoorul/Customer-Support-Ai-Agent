"""Tests for account_guard.py: GitHub commands must run as the expected personal account."""

import pytest
from account_guard import decide, touches_github

EXPECTED = "MSNoorul"


@pytest.mark.parametrize(
    "command",
    [
        "gh pr create --draft",
        "git push -u origin main",
        "cd x && gh api user",
        "git -C repo push",
        "gh repo create a/b",
    ],
)
def test_github_commands_are_recognised(command):
    assert touches_github(command)


@pytest.mark.parametrize("command", ["git status", "go test ./...", "echo pushing ahead", "git commit -m 'gh: fix'"])
def test_other_commands_are_not_checked(command):
    assert not touches_github(command)


def test_expected_account_is_allowed():
    assert decide("gh pr list", current_user=EXPECTED, expected=EXPECTED) is None


def test_other_account_is_denied():
    assert "noorulameen-surepath" in decide("gh pr list", current_user="noorulameen-surepath", expected=EXPECTED)


def test_unknown_account_is_denied():
    assert decide("git push", current_user="", expected=EXPECTED)


@pytest.mark.parametrize(
    "command",
    [
        "gh auth switch --user noorulameen-surepath",
        "GH_CONFIG_DIR=~/.config/gh gh pr list",
        "git remote set-url origin https://github.com/noorulameen-surepath/x.git",
        "git push https://github.com/someone/else.git main",
    ],
)
def test_switching_identity_or_pushing_elsewhere_is_denied(command):
    assert decide(command, current_user=EXPECTED, expected=EXPECTED)


def test_no_expected_account_configured_means_no_guard():
    assert decide("gh pr list", current_user="anyone", expected="") is None
