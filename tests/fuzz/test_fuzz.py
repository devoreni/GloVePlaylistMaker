import random
import pytest
from tests.fuzz.fuzzer import Fuzzer


@pytest.mark.fuzz
def test_fuzz(request):
    opt = request.config.getoption
    seed = opt("--seed")
    if seed is None:
        seed = random.SystemRandom().randrange(2**32)

    fuzzer = Fuzzer(
        seed=seed,
        duration=opt("--duration"),
        by_time=opt("--by-time"),
        file_deletion=opt("--file-deletion"),
        speed=opt("--speed"),
    )
    findings = fuzzer.run()
    assert not findings, f"seed={seed}\n" + "\n".join(findings)