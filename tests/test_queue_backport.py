import asyncio
import hashlib
import importlib.util
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

RUNTIME = Path(__file__).resolve().parents[1] / "content/runtime"
sys.path.insert(0, str(RUNTIME))
import queue_backport


class QueueBackport(unittest.IsolatedAsyncioTestCase):
    def test_isolated_entrypoint_loads_sibling_before_dispatch(self):
        with tempfile.TemporaryDirectory() as cwd:
            run = subprocess.run([sys.executable, "-I", str(RUNTIME / "start.py")],
                                 cwd=cwd, capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertEqual(run.stderr.strip(), "Usage: start.py {web|worker}")

    def test_bundled_modules_match_upstream(self):
        for name, (_, expected) in queue_backport.MODULES.items():
            data = (RUNTIME / "queue-0.5.1" / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), expected)

    def test_restarts_and_updated_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            landppt = Path(tmp)
            services = landppt / "services"
            services.mkdir()
            prior = b"original image module"
            original_hash = hashlib.sha256(prior).hexdigest()
            hashes = {name: (original_hash, after) for name, (_, after) in queue_backport.MODULES.items()}
            for name in hashes:
                (services / name).write_bytes(prior)
            with patch.object(queue_backport, "MODULES", hashes):
                (landppt / "__init__.py").write_text('__version__ = "0.5.2"')
                queue_backport.install(landppt)
                self.assertTrue(all((services / name).read_bytes() == prior for name in hashes))
                (landppt / "__init__.py").write_text('__version__ = "0.5.1"')
                (services / "task_store.py").write_text("new upstream module")
                queue_backport.install(landppt)
                self.assertEqual((services / "background_tasks.py").read_bytes(), prior)
                (services / "task_store.py").write_bytes(prior)
                queue_backport.install(landppt)
                queue_backport.install(landppt)
                for name in hashes:
                    self.assertEqual((services / name).read_bytes(),
                                     (RUNTIME / "queue-0.5.1" / name).read_bytes())

    async def test_worker_never_receives_a_task_before_its_metadata(self):
        name = "landppt.services.background_tasks"
        config = types.ModuleType("landppt.core.config")
        config.app_config = types.SimpleNamespace(task_execution_mode="queue")
        queue = types.ModuleType("landppt.tasks.queue")
        queue.enqueue_task = AsyncMock()
        spec = importlib.util.spec_from_file_location(name, RUNTIME / "queue-0.5.1/background_tasks.py")
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {name: module, config.__name__: config, queue.__name__: queue}):
            spec.loader.exec_module(module)
            manager = module.BackgroundTaskManager()
            writing, release = asyncio.Event(), asyncio.Event()

            async def delayed_write(task):
                writing.set()
                await release.wait()
                return True

            manager._save_task_to_cache = delayed_write
            submit = asyncio.create_task(manager.submit_queued_task("export"))
            await asyncio.wait_for(writing.wait(), timeout=2)
            queue.enqueue_task.assert_not_called()
            release.set()
            task_id = await submit
            queue.enqueue_task.assert_awaited_once_with(task_id, "export", queue_name=None)

            manager._save_task_to_cache = AsyncMock(return_value=False)
            with self.assertRaises(module.TaskPersistenceError):
                await manager.submit_queued_task("export")
            self.assertEqual(queue.enqueue_task.await_count, 1)
            self.assertEqual(set(manager.tasks), {task_id})

            pending = manager.tasks[task_id]
            completed = module.BackgroundTask(task_id=task_id, task_type="export",
                                               status=module.TaskStatus.COMPLETED)
            manager._get_task_from_cache = AsyncMock(return_value=pending)
            manager._get_task_from_db = AsyncMock(return_value=completed)
            manager._save_task_to_cache.reset_mock()
            self.assertIs(await manager.get_task_async(task_id), completed)
            await asyncio.sleep(0)
            manager._save_task_to_cache.assert_not_called()
