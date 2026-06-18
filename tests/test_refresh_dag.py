import json
import tempfile
import unittest
from pathlib import Path

from europe_gas_pipeline.io import read_csv, write_csv
from europe_gas_pipeline.refresh_dag import RefreshDag, RefreshNode, RefreshNodeError, RefreshPaths


class RefreshDagTests(unittest.TestCase):
    def test_resolve_orders_dependencies_once(self):
        dag = RefreshDag(
            {
                "a": RefreshNode("a", (), (), lambda paths: []),
                "b": RefreshNode("b", ("a",), (), lambda paths: []),
                "c": RefreshNode("c", ("a", "b"), (), lambda paths: []),
            },
            aliases={"all": ("c", "b")},
        )

        ordered = dag.resolve(["all"])

        self.assertEqual([node.name for node in ordered], ["a", "b", "c"])

    def test_run_records_run_and_node_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            config_path = root / "config.json"
            raw.mkdir()
            processed.mkdir()
            config_path.write_text(
                json.dumps({"paths": {"raw_dir": "raw", "processed_dir": "processed"}, "analytics": {}}),
                encoding="utf-8",
            )

            def build(paths: RefreshPaths):
                rows = [{"id": "1", "value": "fresh"}]
                write_csv(paths.processed_dir / "sample.csv", rows, ["id", "value"])
                return rows

            dag = RefreshDag(
                {"sample": RefreshNode("sample", (), ("sample.csv",), build)},
                aliases={"sample_page": ("sample",)},
            )

            result = dag.run(["sample_page"], config_path)

            self.assertEqual(result.status, "success")
            self.assertTrue((processed / "sample.csv").exists())
            run_rows = read_csv(processed / "refresh_runs.csv")
            node_rows = read_csv(processed / "refresh_node_runs.csv")
            self.assertEqual(run_rows[-1]["status"], "success")
            self.assertEqual(run_rows[-1]["target"], "sample_page")
            self.assertEqual(node_rows[-1]["node"], "sample")
            self.assertEqual(node_rows[-1]["status"], "success")
            self.assertEqual(node_rows[-1]["row_count"], "1")
            self.assertEqual(node_rows[-1]["outputs"], "sample.csv")

    def test_failed_node_restores_previous_processed_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            processed = root / "processed"
            config_path = root / "config.json"
            raw.mkdir()
            processed.mkdir()
            config_path.write_text(
                json.dumps({"paths": {"raw_dir": "raw", "processed_dir": "processed"}, "analytics": {}}),
                encoding="utf-8",
            )
            write_csv(processed / "sample.csv", [{"id": "1", "value": "old"}], ["id", "value"])

            def broken(paths: RefreshPaths):
                write_csv(paths.processed_dir / "sample.csv", [{"id": "1", "value": "bad"}], ["id", "value"])
                raise RuntimeError("builder exploded")

            dag = RefreshDag({"sample": RefreshNode("sample", (), ("sample.csv",), broken)})

            with self.assertRaises(RefreshNodeError):
                dag.run(["sample"], config_path)

            rows = read_csv(processed / "sample.csv")
            self.assertEqual(rows, [{"id": "1", "value": "old"}])
            run_rows = read_csv(processed / "refresh_runs.csv")
            node_rows = read_csv(processed / "refresh_node_runs.csv")
            self.assertEqual(run_rows[-1]["status"], "failed")
            self.assertEqual(node_rows[-1]["status"], "failed")
            self.assertIn("builder exploded", node_rows[-1]["error"])


if __name__ == "__main__":
    unittest.main()
