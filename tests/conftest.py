from pathlib import Path

import pytest

from pipeline import profile as profiles

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def android():
    return profiles.load("android", base=FIXTURES).rules


@pytest.fixture(scope="session")
def marketing_profile():
    return profiles.load("marketing", base=profiles.ROOT / "examples" / "profiles")


@pytest.fixture(scope="session")
def marketing(marketing_profile):
    return marketing_profile.rules
