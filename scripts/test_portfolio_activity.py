import tempfile
import unittest
from pathlib import Path
from collections import Counter
from unittest.mock import patch, MagicMock
import json
import portfolio_activity as p


def repo(name, **updates):
    r = {
        "name": name, "owner": {"login": "Owner"}, "private": False,
        "fork": False, "pushed_at": "2027-01-01T00:00:00Z",
        "language": "Rust", "stargazers_count": 1, "forks_count": 0,
        "archived": False,
    }
    r.update(updates)
    return r


class Tests(unittest.TestCase):
    def test_excludes_private_forks_automation_and_other_owners(self):
        actual = p.snapshot("Owner", [
            repo("FOOTPRINT"), repo("Another"),
            repo("Owner"), repo("developer-activity"),
            repo("private", private=True), repo("fork", fork=True),
            repo("other", owner={"login": "SomeoneElse"}),
        ])
        self.assertEqual([x["name"] for x in actual["projects"]], ["Another", "FOOTPRINT"])

    def test_idempotence_and_real_change(self):
        r = repo("FOOTPRINT")
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "activity.json"
            self.assertTrue(p.update(target, p.snapshot("Owner", [r])))
            first = target.read_bytes()
            self.assertFalse(p.update(target, p.snapshot("Owner", [r])))
            self.assertEqual(first, target.read_bytes())
            self.assertTrue(p.update(target, p.snapshot("Owner", [dict(r, stargazers_count=2)])))
            self.assertNotEqual(first, target.read_bytes())

    def test_pagination(self):
        def response(rows):
            r = MagicMock()
            r.__enter__.return_value.read.return_value = json.dumps(rows)
            return r
        batch = [repo(f"p{i}") for i in range(100)]
        with patch.object(p, "urlopen", side_effect=[response(batch), response([repo("final")])]) as mock:
            result = p.list_repositories("Owner")
            self.assertEqual(len(result), 101)
            self.assertEqual(mock.call_count, 2)

    def test_api_failure_stops_without_result(self):
        with patch.object(p, "urlopen", side_effect=OSError("network failure")):
            with self.assertRaises(RuntimeError):
                p.list_repositories("Owner", "test-token-not-logged")


if __name__ == "__main__":
    unittest.main()
