from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.routes.auth import get_current_user
from app.db.session import get_db
from app.main import app
from app.models import Base, Competitor, Platform, Product, PublicLinkParseTask, User, UserRole
from app.services.link_extraction import LinkProfile


def test_create_competitor_url_import_task_requires_edit_permission() -> None:
    """验证“创建竞品URL导入任务requiresedit权限”场景，确保重构后仍满足预期业务与安全边界。"""
    # 按 Arrange、Act、Assert 组织场景，重点检查可观察状态和副作用。
    engine = _engine()
    Base.metadata.create_all(engine)
    product_id = _seed_product(engine)

    app.dependency_overrides[get_db] = _override_db(engine)
    app.dependency_overrides[get_current_user] = lambda: _user(UserRole.VIEWER)
    try:
        response = TestClient(app).post(
            f"/api/v1/products/{product_id}/competitors/import-url-tasks",
            headers={"Authorization": "Bearer test"},
            json={"url": "https://example.com/item/1", "platform": "douyin"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 403


def test_create_competitor_url_import_task_enqueues_pending_task() -> None:
    """验证“创建竞品URL导入任务enqueuespending任务”场景，确保重构后仍满足预期业务与安全边界。"""
    # 按 Arrange、Act、Assert 组织场景，重点检查可观察状态和副作用。
    engine = _engine()
    Base.metadata.create_all(engine)
    product_id = _seed_product(engine)

    app.dependency_overrides[get_db] = _override_db(engine)
    app.dependency_overrides[get_current_user] = lambda: _user(UserRole.OPERATOR)
    try:
        response = TestClient(app).post(
            f"/api/v1/products/{product_id}/competitors/import-url-tasks",
            headers={"Authorization": "Bearer test"},
            json={"url": "https://example.com/item/1", "platform": "douyin"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 201
    payload = response.json()
    assert payload["status"] == "pending"
    assert payload["task_type"] == "competitor_import"
    with Session(engine) as db:
        assert db.query(PublicLinkParseTask).count() == 1
        assert db.query(Competitor).count() == 0


def test_run_competitor_url_import_task_creates_competitor(monkeypatch) -> None:
    """验证“执行竞品URL导入任务creates竞品”场景，确保重构后仍满足预期业务与安全边界。"""
    # 按 Arrange、Act、Assert 组织场景，重点检查可观察状态和副作用。
    engine = _engine()
    Base.metadata.create_all(engine)
    product_id = _seed_product(engine)
    task_id = _seed_task(engine, product_id)

    def fake_fetch_profile(url: str) -> LinkProfile:
        """构造或执行测试所需的fake获取资料，让测试数据、依赖替身与断言保持集中。"""
        assert url == "https://example.com/item/1"
        return LinkProfile(
            name="竞品饼干",
            title="低糖竞品饼干",
            price=Decimal("19.90"),
            sales_hint="月销 1 万+",
            main_image="https://example.com/a.png",
            selling_points=["低糖", "高颜值"],
        )

    monkeypatch.setattr("app.services.public_link_parse_tasks.fetch_competitor_profile", fake_fetch_profile)

    app.dependency_overrides[get_db] = _override_db(engine)
    app.dependency_overrides[get_current_user] = lambda: _user(UserRole.OPERATOR)
    try:
        response = TestClient(app).post(
            f"/api/v1/products/{product_id}/link-parse-tasks/{task_id}/run",
            headers={"Authorization": "Bearer test"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "succeeded"
    assert payload["result"]["competitor_id"] > 0
    with Session(engine) as db:
        competitor = db.query(Competitor).one()
        assert competitor.name == "竞品饼干"
        assert competitor.url == "https://example.com/item/1"


def test_run_task_skips_when_competitor_already_exists(monkeypatch) -> None:
    """两个任务同时入队时，执行阶段再查一次去重，避免并发建出重复竞品。"""
    # 按 Arrange、Act、Assert 组织场景，重点检查可观察状态和副作用。
    engine = _engine()
    Base.metadata.create_all(engine)
    product_id = _seed_product(engine)
    task_id = _seed_task(engine, product_id)

    with Session(engine) as db:
        db.add(
            Competitor(
                product_id=product_id,
                name="已存在的竞品",
                platform=Platform.DOUYIN,
                url="https://example.com/item/1",
            )
        )
        db.commit()
        existing_id = db.query(Competitor).one().id

    def unexpected_fetch(url: str) -> LinkProfile:
        """已有竞品时不应再发起抓取。"""
        raise AssertionError("已有同链接竞品时不应再次抓取")

    monkeypatch.setattr("app.services.public_link_parse_tasks.fetch_competitor_profile", unexpected_fetch)

    app.dependency_overrides[get_db] = _override_db(engine)
    app.dependency_overrides[get_current_user] = lambda: _user(UserRole.OPERATOR)
    try:
        response = TestClient(app).post(
            f"/api/v1/products/{product_id}/link-parse-tasks/{task_id}/run",
            headers={"Authorization": "Bearer test"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "succeeded"
    assert payload["result"]["competitor_id"] == existing_id
    with Session(engine) as db:
        assert db.query(Competitor).count() == 1


def test_import_competitor_from_url_does_not_duplicate_same_url(monkeypatch) -> None:
    """同步导入同一链接两次只保留一条竞品，第二次直接返回已有记录。"""
    # 按 Arrange、Act、Assert 组织场景，重点检查可观察状态和副作用。
    engine = _engine()
    Base.metadata.create_all(engine)
    product_id = _seed_product(engine)
    fetch_calls: list[str] = []

    def fake_fetch_profile(url: str) -> LinkProfile:
        """抓取替身：记录调用次数，避免测试发出真实网络请求。"""
        fetch_calls.append(url)
        return LinkProfile(
            name="竞品饼干",
            title="低糖竞品饼干",
            price=Decimal("19.90"),
            sales_hint="月销 1 万+",
            main_image="https://example.com/a.png",
            selling_points=["低糖", "高颜值"],
        )

    # 路由模块按名字直接导入抓取函数，因此必须替换该模块上的引用才生效。
    monkeypatch.setattr("app.api.routes.products.fetch_competitor_profile", fake_fetch_profile)

    app.dependency_overrides[get_db] = _override_db(engine)
    app.dependency_overrides[get_current_user] = lambda: _user(UserRole.OPERATOR)
    try:
        client = TestClient(app)
        first = client.post(
            f"/api/v1/products/{product_id}/competitors/import-url",
            headers={"Authorization": "Bearer test"},
            json={"url": "https://example.com/item/1", "platform": "douyin"},
        )
        second = client.post(
            f"/api/v1/products/{product_id}/competitors/import-url",
            headers={"Authorization": "Bearer test"},
            json={"url": "https://example.com/item/1", "platform": "douyin"},
        )
    finally:
        app.dependency_overrides.clear()

    assert first.status_code == 201
    assert second.status_code == 201
    assert second.json()["id"] == first.json()["id"]
    # 命中去重后不应再抓取页面。
    assert fetch_calls == ["https://example.com/item/1"]
    with Session(engine) as db:
        assert db.query(Competitor).count() == 1


def test_enqueue_competitor_import_task_marks_duplicate_as_succeeded(monkeypatch) -> None:
    """异步任务重复提交同一链接时，第二次任务直接成功并复用已有竞品。"""
    # 按 Arrange、Act、Assert 组织场景，重点检查可观察状态和副作用。
    engine = _engine()
    Base.metadata.create_all(engine)
    product_id = _seed_product(engine)
    fetch_calls: list[str] = []

    def fake_fetch_profile(url: str) -> LinkProfile:
        """抓取替身：只允许首个任务真正解析一次。"""
        fetch_calls.append(url)
        return LinkProfile(
            name="竞品饼干",
            title="低糖竞品饼干",
            price=Decimal("19.90"),
            sales_hint="月销 1 万+",
            main_image="https://example.com/a.png",
            selling_points=["低糖", "高颜值"],
        )

    # 任务执行走服务模块内的引用，同步替换该模块即可拦截真实网络请求。
    monkeypatch.setattr(
        "app.services.public_link_parse_tasks.fetch_competitor_profile",
        fake_fetch_profile,
    )

    app.dependency_overrides[get_db] = _override_db(engine)
    app.dependency_overrides[get_current_user] = lambda: _user(UserRole.OPERATOR)
    try:
        client = TestClient(app)
        first = client.post(
            f"/api/v1/products/{product_id}/competitors/import-url-tasks",
            headers={"Authorization": "Bearer test"},
            json={"url": "https://example.com/item/1", "platform": "douyin"},
        )
        assert first.status_code == 201
        assert first.json()["status"] == "pending"

        executed = client.post(
            f"/api/v1/products/{product_id}/link-parse-tasks/{first.json()['id']}/run",
            headers={"Authorization": "Bearer test"},
        )
        assert executed.status_code == 200
        competitor_id = executed.json()["result"]["competitor_id"]
        assert competitor_id > 0

        second = client.post(
            f"/api/v1/products/{product_id}/competitors/import-url-tasks",
            headers={"Authorization": "Bearer test"},
            json={"url": "https://example.com/item/1", "platform": "douyin"},
        )
    finally:
        app.dependency_overrides.clear()

    assert second.status_code == 201
    payload = second.json()
    assert payload["status"] == "succeeded"
    assert payload["attempts"] == 0
    assert payload["result"]["competitor_id"] == competitor_id
    assert payload["result"]["message"] == "已存在同链接竞品，未重复创建"
    assert fetch_calls == ["https://example.com/item/1"]
    with Session(engine) as db:
        assert db.query(Competitor).count() == 1
        assert db.query(PublicLinkParseTask).count() == 2


def _seed_product(engine) -> int:
    """构造或执行测试所需的测试数据商品，让测试数据、依赖替身与断言保持集中。"""
    with Session(engine) as db:
        product = Product(name="低糖燕麦饼干", platform=Platform.DOUYIN)
        db.add(product)
        db.commit()
        return product.id


def _seed_task(engine, product_id: int) -> int:
    """构造或执行测试所需的测试数据任务，让测试数据、依赖替身与断言保持集中。"""
    with Session(engine) as db:
        task = PublicLinkParseTask(product_id=product_id, url="https://example.com/item/1", platform=Platform.DOUYIN)
        db.add(task)
        db.commit()
        return task.id


def _engine():
    """构造或执行测试所需的engine，让测试数据、依赖替身与断言保持集中。"""
    return create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


def _override_db(engine):
    """构造或执行测试所需的覆盖db，让测试数据、依赖替身与断言保持集中。"""
    def _dependency():
        """构造或执行测试所需的依赖覆盖，让测试数据、依赖替身与断言保持集中。"""
        with Session(engine) as db:
            yield db

    return _dependency


def _user(role: UserRole) -> User:
    """构造或执行测试所需的用户，让测试数据、依赖替身与断言保持集中。"""
    return User(id=1, email=f"{role.value}@example.com", display_name=f"{role.value}-user", role=role)
