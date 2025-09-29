import os
import sys
import unittest
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

os.environ.setdefault("MONGO_DB_NAME", "infra_kit_test")
os.environ.setdefault("USE_CONNECTION_POOL", "False")

from infra_kit.db.op.db_connection import MONGO_DB_NAME, mongo_client
from infra_kit.db.op.object_op_sw import (
    DBErrorCode,
    aggregate_objects,
    count_objects,
    delete_object,
    delete_objects_by_conditions,
    get_all_objects,
    get_object_by_id,
    get_objects_by_conditions,
    get_one_object_by_conditions,
    insert_object,
    object_exists,
    update_object,
)

COLLECTION = "test_models"


def reset_collection(collection_name: str = COLLECTION) -> None:
    """Drop the main collection and its chunk helper collection before tests."""
    try:
        with mongo_client() as client:
            db = getattr(client, MONGO_DB_NAME)
            for name in (collection_name, f"{collection_name}_chunks"):
                try:
                    db.drop_collection(name)
                except Exception:  # noqa: BLE001
                    pass
    except Exception as exc:  # pylint: disable=broad-except
        raise unittest.SkipTest(f"MongoDB unavailable: {exc}") from exc


class TestModel(BaseModel):
    """Document model used for exercising the object operations."""

    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    seq_id: int = Field(default=0, description="sequence number")
    name: str = Field(default="anonymous", description="display name")
    status: str = Field(default="new", description="workflow status")
    score: float = Field(default=0.0, description="numeric score for aggregation tests")
    tags: List[str] = Field(default_factory=list, description="tag values")
    meta: Dict[str, Any] = Field(default_factory=dict, description="free-form metadata")


class TestModelPatch(BaseModel):
    """Partial update payload used when testing partial update support."""

    name: Optional[str] = None
    status: Optional[str] = None
    score: Optional[float] = None
    tags: Optional[List[str]] = None
    meta: Optional[Dict[str, Any]] = None


class ObjectOperationTestCase(unittest.TestCase):
    collection = COLLECTION

    def setUp(self) -> None:
        reset_collection(self.collection)

    def tearDown(self) -> None:
        reset_collection(self.collection)

    def _insert_models(self, models: List[TestModel]) -> List[str]:
        inserted_ids: List[str] = []
        for model in models:
            sw, result = insert_object(model, self.collection)
            self.assertIsNone(sw, msg=f"Insert failed: {sw}")
            self.assertEqual(result, model.id)
            inserted_ids.append(result)
        return inserted_ids

    def test_insert_and_get_by_id(self) -> None:
        model = TestModel(seq_id=1, name="alpha", status="new", score=12.5, tags=["core"], meta={"env": "test"})
        self._insert_models([model])

        sw, fetched = get_object_by_id(model.id, TestModel, self.collection)
        self.assertIsNone(sw)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.id, model.id)
        self.assertEqual(fetched.name, "alpha")
        self.assertEqual(fetched.tags, ["core"])
        self.assertEqual(fetched.meta["env"], "test")

    def test_get_objects_by_conditions_with_limit(self) -> None:
        models = [
            TestModel(seq_id=1, name="alpha", status="new"),
            TestModel(seq_id=2, name="beta", status="new"),
            TestModel(seq_id=3, name="gamma", status="done"),
        ]
        self._insert_models(models)

        sw, objects = get_objects_by_conditions({"status": "new"}, TestModel, self.collection, limit=1)
        self.assertIsNone(sw)
        self.assertIsNotNone(objects)
        self.assertEqual(len(objects), 1)
        self.assertEqual(objects[0].status, "new")

        sw_all, all_new = get_objects_by_conditions({"status": "new"}, TestModel, self.collection)
        self.assertIsNone(sw_all)
        self.assertEqual(len(all_new), 2)

    def test_full_update_persists_all_fields(self) -> None:
        model = TestModel(seq_id=10, name="original", status="new", tags=["old"], meta={"flag": True})
        self._insert_models([model])

        sw_fetch, fetched = get_object_by_id(model.id, TestModel, self.collection)
        self.assertIsNone(sw_fetch)
        self.assertIsNotNone(fetched)
        fetched.name = "updated"
        fetched.status = "done"
        fetched.tags.append("processed")
        fetched.meta["flag"] = False
        fetched.score = 99.9
        fetched.seq_id = 42

        sw_update, res = update_object(model.id, fetched, self.collection)
        self.assertIsNone(sw_update)
        self.assertEqual(res, "Object updated successfully.")

        sw_after, after = get_object_by_id(model.id, TestModel, self.collection)
        self.assertIsNone(sw_after)
        self.assertIsNotNone(after)
        self.assertEqual(after.name, "updated")
        self.assertEqual(after.status, "done")
        self.assertEqual(after.tags, ["old", "processed"])
        self.assertEqual(after.meta["flag"], False)
        self.assertEqual(after.seq_id, 42)
        self.assertEqual(after.score, 99.9)

    def test_partial_update_keeps_unspecified_fields(self) -> None:
        model = TestModel(seq_id=5, name="partial", status="new", score=10.0, tags=["keep"], meta={"note": "stay"})
        self._insert_models([model])

        patch = TestModelPatch(status="ready", score=77.7)
        sw_update, res = update_object(model.id, patch, self.collection, partial=True)
        self.assertIsNone(sw_update)
        self.assertEqual(res, "Object updated successfully.")

        sw_after, after = get_object_by_id(model.id, TestModel, self.collection)
        self.assertIsNone(sw_after)
        self.assertIsNotNone(after)
        self.assertEqual(after.status, "ready")
        self.assertEqual(after.score, 77.7)
        self.assertEqual(after.tags, ["keep"])
        self.assertEqual(after.meta["note"], "stay")
        self.assertEqual(after.name, "partial")

    def test_partial_update_without_fields_returns_error(self) -> None:
        model = TestModel(name="no-change")
        self._insert_models([model])

        sw_update, res = update_object(model.id, TestModelPatch(), self.collection, partial=True)
        self.assertIsNotNone(sw_update)
        self.assertIsNone(res)
        self.assertEqual(sw_update.code, DBErrorCode.VALIDATION_ERROR)

    def test_object_exists_and_delete_object(self) -> None:
        model = TestModel(name="to-delete", status="done")
        self._insert_models([model])

        sw_exists, exists = object_exists({"id": model.id}, self.collection)
        self.assertIsNone(sw_exists)
        self.assertTrue(exists)

        sw_delete, res = delete_object(model.id, self.collection)
        self.assertIsNone(sw_delete)
        self.assertEqual(res, "Object deleted successfully.")

        sw_exists_after, exists_after = object_exists({"id": model.id}, self.collection)
        self.assertIsNone(sw_exists_after)
        self.assertFalse(exists_after)

        sw_fetch, fetched = get_object_by_id(model.id, TestModel, self.collection)
        self.assertIsNotNone(sw_fetch)
        self.assertIsNone(fetched)
        self.assertEqual(sw_fetch.code, DBErrorCode.NOT_FOUND)

    def test_count_get_all_and_bulk_delete(self) -> None:
        models = [
            TestModel(seq_id=1, status="new"),
            TestModel(seq_id=2, status="done"),
            TestModel(seq_id=3, status="new"),
        ]
        self._insert_models(models)

        sw_count, count = count_objects(None, self.collection)
        self.assertIsNone(sw_count)
        self.assertEqual(count, 3)

        sw_all, all_models = get_all_objects(TestModel, self.collection)
        self.assertIsNone(sw_all)
        self.assertEqual(len(all_models), 3)

        sw_delete, deleted = delete_objects_by_conditions({"status": "new"}, self.collection)
        self.assertIsNone(sw_delete)
        self.assertEqual(deleted, 2)

        sw_count_after, count_after = count_objects(None, self.collection)
        self.assertIsNone(sw_count_after)
        self.assertEqual(count_after, 1)

    def test_aggregate_objects_group_by_status(self) -> None:
        models = [
            TestModel(status="new", score=10.0),
            TestModel(status="done", score=5.0),
            TestModel(status="done", score=15.0),
        ]
        self._insert_models(models)

        pipeline = [
            {"$group": {"_id": "$status", "count": {"$sum": 1}, "total_score": {"$sum": "$score"}}},
            {"$sort": {"_id": 1}},
        ]
        sw, results = aggregate_objects(pipeline, self.collection)
        self.assertIsNone(sw)
        self.assertIsNotNone(results)

        result_map = {row["_id"]: row for row in results}
        self.assertEqual(result_map["new"]["count"], 1)
        self.assertAlmostEqual(result_map["new"]["total_score"], 10.0)
        self.assertEqual(result_map["done"]["count"], 2)
        self.assertAlmostEqual(result_map["done"]["total_score"], 20.0)

    def test_get_one_object_by_conditions_handles_absence(self) -> None:
        model = TestModel(name="single")
        self._insert_models([model])

        sw_found, found = get_one_object_by_conditions({"name": "single"}, TestModel, self.collection)
        self.assertIsNone(sw_found)
        self.assertIsNotNone(found)
        self.assertEqual(found.id, model.id)

        sw_missing, missing = get_one_object_by_conditions({"name": "missing"}, TestModel, self.collection)
        self.assertIsNotNone(sw_missing)
        self.assertIsNone(missing)
        self.assertEqual(sw_missing.code, DBErrorCode.NOT_FOUND)


if __name__ == "__main__":
    unittest.main()
