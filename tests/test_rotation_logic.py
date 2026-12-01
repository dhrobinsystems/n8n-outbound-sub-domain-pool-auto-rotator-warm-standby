"""Unit tests for spam/bounce threshold evaluation and warm-standby failover math."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def evaluate_domain(domain_rec: dict, spam_thresh: float = 0.3, bounce_thresh: float = 2.0, min_sample: int = 250) -> dict:
    sent = domain_rec["sentCount24h"]
    spam_pct = (domain_rec["spamComplaints24h"] / sent * 100) if sent > 0 else 0.0
    bounce_pct = (domain_rec["hardBounces24h"] / sent * 100) if sent > 0 else 0.0
    sample_ok = sent >= min_sample
    is_degraded = domain_rec["role"] == "active_primary" and sample_ok and (spam_pct >= spam_thresh or bounce_pct >= bounce_thresh)
    return {
        "domain": domain_rec["domain"],
        "spamRatePct": round(spam_pct, 4),
        "bounceRatePct": round(bounce_pct, 4),
        "isDegraded": is_degraded,
    }

class TestRotationLogic(unittest.TestCase):
    def test_degraded_fixture_triggers_rotation(self):
        fx = json.loads((ROOT / "fixtures" / "sample-pool-degraded.json").read_text(encoding="utf-8"))
        results = [evaluate_domain(d) for d in fx["domainPool"]]
        by_domain = {r["domain"]: r for r in results}
        # out1 has 7/1420 = 0.493% spam and 34/1420 = 2.3944% bounce -> degraded
        self.assertTrue(by_domain["out1.example.invalid"]["isDegraded"])
        # out2 has 1/1180 = 0.0847% spam and 9/1180 = 0.7627% bounce -> healthy
        self.assertFalse(by_domain["out2.example.invalid"]["isDegraded"])

    def test_healthy_fixture_no_rotation(self):
        fx = json.loads((ROOT / "fixtures" / "sample-pool-healthy.json").read_text(encoding="utf-8"))
        results = [evaluate_domain(d) for d in fx["domainPool"]]
        self.assertFalse(any(r["isDegraded"] for r in results))

if __name__ == "__main__":
    unittest.main()
