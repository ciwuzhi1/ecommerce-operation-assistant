import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import Competitor, Product, PublicLinkParseTask
from app.schemas import CompetitorUrlImport
from app.services.link_extraction import LinkExtractionError, fetch_competitor_profile


logger = logging.getLogger(__name__)


def enqueue_competitor_import_task(
    db: Session,
    product: Product,
    payload: CompetitorUrlImport,
) -> PublicLinkParseTask:
    # 链接解析先落任务记录，便于前端展示状态、重试次数和失败原因，而不是同步卡住表单。
    """enqueue竞品导入任务；集中执行业务校验、状态变更与持久化，并返回可验证结果。"""
    # 按“输入归一化 → 业务校验 → 状态或持久化”推进，异常不得留下半完成结果。
    url = str(payload.url)
    # 同一商品下同一链接只保留一条竞品档案；已存在时直接落一条成功任务，不再触发抓取。
    existing = db.scalars(
        select(Competitor)
        .where(Competitor.product_id == product.id)
        .where(Competitor.url == url)
        .limit(1)
    ).first()
    if existing is not None:
        task = PublicLinkParseTask(
            product_id=product.id,
            task_type="competitor_import",
            url=url,
            platform=payload.platform,
            status="succeeded",
            attempts=0,
            result={
                "competitor_id": existing.id,
                "name": existing.name,
                "message": "已存在同链接竞品，未重复创建",
            },
            finished_at=datetime.now(timezone.utc),
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        return task

    # 同一链接已有在途任务时直接复用，避免短时间内重复提交产生两份并发抓取。
    inflight = db.scalars(
        select(PublicLinkParseTask)
        .where(PublicLinkParseTask.product_id == product.id)
        .where(PublicLinkParseTask.url == url)
        .where(PublicLinkParseTask.status.in_(("pending", "running")))
        .order_by(PublicLinkParseTask.id.asc())
        .limit(1)
    ).first()
    if inflight is not None:
        return inflight

    task = PublicLinkParseTask(
        product_id=product.id,
        task_type="competitor_import",
        url=url,
        platform=payload.platform,
        status="pending",
        result={},
        next_run_at=datetime.now(timezone.utc),
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    # 落库后立刻尝试触发一次；触发失败仍有 beat 扫描兜底，不会永远停在 pending。
    dispatch_public_link_parse_tasks()
    return task


def dispatch_public_link_parse_tasks() -> None:
    """把到期任务推给 Celery；broker 不可用时只记录告警，交给 beat 兜底。"""
    settings = get_settings()
    if settings.task_queue_backend != "celery":
        return
    try:
        from app.worker.tasks import run_public_link_parse_tasks_task

        run_public_link_parse_tasks_task.apply_async(
            queue=settings.celery_maintenance_queue
        )
    except Exception as exc:  # noqa: BLE001 - 队列不可用不应阻断业务写入
        logger.warning("public link parse dispatch failed: %s", exc)


def run_due_public_link_parse_tasks(limit: int = 20) -> dict[str, int]:
    """扫描到期的待执行任务并逐个执行，返回处理统计。

    这是「等待中」任务的唯一消费者：没有它，任务会永远停在 pending。
    """
    now = datetime.now(timezone.utc)
    processed = 0
    succeeded = 0
    failed = 0
    with SessionLocal() as db:
        rows = db.scalars(
            select(PublicLinkParseTask)
            .where(PublicLinkParseTask.status == "pending")
            .where(
                (PublicLinkParseTask.next_run_at.is_(None))
                | (PublicLinkParseTask.next_run_at <= now)
            )
            .order_by(PublicLinkParseTask.id.asc())
            .limit(limit)
        ).all()
        for task in rows:
            result = run_public_link_parse_task(db, task)
            processed += 1
            if result.status == "succeeded":
                succeeded += 1
            elif result.status == "failed":
                failed += 1
    return {"processed": processed, "succeeded": succeeded, "failed": failed}


def run_public_link_parse_task(db: Session, task: PublicLinkParseTask) -> PublicLinkParseTask:
    """执行公开链接链接解析任务；集中执行业务校验、状态变更与持久化，并返回可验证结果。"""
    # 按“输入归一化 → 业务校验 → 状态或持久化”推进，异常不得留下半完成结果。
    if task.status not in {"pending", "failed"}:
        # 已成功或正在运行的任务保持幂等返回，避免重复创建同一竞品档案。
        return task

    now = datetime.now(timezone.utc)
    task.status = "running"
    task.error = None
    task.attempts += 1
    task.started_at = now
    # 公开链接解析只处理用户提交的 http/https 商品页，并依赖 link_extraction 的内网地址拦截。
    # 这里不保存登录态、不接收 Cookie，也不绕过验证码或平台风控。
    try:
        # 执行前再查一次：两个任务可能同时入队，入队去重挡不住这种竞态。
        existing = db.scalars(
            select(Competitor)
            .where(Competitor.product_id == task.product_id)
            .where(Competitor.url == task.url)
            .limit(1)
        ).first()
        if existing is not None:
            task.status = "succeeded"
            task.result = {
                "competitor_id": existing.id,
                "name": existing.name,
                "message": "已存在同链接竞品，未重复创建",
            }
            task.finished_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(task)
            return task

        profile = fetch_competitor_profile(task.url)
        competitor = Competitor(
            product_id=task.product_id,
            platform=task.platform,
            url=task.url,
            review_keywords=[],
            **profile.model_payload(),
        )
        db.add(competitor)
        db.flush()
        task.status = "succeeded"
        task.result = {
            "competitor_id": competitor.id,
            "name": competitor.name,
            "title": competitor.title,
            "price": str(competitor.price) if competitor.price is not None else None,
        }
        task.finished_at = datetime.now(timezone.utc)
    except LinkExtractionError as exc:
        _mark_failed(task, str(exc))
    except Exception as exc:
        _mark_failed(task, f"公开链接解析失败：{exc}")

    db.commit()
    db.refresh(task)
    return task


def _mark_failed(task: PublicLinkParseTask, error: str) -> None:
    """标记失败，统一主流程中的格式、默认值和异常边界。"""
    task.error = error
    task.finished_at = datetime.now(timezone.utc)
    if task.attempts < task.max_attempts:
        # 公开页面偶发超时可短延迟重试；达到上限后停止，交给运营检查链接或平台限制。
        task.status = "pending"
        task.next_run_at = datetime.now(timezone.utc) + timedelta(minutes=5 * task.attempts)
    else:
        task.status = "failed"
        task.next_run_at = None
