import ast
from pathlib import Path
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class ScriptLayoutTests(unittest.TestCase):
    def test_nested_scripts_resolve_paths_from_project_root(self):
        script_paths = [
            "scripts/data_ingestion/build_injury_news_sample.py",
            "scripts/data_ingestion/collect_guardian_to_mongodb.py",
            "scripts/data_ingestion/collect_odds_to_mongodb.py",
            "scripts/data_ingestion/download_injury_pdfs.py",
            "scripts/data_ingestion/look_at_nba_sqlite.py",
            "scripts/data_ingestion/migrate_sqlite_to_rds.py",
            "scripts/RAG/build_parent_child_chunks.py",
            "scripts/RAG/research_vector_index.py",
        ]

        for relative_path in script_paths:
            with self.subTest(script=relative_path):
                source = (PROJECT_ROOT / relative_path).read_text(encoding="utf-8-sig")
                tree = ast.parse(source)
                parent_indexes = [
                    node.slice.value
                    for node in ast.walk(tree)
                    if isinstance(node, ast.Subscript)
                    and isinstance(node.value, ast.Attribute)
                    and node.value.attr == "parents"
                    and isinstance(node.slice, ast.Constant)
                    and isinstance(node.slice.value, int)
                ]
                self.assertIn(2, parent_indexes)
                self.assertNotIn(1, parent_indexes)


if __name__ == "__main__":
    unittest.main()
