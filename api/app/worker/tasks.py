from app.db.session import SessionLocal
from app.services.agent_maintenance import maintain_agent_runtime
from app.services.agent_runs import mark_agent_run_task_error, run_agent_workflow
from app.services.agent_workflows import (
    mark_registered_workflow_error,
    run_registered_agent_workflow,
)
from app.services.competitor_monitor_scheduler import run_due_competitor_monitors
from app.services.generation_jobs import rediscover_pending_generation_jobs, run_generation_job
from app.services.outbox import dispatch_pending_outbox_events
from app.services.public_link_parse_tasks import run_due_public_link_parse_tasks
from app.worker.celery_app import celery_app


@celery_app.task(name="generation.run_generation_job")
def run_generation_job_task(job_id: int) -> None:
    # Celery 任务保持很薄，只把调度来源标记为 worker，业务状态转换统一放在 service 层。
    """执行生成任务任务任务，把队列消息转换为可重试、可记录状态的后台任务执行。"""
    run_generation_job(job_id, worker_id="celery-worker")


@celery_app.task(bind=True, name="agent.run_product_operation", max_retries=2)
def run_agent_workflow_task(
    self,
    run_id: int,
    resume_payload: dict | None = None,
) -> None:
    """执行Agent工作流任务，把队列消息转换为可重试、可记录状态的后台任务执行。"""
    # 先处理输入与边界条件，再执行核心逻辑，最后返回稳定且可验证的结果。
    lease_owner = f"celery:{self.request.id}"
    try:
        run_agent_workflow(run_id, resume_payload, lease_owner=lease_owner)
    except Exception as exc:
        will_retry = self.request.retries < self.max_retries
        should_retry = mark_agent_run_task_error(
            run_id,
            exc,
            will_retry=will_retry,
            is_resume=resume_payload is not None,
            lease_owner=lease_owner,
        )
        if should_retry:
            raise self.retry(exc=exc, countdown=2 ** (self.request.retries + 1))
        raise


@celery_app.task(bind=True, name="agent.run_registered_workflow", max_retries=2)
def run_registered_agent_workflow_task(
    self,
    run_id: int,
    resume_payload: dict | None = None,
) -> None:
    """执行已注册Agent工作流任务，把队列消息转换为可重试、可记录状态的后台任务执行。"""
    # 先处理输入与边界条件，再执行核心逻辑，最后返回稳定且可验证的结果。
    lease_owner = f"celery:{self.request.id}"
    try:
        run_registered_agent_workflow(run_id, resume_payload, lease_owner=lease_owner)
    except Exception as exc:
        will_retry = self.request.retries < self.max_retries
        should_retry = mark_registered_workflow_error(
            run_id,
            exc,
            will_retry=will_retry,
            lease_owner=lease_owner,
        )
        if should_retry:
            raise self.retry(exc=exc, countdown=2 ** (self.request.retries + 1))
        raise


@celery_app.task(name="maintenance.dispatch_outbox")
def dispatch_outbox_events_task() -> int:
    """调度Outboxevents任务，把队列消息转换为可重试、可记录状态的后台任务执行。"""
    return dispatch_pending_outbox_events()


@celery_app.task(name="maintenance.agent_runtime")
def maintain_agent_runtime_task() -> dict[str, int]:
    """维护Agentruntime任务，把队列消息转换为可重试、可记录状态的后台任务执行。"""
    return maintain_agent_runtime()


@celery_app.task(name="maintenance.public_link_parse")
def run_public_link_parse_tasks_task() -> dict[str, int]:
    """消费到期的公开链接解析任务；没有它任务会永远停在 pending。"""
    return run_due_public_link_parse_tasks()


@celery_app.task(name="maintenance.competitor_monitor")
def run_competitor_monitors_task() -> dict[str, object]:
    """消费到期的竞品监控；没有它 next_check_at 到期也不会被自动执行。"""
    # 会话与事务边界交给 service：run_due_competitor_monitors 内部已 commit，这里不再重复提交。
    with SessionLocal() as db:
        result = run_due_competitor_monitors(db, limit=20)
    return {
        "checked": result.checked_count,
        "succeeded": result.succeeded_count,
        "failed": result.failed_count,
        "skipped": result.skipped_count,
        "monitor_ids": result.monitor_ids,
        "errors": result.errors,
    }


@celery_app.task(name="maintenance.generation_sweep")
def rediscover_generation_jobs_task() -> int:
    """重新投递卡在 pending 的生成任务；worker 重启或失败重试后靠它恢复。"""
    return rediscover_pending_generation_jobs(limit=10)
