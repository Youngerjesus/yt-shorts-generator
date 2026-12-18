"""Airflow bindings. Importing a DAG does not open a database or browser."""

import logging
from airflow.exceptions import AirflowSkipException
from datetime import datetime, timedelta, timezone

from airflow.providers.standard.operators.empty import EmptyOperator
from airflow.providers.standard.operators.python import (
    BranchPythonOperator,
    PythonOperator,
)
from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import DAG, Param

from .workers import (
    PREPROCESS,
    PRODUCTION,
    TEXT_PRODUCTION,
    Simulation,
    execute,
    runtime,
)

CRAWL = "raw_story_crawl_dag"
PREP = "story_preprocessing_pipeline"
AUTO = "shorts_asset_creator"
MANUAL = "manual_shorts_asset_creator"
JOIN = "none_failed_min_one_success"
LOG = logging.getLogger(__name__)


def _run(ti, params, run_id, **context):
    stage = ti.task_id
    if stage == "create_images":
        raise AirflowSkipException("이미지 생성 SKIP")
    store, provider = runtime()
    expected = None
    if stage == "fetch_new_raw_stories":
        expected = ti.xcom_pull(task_ids="get_high_watermark")["position"]
    try:
        result = execute(
            store,
            provider,
            f"{ti.dag_id}:{run_id}",
            stage,
            params,
            expected=expected,
            manual=ti.dag_id == MANUAL,
            production=TEXT_PRODUCTION,
        )
    except Exception as exc:
        # Avoid exposing provider responses or source data in task logs.
        raise RuntimeError(f"{stage} failed ({type(exc).__name__})") from None
    LOG.info(
        "stage=%s simulation=%s summary=%s",
        stage,
        isinstance(provider, Simulation),
        result,
    )
    return result


def _route(ti, upstream, positive, empty, **context):
    summary = ti.xcom_pull(task_ids=upstream)
    if (
        not isinstance(summary, dict)
        or type(summary.get("count")) is not int
        or summary["count"] < 0
    ):
        raise RuntimeError("Invalid upstream count")
    return positive if summary["count"] else empty


def _trigger_info(dag_run, **context):
    LOG.info(
        "Preprocessing started by crawl=%s",
        (dag_run.conf or {}).get("triggered_by") == CRAWL,
    )


def _task(name, **kwargs):
    return PythonOperator(
        task_id=name, python_callable=_run, show_return_value_in_logs=False, **kwargs
    )


def _branch(name, upstream, positive, empty):
    return BranchPythonOperator(
        task_id=name,
        python_callable=_route,
        op_kwargs={"upstream": upstream.task_id, "positive": positive, "empty": empty},
    )


def _dag(name, schedule, retries, **kwargs):
    return DAG(
        dag_id=name,
        start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
        schedule=schedule,
        catchup=False,
        max_active_runs=1,
        tags=["yt-shorts"],
        default_args={
            "owner": "airflow",
            "retries": retries,
            "retry_delay": timedelta(minutes=5),
            "execution_timeout": timedelta(hours=1),
        },
        **kwargs,
    )


def crawl_dag():
    with _dag(
        CRAWL,
        timedelta(hours=1),
        1,
        params={"limit_page": Param(10, type="integer", minimum=1)},
    ) as dag:
        crawl = _task("run_crawler")
        trigger = TriggerDagRunOperator(
            task_id="trigger_story_processing",
            trigger_dag_id=PREP,
            trigger_run_id="crawl__{{ run_id }}",
            conf={"triggered_by": CRAWL},
            wait_for_completion=False,
            skip_when_already_exists=True,
            reset_dag_run=False,
        )
        skip = EmptyOperator(task_id="skip_story_processing")
        check = _branch("check_crawl_success", crawl, trigger.task_id, skip.task_id)
        crawl >> check >> [trigger, skip]
    return dag


def preprocess_dag():
    with _dag(
        PREP,
        timedelta(hours=6),
        0,
        params={"batch_size": Param(100, type="integer", minimum=1)},
    ) as dag:
        info = PythonOperator(task_id="log_trigger_info", python_callable=_trigger_info)
        cursor = _task("get_high_watermark")
        fetch = _task("fetch_new_raw_stories")
        info >> cursor >> fetch
        commit = _task("update_high_watermark", trigger_rule=JOIN)
        clean, identify, assess, save = [_task(name) for name in PREPROCESS]
        for name, before, after in (
            ("branch_after_fetch", fetch, clean),
            ("branch_after_preprocess", clean, identify),
            ("branch_after_identify", identify, assess),
        ):
            branch = _branch(name, before, after.task_id, commit.task_id)
            before >> branch >> [after, commit]
        assess >> save >> commit >> EmptyOperator(task_id="end_pipeline")
    return dag


def assets_dag(*, manual):
    with _dag(
        MANUAL if manual else AUTO,
        None,
        2 if manual else 3,
        dagrun_timeout=timedelta(hours=6),
        params={"batch_size": Param(50 if manual else 100, type="integer", minimum=1)},
    ) as dag:
        start = EmptyOperator(task_id="start")
        load = _task("load_manual_stories" if manual else "filter_stories")
        skip = EmptyOperator(
            task_id="no_stories_to_process" if manual else "skip_watermark"
        )
        decide = _branch("decide_next", load, PRODUCTION[0], skip.task_id)
        end = EmptyOperator(task_id="end", trigger_rule=JOIN)
        start >> load >> decide
        decide >> skip >> end
        previous = decide
        for name in PRODUCTION:
            timeout = (3 if manual else 2) if name == "create_images" else 1
            current = _task(
                name,
                execution_timeout=timedelta(hours=timeout),
                trigger_rule=JOIN if name == "create_assets" else "all_success",
            )
            if name == "create_assets":
                dag.get_task("create_scenes") >> current
            previous >> current
            previous = current
        if not manual:
            commit = _task("update_watermark")
            previous >> commit
            previous = commit
        previous >> end
    return dag


def simple_dag():
    """A single manual run from local collection to verified, readable assets."""
    from .simple import STAGES, simple_task

    with _dag("shorts_simple", None, 0) as dag:
        previous = None
        for stage in STAGES:
            current = PythonOperator(
                task_id=stage,
                python_callable=simple_task,
                trigger_rule="none_failed"
                if stage == "create_assets"
                else "all_success",
                show_return_value_in_logs=False,
            )
            if previous is not None:
                previous >> current
            previous = current
    return dag
