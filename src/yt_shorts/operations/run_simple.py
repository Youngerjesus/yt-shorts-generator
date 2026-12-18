"""Local Airflow entry point called by scripts/airflow/run."""

import sys
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from .airflow import simple_dag
from .cards import verify_output
from .progress import emit
from .simple import STAGES, simple_paths


def run(outputs: Path) -> Path:
    dag = simple_dag()
    result = dag.test()
    states = {task.task_id: task.state for task in result.get_task_instances()}
    for stage in STAGES:
        if states.get(stage) != "success":
            emit(f"Airflow 태스크 미완료 · {stage}")
            raise RuntimeError("Incomplete execution")
    if result.state != "success":
        raise RuntimeError("Airflow run failed")
    _, folder = simple_paths(result.run_id)
    shorts = verify_output(folder)
    for name in ("process.json", "process.html"):
        if not (folder / name).stat().st_size:
            raise RuntimeError("Empty report")
    target = outputs / (datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:8])
    folder.rename(target)
    emit(f"완료 · 태스크 {len(states)}개 · 카드 {len(shorts.clips)}장")
    for name in ("index.html", "process.html", "shorts.json", "process.json"):
        emit(str(target / name))
    return target


if __name__ == "__main__":
    run(Path(sys.argv[1]))
